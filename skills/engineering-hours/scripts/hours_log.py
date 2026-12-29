#!/usr/bin/env python3
"""Make or extend the hours log of a team: an Excel file with planned and recorded hours for each document and task.

Usage: python3 hours_log.py hours-log.xlsx --package package              lines for the documents and tasks of one project
       python3 hours_log.py hours-log.xlsx --survey survey.json [--plan plan-inputs.json] [--bom bom-full.xlsx]
       python3 hours_log.py hours-log.xlsx --import timesheet.csv [more files] [--project NAME] [--columns "Hours=Time spent"]
       python3 hours_log.py hours-log.xlsx --blank

Run it again for the next project, or after a change: it keeps what people filled in. An import adds the rows up for each
work item and month, and never copies the names of people. No hours come from this script.
"""
import argparse
import csv
import json
import os
import pathlib
import re
import sys

import hours_common as hc
import survey_common as sc

OTHERS = ("client", "supplier", "panel builder")  # tasks of others: the team records no hours for them
IMPORT = {  # column of the log: usual names in a timesheet, best first
    "Project": r"project( name| no\.?| number| code)?|job( name| no\.?| number)?|site( name)?",
    "Work item": r"work item|task( name)?|activity|document|deliverable|work( done)?",
    "Hours": r"hours?( worked| spent)?|hrs\.?|time( spent)?|duration|man-?hours?|total hours",
    "Type": r"type( of work)?|work type",
    "Revision": r"rev(ision)?\.?",
    "Reason": r"reason( for rework)?",
    "Month": r"month|(work |entry |start )?date|day",
}


def quantities(data):
    new = [x for x in data["devices"] if x.get("status") == "new" and not sc.not_a_device(x)] + [p for p in data["panels"] if p.get("status") == "new"]
    return {"equipment item": len(data["assets"]), "device": sum(not sc.not_a_device(d) for d in data["devices"]), "new device or panel": len(new),
            "signal": len(data["points"]), "document": 1, "task": 1}


def from_bom(path):
    """Site work from the Man-hours sheet of the BOM: one line for each work group. Hours stay empty where the company gave no rates."""
    wb = hc.open_book(path, data_only=True)
    if "Man-hours" not in wb.sheetnames:
        print(f"CHECK {path} has no Man-hours sheet, so no site work was taken from it")
        return []
    ws, out, extra = wb["Man-hours"], [], None
    if [hc.squeeze(ws.cell(4, c).value) for c in (1, 2, 8)] != ["Work group", "Points", "Total hours"]:
        sys.exit(f"{path}: the Man-hours sheet has another layout than expected")
    for r in range(5, ws.max_row + 1):
        name, points = ws.cell(r, 1).value, ws.cell(r, 2).value
        if hc.squeeze(name) == "Coordination (%)":
            extra = ws.cell(r, 8).value
        if name and sc.is_num(points):
            rates = [ws.cell(r, c).value for c in range(3, 7)]
            rates = [x for x in rates if sc.is_num(x)]
            out.append((hc.squeeze(name), points, points * sum(rates) if rates else None))
    lines = [{"Kind": hc.SITE, "Work item": n, "Unit": "point", "Quantity": q, "Planned hours": h, "Basis": hc.FROM_BOM if h else None, "Source": "Man-hours sheet, company rates" if h else None} for n, q, h in out]
    if sc.is_num(extra) and extra > 0 and any(h for *_, h in out):
        lines.append({"Kind": hc.SITE, "Work item": "Coordination of the site work", "Unit": "task", "Quantity": 1, "Planned hours": sum(h or 0 for *_, h in out) * extra / 100,
                      "Basis": hc.FROM_BOM, "Source": f"Man-hours sheet, {extra:g}% coordination"})
    return lines


def lines_of(data, files, plan, bom):
    """The lines of one project. 'files' names the documents that exist, or None for all usual ones."""
    n = quantities(data)
    out = [{"Kind": hc.TASK, "Work item": hc.VISIT[0], "Unit": hc.VISIT[2], "Quantity": n[hc.VISIT[2]] or None}]
    for name, _, unit, start in hc.DOCUMENTS:
        if files is None and start.startswith("client/") or files is not None and any(f.startswith(start) for f in files) or name == "BOM and BOQ" and files is None:
            out.append({"Kind": hc.DOCUMENT, "Work item": name, "Unit": unit, "Quantity": n[unit] or None})
    site = from_bom(bom) if bom else []
    for t in plan:
        # "design" is the documents above. With the BOM, the site work comes by work group, so that no hour is planned twice.
        if t.get("id") == "design" or hc.key(t.get("who")) in OTHERS or not t.get("name") or site and t.get("phase") in ("Install", "Commission"):
            continue
        out.append({"Kind": hc.TASK, "Work item": hc.squeeze(t["name"]), "Unit": "task", "Quantity": 1})
    return out + site


def add_lines(wb, path, project, lines):
    ws = wb["Planned"]
    cols, _ = hc.columns(ws, "Planned", path)
    have = {(hc.key(ws.cell(r, cols["Project"]).value), hc.key(hc.item_name(ws.cell(r, cols["Work item"]).value))): r for r in range(2, ws.max_row + 1)}
    row, added = hc.free_row(ws), 0
    for x in lines:
        r = have.pop((hc.key(project), hc.key(x["Work item"])), None)
        if r is None:
            hc.add_row(ws, cols, row, {"Project": project, "Finished": "No", **x}, fill=() if x.get("Planned hours") else ("Planned hours", "Basis"))
            row, added = row + 1, added + 1
            continue
        for name in ("Quantity", "Planned hours"):
            cell, new = ws.cell(r, cols[name]), x.get(name)
            if new is None or cell.value == new:
                continue
            if name == "Planned hours" and cell.value is not None and hc.squeeze(ws.cell(r, cols["Basis"]).value) != hc.FROM_BOM:
                print(f"CHECK {x['Work item']}: the BOM now gives {new:g} planned hours. The log keeps {cell.value}, which your team entered")
                continue
            if cell.value is not None:
                print(f"CHECK {x['Work item']}: {name.lower()} changed from {cell.value} to {new:g}. " + ("Check the planned hours" if name == "Quantity" else "Keep the first plan if work has started"))
            cell.value = new
            if name == "Planned hours":
                ws.cell(r, cols["Basis"]).value, ws.cell(r, cols["Source"]).value = x["Basis"], x["Source"]
    gone = [ws.cell(r, cols["Work item"]).value for (p, _), r in have.items() if p == hc.key(project)]
    if gone:
        print(f"CHECK in the log but not in this project's documents or plan: {', '.join(map(str, gone))}. They stay")
    print(f"{project}: {added} line(s) added, {len(lines) - added} already there")


def rows_of(path):
    """[[cell, ...]] of the first sheet or the CSV file."""
    if path.suffix.lower() in (".csv", ".tsv", ".txt"):
        raw = path.read_bytes()
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1252", "replace")
        first = text.partition("\n")[0]
        return list(csv.reader(text.splitlines(), delimiter=max(",;\t", key=first.count)))
    wb = hc.open_book(path, data_only=True)
    if len(wb.worksheets) > 1:
        print(f"NOTE {path.name}: only the first sheet, '{wb.worksheets[0].title}', is read")
    return [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]


def find_columns(rows, named, path):
    """(header row, {log column: position}), by the names that the user gave or the usual names."""
    for i, r in enumerate(rows[:20]):
        cells, got = [hc.squeeze(c) for c in r], {}
        for want, usual in IMPORT.items():
            if want in named:
                got[want] = next((j for j, c in enumerate(cells) if hc.key(c) == hc.key(named[want])), None)
            else:
                got[want] = next((j for j, c in enumerate(cells) if re.fullmatch(usual, c, re.I) and j not in got.values()), None)
        got = {k: v for k, v in got.items() if v is not None}
        if {"Hours", "Work item"} <= set(got):
            lacking = [k for k in named if k not in got]
            if lacking:
                sys.exit(f"{path}: no column named {', '.join(named[k] for k in lacking)}")
            return i, got
    sys.exit(f"{path}: no columns for the work item and the hours were found. Name them, such as --columns \"Work item=Activity code\" \"Hours=Time\"")


def bring_in(wb, path, files, project, named, again):
    total, bad, left_out = {}, 0, []
    for f in map(pathlib.Path, files):
        if not f.exists():
            sys.exit(f"{f} does not exist")
        rows = rows_of(f)
        start, at = find_columns(rows, named, f)
        if "Project" not in at and not project:
            sys.exit(f"{f}: no project column. Name the project with --project")
        left_out += [hc.squeeze(c) for j, c in enumerate(rows[start]) if hc.squeeze(c) and j not in at.values()]
        for i, r in enumerate(rows[start + 1:], start + 2):
            v = {k: r[j] if j < len(r) else None for k, j in at.items()}
            if not any(hc.squeeze(x) for x in r):
                continue
            hours, month = hc.hours_of(v["Hours"]), hc.month_of(v.get("Month"))
            who = hc.squeeze(v.get("Project")) or project
            say = lambda why: print(f"CHECK {f.name} row {i}: not imported, {why}")
            type_ = next((t for t in hc.TYPES if hc.key(t) == hc.key(v.get("Type"))), None)
            if re.fullmatch(r"(sub|grand )?-?totals?:?", hc.squeeze(v["Work item"]) or hc.squeeze(r[0]), re.I):
                continue  # a sum of the rows above
            if not hc.squeeze(v["Work item"]) or not who:
                say("the project or the work item is missing")
            elif hours is None or hours <= 0:
                say(f"'{hc.squeeze(v['Hours'])}' is not a number of hours above zero")
            elif month is None:
                say(f"the month of '{hc.squeeze(v['Month'])}' is not certain. Write dates as 2026-04-15")
            else:
                reason = next((x for x in hc.REASONS if hc.key(x) == hc.key(v.get("Reason"))), None)
                k = (who, hc.item_name(v["Work item"]), type_, hc.squeeze(v.get("Revision")), reason, month)
                same = next((x for x in total if [hc.key(y) for y in x] == [hc.key(y) for y in k]), k)
                total[same] = total.get(same, 0) + hours
                continue
            bad += 1
    ws = wb["Recorded"]
    cols, _ = hc.columns(ws, "Recorded", path)
    mark = lambda p, i, t, m: (hc.key(p), hc.key(hc.item_name(i)), hc.key(t), hc.month_of(m) or "")
    have = {mark(*(ws.cell(r, cols[c]).value for c in ("Project", "Work item", "Type", "Month"))) for r in range(2, ws.max_row + 1)}
    twice = [k for k in total if mark(k[0], k[1], k[2], k[5]) in have]
    if twice and not again:
        sys.exit("The log already has hours for the same project, work item, type and month, so nothing was imported:\n" + "\n".join(f"  {k[0]}, {k[1]}, {k[5] or 'no month'}" for k in twice[:10])
                 + "\nUse --add only when these are other hours. To replace them, delete the old lines first.")
    row = hc.free_row(ws)
    for i, ((p, item, t, rev, reason, month), h) in enumerate(total.items(), row):
        hc.add_row(ws, cols, i, {"Project": p, "Work item": item, "Hours": round(h, 2), "Type": t, "Revision": rev or None, "Reason": reason, "Month": month or None})
    people = [c for c in dict.fromkeys(left_out) if hc.PERSON.search(c)]
    if people:
        print(f"NOTE not copied, because it may name people: {', '.join(people)}")
    rest = [c for c in dict.fromkeys(left_out) if c not in people]
    if rest:
        print(f"NOTE columns not used: {', '.join(rest)}")
    print(f"Imported {sum(total.values()):g} hours as {len(total)} line(s)" + (f". {bad} row(s) not imported" if bad else ""))
    ps = wb["Planned"]
    pc, _ = hc.columns(ps, "Planned", path)
    known = {hc.key(hc.item_name(ps.cell(r, pc["Work item"]).value)) for r in range(2, ps.max_row + 1)}
    odd = sorted({k[1] for k in total if hc.key(k[1]) not in known})
    if odd:
        print(f"CHECK no planned line has these work items: {', '.join(odd[:15])}{' and more' if len(odd) > 15 else ''}. Rename them if they are the same work")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("log")
    ap.add_argument("--package", help="folder made by the full-package skill")
    ap.add_argument("--survey")
    ap.add_argument("--plan", help="inputs file of the implementation plan, for the tasks")
    ap.add_argument("--bom", help="full BOM workbook, for the site work in its Man-hours sheet")
    ap.add_argument("--project", help="name of the project in the log")
    ap.add_argument("--import", dest="files", nargs="+", metavar="FILE", help="timesheets, CSV or Excel")
    ap.add_argument("--columns", nargs="+", default=[], metavar="NAME=COLUMN", help="names of the timesheet columns, when they are not found")
    ap.add_argument("--add", action="store_true", help="import although the log has hours for the same work and month")
    ap.add_argument("--blank", action="store_true", help="only make an empty log")
    a = ap.parse_args()
    if sum(map(bool, (a.package, a.survey, a.files, a.blank))) != 1:
        ap.error("use one of --package, --survey, --import or --blank")
    path, files = pathlib.Path(a.log), None
    if path.suffix.lower() != ".xlsx":
        ap.error("the log must end in .xlsx")
    if a.blank and path.exists():
        ap.error(f"{path} already exists")
    wb = hc.open_book(path) if path.exists() else hc.new_log()
    lacking = [s for s in hc.SHEETS if s not in wb.sheetnames]
    if lacking:
        sys.exit(f"{path} is not an hours log: the sheet {', '.join(lacking)} is missing")
    if a.package:
        inner = pathlib.Path(a.package) / "internal"
        a.survey = inner / "survey-used.json"
        if not a.survey.exists():
            sys.exit(f"{a.package} is not a package folder: internal/survey-used.json is missing")
        files = [f.relative_to(a.package).as_posix() for f in pathlib.Path(a.package).rglob("*") if f.is_file()]
        a.plan = a.plan or next((f for f in (inner / "plan-inputs.json",) if f.exists()), None)
        a.bom = a.bom or next((f for f in (inner / "bom-full.xlsx",) if f.exists()), None)
    if a.survey:
        data = sc.load(str(a.survey))
        project = hc.squeeze(a.project or data["project"].get("name") or data["project"].get("site"))
        if not project:
            sys.exit("The survey has no project name. Give one with --project")
        plan = []
        if a.plan:
            try:
                plan = json.loads(pathlib.Path(a.plan).read_text(encoding="utf-8-sig"))["tasks"]
            except (OSError, ValueError, KeyError, TypeError) as e:
                sys.exit(f"Cannot read the tasks in {a.plan}: {e}")
        add_lines(wb, path, project, lines_of(data, files, plan, a.bom))
    if a.files:
        named = {}
        for c in a.columns:
            k, _, v = c.partition("=")
            k = next((x for x in IMPORT if hc.key(x) == hc.key(k)), None)
            if not k or not v:
                ap.error(f"--columns needs NAME=COLUMN, with a NAME from {', '.join(IMPORT)}")
            named[k] = v
        bring_in(wb, path, a.files, a.project, named, a.add)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f".{path.stem}-new.xlsx")  # a full disk or a crash never damages the old log
    try:
        wb.save(part)
        os.replace(part, path)
    except PermissionError:
        sys.exit(f"Cannot write {path}. Close it in Excel first")
    finally:
        part.unlink(missing_ok=True)
    print(f"Wrote {path}")


if __name__ == "__main__":
    main()
