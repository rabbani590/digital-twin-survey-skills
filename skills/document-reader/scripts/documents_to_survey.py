#!/usr/bin/env python3
"""Put the values read from documents into the survey, with the source of each. Fills blanks only: a value that differs becomes a gap.

Usage: python3 documents_to_survey.py work/values.csv survey-new.json [--survey survey.json] [--name "Site name"] [--register register.xlsx]
       python3 documents_to_survey.py work/values.csv --answers register.xlsx     take in the answers from the sheet 'To Confirm'
"""
import argparse
import json
import pathlib
import re

import survey_common as sc
import values as v

SOURCED = ("floor", "zone", "asset", "panel", "device")


def label(r):
    return r["field"] if r["kind"] in ("project", "design") else f"{r['item']} {r['field']}"


def where(r):
    return ", ".join(x for x in (r["file"] or r["method"], r["place"]) if x)


def final(r):
    """(value for the survey, problem)."""
    unit, text = v.FIELDS[r["kind"]][r["field"]], r["value"]
    if r["field"] == "polygon":
        try:
            return json.loads(text), None
        except ValueError:
            return None, "the polygon is not a list of corners"
    if unit is None:
        return text, None
    n, bad = v.convert(r["field"], unit, text, r["unit"])
    return (int(n) if n is not None and n == int(n) else n), bad


def equal(a, b):
    if sc.is_num(a) and sc.is_num(b):
        return abs(a - b) <= 0.01 * max(abs(a), abs(b))
    return v.squash(a) == v.squash(b)


class Merge:
    def __init__(self, data, docs):
        self.data, self.docs = data, docs
        self.used, self.held, self.conflicts, self.new = [], [], [], 0

    def gap(self, item, why, action):
        g = {"item": item, "why_it_matters": why, "action": action, "owner": "Surveyor"}
        if g not in self.data["gaps"]:
            self.data["gaps"].append(g)

    def row(self, kind, item):
        name, key = v.LISTS[kind]
        for r in self.data[name]:
            if key and str(r.get(key)).lower() == item.lower():
                return r
        r = {key: item} if key else {}
        self.data[name].append(r)
        self.new += 1
        return r

    def run(self, rows):
        groups = {}
        for i, r in enumerate(rows):
            groups.setdefault((r["kind"], r["item"].lower(), r["field"]), []).append((i, r))
        fresh = {}  # findings and gaps have no tag in the survey
        for (kind, item, field), members in groups.items():
            good = []
            for i, r in members:
                level, why = v.judge(r, self.docs)
                value, bad = final(r)
                if bad:
                    level, why = "low", [*why, bad]
                entry = {"row": i, "r": r, "value": value, "level": level, "why": why}
                if level == "low":
                    self.held.append(entry)
                else:
                    good.append(entry)
            if not good:
                for h in self.held[-len(members):]:
                    self.gap(f"{label(h['r'])} was read as '{h['r']['value']}', but this is not certain", f"Not used: {'; '.join(h['why']) or 'low confidence'}", f"Confirm it ({where(h['r'])})")
                continue
            checked = [g for g in good if v.yes(g["r"]["checked"])]
            pool = checked or good
            others = [g for g in good if not equal(g["value"], pool[0]["value"])]
            if any(not equal(g["value"], pool[0]["value"]) for g in pool) and kind not in ("finding", "gap"):
                seen = " and ".join(dict.fromkeys(f"'{' '.join(x for x in (g['r']['value'], g['r']['unit']) if x)}' ({where(g['r'])})" for g in pool))
                self.conflicts.append((label(pool[0]["r"]), seen, "Neither was used"))
                self.gap(f"{label(pool[0]['r'])}: the documents disagree: {seen}", "No value was used", "Find out which document is right")
                continue
            best = max(pool, key=lambda g: v.LEVELS.index(g["level"]))
            if others:
                self.conflicts.append((label(best["r"]), " and ".join(f"'{g['r']['value']}' ({where(g['r'])})" for g in [best, *others]), "The value that a person checked was used"))
            r, value = best["r"], best["value"]
            if kind in ("project", "design"):
                target, at = self.data[kind], field
            else:
                target = fresh.setdefault((kind, item), {}) if kind in ("finding", "gap") else self.row(kind, r["item"])
                at = field
                if field in sc.ENGINEERING:
                    target, at = target.setdefault("engineering", {}), field
            if target.get(at) not in (None, "") and not (kind == "project" and field == "name" and target[at] == self.placeholder):
                if not equal(target[at], value) and field not in ("name", "description", "notes"):
                    self.conflicts.append((label(r), f"'{target[at]}' (survey) and '{r['value']} {r['unit']}' ({where(r)})", "The survey was kept"))
                    self.gap(f"{label(r)} is '{target[at]}' in the survey, but '{' '.join(x for x in (r['value'], r['unit']) if x)}' in {where(r)}", "The two sources disagree", "Find out which one is right")
                continue
            target[at] = value
            self.used.append(best)
            if kind in SOURCED:
                name = f"engineering.{field}" if field in sc.ENGINEERING else field
                source = {"file": r["file"] or "user", "place": r["place"], "method": r["method"], "confidence": best["level"], "checked": v.yes(r["checked"])}
                if sc.is_num(value) and f"{value:g}" != r["value"]:
                    source["as_written"] = f"{r['value']} {r['unit']}".strip()
                self.row(kind, r["item"]).setdefault("value_sources", {})[name] = source
            elif kind == "consumption":
                row = self.row(kind, r["item"])
                row["source"] = row.get("source") or where(r)
        for (kind, _), row in fresh.items():
            name = v.LISTS[kind][0]
            if row not in self.data[name]:
                self.data[name].append(row)

    def finish(self):
        """Links by name become ids, and what the format needs is added openly."""
        d = self.data
        by_name = lambda rows, text: next((r["id"] for r in rows if v.squash(text) in (v.squash(r["id"]), v.squash(r.get("name")))), None)

        def make(kind, text, **more):
            key = re.sub(r"\W+", "-", text).strip("-") or kind
            d[v.LISTS[kind][0]].append({"id": key, "name": text, **more})
            return key
        for z in d["zones"]:
            if z.get("floor"):
                z["floor"] = by_name(d["floors"], z["floor"]) or make("floor", z["floor"])
            else:
                z["floor"] = by_name(d["floors"], "Floor not recorded") or make("floor", "Floor not recorded")
                self.gap(f"Floor of {z.get('name') or z['id']}", "The documents do not say on which floor it is", "Name the floor")
        for r in d["assets"] + d["panels"] + d["devices"]:
            if r.get("zone") and r["zone"] not in {z["id"] for z in d["zones"]}:
                found = by_name(d["zones"], r["zone"])
                if not found:
                    floor = d["floors"][0]["id"] if len(d["floors"]) == 1 else by_name(d["floors"], "Floor not recorded") or make("floor", "Floor not recorded")
                    text = r["zone"]
                    found = make("zone", text, floor=floor)
                    self.gap(f"Room {text}", "It is named in a list, but its floor and size were not found", "Find it on a plan or measure it")
                r["zone"] = found
        for x in d["assets"]:
            x.setdefault("name", x["tag"])
        for x in d["devices"]:
            x.setdefault("description", x["tag"])
            x.setdefault("status", "unknown")
        for x in d["panels"]:
            x.setdefault("status", "unknown")
        for x in d["findings"]:
            x.setdefault("priority", "medium")
        old = [g for g in d["gaps"] if str(g.get("item")).startswith("Values read from documents and not yet confirmed")]
        d["gaps"][:] = [g for g in d["gaps"] if g not in old]
        weak = [u for u in self.used if u["level"] == "medium"]
        if weak:
            self.gap(f"Values read from documents and not yet confirmed: {len(weak)} on {sc.short_tags(dict.fromkeys(u['r']['item'] or 'project' for u in weak))}", "A misread digit can lead to the wrong part", "Compare them with the documents, using the register")
        for doc in self.docs.rows:
            if not doc["read"]:
                self.gap(f"{doc['file']} could not be read", doc["problem"], "Send it in another format")
        files = [doc["file"] for doc in self.docs.rows if any(self.docs.find(u["r"]["file"]) is doc for u in self.used)]
        have = d["project"].get("sources")
        if files and (have is None or isinstance(have, list)):
            d["project"]["sources"] = list(dict.fromkeys([*(have or []), *files]))

    def lookalikes(self):
        """Tags that differ only in signs or zeros, such as P01 and P-1."""
        seen = {}
        for r in self.data["assets"] + self.data["panels"] + self.data["devices"]:
            seen.setdefault(re.sub(r"(?<!\d)0+(?=\d)", "", re.sub(r"[\W_]", "", r["tag"]).lower()), []).append(r["tag"])
        return [t for t in seen.values() if len(t) > 1]


def register(path, m, docs):
    import xlsx_common as x
    wb = x.Workbook()
    ws = wb.active
    ws.title = "To Confirm"
    weak = [(h, "Not used") for h in m.held] + [(u, "Used") for u in m.used if u["level"] == "medium"]
    x.put(ws, 1, 1, "Compare each value with its source. Write OK, or the right value in the same unit, or NO when it is wrong and you do not know the right one.", wrap=False)
    head = ["Row", "Item", "Field", "Value read", "Unit", "Document", "Place", "Quoted words", "Why it needs a look", "Status", "Your answer"]
    x.table(ws, 3, head, [[h["row"] + 2, h["r"]["item"], h["r"]["field"], h["r"]["value"], h["r"]["unit"], h["r"]["file"], h["r"]["place"], h["r"]["quote"], "; ".join(h["why"]) or "read with medium confidence", s, None] for h, s in weak],
            [6, 18, 22, 22, 10, 30, 18, 36, 44, 10, 24])
    for r in range(4, 4 + len(weak)):
        ws.cell(r, 11).fill = x.INPUT
    ws.freeze_panes = "A4"

    def sheet(title, heads, rows, widths):
        ws = wb.create_sheet(title)
        x.table(ws, 1, heads, rows or [["None"]], widths)
        ws.freeze_panes = "A2"
    sheet("Values Used", ["Kind", "Item", "Field", "Value in the survey", "As written", "Document", "Place", "Read from", "Confidence", "Checked by a person"],
          [[u["r"]["kind"], u["r"]["item"], u["r"]["field"], u["value"] if sc.is_num(u["value"]) else str(u["value"])[:300], f"{u['r']['value'][:200]} {u['r']['unit']}".strip(), u["r"]["file"], u["r"]["place"], u["r"]["method"], u["level"], "yes" if v.yes(u["r"]["checked"]) else ""] for u in m.used],
          [12, 20, 24, 26, 26, 34, 20, 14, 12, 12])
    sheet("Conflicts", ["What", "The sources say", "What was done"], [list(c) for c in m.conflicts], [30, 90, 40])
    sheet("Documents", ["Key", "Document", "Read", "Values taken", "Problem or note"],
          [[d["key"], d["file"], "yes" if d["read"] else "NO", sum(docs.find(e["r"]["file"]) is d for e in m.used), d["problem"] or "; ".join(d["notes"])] for d in docs.rows], [8, 44, 8, 12, 110])
    for ws in wb.worksheets:
        x.page(ws)
    wb.save(path)


def answers(path, book):
    from openpyxl import load_workbook
    rows, n, no = v.read(path), 0, 0
    for r in load_workbook(book)["To Confirm"].iter_rows(min_row=4, values_only=True):
        said = "" if len(r) < 11 or r[10] is None else str(int(r[10]) if isinstance(r[10], float) and r[10].is_integer() else r[10]).strip()
        if not said:
            continue
        i = int(r[0]) - 2
        if not (0 <= i < len(rows)) or (rows[i]["item"], rows[i]["field"], rows[i]["value"]) != tuple(str(c or "") for c in r[1:4]):
            raise SystemExit(f"Row {r[0]} of the register no longer fits {path}. Make a new register first")
        if said.lower() in ("no", "wrong"):
            rows[i].update(confidence="low", checked="", unclear="a person says it is wrong")
            no += 1
            continue
        if said.lower() not in ("ok", "yes", "correct", "right"):
            rows[i].update(value=said, quote="")
        rows[i]["checked"] = "yes"
        n += 1
    v.write(path, rows)
    print(f"{n} value(s) confirmed or corrected, {no} marked wrong in {path}. Now make the survey again")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("values")
    ap.add_argument("output", nargs="?")
    ap.add_argument("--survey", help="survey.json to add to")
    ap.add_argument("--name", default="Site survey")
    ap.add_argument("--register", help="Excel list of every value, its source and what to confirm")
    ap.add_argument("--answers", help="a register with answers, to take into values.csv")
    a = ap.parse_args()
    if a.answers:
        return answers(a.values, a.answers)
    if not a.output:
        ap.error("name the survey file to write")
    if a.survey and pathlib.Path(a.survey).resolve() == pathlib.Path(a.output).resolve():
        ap.error("write to a new file, so the original survey stays as recorded")
    docs, rows = v.Documents(pathlib.Path(a.values).resolve().parent / "documents.json"), v.read(a.values)
    bad = v.mistakes(rows, docs)
    if bad:
        raise SystemExit("\n".join(f"ERROR   {b}" for b in bad))
    data = sc.load(a.survey) if a.survey else {"project": {"name": a.name}, "design": {}, **{k: [] for k in sc.LISTS}}
    m = Merge(data, docs)
    m.placeholder = a.name if not a.survey else None
    m.run(rows)
    m.finish()
    if a.register:
        register(a.register, m, docs)
    sc.report_checks(data)
    pathlib.Path(a.output).write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {a.output}: {m.new} new item(s), {len(m.used)} value(s) used, {len(m.held)} held back, {len(m.conflicts)} conflict(s), {len(data['gaps'])} gap(s)")
    for what, seen, done in m.conflicts[:12]:
        print(f"CONFLICT {what}: {seen}. {done}")
    for h in m.held[:12]:
        print(f"HELD    {label(h['r'])} = {h['r']['value']} {h['r']['unit']}: {'; '.join(h['why'])}")
    for tags in m.lookalikes():
        print(f"SAME?   {' and '.join(tags)} may be one item with two spellings")
    idle = [d["file"] for d in docs.rows if d["read"] and not any(docs.find(r["file"]) is d for r in rows)]
    if idle:
        print(f"NOTE    nothing was taken from: {', '.join(idle[:10])}")


if __name__ == "__main__":
    main()
