#!/usr/bin/env python3
"""Put what was read from photos into the survey. Fills blanks only: a value that differs becomes a gap, never a silent change.

Usage: python3 photos_to_survey.py work/photos.csv survey-new.json [--survey survey.json] [--name "Site name"] [--list equipment.xlsx]
A value read with low confidence is not written. It becomes a gap until a person confirms it (see photo_check.py).
"""
import argparse
import json
import os
import pathlib
import re
import sys

import photo_common as pc
import survey_common as sc

SHOWS = ("nameplate", "equipment", "meter", "sensor", "panel", "room", "finding", "skip", "")
ITEMS = ("nameplate", "equipment", "meter", "sensor", "panel")
DISPLAY = {"": None, "working": "Display working", "dead": "Display dead on the photo", "fault": "Display shows a fault"}
TYPES, SHORT = pc.TYPES["types"], pc.TYPES["short_words"]
RANK = {"checked": 3, "high": 2, "medium": 1, "low": 0}


def same(a, b):
    return pc.words(a) == pc.words(b)


def mistakes(rows):
    bad = []
    for i, r in enumerate(rows, 2):
        if r.get("shows", "").lower() not in SHOWS:
            bad.append(f"row {i}: shows must be one of {', '.join(s for s in SHOWS if s)}")
        if r.get("display", "").lower() not in DISPLAY:
            bad.append(f"row {i}: display must be working, dead or fault")
        if r.get("system") and r["system"] not in sc.SYSTEMS:
            bad.append(f"row {i}: system must be one of {', '.join(sc.SYSTEMS)}")
        if r.get("priority", "").lower() not in ("", "high", "medium", "low"):
            bad.append(f"row {i}: priority must be high, medium or low")
        if pc.stated(r)[1]:
            bad.append(f"row {i}: confidence must be high, medium or low, or per value such as 'high; model=low'")
    return bad + pc.resolve(rows)[1]


class Survey:
    """The survey while photos are added to it."""

    def __init__(self, data):
        self.data = data
        self.assets, self.devices = sc.index(data["assets"]), sc.index(data["devices"])
        self.panels = {p["tag"] for p in data["panels"] if p.get("tag")}

    def gap(self, item, why, action):
        g = {"item": item, "why_it_matters": why, "action": action, "owner": "Surveyor"}
        if g not in self.data["gaps"]:
            self.data["gaps"].append(g)

    def used(self):
        return {*self.assets, *self.devices, *self.panels}

    def new_tag(self, prefix, taken):
        n, used = 1, self.used() | taken
        while f"{prefix}-{n:02}" in used:
            n += 1
        return f"{prefix}-{n:02}"

    def floor(self, text):
        for f in self.data["floors"]:
            if same(text, f.get("id")) or same(text, f.get("name")):
                return f["id"]
        key = re.sub(r"\W+", "-", text).strip("-") or "floor"
        self.data["floors"].append({"id": key, "name": text})
        return key

    def zone(self, text, floor):
        """The id of a room. Two floors can both have an electrical room, so the floor decides when it is known."""
        if not text:
            return None
        zones = self.data["zones"]
        found = [z for z in zones if z["id"] == text] or [z for z in zones if same(text, z["id"]) or same(text, z.get("name"))]
        if floor:
            level = self.floor(floor)
            on = [z for z in found if z.get("floor") == level]
            if on:
                return on[0]["id"]
        elif found:
            if len(found) > 1:
                self.gap(f"Floor of {text}", "More than one floor has a room with this name, and the photo does not say which", "Confirm the floor")
            return found[0]["id"]
        else:
            if not self.data["floors"]:
                self.data["floors"].append({"id": "F1", "name": "Floor not recorded"})
                self.gap("Floors", "The photos do not show which floor a room is on", "Name the floors")
            level = self.data["floors"][0]["id"]
            if len(self.data["floors"]) > 1:
                self.gap(f"Floor of {text}", "It was put on the first floor of the list, because the photo does not say", "Confirm the floor")
        ids, stem, n = {z["id"] for z in zones}, re.sub(r"\W+", "-", text).strip("-") or "room", 2
        key = stem if stem not in ids else f"{level}-{stem}"
        while key in ids:
            key, n = f"{level}-{stem}-{n}", n + 1
        zones.append({"id": key, "floor": level, "name": text})
        return key

    def add(self, tag, r, device):
        kind = kind_of(r)
        item = {"tag": tag, "system": r.get("system") or TYPES.get(kind, {}).get("system") or ("electrical" if r["shows"] == "panel" else "other")}
        words = r.get("name") or (kind.replace("_", " ").capitalize() if kind in TYPES else "")
        if device:
            item.update(description=words or "Existing meter", status="existing")
            self.devices[tag] = item
            self.data["devices"].append(item)
        else:
            item["name"] = words or "Equipment seen in a photo"
            self.assets[tag] = item
            self.data["assets"].append(item)
        return item


def kind_of(r):
    """The type, unless the reader was not sure what the machine is."""
    if r.get("type") and pc.judge(r, "type")[0] == "low":
        return ""
    return (r.get("type") or ("panel" if r["shows"] == "panel" else "")).lower().replace(" ", "_").replace("-", "_")


def is_device(r):
    return r["shows"] in ("meter", "sensor") or bool(TYPES.get(kind_of(r), {}).get("device"))


def add_once(row, key, value):
    if value not in row.setdefault(key, []):
        row[key].append(value)


def merge(data, rows, source, out):
    s = Survey(data)
    copies, _ = pc.resolve(rows)
    places, made, count = [None] * len(rows), set(), {"new": 0, "filled": 0, "unread": 0}
    reserved = {r["tag"] for r in rows if r.get("tag")}
    serials = {}  # (serial): [(make, tag)], to see that two photos show one machine

    def serial_of(r):
        ok = len(pc.words(r.get("serial"))) >= 4 and pc.judge(r, "serial")[0] != "low"
        return pc.words(r["serial"]) if ok else None

    def path_of(r):
        return pathlib.Path(os.path.relpath(source.parent / r["file"], out.parent)).as_posix()

    def know(serial, make, tag):
        if (make, tag) not in serials.setdefault(serial, []):
            serials[serial].append((make, tag))

    for x in data["assets"] + data["devices"]:
        if len(pc.words(x.get("serial"))) >= 4:
            know(pc.words(x["serial"]), pc.words(x.get("make")), x.get("tag"))
    for r in rows:
        r["shows"] = r.get("shows", "").lower()
    active = [i for i, r in enumerate(rows) if i not in copies and r["shows"] not in ("", "skip")]
    for i in active:
        if rows[i].get("tag") and serial_of(rows[i]) and pc.judge(rows[i], "tag")[0] != "low":
            know(serial_of(rows[i]), pc.words(rows[i].get("make")), rows[i]["tag"])

    seen = {}  # tag: [row numbers]
    for i, r in enumerate(rows):
        name = pathlib.PurePosixPath(r.get("file", "")).name
        if i in copies:
            places[i] = f"Not used: repeats {rows[copies[i]].get('original') or rows[copies[i]]['file']}"
        elif not r["shows"]:
            count["unread"] += 1
            places[i] = "Not used: not read yet"
        elif r["shows"] == "skip":
            places[i] = "Not used: skipped by the reader"
        if places[i] or r["shows"] not in ITEMS:
            continue
        if r.get("tag") and pc.judge(r, "tag")[0] == "low":
            places[i] = f"Waiting: tag '{r['tag']}' is not certain"
            s.gap(f"Photo {name} may show {r['tag']}", "The tag could not be read with certainty, so nothing from this photo was used", "Confirm the tag")
            continue
        if not r.get("tag"):
            serial, make = serial_of(r), pc.words(r.get("make"))
            match = {t for m, t in serials.get(serial, []) if serial and (not m or not make or m == make)}
            if len(match) == 1:
                r["tag"] = match.pop()
            else:
                kind = kind_of(r)
                r["tag"] = s.new_tag(TYPES.get(kind, {}).get("prefix") or SHORT.get(kind) or ("MT" if is_device(r) else "EQ"), reserved)
                reserved.add(r["tag"])
                r["made_tag"] = r["tag"]
                if serial:
                    know(serial, make, r["tag"])
            made.add(i)
        if r["tag"] == r.get("made_tag"):
            data["design"]["assumptions"] = data["design"].get("assumptions") or []
            add_once(data["design"], "assumptions", "Tags made from photos are temporary")
        if r["tag"] in s.panels:
            places[i] = f"Not used: {r['tag']} is a control panel in the survey"
            s.gap(f"Photo {r['file']} of {r['tag']}", "This tag belongs to a control panel in the survey", "Check the tag")
            continue
        seen.setdefault(r["tag"], []).append(i)

    for serial, known in serials.items():
        for a in range(len(known)):
            for b in known[a + 1:]:
                if known[a][1] != b[1] and (not known[a][0] or not b[0] or known[a][0] == b[0]) and ({known[a][1], b[1]} & set(seen)):
                    s.gap(f"{known[a][1]} and {b[1]} have the same serial number", "One machine may be in the list twice", "Check both nameplates")

    waiting, unconfirmed, listing = [], {}, []
    for tag, numbers in seen.items():
        # A plate says best what a machine is, and a wide photo where it is
        lead = min(numbers, key=lambda i: (not kind_of(rows[i]), i))
        item = s.assets.get(tag) or s.devices.get(tag)
        if not item:
            item = s.add(tag, rows[lead], any(is_device(rows[i]) for i in numbers))
            count["new"] += 1
        device = tag in s.devices
        for i in numbers:
            if rows[i].get("zone") and not item.get("zone"):
                item["zone"] = s.zone(rows[i]["zone"], rows[i].get("floor"))
        fields = {"make": "make", "model": "model", "serial": "serial", "rating": "spec" if device else "rating", **({} if device else {"type": "type"})}
        for column, field in fields.items():
            found = []
            for i in numbers:
                value = kind_of(rows[i]) if column == "type" else rows[i].get(column)
                if column == "type" and rows[i].get("type") and not value:
                    value = rows[i]["type"]
                if not value:
                    continue
                level = "checked" if column in pc.parts(rows[i].get("checked")) else pc.judge(rows[i], column)[0]
                found.append((RANK[level], i, value, level))
                if level == "low":
                    waiting.append((tag, column, value, i))
                    s.gap(f"{tag}: {column} was read as '{value}', but this is not certain", "The value was not used", f"Confirm it with the check sheet, or read it on site ({rows[i]['file']})")
            found = [f for f in found if f[0]]
            if not found:
                continue
            best = [f for f in found if f[0] == max(x[0] for x in found)]
            if item.get(field):
                for v, i in {pc.words(f[2]): (f[2], f[1]) for f in reversed(found)}.values():
                    if not same(item[field], v) and column != "type":
                        s.gap(f"{tag}: {column} is '{item[field]}' in the survey, but '{v}' on the photo", "The two sources disagree", f"Check the nameplate ({rows[i]['file']})")
                continue
            others = list(dict.fromkeys(pc.words(f[2]) for f in found))
            if len(others) > 1:
                shown = {pc.words(f[2]): f for f in reversed(found)}
                text = " and ".join(f"'{shown[o][2]}' ({rows[shown[o][1]]['file']})" for o in others)
                s.gap(f"{tag}: the photos show different values for {column}: {text}", "Two machines may share one tag, or one value was misread", "Check the nameplate and the tag")
                if len({pc.words(f[2]) for f in best}) > 1:
                    continue  # nothing says which one is right
            _, i, value, level = best[0]
            item[field] = value
            count["filled"] += 1
            item.setdefault("photo_values", {})[field] = {"photo": path_of(rows[i]), "confidence": "high" if level == "checked" else level, "checked": level == "checked"}
            if level == "medium":
                unconfirmed.setdefault(tag, []).append(column)
            if device and column == "rating" and not item.get("power_w"):
                watts = set(pc.amounts(value, "W"))
                if len(watts) == 1:
                    item["power_w"] = watts.pop()
        for i in numbers:
            r = rows[i]
            if r.get("display"):
                item["existing_condition"] = DISPLAY[r["display"].lower()]
            notes = []
            if r.get("reading"):
                if pc.judge(r, "reading")[0] == "low":
                    waiting.append((tag, "reading", r["reading"], i))
                    s.gap(f"{tag}: reading '{r['reading']}' is not certain", "The value was not used", f"Read the display again ({r['file']})")
                else:
                    notes.append(f"Reading on the photo: {r['reading']}")
            if r.get("output"):
                if device or item.get("integration") not in (None, "", r["output"]):
                    notes.append(f"Seen on the photo: {r['output']}")
                elif not device:
                    item["integration"] = r["output"]
            for n in notes:
                if n not in str(item.get("notes") or ""):
                    item["notes"] = ". ".join(x for x in (item.get("notes"), n) if x)
            for field, text in pc.parts(r.get("unclear")).items():
                if field and any(field in pc.parts(rows[j].get("checked")) or rows[j].get(field) and pc.judge(rows[j], field)[0] != "low" for j in numbers if j != i):
                    continue  # another photo of this machine shows it
                if not field or not r.get(field) or pc.judge(r, field)[0] != "low":
                    text = ": ".join(x for x in (field, text) if x)
                    s.gap(f"{tag}: not readable on the photo: {text}", "The value is needed to choose or connect equipment", f"Take a new photo, or read it on site ({r['file']})")
            levels = [pc.judge(r, f)[0] for f in pc.PRINTED if r.get(f)]
            listing.append([tag, item.get("name") or item.get("description"), r.get("type"), r.get("zone"), r.get("make"), r.get("model"), r.get("serial"), r.get("rating"),
                            r.get("reading"), r.get("display"), min(levels, key=pc.LEVELS.index) if levels else None, r.get("unclear"), r["file"]])

    # A wide photo and its nameplate without a tag look like two machines
    twins = {}
    for tag, numbers in seen.items():
        item, first = s.assets.get(tag) or s.devices.get(tag), rows[numbers[0]]
        kind = next((kind_of(rows[i]) for i in numbers if kind_of(rows[i])), "")
        if kind:
            twins.setdefault((kind, item.get("zone")), []).append((tag, item, {rows[i]["file"] for i in numbers}, first["tag"] == first.get("made_tag")))
    doubles = []
    for group in twins.values():
        near = set()
        for n, (t1, a, f1, m1) in enumerate(group):
            for t2, b, f2, m2 in group[n + 1:]:
                apart = any(a.get(k) and b.get(k) and not same(a[k], b[k]) for k in ("make", "model", "serial"))
                if (m1 or m2) and not apart and not f1 & f2:  # two machines on one photo are two machines
                    near |= {t1, t2}
        if near:
            near = [g[0] for g in group if g[0] in near]
            doubles.append(near)
            s.gap(f"{sc.short_tags(near)} may be fewer machines than listed", "Photos without a tag show the same type in the same place, so a machine may be counted twice",
                  "Compare the photos, and give all photos of one machine the same tag")

    names = sum(len(v) for v in unconfirmed.values())
    old = [g for g in data["gaps"] if str(g.get("item")).startswith("Values read from photos and not yet confirmed")]
    data["gaps"][:] = [g for g in data["gaps"] if g not in old]
    if names:
        s.gap(f"Values read from photos and not yet confirmed: {names} on {sc.short_tags(unconfirmed)}", "A misread digit can lead to the wrong part", "Compare them with the photos on the check sheet")

    for i in active:
        r, held = rows[i], places[i]
        if held and not r.get("finding"):
            continue
        shown, item = r["shows"], None if held else s.assets.get(r.get("tag")) or s.devices.get(r.get("tag"))
        photo, where = None, []
        if not pc.yes(r.get("private")):
            photo = {"file": path_of(r), "caption": r.get("caption") or r.get("name") or shown.capitalize()}
        if shown in ITEMS and item:
            if photo and photo["file"] not in {p.get("file") for p in item.get("photos") or []}:
                item.setdefault("photos", []).append(photo)
            where.append(f"Photos, {r['tag']}")
        zone = s.zone(r.get("zone"), r.get("floor")) if shown == "room" else None
        if zone:
            row = next(z for z in data["zones"] if z["id"] == zone)
            if photo and photo["file"] not in {p.get("file") for p in row.get("photos") or []}:
                row.setdefault("photos", []).append(photo)
            where.append(f"Photos, room {row.get('name') or zone}")
        if r.get("finding") or shown == "finding":
            place = ", ".join(x for x in (r.get("zone"), None if held else r.get("tag")) if x) or "Place not recorded"
            f = {"system": r.get("system") or (item or {}).get("system") or "other", "location": place, "observation": r.get("finding") or r.get("caption") or "See photo",
                 "evidence": f"Photo {pathlib.PurePosixPath(r['file']).name}", "priority": r.get("priority", "").lower() or "medium"}
            if not any(all(x.get(k) == f[k] for k in ("location", "observation", "evidence")) for x in data["findings"]):
                data["findings"].append({**f, **({"photos": [photo]} if photo else {})})
            where.append(f"Findings, {place}")
        if held:
            places[i] = f"{held}. The fault is in the findings"
        elif not where:
            places[i] = "Not used: no room or tag written"
        else:
            places[i] = "; ".join(where) if photo else f"Facts used, photo left out because it is private ({'; '.join(where)})"
    return {"places": places, "made": made, "listing": listing, "waiting": waiting, "doubles": doubles, "unconfirmed": names, **count}


def workbook(path, rows, got):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    sheets = (("Equipment from photos", ["Tag", "Name", "Type", "Room", "Make", "Model", "Serial number", "Rating", "Reading", "Display", "Confidence", "Not readable", "Photo"],
               got["listing"], (12, 28, 18, 20, 16, 20, 18, 24, 16, 10, 12, 34, 34)),
              ("Where each photo went", ["Photo", "Original file", "Taken", "Shows", "Tag", "Quality", "Place in the report"],
               [[r["file"], r.get("original"), r.get("taken"), r["shows"], r.get("tag"), r.get("quality"), p] for r, p in zip(rows, got["places"])], (34, 34, 20, 12, 12, 30, 60)))
    for n, (title, head, lines, widths) in enumerate(sheets):
        ws = wb.active if not n else wb.create_sheet()
        ws.title = title
        for row in [head, *lines]:
            ws.append([None if v in (None, "") else str(v) for v in row])
        for row in ws.iter_rows():
            for c in row:
                if c.value is not None:
                    c.data_type = "s"
        for c, w in zip(ws[1], widths):
            c.font = Font(bold=True)
            ws.column_dimensions[c.column_letter].width = w
        ws.freeze_panes = "B2"
        ws.auto_filter.ref = ws.dimensions
    wb.save(path)
    print(f"Wrote {path}: {len(got['listing'])} row(s)")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("photos")
    ap.add_argument("output")
    ap.add_argument("--survey", help="survey.json to add to")
    ap.add_argument("--name", default="Site survey", help="project name for a new survey")
    ap.add_argument("--list", help="also write an Excel list of the equipment and of where each photo went")
    a = ap.parse_args()
    source, out = pathlib.Path(a.photos).resolve(), pathlib.Path(a.output).resolve()
    if a.survey and pathlib.Path(a.survey).resolve() == out:
        ap.error("write to a new file, so the original survey stays as recorded")
    data = sc.load(a.survey) if a.survey else {"project": {"name": a.name}, "design": {}, **{k: [] for k in sc.LISTS}}
    rows = pc.read(source)
    bad = mistakes(rows)
    if bad:
        sys.exit("\n".join(f"ERROR   {b}" for b in bad))
    before = len(data["gaps"])
    got = merge(data, rows, source, out)
    sc.report_checks(data)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {out.name}: {got['new']} new item(s), {got['filled']} value(s) filled in, {len(data['gaps'])} gap(s) ({len(data['gaps']) - before:+}), {len(data['findings'])} finding(s)")
    if got["made"]:
        pc.write(source, rows)  # so that the next run uses the same tags
        print(f"NOTE    {len(got['made'])} photo(s) had no tag. The tags given to them are now in {source.name}")
    for tags in got["doubles"]:
        print(f"SAME?   {sc.short_tags(tags)}: same type and place, no tag on the photo. If they show one machine, give the rows one tag and run again")
    if got["unread"]:
        print(f"NOTE    {got['unread']} photo(s) have no 'shows' value yet, so they were left out")
    if got["waiting"] or got["unconfirmed"]:
        print(f"CHECK   {len(got['waiting'])} value(s) held back and {got['unconfirmed']} used but not confirmed. Make a check sheet with photo_check.py")
    odd = sorted({r["type"] for r in rows if r.get("type") and r["shows"] in ITEMS and kind_of(r) and kind_of(r) not in TYPES and kind_of(r) not in SHORT and kind_of(r) != "pipe"})
    if odd:
        print(f"NOTE    type(s) without standard signals in the IO summary: {', '.join(odd)}. See references/what-to-look-for.md")
    if not source.parent.is_relative_to(out.parent):
        print("WARNING the photos are outside the folder of the new survey, so the report cannot show them. Write the survey next to the work folder")
    if a.list:
        workbook(a.list, rows, got)


if __name__ == "__main__":
    main()
