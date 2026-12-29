#!/usr/bin/env python3
"""Build a bill of materials workbook from survey.json.

Usage: python3 bom.py survey.json bom.xlsx [options]

  --io io-summary.xlsx    count I/O modules from an IO summary instead of the survey points
  --extras extras.json    add lines, or replace an allowance line (see references/bom-rules.md)
  --rfq rfq.xlsx          also write a price request list for suppliers (.xlsx or .csv)
  --prices prices.csv     read unit prices: a filled-in RFQ file, or any .xlsx or .csv with the
                          columns description, spec, unit_price
  --currency INR          label for the price columns
  --no-allowances         list only what the survey names
  --profile FILE          company settings: makes, accessories, wastage, columns. Without this
                          option, company-profile.json beside the survey is used if it exists
  --no-profile            ignore company-profile.json
"""
import argparse
import csv
import json
import math
import pathlib
import re
import sys

import company_profile as cp
import survey_common as sc
from xlsx_common import INPUT, Font, Formula, PatternFill, Workbook, get_column_letter, page, put, save, table

FIELD, ACCESSORY, PANEL, IO, CABLE, NET, SOFTWARE, SERVICE = CATEGORIES = [
    "Field devices", "Meters and field accessories", "Panels and control", "I/O modules",
    "Cable and containment", "Network", "Software", "Services"]
SURVEY, ALLOWANCE, CONFIRM = STATUSES = ["Survey", "Allowance", "Confirm first"]
WIRELESS = ("lorawan", "wireless", "wi-fi", "wifi", "zigbee")
SUGGESTED = "Added from standard practice"  # note the IO summary skill puts on devices it adds
BUS_LIMIT = 32  # RS-485 unit loads on one segment without a repeater
RULES = pathlib.Path(__file__).resolve().parent.parent / "assets" / "allowances.json"


# Accessories counted in code. The rest are in assets/allowances.json.
COUNTED = ["Terminal block", "24 V DC power cable for bus sensors", "Fire stopping at floor and wall openings",
           "Ethernet switch", "RS-485 end-of-line resistor", "LoRaWAN gateway", "M-Bus level converter",
           "Conduit or cable tray with fixings", "Cable gland", "Engraved or printed tag label",
           "Digital twin or monitoring platform licence", "Installation and wiring", "Programming, point testing and handover"]


def norm(*parts):
    return tuple(" ".join(str(p or "").lower().split()).lstrip("'") for p in parts)


def line(category, description, spec, qty, unit, status, basis, note=""):
    return dict(category=category, description=description, spec=spec or "", qty=qty, unit=unit,
                status=status, basis=basis, note=note or "")


def count(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


def is_new(row):
    return row.get("status") == "new"


def is_wireless(device):
    return str(device.get("protocol") or "").lower() in WIRELESS


def drop_declined(data):
    """Take out devices and points on assets the client does not want monitored. Returns the not-counted rows."""
    declined = {a["tag"] for a in data["assets"] if a.get("monitor") is False}
    out = [d for d in data["devices"] if d.get("asset") in declined]
    tags = {d["tag"] for d in out}
    data["devices"] = [d for d in data["devices"] if d["tag"] not in tags]
    data["points"] = [p for p in data["points"] if p["device"] not in tags]
    return [[d["tag"], d.get("description", ""), f"{d['asset']} is marked as not to be monitored"] for d in out]


SIZED = r"meter|actuator|level|pressure|transformer"  # devices ordered to suit a size, rating or type
DOUBT = r"\b(sizes?|types?|ratings?|rated|ratio|diameter|dn\s?\d*|pipe|depth|half full|full|range|capacity|model|amps?|\d+\s?a)\b"


def open_question(d, data):
    """The gap or finding that puts a device's size or type in doubt, or ''."""
    names = sc.names_tag  # also finds a tag inside a range such as FM-01 to FM-28
    sized = re.search(SIZED, f"{d.get('description')} {d.get('spec')}", re.I)
    rows = [(g.get("item"), g.get("why_it_matters"), g.get("action")) for g in data["gaps"]]
    rows += [(f.get("location"), f.get("observation"), f.get("recommendation")) for f in data["findings"]]
    for row in rows:
        text = " ".join(str(v or "") for v in row)
        if re.search(DOUBT, text, re.I) and (names(d["tag"], text) or sized and names(d.get("asset"), text)):
            return str(row[0] if names(d["tag"], str(row[0])) or not row[1] else row[1])
    return ""


AIR = r"\bco\s?(2|₂)?\b|carbon|\bpm\s?\d|\bt?vocs?\b|formaldehyde|hcho|ozone|\bo3\b|\bno\s?2\b|nitrogen"
MEDICAL = r"medical (gas|air|vacuum|oxygen)|nitrous|\bmgps\b"


def unclear_air(d, data):
    """An air quality sensor with no pollutant named, in its text or its points, cannot be ordered. Temperature and humidity do not count."""
    text = f"{d.get('description')} {d.get('spec')} {d.get('purpose')}"
    points = " ".join(str(p.get("description")) for p in data["points"] if p["device"] == d["tag"])
    return bool(re.search(r"air[ -]quality|\biaq\b|\baqi\b", text, re.I)) and not re.search(AIR, f"{text} {points}", re.I)


def medical_gas(d, assets, hospital=False):
    a = assets.get(d.get("asset"), {})
    return bool(re.search(MEDICAL + (r"|(?<!dissolved )oxygen" if hospital else ""), f"{d.get('description')} {d.get('spec')} {a.get('name')} {a.get('type')} {a.get('medium')}", re.I))


def merged(rows):
    """One row for many tags with the same item and reason."""
    groups = {}
    for tag, item, why in rows:
        groups.setdefault((item, why), []).append(tag)
    out = []
    for (item, why), tags in groups.items():
        if len(tags) < 3:
            out += [[t, item, why] for t in tags]
        else:
            out.append([sc.compress_tags(tags), f"{len(tags)} x {item}", why])
    return out


def survey_lines(data, counts, spare, channels, assumed, drum=0):
    """Lines the survey supports directly. Returns (lines, left_out)."""
    lines, left_out, groups, cables, unmeasured = [], [], {}, {}, {}
    for d in data["devices"]:
        status = d.get("status", "unknown")
        if status == "new":
            groups.setdefault(norm(d.get("description") or d["tag"], d.get("spec")), []).append(d)
        else:
            left_out.append([d["tag"], d.get("description", ""),
                             "Already on site" if status == "existing" else "New or existing not confirmed"])
        cable = d.get("cable")
        if not cable and status == "new" and not is_wireless(d):
            left_out.append([d["tag"], "Cable", "No cable recorded for this device"])
        if not cable or cable.get("existing"):
            continue
        ctype = cable.get("type") or "Cable, type not recorded"
        if status == "unknown":
            left_out.append([d["tag"], f"Cable: {ctype}", "Device status not confirmed"])
        elif cable.get("length_m") is None:
            unmeasured.setdefault(ctype, []).append(d["tag"])
            left_out.append([d["tag"], f"Cable: {ctype}", "Length not measured"])
        else:
            cables.setdefault(ctype, []).append((d["tag"], cable["length_m"]))
    assets = sc.index(data["assets"])
    for ds in groups.values():
        d, notes = ds[0], []
        guess = [x["tag"] for x in ds if str(x.get("notes") or "").startswith(SUGGESTED)]
        if not d.get("spec"):
            notes.append("Specification missing.")
        unsized = [x["tag"] for x in ds if needs_pipe_size(x, assets)]
        if unsized:
            notes.append(f"Pipe size not recorded: {sc.compress_tags(unsized)}.")
        vague = [x["tag"] for x in ds if unclear_air(x, data)]
        if vague:
            notes.append(f"The pollutants to measure are not named: {sc.compress_tags(vague)}. Do not order before they are chosen.")
        if any(medical_gas(x, assets, data["project"].get("site_type") == "hospital") for x in ds):
            notes.append("Medical gas: an approved medical gas specialist must select, fit and test it.")
        unsure = [x["tag"] for x in ds if x.get("system") == "electrical" and re.search(r"(energy|power|multifunction) meter", str(x.get("description")), re.I)
                  and not re.search(r"\bCTs?\b|current transformer|direct|whole current|rogowski", f"{x.get('description')} {x.get('spec')}", re.I)]
        if unsure:
            notes.append(f"CT operated or direct connected not stated, so no CTs are counted: {sc.compress_tags(unsure)}.")
        doubts = {q: None for q in (open_question(x, data) for x in ds) if q}
        if doubts:
            notes.append(f"Open question in the survey: {'; '.join(doubts)}.".replace("..", "."))
        if guess:
            notes.append(f"Suggested from standard practice, not surveyed: {sc.compress_tags(guess)}.")
        lines.append(line(FIELD, d.get("description") or d["tag"], d.get("spec"), len(ds), "No.",
                          CONFIRM if notes else SURVEY, sc.compress_tags(x["tag"] for x in ds), " ".join(notes)))
    for p in data["panels"]:
        if is_new(p):
            lines.append(line(PANEL, p.get("name") or "Controller panel", p.get("spec"), 1, "No.",
                              SURVEY if p.get("spec") else CONFIRM, p["tag"],
                              "Enclosure, controller and wiring. Controller must support the protocols in Checks."))
        else:
            left_out.append([p["tag"], p.get("name", ""),
                             "Already on site" if p.get("status") == "existing" else "New or existing not confirmed"])
    panels = sc.index(data["panels"])
    for panel, c in counts.items():
        for sig in sc.HARDWIRED:
            ch = channels.get((panel, sig)) or channels[sig]
            n = sc.modules_needed(c[sig], spare, ch)
            if not n:
                continue
            guess = assumed.get((panel, sig), 0)
            basis = f"{panel}: {count(c[sig], sig + ' point')} + {spare:g}% spare"
            if guess:
                basis += f" ({guess} assumed, not surveyed)"
            if panel not in panels:
                status, note = CONFIRM, "These points have no panel in the survey. Assign one, then recount."
            elif not is_new(panels[panel]):
                status, note = CONFIRM, "Check free channels in this panel first. No module may be needed."
            else:
                status, note = (CONFIRM if guess else SURVEY), "Must match the chosen controller. Omit if its built-in I/O is enough."
            lines.append(line(IO, f"{sig} module, {ch} channels", "", n, "No.", status, basis, note))
    waste = data["design"].get("cable_wastage_percent")
    waste = 10 if waste is None else waste
    for ctype in sorted(cables):
        runs, missing = cables[ctype], unmeasured.get(ctype)
        total = sum(m for _, m in runs)
        metres = math.ceil(round(total * (1 + waste / 100), 6))
        packed = math.ceil(round(metres / drum, 6)) * drum if drum else metres
        lines.append(line(CABLE, ctype, "", packed, "m",
                          CONFIRM if missing else SURVEY,
                          f"{total:g} m route + {waste:g}% wastage{f', in {drum:g} m packs' if drum else ''}: " + sc.compress_tags(t for t, _ in runs),
                          (f"Too low: {sc.compress_tags(missing)} not measured. " if missing else "") + ("" if drum else "Round up to the supplier's drum length.")))
    return lines, left_out


def device_values(d, assets):
    """Phases, pipe size and CT ratio for the allowance rules, from the device text first, then its asset."""
    text = f"{d.get('description') or ''} {d.get('spec') or ''}"
    asset = assets.get(d.get("asset"), {})
    dn = re.search(r"\bDN\s?(\d+)", text, re.I)
    dn = dn.group(1) if dn else asset.get("pipe_dn_mm")
    ct = re.search(r"\b(\d{2,5})\s*/\s*([15])\s*A\b", text)
    if re.search(r"(three|3)[- ]?(phase|ph)\b", text, re.I):
        phases = 3
    elif re.search(r"(single|1)[- ]?(phase|ph)\b", text, re.I):
        phases = 1
    else:
        phases = asset.get("phases")
    return text, {"dn": f"DN{dn:g}" if sc.is_num(dn) else f"DN{dn}" if dn else "pipe size not recorded",
                  "ct": f"{ct.group(1)}/{ct.group(2)} A" if ct else "ratio not recorded"}, phases


def needs_pipe_size(d, assets):
    """An inline water meter cannot be ordered without a pipe size."""
    text, values, _ = device_values(d, assets)
    return (d.get("system") in ("water", "hvac") and "air" not in text.lower() and "not recorded" in values["dn"]
            and bool(re.search(r"water meter|flow ?meter|btu meter|heat meter", text, re.I)) and not re.search(r"clamp[- ]?on", text, re.I))


def allowance_lines(data, counts, spare, rules):
    """Usual accessories the survey does not name. Every line says how its quantity was reached."""
    found, assets = {}, sc.index(data["assets"])

    def add(ln, tags):
        key = norm(ln["category"], ln["description"], ln["spec"])
        if key in found:
            found[key]["qty"] += ln["qty"]
            found[key]["tags"] += tags
        else:
            found[key] = dict(ln, tags=list(tags))

    new = [d for d in data["devices"] if is_new(d)]
    for d in new:
        text, values, phases = device_values(d, assets)
        for rule in rules["per_device"]:
            if d.get("system") not in rule["systems"] or not re.search(rule["match"], text, re.I):
                continue
            if rule.get("unless") and re.search(rule["unless"], text, re.I):
                continue
            host = assets.get(d.get("asset"), {})
            around = f"{text} {host.get('name')} {host.get('type')} {host.get('medium')}"
            for it in rule["items"]:
                if it.get("unless") and re.search(it["unless"], around, re.I):
                    continue
                spec, qty, note = it["spec"].format(**values), it["qty"], it["note"]
                if qty == "phases":
                    qty = phases or 3
                    if not phases:
                        note = "Phases not recorded, three assumed. " + note
                add(line(it["category"], it["description"], spec, qty, it["unit"],
                         CONFIRM if it.get("confirm") or "not recorded" in spec or not phases and it["qty"] == "phases" else ALLOWANCE,
                         "", note), [d["tag"]])
    zones = sc.index(data["zones"], "id")
    new_panels = [p["tag"] for p in data["panels"] if is_new(p)]
    for tag in new_panels:
        for it in rules["per_new_panel"]:
            add(line(it["category"], it["description"], it["spec"], it["qty"], it["unit"],
                     CONFIRM if it.get("confirm") else ALLOWANCE, "", it["note"]), [tag])
        for n in data["project"].get("network") or []:
            for it in rules["network"].get(n, []):
                add(line(NET, it["description"], it["spec"], 1, it["unit"], ALLOWANCE, "", it["note"]), [tag])
        channels = sum(math.ceil(round(counts.get(tag, {}).get(s, 0) * (1 + spare / 100), 6)) for s in sc.HARDWIRED)
        if channels:
            add(line(PANEL, "Terminal block", "2.5 mm², DIN rail", channels * 2, "No.", ALLOWANCE, "",
                     "Two per hardwired channel with spare. May be part of the panel price."), [tag])
    lines = [{**{k: v for k, v in f.items() if k != "tags"}, "basis": "For " + sc.compress_tags(f["tags"])} for f in found.values()]

    buses = {}
    for d in data["devices"]:
        if "rtu" in str(d.get("protocol") or "").lower() or "ms/tp" in str(d.get("protocol") or "").lower():
            buses.setdefault((d.get("panel") or "UNASSIGNED", d["protocol"]), []).append(d["tag"])
    if buses:
        segments = {k: math.ceil(len(v) / BUS_LIMIT) for k, v in buses.items()}
        lines.append(line(NET, "RS-485 end-of-line resistor", "120 or 150 ohm, to suit the cable and controller", 2 * sum(segments.values()), "No.", ALLOWANCE,
                          "; ".join(f"{k[0]} {k[1]}: {count(len(v), 'device')}, {count(segments[k], 'segment')}" for k, v in buses.items()),
                          "Often built into the controller or meter."))
    ip = [d["tag"] for d in data["devices"] if re.search(r"tcp|/ip\b", str(d.get("protocol") or ""), re.I)]
    if len(ip) > 1:
        lines.append(line(NET, "Ethernet switch", "Industrial, DIN rail, ports to suit", 1, "No.", ALLOWANCE,
                          f"{len(ip)} networked devices: {sc.compress_tags(ip)}", "Omit if they join the site network at their own location."))
    for proto, item in (("lorawan", "LoRaWAN gateway"), ("m-bus", "M-Bus level converter")):
        tags = [d["tag"] for d in data["devices"] if proto in str(d.get("protocol") or "").lower()]
        if tags:
            lines.append(line(NET, item, "", 1, "No.", CONFIRM, f"{len(tags)} devices: {sc.compress_tags(tags)}",
                              "One assumed. A radio coverage test or the bus load sets the number."))

    runs = [d for d in data["devices"] if d.get("cable") and not d["cable"].get("existing") and d.get("status") in ("new", "existing")]
    if runs:
        metres = sum(d["cable"].get("length_m") or 0 for d in runs)
        if metres:
            lines.append(line(CABLE, "Conduit or cable tray with fixings", "Type and size to suit the area", math.ceil(metres), "m", CONFIRM,
                              f"{metres:g} m, the sum of all measured cable routes",
                              "Upper limit. Cables that share a route need less, so measure shared routes and free space in existing tray."))
        fed = [d for d in runs if is_new(d) and d.get("protocol") and d.get("system") in ("air_quality", "hvac")
               and d["cable"].get("length_m") and "power" not in str(d["cable"].get("type") or "").lower()]
        if fed:
            route = sum(d["cable"]["length_m"] for d in fed)
            lines.append(line(CABLE, "24 V DC power cable for bus sensors", "2-core, size to suit load and voltage drop", math.ceil(round(route * 1.1, 6)),
                              "m", CONFIRM, f"{route:g} m bus route + 10%: {sc.compress_tags(d['tag'] for d in fed)}",
                              "Omit if a combined data and power cable or a local supply is used."))
        floor = {p["tag"]: zones.get(p.get("zone"), {}).get("floor") for p in data["panels"]}
        crossing = [d["tag"] for d in runs if floor.get(d.get("panel")) and zones.get(d.get("zone"), {}).get("floor")
                    and zones[d["zone"]]["floor"] != floor[d["panel"]]]
        if crossing:
            lines.append(line(CABLE, "Fire stopping at floor and wall openings", "To keep the fire rating of the floor or wall", 1, "Lot", CONFIRM,
                              f"Cables that change floor: {sc.compress_tags(crossing)}", "Count the openings on site. Follow local fire rules."))
        lines.append(line(CABLE, "Cable gland", "Size to suit the cable", 2 * len(runs), "No.", ALLOWANCE,
                          f"Two for each of {count(len(runs), 'new cable run')}", ""))
    labels = len(new) + len(new_panels) + 2 * len(runs)
    if labels:
        lines.append(line(CABLE, "Engraved or printed tag label", "", labels, "No.", ALLOWANCE,
                          " + ".join([count(n, w) for n, w in ((len(new), "device"), (len(new_panels), "panel")) if n] + [f"both ends of {count(len(runs), 'cable')}"] * bool(runs)), ""))
    total = sum(sum(c.values()) for c in counts.values())
    if total:
        lines.append(line(SOFTWARE, "Digital twin or monitoring platform licence", f"At least {total} data points", 1, "Lot", CONFIRM,
                          f"{total} points", "Agree cloud or on-site hosting, term and user count."))
    if new or new_panels:
        lines.append(line(SERVICE, "Installation and wiring", "", 1, "Lot", ALLOWANCE,
                          ", ".join(count(n, w) for n, w in ((len(new), "device"), (len(new_panels), "panel"), (len(runs), "cable run")) if n), "Price after the site access rules are agreed."))
        lines.append(line(SERVICE, "Programming, point testing and handover", "", 1, "Lot", ALLOWANCE if total else CONFIRM,
                          f"{total} points" if total else "Signals not listed yet", ""))
    return lines


def read_io(path, data, declined=()):
    """Point counts, spare and module sizes from an IO summary workbook, found by header name."""
    from openpyxl import load_workbook
    try:
        wb = load_workbook(path, data_only=True)
    except Exception as e:
        sys.exit(f"Cannot read {path}: {e}")

    def rows(sheet, needed):
        if sheet not in wb.sheetnames:
            return None
        it = wb[sheet].iter_rows(values_only=True)
        for head in it:
            names = [str(h or "").strip().lower() for h in head]
            if all(n in names for n in needed):
                return [dict(zip(names, r)) for r in it if any(v not in (None, "") for v in r)]
        return None

    points = rows("IO List", ["point tag", "panel", "signal"])
    if points is None:
        sys.exit(f"{path}: needs a sheet 'IO List' with the columns Point tag, Panel and Signal")
    counts = {p["tag"]: dict.fromkeys(sc.SIGNALS, 0) for p in data["panels"]}
    assumed, notes, tags, survey = {}, [], set(), sc.index(data["points"])
    devices, absent = sc.index(data["devices"]), {}
    for p in points:
        tag, panel, sig = str(p["point tag"] or "").strip(), str(p["panel"] or "UNASSIGNED").strip(), str(p["signal"] or "").strip().upper()
        if str(p.get("device") or "").strip() in declined:
            continue
        if sig not in sc.SIGNALS:
            sys.exit(f"{path}: point {tag} has signal '{sig}', expected {', '.join(sc.SIGNALS)}")
        if tag in tags:
            sys.exit(f"{path}: point {tag} is listed twice")
        tags.add(tag)
        counts.setdefault(panel, dict.fromkeys(sc.SIGNALS, 0))[sig] += 1
        if str(p.get("assumed") or "").strip().lower() in ("yes", "true", "y", "1") or survey.get(tag, {}).get("assumed"):
            assumed[panel, sig] = assumed.get((panel, sig), 0) + 1
        dev = str(p.get("device") or "").strip()
        if dev and dev not in devices:
            absent[dev] = True
    if absent:
        notes.append(f"Devices in the IO summary but not in the survey, so not bought here: {sc.compress_tags(absent)}")
    extra, missing = sorted(tags - set(survey)), sorted(set(survey) - tags)
    if extra:
        notes.append(f"{len(extra)} point(s) only in the IO summary, counted here: {sc.compress_tags(extra)}")
    if missing:
        notes.append(f"{len(missing)} survey point(s) not in the IO summary, not counted here: {sc.compress_tags(missing)}")
    spare, channels = sc.spare_percent(data), sc.module_channels(data)
    if "Modules" in wb.sheetnames:
        v = wb["Modules"]["B1"].value
        if sc.is_num(v) and v >= 0:
            spare = v
        for r in rows("Modules", ["panel", "signal", "channels per module"]) or []:
            n = r["channels per module"]
            if sc.is_num(n) and n >= 1:
                channels[str(r["panel"]), str(r["signal"])] = int(n)
    return counts, assumed, spare, channels, notes


def read_extras(path, lines):
    """Add the lines in the file. 'replaces' swaps out an allowance line by its description."""
    try:
        extras = json.loads(pathlib.Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        sys.exit(f"Cannot read {path}: {e}")
    if not isinstance(extras, list) or not all(isinstance(x, dict) for x in extras):
        sys.exit(f"{path}: must be a list of lines")
    for i, x in enumerate(extras, 1):
        if x.get("replaces"):
            hits = [ln for ln in lines if norm(ln["description"]) == norm(x["replaces"]) and ln.get("origin") == "allowance"]
            if not hits:
                sys.exit(f"{path} line {i}: no allowance line is called '{x['replaces']}'")
            lines[:] = [ln for ln in lines if ln not in hits]
            if x.get("qty") == 0:
                continue
        bad = [k for k in ("category", "description", "unit", "basis") if not x.get(k)]
        if bad or not sc.is_num(x.get("qty")) or x["qty"] <= 0:
            sys.exit(f"{path} line {i}: needs category, description, unit, basis and a qty above zero")
        if x["category"] not in CATEGORIES or x.get("status", CONFIRM) not in STATUSES:
            sys.exit(f"{path} line {i}: category must be one of {CATEGORIES}, status one of {STATUSES}")
        lines.append(line(x["category"], x["description"], x.get("spec"), x["qty"], x["unit"],
                          x.get("status", CONFIRM), x["basis"], x.get("note")))
        lines[-1]["make"] = x.get("make", "")


def read_prices(path):
    prices, rows = {}, []
    if str(path).lower().endswith(".xlsx"):
        from openpyxl import load_workbook
        try:
            table_rows = [["" if v is None else str(v) for v in r] for r in load_workbook(path, data_only=True).worksheets[0].iter_rows(values_only=True)]
        except Exception as e:
            sys.exit(f"Cannot read {path}: {e}")
    else:
        with open(path, newline="", encoding="utf-8-sig") as f:
            table_rows = list(csv.reader(f))
    for n, r in enumerate(table_rows, 1):
        if rows or {"description", "unit_price"} <= {str(v).strip().lower() for v in r}:
            rows.append((n, r))
    if not rows:
        sys.exit("The price file needs the columns description, spec, unit_price")
    if rows:
        heads = [h.strip().lower() for h in rows[0][1]]
        for n, r in rows[1:]:
            row = dict(zip(heads, r))
            if not (row.get("unit_price") or "").strip():
                continue
            try:
                value = float(row["unit_price"].replace(",", ""))
            except ValueError:
                sys.exit(f"Price file row {n}: '{row['unit_price']}' is not a number")
            if not math.isfinite(value) or value < 0:
                sys.exit(f"Price file row {n}: price must be zero or more")
            key = norm(row["description"], row.get("spec"))
            if key in prices:
                sys.exit(f"Price file row {n}: '{row['description']}' is listed twice")
            prices[key] = value
    return prices


def write_rfq(path, lines, profile):
    """One row per item to quote. Survey text that looks like a formula gets a leading apostrophe."""
    def safe(v):
        return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@") else v
    merged = {}
    for ln in lines:
        merged.setdefault(norm(ln["description"], ln["spec"]) + (ln["unit"],), []).append(ln)
    heads = ["category", "description", "spec", "qty", "unit", "preferred_make", "make_model_offered", "unit_price", "lead_time", "quantity_is"]
    rows = [[g[0]["category"], g[0]["description"], g[0]["spec"], sum(x["qty"] for x in g), g[0]["unit"], cp.make_for(profile, g[0]), "", None, "",
             "Provisional" if any(x["status"] == CONFIRM for x in g) else "For quotation"] for g in merged.values()]
    if str(path).lower().endswith(".xlsx"):
        wb = Workbook()
        ws = wb.active
        ws.title = "Price request"
        put(ws, 1, 1, "Please fill the yellow cells and keep the other text as it is. Provisional quantities may change.", wrap=False)
        end = table(ws, 3, heads, rows, [22, 32, 40, 8, 7, 18, 22, 12, 12, 14])
        for r in range(4, end):
            for c in (7, 8, 9):
                ws.cell(r, c).fill = INPUT
            ws.cell(r, 8).number_format = "#,##0.00"
        ws.freeze_panes = "C4"
        page(ws)
        save(wb, path)
        return
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(heads)
        w.writerows([safe(v) for v in r] for r in rows)


def free_channels(counts, spare, channels):
    """{(panel, signal): (used, free)} for the modules in the BOM."""
    out = {}
    for panel, c in counts.items():
        for sig in sc.HARDWIRED:
            if c[sig]:
                ch = channels.get((panel, sig)) or channels[sig]
                out[panel, sig] = c[sig], sc.modules_needed(c[sig], spare, ch) * ch - c[sig]
    return out


def checks(data, warnings, notes, unused, counts, spare, channels):
    out = [["Open", w] for w in sc.group_warnings(warnings)] + [["Signals", n] for n in notes]
    out += [["Survey gap", f"{g.get('item', '')}: {g.get('action', '')}"] for g in sc.group_gaps(data["gaps"])]
    out += [["Site access", str(t)] for t in data["project"].get("access_limits") or []]
    for (panel, sig), (used, free) in free_channels(counts, spare, channels).items():
        if free < 2:
            out.append(["Spare I/O", f"{panel}: {count(free, 'free ' + sig + ' channel')} after {used} used. Many specifications ask for at least two of each type."])
    protocols = {}
    for d in data["devices"]:
        if d.get("protocol"):
            protocols.setdefault((d.get("panel") or "UNASSIGNED", d["protocol"]), []).append(d["tag"])
    out += [["Protocol", f"{k[0]} must support {k[1]} for {sc.compress_tags(v)}"] for k, v in protocols.items()]
    out += [["Protocol", f"{k[0]} {k[1]}: {len(v)} devices is above {BUS_LIMIT} on one RS-485 segment"]
            for k, v in protocols.items() if "rtu" in k[1].lower() and len(v) > BUS_LIMIT]
    bus = [d["tag"] for d in data["devices"] if is_new(d) and d.get("protocol") and not is_wireless(d)]
    if bus:
        out.append(["Power", f"Power cable is not counted for {sc.compress_tags(bus)}. Confirm how each is supplied."])
    out += [["Assumption", str(t)] for t in data["design"].get("assumptions") or []]
    out += [["Unused price", " / ".join(k)] for k in unused]
    return out or [["None", "No open checks"]]


def write_book(path, data, lines, left_out, notes, prices, currency, allowances, profile):
    cur = f" ({currency})" if currency else ""
    cols = cp.columns(profile, currency)
    at = {f: get_column_letter(i) for i, (f, _, _) in enumerate(cols, 1) if f != "blank"}
    pos = {f: i for i, (f, _, _) in enumerate(cols, 1) if f != "blank"}
    wb = Workbook()
    summary = wb.active
    summary.title = "Summary"
    ws = wb.create_sheet("BOM")
    put(ws, 1, 1, f"Bill of materials: {data['project'].get('name', 'Untitled')}", bold=True, wrap=False)
    note = "Yellow cells can be changed. Amounts and totals follow."
    put(ws, 2, 1, ("Made-up example data. " if data["project"].get("example") else "") + note, wrap=False)
    rows = []
    for i, ln in enumerate(lines, 1):
        r = i + 4
        values = {**ln, "item": i, "make": cp.make_for(profile, ln), "unit_price": prices.get(norm(ln["description"], ln["spec"])),
                  "amount": Formula(f'=IF({at["unit_price"]}{r}="","",{at["qty"]}{r}*{at["unit_price"]}{r})'), "blank": ""}
        rows.append([values[f] for f, _, _ in cols])
    end = table(ws, 4, [h for _, h, _ in cols], rows, [w for _, _, w in cols])
    last = end - 1
    colours = {ALLOWANCE: PatternFill("solid", fgColor="E3EBEF"), CONFIRM: PatternFill("solid", fgColor="F6C9BE")}
    for r in range(5, end):
        for c, (f, _, _) in enumerate(cols, 1):
            if f in ("make", "qty", "unit_price", "blank"):
                ws.cell(r, c).fill = INPUT
            if f in ("unit_price", "amount"):
                ws.cell(r, c).number_format = "#,##0.00"
        status = ws.cell(r, pos["status"])
        if status.value in colours:
            status.fill = colours[status.value]
    ws.freeze_panes = f"{get_column_letter(pos['description'] + 1)}5" if pos["description"] <= 4 else "A5"
    ws.auto_filter.ref = f"A4:{get_column_letter(len(cols))}{last}"
    ws.print_title_rows = "4:4"
    page(ws)

    s, p = summary, data["project"]
    def rng(field):
        return f"BOM!${at[field]}$5:${at[field]}${last}"

    put(s, 1, 1, "Bill of materials" + (f" by {profile['company']}" if profile.get("company") else ""), bold=True, wrap=False)
    row = 2
    for label, key in (("Project", "name"), ("Client", "client"), ("Site", "site"), ("Survey date", "survey_date")):
        if p.get(key):
            put(s, row, 1, label, bold=True)
            put(s, row, 2, str(p[key]), wrap=False)
            row += 1
    row += 1
    used = [c for c in CATEGORIES if any(ln["category"] == c for ln in lines)]
    top = row + 1
    body = [[c, Formula(f"=COUNTIF({rng("category")},A{top + i})"),
             Formula(f'=COUNTIFS({rng("category")},A{top + i},{rng("unit_price")},"")'),
             Formula(f"=SUMIF({rng("category")},A{top + i},{rng("amount")})")] for i, c in enumerate(used)]
    bottom = top + len(used)
    body.append(["Total of priced lines"] + [Formula(f"=SUM({c}{top}:{c}{bottom - 1})") for c in "BCD"])
    row = table(s, row, ["Category", "Lines", "Lines without a price", "Amount" + cur], body, [34, 18, 22, 18])
    for r in range(top, row):
        s.cell(r, 4).number_format = "#,##0.00"
    for c in s[bottom]:
        c.font = Font(bold=True)
    put(s, row, 1, Formula(f'=IF(C{bottom}>0,"The total is incomplete: "&C{bottom}&" lines have no price.","Every line has a price.")'))
    put(s, row + 1, 1, "Taxes, duties and contingency are not included.", wrap=False)
    meaning = {SURVEY: "Counted from the survey or IO summary", ALLOWANCE: "Usual accessory added by rule",
               CONFIRM: "Do not order until the note is settled"}
    table(s, row + 3, ["Status", "Lines", "Meaning"],
          [[k, Formula(f"=COUNTIF({rng("status")},A{row + 4 + i})"), meaning[k]] for i, k in enumerate(STATUSES)])
    page(s, landscape=False)

    ws = wb.create_sheet("Not Counted")
    outside = ["Taxes, duties, freight and contingency", "Repair of faults listed in the survey findings", "Builder's work, scaffolding and permits"]
    if not allowances:
        outside += ["Accessories, containment, network parts, software and services (allowances were turned off)"]
    table(ws, 1, ["Tag", "Item", "Reason"], merged(left_out) + [["", t, "Outside this BOM"] for t in outside], [18, 70, 36])
    page(ws)
    ws = wb.create_sheet("Checks")
    keys = {norm(ln["description"], ln["spec"]) for ln in lines}
    table(ws, 1, ["Type", "Detail"], notes([k for k in prices if k not in keys]), [16, 110])
    page(ws)
    save(wb, path)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("survey")
    ap.add_argument("output")
    ap.add_argument("--io")
    ap.add_argument("--extras")
    ap.add_argument("--rfq")
    ap.add_argument("--prices")
    ap.add_argument("--currency", default="")
    ap.add_argument("--no-allowances", action="store_true")
    ap.add_argument("--profile")
    ap.add_argument("--no-profile", action="store_true")
    a = ap.parse_args()
    data = sc.load(a.survey)
    rules = json.loads(RULES.read_text(encoding="utf-8"))
    known = COUNTED + [it["description"] for it in rules["per_new_panel"] + [x for g in rules["network"].values() for x in g]
                       + [x for g in rules["per_device"] for x in g["items"]]]
    found = None if a.no_profile else cp.find(a.survey, a.profile)
    profile = cp.load(found, CATEGORIES, STATUSES, known)
    if found:
        print(f"Using company settings from {found}")
        cp.apply_design(profile, data)
    currency = a.currency or profile.get("currency") or ""
    warnings = sc.report_checks(data)
    io_notes, declined = [], drop_declined(data)
    if a.io:
        counts, assumed, spare, channels, io_notes = read_io(a.io, data, {r[0] for r in declined})
        if spare != sc.spare_percent(data):
            io_notes.append(f"The IO summary uses {spare:g}% spare, the survey or company settings {sc.spare_percent(data):g}%. {spare:g}% is used here.")
        for n in io_notes:
            print("NOTE   ", n, file=sys.stderr)
    else:
        counts, assumed, spare, channels = sc.panel_counts(data), {}, sc.spare_percent(data), sc.module_channels(data)
        devices = sc.index(data["devices"])
        for p in data["points"]:
            if p.get("assumed"):
                k = (devices[p["device"]].get("panel") or "UNASSIGNED", p["signal"])
                assumed[k] = assumed.get(k, 0) + 1
    lines, left_out = survey_lines(data, counts, spare, channels, assumed, profile.get("cable_drum_m") or 0)
    left_out = declined + left_out
    if not a.no_allowances:
        extra = allowance_lines(data, counts, spare, cp.merge_rules(profile, rules))
        lines += [dict(ln, origin="allowance") for ln in cp.adjust(profile, extra)]
    if a.extras:
        read_extras(a.extras, lines)
    if not lines:
        sys.exit("Nothing to buy: the survey has no new devices, panels, points or cable.")
    silent = [d["tag"] for d in data["devices"] if is_new(d) and d["tag"] not in {p["device"] for p in data["points"]}]
    if silent and not a.io:
        io_notes.append(f"I/O modules are not counted for devices without listed signals: {sc.compress_tags(silent)}")
        print("NOTE   ", io_notes[-1], file=sys.stderr)
    lines.sort(key=lambda ln: CATEGORIES.index(ln["category"]))
    prices = read_prices(a.prices) if a.prices else {}
    write_book(a.output, data, lines, left_out, lambda unused: checks(data, warnings, io_notes, unused, counts, spare, channels),
               prices, currency, not a.no_allowances, profile)
    if a.rfq:
        write_rfq(a.rfq, lines, profile)

    for ln in lines:
        print(f"{ln['qty']:>5} {ln['unit']:<4} {ln['description']}  [{ln['status']}; {ln['basis']}]")
    priced = sum(norm(ln["description"], ln["spec"]) in prices for ln in lines)
    by = ", ".join(f"{sum(ln['status'] == s for ln in lines)} {s.lower()}" for s in STATUSES)
    print(f"Wrote {a.output}: {len(lines)} lines ({by}), {priced} priced, {len(left_out)} item(s) not counted")


if __name__ == "__main__":
    main()
