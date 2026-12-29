#!/usr/bin/env python3
"""Add standard monitoring points where the survey has equipment but no signals.

Usage: python3 suggest_points.py survey.json survey-with-points.json [--include-control] [--panel DDC-01]

Everything added is marked "assumed": true and listed in the survey gaps. The
input file is never changed. Assets that already have a device are left alone.
"""
import argparse
import json
import os
import pathlib
import re
import sys

import survey_common as sc

TEMPLATES = pathlib.Path(__file__).resolve().parent.parent / "references" / "point-templates.json"
# Words too general to choose a template without the system
GENERIC = {"pump": {"water": "water_pump", "hvac": "chilled_water_pump"},
           "fan": {"hvac": "exhaust_fan", "air_quality": "exhaust_fan"},
           "tank": {"water": "water_tank"}}
ACRONYMS = {"lt", "ats", "ups", "ahu", "fcu", "vrf", "ac", "vfd", "btu", "iaq", "co", "co2", "crac", "pdu", "ev"}
NO_BUS = {"none", "no", "hardwired", "pulse", "analog", "analogue", "4 20 ma", "dry contact", "volt free contact"}


def label_for(key):
    return " ".join(w.upper() if w in ACRONYMS else w for w in key.split("_"))


def norm(text):
    text = re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()
    return re.sub(r"( (no|nr|number))?( \d+[a-z]?)+$", "", text)


def load_templates():
    types = json.loads(TEMPLATES.read_text(encoding="utf-8"))["equipment_types"]
    names = {}
    for key, t in types.items():
        for alias in t["aliases"]:
            names.setdefault(norm(alias), key)
    names.update({norm(key): key for key in types})
    return types, names


def find_type(names, system, *texts):
    """Exact names only. A wrong template is worse than none."""
    for text in texts:
        n = norm(text)
        for word in (n, n[:-1] if n.endswith("s") else n):
            if word in names:
                return names[word]
            if system in GENERIC.get(word, {}):
                return GENERIC[word][system]
    return None


def pick(template, protocol, control):
    """Return (hardwired points, bus points, protocol, protocol was assumed)."""
    wired, bus, assumed = list(template.get("wired", [])), [], False
    if template.get("bus"):
        if not protocol:
            protocol, assumed = template["default_protocol"], True
        if norm(protocol) in NO_BUS:
            wired += template.get("no_bus", [])
        else:
            bus = template["bus"]
    if template.get("read_only") or not control:  # lifts, fire, gas and medical: never a command
        wired = [p for p in wired if p["kind"] != "control"]
    return wired, bus, protocol if bus else "", assumed


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("survey")
    ap.add_argument("output")
    ap.add_argument("--include-control", action="store_true", help="also add start/stop and valve commands (DO, AO)")
    ap.add_argument("--panel", help="panel for the added devices (default: the only panel, if there is just one)")
    a = ap.parse_args()
    if os.path.realpath(a.survey) == os.path.realpath(a.output):
        ap.error("write to a new file, so the original survey stays as recorded")
    data = sc.load(a.survey)
    if sc.check(data)[0]:
        sc.report_checks(data)
    panels = [p["tag"] for p in data["panels"]]
    if a.panel and a.panel not in panels:
        ap.error(f"panel '{a.panel}' is not in the survey")
    panel = a.panel or (panels[0] if len(panels) == 1 else None)

    types, names = load_templates()
    device_tags = {d["tag"] for d in data["devices"]}
    point_tags = {p["tag"] for p in data["points"]}
    with_points = {p["device"] for p in data["points"]}
    with_devices = {d.get("asset") for d in data["devices"]}
    added, unmatched = [], []

    def unique(tag, used):
        n, new = 2, tag
        while new in used:
            new, n = f"{tag}-{n}", n + 1
        used.add(new)
        return new

    def add_points(device, points):
        for p in points:
            data["points"].append({"tag": unique(f"{device}.{p['code']}", point_tags), "device": device,
                                   "description": p["point"], "signal": p["signal"], "unit": p.get("unit", ""),
                                   "range": p.get("range", ""), "assumed": True})
        return len(points)

    def add_device(asset, system, tag, description, spec, points, status, protocol=""):
        d = {"tag": unique(tag, device_tags), "description": description, "spec": spec, "system": system,
             "asset": asset["tag"], "status": status}
        if asset.get("zone"):
            d["zone"] = asset["zone"]
        if panel:
            d["panel"] = panel
        if protocol:
            d["protocol"] = protocol
        d["notes"] = "Added from standard practice, not seen on site"
        data["devices"].append(d)
        return add_points(d["tag"], points)

    def record(tag, key, count, protocol, assumed, note):
        added.append((tag, key, count))
        action = "Confirm the point list on site"
        if assumed:
            action += (f"; check the nameplate or manual for a {protocol} port" if protocol
                       else "; check whether the unit has a communication port")
        if note:
            action += f". {note}"
        data["gaps"].append({"item": f"{count} assumed points on {tag} ({label_for(key)})",
                             "why_it_matters": "They come from standard practice, so the IO count may change",
                             "action": action, "owner": "Surveyor"})

    # 1. Sensors and meters that were surveyed without their signals
    for d in list(data["devices"]):
        if d["tag"] in with_points:
            continue
        key = find_type(names, d.get("system"), d.get("description"))
        if not key or not types[key].get("is_device"):
            unmatched.append((d["tag"], d.get("description", "")))
            continue
        wired, bus, protocol, assumed = pick(types[key], d.get("protocol"), a.include_control)
        if protocol and assumed:
            d["protocol"] = protocol
        record(d["tag"], key, add_points(d["tag"], wired + bus), protocol, assumed, types[key].get("note"))

    # 2. Equipment with no devices at all
    for asset in data["assets"]:
        if asset["tag"] in with_devices:
            continue
        key = find_type(names, asset.get("system"), asset.get("name"), asset.get("type"))
        if not key:
            unmatched.append((asset["tag"], asset.get("name", "")))
            continue
        t, tag = types[key], asset["tag"]
        system = asset.get("system") or t["system"]
        wired, bus, protocol, assumed = pick(t, None, a.include_control)
        label = label_for(key)
        n = 0
        own = [p for p in wired if p.get("own_device")]
        shared = [p for p in wired if not p.get("own_device")]
        if t.get("is_device"):
            spec = protocol or ", ".join(dict.fromkeys(p["wiring"] for p in wired))
            n += add_device(asset, system, f"IF-{tag}", label[0].upper() + label[1:], spec, wired + bus, "unknown", protocol)
        else:
            if shared:
                n += add_device(asset, system, f"IF-{tag}", f"{label[0].upper() + label[1:]} signal interface",
                                ", ".join(dict.fromkeys(p["wiring"] for p in shared)), shared, "unknown")
            for p in own:
                rng = f"{p['range']} {p.get('unit', '')}, " if p.get("range") else ""
                n += add_device(asset, system, f"{tag}-{p['code']}", p["point"], rng + p["wiring"], [p], "new")
            if bus:
                n += add_device(asset, system, f"NET-{tag}", t.get("bus_device", f"{label[0].upper() + label[1:]} network interface"),
                                protocol, bus, "unknown", protocol)
        record(tag, key, n, protocol, assumed, t.get("note"))

    if added:
        text = "Points marked as assumed come from standard practice for the equipment type and were not surveyed."
        notes = data["design"].setdefault("assumptions", [])
        if text not in notes:
            notes.append(text)
    errors, _ = sc.check(data)
    if errors:
        sys.exit("Internal check failed: " + "; ".join(errors))
    out = pathlib.Path(a.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for tag, key, n in added:
        print(f"{tag}: {n} assumed points ({key})")
    for tag, name in unmatched:
        print(f"{tag}: no standard points for '{name}'. Add its points by hand.")
    if added and not panel:
        print("No panel was assigned. Use --panel, or add 'panel' to each new device.")
    print(f"Wrote {out}: {sum(x[2] for x in added)} points added to {len(added)} item(s), {len(unmatched)} not matched")


if __name__ == "__main__":
    main()
