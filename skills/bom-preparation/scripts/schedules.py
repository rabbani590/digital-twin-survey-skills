"""Extra sheets of the BOM workbook: technical data, makes and models, power and cables."""
import re

import engineering as en
import survey_common as sc
from xlsx_common import INPUT, Formula, page, put, table

OPEN = "To confirm"
UNITS = r"bar|mbar|kpa|mpa|pa|psi|m³/h|m3/h|l/s|l/min|lpm|kl/h|mm/s|mm|m|°\s?c|%\s?rh|%|ppm|ppb|µg/m³|ug/m3|mg/l|ntu|a|kw"
RANGE = rf"(?<![\w.])(-?\d+(?:\.\d+)?)\s*(?:-|–|to|\.\.\.?)\s*(-?\d+(?:\.\d+)?)\s*({UNITS})(?![\w/])"


def found(rx, text):
    return ", ".join({m[0].strip().lower(): m[0].strip() for m in re.finditer(rx, text, re.I)}.values())


def technical(ds, data, dn_of):
    """[(requirement, value, where it comes from)] for one BOM line. A value that the survey does not hold stays 'To confirm'."""
    assets, d = sc.index(data["assets"]), ds[0]
    tags = {x["tag"] for x in ds}
    text = " ".join(dict.fromkeys(sc.own_text(x) for x in ds))
    points = [p for p in data["points"] if p["device"] in tags]
    out = []

    def add(name, value, basis="Survey"):
        out.append((name, value or OPEN, basis if value else "Not recorded"))
    add("Values to deliver", "; ".join(dict.fromkeys(str(p.get("description") or p["tag"]) for p in points)),
        "Point list" + (", from standard practice" if points and all(p.get("assumed") for p in points) else ""))
    span = found(RANGE, text)
    listed = "; ".join(dict.fromkeys(f"{p.get('description') or p['tag']} {p['range']} {p.get('unit') or ''}".strip() for p in points if p.get("range")))
    add("Measuring range", span or listed, "Survey" if span else "Point list")
    add("Accuracy", found(r"class\s*\d+(?:\.\d+)?\s?s?\b|(?:±|\+/-)\s*\d+(?:\.\d+)?\s*(?:%|°\s?c|k\b)?", text))
    outputs = found(r"4\s*-\s*20\s*ma|0\s*-\s*10\s*v|2\s*-\s*10\s*v|pulse|(?:dry|volt-?free) contact|pt\s?1000?\b|ntc\b", text)
    protocols = ", ".join(dict.fromkeys(p for x in ds for p in [en.protocol_of(x)] if p))
    add("Output or protocol", ", ".join(x for x in (outputs, protocols) if x))
    if sc.is_electrical(d) and re.search(r"meter|analy", text, re.I):
        phases = sorted({x for t in ds for x in [assets.get(t.get("asset"), {}).get("phases")] if x})
        said = found(r"(?:three|single|3|1)[- ]?ph(?:ase)?\b", text)
        add("Phases", said or ", ".join(f"{p:g}" for p in phases), "Survey" if said else "Equipment record")
        add("Connection", found(r"direct(?:ly)? connected|whole current|\bCTs?(?: operated)?\b|rogowski", text))
        add("CT ratio", found(r"\b\d{2,5}\s*/\s*[15]\s*A\b", text))
    elif re.search(r"flow|water meter|btu|thermal energy|heat meter|steam meter|gas meter", text, re.I):
        sizes = list(dict.fromkeys(s for s in (dn_of(x) for x in ds) if "not recorded" not in s))
        add("Pipe size", ", ".join(sizes), "Survey or pipe record")
        add("Pipe material", ", ".join(dict.fromkeys(str(m) for x in ds for m in [assets.get(x.get("asset"), {}).get("pipe_material")] if m)), "Pipe record")
        add("Medium", ", ".join(dict.fromkeys(str(m) for x in ds for m in [assets.get(x.get("asset"), {}).get("medium")] if m)), "Equipment record")
        add("Connection", found(r"flanged|threaded|clamp[- ]?on|insertion|wafer|full[- ]?bore", text))
        add("Highest pressure and temperature of the medium", found(r"\bPN\s?\d+", text))
    elif re.search(r"pressure|level|valve|actuator|thermowell|immersion", text, re.I):
        add("Connection and wetted parts", found(r"flanged|threaded|\bG\s?\d/\d|\bNPT\b|\bBSP\b|stainless(?: steel)?|ss\s?316l?|clamp[- ]?on", text))
    loads = {en.load_of(x) for x in ds if x.get("status") == "new"}
    add("Power supply", found(r"\d+(?:\s?-\s?\d+)?\s?v\s?(?:ac/dc|ac|dc)\b|battery|loop[- ]powered|(?:2|two)[- ]wire", text) or
        ("None, passive" if loads and all(why.startswith("Passive") for _, why in loads) else ""))
    add("Enclosure rating (IP) and temperature limits", found(r"\bIP\s?\d{2}\w?\b", text))
    add("Hazardous area approval", found(r"\batex\b|iecex|\bpeso\b|zone\s?[012]\b|flame-?proof|intrinsically safe", text))
    return out


def candidates(ds, line, models, dn_of):
    """[(model, result, may be used)] for one BOM line, in the order of the list. Only recorded facts are compared."""
    out = []
    for m in models:
        if not re.search(str(m["match"]), f"{line['description']} {line['spec']}", re.I):
            continue
        good, bad, ask = [], [], []
        sizes = sorted({int(x) for d in ds for x in re.findall(r"\d+", dn_of(d))})
        if sizes and m.get("dn"):
            (bad if any(not m["dn"][0] <= s <= m["dn"][1] for s in sizes) else good).append(f"DN{', DN'.join(map(str, sizes))} against DN{m['dn'][0]:g} to DN{m['dn'][1]:g}")
        elif sizes or m.get("dn"):
            ask.append("pipe size")
        wanted = list(dict.fromkeys(p for d in ds for p in [en.protocol_of(d)] if p))
        have = [n for p in m.get("protocols") or [] for n in en.protocols_in(p)]
        if wanted and have:
            lost = [p for p in wanted if p not in have]
            (bad if lost else good).append(", ".join(lost or wanted) + (" is not offered" if lost else ""))
        elif wanted:
            ask.append("protocol")
        said = [f"Does not fit: {'; '.join(bad)}"] if bad else [f"Fits: {'; '.join(good)}"] if good else []
        said += [f"Compare: {', '.join(ask + ['range, accuracy and approvals'])}"] if not bad else []
        out.append((m, ". ".join(said), not bad))
    return out


def technical_sheet(wb, groups, data, dn_of):
    """groups: [(line, its devices)]"""
    rows = []
    for ln, ds in groups:
        for i, (name, value, basis) in enumerate(technical(ds, data, dn_of)):
            rows.append([ln["id"] if not i else "", ln["description"] if not i else "", name, value, basis])
    if not rows:
        return
    ws = wb.create_sheet("Technical Data")
    put(ws, 1, 1, "What each device must do, as far as the survey says. Settle every 'To confirm' before the order.", wrap=False)
    end = table(ws, 3, ["Item", "Description", "Requirement", "Value asked", "Taken from"], rows, [8, 34, 32, 60, 24])
    for r in range(4, end):
        if ws.cell(r, 4).value == OPEN:
            ws.cell(r, 4).fill = INPUT
    ws.freeze_panes = "A4"
    page(ws)


def models_sheet(wb, groups, models, dn_of):
    rows = [[ln["id"], ln["description"], m["make"], m["model"], said, m["source"], m.get("checked") or "", m.get("note") or ""]
            for ln, ds in groups for m, said, _ in candidates(ds, ln, models, dn_of)]
    if not rows:
        return
    ws = wb.create_sheet("Makes and Models")
    put(ws, 1, 1, "Candidates from the company settings or the models file, compared only with what the survey records. The engineer decides.", wrap=False)
    table(ws, 3, ["Item", "Description", "Make", "Model", "Compared with the survey", "Source", "Source checked on", "Note"], rows, [8, 32, 18, 22, 52, 46, 14, 30])
    ws.freeze_panes = "A4"
    page(ws)


def power_sheet(wb, data, models):
    """24 V supply of each panel, and the voltage that reaches the farthest device of each type."""
    rows, types = en.power(data, models), {}
    for r in rows:
        if r["watts"] != 0:
            types.setdefault((r["panel"], r["description"], r["watts"], r["source"], r["ohm_km"]), []).append(r)
    if not types:
        return
    ws = wb.create_sheet("Power")
    put(ws, 1, 1, "24 V DC supply of each panel. Fill the empty yellow loads from the datasheets: the totals follow. Devices with their own supply are listed below.", wrap=False)
    put(ws, 2, 1, "Margin on the load (%)")
    put(ws, 2, 2, en.SUPPLY_MARGIN, fill=INPUT)
    put(ws, 2, 3, "Assumption", wrap=False)
    panels = list(dict.fromkeys(k[0] for k in types))
    top = 5 + len(panels) + 3
    last = top + len(types) + len(panels)
    rng = lambda c: f"${c}${top + 1}:${c}${last}"
    end = table(ws, 4, ["Panel", "Result", "Known load, W", "Loads still empty", "Supply needed, W", "Current at 24 V, A"],
                [[p, "Choose a panel for these devices first" if p == "UNASSIGNED" else
                  Formula(f'=IF(D{i}>0,"Not final: "&D{i}&" type(s) without a load","Choose the next standard size from "&E{i}&" W up")'),
                  Formula(f"=SUMIF({rng('A')},A{i},{rng('F')})"), Formula(f'=COUNTIFS({rng("A")},A{i},{rng("E")},"")'),
                  Formula(f"=ROUNDUP(C{i}*(1+$B$2/100),0)"), Formula(f"=E{i}/{en.VOLTS}")] for i, p in enumerate(panels, 5)])
    for r in range(5, end):
        ws.cell(r, 3).number_format, ws.cell(r, 6).number_format = "0.0", "0.0"
    body = []
    for p in panels:
        body.append([p, "Controller, modules, relays and gateway in the panel", "", 1, None, "Not recorded. Take it from the datasheet", None, None])
        for (panel, kind, watts, why, ohm), rs in types.items():
            if panel == p:
                runs = [r["length_m"] for r in rs if sc.is_num(r["length_m"])]
                body.append([p, kind, sc.compress_tags(r["device"] for r in rs), len(rs), watts, why, max(runs) if runs else None, ohm])
    rows_ = []
    for i, (panel, kind, tags, n, watts, why, far, ohm) in enumerate(body, top + 1):
        drop = [Formula(f'=IF(E{i}="","",2*H{i}*I{i}/1000*E{i}/{en.VOLTS})'), Formula(f'=IF(E{i}="","",J{i}/{en.VOLTS})')] if far is not None and ohm else ["", ""]
        rows_.append([panel, kind, tags, n, watts, Formula(f'=IF(E{i}="","",D{i}*E{i})'), why, "" if far is None else far, ohm or "", *drop])
    put(ws, top - 1, 1, "Loads. Voltage drop = 2 x length x resistance x current, for the longest cable of that type. Compare it with the lowest supply voltage of the device.", wrap=False)
    end = table(ws, top, ["Panel", "Load", "Devices", "Qty", "Load of one, W", "Load of all, W", "Load taken from", "Longest cable, m", "Resistance, ohm per km", "Voltage drop, V", "Drop, %"], rows_,
                [18, 42, 30, 11, 12, 12, 42, 11, 14, 11, 9])
    for r in range(top + 1, end):
        if ws.cell(r, 5).value is None:
            ws.cell(r, 5).fill = INPUT
        ws.cell(r, 10).number_format, ws.cell(r, 11).number_format = "0.00", "0.0%"
    other = {}
    for r in rows:
        if r["watts"] == 0:
            other.setdefault(r["source"], []).append(r["device"])
    if other:
        table(ws, end + 1, ["No load on the 24 V supply", "Devices"], [[k, sc.compress_tags(v)] for k, v in other.items()])
    page(ws)


def cable_sheet(wb, data, waste):
    rows = en.cables(data)
    if not rows:
        return
    ws = wb.create_sheet("Cable Schedule")
    put(ws, 1, 1, "One row for each cable run, with the route measured on site. The BOM adds the wastage below once for each cable type.", wrap=False)
    put(ws, 2, 1, "Wastage (%)")
    put(ws, 2, 2, waste)
    end = table(ws, 4, ["Cable", "Tag", "From floor", "To", "To floor", "Cable type", "Route, m", "Signals", "Cable is", "Check"],
                [[r["cable"], r["from"], r["from_floor"], r["to"], r["to_floor"], r["type"], r["length_m"] if r["length_m"] is not None else "Not measured", r["signals"], r["status"], r["note"]] for r in rows],
                [20, 16, 16, 16, 16, 32, 12, 18, 12, 44])
    ws.freeze_panes, ws.auto_filter.ref, ws.print_title_rows = "C5", f"A4:J{end - 1}", "4:4"
    types = list(dict.fromkeys(r["type"] for r in rows if r["status"] == "New"))
    if types:
        table(ws, end + 1, ["Cable type", "New runs", "Not measured", "Route, m", "With wastage, m"],
              [[t, Formula(f'=COUNTIFS($F$5:$F${end - 1},A{i},$I$5:$I${end - 1},"New")'),
                Formula(f'=COUNTIFS($F$5:$F${end - 1},A{i},$I$5:$I${end - 1},"New",$G$5:$G${end - 1},"Not measured")'),
                Formula(f'=SUMIFS($G$5:$G${end - 1},$F$5:$F${end - 1},A{i},$I$5:$I${end - 1},"New")'), Formula(f"=ROUNDUP(ROUND(D{i}*(1+$B$2/100),6),0)")] for i, t in enumerate(types, end + 2)])
    page(ws)
