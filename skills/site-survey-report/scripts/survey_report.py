#!/usr/bin/env python3
"""Check survey.json, or build a Word site survey report from it.

Usage: python3 survey_report.py survey.json --check
       python3 survey_report.py survey.json report.docx
"""
import argparse
import io
import pathlib
import re
import sys

import survey_common as sc

NAMES = {"electrical": "Electrical", "water": "Water", "hvac": "HVAC", "air_quality": "Air quality", "other": "Other"}
ORDER = {"high": 0, "medium": 1, "low": 2}


def open_data(warnings):
    """Group the checks in plain words, so one gap across ten devices is one line."""
    kinds = (("status (new or existing)", "New or existing not confirmed"), ("no points", "Signals not listed yet"),
             ("no cable recorded", "Cable not recorded"), ("cable length", "Cable length not measured"),
             ("no panel assigned", "Panel not chosen"), ("no zone", "Room not recorded"), ("no protocol", "Protocol not recorded"))
    groups, other = {}, []
    for w in warnings:
        who, _, what = w.partition(": ")
        name = next((n for key, n in kinds if key in what), None)
        if name:
            groups.setdefault(name, []).append(who.split()[-1])
        else:
            other.append(w[0].upper() + w[1:])
    return [f"{n}: {sc.compress_tags(t)}" for n, t in groups.items()] + other


IMAGES = (".jpg", ".jpeg", ".png", ".heic", ".webp")
METER = r"\bmeters?\b|analy[sz]er"


def texts(data):
    """[(where, text)] for everything a person wrote in sentences."""
    p = data["project"]
    out = [(f"project {k}", p[k]) for k in ("summary", "scope") if p.get(k)]
    out += [("assumption", t) for t in data["design"].get("assumptions") or []]
    for name, keys in (("findings", ("location", "observation", "evidence", "recommendation")), ("gaps", ("item", "why_it_matters", "action"))):
        out += [(f"{name}[{i}]", ". ".join(str(r[k]) for k in keys if r.get(k))) for i, r in enumerate(data[name])]
    for name in ("zones", "assets", "panels", "devices"):
        out += [(str(r.get("tag") or r.get("id")), str(r["notes"])) for r in data[name] if r.get("notes")]
    return [(w, str(t)) for w, t in out]


INCH = {0.5: 15, 0.75: 20, 1: 25, 1.25: 32, 1.5: 40, 2: 50, 2.5: 65, 3: 80, 4: 100, 5: 125, 6: 150, 8: 200, 10: 250, 12: 300, 14: 350, 16: 400}
NOTE = (r"\b(TODO|TBC|TBD|FIXME|XXX|lorem ipsum|check this|ask (?:him|her|them) again|not sure"
        r"|to be (?:clarified|confirmed|decided|checked|determined|advised|finali[sz]ed|verified))\b|\?\?")
STATES = {"new": "new", "proposed": "new", "additional": "new", "existing": "existing"}


def pipe_sizes(text):
    """{DN number: as written}. Inches become the nearest nominal size, so 2 inch and DN50 agree."""
    out = {}
    for m in re.finditer(r"\bDN\s?(\d+)", str(text), re.I):
        out.setdefault(m[1], f"DN{m[1]}")
    for m in re.finditer(r"(?<![\d./-])(?:(\d+)[ -])?(\d+)(?:/(\d+)|(\.\d+))?\s?-?(?:inch(?:es)?\b|[\"\u201d\u2033])", str(text), re.I):
        value = float(m[2] + (m[4] or "")) / float(m[3] or 1) + (float(m[1]) if m[1] and m[3] else 0) if m[3] != "0" else 0
        if value in INCH:
            out.setdefault(str(INCH[value]), f"{value:g} inch, which is DN{INCH[value]}")
    return out


def singular(text):
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in re.findall(r"[a-z0-9]+", str(text).lower())]


def wrong_totals(text, kinds):
    """Counts in a sentence that differ from the device list. '12 water meters' also covers 'Hot water flow meter'."""
    out = []
    heads = {singular(k)[-1] for k in kinds if singular(k)}
    if not heads:
        return out
    rx = rf"(?<![\w./-])(\d+)\s+(?:x\s+|nos?\.?\s+(?:of\s+)?)?((?:[a-z-]+\s+){{0,5}}?(?:{'|'.join(map(re.escape, sorted(heads)))})s?)\b(?!\s+(?:meters?|sensors?|panels?)\b)"
    for m in re.finditer(rx, text, re.I):
        words = singular(m[2])
        want = next((STATES[w] for w in words if w in STATES), None)
        words = [w for w in words if w not in STATES]
        if words in (["meter"], ["metre"]):
            continue  # more likely a distance
        fits = {k: sum(1 for d in rows if want in (None, d.get("status"))) for k, rows in kinds.items() if set(words) <= set(singular(k))}
        exact = [n for k, n in fits.items() if singular(k) == words]
        if fits and int(m[1]) not in (sum(fits.values()), *exact):
            parts = f" ({', '.join(f'{k} {n}' for k, n in fits.items())})" if len(fits) > 1 else ""
            out.append((" ".join(m[0].split()), f"{sum(fits.values())}{parts}"))
    return out


def same_room(short, long):
    """'Room 12' and 'ECG room 12' or 'Room 12 (ECG)' may be one room. 'Ward 2 store' is not Ward 2."""
    a, b = singular(short), singular(long)
    if len(a) >= len(b) or not any(w.isdigit() for w in a):
        return False
    return b[-len(a):] == a or (a[0] == "room" and b[:len(a)] == a and not set(b) & {"toilet", "store", "bath", "bathroom", "lobby", "balcony", "corridor"})


def circuit_rating(d, host, shared):
    """Breaker of the circuit a meter measures. The device's own text wins: a panel's breaker is its incomer, not its feeders."""
    text = f"{d.get('spec') or ''}; {d.get('description') or ''}"
    found = [m for m in re.finditer(r"(?<![\w./-])(\d+(?:\.\d+)?)\s?(?:A|amps?|amperes?)\b(?!\s*(?:CTs?\b|/|to\b|-\s?\d))", text, re.I)]
    word = r"circuit|breaker|feeder|incomer|\bmccb\b|\bacb\b|\bmcb\b|\brated\b"
    named = [m for m in found if re.match(rf"\s*(?:\w+\s+)?(?:{word})", text[m.end():], re.I) or re.search(rf"(?:{word})\W*(?:rating\W*)?$", text[:m.start()], re.I)]
    values = list(dict.fromkeys(f"{float(m[1]):g} A" for m in named or found if named or float(m[1]) > 5))
    if values:
        return " or ".join(values)
    if not host.get("breaker_a") or shared or re.search(r"outgoing|feeder", f"{text} {d.get('notes')}", re.I):
        return None
    return f"{host['breaker_a']:g} A"


def is_electrical(d):
    return d.get("system") == "electrical" or bool(re.search(r"(energy|power|electricity|multi-?function) (meter|analy)", str(d.get("description")), re.I))


def ratings(data):
    """{tag: breaker rating or None} for the electrical meters."""
    assets = sc.index(data["assets"])
    meters = [d for d in data["devices"] if is_electrical(d) and re.search(METER, str(d.get("description")), re.I)]
    hosts = [d.get("asset") for d in meters]
    return {d["tag"]: circuit_rating(d, assets.get(d.get("asset"), {}), hosts.count(d.get("asset")) > 1) for d in meters}


def consistency(data, folder):
    """Questions about places where the survey seems to disagree with itself. A person decides which side is right."""
    out, written = [], texts(data)
    # Totals in the text against the list of devices
    kinds = {}
    for d in data["devices"]:
        kinds.setdefault(" ".join(str(d.get("description") or "").lower().split()), []).append(d)
    for where, text in written:
        out += [f"{where} says '{said}', but the device list has {have}" for said, have in wrong_totals(text, {k: v for k, v in kinds.items() if k})]
    # One pipe, one size
    sizes = {}
    assets = sc.index(data["assets"])
    for a in data["assets"]:
        if a.get("pipe_dn_mm"):
            sizes.setdefault(a["tag"], {})[f"{a['pipe_dn_mm']:g}"] = f"DN{a['pipe_dn_mm']:g} ({a['tag']})"
    for d in data["devices"]:
        for n, said in list(pipe_sizes(f"{d.get('description')} {d.get('spec')}").items())[:1]:
            own = d.get("asset") if (assets.get(d.get("asset")) or {}).get("pipe_dn_mm") else d["tag"]
            sizes.setdefault(own, {}).setdefault(n, f"{said} ({d['tag']})")
    known = [r["tag"] for n in ("assets", "devices", "panels") for r in data[n]]
    for where, text in written:
        dn = pipe_sizes(text)
        named = [t for t in known if sc.names_tag(t, text)] if dn else []
        if len(named) == 1 and len(dn) == 1:
            n, said = dn.popitem()
            sizes.setdefault(named[0], {}).setdefault(n, f"{said} ({where})")
    out += [f"{tag}: more than one pipe size, " + " and ".join(s.values()) for tag, s in sizes.items() if len(s) > 1]
    # One room, one place, one bed count
    floors, rooms = sc.index(data["floors"], "id"), {}
    for z in data["zones"]:
        rooms.setdefault(" ".join(str(z.get("name") or z["id"]).lower().split()), []).append(z)
    for rows in rooms.values():
        if len(rows) > 1:
            places = ", ".join(str(floors[z["floor"]].get("name", z["floor"])) for z in rows)
            out.append(f"Room '{rows[0].get('name') or rows[0]['id']}' is listed {len(rows)} times ({places}). Check that it is not counted twice")
    for i, a in enumerate(data["zones"]):
        for b in data["zones"][i + 1:]:
            x, y = sorted((str(z.get("name") or z["id"]) for z in (a, b)), key=lambda n: len(singular(n)))
            if a["floor"] == b["floor"] and same_room(x, y):
                out.append(f"'{x}' and '{y}' on {floors[a['floor']].get('name', a['floor'])} may be the same room. Check that it is not counted twice")
    names = sorted(rooms, key=len, reverse=True)
    beds = {}
    for z in data["zones"]:
        own = re.search(r"(\d+)[ -]?beds?\b", f"{z.get('name')} {z.get('notes')}", re.I)
        if own:
            beds.setdefault(" ".join(str(z.get("name") or z["id"]).lower().split()), set()).add(own[1])
    for _, text in written:
        for part in re.split(r"[.;\n]", text):
            m = re.search(r"(\d+)[ -]?beds?\b", part, re.I)
            room = next((n for n in names if re.search(rf"(?<!\w){re.escape(n)}(?!\w)", part.lower())), None) if m else None
            if room:
                beds.setdefault(room, set()).add(m[1])
    out += [f"Room '{r}' has more than one bed count: {', '.join(sorted(n, key=int))}" for r, n in beds.items() if len(n) > 1]
    # Tags that the text uses but no list defines
    known_low = {t.lower() for t in known} | {str(z["id"]).lower() for z in data["zones"]}
    stems = {m[1].lower() for m in (re.fullmatch(r"(.*?[-_])\d+", t) for t in known) if m}
    for where, text in written:
        found = {f"{m[1]}{m[2]}" for m in re.finditer(r"(?<![\w-])([A-Za-z][\w]*[-_])(\d+)(?![\w-])", text) if m[1].lower() in stems}
        for stem, a, b, width in sc.tag_ranges(text):
            if stem in stems and b - a < 1000:
                found |= {f"{stem.upper()}{n:0{width}}" for n in range(a, b + 1)}
        lost = sorted(t for t in found if t.lower() not in known_low)
        if lost:
            out.append(f"{where} names {sc.compress_tags(lost)}, which no list defines")
    # Notes to self
    notes = {}
    for where, text in written + [(d["tag"], str(d["spec"])) for d in data["devices"] if d.get("spec")]:
        m = re.search(NOTE, text, re.I)
        if m:
            notes.setdefault(m[0].lower() if len(m[0]) > 4 else m[0], []).append(where)
    for note, places in notes.items():
        places = list(dict.fromkeys(places))
        out.append(f"{sc.compress_tags(places)} still {'holds' if len(places) == 1 else 'hold'} a working note: '{note}'")
    # Photos taken but never used
    used = {p["file"].replace("\\", "/").rsplit("/", 1)[-1].lower() for n in ("assets", "findings") for r in data[n] for p in r.get("photos") or []}
    shots = sorted(f.name for f in (folder / "photos").glob("*") if f.suffix.lower() in IMAGES) if (folder / "photos").is_dir() else []
    spare = [s for s in shots if s.lower() not in used]
    if spare:
        out.append(f"{len(spare)} of {len(shots)} photos are not used in the survey: {', '.join(spare[:10])}" + (" and more" if len(spare) > 10 else ""))
    # A schedule that is only half filled
    meters = [d for d in data["devices"] if d.get("status") != "existing" and re.search(METER, str(d.get("description")), re.I)]
    bare = [d["tag"] for d in meters if not d.get("purpose") or not d.get("priority")]
    if bare:
        out.append(f"Purpose or priority missing in the metering schedule: {sc.compress_tags(bare)}")
    rated = ratings(data)
    unknown = [d["tag"] for d in meters if d["tag"] in rated and not rated[d["tag"]]]
    if unknown:
        out.append(f"Breaker rating of the measured circuit is not recorded: {sc.compress_tags(unknown)}. Write it in the device spec, because it sets the CT ratio")
    return list(dict.fromkeys(out))


def picture(path):
    """Return the photo as a small JPEG with no location or camera data."""
    from PIL import Image, ImageOps
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((1400, 1400))
        clean = Image.new("RGB", im.size)
        clean.paste(im)
    out = io.BytesIO()
    clean.save(out, "JPEG", quality=82)
    out.seek(0)
    return out, clean.size


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("survey")
    ap.add_argument("output", nargs="?")
    ap.add_argument("--check", action="store_true", help="only check the survey file")
    a = ap.parse_args()
    data = sc.load(a.survey)
    warnings = sc.report_checks(data)
    questions = consistency(data, pathlib.Path(a.survey).resolve().parent)
    for q in questions:
        print("CHECK  ", q, file=sys.stderr)
    if a.check:
        print(f"No errors, {len(warnings)} warning(s), {len(questions)} place(s) to compare")
        return
    if not a.output:
        ap.error("give an output .docx path, or use --check")
    try:
        from docx import Document
        from docx.oxml import OxmlElement
        from docx.shared import Cm, Pt, RGBColor
    except ImportError:
        sys.exit("python-docx is needed: pip install python-docx")

    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2)
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = "Calibri", Pt(10.5)
    for n in ("Title", "Heading 1", "Heading 2"):
        doc.styles[n].font.color.rgb = RGBColor(0x1F, 0x3A, 0x4D)

    def table(headers, rows, widths):
        t = doc.add_table(rows=1, cols=len(headers), style="Light Grid Accent 1")
        t.autofit = False
        for c, h in zip(t.rows[0].cells, headers):
            c.text = h
        t.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
        for r in rows:
            row = t.add_row()
            row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
            for c, v in zip(row.cells, r):
                c.text = "Not recorded" if v in (None, "") else str(v)
        for col, w in zip(t.columns, widths):
            col.width = Cm(w)
        for row in t.rows:
            for c, w in zip(row.cells, widths):
                c.width = Cm(w)
                for p in c.paragraphs:
                    p.paragraph_format.space_after = Pt(2)
                    for run in p.runs:
                        run.font.size = Pt(9)
        doc.add_paragraph()

    pr = data["project"]
    zones, floors = sc.index(data["zones"], "id"), sc.index(data["floors"], "id")

    def place(item):
        z = zones.get(item.get("zone"))
        return f"{z.get('name', z['id'])}, {floors[z['floor']].get('name', z['floor'])}" if z else None

    doc.add_heading(pr.get("name") or "Site survey report", 0)
    if pr.get("example"):
        doc.add_paragraph("Made-up example data. Not a real site.")
    table(["Item", "Detail"], [["Client", pr.get("client")], ["Site", pr.get("site")],
                               ["Site type", ", ".join(x for x in (str(pr.get("site_type") or "").replace("_", " ").capitalize(),
                                                              str(pr.get("site_subtype") or "")) if x)],
                               ["Survey date", pr.get("survey_date")], ["Surveyor", pr.get("surveyor")]], [4, 13])

    findings = sorted(data["findings"], key=lambda f: ORDER.get(f.get("priority"), 3))
    doc.add_heading("Summary", 1)
    if pr.get("summary"):
        doc.add_paragraph(pr["summary"])
    high = [f for f in findings if f.get("priority") == "high"]
    counts = f"The survey recorded {len(data['assets'])} assets, {len(findings)} findings ({len(high)} high priority) and {len(data['gaps'])} open gaps."
    doc.add_paragraph(counts)
    act_now = [f for f in findings if f.get("urgent", f.get("priority") == "high")]
    if act_now:
        doc.add_paragraph("Act on these now:")
    for f in act_now:
        doc.add_paragraph(f"{f.get('location') or 'Location not recorded'}: {'. '.join(str(f[k]).rstrip('.') for k in ('observation', 'recommendation') if f.get(k))}.", style="List Bullet")

    doc.add_heading("Scope and limits", 1)
    doc.add_paragraph(pr.get("scope") or "The scope was not recorded.")
    for t in pr.get("access_limits") or []:
        doc.add_paragraph(f"Access limit: {t}", style="List Bullet")
    for t in data["design"].get("assumptions") or []:
        doc.add_paragraph(str(t), style="List Bullet")

    doc.add_heading("Areas surveyed", 1)
    table(["Area", "Floor", "Size (m)"],
          [[z.get("name", z["id"]), floors[z["floor"]].get("name", z["floor"]),
            "Not rectangular" if z.get("polygon") else f"{z['length_m']:g} x {z['width_m']:g}" if sc.is_num(z.get("length_m")) and sc.is_num(z.get("width_m")) else None]
           for z in data["zones"]], [7, 6, 4])

    doc.add_heading("Systems", 1)
    for system in sc.SYSTEMS:
        assets = [x for x in data["assets"] if (x.get("system") or "other") == system]
        devices = [x for x in data["devices"] if (x.get("system") or "other") == system]
        if not assets and not devices:
            continue
        doc.add_heading(NAMES[system], 2)
        if assets:
            table(["Tag", "Asset", "Location", "Rating", "Condition", "Notes"],
                  [[x["tag"], x.get("name"), place(x), x.get("rating"), x.get("condition"),
                    ". ".join(n.rstrip(".") for n in (x.get("notes"), "Recorded only" if x.get("monitor") is False else None) if n) or "-"]
                   for x in assets],
                  [2.2, 3.6, 3.6, 2.4, 2, 3.2])
        if devices:
            doc.add_paragraph("Monitoring and control devices")
            same = {}
            for x in devices:
                same.setdefault((x.get("description"), x.get("spec"), place(x), x.get("status")), []).append(x["tag"])
            table(["Tag", "Quantity", "Device", "Specification", "Location", "Status"],
                  [[sc.compress_tags(tags), len(tags), *key] for key, tags in same.items()], [2.8, 1.8, 3.4, 4, 3.2, 1.8])

    doc.add_heading("Findings and recommendations", 1)
    if findings:
        table(["Priority", "Location", "Observation", "Evidence", "Recommendation"],
              [[(f.get("priority") or "").capitalize(), f.get("location"), f.get("observation"), f.get("evidence"), f.get("recommendation")]
               for f in findings], [1.9, 3.1, 3.8, 3.6, 4.6])
    else:
        doc.add_paragraph("No findings were recorded.")

    schedule = [d for d in data["devices"] if re.search(METER, str(d.get("description")), re.I)]
    sensors = [d for d in data["devices"] if d not in schedule and (d.get("purpose") or d.get("priority"))]
    if schedule:
        assets, rated = sc.index(data["assets"]), ratings(data)

        def size(d):
            if d["tag"] in rated:
                return rated[d["tag"]]
            own = pipe_sizes(f"{d.get('description')} {d.get('spec')}")
            dn = assets.get(d.get("asset"), {}).get("pipe_dn_mm")
            return f"DN{next(iter(own))}" if own else f"DN{dn:g}" if dn else None

        doc.add_heading("Metering schedule", 1)
        same = {}
        for d in sorted(schedule, key=lambda d: ORDER.get(d.get("priority"), 3)):
            same.setdefault((d.get("description"), place(d), size(d), d.get("purpose"), (d.get("priority") or "").capitalize(), d.get("status")), []).append(d["tag"])
        table(["Tag", "Meter", "Location", "Pipe or breaker", "Purpose", "Priority", "Status"],
              [[sc.compress_tags(tags), *key] for key, tags in same.items()], [2.5, 3, 3, 2, 3.2, 1.7, 1.6])
    if sensors:
        doc.add_heading("Sensors by type and floor", 1)
        same = {}
        for d in sorted(sensors, key=lambda d: ORDER.get(d.get("priority"), 3)):
            floor = floors.get(zones.get(d.get("zone"), {}).get("floor"), {})
            same.setdefault((d.get("description"), floor.get("name", floor.get("id")), (d.get("priority") or "").capitalize()), []).append(d)
        rows = []
        for (kind, floor, priority), ds in same.items():
            why = list(dict.fromkeys(str(d["purpose"]) for d in ds if d.get("purpose")))
            rows.append([kind, floor, len(ds), sc.compress_tags(d["tag"] for d in ds),
                         "; ".join(why[:3]) + (f"; and {len(why) - 3} more" if len(why) > 3 else ""), priority])
        table(["Sensor or device", "Floor", "Quantity", "Tags", "Purpose", "Priority"], rows, [3.4, 2.4, 1.8, 3.6, 4, 1.8])

    c = sc.panel_counts(data)
    if data["points"]:
        doc.add_heading("Signals by panel", 1)
        table(["Panel", *sc.SIGNALS], [[p, *(str(v[s]) for s in sc.SIGNALS)] for p, v in c.items()], [5, 2.4, 2.4, 2.4, 2.4, 2.4])

    photos = [(f.get("location") or "Finding", p) for f in findings for p in f.get("photos") or []]
    photos += [(x["tag"], p) for x in data["assets"] for p in x.get("photos") or []]
    left_out = []
    if photos:
        base = pathlib.Path(a.survey).resolve().parent
        shown = []
        for where, p in photos:
            path = (base / p["file"]).resolve()
            if not path.is_relative_to(base):
                left_out.append(f"{p['file']}: outside the survey folder")
                continue
            try:
                shown.append((where, p, *picture(path)))
            except ImportError:
                sys.exit("Pillow is needed for photos: pip install pillow")
            except OSError:
                left_out.append(f"{p['file']}: missing or not a readable image")
        if shown:
            doc.add_heading("Photos", 1)
        for where, p, image, (w, h) in shown:
            scale = min(12 / w, 9 / h)
            para = doc.add_paragraph()
            para.paragraph_format.keep_with_next = True
            para.add_run().add_picture(image, width=Cm(w * scale))
            doc.add_paragraph(f"{where}: {p.get('caption') or p['file']}")

    doc.add_heading("Open items", 1)
    rows = [[g.get("item"), g.get("why_it_matters"), g.get("action"), g.get("owner")] for g in sc.group_gaps(data["gaps"])]
    if rows:
        table(["Gap", "Why it matters", "Action", "Owner"], rows, [4.4, 5, 5, 2.6])
    if warnings:
        doc.add_paragraph("Survey data still to complete:")
        for w in open_data(warnings):
            doc.add_paragraph(w, style="List Bullet")
    if not rows and not warnings and not left_out:
        doc.add_paragraph("There are no open items.")
    if left_out:
        doc.add_paragraph("Photos not included:")
        for t in left_out:
            doc.add_paragraph(t, style="List Bullet")
            print("WARNING photo", t, file=sys.stderr)
    doc.save(a.output)
    print(f"Wrote {a.output}: {len(data['assets'])} assets, {len(findings)} findings, {len(data['gaps'])} gaps, {len(warnings)} warning(s), {len(questions)} place(s) to compare")


if __name__ == "__main__":
    main()
