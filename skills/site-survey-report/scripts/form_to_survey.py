#!/usr/bin/env python3
"""Turn files from the phone survey form into survey.json with a photos folder.

Usage: python3 form_to_survey.py FORM_FILE ... OUTPUT_FOLDER
Several files can be the parts of one survey, or the surveys of several people at the same site.
"""
import argparse
import base64
import json
import pathlib
import re
import sys

import survey_common as sc
from survey_checklist import REFS, site_types


def number(v):
    m = re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*(?:m|metres?|meters?)?\s*", str(v or ""))
    return float(m[1].replace(",", ".")) if m else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("files", nargs="+")
    ap.add_argument("output", help="new folder")
    a = ap.parse_args()
    out = pathlib.Path(a.output)
    if (out / "survey.json").exists():
        ap.error(f"{out / 'survey.json'} already exists. Name a new folder, so that nothing is overwritten")
    forms = {}
    for f in a.files:
        try:
            d = json.loads(pathlib.Path(f).read_text(encoding="utf-8-sig"))
            assert d["form"] == "site-survey-form"
            form = forms.setdefault(d["state"]["id"], {"state": d["state"], "photos": {}, "parts": set(), "of": d["parts"], "file": pathlib.Path(f).name})
        except (OSError, ValueError, KeyError, TypeError, AssertionError):
            sys.exit(f"{f} is not a file from the survey form")
        form["photos"].update(d["photos"])
        form["parts"].add(d["part"])
    data = {"project": {}, "design": {"assumptions": ["Tags from the phone form are temporary"]}, **{k: [] for k in sc.LISTS}}
    floors, rooms, used, answers, photos, lost = {}, {}, {}, [], 0, 0
    industry = (REFS / "industries.md").read_text(encoding="utf-8")
    people = []

    def gap(item, action, owner="Surveyor", why="It was not recorded on site"):
        data["gaps"].append({"item": item, "why_it_matters": why, "action": action, "owner": owner or "Surveyor"})

    for form in forms.values():
        s, who = form["state"], str(form["state"]["project"].get("surveyor") or "").strip()
        if len(form["parts"]) < form["of"]:
            print(f"WARNING {form['file']}: only {len(form['parts'])} of {form['of']} files were given, so photos are missing")
        p = {k: v for k, v in s["project"].items() if isinstance(v, str) and v.strip()}
        if who and who not in people:
            people.append(who)
        for k in ("site_subtype", "survey_date"):
            if p.get(k):
                data["project"].setdefault(k, p[k])
        if p.get("name"):
            data["project"].setdefault("site", p["name"])
        if p.get("summary"):
            data["project"].setdefault("objectives", p["summary"])
        local = {}
        for f in s["floors"]:
            key = (str(f.get("building") or "").strip().lower(), str(f.get("name") or "Floor").strip().lower())
            if key not in floors:
                floors[key] = {k: v for k, v in {"id": f"F{len(floors) + 1}", "name": f.get("name") or "Floor", "building": f.get("building"), "height_m": number(f.get("height_m"))}.items() if v}
                data["floors"].append(floors[key])
            local[f["id"]] = floors[key]["id"]
        place = {}
        for r in s["rooms"]:
            key = (local.get(r["floor"]) or data["floors"][0]["id"], str(r.get("name") or "Room").strip().lower())
            if key not in rooms:
                rooms[key] = {"id": f"Z{len(rooms) + 1:02}", "floor": key[0], "name": r.get("name") or "Room"}
                data["zones"].append(rooms[key])
            for k in ("length_m", "width_m"):
                if number(r.get(k)) and not rooms[key].get(k):
                    rooms[key][k] = number(r[k])
            place[r["id"]] = rooms[key]
        for i in s["items"]:
            i = {k: v.strip() if isinstance(v, str) else v for k, v in i.items()}
            kind, zone = i["kind"], place.get(i.get("room"))
            name = i.get("name") or {"equipment": "Equipment", "existing": "Existing meter", "wanted": "New meter or sensor", "panel": "Panel"}.get(kind, "")
            tag = i.get("tag") or ""
            if kind in ("equipment", "existing", "wanted", "panel"):
                base, n = tag or f"{kind[:2].upper()}-01", 1
                tag = base
                while tag in used:
                    n += 1
                    tag = f"{base}-{chr(64 + n)}" if n < 27 else f"{base}-{n}"
                if n > 1:
                    gap(f"{base} and {tag}: the same tag was given twice", "Check whether this is one item seen twice, or two items", why="An item counted twice is bought twice")
                used[tag] = True
            pictures = []
            for q, pid in enumerate(i.get("photos") or [], 1):
                raw = form["photos"].get(pid)
                if not raw or not str(raw).startswith("data:image/jpeg;base64,"):
                    lost += 1
                    continue
                photos += 1
                file = f"photos/{re.sub(r'[^A-Za-z0-9-]+', '-', tag or kind)}-{photos:03}.jpg"
                (out / "photos").mkdir(parents=True, exist_ok=True)
                (out / file).write_bytes(base64.b64decode(raw.split(",", 1)[1]))
                pictures.append({"file": file, "caption": name[:80]})
            if kind not in ("panel", "question") and not i.get("system"):
                gap(f"System of {tag or name or 'a finding'}", "Say whether it is electrical, water, HVAC or air quality", why="It is listed under other until then")
            row = {"tag": tag, "system": i.get("system") or "other", "zone": zone and zone["id"], "notes": i.get("notes"), "photos": pictures}
            if kind == "equipment":
                yes = {"yes": True, "no": False}.get(i.get("monitor"))
                row.update(name=name, rating=i.get("rating"), make=i.get("make"), model=i.get("model"), integration=i.get("integration"), condition=i.get("condition") or "unknown", monitor=yes)
                target = data["assets"]
            elif kind == "existing":
                row.update(description=name if re.search(r"meter|sensor", name, re.I) else f"Meter: {name}", status="existing", make=i.get("make"), model=i.get("model"), protocol=i.get("protocol"), existing_condition=i.get("existing_condition"))
                if i.get("reading"):
                    row["notes"] = ". ".join(x for x in (row["notes"], f"Reading on site: {i['reading']}") if x)
                target = data["devices"]
            elif kind == "wanted":
                row.update(description=name, status="new", spec=i.get("size"), purpose=i.get("purpose"), priority=i.get("priority"))
                metres = number(i.get("cable"))
                if metres is not None:
                    row["cable"] = {"type": "To be chosen", "length_m": metres}
                elif i.get("cable"):
                    row["notes"] = ". ".join(x for x in (row["notes"], f"Cable: {i['cable']}") if x)
                if i.get("straight"):
                    row["notes"] = ". ".join(x for x in (row["notes"], f"Straight pipe: {i['straight']}") if x)
                target = data["devices"]
            elif kind == "panel":
                row.pop("system")
                row.pop("photos")
                row.update(name=name, status=i.get("status") or "new", spare_space=i.get("spare_space"), power_available={"yes": True, "no": False}.get(i.get("power")))
                if i.get("network"):
                    row["notes"] = ". ".join(x for x in (row["notes"], f"Network: {i['network']}") if x)
                target = data["panels"]
            elif kind == "problem":
                row = {"system": i.get("system") or "other", "location": zone["name"] if zone else None, "observation": name or "See photo", "evidence": f"Seen by {who}" if who else "Seen on site",
                       "priority": i.get("priority") or "medium", "recommendation": i.get("recommendation"), "photos": pictures}
                target = data["findings"]
            else:
                gap(name or "Open question", "Ask", i.get("owner"))
                continue
            target.append({k: v for k, v in row.items() if v not in (None, "", [])})
        answers += [(who, q, v) for q, v in (s.get("checks") or {}).items() if v.get("answer") or v.get("done")]
    pr = data["project"]
    pr["name"] = f"{pr.get('site') or 'Site'} survey"
    kind = pr.get("site_subtype") or ""
    pr["site_type"] = "hospital" if re.match(r"hospital|clinic", kind, re.I) else "manufacturing" if kind and f"| {kind} |" in industry else "real_estate" if kind in site_types() else "other"
    if people:
        pr["surveyor"] = ", ".join(people)
    out.mkdir(parents=True, exist_ok=True)
    (out / "survey.json").write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    if answers:
        lines = ["# Checklist answers from the phone form", "", "Work these into survey.json. They are not in it yet.", ""]
        lines += [f"- {q}: {v.get('answer') or 'seen, no remark'}{f' ({who})' if who and len(people) > 1 else ''}" for who, q, v in answers]
        (out / "checklist-answers.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    sc.report_checks(sc.load(str(out / "survey.json")))
    if lost:
        print(f"WARNING {lost} photo(s) are not in the files")
    print(f"Wrote {out / 'survey.json'}: {len(data['assets'])} equipment, {len(data['devices'])} meters and sensors, {len(data['panels'])} panels, {len(data['findings'])} findings, {len(data['gaps'])} gaps, {photos} photos")
    if answers:
        print(f"Wrote {out / 'checklist-answers.md'}: {len(answers)} answers to work in")


if __name__ == "__main__":
    main()
