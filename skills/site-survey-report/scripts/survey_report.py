#!/usr/bin/env python3
"""Check survey.json, or build a Word site survey report from it.

Usage: python3 survey_report.py survey.json --check
       python3 survey_report.py survey.json report.docx
"""
import argparse
import sys

import survey_common as sc

NAMES = {"electrical": "Electrical", "water": "Water", "hvac": "HVAC", "air_quality": "Air quality", "other": "Other"}
ORDER = {"high": 0, "medium": 1, "low": 2}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("survey")
    ap.add_argument("output", nargs="?")
    ap.add_argument("--check", action="store_true", help="only check the survey file")
    a = ap.parse_args()
    data = sc.load(a.survey)
    warnings = sc.report_checks(data)
    if a.check:
        print(f"No errors, {len(warnings)} warning(s)")
        return
    if not a.output:
        ap.error("give an output .docx path, or use --check")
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
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = "Calibri", Pt(10.5)
    for n in ("Title", "Heading 1", "Heading 2"):
        doc.styles[n].font.color.rgb = RGBColor(0x1F, 0x3A, 0x4D)

    def table(headers, rows, widths):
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
        for row in t.rows:
            for c, w in zip(row.cells, widths):
                c.width = Cm(w)
                for p in c.paragraphs:
                    p.paragraph_format.space_after = Pt(2)
                    for run in p.runs:
                        run.font.size = Pt(9)
        doc.add_paragraph()

    pr = data["project"]
    zones, floors = sc.index(data["zones"], "id"), sc.index(data["floors"], "id")

    def place(item):
        z = zones.get(item.get("zone"))
        return f"{z.get('name', z['id'])}, {floors[z['floor']].get('name', z['floor'])}" if z else None

    doc.add_heading(pr.get("name") or "Site survey report", 0)
    if pr.get("example"):
        doc.add_paragraph("Made-up example data. Not a real site.")
    table(["Item", "Detail"], [["Client", pr.get("client")], ["Site", pr.get("site")],
                               ["Site type", ", ".join(x for x in (str(pr.get("site_type") or "").replace("_", " ").capitalize(),
                                                              str(pr.get("site_subtype") or "")) if x)],
                               ["Survey date", pr.get("survey_date")], ["Surveyor", pr.get("surveyor")]], [4, 13])

    findings = sorted(data["findings"], key=lambda f: ORDER.get(f.get("priority"), 3))
    doc.add_heading("Summary", 1)
    if pr.get("summary"):
        doc.add_paragraph(pr["summary"])
    high = [f for f in findings if f.get("priority") == "high"]
    counts = f"The survey recorded {len(data['assets'])} assets, {len(findings)} findings ({len(high)} high priority) and {len(data['gaps'])} open gaps."
    doc.add_paragraph(counts)
    for f in high:
        doc.add_paragraph(f"{f.get('location') or 'Location not recorded'}: {f.get('recommendation') or f.get('observation')}", style="List Bullet")

    doc.add_heading("Scope and limits", 1)
    doc.add_paragraph(pr.get("scope") or "The scope was not recorded.")
    for t in pr.get("access_limits") or []:
        doc.add_paragraph(f"Access limit: {t}", style="List Bullet")
    for t in data["design"].get("assumptions") or []:
        doc.add_paragraph(str(t), style="List Bullet")

    doc.add_heading("Areas surveyed", 1)
    table(["Area", "Floor", "Size (m)"],
          [[z.get("name", z["id"]), floors[z["floor"]].get("name", z["floor"]),
            f"{z['length_m']:g} x {z['width_m']:g}" if sc.is_num(z.get("length_m")) and sc.is_num(z.get("width_m")) else None]
           for z in data["zones"]], [7, 6, 4])

    doc.add_heading("Systems", 1)
    for system in sc.SYSTEMS:
        assets = [x for x in data["assets"] if (x.get("system") or "other") == system]
        devices = [x for x in data["devices"] if (x.get("system") or "other") == system]
        if not assets and not devices:
            continue
        doc.add_heading(NAMES[system], 2)
        if assets:
            table(["Tag", "Asset", "Location", "Rating", "Condition", "Notes"],
                  [[x["tag"], x.get("name"), place(x), x.get("rating"), x.get("condition"), x.get("notes") or "-"] for x in assets],
                  [2.2, 3.6, 3.6, 2.4, 2, 3.2])
        if devices:
            doc.add_paragraph("Monitoring and control devices")
            table(["Tag", "Device", "Specification", "Location", "Status"],
                  [[x["tag"], x.get("description"), x.get("spec"), place(x), x.get("status")] for x in devices],
                  [2.2, 4, 5, 3.8, 2])

    doc.add_heading("Findings and recommendations", 1)
    if findings:
        table(["Priority", "Location", "Observation", "Evidence", "Recommendation"],
              [[(f.get("priority") or "").capitalize(), f.get("location"), f.get("observation"), f.get("evidence"), f.get("recommendation")]
               for f in findings], [1.9, 3.1, 3.8, 3.6, 4.6])
    else:
        doc.add_paragraph("No findings were recorded.")

    c = sc.panel_counts(data)
    if data["points"]:
        doc.add_heading("Signals by panel", 1)
        table(["Panel", *sc.SIGNALS], [[p, *(str(v[s]) for s in sc.SIGNALS)] for p, v in c.items()], [5, 2.4, 2.4, 2.4, 2.4, 2.4])

    doc.add_heading("Open items", 1)
    rows = [[g.get("item"), g.get("why_it_matters"), g.get("action"), g.get("owner")] for g in data["gaps"]]
    if rows:
        table(["Gap", "Why it matters", "Action", "Owner"], rows, [4.4, 5, 5, 2.6])
    if warnings:
        doc.add_paragraph("Survey data still to complete:")
        for w in warnings:
            doc.add_paragraph(w[0].upper() + w[1:], style="List Bullet")
    if not rows and not warnings:
        doc.add_paragraph("There are no open items.")
    doc.save(a.output)
    print(f"Wrote {a.output}: {len(data['assets'])} assets, {len(findings)} findings, {len(data['gaps'])} gaps, {len(warnings)} warning(s)")


if __name__ == "__main__":
    main()
