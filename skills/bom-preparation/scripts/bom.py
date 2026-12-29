#!/usr/bin/env python3
"""Build a bill of materials workbook from survey.json.

Usage: python3 bom.py survey.json bom.xlsx [options]

  --io io-summary.xlsx    count I/O modules from an IO summary instead of the survey points
  --extras extras.json    add lines, or replace an allowance line (see references/bom-rules.md)
  --rfq rfq.xlsx          also write a price request list for suppliers (.xlsx or .csv)
  --prices prices.csv     read unit prices: a filled-in RFQ file, or any .xlsx or .csv with the
                          columns description, spec, unit_price
  --client client.xlsx    also write a copy for the client, as values, without prices, makes and notes
  --boq boq.xlsx          also write a bill of quantities with rates for supply and for installation
  --models models.json    makes and models to compare, each with its source (see references/bom-rules.md)
  --currency INR          label for the price columns
  --no-allowances         list only what the survey names
Extra sheets: Options (devices outside the base scope), Existing Equipment, Holds, Man-hours, Technical Data,
Makes and Models, Power and Cable Schedule.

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
import shutil
import sys
import tempfile

import boq
import company_profile as cp
import engineering as en
import house_style
import schedules
import survey_common as sc
from xlsx_common import INPUT, Font, Formula, PatternFill, Workbook, get_column_letter, page, put, save, table

PREFIX = dict(zip(("Field devices", "Meters and field accessories", "Panels and control", "I/O modules", "Cable and containment",
                   "Network", "Software", "Services"), "MAPICNSV"))
TBD = "TBD"  # shown as the quantity of something nobody has measured yet
FIELD, ACCESSORY, PANEL, IO, CABLE, NET, SOFTWARE, SERVICE = CATEGORIES = [
    "Field devices", "Meters and field accessories", "Panels and control", "I/O modules",
    "Cable and containment", "Network", "Software", "Services"]
SURVEY, ALLOWANCE, CONFIRM = STATUSES = ["Survey", "Allowance", "Confirm first"]
SUGGESTED = "Added from standard practice"  # note the IO summary skill puts on devices it adds
RULES = pathlib.Path(__file__).resolve().parent.parent / "assets" / "allowances.json"


# Accessories counted in code. The rest are in assets/allowances.json.
COUNTED = ["Terminal block", "24 V DC power cable for bus sensors", "Fire stopping at floor and wall openings",
           "Ethernet switch", "RS-485 end-of-line resistor", "LoRaWAN gateway", "EnOcean gateway", "Protocol converter", "M-Bus level converter",
           "Conduit or cable tray with fixings", "Cable gland", "Engraved or printed tag label",
           "Digital twin or monitoring platform licence", "Pipe jointing materials", "Leak test and commissioning sundries",
           "Power supply for meters and converters", "Analog input channel on the wireless I/O box", "Installation and wiring", "Programming, point testing and handover"]


def norm(*parts):
    return tuple(" ".join(str(p or "").lower().split()).lstrip("' ") for p in parts)


def line(category, description, spec, qty, unit, status, basis, note=""):
    return dict(category=category, description=description, spec=spec or "", qty=qty, unit=unit,
                status=status, basis=basis, note=note or "")


def count(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


def is_new(row):
    return row.get("status") == "new"


def is_bridge_box(panel):
    """A wireless bridge or interface box passes data to a gateway. It needs no internet connection of its own."""
    text = f"{panel.get('name')} {panel.get('spec')}"
    return bool(re.search(sc.BRIDGE + r"|i/?o box|\bnode\b", text, re.I)) and not re.search(r"gateway", text, re.I)


def is_wireless(device):
    return en.is_wireless(device)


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
QUALITY = r"\bph\b|\btds\b|conductivity|turbidity|chlorine|\borp\b|dissolved oxygen|\bcod\b|\bbod\b|\btss\b|hardness"


def unclear_air(d, data):
    """An air quality sensor with no pollutant named, in its text or its points, cannot be ordered. Temperature and humidity do not count."""
    text = f"{d.get('description')} {d.get('spec')} {d.get('purpose')}"
    points = " ".join(str(p.get("description")) for p in data["points"] if p["device"] == d["tag"])
    return bool(re.search(r"air[ -]quality|\biaq\b|\baqi\b", text, re.I)) and not re.search(AIR, f"{text} {points}", re.I)


def unclear_water(d, data):
    """A water quality sensor with no parameter named cannot be ordered."""
    points = " ".join(str(p.get("description")) for p in data["points"] if p["device"] == d["tag"])
    text = f"{sc.own_text(d)} {d.get('purpose')}"
    if re.search(r"flow|level|pressure|energy|water meter", str(d.get("description")), re.I) and "quality" not in str(d.get("description")).lower():
        return False  # it measures something else, and quality is only a remark
    return bool(re.search(r"water quality|effluent (quality|analy)", text, re.I)) and not re.search(QUALITY, f"{text} {points}", re.I)


def medical_gas(d, assets, hospital=False):
    return sc.is_medical_gas(d, assets.get(d.get("asset")), hospital)


def pipe_mismatch(d, assets):
    """Text when an inline meter and its pipe have different sizes, or ''."""
    pipe = assets.get(d.get("asset"), {}).get("pipe_dn_mm")
    own = list(sc.pipe_sizes(sc.own_text(d)))
    if not sc.is_num(pipe) or not own or int(own[0]) == pipe or not re.search(r"meter", sc.own_text(d), re.I) or re.search(r"clamp|insertion", sc.own_text(d), re.I):
        return ""
    return f"DN{own[0]} meter on a DN{pipe:g} pipe"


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


def controller_plan(data, counts, spare, frames):
    """One row per panel with points: the smallest company frame that holds them and its network devices, or no frame when none is listed or fits."""
    needs = {g["panel"]: g for g in en.gateways(data, spare)}
    panels, assets, rows = sc.index(data["panels"]), sc.index(data["assets"]), []
    zones = sc.index(data["zones"], "id")
    for tag, c in counts.items():
        need = {s: math.ceil(round(c[s] * (1 + spare / 100), 6)) for s in sc.HARDWIRED}
        p = panels.get(tag, {})
        served = list(dict.fromkeys(str(assets.get(d.get("asset"), {}).get("name") or d.get("asset")) for d in data["devices"] if (d.get("panel") or "UNASSIGNED") == tag and d.get("asset")))
        row = {"panel": tag, "place": zones.get(p.get("zone"), {}).get("name") or "", "serves": served, "points": dict(c), "need": need,
               "frame": "", "spec": "", "expansions": 0, "expansion_spec": "", "free": None, "supply": p.get("power_available"),
               "network": needs.get(tag), "refused": [], "unverified": [], "formula": "; ".join(f"{s}: {c[s]} x {1 + spare / 100:g} = {need[s]}" for s in sc.HARDWIRED if c[s])}
        wired = any(c[s] for s in sc.HARDWIRED)
        if wired or needs.get(tag):
            fits = []
            for f in frames or []:
                if not wired and not any(k in f for k in cp.NETWORK_KEYS):
                    continue  # nothing says that this controller can carry network devices
                problems = en.frame_limits(f, needs[tag]) if tag in needs else []
                if problems:
                    row["refused"].append(f"{f['name']}: {', '.join(problems)}")
                    continue
                e = f.get("expansion") or {}
                for n in range(int(e.get("max", 0)) + 1):
                    have = {s: f.get(s, 0) + n * e.get(s, 0) for s in sc.HARDWIRED}
                    universal = f.get("universal", 0) + n * e.get("universal", 0)
                    short = {s: max(0, need[s] - have[s]) for s in sc.HARDWIRED}
                    # A universal channel is an input, unless the profile says that it can also be an output
                    if sum(short.values()) <= universal and (f.get("universal_outputs") or not short["AO"] + short["DO"]):
                        total = sum(have.values()) + universal
                        fits.append((n, total, f, total - sum(c[s] for s in sc.HARDWIRED)))
                        break
            if fits:
                unknown = lambda f: en.frame_unknowns(f, needs[tag]) if tag in needs else []
                n, _, f, free = min(fits, key=lambda x: (bool(unknown(x[2])), x[1], x[0]))  # one that is known to carry the network comes first
                row["unverified"] = unknown(f)
                show = lambda x: ", ".join(f"{x[s]} {s}" for s in (*sc.HARDWIRED, "universal") if x.get(s))
                row.update(frame=f["name"], spec=show(f), expansions=n, expansion_spec=show(f.get("expansion") or {}), free=free)
        rows.append(row)
    return rows


def bus_floors(data):
    """{panel: number of floors with devices on its wired bus}. A meter behind a converter is on the converter's side."""
    zones, levels, behind = sc.index(data["zones"], "id"), {}, sc.read_by(data)
    for d in data["devices"]:
        if d["tag"] not in behind and d.get("protocol") and (en.kind_of(en.protocol_of(d)) in ("serial", "bus") or "485" in d["protocol"]):
            levels.setdefault(d.get("panel") or "UNASSIGNED", set()).add(zones.get(d.get("zone"), {}).get("floor"))
    return {k: len(v - {None}) for k, v in levels.items()}


def survey_lines(data, counts, spare, channels, assumed, drum=0, frames=(), models=()):
    """Lines the survey supports directly. Returns (lines, left_out)."""
    lines, left_out, groups, cables, unmeasured, no_cable = [], [], {}, {}, {}, []
    old = sc.replaced(data)
    undecided = {d["tag"] for d in data["devices"] if d.get("status", "unknown") == "unknown"}
    for d in data["devices"]:
        status = d.get("status", "unknown")
        if sc.not_a_device(d):
            left_out.append([d["tag"], d.get("description", ""), f"Covered by {d['covered_by']}" if d.get("covered_by") else "Calculated from other meters"])
            continue
        if status == "new" or status == "unknown" and d.get("action") == "integrate_or_replace":
            groups.setdefault(norm(d.get("description") or d["tag"], d.get("spec")), []).append(d)
        else:
            left_out.append([d["tag"], d.get("description", ""),
                             f"Replaced by {old[d['tag']]}" if d["tag"] in old else "Already on site" if status == "existing" else "New or existing not confirmed"])
        cable = d.get("cable")
        if not cable and status == "new" and not is_wireless(d):
            left_out.append([d["tag"], "Cable", "No cable recorded for this device"])
            no_cable.append(d["tag"])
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
        if any(sc.is_refrigerant_line(x, assets.get(x.get("asset"))) for x in ds):
            notes.append("Refrigerant line: a refrigeration contractor must select, isolate, fit and pressure test it."
                         + (" Ammonia needs steel or stainless wetted parts, never copper or brass." if any(
                             re.search(r"ammonia|r-?717|nh3", f"{sc.own_text(x)} {sc.around(assets.get(x.get('asset'), {}))}", re.I) for x in ds) else ""))
        if any(re.search(r"vibration", sc.own_text(x), re.I) and sc.is_medical_gas({"description": "pressure"}, assets.get(x.get("asset")), data["project"].get("site_type") == "hospital") for x in ds):
            notes.append("On medical gas plant: get the plant owner's approval before fitting.")
        quality = [x["tag"] for x in ds if unclear_water(x, data)]
        if quality:
            notes.append(f"What to measure in the water is not named: {sc.compress_tags(quality)}. Do not order before it is chosen.")
        sizes = list(dict.fromkeys(t for t in (pipe_mismatch(x, assets) for x in ds) if t))
        if sizes:
            notes.append(f"{'; '.join(sizes)}: check the flow range and pressure loss, and choose a reducing spool or a bypass.")
        either = [x["tag"] for x in ds if x.get("action") == "integrate_or_replace"]
        if either:
            notes.append(f"Integrate the existing meter or replace it: {sc.compress_tags(either)}. Check its output first, then buy only if it has none.")
        if any(re.search(r"ultrasonic", sc.own_text(x), re.I) and not re.search(r"clamp|insertion|full[- ]?bore|in-?line|flanged|level", sc.own_text(x), re.I) for x in ds):
            notes.append("Clamp-on, insertion or full bore is not stated.")
        unsure = [x["tag"] for x in ds if x.get("system") == "electrical" and re.search(r"(energy|power|multifunction) meter", str(x.get("description")), re.I)
                  and not re.search(r"\bCTs?\b|current transformer|direct|whole current|rogowski", f"{x.get('description')} {x.get('spec')}", re.I)]
        if unsure:
            notes.append(f"CT operated or direct connected not stated, so no CTs are counted: {sc.compress_tags(unsure)}.")
        doubts = {q: None for q in (open_question(x, data) for x in ds) if q}
        if doubts:
            notes.append(f"Open question in the survey: {'; '.join(doubts)}.".replace("..", "."))
        billing = [x["tag"] for x in ds if re.search(r"meter", str(x.get("description")), re.I) and re.search(r"\bbill|invoice|recharge|charge (the )?tenant|resale", f"{x.get('purpose')} {x.get('notes')}", re.I)]
        if billing:
            notes.append(f"Used for billing: {sc.compress_tags(billing)}. Check the accuracy, type approval and sealing that local rules and the lease ask for.")
        if guess:
            notes.append(f"Suggested from standard practice, not surveyed: {sc.compress_tags(guess)}.")
        found = [m for m, _, ok in schedules.candidates(ds, {"description": str(d.get("description") or d["tag"]), "spec": str(d.get("spec") or "")}, models, size_of(assets)) if ok]
        lines.append(line(FIELD, d.get("description") or d["tag"], d.get("spec"), len(ds), "No.",
                          CONFIRM if notes else SURVEY, sc.compress_tags(x["tag"] for x in ds), " ".join(notes)))
        lines[-1].update(devices=ds, model=f"{found[0]['make']} {found[0]['model']} or equal" if found else "")
    plan, tall = controller_plan(data, counts, spare, frames), {k for k, v in bus_floors(data).items() if v > 3}
    framed = {r["panel"] for r in plan if r["frame"]}
    alike = {}
    for p in data["panels"]:
        if is_new(p):
            name = re.sub(r"[\s#-]*(no\.?\s*)?\d+[a-z]?$", "", p.get("name") or "", flags=re.I) or p.get("name") or "Controller panel"
            alike.setdefault((name, p.get("spec"), p["tag"] in framed, p["tag"] in tall), []).append(p)
        else:
            left_out.append([p["tag"], p.get("name", ""),
                             "Already on site" if p.get("status") == "existing" else "New or existing not confirmed"])
    for (name, spec, frame, spread), ps in alike.items():
        lines.append(line(PANEL, name if len(ps) > 1 else ps[0].get("name") or name, spec, len(ps), "No.", SURVEY if spec and not spread else CONFIRM, sc.compress_tags(p["tag"] for p in ps),
                          "Check its enclosure rating, device limit and supply." if is_bridge_box(ps[0]) else
                          ("Enclosure and wiring only. The controller is listed separately." if frame else "Enclosure, controller and wiring.") + " Controller must support the protocols in Checks."
                          + (" Its bus devices are on more than three floors, so more gateways may be needed." if spread else "")))
    panels = sc.index(data["panels"])
    by_tag, open_points = sc.index(data["devices"]), {}
    for p in data["points"]:
        if p["device"] in undecided:
            k = (by_tag[p["device"]].get("panel") or "UNASSIGNED", p["signal"])
            open_points[k] = open_points.get(k, 0) + 1
    merged_io = {}
    data["controllers"] = plan
    chosen = {}
    for row in plan:
        if row["frame"] and row["expansions"] >= 0:
            chosen.setdefault(row["frame"], []).append(row)
    for name, rows in chosen.items():
        guess = any(assumed.get((r["panel"], s)) or open_points.get((r["panel"], s)) for r in rows for s in sc.HARDWIRED)
        old_panel = [r["panel"] for r in rows if r["panel"] not in panels or not is_new(panels[r["panel"]])]
        open_facts = list(dict.fromkeys(w for r in rows for w in r["unverified"]))
        lines.append(line(IO, name, rows[0]["spec"], len(rows), "No.", CONFIRM if guess or old_panel or open_facts else SURVEY, sc.compress_tags(r["panel"] for r in rows),
                          "Smallest listed controller that holds the points and spare. See the Controllers sheet." +
                          (f" Check the existing controller first: {sc.compress_tags(old_panel)}." if old_panel else "") +
                          (f" Not in the company settings, so check the datasheet for the network devices: {', '.join(open_facts)}." if open_facts else "")))
        n = sum(r["expansions"] for r in rows)
        if n:
            lines.append(line(IO, f"Expansion module for {name}", rows[0]["expansion_spec"], n, "No.", CONFIRM if guess or old_panel else SURVEY,
                              ", ".join(f"{r['panel']}: {r['expansions']}" for r in rows if r["expansions"]), ""))
    for panel, c in counts.items():
        if panel in framed:
            continue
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
            if open_points.get((panel, sig)):
                status, note = CONFIRM, f"Includes {count(open_points[panel, sig], 'point')} of devices not yet decided. {note}"
            merged_io.setdefault((sig, ch, status, note), []).append((n, basis))
    for (sig, ch, status, note), rows in merged_io.items():
        lines.append(line(IO, f"{sig} module, {ch} channels", "", sum(n for n, _ in rows), "No.", status, "; ".join(b for _, b in rows), note))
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
    for ctype, tags in unmeasured.items():
        if ctype not in cables:
            lines.append(line(CABLE, ctype, "", TBD, "m", CONFIRM, sc.compress_tags(tags), "Field measure: no route of this type is measured yet."))
    if no_cable:
        lines.append(line(CABLE, "Signal and power cable, type not recorded", "", TBD, "m", CONFIRM, sc.compress_tags(no_cable),
                          "Field measure: record the cable type and route of each device."))
    return lines, left_out


def device_values(d, assets):
    """Phases, pipe size and CT ratio for the allowance rules, from the device text first, then its asset."""
    text = f"{d.get('description') or ''} {d.get('spec') or ''}"
    asset = assets.get(d.get("asset"), {})
    dn = next(iter(sc.pipe_sizes(text)), None) or asset.get("pipe_dn_mm")
    ct = re.search(r"\b(\d{2,5})\s*/\s*([15])\s*A\b", text)
    if re.search(r"(three|3)[- ]?(phase|ph)\b", text, re.I):
        phases = 3
    elif re.search(r"(single|1)[- ]?(phase|ph)\b", text, re.I):
        phases = 1
    else:
        phases = asset.get("phases")
    return text, {"dn": f"DN{dn:g}" if sc.is_num(dn) else f"DN{dn}" if dn else "pipe size not recorded",
                  "ct": f"{ct.group(1)}/{ct.group(2)} A" if ct else "ratio not recorded"}, phases


def size_of(assets):
    """A function that gives the pipe size of a device as text."""
    return lambda d: device_values(d, assets)[1]["dn"]


def needs_pipe_size(d, assets):
    """An inline water meter cannot be ordered without a pipe size."""
    text, values, _ = device_values(d, assets)
    return (d.get("system") in ("water", "hvac") and "air" not in text.lower() and "not recorded" in values["dn"]
            and bool(re.search(r"water meter|flow ?meter|btu meter|heat meter", text, re.I)) and not re.search(r"clamp[- ]?on", text, re.I))


JOINTS = ((r"cpvc|upvc|pvc", "Solvent cement and primer for this plastic, and thread tape"), (r"ppr|hdpe|\bpe\b|\bpp\b", "Fusion fittings and thread tape"),
          (r"stainless|\bss\b", "Stainless welding or press fittings, and thread tape"), (r"\bgi\b|galvani", "Threaded or grooved fittings and thread tape"),
          (r"steel|\bms\b|\bci\b|\bdi\b|iron", "Welding or grooved fittings"), (r"copper", "Brazed or press fittings"))


def needs_supply(d):
    """Meters and converters with electronics need power, unless they run on a battery or take it from the lines they measure."""
    text = f"{sc.own_text(d)} {d.get('protocol') or ''}"
    if sc.is_electrical(d) or re.search(r"battery|loop[- ]powered|2-wire|two-wire", text, re.I):
        return False
    return sc.carries_others(d) or bool(re.search(r"meter\b", text, re.I) and re.search(r"magnetic|ultrasonic|coriolis|modbus|bacnet|rs-?485|m-bus", text, re.I))


def allowance_lines(data, counts, spare, rules):
    """Usual accessories the survey does not name. Every line says how its quantity was reached."""
    found, assets, devices, replaced = {}, sc.index(data["assets"]), sc.index(data["devices"]), sc.replaced(data)

    def add(ln, tags):
        key = norm(ln["category"], ln["description"], ln["spec"])
        if key in found:
            found[key]["qty"] += ln["qty"]
            found[key]["tags"] += tags
        else:
            found[key] = dict(ln, tags=list(tags))

    new = [d for d in data["devices"] if is_new(d) and not sc.not_a_device(d)]
    hospital, joints, inline = data["project"].get("site_type") == "hospital", {}, []
    for d in new:
        text, values, phases = device_values(d, assets)
        gas, cold = sc.is_medical_gas(d, assets.get(d.get("asset")), hospital), sc.is_refrigerant_line(d, assets.get(d.get("asset")))
        if gas or cold:
            what = "medical gas" if gas else "refrigerant"
            add(line(ACCESSORY, f"Isolation and connection parts for {what} line", "Material, size and rating by the specialist", 1, "Set", CONFIRM, "",
                     f"Selected and fitted only by the {'medical gas specialist' if gas else 'refrigeration contractor'}."), [d["tag"]])
            continue
        previous = devices.get(d.get("replaces"), {})
        valves_there = re.search(r"valve", f"{previous.get('notes')} {previous.get('existing_condition')} {d.get('existing_condition')}", re.I)
        if pipe_mismatch(d, assets):
            add(line(ACCESSORY, "Reducing spool or bypass for meter", pipe_mismatch(d, assets), 1, "Set", CONFIRM, "",
                     "On hold until the flow range and pressure loss are checked."), [d["tag"]])
        dn_mm = re.search(r"\d+", values["dn"])
        flanged = bool(re.search(r"flang", text, re.I)) or bool(dn_mm and int(dn_mm[0]) >= 50 and not re.search(r"thread|union|\bbsp|\bnpt\b", text, re.I))
        for rule in rules["per_device"]:
            if d.get("system") not in rule["systems"] or not re.search(rule["match"], text, re.I):
                continue
            if rule.get("unless") and re.search(rule["unless"], text, re.I):
                continue
            host = assets.get(d.get("asset"), {})
            around = f"{text} {host.get('name')} {host.get('type')} {host.get('medium')}"
            for it in rule["items"]:
                if it.get("unless") and re.search(it["unless"], around, re.I) or it.get("only") and not re.search(it["only"], around, re.I):
                    continue
                if it.get("ends") and it["ends"] != ("flanged" if flanged else "threaded") or it.get("valve") and valves_there:
                    continue
                if it.get("inline"):
                    inline.append(d["tag"])
                    material = host.get("pipe_material") or "pipe material not recorded"
                    joints.setdefault(material, []).append(d["tag"])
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
    boxes = {p["tag"] for p in data["panels"] if is_new(p) and is_bridge_box(p)}
    online = [t for t in new_panels if t not in boxes]
    buildings = {}
    for p in data["panels"]:
        if p["tag"] in online:
            place = sc.index(data["floors"], "id").get(zones.get(p.get("zone"), {}).get("floor"), {})
            buildings.setdefault(p.get("network_zone") or place.get("building"), p["tag"])
    internet = set(buildings.values())
    for tag in new_panels:
        for it in rules["per_new_panel"]:
            add(line(it["category"], it["description"], it["spec"], it["qty"], it["unit"],
                     CONFIRM if it.get("confirm") else ALLOWANCE, "", it["note"]), [tag])
        for n in [] if tag in boxes else data["project"].get("network") or []:
            for it in rules["network"].get(n, []):
                if n == "cellular" and tag not in internet:
                    continue  # the other panels reach it over the building network
                extra = " One for each building or network zone. The other panels need a link to it." if n == "cellular" and len(online) > 1 else ""
                add(line(NET, it["description"], it["spec"], 1, it["unit"], CONFIRM if extra else ALLOWANCE, "", it["note"] + extra), [tag])
        channels = sum(math.ceil(round(counts.get(tag, {}).get(s, 0) * (1 + spare / 100), 6)) for s in sc.HARDWIRED)
        if channels:
            add(line(PANEL, "Terminal block", "2.5 mm², DIN rail", channels * 2, "No.", ALLOWANCE, "",
                     "Two per hardwired channel with spare. May be part of the panel price."), [tag])
    lines = [{**{k: v for k, v in f.items() if k != "tags"}, "basis": "For " + sc.compress_tags(f["tags"])} for f in found.values()]

    by_dev = {}
    for p in data["points"]:
        by_dev.setdefault(p["device"], []).append(p)
    started = [d["tag"] for d in data["devices"] if any(p["signal"] == "DO" and re.search(r"start|on/off|enable|command", str(p.get("description")), re.I) for p in by_dev.get(d["tag"], []))]
    # A relay that the survey already lists is not bought again
    is_relay = lambda d: re.search(r"interposing|\brelays?\b", str(d.get("description")), re.I) and not re.search(r"protection|protective|overload|relay (output|contact)", str(d.get("description")), re.I)
    relays, by_panel = [d for d in new if is_relay(d)], {}
    for t in started:
        if not is_relay(devices[t]):
            by_panel.setdefault(devices[t].get("panel"), []).append(t)
    no_relay = [t for p, tags in by_panel.items() for t in tags[sum(r["tag"] not in started and r.get("panel") == p for r in relays):]]
    if no_relay:
        lines.append(line(ACCESSORY, "Interposing relay for motor start", "Coil and contacts to suit the starter", len(no_relay), "No.", CONFIRM, sc.compress_tags(no_relay), "Starter type and control voltage must be recorded first."))
    if started:
        lines.append(line(ACCESSORY, "Local/remote selector for motor start", "Local position always wins", len(started), "No.", CONFIRM, sc.compress_tags(started), "Omit if the starter already has one."))
    drives = [d for d in data["devices"] if re.search(r"actuator", str(d.get("description")), re.I) and d["tag"] not in replaced]
    if drives:
        lines.append(line(ACCESSORY, "Transformer or supply for low-voltage actuators", "24 V, sized for the connected actuators", 1, "Lot", CONFIRM, sc.compress_tags(d["tag"] for d in drives), "Omit for mains voltage actuators or when the panel supply is large enough."))
    kept = [d["tag"] for d in drives if d.get("status") == "existing"]
    if kept:
        lines.append(line(SERVICE, "Health check of retained actuator", "Stroke, signal and closing force", len(kept), "No.", CONFIRM, sc.compress_tags(kept), "Do this before the control price is fixed."))

    for material, tags in joints.items():
        kind = next((k for rx, k in JOINTS if re.search(rx, material, re.I)), "Welding, grooved, threaded or glued parts, to suit the pipe")
        tags = list(dict.fromkeys(tags))
        lines.append(line(ACCESSORY, "Pipe jointing materials", f"{material}: {kind}", 1, "Lot",
                          CONFIRM if "not recorded" in material else ALLOWANCE, f"{count(len(tags), 'inline meter')}: {sc.compress_tags(tags)}", "Record the pipe material first." if "not recorded" in material else ""))
    if inline:
        n = len(set(inline))
        lines.append(line(ACCESSORY, "Leak test and commissioning sundries", "Gauge, plugs, sealant and flushing parts", 1, "Lot", ALLOWANCE, count(n, "inline meter"), ""))
    fed = [d["tag"] for d in new if needs_supply(d)]
    if fed:
        lines.append(line(ACCESSORY, "Power supply for meters and converters", "Voltage to suit the chosen model, with isolation and protection", len(fed), "Set", CONFIRM,
                          f"One for each of: {sc.compress_tags(fed)}", "Several devices in one box can share a supply. Omit for battery types."))
    analog = [d["tag"] for d in new if is_wireless(d) and re.search(r"4\s*-\s*20|0\s*-\s*10\s*v", str(d.get("spec")), re.I)]
    if analog:
        lines.append(line(NET, "Analog input channel on the wireless I/O box", "4-20 mA or 0-10 V, to suit the sensors", len(analog), "Ch.", CONFIRM,
                          sc.compress_tags(analog), "These sensors have an analog output, so the radio box needs one input for each."))

    buses, behind = {}, sc.read_by(data)
    for d in data["devices"]:
        reader = behind.get(d["tag"])
        if d["tag"] in replaced or sc.not_a_device(d) or reader and re.search(r"pulse", sc.own_text(reader), re.I):
            continue
        if en.kind_of(en.protocol_of(d)) == "serial":
            buses.setdefault((reader["tag"] if reader else d.get("panel") or "UNASSIGNED", en.protocol_of(d)), []).append(d["tag"])
    buses = {k: v for k, v in buses.items() if len(v) > 1}
    if buses:
        segments = {k: en.trunks(len(v), spare) for k, v in buses.items()}
        lines.append(line(NET, "RS-485 end-of-line resistor", "120 or 150 ohm, to suit the cable and controller", 2 * sum(segments.values()), "No.", ALLOWANCE,
                          "; ".join(f"{k[0]} {k[1]}: {count(len(v), 'device')}, {count(segments[k], 'segment')}" for k, v in buses.items()),
                          "Often built into the controller or meter."))
    named = en.nodes(data)  # network equipment that the survey lists is bought as such, not added again
    covers = lambda rx: any(re.search(rx, f"{n.get('kind')} {n.get('name')} {n.get('spec')} {n.get('protocol')}", re.I) for n in data.get("network_nodes") or [] if sc.in_base(n) and n.get("status") in ("new", "existing"))
    ip = [d["tag"] for d in data["devices"] if en.kind_of(en.protocol_of(d)) == "ip"]
    if len(ip) > 1 and not covers(r"\bswitch"):
        lines.append(line(NET, "Ethernet switch", f"Industrial, DIN rail, at least {math.ceil(round(len(ip) * (1 + spare / 100), 6)) + 1} ports in total, one of them for the uplink", 1, "No.", ALLOWANCE,
                          f"{len(ip)} networked devices: {sc.compress_tags(ip)}", "Omit if they join the site network at their own location. Several smaller switches may suit the site better."))
    floors = sc.index(data["floors"], "id")
    enocean = {}
    for d in data["devices"]:
        if en.protocol_of(d) == "EnOcean" and d["tag"] not in replaced and not sc.not_a_device(d):
            enocean.setdefault(zones.get(d.get("zone"), {}).get("floor"), []).append(d["tag"])
    if enocean and not covers(r"enocean") and not any("enocean" in f"{p.get('name')} {p.get('spec')} {p.get('protocol')}".lower() for p in data["panels"]):
        tags = [t for ts in enocean.values() for t in ts]
        lines.append(line(NET, "EnOcean gateway", "Frequency band allowed in the country of the site", len(enocean), "No.", CONFIRM,
                          f"One for each floor assumed: {sc.compress_tags(tags)}", "The maker plans 10 to 12 m for each gateway, and a separate one behind each fire wall or shaft. Walk the site with a range tester."))
    for g in en.gateways(data, spare):
        for proto in [p for p, state in g["protocols"].items() if state == "Not listed" and en.kind_of(p) in ("serial", "ip", "bus") and p != "M-Bus"]:
            listed = ", ".join(en.protocols_in(sc.index(data["panels"])[g["panel"]].get("protocol")))
            lines.append(line(NET, "Protocol converter", f"{proto} to {listed}", 1, "No.", CONFIRM, f"{g['panel']} lists {listed}, and its devices use {proto}",
                              "Omit if the controller also reads this protocol. Check the converter's limit for devices and points."))
    for proto, item in (("lora", "LoRaWAN gateway"), ("m-bus", "M-Bus level converter")):
        tags = [d for d in data["devices"] if proto in f"{d.get('protocol')} {d.get('spec') if sc.carries_others(d) else ''}".lower()]
        if proto == "lora":
            tags += [p for p in data["panels"] if is_bridge_box(p) and "lora" in f"{p.get('name')} {p.get('spec')} {p.get('protocol')}".lower()]
            if any(re.search(r"lora.*gateway", f"{p.get('name')} {p.get('spec')}", re.I) for p in data["panels"]):
                continue  # the survey already lists its gateways
        if tags and not covers("lora" if proto == "lora" else r"m-?bus"):
            sites = {floors.get(zones.get(t.get("zone"), {}).get("floor"), {}).get("building") for t in tags}
            given = data["design"].get("gateway_count") if proto == "lora" else None
            if proto == "lora" and "cellular" in (data["project"].get("network") or []):
                served = {floors.get(zones.get(p.get("zone"), {}).get("floor"), {}).get("building") for p in data["panels"] if p["tag"] in online}
                if sites - served:
                    lines += [line(NET, it["description"], it["spec"], len(sites - served), it["unit"], CONFIRM, "One for each building with a LoRaWAN gateway and no other panel", it["note"]) for it in rules["network"].get("cellular", [])]
            lines.append(line(NET, item, "", given or max(1, len(sites)), "No.", CONFIRM, f"{len(tags)} devices: {sc.compress_tags(t['tag'] for t in tags)}",
                              "Number given in the survey. Prove it with a radio test, with cold room and plant room doors closed." if given else
                              "One for each building assumed. A radio test with cold room and plant room doors closed sets the number." if proto == "lora" else
                              "One assumed. The bus load sets the number."))

    for n in named:
        lines.append(line(SOFTWARE if n.get("kind") in ("cloud", "application") else NET, n.get("name") or n.get("tag"), n.get("spec"), 1, "No.", SURVEY if n.get("spec") else CONFIRM,
                          str(n.get("tag") or n.get("name")), "" if n.get("spec") else "Specification missing."))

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
    per_cable = rules.get("labels_per_cable", 2)
    labels = len(new) + len(new_panels) + per_cable * len(runs)
    if labels:
        lines.append(line(CABLE, "Engraved or printed tag label", "", labels, "No.", ALLOWANCE,
                          " + ".join([count(n, w) for n, w in ((len(new), "device"), (len(new_panels), "panel")) if n] + [f"{'both ends' if per_cable == 2 else f'{per_cable:g} each'} of {count(len(runs), 'cable')}"] * bool(runs and per_cable)), ""))
    total = sum(sum(c.values()) for c in counts.values())
    if total:
        lines.append(line(SOFTWARE, "Digital twin or monitoring platform licence", f"At least {total} data points", 1, "Lot", CONFIRM,
                          f"{total} points", "Agree cloud or on-site hosting, term and user count."))
    if replaced:
        lines.append(line(SERVICE, "Remove the old meter and make the pipe or panel ready", "", len(replaced), "No.", ALLOWANCE,
                          f"Replaced: {sc.compress_tags(replaced)}", "Agree the shutdown, and who keeps the old meter and its last reading."))
    if new or new_panels:
        lines.append(line(SERVICE, "Installation and wiring", "", 1, "Lot", ALLOWANCE,
                          ", ".join(count(n, w) for n, w in ((len(new), "device"), (len(new_panels), "panel"), (len(runs), "cable run")) if n), "See the Man-hours sheet. Price after the site access rules are agreed."))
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


def data_sheet(wb, lines, data):
    """What a supplier must state for each instrument, with an empty reply beside each demand."""
    ws = wb.create_sheet("Instrument data")
    rows = []
    for ln in lines:
        if ln["category"] == FIELD:
            text = f"{ln['description']} {ln['spec']}"
            asks = ["Range", "Accuracy", "Output and protocol", "Power supply", "Enclosure rating (IP) and temperature limits", "Reference model or equal"]
            if re.search(r"meter|pressure|level|flow|temperature|quality", text, re.I) and not re.search(r"energy|power|room", text, re.I):
                asks[2:2] = ["Wetted parts", "Connection and size"]
            asked = [(n, v if v != schedules.OPEN else "") for n, v, _ in schedules.technical(ln["devices"], data, size_of(sc.index(data["assets"])))] if ln.get("devices") else []
            asked += [(q, "") for q in asks if q not in ("Range", "Output and protocol", "Accuracy", "Power supply", "Connection and size", "Enclosure rating (IP) and temperature limits") and not (q == "Wetted parts" and any("wetted" in n for n, _ in asked))]
            if not ln.get("devices"):
                asked = [(q, "") for q in asks]
            rows += [[ln["description"] if i == 0 else "", ln["spec"] if i == 0 else "", q, v, "", "", ""] for i, (q, v) in enumerate(asked)]
    end = table(ws, 1, ["Instrument", "Specification asked", "Please state", "Value asked", "Offered", "Comply, Deviate or Not applicable", "Remarks"], rows, [30, 38, 32, 34, 28, 20, 30])
    for r in range(2, end):
        for c in (5, 6, 7):
            ws.cell(r, c).fill = INPUT
    ws.freeze_panes = "A2"
    page(ws)


TERMS = ["Supplier and contact person", "Quotation number and date", "Currency", "Valid until", "Delivery time after order", "Delivery terms and place", "Freight and packing", "Taxes and duties",
         "Payment terms", "Warranty period and what it covers", "Test or calibration certificates included", "Training, start-up help or software licences included", "Spare parts and service in the country of the site"]


def write_rfq(path, lines, profile, data):
    """One row per item to quote. Survey text that looks like a formula gets a leading apostrophe."""
    def safe(v):
        return "'" + v if isinstance(v, str) and re.match(r"[\s\x00-\x1f]*[=+\-@]", v) else v  # spreadsheets skip the blanks in front
    merged = {}
    for ln in lines:
        merged.setdefault(norm(ln["description"], ln["spec"]) + (ln["unit"],), []).append(ln)
    heads = ["category", "description", "spec", "qty", "unit", "preferred_make", "make_model_offered", "unit_price", "lead_time", "quantity_is"]
    rows = [[g[0]["category"], g[0]["description"], g[0]["spec"], TBD if any(x["qty"] == TBD for x in g) else sum(x["qty"] for x in g), g[0]["unit"], cp.make_for(profile, g[0]) or g[0].get("model", ""), "", None, "",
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
        if any(ln["category"] == FIELD for ln in lines):
            data_sheet(wb, lines, data)
        ws = wb.create_sheet("Quotation terms")
        for r in range(2, table(ws, 1, ["Please state", "Your answer"], [[t, ""] for t in TERMS], [54, 70])):
            ws.cell(r, 2).fill = INPUT
        page(ws)
        house_style.excel(wb, profile["_look"])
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
    subtype = f"{data['project'].get('site_subtype')} {data['project'].get('site')}"
    if re.search(r"\bairport|airfield|aerodrome", subtype, re.I):
        out.append(["Airport", "Passes, escorts and night windows add hours. Agree them with the airport before pricing the installation."])
        radio = [d["tag"] for d in data["devices"] if is_new(d) and is_wireless(d)]
        if radio or "cellular" in (data["project"].get("network") or []):
            out.append(["Airport", f"Radio needs written approval from the airport before anything is ordered: {sc.short_tags(radio) if radio else 'the cellular router'}."])
    for (panel, sig), (used, free) in free_channels(counts, spare, channels).items():
        if free < 2:
            out.append(["Spare I/O", f"{panel}: {count(free, 'free ' + sig + ' channel')} after {used} used. Many specifications ask for at least two of each type."])
    protocols, behind = {}, sc.read_by(data)
    for d in data["devices"]:
        if d.get("protocol") and d["tag"] not in behind:
            protocols.setdefault((d.get("panel") or "UNASSIGNED", d["protocol"]), []).append(d["tag"])
    out += [["Protocol", f"{k[0]} must support {k[1]} for {sc.compress_tags(v)}"] for k, v in protocols.items()]
    for r in en.networks(data, spare):
        if (r["trunks"] or 0) > 1:
            out.append(["Protocol", f"{r['panel']} {r['protocol']}: {len(r['devices'])} devices and {spare:g}% spare need {r['trunks']} RS-485 trunks, at most {en.TRUNK_DEVICES} devices on each"])
        out += [["Protocol", f"{r['panel']} {r['protocol']}: {c}"] for c in r["checks"]]
    for g in en.gateways(data, spare):
        lost = [p for p, state in g["protocols"].items() if state == "Not listed"]
        if lost:
            out.append(["Protocol", f"{g['panel']} does not list {', '.join(lost)}. Confirm with the supplier, or add a gateway or converter"])
    out += [["Controller", f"{r['panel']}: not possible with {w}"] for r in data.get("controllers") or [] if not r["frame"] for w in r["refused"]]
    out += [["Protocol", f"{k[0]} {k[1]}: {len(v)} devices on one bus. Give each its own address and the same baud rate and parity, and check the maker's limits for devices and cable length."]
            for k, v in protocols.items() if 5 < len(v) <= en.TRUNK_DEVICES and re.search(r"rtu|ms/tp", k[1], re.I)]
    out += [["Protocol", f"{k}: its wired bus devices are on {v} floors. Group them by floor or riser and record the route, or plan more gateways."] for k, v in bus_floors(data).items() if v > 3]
    bus = [d["tag"] for d in data["devices"] if is_new(d) and d.get("protocol") and not is_wireless(d)]
    if bus:
        out.append(["Power", f"Power cable is not counted for {sc.compress_tags(bus)}. Confirm how each is supplied."])
    out += [["Assumption", str(t)] for t in data["design"].get("assumptions") or []]
    out += [["Unused price", " / ".join(k)] for k in unused]
    return out or [["None", "No open checks"]]


def existing_rows(data):
    """Every device that stays: what is known, and what someone must confirm before it can be read."""
    assets, zones, old, rows = sc.index(data["assets"]), sc.index(data["zones"], "id"), sc.replaced(data), []
    behind = sc.read_by(data)
    for d in data["devices"]:
        if d.get("status") != "existing" or d["tag"] in old or sc.not_a_device(d):
            continue
        a, proto = assets.get(d.get("asset"), {}), str(d.get("protocol") or "")
        reader = behind.get(d["tag"])
        ask = ("Pulse value and a free pulse output" if reader and re.search(r"pulse", sc.own_text(reader), re.I) else
               "Register map, address, baud rate, parity and free terminals" if re.search(r"rtu|485|ms/tp|m-bus", proto, re.I) else
               "Point list, address, and permission from the network owner" if re.search(r"bacnet|tcp|bms", proto, re.I) else
               "Which contacts are free, their type, and that they switch" if re.search(r"contact", str(d.get("spec")), re.I) else
               "Pulse value and a free output" if re.search(r"pulse", f"{proto} {d.get('spec')}", re.I) else
               "Whether it has an output at all. Photograph the back, the terminals and the label")
        rows.append([d["tag"], d.get("description"), ", ".join(str(x) for x in (a.get("name"), zones.get(d.get("zone"), {}).get("name")) if x),
                     " ".join(str(x) for x in (d.get("make"), d.get("model")) if x) or "Not recorded",
                     proto or d.get("spec") or "Not recorded", f"Read by {reader['tag']}" if reader else d.get("panel") or "Not chosen", d.get("existing_condition") or "", ask])
    return rows


def tally(names):
    """[(name, how many)] without the number at the end of each name."""
    out = {}
    for n in names:
        k = re.sub(r"[\s#-]*\d+[a-z]?$", "", str(n), flags=re.I) or str(n)
        out[k] = out.get(k, 0) + 1
    return list(out.items())


def served_text(names, most=6):
    """The most frequent equipment, then how many more. Hundreds of names do not fit in one cell."""
    rows = sorted(tally(names), key=lambda x: -x[1])
    rest = sum(k for _, k in rows[most:])
    return "; ".join(f"{k} x {v}" if k > 1 else v for v, k in rows[:most]) + (f"; and {rest} more" if rest else "")


def point_map(data, lines):
    """One row per point with the BOM line that delivers it, then the devices that give no point."""
    devices, of_line = sc.index(data["devices"]), {}
    for ln in lines:
        if ln["category"] == FIELD and not ln.get("origin"):
            for t in devices:
                if sc.names_tag(t, ln["basis"]):
                    of_line.setdefault(t, ln)
    rows, seen = [], set()
    for p in data["points"]:
        d = devices[p["device"]]
        seen.add(d["tag"])
        ln = of_line.get(d["tag"])
        state = d.get("status", "unknown")
        rows.append([p["tag"], p["signal"], d["tag"], state, ln["id"] if ln else "-", ln["description"] if ln else "Existing device, nothing to buy" if state == "existing" else "NO ITEM: device not decided",
                     "Standard practice, not surveyed" if p.get("assumed") else "Survey"])
    rows += [["NO POINT", "-", t, devices[t].get("status", "unknown"), ln["id"], ln["description"], "List its points" if not sc.carries_others(devices[t]) else "Passes on the points of other meters"]
             for t, ln in of_line.items() if t not in seen]
    return rows


def client_copy(path, out, look):
    """Values only, without prices of your suppliers, notes to yourselves, or anything hidden."""
    from openpyxl import load_workbook
    source, wb = load_workbook(path, data_only=True), Workbook()
    raw = load_workbook(path)
    wb.remove(wb.active)
    bare = False
    for name in ("Summary", "BOM", "Options", "Technical Data", "Cable Schedule", "Existing Equipment", "Holds", "Not Counted"):
        if name not in source.sheetnames:
            continue
        ws, new = source[name], wb.create_sheet(name)
        head = next((r for r in ws.iter_rows() if any(str(c.value or "").strip().lower() in ("description", "category", "tag", "hold") for c in r)), [])
        hide = {c.column for c in head if re.search(r"\bcost|margin|make|supplier|\bnote|remark|quantity basis|how counted|unit price|\brate\b|amount|without a price|who releases", str(c.value or ""), re.I)} if name != "Holds" else set()
        for r in ws.iter_rows():
            col = 0
            if name == "Summary" and re.search(r"no price|total is incomplete|taxes, duties|total of priced", str(r[0].value or raw[name].cell(r[0].row, 1).value or ""), re.I):
                continue
            for c in r:
                if c.column in hide and c.row >= head[0].row:
                    continue
                col += 1
                if c.value is None:
                    bare = bare or isinstance(raw[name].cell(c.row, c.column).value, str) and str(raw[name].cell(c.row, c.column).value).startswith("=")
                    continue
                n = put(new, c.row, col, c.value, bold=bool(c.font and c.font.b))
                if head and c.row == head[0].row and name != "Summary":
                    n.fill, n.font = PatternFill("solid", fgColor="1F3A4D"), Font(bold=True, color="FFFFFF")
                new.column_dimensions[get_column_letter(col)].width = ws.column_dimensions[c.column_letter].width
        page(new)
    if bare:
        print("NOTE    Some totals are empty in the client copy, because LibreOffice is not installed. Open and save the workbook in Excel, then run --client again.", file=sys.stderr)
    house_style.excel(wb, look)
    wb.save(out)


def man_hours(wb, data, profile):
    """Work groups with hours per point. The rates are the company's own: they stay empty when the profile has none."""
    norms, assets, groups = profile.get("labour_norms") or [], sc.index(data["assets"]), {}
    for d in data["devices"]:
        if is_new(d) and not sc.not_a_device(d):
            _, values, _ = device_values(d, assets)
            size = f", {values['dn']}" if re.search(r"meter", str(d.get("description")), re.I) and values["dn"].startswith("DN") and not sc.is_electrical(d) else ""
            groups[f"{d.get('description') or d['tag']}{size}"] = groups.get(f"{d.get('description') or d['tag']}{size}", 0) + 1
    for p in data["panels"]:
        if is_new(p):
            name = "Bridge or interface box" if is_bridge_box(p) else "Panel or gateway"
            groups[name] = groups.get(name, 0) + 1
    if not groups:
        return False
    ws, parts = wb.create_sheet("Man-hours"), ("mechanical", "instrument", "commissioning", "supervision")
    put(ws, 1, 1, "Man-hours", bold=True, wrap=False)
    put(ws, 2, 1, "Hours for each point come from the company settings (labour_norms). " + ("" if norms else "None are set, so the yellow cells are empty. ") +
        "Not included: scaffolding, civil work, shutdown delays and restricted hours.", wrap=False)
    rows, found = [], 0
    for i, (name, n) in enumerate(groups.items(), 5):
        rate = next((r for r in norms if re.search(str(r["match"]), name, re.I)), {})
        found += bool(rate)
        rows.append([name, n, *(rate.get(k) for k in parts), Formula(f'=IF(COUNT(C{i}:F{i})=0,"",SUM(C{i}:F{i}))'), Formula(f'=IF(G{i}="","",B{i}*G{i})')])
    end = table(ws, 4, ["Work group", "Points", "Mechanical, h per point", "Instrument and control, h per point", "Commissioning, h per point", "Supervision, h per point",
                        "Hours per point", "Total hours"], rows, [44, 10, 14, 18, 16, 14, 12, 12])
    for r in range(5, end):
        for c in range(3, 7):
            ws.cell(r, c).fill = INPUT
    extra, day = profile.get("coordination_percent"), profile.get("hours_per_day") or 8
    known = f"COUNT(H5:H{end - 1})"
    for i, (label, value, own) in enumerate((("Direct hours", Formula(f'=IF({known}=0,"",SUM(H5:H{end - 1}))'), False), ("Coordination (%)", extra, True),
                                            ("Hours in one working day", day, True),
                                            ("Total hours", Formula(f'=IF({known}=0,"",H{end + 1}*(1+N(H{end + 2})/100))'), False),
                                            ("Person-days", Formula(f'=IF({known}=0,"",ROUNDUP(H{end + 4}/H{end + 3},1))'), False),
                                            ("Work groups without rates", Formula(f"=ROWS(H5:H{end - 1})-{known}"), False)), end + 1):
        put(ws, i, 1, label, bold=True)
        put(ws, i, 8, value, fill=INPUT if own else None)
    ws.freeze_panes = "B5"
    page(ws)
    return len(groups) - found


def add_ids(lines):
    """M-01, A-01 and so on: one series for each category."""
    seen = {}
    for ln in lines:
        k = PREFIX[ln["category"]]
        seen[k] = seen.get(k, 0) + 1
        ln["id"] = f"{k}.{seen[k]:02}"  # a dot, so that no item number looks like an equipment tag


def holds(data, lines):
    """What must be settled before ordering. Lines with the same reason share one hold."""
    groups = {}
    for ln in lines:
        if ln["status"] == CONFIRM:
            groups.setdefault(ln["note"] or "A decision is missing", []).append(ln)
    rows = []
    for i, (why, ls) in enumerate(groups.items(), 1):
        for ln in ls:
            ln["hold"] = f"H.{i:02}"
        rows.append([f"H.{i:02}", ", ".join(ln["id"] for ln in ls), "; ".join(dict.fromkeys(ln["description"] for ln in ls)), why, "", "Open"])
    return rows


def write_book(path, data, lines, left_out, notes, prices, currency, allowances, profile, options=()):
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
    add_ids(lines)
    held = holds(data, lines)
    rows = []
    for i, ln in enumerate(lines, 1):
        r = i + 4
        values = {"hold": "", **ln, "item": ln["id"], "make": cp.make_for(profile, ln) or ln.get("model", ""), "unit_price": prices.get(norm(ln["description"], ln["spec"])),
                  "amount": Formula(f'=IF(NOT(ISNUMBER({at["qty"]}{r})),"Measure first",IF({at["unit_price"]}{r}="","Quotation required",{at["qty"]}{r}*{at["unit_price"]}{r}))'), "blank": ""}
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
    for label, key in (("Project", "name"), ("Client", "client"), ("Site", "site"), ("Survey date", "survey_date"), ("Revision", "revision")):
        if p.get(key):
            put(s, row, 1, label, bold=True)
            put(s, row, 2, str(p[key]), wrap=False)
            row += 1
    if p.get("sources"):
        put(s, row, 1, "Based on", bold=True)
        put(s, row, 2, "; ".join(map(str, p["sources"])), wrap=False)
        row += 1
    put(s, row, 1, "Use of the system", bold=True)
    put(s, row, 2, sc.control_text(data), wrap=False)
    row += 2
    main = [[ln["description"], ln["spec"], ln["qty"], ln["status"]] for ln in lines if ln["category"] in (FIELD, PANEL) and not ln.get("origin")]
    if main:
        row = table(s, row, ["Main items", "Specification", "Quantity", "Status"], main) + 1
    used = [c for c in CATEGORIES if any(ln["category"] == c for ln in lines)]
    top = row + 1
    body = [[c, Formula(f"=COUNTIF({rng('category')},A{top + i})"),
             Formula("=COUNTIFS(" + rng("category") + f",A{top + i}," + rng("unit_price") + ',"")'),
             Formula(f"=SUMIF({rng('category')},A{top + i},{rng('amount')})")] for i, c in enumerate(used)]
    bottom = top + len(used)
    body.append(["Total of priced lines"] + [Formula(f"=SUM({c}{top}:{c}{bottom - 1})") for c in "BCD"])
    row = table(s, row, ["Category", "Lines", "Lines without a price", "Amount" + cur], body, [38, 30, 22, 18])
    for r in range(top, row):
        s.cell(r, 4).number_format = "#,##0.00"
    for c in s[bottom]:
        c.font = Font(bold=True)
    put(s, row, 1, Formula(f'=IF(C{bottom}>0,"The total is incomplete: "&C{bottom}&" lines have no price.","Every line has a price.")'))
    put(s, row + 1, 1, "Taxes, duties and contingency are not included.", wrap=False)
    meaning = {SURVEY: "Counted from the survey or IO summary", ALLOWANCE: "Usual accessory added by rule",
               CONFIRM: "Do not order until the note is settled"}
    table(s, row + 3, ["Status", "Lines", "Meaning"],
          [[k, Formula(f"=COUNTIF({rng('status')},A{row + 4 + i})"), meaning[k]] for i, k in enumerate(STATUSES)])
    page(s, landscape=False)

    if options:
        ws = wb.create_sheet("Options")
        put(ws, 1, 1, "Not in the BOM or its total. Add an option by setting its scope to base in the survey. Points and modules are then counted too.", wrap=False)
        table(ws, 3, ["Scope", "Category", "Description", "Specification", "Qty", "Unit", "For", "Note"],
              [[k.capitalize(), ln["category"], ln["description"], ln["spec"], ln["qty"], ln["unit"], ln["basis"], ln["note"]] for k, ln in options], [12, 22, 32, 34, 8, 7, 34, 44])
        page(ws)
    plan = data.get("controllers") or []
    if plan:
        ws = wb.create_sheet("Controllers")
        n = len(plan) + 1
        rows = [[r["panel"], r["place"], served_text(r["serves"]), *(r["points"][s] for s in sc.HARDWIRED), Formula(f"=SUM(D{i}:G{i})"),
                 sum(r["need"].values()), r["frame"] or ("Modules, see BOM" if any(r["points"][s] for s in sc.HARDWIRED) else "Network points only"), r["expansions"] if r["frame"] else "",
                 r["free"] if r["free"] is not None else "", r["supply"] if isinstance(r["supply"], str) else {True: "Available", False: "Not available"}.get(r["supply"], "To confirm"), "To agree"] for i, r in enumerate(plan, 2)]
        end = table(ws, 1, ["Controller or panel", "Location", "Equipment served", *sc.HARDWIRED, "Points", "Points with spare", "Chosen controller", "Expansions", "Free points", "Power",
                            "Behaviour when the link or controller fails"], rows, [18, 22, 36, 7, 7, 7, 7, 9, 11, 26, 11, 10, 14, 24])
        put(ws, end, 1, "Total", bold=True)
        put(ws, end, 8, Formula(f"=SUM(H2:H{n})"), bold=True)
        put(ws, end + 1, 1, "Points in the survey or IO summary", bold=True)
        put(ws, end + 1, 8, sum(r["points"][s] for r in plan for s in sc.HARDWIRED))
        put(ws, end + 2, 1, "Difference, must be 0", bold=True)
        put(ws, end + 2, 8, Formula(f"=H{end}-H{end + 1}"), bold=True)
        ws.freeze_panes = "B2"
        page(ws)
        ws = wb.create_sheet("Controller Sizing")
        rows = [[r["panel"], r["formula"] or "No wired points", *((r["network"][k] for k in ("direct_devices", "points_with_spare", "serial_ports")) if r["network"] else (0, 0, 0)),
                 "; ".join(f"{p}: {v.lower()}" for p, v in r["network"]["protocols"].items()) if r["network"] else "None",
                 r["frame"] + (f" (to confirm: {', '.join(r['unverified'])})" if r["unverified"] else ""), "; ".join(r["refused"])] for r in plan]
        table(ws, 1, ["Controller or panel", "Wired points x spare, rounded up", "Network devices that it reads directly", "Network points with spare", "RS-485 ports", "Protocols, and whether the panel lists them", "Chosen controller", "Not possible with"],
              rows, [18, 44, 10, 14, 9, 44, 26, 44])
        ws.freeze_panes = "B2"
        page(ws)
    bought, sizes = [(ln, ln["devices"]) for ln in lines if ln.get("devices")], size_of(sc.index(data["assets"]))
    schedules.technical_sheet(wb, bought, data, sizes)
    schedules.models_sheet(wb, bought, profile.get("models") or [], sizes)
    schedules.power_sheet(wb, data, profile.get("models") or [])
    schedules.cable_sheet(wb, data, 10 if data["design"].get("cable_wastage_percent") is None else data["design"]["cable_wastage_percent"])
    mapping = point_map(data, lines)
    if mapping:
        ws = wb.create_sheet("Point Map")
        table(ws, 1, ["Point", "Signal", "Device", "Status", "BOM line", "Item", "Source"], mapping, [22, 9, 16, 12, 12, 40, 32])
        ws.freeze_panes, ws.auto_filter.ref = "B2", f"A1:G{len(mapping) + 1}"
        page(ws)
    keep = existing_rows(data)
    if keep:
        ws = wb.create_sheet("Existing Equipment")
        table(ws, 1, ["Tag", "Device", "Location", "Make and model", "Output", "Panel or bridge", "Condition", "Confirm before integration"], keep, [14, 26, 34, 22, 22, 16, 26, 46])
        ws.freeze_panes = "B2"
        page(ws)
    if held:
        ws = wb.create_sheet("Holds")
        put(ws, 1, 1, "Do not order these lines before the hold is released.", bold=True, wrap=False)
        end = table(ws, 3, ["Hold", "BOM lines", "Items", "What must be settled", "Who releases it", "State"], held, [8, 22, 40, 70, 20, 10])
        for r in range(4, end):
            ws.cell(r, 5).fill = ws.cell(r, 6).fill = INPUT
        ws.freeze_panes = "A4"
        page(ws)
    bare = man_hours(wb, data, profile)
    if bare:
        print(f"NOTE    Man-hours: {bare} work group(s) have no hours. Put the company's own rates in labour_norms, or fill the yellow cells.", file=sys.stderr)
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
    house_style.excel(wb, profile["_look"])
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
    ap.add_argument("--client", help="also write a copy for the client: values only, without prices, makes and internal notes")
    ap.add_argument("--no-allowances", action="store_true")
    ap.add_argument("--boq")
    ap.add_argument("--models")
    ap.add_argument("--profile")
    ap.add_argument("--no-profile", action="store_true")
    a = ap.parse_args()
    data = sc.load(a.survey)
    rules = json.loads(RULES.read_text(encoding="utf-8"))
    known = COUNTED + [it["description"] for it in rules["per_new_panel"] + [x for g in rules["network"].values() for x in g]
                       + [x for g in rules["per_device"] for x in g["items"]]]
    found = None if a.no_profile else house_style.find(a.survey, a.profile)
    profile = cp.load(found, CATEGORIES, STATUSES, known)
    if found:
        print(f"Using company settings from {found}")
        cp.apply_design(profile, data)
    profile = {**profile, "_look": house_style.load(a.survey, found, data["project"], "bom") if found else {"colour": house_style.DARK, "revision": data["project"].get("revision")}}
    if a.models:
        profile["models"] = cp.read_models(a.models) + (profile.get("models") or [])
    currency = a.currency or profile.get("currency") or ""
    warnings = sc.report_checks(data)
    io_notes, declined = [], drop_declined(data)
    full, outside = data, [[d["tag"], d.get("description", ""), f"{d['scope'].capitalize()} scope, see Options"] for d in data["devices"] if not sc.in_base(d)]
    data = sc.without_options(data)
    if a.io:
        counts, assumed, spare, channels, io_notes = read_io(a.io, data, {r[0] for r in declined + outside})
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
    options = []
    for scope in sc.SCOPES[1:]:
        extra_devices = [d for d in full["devices"] if d.get("scope") == scope]
        if extra_devices:
            tags = {d["tag"] for d in extra_devices}
            extra_devices = [{**d, "scope": "base"} for d in extra_devices]  # counted on their own here
            part = {**full, "devices": extra_devices + [d for d in full["devices"] if d["tag"] in {x.get("replaces") for x in extra_devices}], "panels": [],
                    "points": [p for p in full["points"] if p["device"] in tags]}
            got = survey_lines(part, {}, spare, channels, {}, models=profile.get("models") or [])[0]
            if not a.no_allowances:
                got += [ln for ln in cp.adjust(profile, allowance_lines(part, {}, spare, cp.merge_rules(profile, rules))) if ln["category"] == ACCESSORY]
            options += [(scope, ln) for ln in got]
    lines, left_out = survey_lines(data, counts, spare, channels, assumed, profile.get("cable_drum_m") or 0, profile.get("controller_frames"), profile.get("models") or [])
    left_out = declined + outside + left_out
    if not a.no_allowances:
        extra = allowance_lines(data, counts, spare, cp.merge_rules(profile, rules))
        lines += [dict(ln, origin="allowance") for ln in cp.adjust(profile, extra)]
    if a.extras:
        read_extras(a.extras, lines)
    if not lines:
        sys.exit("Nothing to buy: the survey has no new devices, panels, points or cable.")
    silent = [d["tag"] for d in data["devices"] if is_new(d) and not sc.not_a_device(d) and not sc.carries_others(d) and d["tag"] not in {p["device"] for p in data["points"]}]
    if silent and not a.io:
        io_notes.append(f"I/O modules are not counted for devices without listed signals: {sc.compress_tags(silent)}")
        print("NOTE   ", io_notes[-1], file=sys.stderr)
    lines.sort(key=lambda ln: CATEGORIES.index(ln["category"]))
    prices = read_prices(a.prices) if a.prices else {}
    # Everything is written aside first, so that a failure never leaves files of two revisions side by side
    work = tempfile.TemporaryDirectory()
    aside = {k: pathlib.Path(work.name, k, pathlib.Path(getattr(a, k)).name) for k in ("output", "rfq", "boq", "client") if getattr(a, k)}
    for p in aside.values():
        p.parent.mkdir()
    write_book(aside["output"], data, lines, left_out, lambda unused: checks(data, warnings, io_notes, unused, counts, spare, channels),
               prices, currency, not a.no_allowances, profile, options)
    if a.rfq:
        write_rfq(aside["rfq"], lines, profile, data)
    if a.boq:
        boq.write(aside["boq"], data, lines, options, CATEGORIES, CONFIRM, lambda ln: prices.get(norm(ln["description"], ln["spec"])), currency, profile)

    if a.client:
        client_copy(aside["output"], aside["client"], profile["_look"])
    for k, p in aside.items():
        final = pathlib.Path(getattr(a, k))
        final.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p, final)

    for ln in lines:
        print(f"{ln['qty']:>5} {ln['unit']:<4} {ln['description']}  [{ln['status']}; {ln['basis']}]")
    priced = sum(norm(ln["description"], ln["spec"]) in prices for ln in lines)
    by = ", ".join(f"{sum(ln['status'] == s for ln in lines)} {s.lower()}" for s in STATUSES)
    print(f"Wrote {a.output}: {len(lines)} lines ({by}), {priced} priced, {len(left_out)} item(s) not counted")


if __name__ == "__main__":
    main()
