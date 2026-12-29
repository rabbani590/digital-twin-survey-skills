#!/usr/bin/env python3
"""List what changed between two revisions of a survey, and which documents it touches.

Usage: python3 compare_revisions.py OLD NEW [changes.docx] [--client]
OLD and NEW are survey files, or package folders made by the full-package skill. With folders, quantities are compared too.
       python3 compare_revisions.py survey.json --next survey-R02.json     copy a survey with the next revision number
"""
import argparse
import json
import pathlib
import re
import sys

import house_style
import survey_common as sc

NAMES = {"floors": "Floors", "zones": "Rooms", "assets": "Equipment", "panels": "Panels", "devices": "Sensors and meters", "points": "Signals",
         "findings": "Findings", "gaps": "Open points", "boundaries": "Energy and water boundaries", "network_nodes": "Network"}
KEY = {"floors": "id", "zones": "id", "boundaries": "id", "assets": "tag", "panels": "tag", "devices": "tag", "points": "tag", "network_nodes": "tag"}
REPORT, IO, BOM, PAGE, SOLUTION = "Survey report", "IO summary", "BOM", "3D page", "Solution document"
TOUCHES = {"floors": {REPORT, PAGE}, "zones": {REPORT, PAGE}, "assets": {REPORT, IO, BOM, PAGE, SOLUTION}, "panels": {REPORT, IO, BOM, PAGE, SOLUTION},
           "devices": {REPORT, IO, BOM, PAGE, SOLUTION}, "points": {REPORT, IO, BOM, PAGE, SOLUTION}, "findings": {REPORT, PAGE, SOLUTION},
           "gaps": {REPORT, BOM, PAGE, SOLUTION}, "boundaries": {REPORT}, "network_nodes": {SOLUTION}, "design": {REPORT, IO, BOM}, "project": {REPORT, IO, BOM, PAGE, SOLUTION}}
PRIVATE = {"notes", "make", "model", "assumed", "serial", "photo_values", "value_sources", "evidence_items"}  # left out of a list for the client
LABEL = {"spec": "specification", "breaker_a": "breaker (A)", "pipe_dn_mm": "pipe size (DN)", "length_m": "length (m)", "width_m": "width (m)", "height_m": "height (m)",
         "zone": "room", "monitor": "to be connected", "size_m": "size (m)", "fed_by": "supplied by", "airflow_m3h": "airflow (m³/h)", "photos": "photos", "serial": "serial number", "photo_values": "read from photos", "value_sources": "read from documents", "engineering": "figures for calculations", "evidence_items": "evidence"}


def survey_of(path):
    p = pathlib.Path(path)
    if p.is_dir():
        inner = p / "internal" / "survey-used.json"
        if not inner.exists():
            sys.exit(f"{p} is not a package folder: internal/survey-used.json is missing")
        return inner
    return p


def next_revision(now):
    """R01 to R02, 1 to 2, A to B. Nothing recorded counts as the first issue."""
    now = str(now or "").strip()
    m = re.search(r"\d+(?!.*\d)", now)
    if m:
        return now[:m.start()] + str(int(m[0]) + 1).zfill(len(m[0])) + now[m.end():]
    if re.fullmatch(r"(?:rev(?:ision)?\.? ?)?[A-Ya-y]", now, re.I):
        return now[:-1] + chr(ord(now[-1]) + 1)
    return "R02"


def show(v):
    if v in (None, "", [], {}):
        return "not recorded"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, float):
        return f"{v:g}"
    if isinstance(v, dict):
        return ", ".join(f"{k.replace('_', ' ')} {show(x)}" for k, x in v.items())
    if isinstance(v, list):
        return f"{len(v)} photo(s)" if v and isinstance(v[0], dict) and "file" in v[0] else ", ".join(show(x) for x in v)
    return str(v)


def differences(a, b, client):
    out = []
    for k in dict.fromkeys([*a, *b]):
        if a.get(k) in (None, "", []) and b.get(k) in (None, "", []) or a.get(k) == b.get(k) or client and k in PRIVATE:
            continue
        out.append((LABEL.get(k, k.replace("_", " ")), show(a.get(k)), show(b.get(k))))
    return out


def title_of(kind, row):
    if kind in KEY:
        name = row.get("name") or row.get("description")
        return f"{row[KEY[kind]]}{f' ({name})' if name else ''}"
    return str(row.get("item") or ", ".join(str(row[k]) for k in ("location", "observation") if row.get(k)))


def compare(old, new, client):
    """[(section, action, item, what changed, documents)]"""
    out = []
    for part in ("project", "design"):
        for name, a, b in differences(old[part], new[part], client):
            if name != "revision":
                out.append((part.capitalize(), "Changed", name.capitalize(), f"{a} \u2192 {b}", TOUCHES[part]))
    for kind, label in NAMES.items():
        def rows(data):
            return {(r[KEY[kind]] if kind in KEY else title_of(kind, r)): r for r in data.get(kind) or []}
        a, b = rows(old), rows(new)
        gone, came = [k for k in a if k not in b], [k for k in b if k not in a]
        renamed = {}
        for k in gone:  # the same thing with another tag
            same = [n for n in came if n not in renamed.values() and kind in ("assets", "panels", "devices")
                    and {x: v for x, v in a[k].items() if x != "tag"} == {x: v for x, v in b[n].items() if x != "tag"}]
            if len(same) == 1:
                renamed[k] = same[0]
        out += [(label, "Renamed", title_of(kind, a[k]), f"now {n}", TOUCHES[kind]) for k, n in renamed.items()]
        out += [(label, "Closed" if kind == "gaps" else "Removed", title_of(kind, a[k]), "", TOUCHES[kind]) for k in gone if k not in renamed]
        for k in came:
            if k not in renamed.values():
                extra = "; ".join(str(b[k][f]) for f in ("spec", "rating") if b[k].get(f))
                out.append((label, "Added", title_of(kind, b[k]), extra, TOUCHES[kind]))
        for k in a:
            if k in b:
                d = differences(a[k], b[k], client)
                if d:
                    out.append((label, "Changed", title_of(kind, b[k]), "; ".join(f"{n}: {x} \u2192 {y}" for n, x, y in d), TOUCHES[kind]))
    return out


def shorten(changes):
    """Many equal changes become one line with a tag range."""
    groups = {}
    for section, action, item, what, docs in changes:
        tag, _, name = item.partition(" (")
        plain = section in ("Equipment", "Panels", "Sensors and meters", "Signals") and action != "Renamed"
        key = (section, action, re.sub(r"[\s#-]*\d+\)$", ")", name) if plain else item, what)
        groups.setdefault(key, [[], docs])[0].append(tag if plain else "")
    for (section, action, name, what), (tags, docs) in groups.items():
        if tags[0]:
            item = sc.compress_tags(tags) + (f" ({name}" if name else "") + (f", {len(tags)} items" if len(tags) > 1 else "")
        else:
            item = name
        yield section, action, item, what, docs


def quantities(folder):
    path = pathlib.Path(folder) / "internal" / "supplier-price-request.xlsx"
    if not path.exists():
        return None
    from openpyxl import load_workbook
    out, head = {}, None
    for r in load_workbook(path, data_only=True).worksheets[0].iter_rows(values_only=True):
        low = [str(c or "").strip().lower() for c in r]
        if head is None:
            if "description" in low and any(c.startswith("qty") or c.startswith("quantity") for c in low):
                head = {"d": low.index("description"), "s": next(i for i, c in enumerate(low) if c.startswith("spec")),
                        "q": next(i for i, c in enumerate(low) if c.startswith(("qty", "quantity"))), "u": low.index("unit")}
            continue
        if r[head["d"]]:
            key = (str(r[head["d"]]), str(r[head["s"]] or ""))
            out[key] = (r[head["q"]], str(r[head["u"]] or ""))
    return out if head else None


def quantity_changes(old, new):
    a, b = quantities(old), quantities(new)
    if a is None or b is None:
        return []
    rows = []
    for k in dict.fromkeys([*a, *b]):
        x, y = a.get(k, (0, ""))[0], b.get(k, (0, ""))[0]
        if x != y:
            unit = (b.get(k) or a.get(k))[1]
            step = f"{y - x:+g}" if sc.is_num(x) and sc.is_num(y) else "check"
            rows.append([k[0], k[1], show(x) if x != 0 else "0", show(y) if y != 0 else "0", unit, step])
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("old")
    ap.add_argument("new", nargs="?")
    ap.add_argument("output", nargs="?", help="Word file with the list of changes")
    ap.add_argument("--client", action="store_true", help="leave out notes, makes and models")
    ap.add_argument("--next", metavar="FILE", help="copy OLD to FILE with the next revision number, ready to edit")
    ap.add_argument("--profile")
    a = ap.parse_args()
    old = sc.load(str(survey_of(a.old)))
    if a.next:
        target = pathlib.Path(a.next)
        if target.exists():
            ap.error(f"{target} already exists")
        raw = json.loads(survey_of(a.old).read_text(encoding="utf-8-sig"))
        now = raw["project"].get("revision")
        raw["project"]["revision"] = next_revision(now)
        target.write_text(json.dumps(raw, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"Wrote {target}: revision {now or 'not recorded'} \u2192 {raw['project']['revision']}")
        if target.resolve().parent != survey_of(a.old).resolve().parent and any(r.get("photos") for r in [x for k in ("zones", "assets", "devices", "findings") for x in raw.get(k) or []]):
            print("WARNING photo paths are relative to the survey. Keep the new file in the same folder")
        return
    if not a.new:
        ap.error("give two surveys or two package folders, or use --next")
    new = sc.load(str(survey_of(a.new)))
    changes = list(shorten(compare(old, new, a.client)))
    r1, r2 = (d["project"].get("revision") for d in (old, new))
    if changes and r1 == r2:
        print(f"WARNING both files are revision {r1 or '(not recorded)'}. Give the new one its own number", file=sys.stderr)
    both = all(pathlib.Path(p).is_dir() for p in (a.old, a.new))
    amounts = quantity_changes(a.old, a.new) if both else []
    if not changes and not amounts:
        print("No difference between the two files")
        return
    docs = [d for d in (REPORT, IO, BOM, PAGE, SOLUTION) if any(d in c[4] for c in changes)]
    print(f"{r1 or 'old'} \u2192 {r2 or 'new'}: {len(changes)} change(s). Issue again: {', '.join(docs) or 'BOM'}")
    for section, action, item, what, _ in changes:
        print(f"  {section}: {action.lower()} {item}{f': {what}' if what else ''}")
    for d, s, x, y, unit, step in amounts:
        print(f"  Quantity: {d}, {s}: {x} \u2192 {y} {unit} ({step})")
    if a.output:
        from docx import Document
        from docx.shared import Cm, Pt
        doc = Document()
        sec = doc.sections[0]
        sec.page_width, sec.page_height = Cm(21), Cm(29.7)
        sec.left_margin = sec.right_margin = Cm(2)
        doc.styles["Normal"].font.name, doc.styles["Normal"].font.size = "Calibri", Pt(10.5)
        house_style.word(doc, house_style.load(str(survey_of(a.new)), a.profile, new["project"], "changes"))

        def table(head, rows, widths):
            t = doc.add_table(rows=1, cols=len(head), style="Light Grid Accent 1")
            t.autofit = False
            for c, h in zip(t.rows[0].cells, head):
                c.text = h
            for r in rows:
                for c, v in zip(t.add_row().cells, r):
                    c.text = str(v or "")
            for row in t.rows:
                for c, w in zip(row.cells, widths):
                    c.width = Cm(w)
                    for p in c.paragraphs:
                        for run in p.runs:
                            run.font.size = Pt(9)
            doc.add_paragraph()
        doc.add_heading(f"Changes {r1 or 'before'} to {r2 or 'now'}", 0)
        doc.add_paragraph(str(new["project"].get("site") or new["project"].get("name") or ""))
        doc.add_paragraph(f"Documents issued again: {', '.join(docs) or BOM}. Older copies are no longer valid.")
        for section in dict.fromkeys(c[0] for c in changes):
            doc.add_heading(section, 1)
            table(["Change", "Item", "Details"], [c[1:4] for c in changes if c[0] == section], [2.4, 6, 8.6])
        if amounts:
            doc.add_heading("Quantities to buy", 1)
            table(["Item", "Specification", "Before", "Now", "Unit", "Difference"], amounts, [5, 5.4, 1.6, 1.6, 1.4, 2])
        doc.save(a.output)
        print(f"Wrote {a.output}")


if __name__ == "__main__":
    main()
