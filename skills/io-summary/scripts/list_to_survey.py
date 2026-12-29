#!/usr/bin/env python3
"""Turn a simple equipment list (CSV) into survey.json, one entry per physical item.

Usage: python3 list_to_survey.py equipment.csv survey.json --project "Site name" [--site-type hospital] [--panel DDC-01]

Columns: name (required), quantity, tag, type, system, floor, zone, rating, condition, monitor (yes or no), notes, source.
"source" holds the words from the original notes, so that a person can check the reading.
A blank or unclear quantity is counted as 1 and listed as a survey gap.
"""
import argparse
import csv
import json
import os
import pathlib
import re
import sys

import suggest_points as sp
import survey_common as sc

KNOWN = ("name", "quantity", "tag", "type", "system", "floor", "zone", "rating", "condition", "monitor", "notes", "source")
SYSTEM_WORDS = {"electric": "electrical", "electricity": "electrical", "power": "electrical", "plumbing": "water",
                "ac": "hvac", "cooling": "hvac", "air quality": "air_quality", "iaq": "air_quality"}
MAX_ITEMS = 500  # a larger quantity is more likely a rating or a typing slip


def slug(text):
    return re.sub(r"[^A-Z0-9]+", "-", str(text).upper()).strip("-")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("list")
    ap.add_argument("output")
    ap.add_argument("--project", default="Untitled site")
    ap.add_argument("--site-type", default="other", choices=("hospital", "manufacturing", "real_estate", "other"))
    ap.add_argument("--panel", action="append", default=[], help="tag of a planned panel; repeat for several")
    a = ap.parse_args()
    if os.path.exists(a.output):
        ap.error(f"{a.output} exists; choose a new name so that no survey is overwritten")
    try:
        with open(a.list, encoding="utf-8-sig", newline="") as f:
            rows = [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items() if isinstance(v, (str, type(None)))}
                    for r in csv.DictReader(f)]
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        sys.exit(f"Cannot read {a.list}: {e}")
    if not rows or "name" not in rows[0]:
        sys.exit("The list needs a header row with a 'name' column, and at least one item.")
    unknown = [k for k in rows[0] if k and k not in KNOWN]
    if unknown:
        print(f"Ignored columns: {', '.join(unknown)}", file=sys.stderr)

    types, names = sp.load_templates()
    data = {"project": {"name": a.project, "site_type": a.site_type}, "design": {}, "floors": [], "zones": [], "assets": [],
            "panels": [{"tag": t, "name": "Planned panel", "status": "new"} for t in a.panel],
            "devices": [], "points": [], "findings": [], "gaps": []}
    floors, zones, used = {}, {}, {slug(t) for t in a.panel}
    given = {slug(r["tag"]) for r in rows if r.get("tag")}

    def gap(item, why, action):
        data["gaps"].append({"item": item, "why_it_matters": why, "action": action, "owner": "Surveyor"})

    def place(floor, zone):
        if not (floor or zone):
            return None
        fid = slug(floor or "floor not recorded")
        if fid not in floors:
            floors[fid] = {"id": fid, "name": floor or "Floor not recorded"}
        zid = f"{fid}-{slug(zone or 'general')}"
        if zid not in zones:
            zones[zid] = {"id": zid, "floor": fid, "name": zone or "General"}
        return zid

    for line, r in enumerate(rows, 2):
        name = r.get("name", "")
        if not name:
            if any(r.values()):
                sys.exit(f"Line {line}: the item has no name")
            continue
        text = r.get("quantity", "")
        clear = re.fullmatch(r"\d+", text)
        n = int(text) if clear else 1
        if n > MAX_ITEMS:
            sys.exit(f"Line {line}: quantity {n} for '{name}' looks wrong. The limit is {MAX_ITEMS} per line.")
        if clear and n == 0:
            continue
        system = r.get("system", "").lower()
        system = SYSTEM_WORDS.get(system, system.replace(" ", "_"))
        key = sp.find_type(names, system, name, r.get("type"))
        if not system and key:
            system = types[key]["system"]
        if system and system not in sc.SYSTEMS:
            sys.exit(f"Line {line}: unknown system '{r['system']}' (use {', '.join(sc.SYSTEMS)})")
        word = r.get("monitor", "").lower()
        if word not in ("", "yes", "y", "true", "no", "n", "false"):
            sys.exit(f"Line {line}: monitor must be yes, no or blank, not '{word}'")
        monitor = word[0] in "yt" if word else None
        base = slug(r.get("tag") or name)
        zone = place(r.get("floor"), r.get("zone"))
        number = 0
        for i in range(n):
            tag = base
            if n > 1 or tag in used or (not r.get("tag") and tag in given):
                number += 1
                while f"{base}-{number:02d}" in used or f"{base}-{number:02d}" in given:
                    number += 1
                tag = f"{base}-{number:02d}"
            used.add(tag)
            asset = {"tag": tag, "name": name if n == 1 else f"{name} {i + 1}"}
            for field, value in (("system", system), ("type", r.get("type") or key), ("zone", zone), ("rating", r.get("rating"))):
                if value:
                    asset[field] = value
            condition = r.get("condition", "").lower()
            asset["condition"] = condition if condition in ("good", "fair", "poor") else "unknown"
            if monitor is not None:
                asset["monitor"] = monitor
            notes = [r.get("notes", ""), f"Source: {r['source']}" if r.get("source") else ""]
            if any(notes):
                asset["notes"] = ". ".join(x for x in notes if x)
            data["assets"].append(asset)
        if not clear:
            said = f"'{text}' in the notes" if text else "not recorded"
            gap(f"Quantity of {name} ({said})", "Counted as 1, so the IO count may be too low", "Confirm the number on site")
    if not data["assets"]:
        sys.exit("The list has no items.")
    data["floors"], data["zones"] = list(floors.values()), list(zones.values())
    if not a.panel:
        gap("Panel positions", "Modules and cable lengths depend on where the panels are", "Choose panel locations on site")
    errors, _ = sc.check(data)
    if errors:
        sys.exit("Cannot build the survey: " + "; ".join(errors))
    out = pathlib.Path(a.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {out}: {len(data['assets'])} items from {len(rows)} lines, {len(data['gaps'])} gap(s)")


if __name__ == "__main__":
    main()
