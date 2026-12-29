#!/usr/bin/env python3
"""Compare planned and recorded hours for each project, document and task, in an Excel workbook with live formulas.

Usage: python3 hours_report.py hours-log.xlsx [more logs] hours-report.xlsx [--profile company-profile.json]

Only finished work is compared with its plan. Time saved is shown only against a baseline that was recorded.
"""
import argparse
import difflib
import pathlib

import hours_common as hc
import house_style
from xlsx_common import Alignment, Formula, Workbook, page, put, save, table

FEW = 3  # below this number of projects on either side, a comparison says that it rests on few projects


def model(logs):
    """Everything the workbook needs: lines, items, projects, rework groups and open points."""
    notes, planned, recorded, baseline = [], [], [], []
    for path in logs:
        got, said = hc.read_log(path)
        notes += said
        planned, recorded, baseline = planned + got["Planned"], recorded + got["Recorded"], baseline + got["Baseline"]
    lines = {}
    for r in planned:
        k = (hc.key(r["project"]), hc.key(r["item"]))
        if k in lines:
            notes.append(f"{r['at']}: {r['item']} is planned twice for {r['project']}. Only the first line counts")
            continue
        lines[k] = {**r, "rows": []}
    docs = {hc.key(d[0]) for d in hc.DOCUMENTS}
    known = {}
    for r in recorded:
        k = (hc.key(r["project"]), hc.key(r["item"]))
        if k not in lines:
            near = difflib.get_close_matches(k[1], [i for p, i in lines if p == k[0]], 1, 0.8)
            projects = {p for p, _ in lines}
            close = difflib.get_close_matches(k[0], projects - {k[0]}, 1, 0.8) if k[0] not in {hc.key(x["project"]) for x in planned} else []
            hint = f". Is it '{lines[k[0], near[0]]['item']}'?" if near else f". Is the project '{next(x['project'] for x in planned if hc.key(x['project']) == close[0])}'?" if close and any(hc.key(x["project"]) == close[0] for x in planned) else ""
            notes.append(f"{r['at']}: {r['item']} has no planned line for {r['project']}{hint}")
            lines[k] = {"project": r["project"], "item": r["item"], "kind": hc.DOCUMENT if k[1] in docs else None, "unit": "", "quantity": None, "planned": None, "basis": None, "finished": False, "rows": []}
        lines[k]["rows"].append(r)
    for x in lines.values():
        kind, _, unit = known.setdefault(hc.key(x["item"]), (x["kind"], x["item"], x["unit"]))
        x["kind"], x["unit"] = x["kind"] or kind or hc.TASK, x["unit"] or (unit if not x["quantity"] else "")
    order = {k: i for i, k in enumerate(hc.KINDS)}
    rows = sorted(lines.values(), key=lambda x: order[x["kind"]])
    items = {}
    for x in rows:
        items.setdefault((x["kind"], hc.key(x["item"]), hc.key(x["unit"])), []).append(x)
    rows = [x for group in items.values() for x in group]  # one item is one block of rows
    projects = {}
    for x in lines.values():
        projects.setdefault(hc.key(x["project"]), x["project"])
    for x in rows:
        work = [r["hours"] for r in x["rows"] if r["type"] != hc.WAITING]
        x["work"] = sum(work) if work else None
        if x["finished"] and not work:
            notes.append(f"{x['project']}: {x['item']} is finished, but no working hours are recorded")
        if x["finished"] and x["planned"] is None and work:
            notes.append(f"{x['project']}: {x['item']} is finished and has no plan to compare with")
    untyped = [r for r in recorded if not r["type"]]
    if untyped:
        notes.append(f"{len(untyped)} recorded row(s) have no type. They count as work, and the rework share stays open")
    bare = [r for r in recorded if r["type"] == hc.REWORK and not r["reason"]]
    if bare:
        notes.append(f"{len(bare)} row(s) of rework have no reason")
    seen = {}
    for r in recorded:
        seen.setdefault((*(hc.key(r[k]) for k in ("project", "item", "type", "revision", "reason", "month")), r["hours"]), []).append(r["at"])
    notes += [f"{' and '.join(v)}: the same entry. Is it recorded twice? Both are counted" for v in seen.values() if len(v) > 1]
    base, mine = [], {hc.key(r["project"]) for r in recorded}
    for r in baseline:
        why = ("it is an estimate" if r["basis"] == hc.ESTIMATE else "its basis is missing" if r["basis"] != hc.RECORDED else "it has no source" if not r["source"] else
               "its hours, unit or quantity is missing" if None in (r["hours"], r["quantity"]) or not r["unit"] else "the same project is also in the recorded hours" if hc.key(r["project"]) in mine else "")
        if why:
            notes.append(f"{r['at']}: this baseline is not compared, because {why}")
        else:
            base.append(r)
    rework = {}
    for r in recorded:
        if r["type"] == hc.REWORK:
            rework.setdefault((hc.key(r["project"]), hc.key(r["revision"]), r["reason"] or ""), []).append(r)
    return {"rows": rows, "items": list(items.values()), "projects": projects, "recorded": recorded, "baseline": base, "rework": rework, "notes": notes}


def compare(m):
    """The comparison with the baseline, as [(item, unit, baseline rows, finished lines)]."""
    out = []
    for group in m["items"]:
        x = group[0]
        out.append((x["item"], x["unit"], [b for b in m["baseline"] if hc.key(b["item"]) == hc.key(x["item"]) and hc.key(b["unit"]) == hc.key(x["unit"])],
                    [g for g in group if g["finished"] and g["work"] is not None and g["quantity"]]))
    return out


def build(m, look, output):
    wb, F = Workbook(), Formula
    summary = wb.active
    summary.title = "Summary"
    sheets = {n: wb.create_sheet(n) for n in ("Projects", "Documents and tasks", "Lines", "Rework", "Against baseline", "Open points", "Recorded hours", "Baseline used")}
    line_no = {id(x): i for i, x in enumerate(m["rows"], 1)}
    project_no = {k: i for i, k in enumerate(m["projects"], 1)}
    rework_no = {id(r): i for i, group in enumerate(m["rework"].values(), 1) for r in group}
    owner = {id(r): x for x in m["rows"] for r in x["rows"]}
    end = lambda n: 4 + max(1, n)  # last row of a table whose head is in row 4

    def sheet(name, title, text, head, rows, widths, formats=()):
        ws = sheets[name]
        put(ws, 1, 1, title, bold=True, wrap=False)
        put(ws, 2, 1, text, wrap=False)
        table(ws, 4, head, rows, widths)
        for col, f in formats:
            for r in range(5, 5 + len(rows)):
                ws.cell(r, col).number_format = f
        for c in (c for r in ws.iter_rows(min_row=4) for c in r):  # text keeps a gap from the number to its left
            words = head[c.column - 1] in ("Status", "Result", "Rework share of work")
            if words or isinstance(c.value, str) and not c.value.startswith("=") and c.alignment.horizontal != "right":
                c.alignment = Alignment(horizontal="left" if words else None, vertical="top", wrap_text=True, indent=1)
        ws.freeze_panes = "A5"
        page(ws)
        return ws

    sheet("Recorded hours", "Recorded hours", "From the hours log. The other sheets add these rows up by their line number.",
          ["Line", "Project", "Work item", "Hours", "Type", "Revision", "Reason", "Month", "Rework group"],
          [[line_no[id(owner[id(r)])], r["project"], r["item"], r["hours"], r["type"] or "Not stated", r["revision"] or None, r["reason"], r["month"] or None, rework_no.get(id(r))] for r in m["recorded"]],
          [8, 28, 42, 10, 12, 10, 18, 11, 10], [(4, "0.0#")])
    last = end(len(m["recorded"]))
    rec = lambda c: f"'Recorded hours'!${c}$5:${c}${last}"

    body, item_no = [], {id(x): i for i, g in enumerate(m["items"], 1) for x in g}
    for r, x in enumerate(m["rows"], 5):
        add = lambda t: F(f'=IF(COUNTIFS({rec("A")},A{r},{rec("E")},"{t}")=0,"",SUMIFS({rec("D")},{rec("A")},A{r},{rec("E")},"{t}"))')
        body.append([line_no[id(x)], x["project"], x["kind"], x["item"], x["unit"] or None, x["quantity"], x["planned"], x["basis"], "Yes" if x["finished"] else "No",
                     add(hc.NEW), add(hc.REWORK), add("Not stated"), F(f'=IF(COUNT(J{r}:L{r})=0,"",SUM(J{r}:L{r}))'), add(hc.WAITING),
                     F(f'=IF(AND(I{r}="Yes",ISNUMBER(G{r}),ISNUMBER(M{r})),ROUND(M{r}-G{r},2),"")'), F(f'=IF(ISNUMBER(O{r}),O{r}/G{r},"")'),
                     F(f'=IF(AND(I{r}="Yes",ISNUMBER(M{r}),ISNUMBER(F{r})),M{r}/F{r},"")'),
                     F(f'=IF(M{r}="","No hours recorded",IF(I{r}<>"Yes","Not finished",IF(G{r}="","No plan",IF(O{r}>0,"Over plan",IF(O{r}<0,"Under plan","As planned")))))'),
                     project_no[hc.key(x["project"])], item_no[id(x)], F(f"=IF(ISNUMBER(O{r}),1,0)"), F(f"=IF(ISNUMBER(Q{r}),1,0)")])
    ws = sheet("Lines", "Planned and recorded hours", "Work is new work, rework and rows without a type. Waiting is apart. Only finished work is compared with its plan.",
               ["Line", "Project", "Kind", "Work item", "Unit", "Quantity", "Planned hours", "Basis of the plan", "Finished", "New work", "Rework", "Type not stated", "Work, total", "Waiting",
                "Over (+) or under (-) plan, h", "Over or under, %", "Hours per unit", "Status", "Project no.", "Item no.", "Compared with plan", "Has hours per unit"], body,
               [6, 26, 11, 38, 17, 9, 9, 15, 9, 9, 9, 9, 9, 9, 12, 10, 10, 18, 9, 8, 10, 10],
               [(c, "0.0") for c in (7, 10, 11, 12, 13, 14, 15)] + [(16, "0%"), (17, "0.00")])
    ws.freeze_panes = "E5"
    last_line = end(len(m["rows"]))
    ws.auto_filter.ref = f"A4:V{last_line}"
    ln = lambda c: f"Lines!${c}$5:${c}${last_line}"

    body = []
    for r, (k, name) in enumerate(m["projects"].items(), 5):
        add = lambda c, extra="": F(f"=SUMIFS({ln(c)},{ln('S')},A{r}{extra})")
        both = f",{ln('U')},1"
        body.append([project_no[k], name, F(f"=COUNTIFS({ln('S')},A{r})"), F(f"=SUMPRODUCT(({ln('S')}=A{r})*ISNUMBER({ln('M')}))"), F(f"=SUMPRODUCT(({ln('S')}=A{r})*ISNUMBER({ln('G')}))"), add("G"), add("M"), add("K"),
                     F(f'=IF(G{r}=0,"",IF(SUMIFS({ln("L")},{ln("S")},A{r})>0,"Type missing",H{r}/G{r}))'), add("N"), F(f"=SUMIFS({ln('U')},{ln('S')},A{r})"), add("G", both), add("M", both),
                     F(f'=IF(K{r}=0,"Nothing to compare",M{r}-L{r})'), F(f'=IF(K{r}=0,"",N{r}/L{r})')])
    sheet("Projects", "Hours by project", "The last five columns hold only finished lines that have both a plan and recorded hours. Do not compare the other two totals: they cover different lines.",
          ["No.", "Project", "Lines", "Lines with hours", "Lines with a plan", "Planned, all lines", "Work recorded, all lines", "Rework", "Rework share of work", "Waiting", "Finished lines compared", "Planned", "Recorded", "Over (+) or under (-), h", "Over or under, %"],
          body, [6, 32, 8, 10, 10, 12, 13, 10, 12, 10, 12, 10, 10, 18, 11], [(c, "0.0") for c in (6, 7, 8, 10, 12, 13, 14)] + [(9, "0%"), (15, "0%")])

    body, at = [], 5
    for r, group in enumerate(m["items"], 5):
        x, a, b = group[0], at, at + len(group) - 1
        at = b + 1
        cell = lambda c: f"Lines!{c}{a}:{c}{b}"
        rate = f"SUMIFS({cell('M')},{cell('V')},1)"
        body.append([r - 4, x["kind"], x["item"], x["unit"] or None, F(f"=SUM({cell('V')})"), F(f"=SUMIFS({cell('F')},{cell('V')},1)"), F(f"={rate}"), F(f'=IF(F{r}=0,"",G{r}/F{r})'),
                     F(f'=IF(E{r}=0,"",MIN({cell("Q")}))'), F(f'=IF(E{r}=0,"",MAX({cell("Q")}))'), F(f"=SUM({cell('U')})"), F(f"=SUMIFS({cell('G')},{cell('U')},1)"), F(f"=SUMIFS({cell('M')},{cell('U')},1)"),
                     F(f'=IF(K{r}=0,"",M{r}-L{r})'), F(f'=IF(K{r}=0,"",N{r}/L{r})')])
    sheet("Documents and tasks", "Hours by document and task", "Hours per unit come from finished work with a quantity, all projects together. The last five columns compare finished work with its plan.",
          ["No.", "Kind", "Work item", "Unit", "Finished projects", "Quantity", "Work hours", "Hours per unit", "Lowest project", "Highest project", "Lines compared", "Planned", "Recorded", "Over (+) or under (-), h", "Over or under, %"],
          body, [6, 12, 42, 18, 10, 10, 10, 10, 10, 10, 10, 10, 10, 12, 11], [(c, "0.0") for c in (7, 12, 13, 14)] + [(c, "0.00") for c in (8, 9, 10)] + [(15, "0%")])

    sheet("Rework", "Rework by project, revision and reason", "Work done again after it was finished. The revision-update skill lists what changed in each revision." if m["rework"] else "No rework is recorded. That can also mean that nobody marked it.",
          ["Group", "Project", "Revision", "Reason", "Hours"],
          [[i, g[0]["project"], g[0]["revision"] or "Not stated", g[0]["reason"] or "Not stated", F(f"=SUMIFS({rec('D')},{rec('I')},A{i + 4})")] for i, g in enumerate(m["rework"].values(), 1)],
          [8, 34, 14, 20, 10], [(5, "0.0")])

    sheet("Baseline used", "Baseline used", "Recorded hours of earlier jobs, with their source. Estimates are left out and named in the open points.",
          ["Item no.", "Project", "Work item", "Unit", "Quantity", "Hours", "Source"],
          [[next((i for i, (n, u, bs, _) in enumerate(compare(m), 1) if any(b is x for x in bs)), None), b["project"], b["item"], b["unit"], b["quantity"], b["hours"], b["source"]] for b in m["baseline"]],
          [9, 28, 42, 18, 10, 10, 50], [(6, "0.0#")])
    last_base = end(len(m["baseline"]))
    bs = lambda c: f"'Baseline used'!${c}$5:${c}${last_base}"
    body = []
    for r, (item, unit, old, done) in enumerate(compare(m), 5):
        other = [b for b in m["baseline"] if hc.key(b["item"]) == hc.key(item)]
        n = len({hc.key(b["project"]) for b in old})
        lacks = "The baseline uses another unit" if other and not old else "No recorded baseline"
        few = ". Few projects, so take it with care" if min(n, len(done)) < FEW else ""
        body.append([r - 4, item, unit or None, n, F(f"=SUMIFS({bs('E')},{bs('A')},A{r})"), F(f"=SUMIFS({bs('F')},{bs('A')},A{r})"), F(f'=IF(E{r}=0,"",F{r}/E{r})'),
                     *(F(f"='Documents and tasks'!{c}{r}") for c in "EFGH"),
                     F(f'=IF(AND(ISNUMBER(G{r}),ISNUMBER(K{r})),K{r}/G{r}-1,"")'),
                     F(f'=IF(D{r}=0,"{lacks}",IF(H{r}=0,"No finished work to compare yet",IF(ROUND(L{r},2)=0,"About the same",TEXT(ABS(L{r}),"0%")&IF(L{r}<0," fewer"," more")&" hours per unit")&"{few}"))')])
    sheet("Against baseline", "Against the recorded baseline", "Hours per unit before and now. Sites differ, and this does not measure quality or prove why the hours changed.",
          ["No.", "Work item", "Unit", "Baseline projects", "Baseline quantity", "Baseline hours", "Baseline hours per unit", "Projects now", "Quantity now", "Hours now", "Hours per unit now", "Change", "Result"],
          body, [6, 40, 18, 10, 10, 10, 12, 10, 10, 10, 11, 9, 58], [(6, "0.0"), (10, "0.0"), (7, "0.00"), (11, "0.00"), (12, "0%")])
    sheet("Open points", "Open points", "Settle these before the figures are used." if m["notes"] else "None.", ["No.", "What to correct or ask"], [[i, t] for i, t in enumerate(m["notes"], 1)], [6, 130])

    n = end(len(m["projects"]))
    put(summary, 1, 1, "Engineering hours", bold=True, wrap=False)
    months = sorted({r["month"] for r in m["recorded"] if r["month"]})
    put(summary, 2, 1, "For our own team. " + (f"Hours from {months[0]} to {months[-1]}." if months else "The log gives no months."), wrap=False)
    pr = lambda c: f"Projects!{c}5:{c}{n}"
    facts = (("Projects", F(f"=COUNT({pr('A')})"), "0", ""), ("Work hours recorded", F(f"=SUM({pr('G')})"), "0.0", "New work, rework and rows without a type"),
             ("Rework hours", F(f"=SUM({pr('H')})"), "0.0", "Part of the work hours"), ("Waiting hours", F(f"=SUM({pr('J')})"), "0.0", "Not part of the work hours"),
             ("Lines without recorded hours", F(f"=SUM({pr('C')})-SUM({pr('D')})"), "0", "Missing records, not zero hours"),
             ("Finished lines compared with their plan", F(f"=SUM({pr('K')})"), "0", "Finished, with a plan and recorded hours"),
             ("Planned hours of these lines", F(f"=SUM({pr('L')})"), "0.0", ""), ("Recorded hours of these lines", F(f"=SUM({pr('M')})"), "0.0", ""),
             ("Over (+) or under (-) plan, hours", F('=IF(B9=0,"Nothing to compare",B11-B10)'), "0.0", ""), ("Over or under plan, %", F('=IF(B9=0,"",B12/B10)'), "0%", ""),
             ("Items compared with a recorded baseline", sum(bool(o and d) for *_, o, d in compare(m)), "0", "See the sheet Against baseline"), ("Open points", len(m["notes"]), "0", "Settle these first"))
    for i, (label, value, fmt, why) in enumerate(facts, 4):
        put(summary, i, 1, label, bold=True)
        put(summary, i, 2, value, fmt=fmt)
        put(summary, i, 3, why).alignment = Alignment(indent=1)
    for i, text in enumerate(("The figures measure documents and tasks. They do not show who did the work, and must not be used to rate people.",
                              "All hours come from the log. An empty cell means that nobody recorded it.",
                              "More hours are not worse work: site conditions, scope and checking differ from job to job."), 17):
        put(summary, i, 1, text, wrap=False)
    for c, w in zip("ABC", (42, 20, 50)):
        summary.column_dimensions[c].width = w
    page(summary)
    house_style.excel(wb, look)
    save(wb, output)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("files", nargs="+", metavar="FILE", help="one or more hours logs, then the report to write")
    ap.add_argument("--profile", help="company settings; company-profile.json beside the log is used if it exists")
    a = ap.parse_args()
    *logs, output = a.files
    if not logs or not output.lower().endswith(".xlsx"):
        ap.error("name at least one log, then the report, which must end in .xlsx")
    if pathlib.Path(output).resolve() in {pathlib.Path(f).resolve() for f in logs}:
        ap.error("the report would overwrite the log. Give it another name")
    if len({pathlib.Path(f).resolve() for f in logs}) < len(logs):
        ap.error("the same log is named twice")
    m = model(logs)
    build(m, house_style.load(logs[0], a.profile, {}, "hours"), output)
    for t in m["notes"]:
        print("CHECK", t)
    work = [r["hours"] for r in m["recorded"] if r["type"] != hc.WAITING]
    done = [x for x in m["rows"] if x["finished"] and x["planned"] and x["work"] is not None]
    print(f"Wrote {output}: {len(m['projects'])} project(s), {sum(work):g} work hours recorded")
    if done:
        p, r = sum(x["planned"] for x in done), sum(x["work"] for x in done)
        print(f"Finished work compared: {len(done)} line(s), planned {p:g} h, recorded {r:g} h ({r - p:+g} h, {(r - p) / p:+.0%})")
    else:
        print("Nothing to compare yet: no finished line has both a plan and recorded hours")
    if not any(o and d for *_, o, d in compare(m)):
        print("No time saved can be stated: there is no recorded baseline for finished work")


if __name__ == "__main__":
    main()
