"""The test record: an Excel workbook that the team fills in on site. Written, read back and judged here.

Rule: nothing counts as passed because it is missing. An entry without a name, a date or a needed value is 'incomplete'.
"""
import datetime as dt
import re
import sys

from openpyxl import load_workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

import house_style
import survey_common as sc
import test_list as tl
from xlsx_common import INPUT, Font, Formula, Workbook, page, put, save, table

HEAD = 4  # header row of every sheet except the first
FIXED = ["Test no.", "Item", "Where", "What is tested", "How", "Accept when"]
VALUES = ["Reference value", "System value", "Difference", "Accepted difference", "In limits"]
ENTRY = ["Result", "Measured or seen", "Tested by", "Date", "Instrument", "Remarks", "Earlier results"]
RESULTS = ("Pass", "Fail", "N/A")
BUILT = ["Tag", "Description", "Planned status", "Planned place", "Planned make and model", "Planned panel", "Planned cable, m", "Installed", "Make", "Model", "Serial number", "Room id", "x, m", "y, m",
         "Height z, m", "Panel", "Cable type", "Cable, m", "Address", "Recorded by", "Date", "Remarks"]
BUILT_ENTRY = BUILT[7:]
FREE = {"Instruments": (["No.", "Instrument", "Make and model", "Serial number", "Calibrated on", "Valid until", "Certificate"], "I", 12, "One row for each test instrument. Use its number in the test sheets."),
        "Deviations": (["No.", "Tag or test no.", "Planned or required", "What was done", "Reason", "Effect", "Decided by", "Date", "Status"], "D", 40, "Every difference from the approved design. Status: Open, Accepted or Rejected."),
        "Punch List": (["No.", "Tag or test no.", "What is open", "Blocks use", "Owner", "Due", "Closed on", "Status"], "P", 60, "Every defect or unfinished point. Status: Open or Closed.")}
DETAILS = ("Client representative", "Contractor", "Commissioning engineer", "FAT place", "FAT date", "FAT witnesses", "Site tests from", "Site tests to", "Site test witnesses", "Controller software version",
           "Platform software version", "Handover date", "Warranty from", "Warranty until", "Service contact", "Where the backups are kept")
GIVEN = ["Kind", "What is handed over", "Given", "Number or reference", "Received by", "Date", "Remarks"]


def columns(sheet):
    return FIXED + (VALUES if sheet == "Signals" else []) + ENTRY + ["Depends on"]


def choice(ws, column, first, last, options):
    v = DataValidation(type="list", formula1=f'"{",".join(options)}"', allow_blank=True)
    v.error = f"Choose {', '.join(options)}, or leave the cell empty"
    v.showErrorMessage = True
    ws.add_data_validation(v)
    v.add(f"{column}{first}:{column}{last}")


def write(survey, path, scope, profile=None, old=None):
    """Make the workbook. 'old' is a filled record whose entries are carried over. Returns what happened to them."""
    data, tests, wb, told = scope.data, tl.all_tests(scope), Workbook(), []
    look = house_style.load(survey, profile, data["project"], "record")
    start = wb.active
    start.title = "Start Here"
    moved = {"kept": 0, "again": [], "gone": []}
    red, green = PatternFill("solid", bgColor="F8D0CC"), PatternFill("solid", bgColor="D5EBD3")
    for sheet, _, title in tl.SHEETS:
        ws, cols = wb.create_sheet(sheet), columns(sheet)
        put(ws, 1, 1, title, bold=True, wrap=False)
        put(ws, 2, 1, "Fill only the yellow cells. Leave a cell empty when the test was not done. Dates as 2026-03-31.", wrap=False)
        before = {r["Test no."]: r for r in (old or {}).get(sheet, [])}
        at = {c: get_column_letter(i) for i, c in enumerate(cols, 1)}
        rows = []
        for n, r in enumerate(tests[sheet], HEAD + 1):
            line = dict(zip(FIXED, (r["no"], r["item"], r["where"], r["what"], r["how"], r["accept"])))
            line["Depends on"] = r["depends"]
            was = before.pop(r["no"], None)
            if was and filled(was):
                if was["Depends on"] == r["depends"]:
                    line.update({k: was[k] for k in ENTRY + ["Reference value", "System value", "Accepted difference"] if k in was})
                    moved["kept"] += 1
                else:
                    moved["again"].append(r["no"])
                    line["Earlier results"] = "; ".join(x for x in (str(was["Earlier results"] or ""), f"{was['Result'] or 'Entry'} on {show(was['Date']) or 'no date'}, when it was: {was['Depends on']}") if x)
            if r.get("numeric"):
                a, b, d, lim = (f"{at[c]}{n}" for c in ("Reference value", "System value", "Difference", "Accepted difference"))
                line["Difference"] = Formula(f'=IF(OR({a}="",{b}=""),"",ABS({b}-{a}))')
                line["In limits"] = Formula(f'=IF(OR({d}="",{lim}=""),"",IF(ROUND({d},9)<={lim},"Yes","No"))')
            rows.append([line.get(c, "") if line.get(c) is not None else "" for c in cols])
        moved["gone"] += [(sheet, r) for r in before.values() if filled(r)]
        wide = {"Test no.": 24, "Item": 16, "Where": 20, "What is tested": 30, "How": 44, "Accept when": 40, "Measured or seen": 20, "Remarks": 26, "Earlier results": 24, "Depends on": 24, "Tested by": 14, "Date": 12, "Instrument": 11}
        end = table(ws, HEAD, cols, rows, [wide.get(c, 11) for c in cols]) - 1
        for n, r in enumerate(tests[sheet], HEAD + 1):
            for c in ENTRY[:-1] + (["Reference value", "System value", "Accepted difference"] if r.get("numeric") else []):
                ws[f"{at[c]}{n}"].fill = INPUT
        if rows:
            choice(ws, at["Result"], HEAD + 1, end, RESULTS)
            span = f"{at['Result']}{HEAD + 1}:{at['Result']}{end}"
            ws.conditional_formatting.add(span, CellIsRule(operator="equal", formula=['"Fail"'], fill=red))
            ws.conditional_formatting.add(span, CellIsRule(operator="equal", formula=['"Pass"'], fill=green))
            ws.auto_filter.ref = f"A{HEAD}:{get_column_letter(len(cols))}{end}"
        ws.freeze_panes, ws.print_title_rows = f"C{HEAD + 1}", f"{HEAD}:{HEAD}"
        page(ws)

    ws = wb.create_sheet("As-Built")
    put(ws, 1, 1, "What was really installed", bold=True, wrap=False)
    put(ws, 2, 1, "Fill the yellow cells on site, from the nameplate and by measuring. Leave empty what nobody has seen. Never copy the planned value without looking.", wrap=False)
    before, rows = {r["Tag"]: r for r in (old or {}).get("As-Built", [])}, []
    for b in tl.built_items(scope):
        was = before.pop(b["tag"], {})
        rows.append([b["tag"], b["name"], b["status"].capitalize(), b["where"], " ".join(x for x in (b["make"], b["model"]) if x), b["panel"], b["cable_m"] if b["cable_m"] is not None else ""] + [was.get(c) if was.get(c) is not None else "" for c in BUILT_ENTRY])
    moved["gone"] += [("As-Built", r) for r in before.values() if any(r[c] not in (None, "") for c in BUILT_ENTRY)]
    end = table(ws, HEAD, BUILT, rows, [15, 28, 11, 24, 20, 12, 10, 10, 14, 16, 18, 13, 8, 8, 9, 12, 24, 9, 12, 14, 12, 26]) - 1
    for r in range(HEAD + 1, end + 1):
        for c in range(8, len(BUILT) + 1):
            ws.cell(r, c).fill = INPUT
    if rows:
        choice(ws, "H", HEAD + 1, end, ("Yes", "No"))
        ws.auto_filter.ref = f"A{HEAD}:{get_column_letter(len(BUILT))}{end}"
    ws.freeze_panes, ws.print_title_rows = f"B{HEAD + 1}", f"{HEAD}:{HEAD}"
    page(ws)

    for name, (cols, letter, count, hint) in FREE.items():
        ws = wb.create_sheet(name)
        put(ws, 1, 1, name, bold=True, wrap=False)
        put(ws, 2, 1, hint, wrap=False)
        have = (old or {}).get(name, [])
        rows = [[r[c] if r[c] is not None else "" for c in cols] for r in have]
        used = {str(r[0]) for r in rows}
        fresh = (f"{letter}{i:02}" for i in range(1, 9999))
        while len(rows) < max(count, len(have) + 10):
            no = next(fresh)
            if no not in used:
                rows.append([no] + [""] * (len(cols) - 1))
        end = table(ws, HEAD, cols, rows, [8, 22, 34, 30, 26, 22, 16, 14, 12]) - 1
        for r in range(HEAD + 1, end + 1):
            for c in range(2, len(cols) + 1):
                ws.cell(r, c).fill = INPUT
        if "Status" in cols:
            choice(ws, get_column_letter(cols.index("Status") + 1), HEAD + 1, end, ("Open", "Accepted", "Rejected") if name == "Deviations" else ("Open", "Closed"))
        if "Blocks use" in cols:
            choice(ws, get_column_letter(cols.index("Blocks use") + 1), HEAD + 1, end, ("Yes", "No"))
        ws.freeze_panes = f"B{HEAD + 1}"
        page(ws)

    ws = wb.create_sheet("Handover")
    put(ws, 1, 1, "Handover list", bold=True, wrap=False)
    put(ws, 2, 1, "Write Yes only when the client has received it. For training, write the names in Received by.", wrap=False)
    was = {(r[GIVEN[0]], r[GIVEN[1]]): r for r in (old or {}).get("Handover", [])}
    items = list(tl.HANDOVER) + [k for k in was if k not in tl.HANDOVER]
    end = table(ws, HEAD, GIVEN, [[*k] + [was.get(k, {}).get(c) or "" for c in GIVEN[2:]] for k in items], [14, 50, 10, 24, 28, 12, 34]) - 1
    for r in range(HEAD + 1, end + 1):
        for c in range(3, len(GIVEN) + 1):
            ws.cell(r, c).fill = INPUT
    choice(ws, "C", HEAD + 1, end, ("Yes", "No", "N/A"))
    page(ws)
    ws = wb.create_sheet("Details")
    put(ws, 1, 1, "Details for the reports", bold=True, wrap=False)
    put(ws, 2, 1, "Never write a password here.", wrap=False)
    was = {r["Detail"]: r["Value"] for r in (old or {}).get("Details", [])}
    end = table(ws, HEAD, ["Detail", "Value"], [[k, was.get(k) if was.get(k) is not None else ""] for k in DETAILS], [32, 60])
    for r in range(HEAD + 1, end):
        ws.cell(r, 2).fill = INPUT
    page(ws, landscape=False)
    if moved["gone"]:
        ws = wb.create_sheet("No Longer Tested")
        put(ws, 1, 1, "Entries of tests or items that are no longer in the survey. Kept for the record only.", wrap=False)
        table(ws, HEAD, ["Sheet", "Number or tag", "Entries"], [[s, r.get("Test no.") or r.get("Tag"), "; ".join(f"{k}: {show(v)}" for k, v in r.items() if v not in (None, "") and k in ENTRY + VALUES + BUILT_ENTRY)] for s, r in moved["gone"]], [16, 26, 100])
        page(ws)

    pr = data["project"]
    put(start, 1, 1, f"Test record: {pr.get('name') or 'Untitled'}", bold=True, wrap=False)
    put(start, 2, 1, ". ".join(x for x in (f"Site: {pr['site']}" if pr.get("site") else "", f"Revision {pr['revision']}" if pr.get("revision") else "", "Made-up example data" if pr.get("example") else "") if x), wrap=False)
    for i, line in enumerate(("1. Fill only the yellow cells. An empty cell means: not done yet. It never counts as passed.", "2. Each result needs a name and a date. A measured signal also needs both values and the accepted difference. Other signals, and tests with a limit to agree, need Measured or seen.",
                              "3. N/A needs the reason in Remarks.", "4. After a repeat, write the old result in Earlier results and the new one in Result.", "5. Keep one master copy of this file. The reports are made from it."), 4):
        put(start, i, 1, line, wrap=False)
    rows = []
    for i, (sheet, _, title) in enumerate(tl.SHEETS, 11):
        c, last = get_column_letter(columns(sheet).index("Result") + 1), max(len(tests[sheet]), 1) + HEAD
        cell = lambda v: Formula(f"=COUNTIF('{sheet}'!${c}${HEAD + 1}:${c}${last},\"{v}\")")
        rows.append([sheet, title, len(tests[sheet]), *(cell(v) for v in RESULTS), Formula(f"=C{i}-D{i}-E{i}-F{i}")])
    n = 10 + len(rows)
    rows.append(["Total", "", *(Formula(f"=SUM({c}11:{c}{n})") for c in "CDEFG")])
    end = table(start, 10, ["Sheet", "What it is", "Tests", "Pass", "Fail", "N/A", "No result"], rows, [18, 48, 10, 10, 10, 10, 12])
    for c in start[end - 1]:
        c.font = Font(bold=True)
    put(start, end, 1, "These are the entries as typed. The commissioning report also checks that each entry is complete.", wrap=False)
    notes = scope.open + scope.notes
    if notes:
        table(start, end + 2, ["Settle before the tests"], [[t] for t in notes])
        for i, t in enumerate(notes, end + 3):
            start.merge_cells(start_row=i, start_column=1, end_row=i, end_column=7)
            start.row_dimensions[i].height = 15 * (len(t) // 110 + 1)
    page(start)
    house_style.excel(wb, look)
    save(wb, path)
    moved["gone"] = [r.get("Test no.") or r.get("Tag") for _, r in moved["gone"]]
    return {**moved, "tests": sum(map(len, tests.values()))}


def filled(r):
    return any(r.get(c) not in (None, "") for c in ENTRY + ["Reference value", "System value", "Accepted difference"])


def read(path):
    """{sheet: [row as {column: value}]}. Rows without an entry of their own keep None values."""
    try:
        wb = load_workbook(path, data_only=True)
    except Exception as e:
        sys.exit(f"Cannot read {path}: {e}")
    out = {}
    want = {**{s: columns(s) for s, _, _ in tl.SHEETS}, "As-Built": BUILT, "Handover": GIVEN, "Details": ["Detail", "Value"], **{k: v[0] for k, v in FREE.items()}}
    for sheet, cols in want.items():
        if sheet not in wb.sheetnames:
            sys.exit(f"{path}: the sheet '{sheet}' is missing. Use the workbook that test_record.py made")
        grid = wb[sheet].iter_rows(values_only=True)
        head = next((r for r in grid if r and cols[0] in r), None)
        lost = [c for c in cols if c not in (head or ())]
        if lost:
            sys.exit(f"{path}, sheet '{sheet}': column missing: {', '.join(lost)}")
        at = {c: head.index(c) for c in cols}
        rows = []
        for r in grid:
            line = {c: (r[i].strip() if isinstance(r[i], str) else r[i]) for c, i in at.items()}
            line = {c: None if v == "" else v for c, v in line.items()}
            own = [v for c, v in line.items() if v is not None and not (sheet in FREE and c == "No.")]
            if own:
                rows.append(line)
        out[sheet] = rows
    out["info"] = {r["Detail"]: r["Value"] for r in out["Details"] if r["Value"] is not None}
    return out


def day(v):
    """A date, or None when the text is not one. 31/03/2026 is read with the day first."""
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    for f in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d %b %Y", "%d %B %Y"):
        try:
            return dt.datetime.strptime(str(v or "").strip(), f).date()
        except ValueError:
            pass
    return None


def show(v):
    if v is None:
        return ""
    if isinstance(v, (dt.datetime, dt.date)):
        return day(v).isoformat()
    return f"{v:g}" if sc.is_num(v) and abs(v) < 1e6 else str(v)


def number(v):
    if sc.is_num(v):
        return float(v)
    m = re.fullmatch(r"\s*(-?\d+(?:[.,]\d+)?)\s*", str(v if v is not None else ""))
    return float(m[1].replace(",", ".")) if m else None


def judge(rec, scope, today=None):
    """Add 'state' and 'why' to each test row and return {'rows', 'checks', 'built', ...}. States: pass, fail, na, incomplete, blank."""
    today, tests, checks = today or dt.date.today(), tl.all_tests(scope), []
    built = {r["Tag"]: r for r in rec["As-Built"]}
    absent = {t for t, r in built.items() if str(r["Installed"]).lower() == "no"}
    tools = {str(r["No."]).lower(): r for r in rec["Instruments"]}
    logged = " ".join(f"{r['Tag or test no.']}" for k in ("Deviations", "Punch List") for r in rec[k])
    rows, differ = [], []
    for sheet, _, _ in tl.SHEETS:
        have = {r["Test no."]: r for r in rec[sheet]}
        twice = len([r for r in rec[sheet]]) - len(have)
        if twice:
            sys.exit(f"Sheet '{sheet}' has {twice} test number(s) twice. Remove the copies first")
        for t in tests[sheet]:
            r = have.pop(t["no"], None)
            if r is None or (r["Depends on"] or "") != t["depends"]:
                differ.append(t["no"])
                continue
            result, bad = str(r["Result"] or "").strip(), []
            state = {"pass": "pass", "fail": "fail", "n/a": "na"}.get(result.lower())
            when = day(r["Date"])
            if not result:
                state = "incomplete" if filled({**r, "Accepted difference": None, "Earlier results": None}) else "blank"
                bad += ["values but no result"] if state == "incomplete" else []
            elif not state:
                bad.append(f"result '{result}' is not Pass, Fail or N/A")
            if result:
                if not r["Tested by"]:
                    bad.append("no name")
                if not when:
                    bad.append(f"date '{r['Date']}' cannot be read" if r["Date"] else "no date")
                elif when > today:
                    bad.append(f"date {when} is in the future")
            if state == "na" and not r["Remarks"]:
                bad.append("N/A without a reason")
            if t.get("numeric") and state in ("pass", "fail"):
                ref, got, lim = (number(r[c]) for c in ("Reference value", "System value", "Accepted difference"))
                r["gap"] = abs(got - ref) if None not in (ref, got) else None
                if state == "pass":
                    if r["gap"] is None:
                        bad.append("reference or system value missing")
                    elif lim is None:
                        bad.append("no accepted difference")
                    elif round(r["gap"], 9) > lim:
                        bad.append(f"marked Pass, but the difference {r['gap']:g} is above {lim:g}")
            if state == "pass" and not t.get("numeric") and not r["Measured or seen"] and (sheet == "Signals" or tl.AGREE.lower() in t["accept"].lower()):
                bad.append("nothing in Measured or seen" + ("" if sheet == "Signals" else ", where the agreed limit and the value belong"))
            if state == "pass" and t["item"] in absent and sheet != "FAT":
                bad.append("marked Pass, but As-Built says that it is not installed")
            if bad and state != "fail":  # a failure always stays a failure
                state = "incomplete"
            elif bad:
                checks.append(f"{t['no']}: {', '.join(bad)}")
            if r["Instrument"] and result:
                for no in re.split(r"[,;/ ]+", str(r["Instrument"])):
                    tool = tools.get(no.lower())
                    until = day(tool["Valid until"]) if tool else None
                    if not tool:
                        checks.append(f"{t['no']}: instrument {no} is not in the Instruments sheet")
                    elif not until:
                        checks.append(f"{no}: no calibration date, but it was used for tests")
                    elif when and until < when:
                        checks.append(f"{t['no']}: the calibration of {no} ended on {until}, before the test")
            if state == "fail" and not (sc.names_tag(t["no"], logged) or sc.names_tag(t["item"], logged)):
                checks.append(f"{t['no']}: failed, but it is not in the Punch List or Deviations")
            rows.append({**r, **t, "sheet": sheet, "state": state, "why": ", ".join(bad), "when": when})
        differ += have
    want = {b["tag"] for b in tl.built_items(scope)}
    differ += sorted(want ^ set(built))
    if differ:
        sys.exit(f"The record does not belong to this survey: {len(differ)} place(s) differ, such as {', '.join(differ[:4])}. Make a new workbook with test_record.py --update, which keeps the results.")
    serials = {}
    for t, r in built.items():
        yes = str(r["Installed"]).lower() == "yes"
        if any(r[c] is not None for c in BUILT_ENTRY) and not (r["Recorded by"] and day(r["Date"])):
            checks.append(f"As-Built {t}: no name or date")
        if yes and not r["Serial number"]:
            checks.append(f"As-Built {t}: no serial number")
        if yes and not r["Room id"]:
            checks.append(f"As-Built {t}: no room, so it is not on the as-built drawing")
        if r["Room id"] and r["Room id"] not in scope.zones:
            checks.append(f"As-Built {t}: room id '{r['Room id']}' is not in the survey")
        if r["Panel"] and r["Panel"] not in sc.index(scope.panels):
            checks.append(f"As-Built {t}: panel '{r['Panel']}' is not in the survey")
        for c in ("x, m", "y, m", "Height z, m", "Cable, m"):
            if r[c] is not None and number(r[c]) is None:
                checks.append(f"As-Built {t}: {c} is not a number")
        if r["Serial number"]:
            serials.setdefault(show(r["Serial number"]).lower(), []).append(t)
    checks += [f"As-Built: serial number {n} is used for {sc.compress_tags(t)}" for n, t in serials.items() if len(t) > 1]
    moves = differences(scope, built)
    noted = " ".join(str(r["Tag or test no."]) for r in rec["Deviations"])
    silent = [t for t in dict.fromkeys(m[0] for m in moves) if not sc.names_tag(t, noted)]
    if silent:
        checks.append(f"Installed differently from the plan, but not in Deviations: {sc.compress_tags(silent)}")
    for r in rec["Deviations"]:
        if not r["Status"]:
            checks.append(f"Deviation {r['No.']}: no status, so it counts as open")
        elif r["Status"] == "Accepted" and not r["Decided by"]:
            checks.append(f"Deviation {r['No.']}: accepted, but nobody is named")
    return {"rows": rows, "checks": list(dict.fromkeys(sc.group_warnings(checks))), "built": built, "moves": moves}


def confirmed(r):
    """An as-built line counts only when somebody who is named says 'Yes' on a date."""
    return str(r["Installed"]).lower() == "yes" and bool(r["Recorded by"]) and day(r["Date"]) is not None


def differences(scope, built):
    """[(tag, what, planned, installed)] where both are recorded and not the same."""
    out = []
    for b in tl.built_items(scope):
        r = built.get(b["tag"])
        if not r:
            continue
        if str(r["Installed"]).lower() == "no":
            out.append((b["tag"], "Installed", "Yes", "No"))
        for what, col in (("make", "Make"), ("model", "Model"), ("panel", "Panel"), ("zone", "Room id"), ("cable_type", "Cable type"), ("address", "Address")):
            if b[what] and r[col] is not None and str(b[what]).strip().lower() != show(r[col]).strip().lower():
                out.append((b["tag"], col, b[what], show(r[col])))
        for what, col, room in (("x", "x, m", .5), ("y", "y, m", .5), ("z", "Height z, m", .3)):
            v = number(r[col])
            if b[what] is not None and v is not None and abs(b[what] - v) > room:
                out.append((b["tag"], col, show(b[what]), show(v)))
        v = number(r["Cable, m"])
        if b["cable_m"] is not None and v is not None and abs(v - b["cable_m"]) > max(1, .1 * b["cable_m"]):
            out.append((b["tag"], "Cable, m", show(b["cable_m"]), show(v)))
    return out


def totals(rows):
    out = {s: dict.fromkeys(("pass", "fail", "na", "incomplete", "blank"), 0) for s, _, _ in tl.SHEETS}
    for r in rows:
        out[r["sheet"]][r["state"]] += 1
    return out


def open_rows(rec, sheet):
    done = {"Deviations": ("Accepted",), "Punch List": ("Closed",)}[sheet]
    return [r for r in rec[sheet] if r["Status"] not in done]


def verdict(rows, rec, sheets=None):
    """(short, sentence). It never says 'accepted': only a signature does that."""
    rows = [r for r in rows if not sheets or r["sheet"] in sheets]
    n = {k: sum(r["state"] == k for r in rows) for k in ("pass", "fail", "na", "incomplete", "blank")}
    if not rows:
        return "Nothing to test", "The survey names nothing for this stage."
    missing = n["blank"] + n["incomplete"]
    if n["pass"] + n["fail"] + n["na"] + n["incomplete"] == 0:
        return "Not started", f"None of the {len(rows)} tests has a result."
    if n["fail"]:
        return "Not passed", f"{n['fail']} of {len(rows)} tests failed" + (f", and {missing} have no complete result." if missing else ".")
    if missing:
        return "Not complete", f"{missing} of {len(rows)} tests have no complete result."
    left = len(open_rows(rec, "Punch List")) + len(open_rows(rec, "Deviations"))
    if left:
        return "Tests done, open points remain", f"No test failed, but {left} open point(s) or deviation(s) remain."
    return "All tests recorded as passed", "Every test is recorded as passed or not applicable. Acceptance follows only from the signatures below."
