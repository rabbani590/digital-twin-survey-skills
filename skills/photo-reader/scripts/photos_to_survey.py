#!/usr/bin/env python3
"""Put what was read from photos into the survey. Fills blanks only: a value that differs becomes a gap, never a silent change.

Usage: python3 photos_to_survey.py work/photos.csv survey-new.json [--survey survey.json] [--name "Site name"] [--list equipment.xlsx]
"""
import argparse
import csv
import json
import os
import pathlib
import re
import sys

import survey_common as sc

SHOWS = ("nameplate", "equipment", "meter", "panel", "room", "finding", "skip", "")
DISPLAY = ("", "working", "dead", "fault")
PREFIX = {"pump": "P", "chiller": "CH", "tank": "TK", "ahu": "AHU", "fan": "FN", "panel": "PNL", "boiler": "BL", "compressor": "AC", "cooling_tower": "CT", "transformer": "TR", "generator": "DG", "ups": "UPS"}


def same(a, b):
    return re.sub(r"[\W_]+", "", str(a)).lower() == re.sub(r"[\W_]+", "", str(b)).lower()


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("photos")
    ap.add_argument("output")
    ap.add_argument("--survey", help="survey.json to add to")
    ap.add_argument("--name", default="Site survey", help="project name for a new survey")
    ap.add_argument("--list", help="also write an Excel equipment list")
    a = ap.parse_args()
    source, out = pathlib.Path(a.photos).resolve(), pathlib.Path(a.output).resolve()
    if a.survey and pathlib.Path(a.survey).resolve() == out:
        ap.error("write to a new file, so the original survey stays as recorded")
    data = sc.load(a.survey) if a.survey else {"project": {"name": a.name}, "design": {}, **{k: [] for k in sc.LISTS}}
    with source.open(encoding="utf-8-sig", newline="") as f:
        rows = [{k: (v or "").strip() for k, v in r.items() if k} for r in csv.DictReader(f)]
    bad = []
    zones = {z["id"]: z["id"] for z in data["zones"]} | {str(z.get("name")).lower(): z["id"] for z in data["zones"]}
    for i, r in enumerate(rows, 2):
        if r.get("shows", "").lower() not in SHOWS:
            bad.append(f"row {i}: shows must be one of {', '.join(s for s in SHOWS if s)}")
        if r.get("display", "").lower() not in DISPLAY:
            bad.append(f"row {i}: display must be working, dead or fault")
        if r.get("system") and r["system"] not in sc.SYSTEMS:
            bad.append(f"row {i}: system must be one of {', '.join(sc.SYSTEMS)}")
    if bad:
        sys.exit("\n".join(f"ERROR   {b}" for b in bad))
    assets, devices = sc.index(data["assets"]), sc.index(data["devices"])
    used = set(assets) | set(devices) | {p["tag"] for p in data["panels"]}
    listing, unread, added, filled = [], 0, 0, 0

    def gap(item, why, action):
        g = {"item": item, "why_it_matters": why, "action": action, "owner": "Surveyor"}
        if g not in data["gaps"]:
            data["gaps"].append(g)

    def new_tag(prefix):
        n = 1
        while f"{prefix}-{n:02}" in used:
            n += 1
        return f"{prefix}-{n:02}"

    def zone_of(text):
        if not text:
            return None
        if text.lower() not in zones and text not in zones:
            if not data["floors"]:
                data["floors"].append({"id": "F1", "name": "Floor not recorded"})
                gap("Floors", "The photos do not show which floor a room is on", "Name the floors")
            key = re.sub(r"\W+", "-", text).strip("-") or "room"
            data["zones"].append({"id": key, "floor": data["floors"][0]["id"], "name": text})
            zones.update({key: key, text.lower(): key})
            if len(data["floors"]) > 1:
                gap(f"Floor of {text}", "It was put on the first floor of the list, because the photo does not say", "Confirm the floor")
        return zones.get(text) or zones[text.lower()]

    for r in rows:
        shows, tag = r.get("shows", "").lower(), r.get("tag", "")
        if not shows:
            unread += 1
            continue
        if shows == "skip":
            continue
        photo = None
        if r.get("private", "").lower() not in ("yes", "y", "true"):
            photo = {"file": pathlib.Path(os.path.relpath(source.parent / r["file"], out.parent)).as_posix(), "caption": r.get("caption") or r.get("name") or shows.capitalize()}
        item = None
        if shows in ("nameplate", "equipment", "panel", "meter"):
            rows_of = devices if shows == "meter" else assets
            if tag in used and tag not in rows_of:  # a photo of a meter that the survey lists as equipment, or the other way round
                rows_of = assets if tag in assets else devices if tag in devices else rows_of
            if tag in rows_of:
                item = rows_of[tag]
            elif tag in used:
                gap(f"Photo {r['file']} of {tag}", "This tag belongs to a control panel in the survey", "Check the tag")
                continue
            else:
                kind = (r.get("type") or ("panel" if shows == "panel" else "")).lower().replace(" ", "_")
                made = not tag
                tag = tag or new_tag("MT" if shows == "meter" else PREFIX.get(kind, "EQ"))
                used.add(tag)
                item = {"tag": tag, "system": r.get("system") or ("electrical" if shows == "panel" else "other"), "zone": zone_of(r.get("zone"))}
                if shows == "meter":
                    item.update(description=r.get("name") or "Existing meter", status="existing")
                else:
                    item.update(name=r.get("name") or "Equipment seen in a photo", type=kind or None)
                item = {k: v for k, v in item.items() if v}
                rows_of[tag] = item
                (data["devices"] if shows == "meter" else data["assets"]).append(item)
                added += 1
                if made:
                    note = "Tags made from photos are temporary"
                    if note not in data["design"].setdefault("assumptions", []):
                        data["design"]["assumptions"].append(note)
            is_device = tag in devices
            for column, field in (("make", "make"), ("model", "model"), ("rating", "spec" if is_device else "rating")):
                value = r.get(column)
                if not value:
                    continue
                if not item.get(field):
                    item[field] = value
                    filled += 1
                elif not same(item[field], value):
                    gap(f"{tag}: {column} is '{item[field]}' in the survey, but '{value}' on the photo", "The two sources disagree", f"Check the nameplate ({r['file']})")
            if r.get("display"):
                item["existing_condition"] = {"working": "Display working", "dead": "Display dead on the photo", "fault": "Display shows a fault"}[r["display"].lower()]
            if r.get("reading"):
                item["notes"] = ". ".join(x for x in (item.get("notes"), f"Reading on the photo: {r['reading']}") if x)
            if r.get("unclear"):
                gap(f"{tag}: not readable on the photo: {r['unclear']}", "The value is needed to choose or connect equipment", f"Take a new photo, or read it on site ({r['file']})")
            if photo and not is_device:
                item.setdefault("photos", []).append(photo)
            listing.append([tag, item.get("name") or item.get("description"), r.get("type"), r.get("zone"), r.get("make"), r.get("model"), r.get("rating"), r.get("reading"), r.get("display"), r.get("unclear"), r["file"]])
        if r.get("finding") or shows == "finding":
            data["findings"].append({k: v for k, v in {"system": r.get("system") or (item or {}).get("system") or "other", "location": ", ".join(x for x in (r.get("zone"), tag) if x) or "Place not recorded",
                                                      "observation": r.get("finding") or r.get("caption") or "See photo", "evidence": f"Photo {pathlib.Path(r['file']).name}", "priority": "medium",
                                                      "photos": [photo] if photo else None}.items() if v})
        elif shows == "room":
            zone_of(r.get("zone"))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    sc.report_checks(data)
    print(f"Wrote {out.name}: {added} new item(s), {filled} value(s) filled in, {len(data['gaps'])} gap(s), {len(data['findings'])} finding(s)")
    if unread:
        print(f"NOTE    {unread} photo(s) have no 'shows' value yet, so they were left out")
    if a.list:
        from openpyxl import Workbook
        from openpyxl.styles import Font
        wb = Workbook()
        ws = wb.active
        ws.title = "Equipment from photos"
        head = ["Tag", "Name", "Type", "Room", "Make", "Model", "Rating", "Reading", "Display", "Not readable", "Photo"]
        for row in [head, *listing]:
            ws.append([None if v is None else str(v) for v in row])
        for row in ws.iter_rows():
            for c in row:
                if c.value is not None:
                    c.data_type = "s"
        for c, w in zip(ws[1], (12, 28, 14, 20, 16, 20, 24, 16, 10, 34, 34)):
            c.font = Font(bold=True)
            ws.column_dimensions[c.column_letter].width = w
        ws.freeze_panes = "B2"
        wb.save(a.list)
        print(f"Wrote {a.list}: {len(listing)} row(s)")


if __name__ == "__main__":
    main()
