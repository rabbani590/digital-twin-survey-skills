"""Load and check a survey.json file. Standard library only.

The master copy is shared/survey_common.py. Each skill carries its own copy so
that it can be installed alone. Run `python3 tests/sync_shared.py` after a change.
"""
import json
import math
import re
import sys

SYSTEMS = ("electrical", "water", "hvac", "air_quality", "other")
SIGNALS = ("AI", "AO", "DI", "DO", "COMM")
HARDWIRED = ("AI", "AO", "DI", "DO")
STATUSES = ("new", "existing", "unknown")
DEFAULT_MODULES = {"AI": 8, "AO": 4, "DI": 16, "DO": 8}
DEFAULT_SPARE = 20  # percent
LISTS = ("floors", "zones", "assets", "panels", "devices", "points", "findings", "gaps")


def load(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        sys.exit(f"Cannot read {path}: {e}")
    if not isinstance(data, dict):
        sys.exit(f"{path}: the top level must be an object")
    data["project"] = data.get("project") or {}
    data["design"] = data.get("design") or {}
    for key in LISTS:
        value = data.get(key) or []
        if not isinstance(value, list) or not all(isinstance(x, dict) for x in value):
            sys.exit(f"{path}: '{key}' must be a list of objects")
        data[key] = value
    return data


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def index(rows, key="tag"):
    return {r[key]: r for r in rows if r.get(key)}


def compress_tags(tags):
    """'FM-01, X-9, FM-02, FM-03' becomes 'FM-01 to FM-03, X-9'. Runs shorter than three stay as they are."""
    runs, stems = [], {}
    for tag in tags:
        m = re.fullmatch(r"(.*?)(\d+)", str(tag))
        stems.setdefault(m[1] if m else str(tag), []).append((int(m[2]) if m else 0, tag, m))
    for _, tag, m in (row for rows in stems.values() for row in sorted(rows, key=lambda r: r[0])):
        last = runs[-1] if runs else None
        if m and last and last["stem"] == m[1] and int(m[2]) == last["n"] + 1 and len(m[2]) == len(last["digits"]):
            last["tags"].append(tag)
            last["n"] += 1
        else:
            runs.append({"stem": m[1] if m else None, "n": int(m[2]) if m else 0, "digits": m[2] if m else "", "tags": [tag]})
    out = []
    for r in runs:
        out += [f"{r['tags'][0]} to {r['tags'][-1]}"] if len(r["tags"]) > 2 else [str(t) for t in r["tags"]]
    return ", ".join(out)


def short_tags(tags, limit=8):
    """compress_tags for running text: the first few ranges, then the total."""
    tags = list(tags)
    parts = compress_tags(tags).split(", ")
    return ", ".join(parts) if len(parts) <= limit else f"{', '.join(parts[:limit])} and more ({len(tags)} in total)"


def tag_ranges(text):
    """[(stem, first, last, width)] for ranges such as 'FM-01 to FM-28', 'FM-01 to 28' or 'FM-01 - FM-28'."""
    out = []
    rx = r"(?<![\w-])([A-Za-z][\w./-]*?)(\d+)\s*(?:to|through|thru|till|until|\u2013|\u2014|-)\s*(?:\1)?(\d+)(?![\w-])"
    for m in re.finditer(rx, str(text or ""), re.I):
        if int(m[2]) < int(m[3]) and len(m[3]) >= len(m[2]):
            out.append((m[1].lower(), int(m[2]), int(m[3]), len(m[2])))
    return out


def names_tag(tag, text, ranges=None):
    """True if the text names the tag, by itself or inside a range."""
    if not tag:
        return False
    if re.search(rf"(?<![\w-]){re.escape(tag)}(?![\w-])", text, re.I):
        return True
    m = re.fullmatch(r"(.*?)(\d+)", tag)
    return bool(m) and any(m[1].lower() == stem and a <= int(m[2]) <= b and len(m[2]) == max(w, len(str(int(m[2]))))
                           for stem, a, b, w in (tag_ranges(text) if ranges is None else ranges))


def group_warnings(warnings):
    """One line per kind of warning: '74 devices: no cable recorded (FM-01 to FM-74)'."""
    groups = {}
    for w in warnings:
        m = re.fullmatch(r"(?:(device|asset|panel|point|zone|floor) )?(\S+): (.*)", w)
        kind, tag, text = m.groups() if m else ("", "", w)
        groups.setdefault((kind or "", text), []).append(tag)
    out = []
    for (kind, text), tags in groups.items():
        if len(tags) < 3 or not tags[0]:
            out += [f"{kind} {t}: {text}".strip() if t else text for t in tags]
        else:
            out.append(f"{len(tags)} {kind or 'item'}s: {text} ({compress_tags(tags)})")
    return out


def group_gaps(gaps):
    """Merge gaps that ask for the same thing. Points assumed on many devices of one type become one row."""
    out, seen = [], {}
    for g in gaps:
        m = re.fullmatch(r"(\d+) assumed points on (.+) \(([^()]*)\)", str(g.get("item") or ""))
        key = (m[3] if m else None, g.get("why_it_matters"), g.get("action"), g.get("owner"))
        if m and key in seen:
            seen[key]["n"] += int(m[1])
            seen[key]["tags"].append(m[2])
            continue
        row = {"gap": dict(g), "n": int(m[1]) if m else 0, "tags": [m[2]] if m else [], "type": m[3] if m else ""}
        if m:
            seen[key] = row
        out.append(row)
    for r in out:
        if len(r["tags"]) > 1:
            r["gap"]["item"] = f"{r['n']} assumed points on {compress_tags(r['tags'])} ({r['type']})"
    return [r["gap"] for r in out]


def check(data):
    """Return (errors, warnings). Errors make totals or positions wrong."""
    errors, warnings = [], []

    def ids(name, key):
        seen = set()
        for i, row in enumerate(data[name]):
            v = row.get(key)
            if not v or not isinstance(v, str):
                errors.append(f"{name}[{i}] has no text '{key}'")
            elif v in seen:
                errors.append(f"{name}: duplicate {key} '{v}'")
            else:
                seen.add(v)
        return seen

    floors, zones = ids("floors", "id"), ids("zones", "id")
    assets, panels = ids("assets", "tag"), ids("panels", "tag")
    devices = ids("devices", "tag")
    ids("points", "tag")

    def ref(kind, row, field, allowed, required=False):
        v = row.get(field)
        name = row.get("tag") or row.get("id") or "?"
        if v in (None, ""):
            if required:
                errors.append(f"{kind} {name}: '{field}' is missing")
        elif v not in allowed:
            errors.append(f"{kind} {name}: {field} '{v}' is not defined")

    def number(kind, row, field, minimum=None):
        v = row.get(field)
        if v is None:
            return
        if not is_num(v) or (minimum is not None and v < minimum):
            name = row.get("tag") or row.get("id") or "?"
            errors.append(f"{kind} {name}: '{field}' is not a valid number ({v!r})")

    for f in data["floors"]:
        number("floor", f, "elevation_m")
        number("floor", f, "height_m", 0)
    for z in data["zones"]:
        ref("zone", z, "floor", floors, True)
        for k in ("x", "y"):
            number("zone", z, k)
        for k in ("length_m", "width_m"):
            number("zone", z, k, 0)
        poly = z.get("polygon")
        if poly is not None and not (isinstance(poly, list) and len(poly) >= 3 and all(
                isinstance(c, list) and len(c) == 2 and all(is_num(v) for v in c) for c in poly)):
            errors.append(f"zone {z.get('id')}: polygon must be a list of at least 3 [x, y] corners")
    for kind, rows in (("asset", data["assets"]), ("panel", data["panels"]), ("device", data["devices"])):
        for r in rows:
            ref(kind, r, "zone", zones)
            for k in ("x", "y", "z"):
                number(kind, r, k)
            if not r.get("zone"):
                warnings.append(f"{kind} {r.get('tag')}: no zone recorded")
    for a in data["assets"]:
        size = a.get("size_m")
        if size is not None and not (isinstance(size, list) and len(size) == 3 and all(is_num(s) and s > 0 for s in size)):
            errors.append(f"asset {a.get('tag')}: size_m must be [length, width, height]")
    for r in data["assets"] + data["devices"]:
        if r.get("system") and r["system"] not in SYSTEMS:
            errors.append(f"{r.get('tag')}: unknown system '{r['system']}' (use {', '.join(SYSTEMS)})")
    for d in data["devices"]:
        if d.get("priority") not in (None, "", "high", "medium", "low"):
            errors.append(f"device {d.get('tag')}: priority must be high, medium or low")
    for r in data["devices"] + data["panels"]:
        if r.get("status", "unknown") not in STATUSES:
            errors.append(f"{r.get('tag')}: unknown status '{r['status']}'")
        elif r.get("status", "unknown") == "unknown":
            warnings.append(f"{r.get('tag')}: status (new or existing) is not confirmed")
    for a in data["assets"]:
        if a.get("monitor") not in (None, True, False):
            errors.append(f"asset {a.get('tag')}: monitor must be true or false")
        for k in ("pipe_dn_mm", "breaker_a", "phases", "airflow_m3h"):
            number("asset", a, k, 0)
        ref("asset", a, "fed_by", assets | panels)
    for i, f in enumerate(data["findings"]):
        if f.get("urgent") not in (None, True, False):
            errors.append(f"findings[{i}]: urgent must be true or false")
    for name in ("assets", "findings"):
        for i, row in enumerate(data[name]):
            photos = row.get("photos")
            if photos is not None and not (isinstance(photos, list) and all(
                    isinstance(p, dict) and isinstance(p.get("file"), str) and p["file"] for p in photos)):
                errors.append(f"{name}[{i}]: photos must be a list of objects with a 'file'")
    points_by_device = {}
    for p in data["points"]:
        ref("point", p, "device", devices, True)
        if p.get("signal") not in SIGNALS:
            errors.append(f"point {p.get('tag')}: signal '{p.get('signal')}' must be one of {', '.join(SIGNALS)}")
        points_by_device.setdefault(p.get("device"), []).append(p)
    for d in data["devices"]:
        ref("device", d, "asset", assets)
        ref("device", d, "panel", panels)
        tag, pts = d.get("tag"), points_by_device.get(d.get("tag"), [])
        if not pts:
            warnings.append(f"device {tag}: no points")
        if pts and not d.get("panel"):
            warnings.append(f"device {tag}: no panel assigned")
        if any(p.get("signal") == "COMM" for p in pts) and not d.get("protocol"):
            warnings.append(f"device {tag}: COMM points but no protocol recorded")
        cable = d.get("cable")
        if cable is not None:
            if not isinstance(cable, dict):
                errors.append(f"device {tag}: cable must be an object")
                continue
            number(f"cable of", {"tag": tag, "length_m": cable.get("length_m")}, "length_m", 0)
            if not cable.get("existing") and cable.get("length_m") is None:
                warnings.append(f"device {tag}: cable length not measured")
        elif d.get("status") != "existing" and str(d.get("protocol", "")).lower() not in ("lorawan", "wireless", "wi-fi", "wifi"):
            warnings.append(f"device {tag}: no cable recorded")
    design = data["design"]
    for k in ("spare_percent", "cable_wastage_percent"):
        if design.get(k) is not None and (not is_num(design[k]) or design[k] < 0):
            errors.append(f"design.{k} must be zero or more")
    mods = design.get("module_channels") or {}
    if not isinstance(mods, dict):
        errors.append("design.module_channels must be an object")
    else:
        for s, n in mods.items():
            if s not in HARDWIRED or not isinstance(n, int) or isinstance(n, bool) or n < 1:
                errors.append(f"design.module_channels.{s} must be a whole number for AI, AO, DI or DO")
    return errors, warnings


def report_checks(data, stream=sys.stderr):
    errors, warnings = check(data)
    for e in errors:
        print("ERROR  ", e, file=stream)
    for w in group_warnings(warnings):
        print("WARNING", w, file=stream)
    if errors:
        sys.exit(f"{len(errors)} error(s). Fix survey.json and run again.")
    return warnings


def spare_percent(data):
    v = data["design"].get("spare_percent")
    return DEFAULT_SPARE if v is None else v


def module_channels(data):
    return {**DEFAULT_MODULES, **(data["design"].get("module_channels") or {})}


def modules_needed(count, spare, channels):
    """Whole modules for count channels plus spare. No channels, no modules."""
    if not count:
        return 0
    # integer-safe: round before ceil so 10 * 1.2 does not become 12.0000001
    return math.ceil(round(count * (1 + spare / 100), 6) / channels)


def panel_counts(data):
    """{panel tag or 'UNASSIGNED': {signal: count}}, in panel order."""
    devices = index(data["devices"])
    counts = {p["tag"]: dict.fromkeys(SIGNALS, 0) for p in data["panels"]}
    for p in data["points"]:
        panel = devices[p["device"]].get("panel") or "UNASSIGNED"
        counts.setdefault(panel, dict.fromkeys(SIGNALS, 0))[p["signal"]] += 1
    return counts
