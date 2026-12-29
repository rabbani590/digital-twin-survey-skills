"""The hours log: its sheets, its lists, and how a row is read. No hours come from here."""
import datetime
import pathlib
import re
import sys

from xlsx_common import INPUT, Workbook, get_column_letter, page, put, table

DOCUMENT, TASK, SITE = "Document", "Task", "Site work"
KINDS = (DOCUMENT, TASK, SITE)
NEW, REWORK, WAITING = "New work", "Rework", "Waiting"
TYPES = (NEW, REWORK, WAITING)
REASONS = ("Client change", "Own correction", "Site condition", "Other")
FROM_BOM = "BOM man-hours"
BASES = ("Own estimate", "Quotation", FROM_BOM, "Assumption")
RECORDED, ESTIMATE = "Recorded", "Estimate"
SHEETS = {
    "Planned": (("Project", 28), ("Kind", 12), ("Work item", 42), ("Unit", 18), ("Quantity", 10), ("Planned hours", 12), ("Basis", 16), ("Source", 34), ("Finished", 10)),
    "Recorded": (("Project", 28), ("Work item", 42), ("Hours", 10), ("Type", 12), ("Revision", 10), ("Reason", 18), ("Month", 11)),
    "Baseline": (("Project", 28), ("Work item", 42), ("Unit", 18), ("Quantity", 10), ("Hours", 10), ("Basis", 12), ("Source", 40)),
}
LISTS = {("Planned", "Kind"): KINDS, ("Planned", "Basis"): BASES, ("Planned", "Finished"): ("Yes", "No"),
         ("Recorded", "Type"): TYPES, ("Recorded", "Reason"): REASONS, ("Baseline", "Basis"): (RECORDED, ESTIMATE)}
HELP = ("Use this file for hours that your team recorded. Do not fill it with typical or guessed hours.",
        "Planned: one line for each document or task. Give the hours, where they come from, and Yes under Finished when the work is done.",
        "Recorded: total hours of the team for a work item. One line for a month is enough. Use the same project and work item names as in Planned.",
        "Type: New work, Rework (done again after it was finished) or Waiting (no access, no answer). Give rework its revision and reason.",
        "Baseline: hours of finished jobs from before you changed the way of working. Only the basis 'Recorded', with a source, is compared.",
        "Do not write names of people. The log measures the work, not the person. A report never shows who did it.",
        "This file is for your own team. Do not send it to a client.")
# name, other names, unit, start of the file name in a package
DOCUMENTS = (
    ("Site survey report", r"survey report|site report", "equipment item", "client/1-"),
    ("IO summary", r"i/?o (summary|list|schedule)|point (list|schedule)", "signal", "client/2-"),
    ("BOM and BOQ", r"bom|boq|bill of (materials?|quantit(y|ies))", "new device or panel", "internal/bom-full"),
    ("3D page", r"3d (page|view|model)|3d digital twin( page)?", "equipment item", "client/4-"),
    ("Solution document", r"solution (document|doc)|proposal", "document", "client/5-"),
    ("System architecture", r"(system |network )?architecture( drawings?| diagrams?)?", "device", "client/6-"),
    ("Technical specification", r"(technical )?spec(ification)?s?", "new device or panel", "client/7-"),
    ("Implementation plan", r"(implementation|project|work) plan", "document", "client/8-"),
    ("Engineering calculations", r"(engineering )?calculations?", "document", "internal/engineering-calculations"),
    ("Engineering design documents", r"ded|fds|(detailed )?(engineering )?design( documents?)?", "signal", "internal/design/"),
)
VISIT = ("Site visit", r"(site )?(visit|survey)", "equipment item")
PERSON = re.compile(r"\b(name|employee|emp|staff|person|worker|engineer|technician|user|resource|member|e-?mail|who|done by|prepared by|surveyor)\b", re.I)


def squeeze(v):
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()


def key(v):
    return squeeze(v).casefold()


def item_name(text):
    """The usual name of a document, or the text itself."""
    text = squeeze(text)
    for name, other, *_ in (*DOCUMENTS, VISIT):
        if key(text) == key(name) or re.fullmatch(other, text, re.I):
            return name
    return text


def hours_of(v):
    """Hours as a number, or None when the cell cannot be read safely. 1:30 is one and a half hours."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, datetime.timedelta):
        return v.total_seconds() / 3600
    if isinstance(v, datetime.time):
        return v.hour + v.minute / 60 + v.second / 3600
    text = squeeze(v).lower()
    m = re.fullmatch(r"(\d+):([0-5]\d)(?::[0-5]\d)?", text)
    if m:
        return int(m[1]) + int(m[2]) / 60
    m = re.fullmatch(r"(-?\d+(?:[.,]\d{1,2})?)\s*(?:h|hrs?|hours?)?", text)  # 1,500 may be 1.5 or 1500, so it is refused
    return float(m[1].replace(",", ".")) if m else None


def month_of(v):
    """YYYY-MM, '' when empty, or None when it cannot be read. 03/04/2026 is refused: the order of day and month is not known."""
    if isinstance(v, (datetime.datetime, datetime.date)):
        return f"{v:%Y-%m}"
    text = squeeze(v)
    if not text:
        return ""
    m = re.fullmatch(r"(\d{4})-(\d{1,2})(?:-\d{1,2}(?:[ T].*)?)?", text)
    if m and 1 <= int(m[2]) <= 12:
        return f"{m[1]}-{int(m[2]):02}"
    m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", text)
    if m:
        a, b = int(m[1]), int(m[2])
        if a > 12 >= b >= 1 and a <= 31 or a == b and 1 <= b <= 12:
            return f"{m[3]}-{b:02}"
        if b > 12 >= a >= 1 and b <= 31:
            return f"{m[3]}-{a:02}"
        return None
    for f in ("%b %Y", "%B %Y", "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%d-%b-%y"):
        try:
            return f"{datetime.datetime.strptime(text, f):%Y-%m}"
        except ValueError:
            pass
    return None


def new_log():
    from openpyxl.worksheet.datavalidation import DataValidation
    wb = Workbook()
    ws = wb.active
    ws.title = "Read me"
    put(ws, 1, 1, "Hours log", bold=True)
    for i, text in enumerate(HELP, 3):
        put(ws, i, 1, text)
    ws.column_dimensions["A"].width = 110
    page(ws)
    for name, cols in SHEETS.items():
        ws = wb.create_sheet(name)
        table(ws, 1, [c for c, _ in cols], [], [w for _, w in cols])
        ws.freeze_panes = "A2"
        for i, (c, _) in enumerate(cols, 1):
            if (name, c) in LISTS:
                dv = DataValidation(type="list", formula1='"' + ",".join(LISTS[name, c]) + '"', allow_blank=True)
                dv.add(f"{get_column_letter(i)}2:{get_column_letter(i)}2000")
                ws.add_data_validation(dv)
        page(ws)
    return wb


def columns(ws, name, path):
    """{column name: number}. The order of the columns does not matter."""
    head = {}
    for c in ws[1]:
        if squeeze(c.value):
            head.setdefault(key(c.value), c.column)
    lacking = [c for c, _ in SHEETS[name] if key(c) not in head]
    if lacking:
        sys.exit(f"{path}: the sheet '{name}' has no column {', '.join(lacking)}")
    known = {key(c) for c, _ in SHEETS[name]}
    return {c: head[key(c)] for c, _ in SHEETS[name]}, [squeeze(c.value) for c in ws[1] if squeeze(c.value) and key(c.value) not in known]


def open_book(path, **kw):
    from openpyxl import load_workbook
    if not pathlib.Path(path).exists():
        sys.exit(f"{path} does not exist")
    try:
        wb = load_workbook(path, **kw)
    except Exception as e:
        sys.exit(f"Cannot read {path}: {e}")
    return wb


def add_row(ws, cols, row, values, fill=()):
    for name, col in cols.items():
        put(ws, row, col, values.get(name), fill=INPUT if name in fill else None)


def free_row(ws):
    """The row after the last one that holds something."""
    last = 1
    for r in ws.iter_rows(min_row=2):
        if any(squeeze(c.value) for c in r):
            last = r[0].row
    return last + 1


def read_log(path):
    """{'Planned': [...], 'Recorded': [...], 'Baseline': [...]}, and what must be corrected. A row that cannot be read is left out and named."""
    wb, raw = open_book(path, data_only=True), open_book(path)
    out, notes, name_of = {}, [], pathlib.Path(path).name
    for name in SHEETS:
        if name not in wb.sheetnames:
            sys.exit(f"{path}: the sheet '{name}' is missing. Make a log with hours_log.py")
        ws, rows = wb[name], []
        cols, extra = columns(ws, name, path)
        people = [c for c in extra if PERSON.search(c)]
        if people:
            notes.append(f"{name_of}, {name}: the column {', '.join(people)} may name people. It is not used. Take it out of the log")
        for i in range(2, ws.max_row + 1):
            v = {c: ws.cell(i, n).value for c, n in cols.items()}
            at = f"{name_of}, {name} row {i}"
            waits = [c for c, n in cols.items() if v[c] is None and str(raw[name].cell(i, n).value or "").startswith("=")]
            if waits:
                notes.append(f"{at}: the formula under {', '.join(waits)} has no stored result. Open and save the file in Excel")
            if not any(squeeze(x) for x in v.values()):
                continue
            row = {"at": at, "project": squeeze(v["Project"]), "item": item_name(v["Work item"])}
            if not row["project"] or not row["item"]:
                notes.append(f"{at}: not counted, because the project or the work item is missing")
                continue

            def number(column):
                if not squeeze(v[column]):
                    return None
                n = hours_of(v[column])
                if n is None or n <= 0:
                    notes.append(f"{at}: '{v[column]}' under {column} is not a number above zero, so it is not counted")
                    return None
                return n

            def choice(column, allowed):
                found = next((a for a in allowed if key(a) == key(v[column])), None)
                if squeeze(v[column]) and not found:
                    notes.append(f"{at}: '{v[column]}' under {column} is not one of {', '.join(allowed)}")
                return found
            if name == "Planned":
                row.update(kind=choice("Kind", KINDS), unit=squeeze(v["Unit"]), quantity=number("Quantity"), planned=number("Planned hours"),
                           basis=choice("Basis", BASES), source=squeeze(v["Source"]), finished=choice("Finished", ("Yes", "No")) == "Yes")
                if row["planned"] is not None and not row["basis"]:
                    notes.append(f"{at}: the planned hours have no basis")
                elif row["planned"] is not None and row["basis"] == "Assumption" and not row["source"]:
                    notes.append(f"{at}: the assumed hours have no reason under Source")
            elif name == "Recorded":
                hours = number("Hours")
                if hours is None:
                    if not squeeze(v["Hours"]):
                        notes.append(f"{at}: not counted, because it has no hours")
                    continue
                month = month_of(v["Month"])
                if month is None:
                    notes.append(f"{at}: the month '{v['Month']}' cannot be read. Write it as 2026-04. The hours are counted")
                row.update(hours=hours, type=choice("Type", TYPES), revision=squeeze(v["Revision"]), reason=choice("Reason", REASONS), month=month or "")
            else:
                row.update(unit=squeeze(v["Unit"]), quantity=number("Quantity"), hours=number("Hours"), basis=choice("Basis", (RECORDED, ESTIMATE)), source=squeeze(v["Source"]))
            rows.append(row)
        out[name] = rows
    return out, notes
