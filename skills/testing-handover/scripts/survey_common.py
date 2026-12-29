"""Load and check a survey.json file. Standard library only.

The master copy is shared/survey_common.py. Each skill carries its own copy so
that it can be installed alone. Run `python3 tests/sync_shared.py` after a change.
"""
import datetime
import json
import math
import re
import sys

SYSTEMS = ("electrical", "water", "hvac", "air_quality", "other")
SIGNALS = ("AI", "AO", "DI", "DO", "COMM")
HARDWIRED = ("AI", "AO", "DI", "DO")
STATUSES = ("new", "existing", "unknown")
SCOPES = ("base", "optional", "conditional")
ACTIONS = ("install", "replace", "integrate", "verify", "integrate_or_replace")
CONTROL = {"monitor": "Monitoring only. Nothing is switched or adjusted by the system.",
           "advise": "Monitoring and advice. People make every change.",
           "operator_approved": "The system may propose a change, and an operator must approve it before it happens.",
           "automatic": "Automatic control, within limits agreed with the site."}
DEFAULT_MODULES = {"AI": 8, "AO": 4, "DI": 16, "DO": 8}
DEFAULT_SPARE = 20  # percent
LISTS = ("floors", "zones", "assets", "panels", "devices", "points", "findings", "gaps", "boundaries", "network_nodes", "decisions", "risks", "consumption")
LEVELS = ("high", "medium", "low")
NETWORK_KINDS = ("switch", "router", "firewall", "network", "gateway", "edge", "server", "cloud", "application")

# Numbers for calculations, in 'engineering' of an asset. The unit is the last part of the name.
ENGINEERING = {
    "flow_m3h": "m³/h", "head_m": "m", "input_kw": "kW", "hours_per_day": "h/day", "needed_hours_per_day": "h/day", "required_head_m": "m",
    "rated_flow_m3h": "m³/h", "rated_head_m": "m", "motor_kw": "kW", "pump_efficiency_percent": "%", "motor_efficiency_percent": "%",
    "inside_length_m": "m", "inside_width_m": "m", "inside_diameter_m": "m", "water_depth_m": "m", "low_level_m": "m", "volume_m3": "m³", "fire_reserve_m3": "m³",
    "daily_use_m3": "m³/day", "level_drop_m": "m", "level_drop_hours": "h",
    "inside_diameter_mm": "mm", "pipe_length_m": "m", "roughness_c": "",
    "volts": "V", "amps": "A", "power_factor": "", "rated_kva": "kVA",
    "supply_c": "°C", "return_c": "°C", "rated_cooling_kw": "kW", "rated_cop": "", "density_kg_m3": "kg/m³", "specific_heat_kj_kgk": "kJ/kg·K"}
MEDIA = ("electricity", "water", "gas", "diesel", "steam", "heat", "other")
DESIGN_NUMBERS = ("water_demand_m3_day", "operating_days", "target_power_factor", "floor_area_m2")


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
    # A meter that is being replaced gives no signals to the new system
    old = replaced(data)
    data["points"] = [p for p in data["points"] if p.get("device") not in old]
    return data


def read_by(data):
    """{meter tag: the converter or pulse counter that reads it}"""
    return {t: d for d in data["devices"] for t in d.get("reads") or []}


def replaced(data):
    """{old tag: new tag} for devices that a new device takes the place of. An optional or conditional device leaves the old one in use."""
    return {d["replaces"]: d.get("tag") for d in data["devices"] if in_base(d) and isinstance(d.get("replaces"), str) and d["replaces"]}


def not_a_device(d):
    """A calculated value, or a point that another meter already covers. It is listed, but never bought or wired."""
    return d.get("source") == "calculated" or bool(d.get("covered_by"))


def control_text(data):
    """What the system may do, in one sentence. Monitoring only, unless the project says otherwise."""
    scope = data["project"].get("control_scope")
    if not scope and any(p.get("signal") in ("AO", "DO") for p in data["points"]):
        return "Monitoring, with some control points. The client must approve each one before it is connected."
    return CONTROL.get(scope or "monitor", CONTROL["monitor"])


def in_base(d):
    return d.get("scope") in (None, "", "base")


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def index(rows, key="tag"):
    return {r[key]: r for r in rows if r.get(key)}


def compress_tags(tags):
    """'FM-01, X-9, FM-02, FM-03' becomes 'FM-01 to FM-03, X-9'. Runs shorter than three stay as they are."""
    runs, stems = [], {}
    for tag in tags:
        m = re.fullmatch(r"(.*?)(\d+)([-.][A-Za-z][\w.-]*)?", str(tag))  # AHU-01-SAT counts by its middle number
        stems.setdefault((m[1], m[3]) if m else str(tag), []).append((int(m[2]) if m else 0, tag, m))
    for _, tag, m in (row for rows in stems.values() for row in sorted(rows, key=lambda r: r[0])):
        last = runs[-1] if runs else None
        if m and last and last["stem"] == (m[1], m[3]) and int(m[2]) == last["n"] + 1 and (
                len(m[2]) == len(last["digits"]) or not any(len(n) > 1 and n[0] == "0" for n in (m[2], last["digits"]))):
            last["tags"].append(tag)
            last["n"] += 1
        else:
            runs.append({"stem": (m[1], m[3]) if m else None, "n": int(m[2]) if m else 0, "digits": m[2] if m else "", "tags": [tag]})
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
    m = re.fullmatch(r"(.*?)(\d+)([-.][A-Za-z][\w.-]*)", tag)  # 'AHU-1-SAT to AHU-4-SAT' names AHU-2-SAT
    if m:
        return any(int(a) <= int(m[2]) <= int(b) for a, b in re.findall(rf"(?<![\w-]){re.escape(m[1])}(\d+){re.escape(m[3])} to {re.escape(m[1])}(\d+){re.escape(m[3])}(?![\w-])", text, re.I))
    m = re.fullmatch(r"(.*?)(\d+)", tag)
    return bool(m) and any(m[1].lower() == stem and a <= int(m[2]) <= b and len(m[2]) == max(w, len(str(int(m[2]))))
                           for stem, a, b, w in (tag_ranges(text) if ranges is None else ranges))


INCH = {0.5: 15, 0.75: 20, 1: 25, 1.25: 32, 1.5: 40, 2: 50, 2.5: 65, 3: 80, 4: 100, 5: 125, 6: 150, 8: 200, 10: 250, 12: 300, 14: 350, 16: 400}


def pipe_sizes(text):
    """{DN number: as written}. Inches become the nearest nominal size, so 2 inch and DN50 agree."""
    out = {}
    for m in re.finditer(r"\bDN\s?(\d+)", str(text), re.I):
        out.setdefault(m[1], f"DN{m[1]}")
    for m in re.finditer(r"(?<![\d./-])(?:(\d+)[ -])?(\d+)(?:/(\d+)|(\.\d+))?\s?-?(?:inch(?:es)?\b|[\"\u201d\u2033])", str(text), re.I):
        value = float(m[2] + (m[4] or "")) / float(m[3] or 1) + (float(m[1]) if m[1] and m[3] else 0) if m[3] != "0" else 0
        if value in INCH:
            out.setdefault(str(INCH[value]), f"{value:g} inch, which is DN{INCH[value]}")
    return out


def own_text(d):
    return f"{d.get('description') or ''} {d.get('spec') or ''}"


def around(a):
    return " ".join(str(a.get(k) or "") for k in ("name", "type", "medium"))


SAFETY = r"\bfire\b(?![- ]rated)|sprinkler|hydrant|smoke|stair\w* press|life[- ]safety|emergency light|gas suppression|medical (gas|air|oxygen|vacuum)|\blifts?\b(?! (pump|station))|elevator|airfield (ground )?light|(runway|taxiway) light|constant current regulator"


def is_life_safety(device, asset=None):
    """Equipment that the system may read and must never command."""
    return bool(re.search(SAFETY, f"{own_text(device)} {around(asset or {})}", re.I))


# One spelling for each protocol. The first pattern that fits a part of the text wins.
PROTOCOLS = (("BACnet MS/TP", r"ms[\s/-]*tp"), ("BACnet/IP", r"bacnet"), ("Modbus TCP", r"modbus.*(tcp|ip\b|ethernet)"), ("Modbus ASCII", r"modbus.*ascii"), ("Modbus RTU", r"modbus|\brtu\b"),
             ("OPC UA", r"\bopc\b"), ("MQTT", r"mqtt"), ("LoRaWAN", r"lora"), ("EnOcean", r"enocean"), ("M-Bus", r"m-?bus"), ("KNX", r"\bknx\b"), ("DALI", r"\bdali\b"), ("SNMP", r"snmp"), ("OCPP", r"ocpp"),
             ("Zigbee", r"zigbee"), ("Wi-Fi", r"wi-?fi"), ("4-20 mA", r"4\s*-\s*20|0\s*-\s*20 ?ma"), ("0-10 V", r"0\s*-\s*10 ?v"), ("Pulse", r"pulse"), ("Volt-free contact", r"contact|\brelay\b"))


def protocols(text):
    """The protocols that a text names, in one spelling: 'modbus rtu, BACnet MSTP' gives ['Modbus RTU', 'BACnet MS/TP']. Unknown words are left out."""
    out = []
    for part in re.split(r"[,;+&\n]|\band\b|\bor\b", str(text or "")):
        name = next((n for n, rx in PROTOCOLS if re.search(rx, part, re.I)), None)
        if name and name not in out:
            out.append(name)
    return out


def is_line(a):
    """True for a pipe or a route. 'Tank to garden line' names a tank but is not one."""
    return str(a.get("type") or "").lower() == "pipe" or bool(re.search(r"\b(line|pipe|header|riser|inlet|outlet|feed|supply|make-?up|distribution|overflow)\b(?! (tank|sump))|\u2192|->", str(a.get("name")), re.I))


def is_electrical(d):
    return d.get("system") == "electrical" or bool(re.search(r"(energy|power|electricity|multi-?function) (meter|analy)", str(d.get("description")), re.I))


GAS = r"medical (gas|air|vacuum|oxygen)|nitrous|\bmgps\b"
GAS_HOSPITAL = r"(?<!dissolved )oxygen|\bo2\b|\bn2o\b|\bagss\b|vacuum"
GAS_PLACE = r"manifold|regulating station|gas shaft|zone valve|valve box|liquid oxygen|oxygen (generator|plant|tank)|medical"


def is_medical_gas(d, asset, hospital):
    """True for a device that opens or reads a medical gas line. Its electrical meters and vibration sensors do not."""
    own, place = own_text(d), around(asset or {})
    if is_electrical(d) or re.search(r"vibration|current (switch|sensor)|air[ -]quality|\biaq\b", own, re.I):
        return False
    if re.search(GAS, f"{own} {place}", re.I):
        return True
    if not hospital or re.search(r"steam|water|\bahu\b|duct|room|natural gas|\blpg\b|\bpng\b|diesel", own, re.I):
        return bool(hospital and re.search(r"(?<!dissolved )oxygen", own, re.I))
    if re.search(GAS_HOSPITAL, f"{own} {place}", re.I):
        return True
    in_line = re.search(r"flow|meter\b|pressure|regulator|valve|transmitter|gauge", own, re.I)
    return bool(in_line and (re.search(r"\bco\s?2\b|carbon dioxide|\bair\b.*\b[47](\.0)?\s?bar\b|\b[47](\.0)?\s?bar\b.*\bair\b", f"{own} {place}", re.I)
                             or re.search(GAS_PLACE, place, re.I)))


REFRIGERANT = r"ammonia|\br-?717\b|\bnh3\b|refrigerant|\br-?(22|32|134a|290|404a|407c|410a|448a|449a|507a?|744)\b"


def is_refrigerant_line(d, asset):
    """True for a device that opens a refrigerant line. Clamp-on, room, vibration and electrical devices do not."""
    own = own_text(d)
    if is_electrical(d) or not re.search(REFRIGERANT, f"{own} {around(asset or {})}", re.I):
        return False
    if re.search(r"clamp|strap|surface|vibration|room|\bgas (leak )?(detector|sensor)|leak|drive|\bvfd\b|water|glycol|brine|ambient|interface|gateway", own, re.I):
        return False
    return bool(re.search(r"pressure|flow|meter\b|coriolis|level|valve|temperature|transmitter", own, re.I))


BRIDGE = r"(?<!boarding )(?<!jet )(?<!loading )\bbridges?\b(?! crane)|converter|pulse (counter|logger)|interface box|data logger"


def carries_others(d):
    """True for a bridge, converter or pulse counter. It passes on the signals of the meters behind it and has none of its own."""
    return bool(re.search(BRIDGE, str(d.get("description") or d.get("name") or ""), re.I))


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
    by_tag = index(data["devices"])
    for d in data["devices"]:
        if d.get("action") not in (None, "", *ACTIONS):
            errors.append(f"device {d.get('tag')}: action must be one of {', '.join(ACTIONS)}")
        if d.get("source") not in (None, "", "metered", "calculated"):
            errors.append(f"device {d.get('tag')}: source must be metered or calculated")
        ref("device", d, "covered_by", devices)
        if re.search(r"4\s*-\s*20|0\s*-\s*10\s*v", str(d.get("spec")), re.I) and re.search(r"lora|wireless|wi-?fi|zigbee", str(d.get("protocol")), re.I):
            warnings.append(f"device {d.get('tag')}: analog output with a wireless protocol, so its I/O box needs a free analog input")
        if d.get("scope") not in (None, "", *SCOPES):
            errors.append(f"device {d.get('tag')}: scope must be base, optional or conditional")
        ref("device", d, "replaces", devices)
        if d.get("replaces") in by_tag and (by_tag[d["replaces"]].get("status") != "existing" or d.get("status") != "new"):
            errors.append(f"device {d.get('tag')}: 'replaces' needs a new device that takes the place of an existing one")
        reads = d.get("reads")
        if reads is not None and not (isinstance(reads, list) and all(isinstance(t, str) for t in reads)):
            errors.append(f"device {d.get('tag')}: reads must be a list of device tags")
        else:
            errors.extend(f"device {d.get('tag')}: reads '{t}' is not defined" for t in reads or [] if t not in devices)
        if carries_others(d) and not reads and d.get("status") == "new":
            warnings.append(f"device {d.get('tag')}: no meters linked, list them in 'reads'")
    for a in data["assets"]:
        wanted = a.get("wanted_points")
        if wanted is not None and not (isinstance(wanted, list) and all(isinstance(w, str) and w.strip() for w in wanted)):
            errors.append(f"asset {a.get('tag')}: wanted_points must be a list of text")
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
        if not_a_device(r):
            continue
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
    for r in data["assets"] + data["devices"]:
        read = r.get("photo_values")
        if read is not None and not (isinstance(read, dict) and all(
                isinstance(v, dict) and v.get("confidence") in ("high", "medium") and v.get("checked") in (None, True, False) for v in read.values())):
            errors.append(f"{r.get('tag')}: photo_values must name each value with a confidence of high or medium")
    errors.extend(check_calculation_data(data, devices))
    for name in ("zones", "assets", "devices", "findings"):
        for i, row in enumerate(data[name]):
            photos = row.get("photos")
            if photos is not None and not (isinstance(photos, list) and all(
                    isinstance(p, dict) and isinstance(p.get("file"), str) and p["file"] for p in photos)):
                errors.append(f"{name}[{i}]: photos must be a list of objects with a 'file'")
    points_by_device, old = {}, replaced(data)
    dev_rows, asset_rows = index(data["devices"]), index(data["assets"])
    for p in data["points"]:
        d = dev_rows.get(p.get("device"))
        if d and p.get("signal") in ("AO", "DO") and is_life_safety(d, asset_rows.get(d.get("asset"))):
            warnings.append(f"point {p.get('tag')}: a command on life-safety or airfield lighting equipment. The system may only read it, so remove this point")
    for p in data["points"]:
        ref("point", p, "device", devices, True)
        if p.get("signal") not in SIGNALS:
            errors.append(f"point {p.get('tag')}: signal '{p.get('signal')}' must be one of {', '.join(SIGNALS)}")
        points_by_device.setdefault(p.get("device"), []).append(p)
    for d in data["devices"]:
        ref("device", d, "asset", assets)
        ref("device", d, "panel", panels)
        tag, pts = d.get("tag"), points_by_device.get(d.get("tag"), [])
        if not_a_device(d):
            continue
        if not pts and tag not in old and not carries_others(d):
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
        elif d.get("status") != "existing" and str(d.get("protocol", "")).lower() not in ("lorawan", "wireless", "wi-fi", "wifi", "enocean", "zigbee"):
            warnings.append(f"device {tag}: no cable recorded")
    if data["project"].get("control_scope") not in (None, "", *CONTROL):
        errors.append(f"project.control_scope must be one of {', '.join(CONTROL)}")
    if data["project"].get("control_scope") in ("monitor", "advise") and any(p.get("signal") in ("AO", "DO") for p in data["points"]):
        warnings.append("the project only monitors, but the points include commands (AO or DO)")
    errors.extend(check_network(data, panels, zones, assets | devices))
    errors.extend(check_design(data, assets | panels | devices))
    by_floor = {f.get("id"): f for f in data["floors"]}
    for f in data["floors"]:
        parent = f.get("mezzanine_of")
        if parent and (parent not in by_floor or parent == f.get("id") or by_floor[parent].get("mezzanine_of")):
            errors.append(f"floor {f.get('id')}: mezzanine_of '{parent}' must be another full floor")
    for b in data.get("boundaries") or []:
        for field, allowed in (("includes", assets), ("meters", devices)):
            tags = b.get(field) or []
            if not isinstance(tags, list):
                errors.append(f"boundary {b.get('id')}: {field} must be a list of tags")
            else:
                errors.extend(f"boundary {b.get('id')}: {field} '{t}' is not defined" for t in tags if t not in allowed)
    design = data["design"]
    rules = design.get("control_rules") or []
    if not isinstance(rules, list) or any(not isinstance(r, dict) or not isinstance(r.get("assets"), list) for r in rules):
        errors.append("design.control_rules must be a list of objects with 'assets', a list of tags")
    else:
        errors.extend(f"design.control_rules: '{t}' is not defined" for r in rules for t in r["assets"] if t not in assets and t not in devices)
    readers = {}
    for d in data["devices"]:
        for t in (d.get("reads") or []) if in_base(d) and isinstance(d.get("reads"), list) else []:
            readers.setdefault(str(t), []).append(str(d.get("tag")))
    warnings.extend(f"device {t}: read by {' and '.join(by)}. Only {by[-1]} is used, so correct the 'reads' lists" for t, by in readers.items() if len(by) > 1)
    for k in ("spare_percent", "cable_wastage_percent"):
        if design.get(k) is not None and (not is_num(design[k]) or design[k] < 0):
            errors.append(f"design.{k} must be zero or more")
    if design.get("poll_seconds") is not None and (not is_num(design["poll_seconds"]) or design["poll_seconds"] <= 0):
        errors.append("design.poll_seconds must be above zero")
    for d in data["devices"]:
        if d.get("power_w") is not None and (not is_num(d["power_w"]) or d["power_w"] < 0):
            errors.append(f"device {d.get('tag')}: power_w must be zero or more")
    mods = design.get("module_channels") or {}
    if not isinstance(mods, dict):
        errors.append("design.module_channels must be an object")
    else:
        for s, n in mods.items():
            if s not in HARDWIRED or not isinstance(n, int) or isinstance(n, bool) or n < 1:
                errors.append(f"design.module_channels.{s} must be a whole number for AI, AO, DI or DO")
    return errors, warnings


def check_calculation_data(data, devices):
    """Errors in 'engineering', 'value_sources', 'consumption' and the design figures for calculations."""
    errors, seen = [], set()
    for a in data["assets"]:
        numbers = a.get("engineering")
        if numbers is None:
            continue
        if not isinstance(numbers, dict):
            errors.append(f"asset {a.get('tag')}: engineering must be an object")
            continue
        for k, v in numbers.items():
            if k not in ENGINEERING:
                errors.append(f"asset {a.get('tag')}: engineering.{k} is not a known field")
            elif not is_num(v) or v < 0 and not k.endswith("_c") or k.endswith("_percent") and v > 100 or k == "power_factor" and v > 1 or k.endswith("hours_per_day") and v > 24:
                errors.append(f"asset {a.get('tag')}: engineering.{k} is not a valid number ({v!r})")
    for name in ("floors", "zones", "assets", "panels", "devices"):
        for r in data[name]:
            read = r.get("value_sources")
            if read is not None and not (isinstance(read, dict) and all(isinstance(v, dict) and v.get("file") and v.get("confidence") in ("high", "medium") for v in read.values())):
                errors.append(f"{r.get('tag') or r.get('id')}: value_sources must name each value with a file and a confidence of high or medium")
    boundaries = {b.get("id") for b in data.get("boundaries") or []}
    for i, c in enumerate(data.get("consumption") or []):
        name = c.get("id")
        if not name or not isinstance(name, str) or name in seen:
            errors.append(f"consumption[{i}] needs its own text 'id'")
        seen.add(str(name))
        if c.get("medium") not in MEDIA:
            errors.append(f"consumption {name}: medium must be one of {', '.join(MEDIA)}")
        if not c.get("unit"):
            errors.append(f"consumption {name}: unit is missing")
        dates = []
        for k in ("from", "to"):
            try:
                dates.append(datetime.date.fromisoformat(str(c.get(k))))
            except ValueError:
                errors.append(f"consumption {name}: '{k}' must be a date such as 2026-04-01")
        if len(dates) == 2 and dates[1] < dates[0]:
            errors.append(f"consumption {name}: 'to' is before 'from'")
        for k in ("quantity", "cost"):
            if c.get(k) is not None and (not is_num(c[k]) or c[k] < 0):
                errors.append(f"consumption {name}: '{k}' is not a valid number ({c[k]!r})")
        if c.get("side") not in (None, "", "in", "out"):
            errors.append(f"consumption {name}: side must be in or out")
        if c.get("meter") and c["meter"] not in devices:
            errors.append(f"consumption {name}: meter '{c['meter']}' is not defined")
        if c.get("boundary") and c["boundary"] not in boundaries:
            errors.append(f"consumption {name}: boundary '{c['boundary']}' is not defined")
    for k in DESIGN_NUMBERS:
        v, top = data["design"].get(k), {"operating_days": 366, "target_power_factor": 1}.get(k)
        if v is not None and (not is_num(v) or v <= 0 or top and v > top):
            errors.append(f"design.{k} is not a valid number ({v!r})")
    return errors


def check_network(data, panels, zones, taken):
    """Errors in 'network_nodes' and in 'connects_to' of the panels."""
    nodes, errors, seen = data.get("network_nodes") or [], [], set()
    for i, n in enumerate(nodes):
        tag = n.get("tag")
        if not tag or not isinstance(tag, str):
            errors.append(f"network_nodes[{i}] has no text 'tag'")
        elif tag in seen or tag in panels or tag in taken:
            errors.append(f"network_nodes: duplicate tag '{tag}'")
        else:
            seen.add(tag)
    onward = {}
    for n in nodes:
        tag, links = n.get("tag"), n.get("links")
        if n.get("kind") not in NETWORK_KINDS:
            errors.append(f"network node {tag}: kind must be one of {', '.join(NETWORK_KINDS)}")
        if n.get("status", "unknown") not in STATUSES:
            errors.append(f"network node {tag}: unknown status '{n['status']}'")
        if n.get("scope") not in (None, "", *SCOPES):
            errors.append(f"network node {tag}: scope must be base, optional or conditional")
        if n.get("zone") and n["zone"] not in zones:
            errors.append(f"network node {tag}: zone '{n['zone']}' is not defined")
        if links is not None and not (isinstance(links, list) and all(isinstance(t, str) for t in links)):
            errors.append(f"network node {tag}: links must be a list of tags")
            continue
        errors.extend(f"network node {tag}: links '{t}' is not defined" for t in links or [] if t not in seen and t not in panels)
        onward[tag] = list(links or [])
    for p in data["panels"]:
        to = p.get("connects_to")
        if to in (None, ""):
            continue
        if not isinstance(to, str) or to not in seen and to not in panels:
            errors.append(f"panel {p.get('tag')}: connects_to '{to}' is not defined")
        else:
            onward.setdefault(p.get("tag"), []).append(to)
    left = {t: set(v) for t, v in onward.items()}  # take away the ends again and again; what stays is a loop
    while True:
        ends = {t for v in left.values() for t in v if t not in left} | {t for t, v in left.items() if not v}
        if not ends:
            break
        left = {t: v - ends for t, v in left.items() if t not in ends}
    if left:
        errors.append(f"the network links form a loop: {', '.join(sorted(map(str, left)))}. Give 'links' only in the direction of the dashboards")
    return errors


EVIDENCE = ("measured", "bill", "document", "nameplate", "photo", "seen", "stated", "published", "assumed")


def check_evidence(who, row):
    """Errors in 'evidence_items' of a finding or of an option."""
    items = row.get("evidence_items")
    if items is None:
        return []
    if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
        return [f"{who}: evidence_items must be a list of objects"]
    errors = []
    for i in items:
        if i.get("kind") not in EVIDENCE:
            errors.append(f"{who}: the kind of evidence must be one of {', '.join(EVIDENCE)}")
        elif not i.get("source") and i["kind"] not in ("seen", "assumed"):
            errors.append(f"{who}: evidence of the kind '{i['kind']}' needs a source")
        elif i["kind"] == "published" and not re.match(r"https?://\S+", str(i["source"])):
            errors.append(f"{who}: published evidence needs a link in 'source'")
        if i.get("checked") not in (None, True, False):
            errors.append(f"{who}: 'checked' of evidence must be true or false")
    return errors


def check_design(data, tags):
    """Errors in the fields that the engineering design documents read: decisions, risks, links, alarms and phases."""
    errors, ids = [], {}
    for name in ("findings", "gaps", "decisions", "risks", "consumption"):
        for i, row in enumerate(data.get(name) or []):
            v = row.get("id")
            if v is None and name in ("findings", "gaps"):
                continue
            if not v or not isinstance(v, str):
                errors.append(f"{name}[{i}] has no text 'id'")
            elif v in ids:
                errors.append(f"{name}: the id '{v}' is used twice")
            else:
                ids[v] = name
    tags = tags | {n.get("tag") for n in data.get("network_nodes") or []}

    def links(who, row, field, allowed):
        v = row.get(field)
        if v is not None and not (isinstance(v, list) and all(isinstance(t, str) for t in v)):
            errors.append(f"{who}: {field} must be a list of tags or ids")
        else:
            errors.extend(f"{who}: {field} '{t}' is not defined" for t in v or [] if t not in allowed)
    decided = {i for i, n in ids.items() if n == "decisions"}
    for i, f in enumerate(data["findings"]):
        links(f"findings[{i}]", f, "leads_to", tags | decided)
        errors.extend(check_evidence(f"finding {f.get('id') or i + 1}", f))
    for d in data.get("decisions") or []:
        who = f"decision {d.get('id')}"
        links(who, d, "based_on", tags | set(ids))
        links(who, d, "results_in", tags)
        if d.get("status") not in (None, "", "open", "decided"):
            errors.append(f"{who}: status must be open or decided")
        options, criteria = d.get("options") or [], d.get("criteria") or []
        if any(not isinstance(x, list) or not all(isinstance(o, dict) and isinstance(o.get("name"), str) and o["name"] for o in x) for x in (options, criteria)):
            errors.append(f"{who}: options and criteria must be lists of objects with a 'name'")
            continue
        for rows in (options, criteria):
            if len({o["name"] for o in rows}) < len(rows):
                errors.append(f"{who}: two options or criteria have the same name")
        names = {c["name"] for c in criteria}
        if any(c.get("weight") is not None and (not is_num(c["weight"]) or c["weight"] < 0) for c in criteria):
            errors.append(f"{who}: a weight must be zero or more")
        if d.get("chosen") and options and d["chosen"] not in {o["name"] for o in options}:
            errors.append(f"{who}: chosen '{d['chosen']}' is not one of the options")
        if d.get("status") == "decided" and not d.get("chosen"):
            errors.append(f"{who}: decided, but 'chosen' is empty")
        if d.get("status") == "decided" and not d.get("decided_by"):
            errors.append(f"{who}: decided, but 'decided_by' is empty")
        for o in options:
            errors.extend(check_evidence(f"{who}, {o['name']}", o))
            for field in ("scores", "suggested_scores", "values"):
                v = o.get(field) or {}
                if not isinstance(v, dict):
                    errors.append(f"{who}, {o['name']}: {field} must be an object")
                    continue
                errors.extend(f"{who}, {o['name']}: {field} names '{k}', which is not a criterion" for k in v if k not in names)
                if field != "values":
                    errors.extend(f"{who}, {o['name']}: the score of '{k}' must be 1 to 5" for k, n in v.items() if n is not None and (not is_num(n) or not 1 <= n <= 5))
            if o.get("cost") is not None and (not is_num(o["cost"]) or o["cost"] < 0):
                errors.append(f"{who}, {o['name']}: cost must be zero or more")
            if o.get("cost") is not None and not o.get("cost_source"):
                errors.append(f"{who}, {o['name']}: a cost needs a cost_source")
    for r in data.get("risks") or []:
        for field in ("likelihood", "impact"):
            if r.get(field) not in (None, "", *LEVELS):
                errors.append(f"risk {r.get('id')}: {field} must be high, medium or low")
        if r.get("status") not in (None, "", "open", "closed", "accepted"):
            errors.append(f"risk {r.get('id')}: status must be open, closed or accepted")
    for d in data["devices"]:
        n = d.get("phase")
        if n is not None and (not isinstance(n, int) or isinstance(n, bool) or n < 1):
            errors.append(f"device {d.get('tag')}: phase must be a whole number from 1")
    for p in data["points"]:
        a = p.get("alarm")
        if a is None:
            continue
        if not isinstance(a, dict) or any(a.get(k) is not None and not is_num(a[k]) for k in ("low", "high", "delay_s")) or a.get("priority") not in (None, "", *LEVELS):
            errors.append(f"point {p.get('tag')}: alarm must be an object with numbers for low, high and delay_s, and a priority of high, medium or low")
        elif is_num(a.get("low")) and is_num(a.get("high")) and a["low"] >= a["high"]:
            errors.append(f"point {p.get('tag')}: the low alarm limit must be below the high limit")
    for k in ("history_days", "buffer_hours"):
        if data["design"].get(k) is not None and (not is_num(data["design"][k]) or data["design"][k] <= 0):
            errors.append(f"design.{k} must be above zero")
    return errors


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


def without_options(data):
    """The survey with only the devices and points of the base scope."""
    extra = {d["tag"] for d in data["devices"] if not in_base(d)}
    return {**data, "devices": [d for d in data["devices"] if d["tag"] not in extra], "points": [p for p in data["points"] if p.get("device") not in extra]}


def panel_counts(data):
    """{panel tag or 'UNASSIGNED': {signal: count}}, in panel order."""
    devices = index(data["devices"])
    counts = {p["tag"]: dict.fromkeys(SIGNALS, 0) for p in data["panels"]}
    for p in data["points"]:
        panel = devices[p["device"]].get("panel") or "UNASSIGNED"
        counts.setdefault(panel, dict.fromkeys(SIGNALS, 0))[p["signal"]] += 1
    return counts
