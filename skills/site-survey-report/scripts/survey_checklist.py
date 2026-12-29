#!/usr/bin/env python3
"""Build a printable Word checklist for a site visit.

Usage: python3 survey_checklist.py checklist.docx --site "Dairy" --systems electrical water [--name "Plant A"]
       python3 survey_checklist.py --list
"""
import argparse
import pathlib
import re
import sys

import house_style

REFS = pathlib.Path(__file__).resolve().parent.parent / "references"
SYSTEMS = {"electrical": "Electrical", "water": "Water", "hvac": "HVAC", "air_quality": "Air quality", "other": "Other utilities"}
ALWAYS = ("Before you go", "Safety rules for the visit", "Every site")
EXTRAS = (({"hospital"}, "Hospital and clinic extras"), ({"clinic"}, "Hospital and clinic extras"), ({"hospital"}, "Medical gas extras"),
          ({"dairy", "food", "cold"}, "Refrigeration and process plant extras"), ({"hotel"}, "Hotel extras"), ({"office"}, "Office extras"),
          *(({k}, "Landlord, tenant and common area extras") for k in ("estate", "tower", "business", "mall", "mixed", "office")),
          ({"estate"}, "Office tower and business park extras"), ({"tower"}, "Office tower and business park extras"), ({"business"}, "Office tower and business park extras"),
          ({"mall"}, "Mall extras"), ({"mixed"}, "Mixed-use extras"),
          *(({"airport"}, f"Airport {part} extras") for part in ("access and safety", "terminal and gate", "baggage", "airside and airfield", "cargo", "utility and boundary")))
WEAK = {"tower", "building", "park", "site", "complex", "commercial"}  # too general to choose a type alone


def sections(path):
    """{heading: [bullet or numbered text]}"""
    out, head = {}, None
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            head = line[3:].strip()
            out[head] = []
        elif head and re.match(r"(- |\d+\. )", line):
            out[head].append(re.sub(r"^(- |\d+\. )", "", line).strip())
    return out


def site_types():
    """{name: (look for, critical areas, watch out)} from both type files."""
    out = {}
    for name in ("industries.md", "buildings.md"):
        for line in (REFS / name).read_text(encoding="utf-8").splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if line.startswith("|") and len(cells) == 4 and cells[0] != "Type" and not set(cells[0]) <= {"-"}:
                out[cells[0]] = cells[1:]
    return out


def words(text):
    return {w[:-1] if w.endswith("s") and len(w) > 3 else w for w in re.findall(r"[a-z]+", text.lower())} - {"or", "and", "of", "the", "a"}


def match(wanted, types):
    """The named types that share a word with the request. An exact name wins."""
    for t in types:
        if t.lower() == wanted.lower():
            return [t]
    # The best overlap wins, so "IT park" finds the business park. "Tower" alone could be anything.
    shared = {t: words(wanted) & words(t) for t in types}
    most = max(len(s) for s in shared.values())
    return [t for t, s in shared.items() if (s - WEAK or len(s) > 1) and len(s) == most]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("output", nargs="?")
    ap.add_argument("--site", help="site type; repeat the option for a mixed site", action="append", default=[])
    ap.add_argument("--systems", nargs="+", choices=list(SYSTEMS), default=list(SYSTEMS))
    ap.add_argument("--name", default="", help="name of the site")
    ap.add_argument("--list", action="store_true", help="show the site types")
    ap.add_argument("--profile", help="company settings, for the logo and the header")
    a = ap.parse_args()
    types = site_types()
    if a.list:
        print("\n".join(types))
        return
    if not a.output or not a.site:
        ap.error("give an output .docx path and --site, or use --list")
    chosen, general = [], []
    for wanted in a.site:
        found = match(wanted, types)
        if len(found) > 1:
            ap.error(f"'{wanted}' fits several types: {'; '.join(found)}. Use one full name, or repeat --site for a mixed site.")
        (chosen if found else general).append(found[0] if found else wanted)
    try:
        from docx import Document
        from docx.shared import Cm, Pt
    except ImportError:
        sys.exit("python-docx is needed: pip install python-docx")

    base = sections(REFS / "survey-checklist.md")
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin = sec.right_margin = sec.top_margin = sec.bottom_margin = Cm(1.8)
    doc.styles["Normal"].font.name, doc.styles["Normal"].font.size = "Calibri", Pt(10)
    house_style.word(doc, house_style.load(a.output, a.profile, {"site": a.name}, "checklist"))

    def grid(rows, widths, head=None):
        t = doc.add_table(rows=0, cols=len(widths), style="Table Grid")
        t.autofit = False
        for r in ([head] if head else []) + rows:
            cells = t.add_row().cells
            for c, v, w in zip(cells, r, widths):
                c.width = Cm(w)
                c.text = v
                c.paragraphs[0].paragraph_format.space_after = Pt(3)
                if r is head:
                    c.paragraphs[0].runs[0].bold = True
        for col, w in zip(t.columns, widths):
            col.width = Cm(w)

    def block(title, items):
        doc.add_heading(title, 1)
        grid([["\u2610", re.sub(r"\s*\[S\d+\]", "", i), ""] for i in items], [0.9, 9, 7.5], ["", "Check", "Answer, reading or photo number"])

    doc.add_heading("Site survey checklist", 0)
    grid([["Site", a.name], ["Site type", ", ".join(chosen + general)], ["Date and surveyor", ""], ["Site contact and phone", ""]], [5, 12.4])
    for h in ALWAYS[:2]:
        block(h, base[h])
    for t in chosen:
        look, critical, watch = types[t]
        block(f"This type of site: {t}", [f"Watch out for: {watch}", f"Critical or controlled areas: {critical}", f"Equipment to look for: {look}"])
    for title in dict.fromkeys(title for t in chosen for keys, title in EXTRAS if words(t) & keys):
        block(title, base[title])
    if general:
        block("Questions for the site contact", sections(REFS / "industries.md")["Any other site"])
    block(ALWAYS[2], base[ALWAYS[2]])
    for s in SYSTEMS:
        if s in a.systems:
            block(SYSTEMS[s], base[SYSTEMS[s]])
    doc.add_heading("Asset and sensor log", 1)
    grid([[""] * 6 for _ in range(14)], [2.3, 3.6, 3.2, 3.3, 2.2, 2.8],
         ["Tag", "Asset or sensor", "Room and position", "Rating or signal", "Cable (m)", "Photo numbers"])
    doc.add_heading("Not seen or not confirmed", 1)
    grid([[""] * 3 for _ in range(6)], [6, 6.4, 5], ["Item", "Why", "Who can confirm"])
    doc.save(a.output)
    print(f"Wrote {a.output}: {', '.join(chosen) or 'no listed type'}" + (f"; general questions used for {', '.join(general)}" if general else ""))


if __name__ == "__main__":
    main()
