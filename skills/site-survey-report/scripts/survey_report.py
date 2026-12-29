#!/usr/bin/env python3
"""Check survey.json, or build a Word site survey report from it.

Usage: python3 survey_report.py survey.json --check
       python3 survey_report.py survey.json report.docx
"""
import argparse
import io
import pathlib
import re
import sys

import flow_diagram
import house_style
import pdf_out
import survey_common as sc

NAMES = {"electrical": "Electrical", "water": "Water", "hvac": "HVAC", "air_quality": "Air quality", "other": "Other"}
ORDER = {"high": 0, "medium": 1, "low": 2}


def open_data(warnings):
    """Group the checks in plain words, so one gap across ten devices is one line."""
    kinds = (("status (new or existing)", "New or existing not confirmed"), ("no points", "Signals not listed yet"),
             ("no cable recorded", "Cable not recorded"), ("cable length", "Cable length not measured"),
             ("no panel assigned", "Panel not chosen"), ("no zone", "Room not recorded"), ("no protocol", "Protocol not recorded"))
    groups, other = {}, []
    for w in warnings:
        who, _, what = w.partition(": ")
        name = next((n for key, n in kinds if key in what), None)
        if name:
            groups.setdefault(name, []).append(who.split()[-1])
        else:
            other.append(w[0].upper() + w[1:])
    return [f"{n}: {sc.compress_tags(t)}" for n, t in groups.items()] + other


IMAGES = (".jpg", ".jpeg", ".png", ".heic", ".webp")
METER = r"\bmeters?\b|analy[sz]er"


def texts(data):
    """[(where, text)] for everything a person wrote in sentences."""
    p = data["project"]
    out = [(f"project {k}", p[k]) for k in ("summary", "scope") if p.get(k)]
    out += [("assumption", t) for t in data["design"].get("assumptions") or []]
    for name, keys in (("findings", ("location", "observation", "evidence", "recommendation")), ("gaps", ("item", "why_it_matters", "action"))):
        out += [(f"{name}[{i}]", ". ".join(str(r[k]) for k in keys if r.get(k))) for i, r in enumerate(data[name])]
    for name in ("zones", "assets", "panels", "devices"):
        out += [(str(r.get("tag") or r.get("id")), str(r["notes"])) for r in data[name] if r.get("notes")]
    return [(w, str(t)) for w, t in out]


NOTE = (r"\b(TODO|TBC|TBD|FIXME|XXX|lorem ipsum|check this|ask (?:him|her|them) again|not sure|filecite|turn\d+(?:file|search|view)\d+|as an ai|uploaded photo(?:graph)?s|prior material"
        r"|to be (?:clarified|confirmed|decided|checked|determined|advised|finali[sz]ed|verified))\b|\?\?")
STATES = {"new": "new", "proposed": "new", "additional": "new", "existing": "existing"}


def singular(text):
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in re.findall(r"[a-z0-9]+", str(text).lower())]


def wrong_totals(text, kinds):
    """Counts in a sentence that differ from the device list. '12 water meters' also covers 'Hot water flow meter'."""
    out = []
    heads = {singular(k)[-1] for k in kinds if singular(k)}
    if not heads:
        return out
    rx = rf"(?<![\w./-])(\d+)\s+(?:x\s+|nos?\.?\s+(?:of\s+)?)?((?:[a-z-]+\s+){{0,5}}?(?:{'|'.join(map(re.escape, sorted(heads)))})s?)\b(?!\s+(?:meters?|sensors?|panels?)\b)"
    for m in re.finditer(rx, text, re.I):
        words = singular(m[2])
        want = next((STATES[w] for w in words if w in STATES), None)
        words = [w for w in words if w not in STATES]
        if words in (["meter"], ["metre"]):
            continue  # more likely a distance
        fits = {k: sum(1 for d in rows if want in (None, d.get("status"))) for k, rows in kinds.items() if set(words) <= set(singular(k))}
        exact = [n for k, n in fits.items() if singular(k) == words]
        if fits and int(m[1]) not in (sum(fits.values()), *exact):
            parts = f" ({', '.join(f'{k} {n}' for k, n in fits.items())})" if len(fits) > 1 else ""
            out.append((" ".join(m[0].split()), f"{sum(fits.values())}{parts}"))
    return out


def asset_totals(data):
    """'20 AHUs' in the summary or scope against the list of assets, by name and by type."""
    out, sets = [], []
    for a in data["assets"]:
        if str(a.get("type") or "").lower() == "pipe":
            continue
        texts_ = [re.sub(r"\([^)]*\)|[\s#-]*\d+[a-z]?$", "", str(a.get(k) or ""), flags=re.I) for k in ("name", "type")]
        sets.append([singular(t) for t in texts_ if singular(t)])
    heads = {w[-1] for s in sets for w in s}
    for key in ("summary", "scope"):
        text = str(data["project"].get(key) or "")
        for m in re.finditer(r"(?<![\w./-])(\d+)\s+((?:[a-z-]+\s+){0,3}?)([a-z]+)\b", text, re.I) if heads else ():
            words = singular(m[2] + m[3])
            words = [w for w in words if w not in STATES]
            if not words or words[-1] not in heads:
                continue
            have = sum(any(set(words) <= set(s) and words[-1] == s[-1] for s in row) for row in sets)
            if have and have != int(m[1]):
                out.append(f"project {key} says '{' '.join(m[0].split())}', but the asset list has {have}")
    return out


def missing_parts(data, written):
    """Questions about things a survey of this kind usually has. Silence in the notes is not proof that something is absent."""
    assets, devices, out = data["assets"], data["devices"], []
    wanted = [a for a in assets if a.get("monitor") is not False]
    every = " ".join([t for _, t in written] + [f"{sc.around(a)} {a.get('notes')}" for a in assets] + [sc.own_text(d) for d in devices]).lower()

    def named(rx, rows=assets):
        return [a["tag"] for a in rows if re.search(rx, f"{a.get('name')} {a.get('type')}", re.I)]
    units = [a for a in wanted if not sc.is_line(a)]
    air, towers, condenser = named(r"air[- ]cooled.*chiller"), named(r"cooling tower"), named(r"condenser (water )?pump")
    if condenser and not towers:
        out.append(f"{sc.compress_tags(condenser)}: condenser pumps are listed, but no cooling tower")
    if air and not named(r"water[- ]cooled.*chiller|condenser unit") and (towers or condenser):
        out.append(f"{sc.compress_tags(air)}: listed as air cooled, but the survey also has a cooling tower or condenser pump")
    chillers = [t for t in named(r"\bchillers?\b(?! room)", units) if not any(d.get("asset") == t and sc.is_electrical(d) for d in devices)]
    if chillers and devices:
        out.append(f"{sc.compress_tags(chillers)}: no power meter, so efficiency cannot be shown")
    levels = {d.get("asset") for d in devices if re.search(r"level", sc.own_text(d), re.I)}
    tanks = [t for t in named(r"\b(tank|sump)s?\b", [a for a in units if a.get("system") == "water"]) if t not in levels]
    if tanks and devices:
        out.append(f"{sc.compress_tags(tanks)}: no level sensor is recorded")
    shared = [a["tag"] for a in assets if re.search(r"tank|sump", f"{a.get('name')}", re.I) and re.search(r"\bfire\b", f"{a.get('name')} {a.get('notes')}", re.I)
              and re.search(r"domestic|daily|raw|drinking|flushing", f"{a.get('name')} {a.get('notes')}", re.I)]
    if shared:
        out.append(f"{sc.compress_tags(shared)}: fire reserve and daily water in one tank. Ask how the reserve is protected and whether a level alarm exists")
    ammonia = [a["tag"] for a in assets if re.search(r"ammonia|r-?717|\bnh3\b", f"{sc.around(a)} {a.get('notes')}", re.I)]
    if ammonia:
        topics = [name for name, rx in (("leak detectors", r"leak detect|gas detect|leak sensor|gas sensor"), ("machine room ventilation", r"ventilat|exhaust"), ("emergency stop outside the door", r"emergency stop|e-stop"),
                                        ("eye wash and shower", r"eye ?wash|safety shower"), ("doors to occupied rooms", r"door")) if not re.search(rx, every)]
        if topics:
            out.append(f"Ammonia plant: nothing is recorded about {', '.join(topics)}. Confirm with site safety, and add a gap until it is known")
        loose = [t for t in ammonia for a in assets if a["tag"] == t and re.search(r"\bTR\b|tons?\b", str(a.get("rating"))) and not a.get("rating_conditions")]
        if loose:
            out.append(f"{sc.compress_tags(loose)}: cooling capacity without suction and condensing temperature. Record rating_conditions, and never add such capacities together")
    by_tag = sc.index(assets)
    reuse = [a["tag"] for a in assets if re.search(r"treated (sewage|effluent|waste)|\bstp\b|\betp\b|sewage|effluent|reuse|recycled|recovered", f"{(by_tag.get(a.get('fed_by')) or {}).get('name')} {(by_tag.get(a.get('fed_by')) or {}).get('medium')}", re.I)
             and re.search(r"tank|boiler|food|process|kitchen|cooling|wash", f"{a.get('name')}", re.I)]
    if reuse:
        out.append(f"{sc.compress_tags(reuse)}: supplied with treated or reused water. Ask about product contact, cross-connection and a shared fire reserve")
    if re.search(r"\bcop\b|kw per tr|kw/tr", every) and not re.search(r"mass flow|coriolis|btu|thermal energy meter|chilled water flow", every):
        out.append("Efficiency (COP or kW per TR) is mentioned, but no flow or thermal energy meter gives the cooling side")
    if data["project"].get("site_type") == "hospital":
        zones = sc.index(data["zones"], "id")
        air_rooms = {d.get("zone") for d in devices if room_kind(d) == "air"}
        dp = {d.get("zone") for d in devices if room_kind(d) in ("positive", "negative", "pressure")}
        ask = [str(z.get("name") or t) for t, z in zones.items() if t in air_rooms - dp and re.search(r"isolation|operating|\bot\b|theatre|protective|steril|cssd|transplant|burns", str(z.get("name")), re.I)]
        if ask:
            out.append(f"Ask whether these rooms need a set pressure direction, since only air quality is measured: {', '.join(ask[:12])}" + (f" and {len(ask) - 12} more" if len(ask) > 12 else ""))
    return out


def boundary_checks(data):
    """Efficiency is wrong when the meters in the sum do not match the machines in the sum."""
    out, seen, assets, devices = [], {}, sc.index(data["assets"]), sc.index(data["devices"])
    for b in data["boundaries"]:
        name = b.get("name") or b.get("id")
        for t in b.get("meters") or []:
            if t in seen:
                out.append(f"Meter {t} is counted in both '{seen[t]}' and '{name}'")
            seen.setdefault(t, name)
            m = devices.get(t, {})
            text = f"{sc.own_text(m)} {m.get('notes')} {m.get('purpose')}"
            for other in data["boundaries"]:
                if other is not b:
                    named = [x for x in other.get("includes") or [] if sc.names_tag(x, text) or m.get("asset") == x]
                    if named:
                        out.append(f"Meter {t} is in '{name}', but it names {sc.compress_tags(named)} of '{other.get('name') or other.get('id')}'. The feeders may be swapped")
        groups = {assets[t].get("group") for t in b.get("includes") or [] if t in assets} - {None, ""}
        excluded = " ".join(str(x) for x in b.get("excludes") or [])
        lost = [a["tag"] for a in data["assets"] if a.get("group") in groups and a["tag"] not in (b.get("includes") or [])
                and re.search(r"compressor|fan|pump|condenser|chiller|blower", f"{a.get('name')} {a.get('type')}", re.I) and not sc.names_tag(a["tag"], excluded)]
        if lost:
            out.append(f"'{name}' leaves out {sc.compress_tags(lost)}. Include them, or write in 'excludes' why not")
        if not b.get("meters"):
            out.append(f"'{name}' has no meter, so its energy use cannot be known")
    return out


def room_kind(d):
    """air, positive, negative or pressure for a room sensor, else None."""
    text = f"{sc.own_text(d)} {d.get('purpose') or ''}"
    if re.search(r"\b(dp|pressure)\b", text, re.I) and (d.get("system") == "air_quality" or re.search(r"room|positive|negative|isolation", text, re.I)) and not re.search(r"duct|filter|pipe|water|pump", text, re.I):
        return "positive" if re.search(r"positive", text, re.I) else "negative" if re.search(r"negative", text, re.I) else "pressure"
    if d.get("system") == "air_quality" and re.search(r"air[ -]quality|\biaq\b|humidity|co\s?2|\bpm\s?\d|voc", text, re.I) and not re.search(r"duct|outdoor|stack|leak", text, re.I):
        return "air"
    return None


def action_text(d):
    """What happens at this measuring point."""
    if d.get("covered_by"):
        return f"Covered by {d['covered_by']}"
    if d.get("source") == "calculated":
        return "Calculated" + (f": {d['formula']}" if d.get("formula") else "")
    if d.get("replaces"):
        return f"Replace {d['replaces']}"
    if d.get("action"):
        return {"integrate_or_replace": "Integrate, or replace if it has no output"}.get(d["action"], d["action"].capitalize())
    return {"new": "Install", "existing": "Integrate"}.get(d.get("status"), "Decide")


def water_nodes(data):
    """[(asset, supplied from, meters in, supplies, meters out, can the balance be closed)] along the water path."""
    assets = [a for a in data["assets"] if a.get("system") == "water"]
    by_tag, old = sc.index(assets), sc.replaced(data)
    meters = [d for d in data["devices"] if re.search(METER, str(d.get("description")), re.I) and not sc.is_electrical(d) and d["tag"] not in old]

    def on(tag, side):
        other = r"outlet|out of|leaving|discharge" if side == "in" else r"inlet|into|incoming|feed"
        return [m["tag"] for m in meters if m.get("asset") == tag and not re.search(other, f"{sc.own_text(m)} {m.get('notes')} {m.get('purpose')}", re.I)]
    out = []
    for a in assets:
        kids = [k["tag"] for k in assets if k.get("fed_by") == a["tag"]]
        if a.get("fed_by") not in by_tag and not kids:
            continue
        feeds_in, source = on(a["tag"], "in"), a.get("fed_by")
        while not feeds_in and source in by_tag and sum(k.get("fed_by") == source for k in assets) == 1:
            feeds_in, source = on(source, "in"), by_tag[source].get("fed_by")  # the same water, metered one step earlier
        own_out = [m["tag"] for m in meters if m.get("asset") == a["tag"] and re.search(r"outlet|out of|leaving|discharge", f"{sc.own_text(m)} {m.get('notes')} {m.get('purpose')}", re.I)]
        branch = {k: on(k, "in") for k in kids}
        outs = own_out + [t for ts in branch.values() for t in ts]
        blind = [] if own_out else [k for k, ts in branch.items() if not ts]
        state = (("End use" if feeds_in else "End use, not metered") if not kids else
                 f"Same flow as {kids[0]}" if len(kids) == 1 and blind and feeds_in else "Yes" if feeds_in and not blind else
                 "No: " + " and ".join(x for x in ("the supply is not metered" if not feeds_in else "", f"{sc.compress_tags(blind)} not metered" if blind else "") if x))
        out.append((a, a.get("fed_by") if a.get("fed_by") in by_tag else "Source", feeds_in, kids, outs, state))
    return out


def same_room(short, long):
    """'Room 12' and 'ECG room 12' or 'Room 12 (ECG)' may be one room. 'Ward 2 store' is not Ward 2."""
    a, b = singular(short), singular(long)
    if len(a) >= len(b) or not any(w.isdigit() for w in a):
        return False
    return b[-len(a):] == a or (a[0] == "room" and b[:len(a)] == a and not set(b) & {"toilet", "store", "bath", "bathroom", "lobby", "balcony", "corridor"})


def circuit_rating(d, host, shared):
    """Breaker of the circuit a meter measures. The device's own text wins: a panel's breaker is its incomer, not its feeders."""
    text = f"{d.get('spec') or ''}; {d.get('description') or ''}"
    found = [m for m in re.finditer(r"(?<![\w./-])(\d+(?:\.\d+)?)\s?(?:A|amps?|amperes?)\b(?!\s*(?:CTs?\b|/|to\b|-\s?\d))", text, re.I)]
    word = r"circuit|breaker|feeder|incomer|\bmccb\b|\bacb\b|\bmcb\b|\brated\b"
    named = [m for m in found if re.match(rf"\s*(?:\w+\s+)?(?:{word})", text[m.end():], re.I) or re.search(rf"(?:{word})\W*(?:rating\W*)?$", text[:m.start()], re.I)]
    values = list(dict.fromkeys(f"{float(m[1]):g} A" for m in named or found if named or float(m[1]) > 5))
    if values:
        return " or ".join(values)
    if not host.get("breaker_a") or shared or re.search(r"outgoing|feeder", f"{text} {d.get('notes')}", re.I):
        return None
    return f"{host['breaker_a']:g} A"


def ratings(data):
    """{tag: breaker rating or None} for the electrical meters."""
    assets = sc.index(data["assets"])
    meters = [d for d in data["devices"] if sc.is_electrical(d) and re.search(METER, str(d.get("description")), re.I)]
    hosts = [d.get("asset") for d in meters]
    return {d["tag"]: circuit_rating(d, assets.get(d.get("asset"), {}), hosts.count(d.get("asset")) > 1) for d in meters}


def consistency(data, folder):
    """Questions about places where the survey seems to disagree with itself. A person decides which side is right."""
    out, written = [], texts(data)
    # Totals in the text against the list of devices
    kinds = {}
    for d in data["devices"]:
        kinds.setdefault(" ".join(str(d.get("description") or "").lower().split()), []).append(d)
    for where, text in written:
        out += [f"{where} says '{said}', but the device list has {have}" for said, have in wrong_totals(text, {k: v for k, v in kinds.items() if k})]
    out += asset_totals(data)
    # One pipe, one size
    sizes = {}
    assets = sc.index(data["assets"])
    for a in data["assets"]:
        if a.get("pipe_dn_mm"):
            sizes.setdefault(a["tag"], {})[f"{a['pipe_dn_mm']:g}"] = f"DN{a['pipe_dn_mm']:g} ({a['tag']})"
    for d in data["devices"]:
        for n, said in list(sc.pipe_sizes(f"{d.get('description')} {d.get('spec')}").items())[:1]:
            own = d.get("asset") if (assets.get(d.get("asset")) or {}).get("pipe_dn_mm") else d["tag"]
            sizes.setdefault(own, {}).setdefault(n, f"{said} ({d['tag']})")
    known = [r["tag"] for n in ("assets", "devices", "panels") for r in data[n]]
    for where, text in written:
        dn = sc.pipe_sizes(text)
        named = [t for t in known if sc.names_tag(t, text)] if dn else []
        if len(named) == 1 and len(dn) == 1:
            n, said = dn.popitem()
            sizes.setdefault(named[0], {}).setdefault(n, f"{said} ({where})")
    out += [f"{tag}: more than one pipe size, " + " and ".join(s.values()) for tag, s in sizes.items() if len(s) > 1]
    # One room, one place, one bed count
    floors, rooms = sc.index(data["floors"], "id"), {}
    for z in data["zones"]:
        rooms.setdefault(" ".join(str(z.get("name") or z["id"]).lower().split()), []).append(z)
    for rows in rooms.values():
        if len(rows) > 1:
            places = ", ".join(str(floors[z["floor"]].get("name", z["floor"])) for z in rows)
            out.append(f"Room '{rows[0].get('name') or rows[0]['id']}' is listed {len(rows)} times ({places}). Check that it is not counted twice")
    for i, a in enumerate(data["zones"]):
        for b in data["zones"][i + 1:]:
            x, y = sorted((str(z.get("name") or z["id"]) for z in (a, b)), key=lambda n: len(singular(n)))
            if a["floor"] == b["floor"] and same_room(x, y):
                out.append(f"'{x}' and '{y}' on {floors[a['floor']].get('name', a['floor'])} may be the same room. Check that it is not counted twice")
    names = sorted(rooms, key=len, reverse=True)
    beds = {}
    for z in data["zones"]:
        own = re.search(r"(\d+)[ -]?beds?\b", f"{z.get('name')} {z.get('notes')}", re.I)
        if own:
            beds.setdefault(" ".join(str(z.get("name") or z["id"]).lower().split()), set()).add(own[1])
    for _, text in written:
        for part in re.split(r"[.;\n]", text):
            m = re.search(r"(\d+)[ -]?beds?\b", part, re.I)
            room = next((n for n in names if re.search(rf"(?<!\w){re.escape(n)}(?!\w)", part.lower())), None) if m else None
            if room:
                beds.setdefault(room, set()).add(m[1])
    out += [f"Room '{r}' has more than one bed count: {', '.join(sorted(n, key=int))}" for r, n in beds.items() if len(n) > 1]
    # Tags that the text uses but no list defines
    known_low = {t.lower() for t in known} | {str(z["id"]).lower() for z in data["zones"]}
    stems = {m[1].lower() for m in (re.fullmatch(r"(.*?[-_])\d+", t) for t in known) if m}
    for where, text in written:
        found = {f"{m[1]}{m[2]}" for m in re.finditer(r"(?<![\w-])([A-Za-z][\w]*[-_])(\d+)(?![\w-])", text) if m[1].lower() in stems}
        for stem, a, b, width in sc.tag_ranges(text):
            if stem in stems and b - a < 1000:
                found |= {f"{stem.upper()}{n:0{width}}" for n in range(a, b + 1)}
        lost = sorted(t for t in found if t.lower() not in known_low)
        if lost:
            out.append(f"{where} names {sc.compress_tags(lost)}, which no list defines")
    # Notes to self
    notes = {}
    for where, text in written + [(d["tag"], str(d["spec"])) for d in data["devices"] if d.get("spec")]:
        m = re.search(NOTE, text, re.I)
        if m:
            notes.setdefault(m[0].lower() if len(m[0]) > 4 else m[0], []).append(where)
    for note, places in notes.items():
        places = list(dict.fromkeys(places))
        out.append(f"{sc.compress_tags(places)} still {'holds' if len(places) == 1 else 'hold'} a working note: '{note}'")
    for where, text in written:
        m = re.search(r"\b([a-z]{2,})\s+\1\b", text, re.I)
        if m and m[1].lower() not in ("that", "had"):
            out.append(f"{where} has a doubled word: '{m[0]}'")
        if re.search(r"\b(?:[0-9a-f]{16}|(?:[0-9a-f]{2}[:-]){7}[0-9a-f]{2})\b", text, re.I):
            out.append(f"{where} seems to hold a device ID or key. Leave it out of the report")
        if re.search(r"(cannot|can not|can't|not possible to) (be )?(fit|install)", text, re.I):
            blocked = [d["tag"] for d in data["devices"] if d.get("status") == "new" and sc.names_tag(d["tag"], text)]
            if blocked:
                out.append(f"{where} says that {sc.compress_tags(blocked)} cannot be fitted, but the device list still has it as new")
        if data["project"].get("control_scope") in (None, "", "monitor", "advise") and re.search(
                r"automatic(ally)? (control|start|stop|adjust|optimi|switch|reset)|will (control|switch|shut)", text, re.I):
            out.append(f"{where} speaks of automatic control, but the project is for monitoring. Set control_scope, or change the text")
    # A meter that is already there gets bought twice
    old, by_host = sc.replaced(data), {}
    for d in data["devices"]:
        if d.get("asset") and re.search(METER, str(d.get("description")), re.I) and d["tag"] not in old and not d.get("replaces") and not sc.not_a_device(d):
            by_host.setdefault((d["asset"], sc.is_electrical(d)), {}).setdefault(d.get("status"), []).append(d["tag"])
    for (host, _), kinds_ in by_host.items():
        if kinds_.get("new") and kinds_.get("existing"):
            out.append(f"{host} already has {sc.compress_tags(kinds_['existing'])}, and {sc.compress_tags(kinds_['new'])} is new. Say 'replaces', or check that both are needed")
    out += boundary_checks(data) + missing_parts(data, written)
    # Photos taken but never used
    used = {pathlib.PurePosixPath(p["file"].replace("\\", "/")).stem.lower() for n in ("zones", "assets", "devices", "findings") for r in data[n] for p in r.get("photos") or []}
    shots = sorted(f.name for f in (folder / "photos").glob("*") if f.suffix.lower() in IMAGES) if (folder / "photos").is_dir() else []
    spare = [s for s in shots if pathlib.PurePosixPath(s).stem.lower() not in used]  # a copy may have another ending
    if spare:
        out.append(f"{len(spare)} of {len(shots)} photos are not used in the survey: {', '.join(spare[:10])}" + (" and more" if len(spare) > 10 else ""))
    # A schedule that is only half filled
    meters = [d for d in data["devices"] if d.get("status") != "existing" and not sc.not_a_device(d) and re.search(METER, str(d.get("description")), re.I)]
    bare = [d["tag"] for d in meters if not d.get("purpose") or not d.get("priority")]
    if bare:
        out.append(f"Purpose or priority missing in the metering schedule: {sc.compress_tags(bare)}")
    rated = ratings(data)
    unknown = [d["tag"] for d in meters if d["tag"] in rated and not rated[d["tag"]]]
    if unknown:
        out.append(f"Breaker rating of the measured circuit is not recorded: {sc.compress_tags(unknown)}. Write it in the device spec, because it sets the CT ratio")
    return list(dict.fromkeys(out))


def picture(path):
    """Return the photo as a small JPEG with no location or camera data."""
    from PIL import Image, ImageOps
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((1400, 1400))
        clean = Image.new("RGB", im.size)
        clean.paste(im)
    out = io.BytesIO()
    clean.save(out, "JPEG", quality=82)
    out.seek(0)
    return out, clean.size


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("survey")
    ap.add_argument("output", nargs="?")
    ap.add_argument("--check", action="store_true", help="only check the survey file")
    ap.add_argument("--profile", help="company settings; company-profile.json beside the survey is used if it exists")
    ap.add_argument("--pdf", action="store_true", help="also save a PDF beside the document. Needs LibreOffice")
    a = ap.parse_args()
    data = sc.load(a.survey)
    warnings = sc.report_checks(data)
    questions = consistency(data, pathlib.Path(a.survey).resolve().parent)
    for q in questions:
        print("CHECK  ", q, file=sys.stderr)
    if a.check:
        print(f"No errors, {len(warnings)} warning(s), {len(questions)} place(s) to compare")
        return
    if not a.output:
        ap.error("give an output .docx path, or use --check")
    try:
        from docx import Document
        from docx.oxml import OxmlElement
        from docx.shared import Cm, Pt
    except ImportError:
        sys.exit("python-docx is needed: pip install python-docx")

    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2)
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = "Calibri", Pt(10.5)
    house_style.word(doc, house_style.load(a.survey, a.profile, data["project"], "report"))

    def table(headers, rows, widths, drop=()):
        """Columns named in 'drop' are left out when no row has a value there. Their width goes to the widest column."""
        for h in drop:
            i = headers.index(h)
            if not any(r[i] not in (None, "", "-") for r in rows):
                spare = widths[i]
                headers, widths, rows = headers[:i] + headers[i + 1:], widths[:i] + widths[i + 1:], [list(r)[:i] + list(r)[i + 1:] for r in rows]
                widths[widths.index(max(widths))] += spare
        t = doc.add_table(rows=1, cols=len(headers), style="Light Grid Accent 1")
        t.autofit = False
        for c, h in zip(t.rows[0].cells, headers):
            c.text = h
        t.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
        for r in rows:
            row = t.add_row()
            row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
            for c, v in zip(row.cells, r):
                c.text = "Not recorded" if v in (None, "") else str(v)
        for col, w in zip(t.columns, widths):
            col.width = Cm(w)
        for row in t.rows:
            for c, w in zip(row.cells, widths):
                c.width = Cm(w)
                for p in c.paragraphs:
                    p.paragraph_format.space_after = Pt(2)
                    for run in p.runs:
                        run.font.size = Pt(9)
        doc.add_paragraph()

    pr = data["project"]
    zones, floors = sc.index(data["zones"], "id"), sc.index(data["floors"], "id")

    def place(item):
        z = zones.get(item.get("zone"))
        return ", ".join(dict.fromkeys(str(x) for x in (z.get("name", z["id"]), floors[z["floor"]].get("name", z["floor"])))) if z else None

    doc.add_heading(pr.get("name") or "Site survey report", 0)
    if pr.get("example"):
        doc.add_paragraph("Made-up example data. Not a real site.")
    table(["Item", "Detail"], [["Client", pr.get("client")], ["Site", pr.get("site")],
                               ["Site type", ", ".join(x for x in (str(pr.get("site_type") or "").replace("_", " ").capitalize(),
                                                              str(pr.get("site_subtype") or "")) if x)],
                               ["Survey date", pr.get("survey_date")], ["Surveyor", pr.get("surveyor")],
                               ["Use of the system", sc.control_text(data)]] + [[k, v] for k, v in (("Revision", pr.get("revision")), ("Based on", "; ".join(map(str, pr.get("sources") or [])))) if v],
          [4, 13])

    findings = sorted(data["findings"], key=lambda f: ORDER.get(f.get("priority"), 3))
    doc.add_heading("Summary", 1)
    if pr.get("summary"):
        doc.add_paragraph(pr["summary"])
    high = [f for f in findings if f.get("priority") == "high"]
    pipes = {x["tag"] for x in data["assets"] if str(x.get("type") or "").lower() == "pipe"}
    counts = f"The survey recorded {len(data['assets']) - len(pipes)} assets, {len(findings)} findings ({len(high)} high priority) and {len(data['gaps'])} open gaps."
    doc.add_paragraph(counts)
    act_now = [f for f in findings if f.get("urgent", f.get("priority") == "high")]
    if act_now:
        doc.add_paragraph("Act on these now:")
    for f in act_now:
        doc.add_paragraph(f"{f.get('location') or 'Location not recorded'}: {'. '.join(str(f[k]).rstrip('.') for k in ('observation', 'recommendation') if f.get(k))}.", style="List Bullet")

    doc.add_heading("Scope and limits", 1)
    doc.add_paragraph(pr.get("scope") or "The scope was not recorded.")
    for t in pr.get("access_limits") or []:
        doc.add_paragraph(f"Access limit: {t}", style="List Bullet")
    for t in data["design"].get("assumptions") or []:
        doc.add_paragraph(str(t), style="List Bullet")

    aside = {}
    for x in data["assets"]:
        if x.get("monitor") is False:
            aside.setdefault(re.sub(r"[\s#-]*\d+[a-z]?$", "", str(x.get("name") or x["tag"]), flags=re.I), []).append(x["tag"])
    if aside:
        doc.add_paragraph("Recorded on site, but not part of this project: " + "; ".join(f"{k} ({sc.compress_tags(v)})" for k, v in aside.items()) + ".")

    doc.add_heading("Areas surveyed", 1)
    table(["Area", "Floor", "Size (m)"],
          [[z.get("name", z["id"]), floors[z["floor"]].get("name", z["floor"]),
            "Not rectangular" if z.get("polygon") else f"{z['length_m']:g} x {z['width_m']:g}" if sc.is_num(z.get("length_m")) and sc.is_num(z.get("width_m")) else None]
           for z in data["zones"]], [7, 6, 4])

    old, by_tag, assets_by = sc.replaced(data), sc.index(data["devices"]), sc.index(data["assets"])
    schedule = [d for d in data["devices"] if re.search(METER, str(d.get("description")), re.I) and d["tag"] not in old]
    rooms = [d for d in data["devices"] if d not in schedule and d.get("status") != "existing" and d.get("zone") and room_kind(d)]
    if not any(room_kind(d) != "air" for d in rooms):
        rooms = []  # one kind of sensor reads better as a line per floor
    listed_later = {d["tag"] for d in schedule + rooms}

    def equipment(items):
        table(["Tag", "Asset", "Location", "Make and model", "Rating", "Integration", "Condition", "Notes"],
              [[x["tag"], x.get("name"), place(x), " ".join(str(v) for v in (x.get("make"), x.get("model")) if v),
                ", at ".join(str(v) for v in (x.get("rating"), x.get("rating_conditions")) if v), x.get("integration"),
                x.get("condition") if x.get("condition") != "unknown" else None,
                ". ".join(n.rstrip(".") for n in (x.get("notes"), "Recorded only" if x.get("monitor") is False else None) if n) or "-"] for x in items],
              [1.9, 2.6, 2.8, 2, 1.8, 1.7, 2.1, 2.1], ["Make and model", "Rating", "Integration", "Condition", "Notes"])

    def instruments(items):
        same = {}
        for x in items:
            same.setdefault((x.get("description"), x.get("spec"), place(x), action_text(x), x.get("purpose")), []).append(x["tag"])
        table(["Tag", "Qty", "Device", "Specification", "Location", "Action", "Purpose"],
              [[sc.compress_tags(tags), len(tags), *key] for key, tags in same.items()], [2.4, 1.6, 2.8, 3.2, 2.8, 1.8, 2.4], ["Purpose"])

    groups = list(dict.fromkeys(str(x["group"]) for x in data["assets"] + data["devices"] if x.get("group")))
    for g in groups:
        doc.add_heading(g, 1)
        assets = [x for x in data["assets"] if x.get("group") == g and x["tag"] not in pipes]
        devices = [x for x in data["devices"] if x["tag"] not in old and (x.get("group") or assets_by.get(x.get("asset"), {}).get("group")) == g]
        if assets:
            doc.add_heading("Equipment", 2)
            equipment(assets)
        if devices:
            doc.add_heading("Instruments", 2)
            instruments(devices)
        inside = {x["tag"] for x in assets}
        for b in data["boundaries"]:
            if inside & set(b.get("includes") or []):
                doc.add_paragraph(f"Energy boundary: {b.get('name') or b.get('id')}, measured by {sc.compress_tags(b.get('meters') or []) or 'no meter yet'}.")
    if any(not x.get("group") for x in data["assets"]) or any(not x.get("group") for x in data["devices"]):
        doc.add_heading("Other systems" if groups else "Systems", 1)
    for system in sc.SYSTEMS:
        assets = [x for x in data["assets"] if (x.get("system") or "other") == system and not x.get("group") and x["tag"] not in pipes]
        devices = [x for x in data["devices"] if (x.get("system") or "other") == system and x["tag"] not in listed_later and x["tag"] not in old
                   and not (x.get("group") or assets_by.get(x.get("asset"), {}).get("group"))]
        if not assets and not devices:
            continue
        doc.add_heading(NAMES[system], 2)
        if assets:
            equipment(assets)
        if devices:
            doc.add_paragraph("Sensors, controls and interfaces" + (". Meters and room sensors have their own schedules below." if listed_later else ""))
            instruments(devices)

    nodes = water_nodes(data)
    pictures = []
    for system in ("water", "electrical"):
        chosen = [x for x in data["assets"] if x.get("system") == system]
        try:
            got = flow_diagram.draw(chosen, schedule)
        except ImportError:
            got = None
        if got:
            pictures.append((system, *got))

    def diagram(system):
        for name, image, (w, h) in pictures:
            if name == system:
                scale = min(17 / w, 20 / h)
                doc.add_picture(image, width=Cm(w * scale))
                doc.add_paragraph("Drawn from the same data as the tables.")

    if len(nodes) > 1:
        doc.add_heading("Water flow and balance", 1)
        doc.add_paragraph("What goes into each point should equal what comes out. Where a flow is not metered, a loss cannot be seen.")
        diagram("water")
        table(["Point", "Supplied from", "Metered in", "Supplies", "Metered out", "Can it be balanced?"],
              [[f"{x['tag']} {x.get('name') or ''}", src, sc.compress_tags(i) or "-", sc.compress_tags(kids) or "-", sc.compress_tags(o) or "-", state]
               for x, src, i, kids, o, state in nodes], [4, 2.4, 2.4, 2.6, 2.4, 3.2])
    if any(n == "electrical" for n, *_ in pictures):
        doc.add_heading("Electrical supply", 1)
        diagram("electrical")
    if data["boundaries"]:
        doc.add_heading("Energy boundaries", 1)
        doc.add_paragraph("An efficiency figure is right only when its meters cover exactly these machines.")
        table(["Boundary", "Machines", "Meters", "Left out, and why", "State"],
              [[b.get("name") or b.get("id"), sc.compress_tags(b.get("includes") or []), sc.compress_tags(b.get("meters") or []),
                "; ".join(map(str, b.get("excludes") or [])) or "-", b.get("status")] for b in data["boundaries"]], [3.6, 4.2, 3.2, 4, 2])

    doc.add_heading("Findings and recommendations", 1)
    if findings:
        table(["Priority", "Location", "Observation", "Evidence", "Recommendation"],
              [[(f.get("priority") or "").capitalize(), f.get("location"), f.get("observation"), f.get("evidence"), f.get("recommendation")]
               for f in findings], [1.9, 3.1, 3.8, 3.6, 4.6])
    else:
        doc.add_paragraph("No findings were recorded.")

    sensors = [d for d in data["devices"] if d not in schedule and d not in rooms and d["tag"] not in old and (d.get("purpose") or d.get("priority"))]
    if schedule:
        rated = ratings(data)

        def size(d):
            if d["tag"] in rated:
                return rated[d["tag"]]
            host = assets_by.get(d.get("asset"), {})
            own, dn = sc.pipe_sizes(sc.own_text(d)), host.get("pipe_dn_mm")
            return ", ".join(x for x in (f"DN{next(iter(own))}" if own else f"DN{dn:g}" if dn else "", str(host.get("pipe_material") or "")) if x) or None

        def line_name(d):
            host = assets_by.get(d.get("asset"), {})
            source = assets_by.get(host.get("fed_by"), {}).get("name")
            return "; ".join(x for x in (host.get("name"), f"from {source}" if source and host.get("type") == "pipe" else "", place(d)) if x) or None

        def condition(d):
            before = by_tag.get(d.get("replaces"), {})
            return (d.get("existing_condition") or before.get("existing_condition") or (f"{before.get('description') or 'Meter'} {before.get('spec') or ''}".strip() if before else "")
                    or ("In place, " + str(d.get("protocol") or d.get("spec") or "output not recorded") if d.get("status") == "existing" else "None recorded" if d.get("status") == "new" else None))

        doc.add_heading("Metering schedule", 1)
        same, totals = {}, {}
        for d in sorted(schedule, key=lambda d: (not sc.in_base(d), ORDER.get(d.get("priority"), 3))):
            what = action_text(d) + ("" if sc.in_base(d) else f" ({d['scope']})")
            same.setdefault((line_name(d), condition(d), f"{what}: {d.get('description')}" if not sc.not_a_device(d) else what, size(d), d.get("purpose"), (d.get("priority") or "").capitalize()), []).append(d["tag"])
            word = what.split(":")[0].split(",")[0]
            word = "Replace" if d.get("replaces") else "Covered by another meter" if d.get("covered_by") else word
            totals[word] = totals.get(word, 0) + 1
        rows = [[i, sc.compress_tags(tags), *key[:4], len(tags), *key[4:]] for i, (key, tags) in enumerate(same.items(), 1)]
        table(["No.", "Tag", "Line or location", "Existing condition", "Proposed", "Pipe or breaker", "Qty", "Purpose", "Priority"], rows,
              [0.9, 1.9, 3, 2.3, 2.7, 1.7, 0.9, 2.3, 1.5], ["Purpose", "Priority"])
        doc.add_paragraph(f"Total: {len(schedule)} measuring points. " + ", ".join(f"{k}: {v}" for k, v in totals.items()) + ".")
    if rooms:
        doc.add_heading("Room sensors", 1)
        by_room = {}
        for d in rooms:
            by_room.setdefault(d["zone"], []).append(d)
        rows, sums = [], [0, 0, 0, 0]
        for z in data["zones"]:
            ds = by_room.get(z["id"])
            if not ds:
                continue
            n = [sum(room_kind(d) == k for d in ds) for k in ("air", "positive", "negative", "pressure")]
            sums = [a + b for a, b in zip(sums, n)]
            rows.append([z.get("name", z["id"]), floors[z["floor"]].get("name", z["floor"]), *(v or "-" for v in n), len(ds), sc.compress_tags(d["tag"] for d in ds)])
        rows.append(["Total", f"{len(rows)} rooms", *(v or "-" for v in sums), sum(sums), "-"])
        table(["Room", "Floor", "Air quality", "Positive pressure", "Negative pressure", "Pressure, direction not set", "Total", "Tags"], rows,
              [3.6, 2.2, 1.5, 1.7, 1.8, 2, 1.2, 3], ["Pressure, direction not set"] if not sums[3] else [])
        kinds_ = list(dict.fromkeys(" ".join(str(x) for x in (d.get("description"), d.get("spec")) if x) for d in rooms))
        doc.add_paragraph("Sensor types: " + "; ".join(kinds_[:6]) + ".")
    if sensors:
        doc.add_heading("Sensors by type and floor", 1)
        same = {}
        for d in sorted(sensors, key=lambda d: ORDER.get(d.get("priority"), 3)):
            floor = floors.get(zones.get(d.get("zone"), {}).get("floor"), {})  # one line per type and floor
            same.setdefault((d.get("description"), floor.get("name", floor.get("id")), (d.get("priority") or "").capitalize()), []).append(d)
        rows = []
        for (kind, floor, priority), ds in same.items():
            why = list(dict.fromkeys(str(d["purpose"]) for d in ds if d.get("purpose")))
            rows.append([kind, floor, len(ds), sc.compress_tags(d["tag"] for d in ds),
                         "; ".join(why[:3]) + (f"; and {len(why) - 3} more" if len(why) > 3 else ""), priority])
        table(["Sensor or device", "Floor", "Qty", "Tags", "Purpose", "Priority"], rows, [3.4, 2.4, 1.8, 3.6, 4, 1.8])

    c = sc.panel_counts(data)
    if data["points"]:
        doc.add_heading("Signals by panel", 1)
        table(["Panel", *sc.SIGNALS], [[p, *(str(v[s]) for s in sc.SIGNALS)] for p, v in c.items()], [5, 2.4, 2.4, 2.4, 2.4, 2.4])

    photos = [(f.get("location") or "Finding", p) for f in findings for p in f.get("photos") or []]
    photos += [(x["tag"], p) for x in data["assets"] + data["devices"] for p in x.get("photos") or []]
    photos += [(z.get("name") or z["id"], p) for z in data["zones"] for p in z.get("photos") or []]
    left_out = []
    if photos:
        base = pathlib.Path(a.survey).resolve().parent
        shown = []
        for where, p in photos:
            path = (base / p["file"]).resolve()
            if not path.is_relative_to(base):
                left_out.append(f"{p['file']}: outside the survey folder")
                continue
            try:
                shown.append((where, p, *picture(path)))
            except ImportError:
                sys.exit("Pillow is needed for photos: pip install pillow")
            except OSError:
                left_out.append(f"{p['file']}: missing or not a readable image")
        if shown:
            doc.add_heading("Photos", 1)
        for where, p, image, (w, h) in shown:
            scale = min(12 / w, 9 / h)
            para = doc.add_paragraph()
            para.paragraph_format.keep_with_next = True
            para.add_run().add_picture(image, width=Cm(w * scale))
            doc.add_paragraph(f"{where}: {p.get('caption') or p['file']}")

    doc.add_heading("Open items", 1)
    rows = [[g.get("item"), g.get("why_it_matters"), g.get("action"), g.get("owner")] for g in sc.group_gaps(data["gaps"])]
    if rows:
        table(["Gap", "Why it matters", "Action", "Owner"], rows, [4.4, 5, 5, 2.6])
    if warnings:
        doc.add_paragraph("Survey data still to complete:")
        for w in open_data(warnings):
            doc.add_paragraph(w, style="List Bullet")
    if not rows and not warnings and not left_out:
        doc.add_paragraph("There are no open items.")
    if left_out:
        doc.add_paragraph("Photos not included:")
        for t in left_out:
            doc.add_paragraph(t, style="List Bullet")
            print("WARNING photo", t, file=sys.stderr)
    doc.save(a.output)
    if a.pdf:
        pdf_out.beside(a.output)
    print(f"Wrote {a.output}: {len(data['assets'])} assets, {len(findings)} findings, {len(data['gaps'])} gaps, {len(warnings)} warning(s), {len(questions)} place(s) to compare")


if __name__ == "__main__":
    main()
