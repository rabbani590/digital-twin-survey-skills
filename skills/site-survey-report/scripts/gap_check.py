#!/usr/bin/env python3
"""What did we miss? A walking list of missing facts, room by room, for use before the team leaves the site.

Usage: python3 gap_check.py survey.json [walk-list.docx] [--all]
"""
import argparse
import re
import sys

import survey_common as sc
from survey_checklist import match, site_types, words
from survey_report import missing_parts, texts

SITE = "Whole site"
KIND = [  # words in the name or type, then (what to get, is it recorded?)
    (r"\b(panel|board|mdb|smdb|db|mcc|pcc|switchgear)\b", [("main breaker rating", lambda a: a.get("breaker_a") or re.search(r"\d+\s?A\b", str(a.get("rating")))),
                                                       ("list of outgoing feeders, read from the closed door", lambda a: re.search(r"feeder|outgoing", str(a.get("notes")), re.I))]),
    (r"\b(tank|sump)\b", [("size or volume", lambda a: a.get("size_m") or a.get("rating")), ("how the level is shown today", lambda a: re.search(r"level|gauge|float|overflow", str(a.get("notes")), re.I))]),
    (r"\b(pump|fan|blower|compressor|chiller|ahu|air handling|cooling tower)\b", [("rating from the nameplate", lambda a: a.get("rating")),
                                                                            ("starter or drive, and any free contacts or port", lambda a: a.get("integration") or re.search(r"starter|vfd|drive|contact|port|bms|modbus|bacnet", str(a.get("notes")), re.I))]),
    (r"\b(pipe|header|riser)\b", [("pipe size and material", lambda a: a.get("pipe_dn_mm") and a.get("pipe_material"))]),
]


def questions(data):
    """[(zone id or None, level, tag, [what to get])]. Level 1 can only be seen on site. Level 2 can be asked later."""
    out, assets, old = [], sc.index(data["assets"]), sc.replaced(data)
    linked = {d.get("asset") for d in data["devices"]}
    for a in data["assets"]:
        if a.get("monitor") is False:
            continue
        need = []
        text = f"{a.get('type')} {a.get('name')}".replace("_", " ")
        for pattern, wants in KIND:
            if re.search(pattern, text, re.I):
                need += [what for what, known in wants if not known(a)]
                break
        else:
            need += [] if a.get("rating") else ["rating from the nameplate"]
        if not a.get("photos"):
            need.append("nameplate photo" if not (a.get("make") and a.get("model")) else "photo")
        if a.get("condition") in (None, "", "unknown"):
            need.append("condition")
        if need:
            out.append((a.get("zone"), 1, a["tag"], a.get("name"), need))
        if a.get("monitor") is None and a["tag"] not in linked:
            out.append((a.get("zone"), 2, a["tag"], a.get("name"), ["does the client want this connected?"]))
    for d in data["devices"]:
        if sc.not_a_device(d):
            continue
        need, own = [], f"{sc.own_text(d)} {d.get('notes')}"
        if d.get("status") == "existing":
            if not (d.get("make") and d.get("model")):
                need.append("make and model")
            if not d.get("protocol") and not re.search(r"pulse|contact|4-20|no output|no port", own, re.I):
                need.append("photo of the back, terminals and label, to see if it has an output")
            if re.search(r"meter|display|panel", own, re.I) and not d.get("existing_condition") and d["tag"] not in old:
                need.append("display working, dead or faulty")
        elif d.get("status") == "new":
            wireless = re.search(r"lora|wireless|wi-?fi", str(d.get("protocol")), re.I)
            if not wireless and not sc.is_num((d.get("cable") or {}).get("length_m")) and not (d.get("cable") or {}).get("existing"):
                need.append("cable route length to the panel")
            host = assets.get(d.get("asset"), {})
            if re.search(r"flow|water|btu|thermal energy", own, re.I) and re.search(r"meter", own, re.I) and not sc.is_electrical(d):
                if not (sc.pipe_sizes(own) or host.get("pipe_dn_mm")):
                    need.append("pipe outside diameter and material")
                if not re.search(r"straight", own, re.I):
                    need.append("straight pipe length before and after")
            if sc.is_electrical(d) and re.search(r"meter", own, re.I) and not re.search(r"\d+\s?A\b", own):
                need.append("breaker rating of this feeder, and space for the CTs")
        else:
            out.append((d.get("zone"), 1, d["tag"], d.get("description"), ["is it already there, or to be supplied?"]))
        if need:
            out.append((d.get("zone"), 1, d["tag"], d.get("description"), need))
    for p in data["panels"]:
        need = []
        if not p.get("zone"):
            need.append("position on a wall")
        if p.get("power_available") is None:
            need.append("power supply nearby")
        if not re.search(r"signal|network|lan|sim", f"{p.get('notes')} {p.get('network_zone')}", re.I):
            need.append("network point or mobile signal at this place")
        if p.get("status") == "existing" and not p.get("spare_space"):
            need.append("free space and free channels")
        if need:
            out.append((p.get("zone"), 1, p["tag"], p.get("name"), need))
    used = {x.get("zone") for x in data["assets"] + data["devices"] + data["panels"]}
    for z in data["zones"]:
        if not z.get("polygon") and not (z.get("length_m") and z.get("width_m")) and z["id"] in used:
            out.append((z["id"], 1, "", "Room", ["length and width"]))
    for f in data["findings"]:
        if f.get("priority") == "high" and not f.get("photos"):
            out.append((None, 1, "", f"High priority finding, {f.get('location') or 'place not recorded'}", ["photo as evidence"]))
    return out


def not_mentioned(data):
    """Equipment that is usual for this type of site, but appears nowhere in the survey."""
    pr = data["project"]
    types = site_types()
    found = match(str(pr.get("site_subtype") or ""), types) or match(str(pr.get("site_type") or "").replace("_", " "), types)
    if len(found) != 1:
        return None, []
    every = " ".join([t for _, t in texts(data)] + [f"{a.get('name')} {a.get('type')} {a.get('notes')} {a.get('medium')}" for a in data["assets"]] + [sc.own_text(d) for d in data["devices"]])
    have = words(every)
    items = [i.strip() for i in types[found[0]][0].split(",")]
    return found[0], [i for i in items if not words(i) & have]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("survey")
    ap.add_argument("output", nargs="?", help="also write a Word list to walk with")
    ap.add_argument("--all", action="store_true", help="show questions that can wait, too")
    a = ap.parse_args()
    data = sc.load(a.survey)
    errors, _ = sc.check(data)
    if errors:
        sys.exit("\n".join(["Fix these first, because the list would be wrong:", *(f"ERROR   {e}" for e in errors[:10])]))
    zones, floors = sc.index(data["zones"], "id"), sc.index(data["floors"], "id")
    order = {f["id"]: i for i, f in enumerate(data["floors"])}

    def place(zone):
        z = zones.get(zone)
        return SITE if not z else f"{floors[z['floor']].get('name') or z['floor']}, {z.get('name') or z['id']}"

    now, later = {}, {}
    for zone, level, tag, name, need in questions(data):
        rooms = now if level == 1 else later
        rooms.setdefault((order.get(zones.get(zone, {}).get("floor"), 99), place(zone)), {}).setdefault((re.sub(r"[\s#-]*\d+$", "", str(name or "")), tuple(need)), []).append(tag)

    def rows(rooms):
        for (_, room), items in sorted(rooms.items()):
            yield room, [(f"{sc.compress_tags(tags)} {name}".strip(), "; ".join(need)) for (name, need), tags in items.items()]

    kind, usual = not_mentioned(data)
    asked = missing_parts(data, texts(data))
    empty = [f.get("name") or f["id"] for f in data["floors"] if not any(zones.get(x.get("zone"), {}).get("floor") == f["id"] for x in data["assets"] + data["devices"] + data["panels"])]
    walk = list(rows(now))
    count = sum(len(items) for _, items in walk)
    print(f"Before you leave: {count} item(s) in {len(walk)} place(s)" if count else "Nothing is missing for the recorded items.")
    for room, items in walk:
        print(f"\n{room}")
        for what, need in items:
            print(f"  [ ] {what}: {need}")
    checks = [f"Nothing is recorded on: {', '.join(empty)}. {'Was it' if len(empty) == 1 else 'Were they'} visited?"] if empty else []
    checks += [f"Usual for this type of site ({kind}), but not mentioned: {', '.join(usual)}. Not there, or not seen?"] if usual else []
    checks += asked
    if checks:
        print("\nAsk the site team now")
        for c in checks:
            print("  [ ]", c)
    wait = list(rows(later))
    if wait and a.all:
        print("\nCan be asked later, by phone or email")
        for room, items in wait:
            for what, need in items:
                print(f"  [ ] {room}: {what}: {need}")
    elif wait:
        print(f"\n{sum(len(i) for _, i in wait)} more question(s) can wait. Use --all to see them.")
    if a.output:
        from docx import Document
        from docx.shared import Cm, Pt
        import house_style
        doc = Document()
        sec = doc.sections[0]
        sec.page_width, sec.page_height = Cm(21), Cm(29.7)
        sec.left_margin = sec.right_margin = Cm(1.8)
        doc.styles["Normal"].font.name, doc.styles["Normal"].font.size = "Calibri", Pt(10)
        house_style.word(doc, house_style.load(a.survey, None, data["project"], "checklist"))
        doc.add_heading("Before you leave the site", 0)

        def grid(title, lines):
            doc.add_heading(title, 1)
            t = doc.add_table(rows=0, cols=3, style="Table Grid")
            t.autofit = False
            for what, need in lines:
                for c, v, w in zip(t.add_row().cells, (f"\u2610 {what}", need, ""), (5.5, 6.5, 5.4)):
                    c.width, c.text = Cm(w), v
        for room, items in walk:
            grid(room, items)
        if checks:
            grid("Ask the site team now", [(c, "") for c in checks])
        if wait:
            grid("Can be asked later", [(what, need) for _, items in wait for what, need in items])
        doc.save(a.output)
        print(f"\nWrote {a.output}")


if __name__ == "__main__":
    main()
