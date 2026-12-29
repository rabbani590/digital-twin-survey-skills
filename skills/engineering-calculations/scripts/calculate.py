#!/usr/bin/env python3
"""Work out tanks, pipes, pumps, loads, cooling, consumption, savings and monitoring points from survey.json.

Usage: python3 calculate.py survey.json calculations.xlsx [--json calculations.json]
Every result shows its formula, inputs and where each input came from. A missing input leaves the result open.
"""
import argparse
import json
import pathlib
import re

import site_calc as s
import survey_common as sc
import xlsx_common as x

ASSUMED = x.PatternFill("solid", fgColor="FFE08A")
FORMATS = {0: "#,##0", 1: "#,##0.0", 2: "#,##0.00", 3: "#,##0.000"}


def worked(ws, calcs):
    """The calculations with live formulas. Returns {ref: cell of the result}."""
    x.put(ws, 1, 1, "Yellow cells are inputs and can be changed. Dark yellow is an assumption. An empty one is missing: fill it in and the result appears.")
    heads = ["Ref", "Item", "Calculation or input", "Symbol", "Value", "Unit", "Formula, or where the input comes from", "Note"]
    x.table(ws, 3, heads, [], [8, 22, 44, 9, 14, 14, 58, 60])
    row, cells = 4, {}
    for c in calcs:
        start, at = row, {}
        for symbol, i in c.inputs.items():
            x.put(ws, row, 1, c.ref)
            x.put(ws, row, 2, c.item)
            x.put(ws, row, 3, f"   {i.label}")
            x.put(ws, row, 4, symbol)
            if i.calc:
                x.put(ws, row, 5, x.Formula(f"={cells[i.calc.ref]}"), fmt=FORMATS[i.calc.digits])
            else:
                x.put(ws, row, 5, i.value, fill=ASSUMED if i.assumed else x.INPUT, fmt="#,##0.###" if i.value is not None and i.value != int(i.value) else "#,##0")
            x.put(ws, row, 6, i.unit)
            x.put(ws, row, 7, i.origin)
            at[symbol] = f"E{row}"
            row += 1
        text = re.sub(r"\b[A-Za-z]\w*\b", lambda m: at.get(m[0], m[0]), c.expr)
        for col, value in ((1, c.ref), (2, c.item), (3, c.title), (6, c.unit), (7, c.expr), (8, ". ".join(t for t in (f"Open: {'; '.join(c.missing)}" if c.missing else c.status, c.note) if t))):
            x.put(ws, row, col, value, bold=col == 3)
        x.put(ws, row, 5, x.Formula(f'=IF(COUNT(E{start}:E{row - 1})<{len(at)},"Open",IFERROR({text},"Check"))'), bold=True, fmt=FORMATS[c.digits])
        cells[c.ref] = f"E{row}"
        row += 2
    ws.freeze_panes = "A4"
    return cells


def workbook(path, site, points, left):
    wb = x.Workbook()
    results = wb.active
    results.title = "Results"
    calc_ws = wb.create_sheet("Calculations")
    cells = worked(calc_ws, site.calcs)

    def link(c):
        return x.Formula(f"=Calculations!{cells[c.ref]}")

    x.put(results, 1, 1, f"Engineering calculations: {site.data['project'].get('name') or 'site'}", bold=True)
    x.put(results, 2, 1, "Survey-stage results. A qualified engineer checks them before anyone sizes, orders or switches anything.", wrap=False)
    x.table(results, 4, ["Ref", "Item", "Result of", "Value", "Unit", "Status", "Missing", "Note"], [], [8, 24, 44, 14, 16, 20, 48, 60])
    for r, c in enumerate(site.calcs, 5):
        for col, v in ((1, c.ref), (2, c.item), (3, c.title), (5, c.unit), (6, c.status), (7, "; ".join(c.missing)), (8, c.note)):
            x.put(results, r, col, v)
        x.put(results, r, 4, link(c), fmt=FORMATS[c.digits])
    results.freeze_panes = "A5"
    results.auto_filter.ref = f"A4:H{max(5, results.max_row)}"

    def sheet(title, heads, rows, widths, intro=""):
        ws, at = wb.create_sheet(title), 1
        if intro:
            x.put(ws, 1, 1, intro, wrap=False)
            at = 3
        x.table(ws, at, heads, rows or [["None found"]], widths)
        ws.freeze_panes = f"A{at + 1}"
        return ws

    sheet("Missing Inputs", ["What is missing", "Where", "Items", "Results that wait for it"], missing(site), [46, 50, 8, 80], "Measure or ask for these. The survey is the place to add them, so that every document changes with it.")
    rows = [[o["item"], o["evidence"], o["action"], link(o["saving"]), o["saving"].unit, link(o["cost"]) if o["cost"] else "No bill with a cost in the survey" if o["saving"].unit == "kWh/year" else "", o["confirm"]] for o in site.savings]
    ws = sheet("Savings To Check", ["Item", "What the figures show", "What to check or do", "Amount", "Unit", "Cost per year (currency of the bills)", "Confirm first"], rows, [22, 44, 44, 14, 14, 22, 50],
               "Possible savings from this survey's own figures. Two rows on one item overlap, so do not add them up. They are not a promise and not an ROI.")
    for r in range(4, 4 + len(site.savings)):
        for col in (4, 6):
            ws.cell(r, col).number_format = "#,##0.0" if col == 4 else "#,##0"
    rows = [[p["equipment"], sc.compress_tags(p["tags"]), len(p["tags"]), p["measure"], "; ".join(p["figures"]), p["status"], sc.compress_tags(p["devices"]), p["select"], ""] for p in sorted(points, key=lambda p: p["status"] != "Missing")]
    sheet("Monitoring Points", ["Equipment", "Tags", "Qty", "What to measure", "Figure that needs it", "Status", "Device", "For the selection", "Client's decision"], rows, [30, 34, 6, 38, 40, 24, 24, 40, 18],
          "A proposal. Nothing here is in the BOM until the client agrees and the device is added to the survey.")
    ws = wb["Monitoring Points"]
    for n, (tag, why) in enumerate(left):
        x.put(ws, ws.max_row + (2 if not n else 1), 1, f"Left out: {tag}. {why}", wrap=False)
    rows = [[c["id"], c.get("name") or "", c["medium"], c.get("meter") or "", c.get("boundary") or "", c.get("side") or "", str(c["start"]), str(c["end"]), c["days"], c["quantity"], c["unit"], None, c.get("cost"), c.get("source") or ""]
            for g in site.groups.values() for c in g]
    ws = sheet("Consumption", ["Id", "Name", "Medium", "Meter", "Boundary", "Side", "From", "To", "Days", "Quantity", "Unit", "Per day", "Cost", "Source"], rows, [14, 26, 12, 12, 14, 8, 12, 12, 8, 14, 10, 12, 14, 36])
    for r in range(2, 2 + len(rows)):
        x.put(ws, r, 12, x.Formula(f'=IF(COUNT(I{r}:J{r})<2,"",J{r}/I{r})'), fmt="#,##0.00")
        ws.cell(r, 10).number_format = "#,##0.##"
    sheet("Checks", ["Item", "What does not fit"], [list(c) for c in site.checks], [30, 120])
    used = {c.source for c in site.calcs}
    rows = [["Method", *s.SOURCES[k]] for k in s.SOURCES if k in used]
    rows += [["Constant", "Density of water 1000 kg/m³, specific heat 4.186 kJ/kg·K, gravity 9.81 m/s²", ""], ["Constant", f"1 TR = {s.TR_KW} kW, 1 HP = 0.7457 kW", ""]]
    rows += [["Assumption", why, ""] for _, why in s.ASSUMED.values()]
    rows += [["Screen for a second look", f"Water speed above {s.FAST:g} m/s, two sources that differ by more than {s.DIFFERS}%, a bill above {s.SPIKE:g} times the others. These are working values, not limits from a standard", ""]]
    sheet("Basis", ["Kind", "What", "Link"], rows, [26, 100, 80])
    for ws in wb.worksheets:
        x.page(ws)
    x.save(wb, path)


def missing(site):
    found = {}
    for c in site.calcs:
        for m in c.missing:
            r = found.setdefault(m, [{}, {}])
            r[0][c.item] = r[1][c.title] = None
    return [[m, sc.short_tags(items), len(items), "; ".join(titles)] for m, (items, titles) in sorted(found.items(), key=lambda f: -len(f[1][0]))]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("survey")
    ap.add_argument("output", help="workbook to write")
    ap.add_argument("--json", help="also write the results for other documents")
    a = ap.parse_args()
    data = sc.load(a.survey)
    errors, _ = sc.check(data)
    if errors:
        raise SystemExit("\n".join(f"ERROR   {e}" for e in errors))
    site = s.Site(data).run()
    points, left = s.monitoring(data)
    workbook(a.output, site, points, left)
    if a.json:
        out = {"calculations": [c.dump() for c in site.calcs], "checks": [{"item": i, "text": t} for i, t in site.checks],
               "savings": [{**o, "saving": o["saving"].ref, "cost": o["cost"].ref if o["cost"] else None} for o in site.savings],
               "monitoring": points, "not_monitored": [{"tag": t, "why": w} for t, w in left]}
        pathlib.Path(a.json).write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    count = {k: sum(c.status == k for c in site.calcs) for k in (s.DONE, s.ASSUMES, s.OPEN, s.CHECK)}
    print(f"Wrote {a.output}: {len(site.calcs)} calculation(s): " + ", ".join(f"{n} {k.lower()}" for k, n in count.items()))
    for m, where, n, _ in missing(site)[:8]:
        print(f"OPEN    {m}: {where}")
    for item, text in site.checks[:15]:
        print(f"CHECK   {item}: {text}")
    if len(site.checks) > 15:
        print(f"CHECK   {len(site.checks) - 15} more in the workbook")
    print(f"{len(site.savings)} possible saving(s), {sum(p['status'] == 'Missing' for p in points)} missing measurement(s) in the monitoring proposal")


if __name__ == "__main__":
    main()
