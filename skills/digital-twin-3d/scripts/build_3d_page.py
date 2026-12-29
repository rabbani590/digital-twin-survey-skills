#!/usr/bin/env python3
"""Turn survey.json into one self-contained HTML page with a 3D view.

Usage: python3 build_3d_page.py survey.json [--readings readings.csv] [-o digital-twin-3d.html]
Standard library only. The page works offline.
"""
import argparse
import base64
import csv
import html
import json
import math
import re
from pathlib import Path

import house_style
import survey_common as sc

ASSETS = Path(__file__).resolve().parent.parent / "assets"
SYSTEMS = [  # Okabe-Ito colours, chosen to stay distinct with colour blindness
    ("electrical", "Electrical", "#e69f00"), ("water", "Water", "#0072b2"), ("hvac", "HVAC", "#cc79a7"),
    ("air_quality", "Air quality", "#009e73"), ("controls", "Control panels", "#4b5563"), ("other", "Other", "#a7b0b9")]
# (words in the type or name, shape drawn by the viewer, size used only when size_m is missing).
# The first match wins and type is read before name, so a "pump panel" is a panel. Order matters.
CATALOG = [
    ("(?:gas |oxygen |cylinder |medical |nitrous |vacuum |air )*manifold|cylinder bank", "manifold", (3, 0.6, 1.9)),
    ("(?:oxygen|nitrogen|psa) (?:generator|plant|concentrator)|psa", "vessels", (2.4, 1.2, 2.2)),
    ("(?:steam|hot water|vapou?r) generator", "boiler", (2.4, 1.3, 1.8)),
    ("evaporative condenser", "evap_condenser", (4, 2.4, 3.5)), ("silo", "silo", (3.5, 3.5, 9)),
    ("pasteuri[sz]er|pasteuri[sz]ing", "pasteuriser", (4, 1.8, 2)), ("homogeni[sz]er", "machine", (2.2, 1.4, 1.6)),
    ("(?:liquid |refrigerant |ammonia |lp |hp )+receiver|surge drum", "receiver", (3.5, 1.2, 1.6)), ("air receiver", "tank", (1, 1, 2.2)),
    ("(?:cold room |air |blast |unit )+(?:evaporator|cooler)|unit cooler|evaporator", "unit_cooler", (2, 0.7, 0.7)),
    ("pipe|pipeline|(?:\\w+ )*header|riser", "pipe", (4, 0.3, 0.3)),
    ("solar|pv|photovoltaic", "solar", (4, 2, 1.2)), ("transformer", "transformer", (2, 1.5, 2)),
    ("generator|genset|dg", "generator", (3.5, 1.4, 2)), ("ups|inverter|battery", "ups", (0.8, 0.9, 1.8)),
    ("panel|board|switchboard|switchgear|mdb|smdb|db|mcc|pcc|vfd|starter|cabinet|rack", "cabinet", (1, 0.4, 2)),
    ("cooling tower", "cooling_tower", (3, 3, 3)), ("chiller|condensing unit|vrf outdoor|outdoor unit", "chiller", (4, 1.8, 2.2)),
    ("heat exchanger|plate exchanger|phe", "exchanger", (1.4, 0.6, 1.4)),
    ("ahu|fahu|doas|rtu|air handling|air handler|rooftop unit", "ahu", (3, 1.6, 1.8)),
    ("fcu|fan coil|cassette|indoor unit|vav", "ceiling_unit", (1, 0.6, 0.3)),
    ("filter|softener|ro|reverse osmosis|water treatment|dosing", "vessels", (2.4, 0.9, 1.8)),
    ("boiler|calorifier|autoclave", "boiler", (2.4, 1.3, 1.8)), ("compressor|vacuum plant|vacuum pump", "compressor", (1.8, 0.8, 1.5)),
    ("tank|cylinder|vessel|sump", "tank", (2, 2, 2)), ("pump|booster", "pump", (1, 0.5, 0.9)),
    ("fan|blower|exhaust", "fan", (0.9, 0.9, 0.9)), ("conveyor", "conveyor", (4, 0.8, 1)),
    ("machine|press|cnc|lathe|mixer|filler|extruder|washer", "machine", (2.2, 1.4, 1.8))]
# Must match COLUMNS in assets/viewer.template.html, which reads the same files in the browser.
READING_COLUMNS = (("tag", "point", "point_tag", "point tag"), ("value", "reading"), ("time", "timestamp", "datetime", "date_time"), ("unit", "units"))
MAX_READINGS = 50000
DEFAULT_SIZE, PANEL_SIZE = (1, 1, 1), (0.6, 0.25, 0.8)
ROOM, FLOOR_H, DEVICE_Z, BUILDING_GAP = (6, 5), 3.5, 1.5, 6
WALL_SHAPES, WALL_GAP, AISLE = ("cabinet", "ups", "manifold"), 0.1, 0.6  # drawn against a wall; space kept between items without a position
# Survey fields shown when an item is selected, with the words the reader sees.
# The page often goes to a client, so serial numbers, addresses and photo_values stay out on purpose.
ASSET_FIELDS = (("rating", "Rating"), ("rating_conditions", "Rating conditions"), ("make", "Make"), ("model", "Model"), ("condition", "Condition"),
                ("pipe_dn_mm", "Pipe size", "DN {}"), ("pipe_material", "Pipe material"), ("medium", "Medium"), ("breaker_a", "Main breaker", "{} A"), ("phases", "Phases"),
                ("airflow_m3h", "Airflow", "{} m³/h"), ("integration", "Can be read through"), ("wanted_points", "Values wanted"), ("notes", "Notes"))
PANEL_FIELDS = (("spec", "Spec"), ("protocol", "Protocol"), ("network_zone", "Network zone"), ("spare_space", "Spare space"), ("power_available", "Power available"), ("notes", "Notes"))
DEVICE_FIELDS = (("make", "Make"), ("model", "Model"), ("spec", "Spec"), ("protocol", "Protocol"), ("purpose", "Purpose"), ("priority", "Priority"), ("power_w", "Power use", "{} W"),
                 ("existing_condition", "Seen on site"), ("covered_by", "Already covered by"), ("notes", "Notes"))
ACTIONS = {"install": "Install", "replace": "Replace", "integrate": "Connect the existing device", "verify": "Check on site first",
           "integrate_or_replace": "Connect or replace, not decided"}


def has(row, *keys):
    return all(sc.is_num(row.get(k)) for k in keys)


def equipment_shape(row):
    """(shape, typical size) from the type, then the name. Unknown equipment is a plain box."""
    for key in ("type", "name"):
        text = re.sub(r"[_\-/]+", " ", str(row.get(key) or "").lower())
        for pattern, shape, size in CATALOG:
            if re.search(rf"\b(?:{pattern})(?:s|es)?\b", text):
                return shape, size
    return "box", DEFAULT_SIZE


def polygon(zone):
    """Clean room corners, or None. Stops on a polygon that cannot be drawn."""
    pts = zone.get("polygon")
    if pts is None:
        return None
    ok = isinstance(pts, list) and all(isinstance(q, (list, tuple)) and len(q) == 2 and all(sc.is_num(v) for v in q) for q in pts)
    pts = [tuple(q) for q in pts] if ok else []
    pts = [q for i, q in enumerate(pts) if q != pts[i - 1]]  # also drops a repeated closing corner
    if len(pts) < 3:
        raise SystemExit(f"zone {zone['id']}: polygon must be a list of 3 or more different [x, y] corners")
    n, cross = len(pts), lambda o, a, b: (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    edges = [(pts[i], pts[(i + 1) % n]) for i in range(n)]
    for i in range(n):
        for j in range(i + 2, n):
            (a, b), (c, d) = edges[i], edges[j]
            if (i or j < n - 1) and cross(a, b, c) * cross(a, b, d) < 0 and cross(c, d, a) * cross(c, d, b) < 0:
                raise SystemExit(f"zone {zone['id']}: polygon sides cross. List the corners in order around the room.")
    if abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in edges)) < 1e-6:
        raise SystemExit(f"zone {zone['id']}: polygon has no area")
    return pts


def wall_distance(poly, x, y):
    """Distance to the nearest wall: positive inside the room, negative outside."""
    inside, best = False, math.inf
    for i, (bx, by) in enumerate(poly):
        ax, ay = poly[i - 1]
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            inside = not inside
        dx, dy = bx - ax, by - ay
        t = max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / ((dx * dx + dy * dy) or 1)))
        best = min(best, math.hypot(x - ax - t * dx, y - ay - t * dy))
    return best if inside else -best


def grid(x0, y0, x1, y1, n):
    return [(x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * j / n) for j in range(n + 1) for i in range(n + 1)]


def read_csv(path):
    """Rows of [point tag, value, time, unit] from a readings export."""
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        raise SystemExit(f"Cannot read {path}: {e}")
    first = text.split("\n", 1)[0]
    rows = [r for r in csv.reader(text.splitlines(), delimiter=max(",;\t", key=first.count)) if any(c.strip() for c in r)]
    head = [c.strip().lower() for c in rows[0]] if rows else []
    cols = [next((head.index(n) for n in names if n in head), None) for names in READING_COLUMNS]
    if cols[0] is None or cols[1] is None:
        raise SystemExit(f"{path}: the first row must name a 'tag' and a 'value' column. 'time' and 'unit' are optional.")
    out = [[r[c].strip() if c is not None and c < len(r) else "" for c in cols] for r in rows[1:]]
    out = [r for r in out if r[0] and r[1]]
    if len(out) > MAX_READINGS:
        raise SystemExit(f"{path}: {len(out)} readings is too many for one page (limit {MAX_READINGS}). Export a shorter period or a longer interval.")
    return out


def spread(candidates, taken):
    """The candidate farthest from everything already placed; first one on a tie."""
    return max(candidates, key=lambda c: round(min((math.dist(c, t) for t in taken), default=0), 3))


def build(data, readings=None):
    notes = []
    floors, zones = layout(data, notes)
    zone_by = {z["id"]: z for z in zones}
    only_floor = floors[0]["id"] if len(floors) == 1 else None
    placed = {}  # zone id -> [(x, y)] of items with surveyed positions, then of items placed here
    for r in data["assets"] + data["panels"] + data["devices"]:
        if has(r, "x", "y") and r.get("zone"):
            placed.setdefault(r["zone"], []).append((r["x"], r["y"]))

    equipment, points, taken = [], [], {}  # taken: zone id -> [(x, y, w, d, shape, tag)] of equipment
    findings = [{**{k: str(f.get(k) or "") for k in ("system", "location", "observation", "evidence", "priority", "recommendation")},
                 "urgent": f.get("urgent") is not False and str(f.get("priority")).lower() == "high" or f.get("urgent") is True} for f in data["findings"]]
    tags = [r["tag"] for r in data["assets"] + data["panels"] + data["devices"]]
    for f in findings:
        f["tags"] = [t for t in tags if sc.names_tag(t, f["location"])]

    def locate(r, zone, margin, on_wall=False):
        """Return (floor, x, y, reasons), or a floor of None when nothing says where the item is."""
        z = zone_by.get(zone)
        floor = z["floor"] if z else only_floor
        if has(r, "x", "y"):
            if floor and z and not z["approx"] and wall_distance(z["poly"], r["x"], r["y"]) < -.5:
                notes.append(f"{r['tag']}: surveyed position is outside {z['name']}. Check x and y, or the zone.")
            return floor, r["x"], r["y"], []
        if not z:
            return None, 0, 0, []
        if on_wall:  # a room sensor without a position goes on a wall, not in the middle of the floor
            free = [c for c, _ in wall_spots(z["poly"], .15)] or [(z["cx"], z["cy"])]
            x, y = spread(free, placed.setdefault(zone, []))
            placed[zone].append((x, y))
            return floor, x, y, ["position"]
        # Spots where the item clears the walls, or the roomiest spots if it is too big for that.
        spots = [(wall_distance(z["poly"], *c), c) for c in [(z["cx"], z["cy"])] + grid(z["x"], z["y"], z["x"] + z["w"], z["y"] + z["d"], 14)]
        clear = min(margin, max(s for s, _ in spots))
        # Start from the label point so a lone item lands in the middle of the room.
        free = sorted((c for s, c in spots if s >= clear - 1e-9), key=lambda c: math.dist(c, (z["cx"], z["cy"])))
        x, y = spread(free, placed.setdefault(zone, []))
        placed[zone].append((x, y))
        return floor, x, y, ["position"]

    def arrange(z, w, d, shape):
        """(x, y, turned) for equipment without a position, clear of the walls and of other equipment. None if it does not fit."""
        others = taken.setdefault(z["id"], [])

        def fits(c, w, d, gap):
            return (all(wall_distance(z["poly"], c[0] + i * w / 2, c[1] + j * d / 2) > .02 for i in (-1, 0, 1) for j in (-1, 0, 1))
                    and all(abs(c[0] - o[0]) >= (w + o[2]) / 2 + gap - 1e-6 or abs(c[1] - o[1]) >= (d + o[3]) / 2 + gap - 1e-6 for o in others))
        same = [o for o in others if o[4] == shape][-8:]
        if shape in WALL_SHAPES:
            spots = [(*c, angle) for c, angle in wall_spots(z["poly"], min(w, d) / 2 + WALL_GAP)]
            spots = [(x, y, along_y != (d > w)) for x, y, along_y in spots]
            spots = [t for t in spots if fits(t, *((d, w) if t[2] else (w, d)), .05)]
            if spots:  # beside a similar cabinet, else away from the other equipment
                near = (lambda t: min(math.dist(t[:2], o[:2]) for o in same)) if same else (lambda t: -min((math.dist(t[:2], o[:2]) for o in others), default=0))
                return min(spots, key=lambda t: round(near(t), 3))
        # Like items stand in a row, with an aisle between them.
        for o in reversed(same):
            side, ahead = (o[2] + w) / 2 + AISLE, (o[3] + d) / 2 + AISLE
            for c in ((o[0] + side, o[1]), (o[0] - side, o[1]), (o[0], o[1] + ahead), (o[0], o[1] - ahead)):
                if fits(c, w, d, AISLE):
                    return (*c, False)
        free = [c for c in grid(z["x"], z["y"], z["x"] + z["w"], z["y"] + z["d"], 14) if fits(c, w, d, AISLE)]
        if not free:
            return None
        if others:
            return (*spread(free, [o[:2] for o in others]), False)
        return (*min(free, key=lambda c: round(math.dist(c, (z["cx"], z["cy"])), 3)), False)

    def finish(item, r, reasons):
        if item["floor"] is None:
            notes.append(f"{item['id']}: no zone recorded, so it is listed but not drawn.")
        elif reasons:
            notes.append(f"{item['id']}: {' and '.join(reasons)} not in the survey, so the drawing shows an approximate one.")
        item["approx"] = reasons if item["floor"] else []

    rows = [(a, False) for a in data["assets"]] + [(p, True) for p in data["panels"]]
    # Counted like the totals of the I/O summary, which leave out options.
    io_count = {t: [["Signals wired, base scope", ", ".join(f"{k} {n}" for k, n in c.items() if n)]] for t, c in sc.panel_counts(sc.without_options(data)).items() if any(c.values())}
    for r, is_panel in rows:  # equipment with a surveyed position keeps its space
        if has(r, "x", "y") and r.get("zone"):
            shape, guess = ("cabinet", PANEL_SIZE) if is_panel else equipment_shape(r)
            w, d, _ = r.get("size_m") or guess
            taken.setdefault(r["zone"], []).append((r["x"], r["y"], w, d, shape, r["tag"]))
    crowded = {}
    for r, is_panel in rows:
        size = r.get("size_m")
        shape, guess = ("cabinet", PANEL_SIZE) if is_panel else equipment_shape(r)
        w, d, h = size or guess
        spot = arrange(zone_by[r["zone"]], w, d, shape) if r.get("zone") in zone_by and not has(r, "x", "y") else None
        if spot:
            floor, x, y, reasons = zone_by[r["zone"]]["floor"], spot[0], spot[1], ["position"]
            if spot[2]:  # turned to stand along its wall
                w, d = d, w
            taken[r["zone"]].append((x, y, w, d, shape, r["tag"]))
            placed.setdefault(r["zone"], []).append((x, y))
        else:
            floor, x, y, reasons = locate(r, r.get("zone"), max(w, d) / 2 + .2)
            if reasons:
                crowded.setdefault(r["zone"], []).append(r["tag"])
        if not size and not is_panel:
            reasons.append("size")
        z = r.get("z")
        if z is None:
            ceiling = next((f["h"] for f in floors if f["id"] == floor), FLOOR_H)
            z = 1.2 if is_panel else max(0, ceiling - h - .3) if shape == "ceiling_unit" else 0
            reasons.append("height above floor")
        item = {"id": r["tag"], "name": r.get("name") or "", "type": r.get("type") or ("control panel" if is_panel else ""),
                "system": "controls" if is_panel else r.get("system") or "other", "floor": floor, "zone": r.get("zone"),
                "x": x, "y": y, "z": z, "w": w, "d": d, "h": h, "shape": "tank_box" if shape == "tank" and abs(w - d) > .3 * max(w, d) else shape,
                "fed_by": r.get("fed_by"), "to": r.get("connects_to"), "status": (r.get("status") or "unknown") if is_panel else None,
                "condition": str(r.get("condition") or "unknown").lower(), "monitor": r.get("monitor"), "panel_item": is_panel,
                "details": pairs(r, PANEL_FIELDS if is_panel else ASSET_FIELDS) + io_count.get(r["tag"], []) + photo_note(r)
                + ([["Monitoring", "Recorded only, not to be connected"]] if r.get("monitor") is False else [])
                + ([["Same group", r["group"]]] if r.get("group") else [])}
        finish(item, r, reasons)
        equipment.append(item)
    for zone, tags_ in crowded.items():
        notes.append(f"{sc.compress_tags(tags_)}: no clear space left in {zone_by[zone]['name']} at the drawn sizes, so items overlap there. Check the room and equipment sizes.")
    notes += clashes(data, equipment, floors)

    eq = {e["id"]: e for e in equipment}
    signals = {}
    for p in data["points"]:
        signals.setdefault(p["device"], []).append({k: p.get(k) for k in ("tag", "description", "signal", "unit", "range", "reading", "assumed")})
    around = {}
    virtual = [r["tag"] for r in data["devices"] if r.get("source") == "calculated"]
    if virtual:
        notes.append(f"{sc.compress_tags(virtual)}: calculated from other readings, so there is no device to draw.")
    swapped = sc.replaced(data)
    for r in data["devices"]:
        if r["tag"] in virtual:
            continue
        parent = eq.get(r.get("asset"))
        zone = r.get("zone") or (parent or {}).get("zone")
        drawn_parent = parent and parent["floor"] and parent["zone"] == zone
        if not has(r, "x", "y") and drawn_parent:
            w, d = parent["w"] / 2 + .15, parent["d"] / 2 + .15
            ring = [(parent["x"] + sx * w * a, parent["y"] + sy * d * b) for sx, sy, a, b in
                    [(0, -1, 0, 1), (1, 0, 1, 0), (0, 1, 0, 1), (-1, 0, 1, 0), (1, -1, .6, 1), (-1, -1, .6, 1), (1, 1, .6, 1), (-1, 1, .6, 1)]]
            if zone in zone_by:  # equipment against a wall: keep its devices on the room side
                ring = [c for c in ring if wall_distance(zone_by[zone]["poly"], *c) > 0] or ring
            near = [(q["x"], q["y"]) for q in data["devices"] if q.get("asset") == parent["id"] and has(q, "x", "y")]
            x, y = spread(ring, near + around.setdefault(parent["id"], []))
            around[parent["id"]].append((x, y))
            floor, reasons = parent["floor"], ["position"]
        else:
            floor, x, y, reasons = locate(r, zone, .3, True)
        z = r.get("z")
        if z is None:
            z = parent["z"] + parent["h"] * .7 if drawn_parent else DEVICE_Z
            reasons.append("height above floor")
        cable = r.get("cable") or {}
        cable_text = ", ".join(str(v) for v in (cable.get("type"), f"{cable['length_m']} m" if sc.is_num(cable.get("length_m")) else None) if v)
        item = {"id": r["tag"], "name": r.get("description") or "", "type": "", "system": r.get("system") or "other",
                "floor": floor, "zone": zone, "x": x, "y": y, "z": z, "status": r.get("status") or "unknown",
                "scope": r.get("scope") or "base", "action": r.get("action"), "replaces": r.get("replaces"), "replaced_by": swapped.get(r["tag"]),
                "reads": r["reads"] if isinstance(r.get("reads"), list) else [], "asset": r.get("asset"), "panel": r.get("panel"), "signals": signals.get(r["tag"], []),
                "details": pairs(r, DEVICE_FIELDS) + ([["Action", ACTIONS.get(r["action"], str(r["action"]))]] if r.get("action") else []) + ([["Cable", cable_text]] if cable_text else [])
                + ([["Scope", "Option, not in the base price" if r["scope"] == "optional" else "Only if a condition is met"]] if r.get("scope") in ("optional", "conditional") else [])
                + ([["Change", f"To be replaced by {swapped[r['tag']]}"]] if r["tag"] in swapped else [])
                + ([["Change", f"Replaces {r['replaces']}"]] if r.get("replaces") else []) + photo_note(r)}
        finish(item, r, reasons)
        points.append(item)

    notes[:] = sc.group_warnings(notes)
    for g in sc.group_gaps(data["gaps"]):
        notes.append(". ".join(str(g[k]).rstrip(".") for k in ("item", "why_it_matters", "action") if g.get(k)) + ".")
    p = data["project"]
    used = {i["system"] for i in equipment + points}
    label = str(p.get("site_type") or "").replace("_", " ").capitalize()
    return {
        "site": {"name": str(p.get("name") or p.get("site") or "Site survey"), "summary": str(p.get("summary") or ""),
                 "meta": [str(v) for v in (p.get("site"), label, p.get("site_subtype") if str(p.get("site_subtype")).lower() != label.lower() else None, p.get("survey_date"), p.get("surveyor")) if v]
                 + (["Made-up example data"] if p.get("example") else [])},
        "systems": [{"id": i, "name": n, "color": c} for i, n, c in SYSTEMS if i in used],
        "floors": floors, "zones": zones, "equipment": equipment, "points": points, "findings": findings, "notes": notes, "readings": readings}


def pairs(row, fields):
    out = []
    for key, label, *form in fields:
        v = row.get(key)
        if v not in (None, "", []):
            text = ", ".join(map(str, v)) if isinstance(v, list) else "Yes" if v is True else "No" if v is False else str(v)
            out.append([label, form[0].format(text) if form and sc.is_num(v) else text])
    return out


def photo_note(row):
    """Photo names and captions. The pictures stay out of the page: they are large and can show private details."""
    photos = [p for p in row.get("photos") or [] if isinstance(p, dict) and p.get("file")] if isinstance(row.get("photos"), list) else []
    return [["Photos in survey", ", ".join(f"{p['caption']} ({Path(str(p['file'])).name})" if p.get("caption") else Path(str(p["file"])).name for p in photos)]] if photos else []


def wall_spots(poly, off):
    """[((x, y), wall runs along y)] at a distance from each straight wall, inside the room."""
    out = []
    for i, (bx, by) in enumerate(poly):
        ax, ay = poly[i - 1]
        long = math.hypot(bx - ax, by - ay)
        nx, ny = (ay - by) / long, (bx - ax) / long
        steps = max(2, min(40, round(long / .5)))
        for sign in (1, -1):
            for k in range(1, steps):
                t = k / steps
                c = (ax + (bx - ax) * t + sign * nx * off, ay + (by - ay) * t + sign * ny * off)
                if wall_distance(poly, *c) >= off - .01:
                    out.append((c, abs(by - ay) > abs(bx - ax)))
    return out


def clashes(data, equipment, floors):
    """Measured equipment that shares the same space, or is taller than its floor. Both usually mean a typing mistake."""
    rows = {r["tag"]: r for r in data["assets"]}
    sure = [e for e in equipment if e["floor"] and e["id"] in rows and rows[e["id"]].get("size_m") and has(rows[e["id"]], "x", "y")]
    out, by_floor = [], {}
    for e in sure:
        by_floor.setdefault(e["floor"], []).append(e)
    for same in by_floor.values():
        same.sort(key=lambda e: e["x"] - e["w"] / 2)
        for i, a in enumerate(same):
            for b in same[i + 1:]:
                if b["x"] - b["w"] / 2 > a["x"] + a["w"] / 2:
                    break
                if all(min(a[c] + a[s] / 2, b[c] + b[s] / 2) - max(a[c] - a[s] / 2, b[c] - b[s] / 2) > .1 for c, s in (("x", "w"), ("y", "d"))) \
                        and min(a["z"] + a["h"], b["z"] + b["h"]) - max(a["z"], b["z"]) > .1:
                    out.append(f"{a['id']} and {b['id']}: surveyed positions and sizes overlap. Check them.")
    given = {f["id"] for f in data["floors"] if f.get("height_m")}
    for f in floors:
        covered = any(g["building"] == f["building"] and g["elev"] > f["elev"] and not g["inside"] for g in floors)
        for e in by_floor.get(f["id"], []):
            if covered and f["id"] in given and e["z"] + e["h"] > f["h"] + .05:
                out.append(f"{e['id']}: its top is {e['z'] + e['h']:.3g} m above a floor that is {f['h']:g} m high. Check the size, or note that it passes through.")
    return out


def room(z, floor, poly, approx):
    xs, ys = [q[0] for q in poly], [q[1] for q in poly]
    x, y, w, d = min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
    # Label point: the centre, or the spot farthest from the walls when the shape leaves the centre outside or cramped.
    centre = (x + w / 2, y + d / 2)
    if wall_distance(poly, *centre) < min(w, d) * .25:
        centre = max(grid(x, y, x + w, y + d, 20), key=lambda c: round(wall_distance(poly, *c), 3))
    return {"id": z["id"], "floor": floor, "name": z.get("name") or z["id"], "x": x, "y": y, "w": w, "d": d,
            "poly": poly, "cx": centre[0], "cy": centre[1], "approx": approx}


def cells(n, w=None, d=None):
    """Columns and rows for n rooms, close to square, or to suit an outline of w by d metres."""
    ratio = w / d if w and d else ROOM[1] / ROOM[0] * 1.6
    cols = min(n, max(1, math.ceil(math.sqrt(n * ratio))))
    return cols, math.ceil(n / cols)


def layout(data, notes):
    """Fill in missing floor heights and room shapes for the drawing."""
    zones, by_floor, unmeasured = [], [], []
    by_id = {f["id"]: f for f in data["floors"]}
    parent = {f["id"]: by_id[f["mezzanine_of"]] for f in data["floors"] if f.get("mezzanine_of") in by_id}
    buildings = {f["id"]: str(parent.get(f["id"], f).get("building") or f.get("building") or "") for f in data["floors"]}
    for f in data["floors"]:
        rows = [(z, polygon(z)) for z in data["zones"] if z["floor"] == f["id"]]
        here = []
        by_floor.append(here)
        for z, poly in rows:
            if not poly and has(z, "x", "y") and z.get("length_m") and z.get("width_m"):
                x, y, w, d = z["x"], z["y"], z["length_m"], z["width_m"]
                poly = [(x, y), (x + w, y), (x + w, y + d), (x, y + d)]
            if poly:
                here.append(room(z, f["id"], poly, False))
                drawn, written = sorted((here[-1]["w"], here[-1]["d"])), sorted(v for v in (z.get("length_m"), z.get("width_m")) if sc.is_num(v))
                if len(written) == 2 and any(abs(a - b) > .1 * max(a, b) for a, b in zip(drawn, written)):
                    notes.append(f"{here[-1]['name']}: the written size is {written[1]:g} x {written[0]:g} m, but the drawn shape is "
                                 f"{drawn[1]:.3g} x {drawn[0]:.3g} m. Check which one is right.")
        cursor = max((z["x"] + z["w"] for z in here), default=-1) + 1
        base = min((z["y"] for z in here), default=0)
        for i, a in enumerate(here):
            for b in here[i + 1:]:
                x0, y0 = max(a["x"], b["x"]), max(a["y"], b["y"])
                x1, y1 = min(a["x"] + a["w"], b["x"] + b["w"]), min(a["y"] + a["d"], b["y"] + b["d"])
                if x1 - x0 > .3 and y1 - y0 > .3 and any(
                        wall_distance(a["poly"], *c) > .15 and wall_distance(b["poly"], *c) > .15 for c in grid(x0, y0, x1, y1, 20)):
                    notes.append(f"{a['name']} and {b['name']} overlap on the plan. Check their positions and sizes.")
        known = {z["id"] for z in here}
        missing = [z for z, _ in rows if z["id"] not in known]
        if missing and not here and not any(has(z, "x", "y") or z.get("length_m") or z.get("width_m") for z in missing):
            unmeasured.append((len(by_floor) - 1, f, missing))  # nothing measured on this floor
            continue
        loose = [z for z in missing if not has(z, "x", "y")]
        cols = cells(len(loose))[0] if loose else 1
        left, placed, deep = cursor, 0, 0
        for z in missing:
            w, d = z.get("length_m") or ROOM[0], z.get("width_m") or ROOM[1]
            if has(z, "x", "y"):
                x, y = z["x"], z["y"]
            else:
                if placed and placed % cols == 0:  # next row of the block
                    cursor, base, deep = left, base + deep, 0
                x, y = cursor, base
                cursor += w
                deep = max(deep, d)
                placed += 1
            here.append(room(z, f["id"], [(x, y), (x + w, y), (x + w, y + d), (x, y + d)], True))
        if missing:
            notes.append(f"{f.get('name') or f['id']}: position or size not in the survey for {', '.join(z.get('name') or z['id'] for z in missing)}. "
                         f"The drawing shows {'approximate rooms' if len(missing) > 1 else 'an approximate room'}.")
    measured = [(i, rooms) for i, rooms in enumerate(by_floor) if any(not z["approx"] for z in rooms)]
    for i, f, missing in unmeasured:
        near = [m for m in measured if buildings[data["floors"][m[0]]["id"]] == buildings[f["id"]]]
        # Split the outline of the nearest measured floor, so a tower does not shrink to a stack of small boxes.
        _, base = min(near, key=lambda m: abs(m[0] - i), default=(0, None))
        base = [z for z in base or [] if not z["approx"]]
        x, y = min((z["x"] for z in base), default=0), min((z["y"] for z in base), default=0)
        w, d = (max(z["x"] + z["w"] for z in base) - x, max(z["y"] + z["d"] for z in base) - y) if base else (None, None)
        cols, rows = cells(len(missing), w, d)
        w, d = (w / cols, d / rows) if base else ROOM
        for n, z in enumerate(missing):
            x0, y0 = x + n % cols * w, y + n // cols * d
            by_floor[i].append(room(z, f["id"], [(x0, y0), (x0 + w, y0), (x0 + w, y0 + d), (x0, y0 + d)], True))
        notes.append(f"{f.get('name') or f['id']}: no room was measured on this floor, so the drawing shows "
                     + ("the outline of the nearest measured floor." if base else "approximate rooms."))
    for rooms in by_floor:
        zones += rooms

    def outline(fid):
        zs = [z for z in zones if z["floor"] == fid] or zones
        if not zs:
            return {"x": 0, "y": 0, "w": 20, "d": 15}
        x, y = min(z["x"] for z in zs), min(z["y"] for z in zs)
        return {"x": x, "y": y, "w": max(z["x"] + z["w"] for z in zs) - x, "d": max(z["y"] + z["d"] for z in zs) - y}

    floors, above, height = [], {}, {}
    for f in sorted(data["floors"], key=lambda f: f["id"] in parent):  # full floors first, then the mezzanines inside them
        up, name = parent.get(f["id"]), buildings[f["id"]]
        missing = [n for n, v in (("height", f.get("height_m")), ("elevation", f.get("elevation_m"))) if v is None]
        if missing:
            notes.append(f"{f.get('name') or f['id']}: floor {' and '.join(missing)} not in the survey, so the drawing assumes a value.")
        if up:
            base, tall = height[up["id"]]
            e = base + tall * .55 if f.get("elevation_m") is None else f["elevation_m"]
            h = f.get("height_m") or max(1, base + tall - e)
        else:  # each building starts at ground level
            h, e = f.get("height_m") or FLOOR_H, f.get("elevation_m")
            e = above.get(name, 0) if e is None else e
            above[name] = e + h
        height[f["id"]] = (e, h)
        floors.append({"id": f["id"], "name": f.get("name") or f["id"], "elev": e, "h": h, "building": name,
                       "inside": up["id"] if up else None, "dx": 0, **outline(f["id"])})
    order = list(dict.fromkeys(buildings.values()))
    levels = {n: sorted({f["elev"] for f in floors if f["building"] == n and not f["inside"]}) for n in order}
    for f in floors:
        f["level"] = levels[f["building"]].index(height[f["inside"]][0] if f["inside"] else f["elev"])
    placed, moved = [], []
    for name in order:  # buildings measured on one site plan keep their places; the others stand side by side
        own = [f for f in floors if f["building"] == name]
        x0, y0 = min(f["x"] for f in own), min(f["y"] for f in own)
        x1, y1 = max(f["x"] + f["w"] for f in own), max(f["y"] + f["d"] for f in own)
        if any(x0 < c and x1 > a and y0 < d and y1 > b for a, b, c, d in placed):
            shift = max(p[2] for p in placed) + BUILDING_GAP - x0
            x0, x1 = x0 + shift, x1 + shift
            moved.append(name or "Other areas")
            for f in own:
                f["dx"] = shift
        placed.append((x0, y0, x1, y1))
    if moved:
        notes.append(f"{', '.join(moved)}: position on the site not in the survey, so the drawing places "
                     f"{'it' if len(moved) == 1 else 'them'} beside the other buildings.")
    floors.sort(key=lambda f: (order.index(f["building"]), f["elev"]))
    return floors, zones


def render(model):
    # "<" is escaped so survey text can never close the script tag.
    parts = {"__TITLE__": html.escape(model["site"]["name"] + " - 3D view"),
             "__MODEL__": json.dumps(model, ensure_ascii=False).replace("<", "\\u003c"),
             "__THREE__": (ASSETS / "three.bundle.min.js").read_text(encoding="utf-8")}
    page = (ASSETS / "viewer.template.html").read_text(encoding="utf-8")
    return re.sub("|".join(parts), lambda m: parts[m.group()], page)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("survey")
    ap.add_argument("-o", "--output", default="digital-twin-3d.html")
    ap.add_argument("--profile", help="company settings; company-profile.json beside the survey is used if it exists")
    ap.add_argument("--readings", help="CSV with tag, value and optional time and unit columns")
    args = ap.parse_args()
    data = sc.load(args.survey)
    sc.report_checks(data)
    if not data["floors"]:
        raise SystemExit("survey.json has no floors. Add at least one floor, and a zone for each room with equipment.")
    readings = None
    if args.readings:
        rows, known = read_csv(args.readings), {p["tag"] for p in data["points"]}
        readings = {"file": Path(args.readings).name, "rows": [r for r in rows if r[0] in known]}
        unknown = sorted({r[0] for r in rows} - known)
        print(f"Readings: {len(readings['rows'])} rows for {len({r[0] for r in readings['rows']})} of {len(known)} points")
        if unknown:
            print("Readings skipped, tag not in the survey:", ", ".join(unknown))
    model = build(data, readings)
    look = house_style.load(args.survey, args.profile, data["project"], "3d")
    model["site"]["company"] = house_style.line(look)
    if look.get("logo"):
        logo = Path(look["logo"])
        kind = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg"}.get(logo.suffix.lower())
        if kind and logo.stat().st_size <= 500_000:
            model["site"]["logo"] = f"data:image/{kind};base64," + base64.b64encode(logo.read_bytes()).decode()
        else:
            print("WARNING the logo is left out of the page. Use a PNG or JPG file under 500 KB.")
    Path(args.output).write_text(render(model), encoding="utf-8")
    items = model["equipment"] + model["points"]
    print(f"Wrote {args.output}: {len(model['floors'])} floors, {len(model['zones'])} rooms, {len(model['equipment'])} equipment and panels, "
          f"{len(model['points'])} devices")
    print("Approximate:", sc.compress_tags(i["id"] for i in items if i["approx"]) or "none")
    print("Listed but not drawn:", sc.compress_tags(i["id"] for i in items if not i["floor"]) or "none")


if __name__ == "__main__":
    main()
