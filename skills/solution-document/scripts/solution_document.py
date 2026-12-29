#!/usr/bin/env python3
"""Build a client-ready Word solution document, with an ROI story, from survey.json.

Usage: python3 solution_document.py survey.json solution.docx [--roi roi-inputs.json] [--bom bom.xlsx]

Without complete ROI inputs the document is still built, and it lists what the
ROI needs instead of showing a figure. When only the project cost is missing,
it shows the highest cost that the savings can repay.
"""
import argparse
import json
import pathlib
import re
import sys

import roi
import survey_common as sc

NAMES = {"electrical": "Electricity", "water": "Water", "hvac": "HVAC", "air_quality": "Air quality", "other": "Other systems"}
ORDER = {"high": 0, "medium": 1, "low": 2}
# These words appear in many site names, so they only decide when nothing else matches.
WEAK = {"building", "plant", "commercial", "industr", "factory", "campus", "tower", "engineering", "market", "training", "utility"}
PROFILES = pathlib.Path(__file__).resolve().parent.parent / "references" / "site-profiles.json"


def profile(project):
    """Return (key, profile). Match site_subtype first, then site_type, then use the general profile."""
    profiles = json.loads(PROFILES.read_text(encoding="utf-8"))
    for field in ("site_subtype", "site_type"):
        text = str(project.get(field) or "").lower().replace("_", " ")
        if text.replace(" ", "_") in profiles:
            key = text.replace(" ", "_")
            return key, profiles[key]
        best = None
        for key, item in profiles.items():
            for word in item["match"]:
                w = word.replace("_", " ")
                score = (word not in WEAK, len(w))
                # the longest matching word wins, so "cold storage" beats "store"
                if re.search(r"\b" + re.escape(w), text) and (best is None or score > best[0]):
                    best = (score, key)
        if best:
            return best[1], profiles[best[1]]
    return "general", profiles["general"]


def plural(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


PLAIN = {"no points": "Signals still to be listed", "cable length not measured": "Cable length still to be measured",
         "no cable recorded": "Cable or wireless link still to be chosen", "no panel assigned": "Panel still to be chosen",
         "status (new or existing) is not confirmed": "New or existing still to be confirmed", "no zone recorded": "Location still to be recorded",
         "COMM points but no protocol recorded": "Communication protocol still to be confirmed"}


def plain_checks(warnings):
    """Turn the survey checker's messages, one per item, into one client-readable line per kind."""
    groups = {}
    for w in warnings:
        who, _, what = w.partition(": ")
        groups.setdefault(PLAIN.get(what, what or w), []).append(who.split()[-1] if what else "")
    return [text[0].upper() + text[1:] + (f": {', '.join(tags[:8])}" + (f" and {len(tags) - 8} more" if len(tags) > 8 else "") if any(tags) else "")
            for text, tags in groups.items()]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("survey")
    ap.add_argument("output")
    ap.add_argument("--roi", help="ROI inputs file")
    ap.add_argument("--bom", help="priced BOM workbook, used for the project cost")
    a = ap.parse_args()
    data = sc.load(a.survey)
    warnings = sc.report_checks(data)
    # The client's "no" wins: nothing is proposed for an asset marked monitor: false.
    refused = {x["tag"] for x in data["assets"] if x.get("monitor") is False}
    dropped = {x["tag"] for x in data["devices"] if x.get("asset") in refused}
    if dropped:
        print(f"WARNING left out, because their asset is marked monitor: false: {', '.join(sorted(dropped))}. "
              "Check that the BOM leaves them out too.", file=sys.stderr)
        data["devices"] = [x for x in data["devices"] if x["tag"] not in dropped]
        data["points"] = [p for p in data["points"] if p.get("device") not in dropped]
    pr = data["project"]
    _, prof = profile(pr)

    inputs, missing = None, ["project cost", "yearly running cost", "yearly energy, water and maintenance costs"]
    if a.bom and not a.roi:
        ap.error("--bom needs --roi, because the savings and running cost come from that file")
    if a.roi:
        inputs = roi.load(a.roi)
        unpriced = 0
        if a.bom:
            total, unpriced = roi.bom_total(a.bom)
            inputs.setdefault("capital", [])
            if not isinstance(inputs["capital"], list):
                sys.exit("ROI inputs: 'capital' must be a list of objects")
            inputs["capital"].insert(0, {"name": "Priced bill of materials", "amount": total,
                                         "basis": "example" if pr.get("example") else "quote", "source": pathlib.Path(a.bom).name})
        errors, missing = roi.check(inputs, bool(pr.get("example")))
        if unpriced:
            missing.append(f"prices for {plural(unpriced, 'BOM line')}")
        if errors:
            for e in errors:
                print("ERROR  ", e, file=sys.stderr)
            sys.exit(f"{len(errors)} error(s). Fix the ROI inputs and run again.")
    ready = bool(inputs) and not missing

    try:
        from docx import Document
        from docx.oxml import OxmlElement
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.oxml.ns import qn
        from docx.shared import Cm, Pt, RGBColor
        import charts
    except ImportError:
        sys.exit("python-docx is needed: pip install python-docx")
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2)
    doc.styles["Normal"].font.name, doc.styles["Normal"].font.size = "Calibri", Pt(10.5)
    for n in ("Title", "Heading 1", "Heading 2"):
        doc.styles[n].font.color.rgb = RGBColor(0x1F, 0x3A, 0x4D)

    def para(text, style=None, lead=None):
        p = doc.add_paragraph(style=style)
        if lead:
            p.add_run(lead + " ").bold = True
        p.add_run(text)
        return p

    def bullets(items, style="List Bullet"):
        for t in items:
            para(str(t), style)

    def table(headers, rows, widths, bold_rows=()):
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
        for i, row in enumerate(t.rows):
            for j, (c, w) in enumerate(zip(row.cells, widths)):
                c.width = Cm(w)
                for p in c.paragraphs:
                    p.paragraph_format.space_after = Pt(2)
                    # keep short tables on one page
                    p.paragraph_format.keep_with_next = len(t.rows) <= 10 and i < len(t.rows) - 1
                    for run in p.runs:
                        run.font.size = Pt(9)
                        run.bold = i == 0 or j == 0 or i - 1 in bold_rows
        doc.add_paragraph()

    def diagram(boxes):
        """Boxes from left to right with arrows between them, as a table that anyone can edit."""
        t = doc.add_table(rows=1, cols=2 * len(boxes) - 1)
        t.autofit = False
        for i, col in enumerate(t.columns):
            cell, wide = t.cell(0, i), Cm(3.65 if i % 2 == 0 else 0.8)
            col.width = cell.width = wide
            cell.vertical_alignment = 1
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            if i % 2:
                p.add_run("\u2192").bold = True
                continue
            name, text = boxes[i // 2]
            last = i // 2 == len(boxes) - 1
            shade = OxmlElement("w:shd")
            for k, v in (("val", "clear"), ("color", "auto"), ("fill", "1F3A4D" if last else "DCE6F1")):
                shade.set(qn(f"w:{k}"), v)
            cell._tc.get_or_add_tcPr().append(shade)
            p.paragraph_format.space_before = p.paragraph_format.space_after = Pt(4)
            q = cell.add_paragraph()
            q.alignment = WD_ALIGN_PARAGRAPH.CENTER
            q.paragraph_format.space_after = Pt(4)
            for run, size in ((p.add_run(name), 10), (q.add_run(text), 8.5)):
                run.font.size = Pt(size)
                run.bold = size == 10
                if last:
                    run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        doc.add_paragraph()

    unit = (inputs or {}).get("display_unit") or {}
    currency = str((inputs or {}).get("currency") or "")

    def money(v):
        v = v / unit.get("divide_by", 1)
        text = f"{abs(v):,.2f}" if unit else f"{abs(v):,.0f}"
        return " ".join(x for x in (("-" if v < 0 else "") + currency, text, unit.get("name", "")) if x) if currency \
            else ("-" if v < 0 else "") + text + (f" {unit['name']}" if unit else "")

    def rate(r):
        return " / ".join(f"{r['percent'][c]:g}%" for c in roi.CASES)

    def back(r):
        return f"{r['payback']:.1f} years" if r["payback"] is not None else f"Not within {plural(inputs['period_years'], 'year')}"

    cases = {c: roi.result(inputs, c) for c in roi.CASES} if ready else {}
    base = cases.get("base")
    site = pr.get("site") or "the site"
    linked = {x.get("asset") for x in data["devices"]}
    connected = [x for x in data["assets"] if x["tag"] not in refused and (x["tag"] in linked or x.get("monitor") is True)]
    undecided = [x for x in data["assets"] if x["tag"] not in refused and x not in connected]
    systems = [s for s in sc.SYSTEMS if any((x.get("system") or "other") == s for x in connected + data["devices"])]
    names = [NAMES[s] if s == "hvac" else NAMES[s].lower() for s in systems if s != "other" or len(systems) == 1]
    listed = " and ".join(filter(None, [", ".join(names[:-1]), names[-1]])) if names else "the site's systems"
    # High priority also covers items that only block the design. "urgent": false marks those; without it, assume urgent.
    high = [f for f in data["findings"] if f.get("priority") == "high" and f.get("urgent") is not False]
    rest = sorted((f for f in data["findings"] if f not in high), key=lambda f: ORDER.get(f.get("priority"), 3))

    outside = [x.get("name") or x["tag"] for x in undecided if x.get("system") in ("electrical", "hvac", "water")]
    outside += [f"{x.get('description') or x['tag']} (not decided)" for x in data["devices"] if x.get("status") not in ("new", "existing")]
    doc.add_heading(f"Digital twin solution for {site}", 0)
    if pr.get("example"):
        para("This site and all its figures are made up to show how the document looks.", lead="Example only.")
    line = [f"Client: {pr['client']}" if pr.get("client") else "", f"Survey date: {pr['survey_date']}" if pr.get("survey_date") else ""]
    if any(line):
        para("   |   ".join(x for x in line if x))

    doc.add_heading("Summary", 1)
    if high:
        para(f"The survey found {plural(len(high), 'high priority issue')} to deal with first. "
             f"{'It does' if len(high) == 1 else 'They do'} not depend on this project and should not wait for it.", lead="Act now.")
    if pr.get("summary"):
        para(pr["summary"])
    para(f"The proposed digital twin brings {listed} into one view, so the team can find waste and faults earlier.")
    if ready:
        verdict = (f"In the base case the {money(base['capital'])} project pays back in {base['payback']:.1f} years and returns "
                   f"{base['roi']:.0f}% over {plural(inputs['period_years'], 'year')}." if base["payback"] is not None else
                   f"In the base case the {money(base['capital'])} project does not pay back within {plural(inputs['period_years'], 'year')} "
                   "from the savings counted here. Reduce the scope, or show the value of the benefits that are not counted.")
        if outside:
            verdict += " This depends on equipment that is not in the design yet, listed under ROI story."
        para(verdict)
    else:
        para("The return is not calculated yet, because some figures are still needed. They are listed under ROI story.")

    if high:
        doc.add_heading("Act now, with or without this project", 1)
        para("A digital twin does not fix these. They are not counted as a benefit of the project.")
        table(["Location", "What was seen", "Action", "Evidence"],
              [[f.get("location"), f.get("observation"), f.get("recommendation"), f.get("evidence")] for f in high], [3.4, 4.6, 5, 4])

    doc.add_heading("The need", 1)
    para(f"Common problems at this type of {prof['label']}:")
    bullets(prof["pains"])
    if rest:
        para("Other findings from the survey. Repairs in this list are separate from the project.")
        table(["Priority", "Location", "Observation", "Recommendation"],
              [[(f.get("priority") or "").capitalize(), f.get("location"), f.get("observation"), f.get("recommendation")] for f in rest],
              [2, 4, 5, 6])
    elif not high:
        para("The survey recorded no findings for this site.")

    doc.add_heading("The solution", 1)
    para("Readings from the site become actions for the team. The savings come from the last step, so someone must own it.")
    existing = sum(1 for d in data["devices"] if d.get("status") == "existing")
    added = sum(1 for d in data["devices"] if d.get("status") == "new")
    open_ = len(data["devices"]) - added - existing
    kit = ", ".join(f"{n} {word}" for n, word in ((added, "new"), (existing, "existing"), (open_, "undecided")) if n)
    panels = [p["tag"] + ("" if p.get("status") in ("new", "existing") else " (undecided)") for p in data["panels"]]
    diagram([("Meters and sensors", kit or "To be selected"),
             ("Panel or gateway", ", ".join(panels[:3]) + (" and more" if len(panels) > 3 else "") or "To be selected"),
             ("Digital twin", "3D view, history and alerts"), ("Team acts", "Fix, adjust and plan")])
    rows = []
    for s in systems:
        assets = [x for x in connected if (x.get("system") or "other") == s]
        kinds = {}
        for x in data["devices"]:
            if (x.get("system") or "other") == s:
                status = x.get("status") if x.get("status") in ("new", "existing") else "undecided"
                k = x.get("description") or x["tag"]
                kinds.setdefault(status, {}).setdefault(k, 0)
                kinds[status][k] += 1
        text = "; ".join(f"{label}: " + ", ".join(f"{n} x {k}" for k, n in kinds[status].items())
                         for status, label in (("new", "New"), ("existing", "Already on site"), ("undecided", "Not decided")) if status in kinds)
        rows.append([NAMES[s], ", ".join(x.get("name") or x["tag"] for x in assets) or "Rooms or shared areas", text or "No device chosen yet"])
    if rows:
        table(["System", "Equipment connected", "Meters and sensors"], rows, [3, 6, 8])
    if refused:
        para(", ".join(x.get("name") or x["tag"] for x in data["assets"] if x["tag"] in refused) + ".", lead="Not connected, by decision:")
    if undecided:
        para(", ".join(x.get("name") or x["tag"] for x in undecided) + ". Nothing is proposed for these until the client decides.",
             lead="Recorded, no decision yet:")
    para("The twin adds information for the team. It does not replace fire, gas, medical or other safety alarms.")
    counts = sc.panel_counts(data)
    if data["points"]:
        para(f"The design collects {plural(len(data['points']), 'signal')}:")
        table(["Panel", *sc.SIGNALS], [[p, *(str(v[s]) for s in sc.SIGNALS)] for p, v in counts.items()], [5, 2.4, 2.4, 2.4, 2.4, 2.4])
    assumed = sum(1 for p in data["points"] if p.get("assumed"))
    if assumed:
        para(f"{plural(assumed, 'signal')} came from standard practice, not from the survey, and must be confirmed on site.")
    controls = sum(1 for p in data["points"] if p.get("signal") in ("AO", "DO"))
    if controls:
        para(f"{plural(controls, 'signal')} can start, stop or adjust equipment. The client must approve each one before it is connected.")

    doc.add_heading("ROI story", 1)
    if ready:
        spend = "; ".join(f"{r['name'].lower()} costs {money(r['baseline'])} a year" for r in inputs["savings"])
        para(f"Today, {spend}.", lead="Before.")
        n = sum(1 for d in data["devices"] if d.get("status") == "new")
        adds = f" and adds {plural(n, 'new device')}" if n else ""
        para(f"The project costs {money(base['capital'])}{adds}. It costs {money(base['running'])} a year to run. "
             f"The first year counts {inputs['first_year_percent']:g}% of the full saving, while the team learns to use it.", lead="The change.")
        end = (f"The project pays for itself in {base['payback']:.1f} years." if base["payback"] is not None
               else f"These savings alone do not repay the project within {plural(inputs['period_years'], 'year')}.")
        # Only tell the site-type story when this design connects the equipment it talks about.
        covered = {x.get("system") or "other" for x in connected}
        story = prof["story"] if set(prof["story_needs"]) <= covered else f"the team sees {listed} readings in one place and acts on what has changed"
        para(f"With the twin in use, {story}. The base case saves {money(base['gross'])} in a full year, "
             f"or {money(base['net'])} after running costs. {end}", lead="After.")
        head = ["Full-year amount", "Low case", "Base case", "High case"]
        rows = [[f"{r['name']} saved"] + [f"{r['percent'][c]:g}% = {money(r['baseline'] * r['percent'][c] / 100)}" for c in roi.CASES]
                for r in inputs["savings"]]
        rows.append(["Running cost"] + [money(cases[c]["running"]) for c in roi.CASES])
        key = len(rows)
        rows.append(["Net saving"] + [money(cases[c]["net"]) for c in roi.CASES])
        rows.append(["Payback"] + [back(cases[c]) for c in roi.CASES])
        rows.append([f"Net gain after {plural(inputs['period_years'], 'year')}"] + [money(cases[c]["cumulative"][-1]) for c in roi.CASES])
        rows.append([f"{inputs['period_years']}-year ROI"] + [f"{cases[c]['roi']:.0f}%" for c in roi.CASES])
        if base["npv"] is not None:
            rows.append([f"Net present value at {inputs['discount_percent']:g}%"] + [money(cases[c]["npv"]) for c in roi.CASES])
        table(head, rows, [5, 4, 4, 4], range(key, len(rows)))
        if outside:
            names_ = ", ".join(outside[:8]) + (f" and {len(outside) - 8} more" if len(outside) > 8 else "")
            para(f"The savings assume that the twin covers the main energy users. These are not in the design yet: {names_}. "
                 "Decide on them before relying on this return.", lead="Coverage.")
            print(f"WARNING the return assumes coverage that the design does not have yet: {names_}", file=sys.stderr)
        if cases["low"]["payback"] is None and base["payback"] is not None:
            para(f"The low case does not pay back within {plural(inputs['period_years'], 'year')}. "
                 "An agreed baseline and a named person who acts on alerts reduce this risk.")
        div, label = unit.get("divide_by", 1), " ".join(x for x in (currency, unit.get("name", "")) if x) or "Amount"
        if not unit and max(abs(v) for x in cases.values() for v in x["cumulative"]) >= 1e6:
            div, label = 1e6, f"{currency} million".strip()  # full numbers would overlap on the axis
        fmt = "#,##0.0" if max(abs(v) for x in cases.values() for v in x["cumulative"]) / div < 20 else "#,##0"
        years = inputs["period_years"]
        title = (f"The base case recovers its cost in {base['payback']:.1f} years" if base["payback"] is not None
                 else f"The base case does not recover its cost within {plural(years, 'year')}")
        charts.lines(doc, title, title + ". " + "; ".join(f"{c} case ends at {money(cases[c]['cumulative'][-1])}" for c in roi.CASES),
                     f"Running total, {label}", ["Start"] + [f"Year {y}" for y in range(1, years + 1)],
                     [(f"{c.capitalize()} case", [v / div for v in cases[c]["cumulative"]], colour, width)
                      for c, colour, width in (("low", "C58B4A", 1.75), ("base", "1F5C99", 3), ("high", "7FA37F", 1.75))], fmt)

        doc.add_heading("What changes the return most", 2)
        ranked = roi.sensitivity(inputs)
        first = ranked[0]
        what = {"capital": "cost", "running": "cost", "savings": "saving"}
        para(f"Each figure below is made 20% worse, one at a time. {first['name']} has the largest effect, so confirm it first.")
        rows = []
        for x in ranked:
            limit = "No limit in this range"
            if x["limit"] is not None:
                limit = (f"At least {x['percent'] * x['limit']:.1f}% saved" if x["group"] == "savings" else f"At most {money(x['value'] * x['limit'])}")
            elif x["group"] == "savings":
                limit = "Not needed to break even"
            if base["cumulative"][-1] < 0 and x["limit"] is None:
                limit = "Cannot fix the return alone"
            rows.append([f"{x['name']} ({what[x['group']]})", back(x["worse"]), f"{x['worse']['roi']:.0f}%", limit])
        table(["Figure", "Payback if 20% worse", f"{years}-year ROI if 20% worse", f"Needed to break even in {plural(years, 'year')}"], rows, [5.6, 3.6, 3.4, 4.4])
        charts.tornado(doc, f"{first['name']} moves the return most", f"Effect of a 20% change in each figure on the {years}-year net gain, largest first: "
                       + ", ".join(x["name"] for x in ranked), f"Net gain after {plural(years, 'year')}, {label}",
                       [f"{x['name'][:38].rstrip()}{'...' if len(x['name']) > 38 else ''}" for x in ranked],
                       [("20% worse", [x["worse"]["cumulative"][-1] / div for x in ranked], "C58B4A"),
                        ("20% better", [x["better"]["cumulative"][-1] / div for x in ranked], "1F5C99")], base["cumulative"][-1] / div, fmt)

        doc.add_heading("Where the figures come from", 2)
        rows = [[r["name"], money(r["amount"]), roi.BASES[r["basis"]], r.get("source") or "-"] for r in inputs["capital"]]
        rows += [[r["name"] + " (yearly)", money(r["amount"]), roi.BASES[r["basis"]], r.get("source") or "-"] for r in inputs["running"]]
        for r in inputs["savings"]:
            rows.append([r["name"] + ": cost today", money(r["baseline"]), roi.BASES[r["basis"]], r.get("source") or "-"])
            rows.append([r["name"] + ": saving", rate(r), roi.BASES[r["percent_basis"]],
                         r.get("percent_source") or "-"])
        table(["Input", "Value", "Basis", "Source"], rows, [4.8, 3.6, 3, 5.6])
        para("ROI is the net gain over the period divided by the project cost. Tax, inflation and finance costs are left out. "
             "These are estimates, not a guarantee.")
    else:
        para("These figures are needed before a return can be shown:")
        bullets(m[0].upper() + m[1:] for m in missing)
        if inputs and roi.budget_ready(inputs):
            para("The savings and running cost are known, so the highest project cost they can repay is:")
            ends = [y for y in (2, 3, 5) if y <= inputs["period_years"]] or [inputs["period_years"]]
            table(["Repaid within", "Low case", "Base case", "High case"],
                  [[plural(y, "year")] + [money(roi.budget(inputs, c, y)) for c in roi.CASES] for y in ends], [5, 4, 4, 4])
            para("A quotation above the base case figure needs a smaller scope or a longer payback. These limits use the same yearly costs "
                 "and saving rates as the ROI, listed here:")
            bullets(f"{r['name']}: {money(r['baseline'])} a year ({roi.BASES[r['basis']].lower()}), saving "
                    f"{rate(r)} ({r.get('percent_source') or roi.BASES[r['percent_basis']].lower()})"
                    for r in inputs["savings"])
        para(f"Once they are known, the main measure to follow is: {prof['measure'][0].lower() + prof['measure'][1:]}.")
    extra = (inputs or {}).get("not_counted") or [prof["not_counted"]]
    para("Benefits that are real but not counted in the return:" if ready else "Benefits to discuss with the client:")
    bullets(extra)

    doc.add_heading("Delivery plan", 1)
    para("The client approves each stage before the next one starts.")
    bullets((["Confirm that the high priority issues have been dealt with."] if high else []) + ["Close the open survey items listed below.",
             f"Agree the baseline from 12 months of bills. Track it as: {prof['measure'][0].lower() + prof['measure'][1:]}.",
             "Finalise the IO summary and the bill of materials, then confirm the price.",
             "Install during agreed shutdowns and check every signal against a reading on site.",
             "Launch the twin, train the team and name the person who acts on alerts.",
             "Compare each month with the baseline, corrected for weather, occupancy or output."], "List Number")
    if pr.get("access_limits"):
        para("Site limits that affect the plan:")
        bullets(pr["access_limits"])

    doc.add_heading("Open items and assumptions", 1)
    if data["gaps"]:
        table(["Open item", "Why it matters", "Action", "Owner"],
              [[g.get("item"), g.get("why_it_matters"), g.get("action"), g.get("owner")] for g in sc.group_gaps(data["gaps"])], [4.4, 5, 5, 2.6])
    if warnings:
        para("Survey data still to complete:")
        bullets(plain_checks(warnings))
    if data["design"].get("assumptions"):
        para("Design assumptions:")
        bullets(data["design"]["assumptions"])
    para("This document is based on a visual survey. A qualified engineer must check the design before anything is ordered or connected.")
    doc.save(a.output)

    print(f"Wrote {a.output} (site profile: {prof['label']})")
    if ready:
        for c in roi.CASES:
            print(f"  {c:<4} net {money(cases[c]['net'])} a year, payback {back(cases[c]).lower()}, ROI {cases[c]['roi']:.0f}%")
        print("  Matters most:", ", ".join(x["name"] for x in ranked[:3]))
        guess = [r["name"] for k in ("capital", "running", "savings") for r in inputs[k] if r["basis"] == "assumed"]
        if guess:
            print("  Assumed, not confirmed:", ", ".join(guess))
    else:
        print("  ROI not calculated. Still needed: " + "; ".join(missing))


if __name__ == "__main__":
    main()
