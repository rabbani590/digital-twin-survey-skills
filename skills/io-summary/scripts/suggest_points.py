#!/usr/bin/env python3
"""Add standard monitoring points where the survey has equipment but no signals.

Usage: python3 suggest_points.py survey.json survey-with-points.json [--include-control] [--panel DDC-01] [--all-equipment]

Everything added is marked "assumed": true and listed in the survey gaps. The
input file is never changed. Assets that already have a device are left alone,
and assets marked "monitor": false never get points.

When the survey already lists devices, or marks an asset "monitor": true, the
scope is taken as decided: only those devices and assets are filled, and the
other equipment is printed as suggestions. Use --all-equipment to fill it too.
"""
import argparse
import difflib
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
# Names that fit more than one template. The person has to say which.
AMBIGUOUS = {"boiler": ("steam boiler", "hot water boiler"), "compressor": ("air compressor", "refrigeration compressor"),
             "meter": ("energy meter", "water meter", "gas meter"), "flow meter": ("water flow meter", "gas flow meter"),
             "panel": ("main LT panel", "distribution board"), "sensor": ("temperature humidity sensor", "indoor air quality sensor")}
RATING = r"\b\d+(\.\d+)?\s*(kva|kw|kwp|kwh|mva|hp|tr|ton|tons|cfm|m3h|m3|lpm|lph|kld|kl|ltr|litre|litres|liter|liters|l|a|amp|amps|v|kv|bar)\b"
INTERFACE = r"interface|controller|gateway|starter|alarm|status|signal|card|module"
ACRONYMS = {"lt", "ats", "ups", "ahu", "fcu", "vrf", "ac", "vfd", "btu", "iaq", "co", "co2", "crac", "pdu", "ev"}
NETWORKS = (("Modbus TCP", r"modbus[ -]*tcp"), ("Modbus RTU", r"modbus(?![ -]*tcp)"), ("BACnet/IP", r"bacnet[ /-]*ip"),
            ("BACnet MS/TP", r"bacnet[ /-]*ms"), ("M-Bus", r"\bm-bus"), ("LoRaWAN", r"lora"))
NO_BUS = {"none", "no", "hardwired", "pulse", "analog", "analogue", "4 20 ma", "dry contact", "volt free contact"}


# What an air quality sensor may measure: (words in the survey, code in the template, or a point of its own)
AIR = ((r"\bco\s?(?:2|₂)\b|carbon dioxide", "CO2", None), (r"\bpm\s?2\.?5\b", "PM25", None), (r"\bpm\s?10\b", "PM10", None),
       (r"\bt?vocs?\b", "VOC", None), (r"\btemp(?:erature)?\b|\bt/?rh\b", "TMP", None), (r"\bhumidity\b|\bt?/?rh\b", "RH", None),
       (r"\bco\b(?!\s?2)|carbon monoxide", "CO", ("Carbon monoxide", "ppm")), (r"formaldehyde|\bhcho\b", "HCHO", ("Formaldehyde", "ppb")),
       (r"\bozone\b|\bo3\b", "O3", ("Ozone", "ppb")), (r"\bno\s?2\b|nitrogen dioxide", "NO2", ("Nitrogen dioxide", "ppb")))
AIR_WORDS = r"air[ -]quality|\biaq\b|\baqi\b"


def air_open(item):
    """True if the item asks for air quality but names no pollutant. Temperature and humidity are comfort, not air quality."""
    text = " ".join(str(item.get(k) or "") for k in ("description", "name", "spec", "purpose", "notes")).lower()
    return bool(re.search(AIR_WORDS, text)) and not any(re.search(rx, text) for rx, code, _ in AIR if code not in ("TMP", "RH"))


def air_points(item, wired, bus):
    """Keep only the parameters the survey names. Returns None when it names none, because guessing sets the cost."""
    text = " ".join(str(item.get(k) or "") for k in ("description", "name", "spec", "purpose", "notes")).lower()
    codes = [(code, extra) for rx, code, extra in AIR if re.search(rx, text)]
    if not codes:
        return None
    have = {p["code"]: p for p in wired + bus}
    out = []
    for code, extra in codes:
        if code in have:
            out.append(have[code])
        else:
            template = next((p for p in bus or wired), {"signal": "COMM", "wiring": "bus", "kind": "monitor"})
            name, unit = extra or {"PM25": ("PM2.5", "µg/m³"), "PM10": ("PM10", "µg/m³"), "VOC": ("TVOC", "ppb")}[code]
            out.append({"point": name, "code": code, "signal": template["signal"], "wiring": template["wiring"], "kind": "monitor", "unit": unit})
    return out


def label_for(key):
    return " ".join(w.upper() if w in ACRONYMS else w for w in key.split("_"))


def norm(text):
    """Bare equipment name: no brackets, ratings, punctuation or trailing number."""
    text = re.sub(r"\([^)]*\)", " ", str(text or "").lower()).replace("m³", "m3").replace(",", "")
    text = re.sub(RATING, " ", text)
    text = re.sub(r"[^a-z0-9]+", " ", text).strip()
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


def hint(names, *texts):
    """Suggest names for an unmatched item. Never applied without a person choosing."""
    for text in texts:
        n = norm(text)
        if n in AMBIGUOUS:
            return "Could be: " + ", ".join(AMBIGUOUS[n])
    for text in texts:
        close = difflib.get_close_matches(norm(text), names, 3, 0.75)
        if close:
            return "Did you mean: " + ", ".join(close)
    return "Add its points by hand"


def reject_quantities(data):
    """One entry is one item. A quantity field would be ignored and the count would be too low."""
    for kind in ("assets", "devices"):
        for row in data[kind]:
            for field in ("quantity", "qty", "count", "nos"):
                if field in row:
                    sys.exit(f"{kind} {row.get('tag')}: '{field}' is not part of the format. Give each item its own entry, "
                             "or start from a list with list_to_survey.py.")


def interface(device):
    """The recorded protocol, or what the spec says when only one kind of output is named."""
    if device.get("protocol"):
        return device["protocol"]
    spec = str(device.get("spec") or "")
    found = [name for name, rx in NETWORKS if re.search(rx, spec, re.I)]
    wired = re.search(r"4\s*-\s*20|0\s*-\s*10\s*v|pulse|contact|relay", spec, re.I)
    if wired and not found:
        return "none"
    return found[0] if len(found) == 1 and not wired else None


def pick(template, protocol, control):
    """Return (hardwired points, bus points, protocol, protocol was assumed)."""
    wired, bus, assumed = list(template.get("wired", [])), [], False
    if protocol and not template.get("bus") and template.get("is_device") and norm(protocol) not in NO_BUS:
        # A wireless or bus version of a sensor that is normally wired: same values, read over the network
        return [], [dict(p, signal="COMM") for p in wired if p["kind"] != "control"], protocol, False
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
    ap.add_argument("--all-equipment", action="store_true", help="fill every asset, except those marked monitor: false")
    ap.add_argument("--panel", help="panel for the added devices (default: the only panel, if there is just one)")
    a = ap.parse_args()
    if os.path.realpath(a.survey) == os.path.realpath(a.output):
        ap.error("write to a new file, so the original survey stays as recorded")
    data = sc.load(a.survey)
    reject_quantities(data)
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
    added, unmatched, suggested, unclear, partly = [], [], [], [], []
    assets = sc.index(data["assets"])
    declined = {a_["tag"] for a_ in data["assets"] if a_.get("monitor") is False}
    decided = bool(data["devices"]) or any(x.get("monitor") is True for x in data["assets"])
    new_devices = []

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
        new_devices.append(d["tag"])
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

    # 1. Sensors, meters and interfaces that were surveyed without their signals
    for d in list(data["devices"]):
        if d["tag"] in with_points:
            continue
        asset, text = assets.get(d.get("asset")), d.get("description")
        if d.get("asset") in declined:
            continue
        found = interface(d)
        key = find_type(names, d.get("system"), text)
        if not key and re.search(AIR_WORDS, str(text), re.I) and re.search(r"sensor|monitor|transmitter|detector", str(text), re.I):
            key = "iaq_sensor"
        if key and types[key].get("is_device"):
            wired, bus, protocol, assumed = pick(types[key], found, a.include_control)
            spec = str(d.get("spec") or "")
            if re.search(r"4\s*-\s*20|0\s*-\s*10\s*v", spec, re.I) and not re.search(r"contact|relay|switch|alarm", spec, re.I):
                # The spec names only an analog output, so do not invent alarm contacts
                wired = [p for p in wired if p["signal"] == "AI"] or wired
            if key == "iaq_sensor":
                chosen = air_points(d, wired, bus)
                if chosen is None:
                    unclear.append(d["tag"])
                    continue
                if air_open(d):
                    partly.append(d["tag"])
                wired, bus = ([], chosen) if bus else (chosen, [])
        else:
            # An interface to a machine carries that machine's own signals, not those of separate field sensors
            key = asset and re.search(INTERFACE, str(text), re.I) and find_type(
                names, asset.get("system"), asset.get("name"), asset.get("type"))
            if not key:
                unmatched.append((d["tag"], text or "", hint(names, text)))
                continue
            if not found and re.search(r"alarm|contact|starter|relay", str(text), re.I):
                found = "none"
            wired, bus, protocol, assumed = pick(types[key], found, a.include_control)
            wired = [] if bus else [p for p in wired if not p.get("own_device")]
            if not wired and not bus:
                unmatched.append((d["tag"], text or "", "Add its points by hand"))
                continue
        if protocol and not d.get("protocol"):
            d["protocol"] = protocol
        record(d["tag"], key, add_points(d["tag"], wired + bus), protocol, assumed, types[key].get("note"))

    # 2. Equipment with no devices at all
    for asset in data["assets"]:
        if asset["tag"] in with_devices or asset["tag"] in declined:
            continue
        if decided and asset.get("monitor") is not True and not a.all_equipment:
            suggested.append(f"{asset['tag']} ({asset.get('name', '')})")
            continue
        key = find_type(names, asset.get("system"), asset.get("name"), asset.get("type"))
        if not key:
            unmatched.append((asset["tag"], asset.get("name", ""), hint(names, asset.get("name"), asset.get("type"))))
            continue
        t, tag = types[key], asset["tag"]
        system = asset.get("system") or t["system"]
        wired, bus, protocol, assumed = pick(t, None, a.include_control)
        label = label_for(key)
        if key == "iaq_sensor":
            chosen = air_points(asset, wired, bus)
            if chosen is None:
                unclear.append(tag)
                continue
            if air_open(asset):
                partly.append(tag)
            wired, bus = ([], chosen) if bus else (chosen, [])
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

    data["gaps"][:] = sc.group_gaps(data["gaps"])
    if unclear:
        data["gaps"].append({"item": f"What to measure with {sc.compress_tags(unclear)}", "owner": "Client",
                             "why_it_matters": "The survey asks only for air quality. The parameters set the sensor type, the signals and the cost",
                             "action": "Choose from temperature, humidity, CO2, PM2.5, PM10, TVOC or other gases, and write them in the device spec"})
    if partly:
        data["gaps"].append({"item": f"Which pollutants to measure with {sc.compress_tags(partly)}", "owner": "Client",
                             "why_it_matters": "The survey asks for air quality but names only temperature or humidity. The pollutants set the sensor type, the signals and the cost",
                             "action": "Choose from CO2, PM2.5, PM10, TVOC or other gases and write them in the device spec, or describe the device as a temperature and humidity sensor"})
    question = ""
    if new_devices and not panel:
        options = ", ".join(f"{p['tag']} ({p.get('name') or 'no name'})" for p in data["panels"])
        question = f"QUESTION: which panel should the {len(new_devices)} added devices connect to? " + (
            f"Choices: {options}. Run again with --panel TAG, or set 'panel' on each device." if options
            else "The survey has no panel. Add one to 'panels' and run again.")
        data["gaps"].append({"item": f"Panel for {len(new_devices)} added devices", "owner": "Client",
                             "why_it_matters": "Modules are counted per panel, so the module count is not final",
                             "action": "Choose between " + options if options else "Choose a panel location"})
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
    kinds = {}
    for tag, key, n in added:
        kinds.setdefault((key, n), []).append(tag)
    for (key, n), tags in kinds.items():
        print(f"{sc.compress_tags(tags)}: {n} assumed points{' each' if len(tags) > 1 else ''} ({key})")
    for tag, name, help_text in unmatched:
        print(f"{tag}: no standard points for '{name}'. {help_text}.")
    if unclear:
        print(f"QUESTION: what should {sc.compress_tags(unclear)} measure? The survey says only air quality, so no points were added. "
              "Write the parameters in each device's spec, such as 'CO2, temperature, humidity', and run again.")
    if partly:
        print(f"QUESTION: which pollutants should {sc.compress_tags(partly)} measure? Only temperature or humidity is named, so only those points were added. "
              "Write the pollutants in each device's spec in the original survey, such as 'CO2, PM2.5', and run again.")
    if declined:
        print(f"Left out because monitor is false: {sc.compress_tags(sorted(declined))}")
    if suggested:
        print(f"Not filled, because the client has not asked for them: {', '.join(suggested)}")
        print("To include one, set its 'monitor' to true. To include all, use --all-equipment.")
    if new_devices and not panel:
        print(question)
    print(f"Wrote {out}: {sum(x[2] for x in added)} points added to {len(added)} item(s), {len(unmatched)} not matched"
          + (f", {len(unclear) + len(partly)} waiting for an answer" if unclear or partly else ""))


if __name__ == "__main__":
    main()
