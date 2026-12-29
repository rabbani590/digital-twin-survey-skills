#!/usr/bin/env python3
"""Let a person confirm what was read from photos.

Usage: python3 photo_check.py work/photos.csv check.xlsx [--all]          make the check sheet
       python3 photo_check.py work/photos.csv --answers check.xlsx        put the answers back into photos.csv
The sheet lists each value that is not certain, with its photo. The person answers correct, wrong or cannot read.
"""
import argparse
import io
import pathlib
import sys

try:
    from openpyxl import Workbook, load_workbook
    from openpyxl.drawing.image import Image as Picture
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation
    from PIL import Image
except ImportError:
    sys.exit("openpyxl and pillow are needed: pip install openpyxl pillow")

import photo_common as pc

HEAD = ("Photo", "Tag", "Item", "Value", "Read as", "Confidence", "Why check", "Your answer", "Right value", "Row", "File")
NOTHING = "(not readable)"
ANSWERS = {"correct": "correct", "yes": "correct", "ok": "correct", "wrong": "wrong", "no": "wrong", "cannot read": "cannot read", "can't read": "cannot read"}


def to_check(rows, every=False):
    """[(row number, field, value or '', level, reasons)], the most doubtful first within each photo."""
    copies, _ = pc.resolve(rows)
    out = []
    for i, r in enumerate(rows):
        if i in copies or r.get("shows", "").lower() in ("", "skip"):
            continue
        blank = pc.parts(r.get("unclear"))
        found = []
        for f in pc.FIELDS:
            if r.get(f):
                level, why = pc.judge(r, f)
                if every or level != "high":
                    found.append((i, f, r[f], level, why))
            elif f in blank and not any(o.get("tag") == r.get("tag") != "" and o.get(f) and pc.judge(o, f)[0] != "low" for o in rows):  # another photo may show it
                found.append((i, f, "", "", [blank[f] or "not readable on the photo"]))
        out += sorted(found, key=lambda x: pc.LEVELS.index(x[3]) if x[3] else -1)
    return out


def make(source, rows, target, every):
    items = to_check(rows, every)
    wb = Workbook()
    ws = wb.active
    ws.title = "To check"
    ws.append(["Compare each value with the photo or the plate on site. Choose an answer in column H. When it is wrong, write the right value in column I."])
    ws.append(HEAD)
    seen = set()
    for i, field, value, level, why in items:
        r = rows[i]
        ws.append([None, r.get("tag") or "(no tag)", r.get("name") or r.get("type"), field, value or NOTHING, level or "none", "; ".join(why), None, None, str(i + 2), r["file"]])
        n = ws.max_row
        for c in ws[n]:
            if c.value is not None:
                c.data_type = "s"
            c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.cell(n, 9).number_format = "@"  # so that Excel does not turn 12-5 into a date
        ws.cell(n, 6).fill = PatternFill("solid", fgColor={"high": "D9EAD3", "medium": "FFF2CC"}.get(level, "F4CCCC"))
        if i in seen:
            ws.cell(n, 1, "same photo as above")
            continue
        seen.add(i)
        if pc.yes(r.get("private")):
            ws.cell(n, 1, "Private photo, not shown here")
            continue
        try:
            with Image.open(source.parent / r["file"]) as img:
                img = img.convert("RGB")
                img.thumbnail((640, 640))
                data = io.BytesIO()
                img.save(data, "JPEG", quality=80)
        except OSError:
            ws.cell(n, 1, "Photo file not found")
            continue
        pic = Picture(data)
        scale = 260 / max(pic.width, pic.height)
        pic.width, pic.height = int(pic.width * scale), int(pic.height * scale)
        ws.add_image(pic, f"A{n}")
        ws.row_dimensions[n].height = pic.height * 0.75 + 6
    for c, w in zip("ABCDEFGHIJK", (38, 14, 24, 11, 26, 12, 44, 15, 24, 6, 30)):
        ws.column_dimensions[c].width = w
    ws["A1"].font = Font(bold=True)
    for c in ws[2]:
        c.font = Font(bold=True)
    ws.freeze_panes = "A3"
    if items:
        pick = DataValidation(type="list", formula1='"correct,wrong,cannot read"', allow_blank=True)
        ws.add_data_validation(pick)
        pick.add(f"H3:H{ws.max_row}")
    wb.save(target)
    n = {lv: sum(x[3] == lv for x in items) for lv in ("low", "medium", "high", "")}
    print(f"Wrote {target}: {len(items)} value(s) to check: {n['low']} low, {n['medium']} medium, {n['']} not readable" + (f", {n['high']} high" if every else ""))


def answers(source, rows, sheet):
    ws = load_workbook(sheet, data_only=True)["To check"]
    done, notes = 0, []
    for line in ws.iter_rows(min_row=3, values_only=True):
        line = [*line, *[None] * 11][:11]
        field, was, answer, right, row, file = line[3], line[4], line[7], line[8], line[9], line[10]
        if answer in (None, "") and right in (None, "") or not field:
            continue
        where = f"{file}, {field}"
        said = ANSWERS.get(str(answer or "").strip().lower())
        if answer in (None, "") and right not in (None, ""):
            said = "wrong"  # a right value was written without choosing an answer
        if not said:
            notes.append(f"{where}: the answer '{answer}' was not understood. Use correct, wrong or cannot read")
            continue
        if right not in (None, "") and not isinstance(right, (str, int, float)) or isinstance(right, bool):
            notes.append(f"{where}: Excel turned the right value into a date. Write it again as text")
            continue
        right = f"{right:g}" if isinstance(right, float) else str(right if right is not None else "").strip()
        i = int(row) - 2 if str(row).isdigit() else -1
        was = "" if was == NOTHING else str(was or "")
        if field not in pc.FIELDS or not 0 <= i < len(rows) or rows[i].get("file") != file or rows[i].get(field, "") != was:
            notes.append(f"{where}: the photo list has changed since this sheet was made. Make a new sheet")
            continue
        r = rows[i]
        if said == "correct" and right and right != was:
            notes.append(f"{where}: marked correct, but another value is written too. Nothing was changed")
            continue
        if said == "correct" and not was:
            notes.append(f"{where}: marked correct, but there is no value")
            continue
        unclear, checked = pc.parts(r.get("unclear")), pc.parts(r.get("checked"))
        if said == "correct" or said == "wrong" and right:
            r[field] = was if said == "correct" else right
            unclear.pop(field, None)
            checked[field] = "" if said == "correct" else f"was read as {was or 'not readable'}"
        else:
            r[field] = ""
            unclear[field] = "not readable" if said == "cannot read" else "was read wrongly, and the right value is not known"
            checked.pop(field, None)
        r["unclear"], r["checked"] = pc.join(unclear), pc.join(checked)
        done += 1
    if done:
        pc.write(source, rows)
    print(f"{done} answer(s) put into {source.name}. Run photos_to_survey.py again")
    for n in notes:
        print(f"NOTE    {n}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("photos")
    ap.add_argument("output", nargs="?")
    ap.add_argument("--all", action="store_true", help="also list the values that were read with high confidence")
    ap.add_argument("--answers", help="a filled check sheet")
    a = ap.parse_args()
    if bool(a.output) == bool(a.answers):
        ap.error("give a file name for the check sheet, or --answers with a filled one")
    source = pathlib.Path(a.photos).resolve()
    rows = pc.read(source)
    if a.answers:
        answers(source, rows, a.answers)
    else:
        make(source, rows, a.output, a.all)


if __name__ == "__main__":
    main()
