#!/usr/bin/env python3
"""Score how well each recommendation is supported by evidence.

Usage: python3 evidence_score.py survey.json evidence-scores.xlsx [--calculations calculations.json] [--check calculation-check.json] [--json evidence-scores.json]

It covers findings with a recommendation, the options of decisions, and with --calculations the possible savings.
--check is the result of the calculation-check skill. Without it, no saving counts as calculated twice.
"""
import argparse
import json
import pathlib
import re

import evidence as ev
import survey_common as sc
import xlsx_common as x

NOTICE = "The score says how well a recommendation is supported. It does not say whether the idea is good, it is not the score that people give to options, and it never picks one."


def findings(data):
    tags = [r["tag"] for k in ("assets", "devices", "panels") for r in data[k]]
    zones = [str(z.get("name") or z["id"]) for z in data["zones"]]
    out, silent = [], 0
    for i, f in enumerate(data["findings"], 1):
        if not f.get("recommendation"):
            silent += 1
            continue
        text = f"{f.get('location') or ''} {f.get('observation') or ''}"
        known = [t for t in tags if sc.names_tag(t, text)] or [z for z in zones if z.lower() in text.lower()]
        rows = ev.main_proof("What was found", f)
        rows.append(ev.row("Place or equipment", 4 if known else 2 if f.get("location") else 0, f"In the survey: {', '.join(known[:3])}" if known else f.get("location") or "Not recorded", 1, False, "Name the tag or the room as in the survey"))
        out.append({"kind": "Finding", "id": f.get("id") or f"Finding {i}", "text": f["recommendation"], "about": f.get("observation") or "", "rows": rows})
    return out, silent


def options(data):
    return [{"kind": "Option", "id": f"{d['id']}: {o['name']}", "text": o.get("description") or o["name"], "about": d.get("question") or "", "rows": ev.option(o, d.get("criteria") or [])}
            for d in data["decisions"] for o in d.get("options") or []]


def origin(i, asset, data, item):
    """(points, why, what to do) for one input of a calculation."""
    said = str(i["from"])
    if i["value"] is None:
        return 0, "Missing", "Measure it"
    if i["assumed"]:
        return 1, said, "Replace the assumption by a measured or agreed value"
    if said == "Consumption sheet":
        rows = [c for c in data["consumption"] if str(c.get("meter") or c.get("name") or "Site") in f"{i['name']} {item}"] or data["consumption"]
        good = all(c.get("source") for c in rows)
        return (4, "Bills or meter records with a source", "") if good else (1, "Bills or meter records, source not recorded", "Record 'source' of each bill")
    if said.startswith("Rating "):
        return 3, f"Nameplate. {said}", "Let a person confirm the nameplate"
    for field, read in ((asset or {}).get("value_sources") or {}).items():
        if field.startswith("engineering.") and asset["engineering"].get(field[12:]) == i["value"] and said.startswith(str(read["file"])):
            if read.get("checked"):
                return 4, f"{said}, checked by a person", ""
            return (2 if read.get("confidence") == "medium" else 3), said, "Let a person confirm the value"
    return 1, "In the survey, origin not recorded", "Record where it comes from in 'value_sources', and let a person confirm it"


def savings(data, calc, check):
    """The inputs of each saving, down to the first figures, and whether a second calculation agrees."""
    by_ref, assets, out = {c["ref"]: c for c in calc["calculations"]}, sc.index(data["assets"]), []
    seen = {(r["item"], r["what"]): r["status"] for r in (check or {}).get("results", [])}
    for o in calc["savings"]:
        top, rows, todo, used = by_ref[o["saving"]], [], [o["saving"]], {}
        chain = []
        while todo:
            c = by_ref[todo.pop()]
            if c in chain:
                continue
            chain.append(c)
            for i in c["inputs"]:
                ref = re.fullmatch(r"Result (C\d+)", str(i["from"]))
                if ref:
                    todo.append(ref[1])
                elif i["from"] not in ("Water", "Water, rounded"):
                    used.setdefault((i["name"], i["value"]), i)
        for (name, value), i in used.items():
            points, why, do = origin(i, assets.get(top["item"]), data, top["item"])
            rows.append(ev.row(f"{name}: {'missing' if value is None else format(value, ',.6g')} {i['unit']}".strip(), points, why, 1, True, do))
        state = [seen.get((c["item"], c["title"])) for c in chain]
        if "Differs" in state:
            rows.append(ev.row("Second calculation", 0, "It gives another result", 1, True, "Settle the difference first"))
        else:
            good = all(s == "Agrees" for s in state)
            rows.append(ev.row("Second calculation", 4 if good else 0, "It agrees" if good else "Not done for every step", 1, False, "Run the calculation-check skill"))
        doubt = [k["text"] for k in calc["checks"] if k["item"] == top["item"]]
        if doubt:
            rows.append(ev.row("A contradiction is open", 1, "; ".join(doubt), 1, True, "Settle it in the survey"))
        if top["result"] is None or any(c["status"] == "Check the inputs" for c in chain):
            rows.append(ev.row("A usable result", 0, "The calculation is open or its inputs are doubtful", 1, True, "Correct the inputs"))
        out.append({"kind": "Saving", "id": f"{top['item']}: {top['title']}", "text": o["action"], "about": o["evidence"], "rows": rows})
    return out


def workbook(path, name, items, silent):
    wb = x.Workbook()
    ws = wb.active
    ws.title = "Scores"
    x.put(ws, 1, 1, f"Evidence behind the recommendations: {name}", bold=True, wrap=False)
    x.put(ws, 2, 1, NOTICE, wrap=False)
    x.put(ws, 3, 1, "For the own team. An engineer decides what is recommended." + (f" {silent} finding(s) have no recommendation and are not listed." if silent else ""), wrap=False)
    last = 3 + sum(len(i["rows"]) for i in items)
    col = lambda c: f"Evidence!${c}$4:${c}${max(4, last)}"
    lines, detail = [], []
    for n, i in enumerate(items, 1):
        r = n + 5
        own = f"({col('A')}=A{r})"
        value = f"100*SUMPRODUCT({own}*{col('F')}*{col('G')})/(4*SUMPRODUCT({own}*{col('G')}))"
        needed = lambda p: f'COUNTIFS({col("A")},A{r},{col("E")},"Yes",{col("F")},{p})'
        weak = [q for q in i["rows"] if q["raise_by"]]
        weak.sort(key=lambda q: (not q["needed"], q["points"] - 4 * (q["weight"] > 1)))
        lines.append([n, i["kind"], i["id"], i["text"], i["about"], x.Formula(f'=IF({needed(0)}>0,"Blocked",ROUND(IF({needed(1)}>0,MIN({value},{ev.WEAK_LIMIT}),{value}),0))'),
                      x.Formula(f'=IF(F{r}="Blocked","Blocked",IF(F{r}>={ev.STRONG},"Strong",IF(F{r}>={ev.FAIR},"Fair","Weak")))'), i["reason"], "; ".join(dict.fromkeys(f"{q['what']}: {q['raise_by']}" for q in weak[:3]))])
        detail += [[n, i["id"], q["what"], q["found"], "Yes" if q["needed"] else "No", q["points"], q["weight"], q["raise_by"]] for q in i["rows"]]
    end = x.table(ws, 5, ["No.", "Kind", "For", "Recommendation or option", "What it answers", "Evidence, of 100", "Support", "Why blocked or held back", "What would raise it"], lines or [["", "None found"]], [6, 10, 34, 46, 46, 11, 11, 40, 60])
    fills = {"Strong": "DDEFE3", "Fair": "FFF4CC", "Weak": "F9DCC4", "Blocked": "F6C9BE"}
    for r, i in enumerate(items, 6):
        ws.cell(r, 7).fill = x.PatternFill("solid", fgColor=fills[i["band"]])
    ws.freeze_panes = "D6"
    if lines:
        ws.auto_filter.ref = f"A5:I{end - 1}"
    ws = wb.create_sheet("Evidence")
    x.put(ws, 1, 1, "Every score comes from these rows. Change the survey, not the points.", wrap=False)
    x.table(ws, 3, ["No.", "For", "What was looked for", "What was found", "Needed", "Points, 0 to 4", "Weight", "To raise it"], detail, [6, 34, 40, 70, 9, 10, 9, 50])
    ws.freeze_panes = "C4"
    ws = wb.create_sheet("Rules")
    rules = [["Score", "Sum of (points x weight) / (4 x sum of the weights) x 100"], ["Blocked", "Needed evidence is missing, a second calculation differs, or a calculation has no usable result. No number is given"],
             ["Held back", f"Needed evidence is an assumption, free text, a figure without a recorded origin, or an open contradiction. The score cannot pass {ev.WEAK_LIMIT}"], ["Support", f"Strong from {ev.STRONG}, Fair from {ev.FAIR}, Weak below"]]
    rules += [[f"{p} points", t] for p, t in ev.KINDS.values()] + [[f"{ev.FREE_TEXT[0]} point", ev.FREE_TEXT[1]], ["One point more", "A person checked it. Not for an assumption or a published figure, and never above 4"],
              ["Weights", "Main evidence 3, second source 1, place 1. Options also: facts for the criteria 2, cost 1. Savings: each input 1, second calculation 1. An agreeing calculation proves the arithmetic, not the readings"],
              ["Different from", "The weighted score of the solution options. There, people judge how good an option is. Here, the rows count what proves it. An option can be good and badly supported, or the other way round"],
              ["Origin of the rules", "Working values of this pack, without a published source. The score sorts what to prove next. It is not a probability"]]
    x.table(ws, 1, ["Rule", "Meaning"], rules, [20, 130])
    for ws in wb:
        x.page(ws)
    x.save(wb, path)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("survey")
    ap.add_argument("output")
    for f in ("calculations", "check", "json"):
        ap.add_argument(f"--{f}")
    a = ap.parse_args()
    data = sc.load(a.survey)
    errors, _ = sc.check(data)
    if errors:
        raise SystemExit("\n".join(f"ERROR   {e}" for e in errors))
    read = lambda p: json.loads(pathlib.Path(p).read_text(encoding="utf-8")) if p else None
    items, silent = findings(data)
    items += options(data)
    if a.calculations:
        items += savings(data, read(a.calculations), read(a.check))
    for i in items:
        i["score"], i["band"], i["reason"] = ev.score(i["rows"])
    workbook(a.output, data["project"].get("name") or "site", items, silent)
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps({"notice": NOTICE, "recommendations": items}, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {a.output}: {len(items)} recommendation(s): " + ", ".join(f"{sum(i['band'] == b for i in items)} {b.lower()}" for b in ("Strong", "Fair", "Weak", "Blocked")))
    for i in [i for i in items if i["band"] == "Blocked"][:10]:
        print(f"CHECK   {i['id']}: no score. {i['reason']}")
    print(f"NOTE    {NOTICE}")


if __name__ == "__main__":
    main()
