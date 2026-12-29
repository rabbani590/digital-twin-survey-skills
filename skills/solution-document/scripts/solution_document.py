#!/usr/bin/env python3
"""Build a client-ready Word solution document, with an ROI story, from survey.json.

Usage: python3 solution_document.py survey.json solution.docx [--roi roi-inputs.json] [--bom bom.xlsx] [--profile company-profile.json]

What only your own team must settle goes into a second file, solution-internal.md, and
to the terminal. Without complete ROI inputs the document is still built, and it says how
savings will be measured instead of showing a figure. When only the project cost is missing,
it shows the highest cost that the savings can repay.
"""
import argparse
import json
import pathlib
import re
import sys

import architecture
import content
import roi
import house_style
import pdf_out
import survey_common as sc

NAMES = {"electrical": "Electricity", "water": "Water", "hvac": "HVAC", "air_quality": "Air quality", "other": "Other systems"}
ORDER = {"high": 0, "medium": 1, "low": 2}
# These words appear in many site names, so they only decide when nothing else matches.
WEAK = {"building", "plant", "commercial", "industr", "factory", "campus", "tower", "engineering", "market", "training", "utility"}
MOST_DRAWINGS = 6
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
    return [text[0].upper() + text[1:] + (f": {sc.short_tags(tags)}" if any(tags) else "")
            for text, tags in groups.items()]


def document_title(project):
    if project.get("document_title"):
        return str(project["document_title"])
    kind = "Monitoring and control solution" if project.get("control_scope") in ("operator_approved", "automatic") else "Digital twin solution"
    return f"{kind} for {project.get('site') or 'the site'}"


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("survey")
    ap.add_argument("output")
    ap.add_argument("--roi", help="ROI inputs file")
    ap.add_argument("--bom", help="priced BOM workbook, used for the project cost")
    ap.add_argument("--profile", help="company settings with a 'document' part. company-profile.json beside the survey is used if it exists")
    ap.add_argument("--pdf", action="store_true", help="also save a PDF beside the document. Needs LibreOffice")
    a = ap.parse_args()
    data = sc.load(a.survey)
    warnings = sc.report_checks(data)
    look = house_style.load(a.survey, a.profile, data["project"], "solution")
    old = sc.replaced(data)
    system = architecture.build(data)  # before the options are taken out, because the drawing marks them
    options = [d for d in data["devices"] if not sc.in_base(d) and not sc.not_a_device(d)]
    data = sc.without_options(data)
    everything = data["devices"]
    data["devices"] = [d for d in data["devices"] if d["tag"] not in old and not sc.not_a_device(d)]
    # An asset that only an option would connect is shown with the options, not in the base scope
    only_option = {d.get("asset") for d in options} - {d.get("asset") for d in data["devices"]}
    data["assets"] = [x for x in data["assets"] if x["tag"] not in only_option or x.get("monitor") is False]
    # The client's "no" wins: nothing is proposed for an asset marked monitor: false.
    refused = {x["tag"] for x in data["assets"] if x.get("monitor") is False}
    dropped = {x["tag"] for x in data["devices"] if x.get("asset") in refused}
    if dropped:
        print(f"WARNING left out, because their asset is marked monitor: false: {', '.join(sorted(dropped))}. "
              "Check that the BOM leaves them out too.", file=sys.stderr)
        data["devices"] = [x for x in data["devices"] if x["tag"] not in dropped]
        data["points"] = [p for p in data["points"] if p.get("device") not in dropped]
    # Life-safety equipment is only read, whatever the survey file says
    kit, hosts = sc.index(data["devices"]), sc.index(data["assets"])
    unsafe = [p for p in data["points"] if p.get("signal") in ("AO", "DO") and p.get("device") in kit and sc.is_life_safety(kit[p["device"]], hosts.get(kit[p["device"]].get("asset")))]
    data["points"] = [p for p in data["points"] if p not in unsafe]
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
    internal = []
    if unsafe:
        internal.append(f"Left out, because life-safety equipment is only monitored: {sc.short_tags(p['tag'] for p in unsafe)}. Remove these commands from the survey, so that the IO summary and the BOM agree.")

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
    house_style.word(doc, look)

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
            for k, v in (("val", "clear"), ("color", "auto"), ("fill", look["colour"] if last else "DCE6F1")):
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
    if "water" not in systems:
        prof = {**prof, "measure": prof["measure"].replace("Energy and water", "Energy").replace(" energy and water", " energy")}
    names = [NAMES[s] if s == "hvac" else NAMES[s].lower() for s in systems if s != "other" or len(systems) == 1]
    listed = " and ".join(filter(None, [", ".join(names[:-1]), names[-1]])) if names else "the site's systems"
    # High priority also covers items that only block the design. "urgent": false marks those; without it, assume urgent.
    high = [f for f in data["findings"] if f.get("priority") == "high" and f.get("urgent") is not False]
    rest = sorted((f for f in data["findings"] if f not in high), key=lambda f: ORDER.get(f.get("priority"), 3))

    options = [d for d in options if d.get("asset") not in refused]
    outside = [x.get("name") or x["tag"] for x in undecided if x.get("system") in ("electrical", "hvac", "water")]
    outside += [f"{x.get('description') or x['tag']} (not decided)" for x in data["devices"] if x.get("status") not in ("new", "existing")]
    doc.add_heading(document_title(pr), 0)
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
    para(f"The proposed digital twin brings {listed} into one view, so the team can find waste and faults earlier. {sc.control_text(data)}")
    if ready:
        verdict = (f"In the base case the {money(base['capital'])} project pays back in {base['payback']:.1f} years and returns "
                   f"{base['roi']:.0f}% over {plural(inputs['period_years'], 'year')}." if base["payback"] is not None else
                   f"In the base case the {money(base['capital'])} project does not pay back within {plural(inputs['period_years'], 'year')} "
                   "from the savings counted here. Reduce the scope, or show the value of the benefits that are not counted.")
        if outside:
            verdict += " This depends on equipment that is not in the design yet, listed under ROI story."
        para(verdict)
    else:
        para("The return is not calculated in this document. The section on savings says how they will be measured.")
    existing = sum(1 for d in data["devices"] if d.get("status") == "existing")
    added = sum(1 for d in data["devices"] if d.get("status") == "new")
    open_ = len(data["devices"]) - added - existing
    kit = ", ".join(f"{n} {word}" for n, word in ((added, "new"), (existing, "existing"), (open_, "undecided")) if n)
    diagram([("Measure", f"{kit} meters and sensors" if kit else "Meters and sensors to be selected"),
             ("Connect", f"{plural(len(data['panels']), 'panel')} or gateways" if len(data["panels"]) > 1 else data["panels"][0].get("name") or data["panels"][0]["tag"] if data["panels"] else "Panel or gateway to be selected"),
             ("Understand", "3D view, history and alerts"), ("Act", "Fix, adjust and plan")])

    goals = pr.get("objectives") or []
    if goals:
        doc.add_heading("Objectives", 1)
        rows = [[g.get("objective"), g.get("measure") or "To be agreed", g.get("action") or "To be agreed"] if isinstance(g, dict) else [str(g), "To be agreed", "To be agreed"] for g in goals]
        table(["Objective", "How it is measured", "What the team does with it"], rows, [5.4, 5.8, 5.8])
    else:
        internal.append("The client's objectives are not recorded. Ask for two to four, and add them to project.objectives.")

    if high:
        doc.add_heading("Act now, with or without this project", 1)
        para("A digital twin does not fix these. They are not counted as a benefit of the project.")
        table(["Location", "What was seen", "Action", "Evidence"],
              [[f.get("location"), f.get("observation"), f.get("recommendation"), f.get("evidence")] for f in high], [3.4, 4.6, 5, 4])

    doc.add_heading("The need", 1)
    pains, dropped = content.true_here(prof["pains"], data)
    if pains:
        para(f"Common at {'an' if prof['label'][0] in 'aeiou' else 'a'} {prof['label']} like this one, and to be checked against its own readings:")
        bullets(pains)
    if dropped:
        internal.append("General wording left out, because the survey does not show its subject: " + " ".join(dropped))
    if rest:
        para("Other findings from the survey. Repairs in this list are separate from the project.")
        table(["Priority", "Location", "Observation", "Recommendation"],
              [[(f.get("priority") or "").capitalize(), f.get("location"), f.get("observation"), f.get("recommendation")] for f in rest],
              [2, 4, 5, 6])
    elif not high:
        para("The survey recorded no findings for this site.")

    doc.add_heading("The solution", 1)
    para("Readings from the site become actions for the team. The savings come from the last step, so someone must own it.")
    for s in systems:
        assets = [x for x in connected if (x.get("system") or "other") == s and str(x.get("type") or "").lower() != "pipe"]
        pipes = [x for x in connected if (x.get("system") or "other") == s and str(x.get("type") or "").lower() == "pipe"]
        kit_ = [x for x in data["devices"] if (x.get("system") or "other") == s]
        rows = content.layers(s, assets + pipes, kit_)
        if rows:
            doc.add_heading(NAMES[s], 2)
            table(["Layer", "What is covered", "Meters and sensors", "What the team can do"], rows, [2.8, 4.8, 4.8, 4.6])
    if options:
        para("These are priced apart and are not in the base scope:", lead="Options.")
        rows = []
        for k in sc.SCOPES[1:]:
            mine = [d for d in options if d["scope"] == k]
            if mine:
                rows.append([k.capitalize(), content.named(mine, "description"), len(mine), "Replace only if the existing meter has no usable output" if k == "conditional" else "The client may add these later"])
        table(["Scope", "Items", "Quantity", "When it applies"], rows, [2.6, 6.4, 2, 6])
    if refused:
        para(content.named([x for x in data["assets"] if x["tag"] in refused], most=8) + ".", lead="Not connected, by decision:")
    if undecided:
        para(content.named(undecided, most=8) + ". Nothing is proposed for these until the client decides.",
             lead="Recorded, no decision yet:")
    para("The twin adds information for the team. It does not replace fire, gas, medical or other safety alarms.")
    counts = sc.panel_counts(data)
    if data["points"]:
        para(f"The design collects {plural(len(data['points']), 'signal')}:")
        rows = [[p, *(str(v[s]) for s in sc.SIGNALS)] for p, v in counts.items()] if len(counts) <= 6 else [
            [f"All {len(counts)} panels", *(str(sum(v[s] for v in counts.values())) for s in sc.SIGNALS)]]
        table(["Panel", *sc.SIGNALS], [["Panel to be chosen" if x[0] == "UNASSIGNED" else x[0], *x[1:]] for x in rows], [5, 2.4, 2.4, 2.4, 2.4, 2.4])
    assumed = sum(1 for p in data["points"] if p.get("assumed"))
    if assumed:
        internal.append(f"{plural(assumed, 'signal')} came from standard practice, not from the survey. Confirm them on site.")
    controls = sum(1 for p in data["points"] if p.get("signal") in ("AO", "DO"))
    if controls:
        para(f"{plural(controls, 'signal')} can start, stop or adjust equipment. The client must approve each one before it is connected.")
        doc.add_heading("What the system controls", 2)
        rows = content.controls(data)
        table(["Equipment", "What the system can do", "How it decides", "Who can override", "If the link fails"],
              [[x or "Client to decide" for x in row] for row in rows], [3.8, 3.8, 3.2, 3, 3.2])
        para("The local controls at the equipment always have the last word. Life-safety equipment, such as fire pumps, smoke fans, lifts and medical gas, is only monitored. So is airfield lighting.")
        if any(not all(row) for row in rows):
            internal.append("Control rules are missing. Ask how each item is run, who may override it and what it must do when the link fails, and write it in design.control_rules.")

    try:
        drawn = architecture.drawings(system, look["colour"])
    except ImportError:
        drawn = []
        internal.append("The architecture drawings are missing, because Pillow is not installed. Run: pip install pillow")
    if drawn:
        doc.add_heading("System architecture", 1)
        para("Drawn from the survey. Dashed boxes are optional, or still to be confirmed before the design is released.").paragraph_format.keep_with_next = True
        for i, (_, canvas, what) in enumerate(drawn[:MOST_DRAWINGS]):
            image, (w, h) = canvas.png()
            p = para(what, lead=f"{canvas.title}.")
            p.paragraph_format.keep_with_next = True
            scale = min(17 / w, 19.5 / h)
            doc.add_picture(image, width=Cm(w * scale))
            doc.inline_shapes[-1]._inline.docPr.set("descr", f"{canvas.title}. {what}")
        if len(drawn) > MOST_DRAWINGS:
            internal.append(f"The solution document shows {MOST_DRAWINGS} of {len(drawn)} architecture drawings. The system-architecture skill makes all of them.")
        internal += [f"Architecture: {x}" for x in system["confirm"]]

    doc.add_heading("What is not included", 1)
    lines = [str(x) for x in pr.get("exclusions") or []]
    lines += [t for t, rx in (("Civil work, scaffolding and making good", "civil|scaffold"), ("Planned shutdowns, which the client arranges", "shutdown"), ("Repair of the faults found in the survey", "repair")) if not re.search(rx, " ".join(lines), re.I)]
    if not controls:
        lines.append("Control of equipment. The system only reads")
    bullets(lines)
    para("Local controls, fire systems and other safety systems always keep authority.")

    doc.add_heading("Software and use", 1)
    table(["Application", "What it shows", "What the client gains"], [list(content.SOFTWARE[s]) for s in systems] or [list(content.SOFTWARE["other"])], [3.4, 7, 6.6])
    para(content.ALERTS, lead="An alert goes one way:")
    table(["User", "Sees", "Can do"], [list(x) for x in content.ROLES], [3.4, 7, 6.6])
    meters = [d for d in everything if d["tag"] not in old and not sc.not_a_device(d) and re.search(r"meter", str(d.get("description")), re.I)]
    calc = content.rules({**data, "devices": everything}, meters)
    if len(calc) > 1:
        doc.add_heading("How values are calculated", 1)
        table(["Value", "Made from", "Rule"], [list(x) for x in calc], [5, 6, 6])

    doc.add_heading("ROI story" if ready else "How savings will be measured", 1)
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
            names_ = sc.short_tags(outside)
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
        internal.append("Before a return can be shown, get: " + "; ".join(missing) + ".")
        baseline = pr.get("savings_method") or {}
        table(["Step", "How"], [["Baseline", baseline.get("baseline") or "12 months of bills and readings before the change"],
                                ["Adjustment", baseline.get("adjustment") or "For weather, occupancy or output, using the same period for both figures"],
                                ["Meters used", baseline.get("meters") or (sc.short_tags(d["tag"] for d in meters) if meters else "To be agreed")],
                                ["Main measure", prof["measure"]],
                                ["Review", baseline.get("review") or "Every month with the person who acts on the results"],
                                ["Owner", baseline.get("owner") or "To be named by the client"]], [3.6, 13.4])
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
    extra = (inputs or {}).get("not_counted") or [prof["not_counted"]]
    para("Benefits that are real but not counted in the return:" if ready else "Benefits to discuss with the client:")
    bullets(extra)

    asks, ours = content.decisions(data, undecided)
    doc.add_heading("Delivery plan", 1)
    para("The client approves each stage before the next one starts.")
    bullets((["Confirm that the high priority issues have been dealt with."] if high else []) + (["Close the decisions listed below."] if asks else []) + [
             f"Agree the baseline from 12 months of bills. Track it as: {prof['measure'][0].lower() + prof['measure'][1:]}.",
             "Finalise the IO summary and the bill of materials, then confirm the price.",
             "Install during agreed shutdowns and check every signal against a reading on site.",
             "Launch the twin, train the team and name the person who acts on alerts.",
             "Compare each month with the baseline, corrected for weather, occupancy or output."], "List Number")
    if pr.get("access_limits"):
        para("Site limits that affect the plan:")
        bullets(pr["access_limits"])

    doc.add_heading("How the work is accepted", 1)
    table(["Activity", "Evidence"], [list(x) for x in content.acceptance({**data, "devices": everything}, controls)], [4, 13])

    if asks:
        doc.add_heading("Decisions to close", 1)
        para("The design and price can be released when these are settled.")
        rows = []
        for name, items in asks.items():
            rows += [[name if i == 0 else "\u200b", *x] for i, x in enumerate(items[:4])]
            if len(items) > 4:
                internal.append(f"{name}: {len(items) - 4} more question(s) for the client: " + "; ".join(x[0] for x in items[4:]))
        table(["Subject", "Decision", "Effect", "Owner"], rows, [3.2, 6.2, 5, 2.6])
    internal += [f"{g.get('item')}: {g.get('action') or 'no action recorded'} (owner: {g.get('owner') or 'not assigned'})" for g in ours]
    internal += plain_checks(warnings)
    if data["design"].get("assumptions"):
        doc.add_heading("Assumptions", 1)
        bullets(data["design"]["assumptions"])
    para("This document is based on a visual survey. A qualified engineer must check the design before anything is ordered or connected.")
    doc.save(a.output)
    if a.pdf:
        pdf_out.beside(a.output)
    beside = pathlib.Path(a.output).with_name(pathlib.Path(a.output).stem + "-internal.md")
    if internal:
        beside.write_text("# Internal checks, not for the client\n\n" + "\n".join(f"- {t}" for t in internal) + "\n", encoding="utf-8")
        print(f"Wrote {beside}: {plural(len(internal), 'point')} for your own team. Do not send it to the client.")
    elif beside.exists():
        beside.unlink()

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
