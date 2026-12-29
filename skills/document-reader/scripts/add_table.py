#!/usr/bin/env python3
"""Turn a table from read_documents.py into rows of values.csv, one row for each filled cell.

Usage: python3 add_table.py work/tables/01-pumps.csv work/values.csv --kind asset --columns "Tag=item" "Make=make" "Flow (LPM)=flow_m3h:lpm"
                            [--set zone=PH type=pump] [--only "Status=Existing"] [--number R] [--confidence high]

After "=" stands the field of the survey, and after ":" the unit of the column. --number R makes tags R-01, R-02 when the table has none.
"""
import argparse
import csv
import json
import pathlib
import re

import values as v


def pair(text, ap):
    a, sep, b = text.rpartition("=")
    if not sep or not a or not b:
        ap.error(f"'{text}' needs the form name=value")
    return a.strip(), b.strip()


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("table")
    ap.add_argument("values")
    ap.add_argument("--kind", required=True, choices=v.LISTS)
    ap.add_argument("--columns", nargs="+", required=True)
    ap.add_argument("--set", nargs="+", default=[], help="the same value for every row, told by the user")
    ap.add_argument("--only", nargs="+", default=[], help="use only rows where the column holds these words")
    ap.add_argument("--number", help="prefix for made tags")
    ap.add_argument("--confidence", choices=v.LEVELS, default="high")
    a = ap.parse_args()
    table = pathlib.Path(a.table).resolve()
    docs = json.loads((table.parent.parent / "documents.json").read_text(encoding="utf-8"))
    doc = next((d for d in docs if any(pathlib.PurePosixPath(t["file"]).name == table.name for t in d["tables"])), None)
    if not doc:
        ap.error("this table is not in documents.json of its work folder")
    with open(table, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    use = {}
    for text in a.columns:
        name, target = pair(text, ap)
        field, _, unit = target.partition(":")
        if name not in rows[0]:
            ap.error(f"no column '{name}'. The table has: {', '.join(rows[0])}")
        if field != "item" and field not in v.FIELDS[a.kind]:
            ap.error(f"'{field}' is not a field of {a.kind}. Choose from: {', '.join(v.FIELDS[a.kind])}")
        use[name] = field, unit
    fixed = [pair(t, ap) for t in a.set]
    for field, _ in fixed:
        if field not in v.FIELDS[a.kind]:
            ap.error(f"'{field}' is not a field of {a.kind}")
    only = [pair(t, ap) for t in a.only]
    for name, _ in only:
        if name not in rows[0]:
            ap.error(f"no column '{name}'")
    tagged = next((n for n, (f, _) in use.items() if f == "item"), None)
    if not tagged and not a.number:
        ap.error("name the column with the tag as '...=item', or give --number PREFIX")
    old = v.read(a.values) if pathlib.Path(a.values).exists() else []
    level = "medium" if "cad-rooms" in table.name and a.confidence == "high" else a.confidence  # an outline may be something else than a room
    key = doc["file"] if sum(d["file"].lower() == doc["file"].lower() for d in docs) == 1 else doc["key"]
    method = "cad" if doc["file"].lower().endswith((".dxf", ".dwg")) else "table"
    taken, new, skipped, items, n, many = {r["item"] for r in old if r["kind"] == a.kind}, [], 0, [], 0, 0
    count = next((c for c in rows[0] if re.fullmatch(r"(qty|quantity|nos?\.?|copies)", c.strip(), re.I)), None)
    for r in rows:
        if any(w.lower() not in (r[c] or "").lower() for c, w in only):
            continue
        tag = (r[tagged] or "").strip() if tagged else ""
        if not tag:
            if not a.number:
                skipped += any(r[c] for c in use)
                continue
            n += 1
            while f"{a.number}-{n:02}" in taken:
                n += 1
            tag = f"{a.number}-{n:02}"
        items.append(tag)
        many += bool(count and (v.number(r[count]) or 0) > 1)
        base = {"kind": a.kind, "item": tag, "file": key, "place": r["place"], "method": method, "confidence": level}
        for c, (field, unit) in use.items():
            if field != "item" and (r[c] or "").strip():
                # a measured length in a CAD table is computed, so its number is not in the text of the drawing
                quote = "" if method == "table" or "cad-blocks" in table.name else (r.get("text inside") or r.get("text") or "")
                new.append({**base, "field": field, "value": r[c].strip(), "unit": unit, "quote": quote, "method": method})
        new += [{**base, "field": f, "value": val, "file": "user", "place": "", "method": "told"} for f, val in fixed]
    v.write(a.values, old + new)
    print(f"Added {len(new)} value(s) for {len(set(items))} item(s) to {a.values}")
    twice = sorted({t for t in items if items.count(t) > 1})
    if twice:
        print(f"CHECK   used more than once in the table: {', '.join(twice[:10])}. Different values under one tag become a conflict")
    if skipped:
        print(f"CHECK   {skipped} row(s) without a tag were left out. Look at them: a total, a heading, or equipment without a tag")
    if many:
        print(f"CHECK   {many} row(s) have a quantity above 1 but became one item each. Give every machine its own tag")


if __name__ == "__main__":
    main()
