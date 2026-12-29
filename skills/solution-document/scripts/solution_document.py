#!/usr/bin/env python3
"""Build a client-ready Word solution document, with an ROI story, from survey.json.

Usage: python3 solution_document.py survey.json solution.docx [--roi roi-inputs.json] [--bom bom.xlsx]

Without complete ROI inputs the document is still built, and it lists what the
ROI needs instead of showing a figure.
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
    """Match site_subtype first, then site_type, then use the general profile."""
    profiles = json.loads(PROFILES.read_text(encoding="utf-8"))
    for field in ("site_subtype", "site_type"):
        text = str(project.get(field) or "").lower().replace("_", " ")
        if text.replace(" ", "_") in profiles:
            return profiles[text.replace(" ", "_")]
        best = None
        for item in profiles.values():
            for word in item["match"]:
                w = word.replace("_", " ")
                score = (word not in WEAK, len(w))
                # the longest matching word wins, so "cold storage" beats "store"
                if re.search(r"\b" + re.escape(w), text) and (best is None or score > best[0]):
                    best = (score, item)
        if best:
            return best[1]
    return profiles["general"]


def plural(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("survey")
    ap.add_argument("output")
    ap.add_argument("--roi", help="ROI inputs file")
    ap.add_argument("--bom", help="priced BOM workbook, used for the project cost")
    a = ap.parse_args()
    data = sc.load(a.survey)
    warnings = sc.report_checks(data)
    pr = data["project"]
    prof = profile(pr)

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
        from docx.shared import Cm, Pt, RGBColor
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

    unit = (inputs or {}).get("display_unit") or {}
    currency = str((inputs or {}).get("currency") or "")

    def money(v):
        v = v / unit.get("divide_by", 1)
        text = f"{abs(v):,.2f}" if unit else f"{abs(v):,.0f}"
        return " ".join(x for x in (("-" if v < 0 else "") + currency, text, unit.get("name", "")) if x) if currency \
            else ("-" if v < 0 else "") + text + (f" {unit['name']}" if unit else "")

    def back(r):
        return f"{r['payback']:.1f} years" if r["payback"] is not None else f"Not within {plural(inputs['period_years'], 'year')}"

    cases = {c: roi.result(inputs, c) for c in roi.CASES} if ready else {}
    base = cases.get("base")
    site = pr.get("site") or "the site"
    systems = [s for s in sc.SYSTEMS if any((x.get("system") or "other") == s for x in data["assets"] + data["devices"])]
    names = [NAMES[s] if s == "hvac" else NAMES[s].lower() for s in systems]
    listed = " and ".join(filter(None, [", ".join(names[:-1]), names[-1]])) if names else "the site's systems"
    high = [f for f in data["findings"] if f.get("priority") == "high"]

    doc.add_heading(f"Digital twin solution for {site}", 0)
    if pr.get("example"):
        para("This site and all its figures are made up to show how the document looks.", lead="Example only.")
    line = [f"Client: {pr['client']}" if pr.get("client") else "", f"Survey date: {pr['survey_date']}" if pr.get("survey_date") else ""]
    if any(line):
        para("   |   ".join(x for x in line if x))

    doc.add_heading("Summary", 1)
    if pr.get("summary"):
        para(pr["summary"])
    para(f"The proposed digital twin brings {listed} into one view, so the team can find waste and faults earlier.")
    if ready:
        verdict = (f"In the base case the {money(base['capital'])} project pays back in {base['payback']:.1f} years and returns "
                   f"{base['roi']:.0f}% over {plural(inputs['period_years'], 'year')}." if base["payback"] is not None else
                   f"In the base case the {money(base['capital'])} project does not pay back within {plural(inputs['period_years'], 'year')} "
                   "from the savings counted here. Reduce the scope, or show the value of the benefits that are not counted.")
        para(verdict)
    else:
        para("The return is not calculated yet, because some figures are still needed. They are listed under ROI story.")

    doc.add_heading("The need", 1)
    para(f"Common problems at this type of {prof['label']}:")
    bullets(prof["pains"])
    if data["findings"]:
        para("What the survey found here:")
        found = sorted(data["findings"], key=lambda f: ORDER.get(f.get("priority"), 3))
        table(["Priority", "Location", "Observation", "Recommendation"],
              [[(f.get("priority") or "").capitalize(), f.get("location"), f.get("observation"), f.get("recommendation")] for f in found],
              [2, 4, 5, 6])
    else:
        para("The survey recorded no findings for this site.")

    doc.add_heading("The solution", 1)
    para("Meters and sensors send readings to a controller panel or gateway. The digital twin shows them on a 3D view of the site, "
         "with history and alerts. The facility team then acts on what has changed.")
    rows = []
    for s in systems:
        assets = [x for x in data["assets"] if (x.get("system") or "other") == s]
        devices = [x for x in data["devices"] if (x.get("system") or "other") == s]
        new = {}
        for x in devices:
            if x.get("status") == "new":
                k = x.get("description") or x["tag"]
                new[k] = new.get(k, 0) + 1
        rows.append([NAMES[s], ", ".join(x.get("name") or x["tag"] for x in assets) or "No equipment listed",
                     ", ".join(f"{n} x {k}" for k, n in new.items()) or "Nothing new"])
    if rows:
        table(["System", "Equipment covered", "New devices"], rows, [3, 6, 8])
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
        worry = f" The survey also found a high priority issue: {high[0].get('observation')}." if high and high[0].get("observation") else ""
        para(f"Today, {spend}.{worry}", lead="Before.")
        n = sum(1 for d in data["devices"] if d.get("status") == "new")
        para(f"The project costs {money(base['capital'])} and adds {plural(n, 'new device')}. It costs {money(base['running'])} a year to run. "
             f"The first year counts {inputs['first_year_percent']:g}% of the full saving, while the team learns to use it.", lead="The change.")
        end = (f"The project pays for itself in {base['payback']:.1f} years." if base["payback"] is not None
               else f"These savings alone do not repay the project within {plural(inputs['period_years'], 'year')}.")
        para(f"With the twin in use, {prof['story']}. The base case saves {money(base['gross'])} in a full year, "
             f"or {money(base['net'])} after running costs. {end}", lead="After.")
        head = ["Full-year amount", "Low case", "Base case", "High case"]
        rows = [[f"{r['name']} saved"] + [f"{r['percent'][c]:g}% = {money(r['baseline'] * r['percent'][c] / 100)}" for c in roi.CASES]
                for r in inputs["savings"]]
        rows.append(["Running cost"] + [money(cases[c]["running"]) for c in roi.CASES])
        key = len(rows)
        rows.append(["Net saving"] + [money(cases[c]["net"]) for c in roi.CASES])
        rows.append(["Payback"] + [back(cases[c]) for c in roi.CASES])
        rows.append([f"{inputs['period_years']}-year ROI"] + [f"{cases[c]['roi']:.0f}%" for c in roi.CASES])
        if base["npv"] is not None:
            rows.append([f"Net present value at {inputs['discount_percent']:g}%"] + [money(cases[c]["npv"]) for c in roi.CASES])
        table(head, rows, [5, 4, 4, 4], range(key, len(rows)))
        if cases["low"]["payback"] is None:
            para(f"The low case does not pay back within {plural(inputs['period_years'], 'year')}. "
                 "An agreed baseline and a named person who acts on alerts reduce this risk.")
        para("Running total after each year:")
        table(["Year", "Low case", "Base case", "High case"],
              [["Start" if y == 0 else str(y)] + [money(cases[c]["cumulative"][y]) for c in roi.CASES] for y in range(inputs["period_years"] + 1)],
              [5, 4, 4, 4])
        doc.add_heading("If one figure changes", 2)
        tests = [("Project cost rises 30%", dict(capital_factor=1.3)), ("Project cost falls 30%", dict(capital_factor=0.7)),
                 ("Savings are 30% lower", dict(saving_factor=0.7)), ("Savings are 30% higher", dict(saving_factor=1.3))]
        table(["Change to the base case", "Payback", f"{inputs['period_years']}-year ROI"],
              [[t, back(r), f"{r['roi']:.0f}%"] for t, r in ((t, roi.result(inputs, "base", **k)) for t, k in tests)], [7, 5, 5])
        doc.add_heading("Where the figures come from", 2)
        rows = [[r["name"], money(r["amount"]), roi.BASES[r["basis"]], r.get("source") or "-"] for r in inputs["capital"]]
        rows += [[r["name"] + " (yearly)", money(r["amount"]), roi.BASES[r["basis"]], r.get("source") or "-"] for r in inputs["running"]]
        for r in inputs["savings"]:
            rows.append([r["name"] + ": cost today", money(r["baseline"]), roi.BASES[r["basis"]], r.get("source") or "-"])
            rows.append([r["name"] + ": saving", " / ".join(f"{r['percent'][c]:g}%" for c in roi.CASES), roi.BASES[r["percent_basis"]],
                         r.get("percent_source") or "-"])
        table(["Input", "Value", "Basis", "Source"], rows, [4.8, 3.6, 3, 5.6])
        para("ROI is the net gain over the period divided by the project cost. Tax, inflation and finance costs are left out. "
             "These are estimates, not a guarantee.")
    else:
        para("These figures are needed before a return can be shown:")
        bullets(m[0].upper() + m[1:] for m in missing)
        para(f"Once they are known, the main measure to follow is: {prof['measure'][0].lower() + prof['measure'][1:]}.")
    extra = (inputs or {}).get("not_counted") or [prof["not_counted"]]
    para("Benefits that are real but not counted in the return:" if ready else "Benefits to discuss with the client:")
    bullets(extra)

    doc.add_heading("Delivery plan", 1)
    para("The client approves each stage before the next one starts.")
    bullets(["Close the open survey items listed below.",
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
              [[g.get("item"), g.get("why_it_matters"), g.get("action"), g.get("owner")] for g in data["gaps"]], [4.4, 5, 5, 2.6])
    if warnings:
        para("Survey data still to complete:")
        bullets(w[0].upper() + w[1:] for w in warnings)
    if data["design"].get("assumptions"):
        para("Design assumptions:")
        bullets(data["design"]["assumptions"])
    para("This document is based on a visual survey. A qualified engineer must check the design before anything is ordered or connected.")
    doc.save(a.output)

    print(f"Wrote {a.output} (site profile: {prof['label']})")
    if ready:
        for c in roi.CASES:
            print(f"  {c:<4} net {money(cases[c]['net'])} a year, payback {back(cases[c]).lower()}, ROI {cases[c]['roi']:.0f}%")
        guess = [r["name"] for k in ("capital", "running", "savings") for r in inputs[k] if r["basis"] == "assumed"]
        if guess:
            print("  Assumed, not confirmed:", ", ".join(guess))
    else:
        print("  ROI not calculated. Still needed: " + "; ".join(missing))


if __name__ == "__main__":
    main()
