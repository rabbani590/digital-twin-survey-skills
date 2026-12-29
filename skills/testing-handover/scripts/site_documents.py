#!/usr/bin/env python3
"""Make the Word documents for installation, testing, commissioning and handover from survey.json and the filled test record.

Usage: python3 site_documents.py survey.json FOLDER [--record filled-record.xlsx] [--only NAME ...] [--pdf] [--profile company-profile.json]

Without --record: installation-schedule, test-procedures and om-manual.
With --record: also commissioning-report, as-built, handover-report and as-built-survey.json. They hold only what the record holds.
"""
import argparse
import copy
import datetime as dt
import json
import pathlib
import re
import sys
import tempfile

import engineering as en
import house_style
import layout
import pdf_out
import record
import survey_common as sc
import test_list as tl

try:
    from docx import Document
    from docx.enum.section import WD_ORIENT
    from docx.oxml import OxmlElement
    from docx.shared import Cm, Pt
except ImportError:
    sys.exit("python-docx is needed: pip install python-docx")

BEFORE = {"installation-schedule": "installation", "test-procedures": "tests", "om-manual": "manual"}
AFTER = {"commissioning-report": "commissioning", "as-built": "asbuilt", "handover-report": "handover"}
NONE = "Not recorded"
STATE = {"pass": "Pass", "fail": "Fail", "na": "N/A", "incomplete": "Incomplete", "blank": "No result"}
MOST_ROWS = 400  # longer lists stay in the workbook
CHECKS = pathlib.Path(__file__).resolve().parent.parent / "references" / "om-checks.json"


class Doc:
    """A Word file with the company look and tables that repeat their header."""

    def __init__(self, title, look, project, wide=False):
        self.d = Document()
        s = self.d.sections[0]
        s.page_width, s.page_height = (Cm(29.7), Cm(21)) if wide else (Cm(21), Cm(29.7))
        s.orientation = WD_ORIENT.LANDSCAPE if wide else WD_ORIENT.PORTRAIT
        s.left_margin = s.right_margin = Cm(2)
        self.width = 25.7 if wide else 17
        self.d.styles["Normal"].font.name, self.d.styles["Normal"].font.size = "Calibri", Pt(10.5)
        house_style.word(self.d, look)
        self.d.add_heading(title, 0)
        if project.get("example"):
            self.p("Made-up example data. Not a real site.")
        self.table(["Item", "Detail"], [[k, v] for k, v in (("Project", project.get("name")), ("Client", project.get("client")), ("Site", project.get("site")), ("Revision", project.get("revision"))) if v], [4, self.width - 4])

    def h(self, text, level=1):
        self.d.add_heading(text, level)

    def p(self, text, bold=False, style=None):
        p = self.d.add_paragraph(style=style)
        p.add_run(text).bold = bold
        return p

    def bullets(self, items, style="List Bullet"):
        for t in items:
            self.d.add_paragraph(str(t), style=style)

    def table(self, heads, rows, widths, empty=NONE):
        if not rows:
            return
        k = self.width / sum(widths)
        t = self.d.add_table(rows=1, cols=len(heads), style="Light Grid Accent 1")
        t.autofit = False
        t.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
        for r in [heads, *rows]:
            cells = t.rows[0].cells if r is heads else t.add_row().cells
            for c, v, w in zip(cells, r, widths):
                c.width = Cm(w * k)
                p = c.paragraphs[0]
                p.paragraph_format.space_after = Pt(2)
                p.add_run(empty if v in (None, "") else str(v)).font.size = Pt(9)
            cells[0]._tc.getparent().get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        for col, w in zip(t.columns, widths):
            col.width = Cm(w * k)
        self.d.add_paragraph()

    def picture(self, path):
        from PIL import Image
        with Image.open(path) as im:
            w, h = im.size
        wide, tall = self.width, 11.5 if self.width > 20 else 20
        self.d.add_picture(str(path), width=Cm(min(wide, tall * w / h)))

    def sign(self, who):
        self.h("Signatures")
        self.p("Signing confirms only what this document says. The names and dates are filled in by hand.").paragraph_format.keep_with_next = True
        self.table(["Role", "Name", "Company", "Signature", "Date"], [[w, "", "", "", ""] for w in who], [4, 4, 4, 4, 3], empty=" ")

    def save(self, path):
        self.d.save(path)


def merged(scope, judged):
    """The survey items with what the record says about them. Unconfirmed values stay apart from recorded ones."""
    out = []
    for b in tl.built_items(scope):
        r = judged["built"][b["tag"]] if judged else {}
        yes = bool(r) and record.confirmed(r)
        out.append({**b, "rec": r, "confirmed": yes, "installed": str(r.get("Installed") or "").capitalize() if r else ""})
    return out


def pictures(doc, scope, items, folder, built=False):
    """One drawing per floor with its key."""
    by_floor = {}
    for b in items:
        zone, x, y, height = b["zone"], b["x"], b["y"], b["z"]
        if built:  # only what was recorded on site
            zone, x, y, height = b["rec"].get("Room id") or b["zone"], record.number(b["rec"].get("x, m")), record.number(b["rec"].get("y, m")), record.number(b["rec"].get("Height z, m"))
        z = scope.zones.get(zone)
        if z:
            by_floor.setdefault(z["floor"], []).append({"tag": b["tag"], "name": b["name"], "kind": b["kind"], "zone": zone, "x": x, "y": y, "z": height})
    for f in scope.data["floors"]:
        rows = by_floor.get(f["id"])
        if not rows:
            continue
        name = " ".join(str(x) for x in (f.get("building"), f.get("name") or f["id"]) if x)
        for n, r in enumerate(rows, 1):
            r["n"] = n
        path = pathlib.Path(folder) / f"{re.sub(r'[^A-Za-z0-9]+', '-', f['id'])}.png"
        doc.h(name, 2)
        if layout.draw([z for z in scope.data["zones"] if z["floor"] == f["id"]], rows, path, name):
            doc.picture(path)
        doc.table(["No.", "Tag", "Description", "Room", "Height above floor, m", "Place on the drawing"],
                  [[r["n"], r["tag"], r["name"], scope.zones[r["zone"]].get("name") or r["zone"], record.show(r["z"]), r["placed"]] for r in rows], [1.2, 3, 6, 4.5, 2.4, 3])
    lost = [b["tag"] for b in items if not scope.zones.get((b["rec"].get("Room id") if built else None) or b["zone"])]
    if lost:
        doc.p(f"No room recorded, so not drawn: {sc.compress_tags(lost)}.")


def open_points(doc, scope):
    if scope.open:
        doc.h("Settle first")
        doc.bullets(scope.open)
    if scope.notes:
        doc.h("Not included")
        doc.bullets(scope.notes)


def installation_schedule(doc, c):
    s = c.scope
    doc.p("What is fitted where, in which order, and what must be ready first. The project phases and dates belong in the implementation plan. The dates here stay empty until the team fills them in.")
    doc.h("Before the work starts")
    doc.bullets([*(f"Site condition: {t}" for t in s.data["project"].get("access_limits") or []),
                 "Agree each shutdown and each closing of a line with the client in writing: day, hour, area and who releases it.",
                 "Order nothing and drill nothing before the open points below are settled.", "Panels pass the factory test before they are sent to the site.",
                 "Use the approved drawings with their revision number, and keep the makers' installation manuals on site."])
    open_points(doc, s)
    gaps = [g for g in sc.group_gaps(s.data["gaps"])]
    if gaps:
        doc.h("Open survey points")
        doc.table(["Point", "Action", "Owner"], [[g.get("item"), g.get("action"), g.get("owner")] for g in gaps], [6, 8, 3])
    doc.h("Order of work")
    doc.p("This order is general practice. Change it where the site needs it.")
    doc.bullets(["Panels and network equipment: position, fixing, supply and earthing.", "Cable routes, cables and labels. Then the tests of each cable, before any electronics are connected.",
                 "Devices that need no shutdown.", "Devices in pipes and in electrical panels, in the agreed shutdowns.", "Connection in the panels, addresses and settings.", "Installation checks, then the site tests."], "List Number")
    doc.h("Schedule")
    cables = {r["from"]: r for r in en.cables(s.used)}
    order = {f["id"]: i for i, f in enumerate(s.data["floors"])}
    place = lambda r: (order.get(s.zones.get(r.get("zone"), {}).get("floor"), 99), s.where(r))
    rows = []
    for p in sorted(s.panels, key=place):
        if p.get("status") != "existing":
            rows.append(["Panels", p["tag"], p.get("name"), s.where(p), record.show(p.get("z")), "Supply", "Factory test passed. Supply and wall space released", ""])
    for n in s.nodes:
        if n.get("status") == "new" and n["kind"] in ("switch", "router", "firewall", "gateway", "edge", "server"):
            rows.append(["Network", n["tag"], n.get("name"), s.where(n), "", "Network and supply", "Network port and address from the client's IT team", ""])
    steps = {"Permission": 4, "Planned": 3, "Line": 3, "Only": 3, "Opening": 3, "Access": 2}
    for d in sorted(s.devices, key=lambda d: (steps[tl.needs(d, s).split()[0]], place(d))):
        cable = cables.get(d["tag"])
        run = f"{cable['type']}, {record.show(cable['length_m']) + ' m' if cable['length_m'] is not None else 'length not measured'}, to {cable['to']}" if cable else (en.protocol_of(d) or "Not recorded")
        what = d.get("description") or ""
        rows.append(["Integrate" if d.get("status") == "existing" else f"Replace {s.replaced[d['tag']]}" if d["tag"] in s.replaced else "Install" if d.get("status") == "new" else "Decide first",
                     d["tag"], what, s.where(d), record.show(d.get("z")), run, tl.needs(d, s), ""])
    doc.table(["Step", "Tag", "What", "Place", "Height, m", "Cable or link", "Ready first", "Planned date"], rows, [2.2, 2.6, 4.2, 4, 1.6, 4.6, 4.6, 2.2], empty="")
    doc.p("Heights are above the floor of that level, as surveyed. An empty height was not measured.")
    doc.h("Where the devices go")
    pictures(doc, s, c.items, c.tmp)
    doc.sign(["Contractor", "Client"])


def grouped(rows):
    """Tests that are done and judged in the same way become one line."""
    out = {}
    for r in rows:
        what = f"{r['point']['signal']} signals" if r.get("point") else r["what"]
        out.setdefault((what, r["how"], r.get("together") or r["accept"]), []).append(r)
    return out


def test_procedures(doc, c):
    s, tests = c.scope, c.tests
    doc.p("How the factory acceptance test (FAT), the installation checks and the site acceptance test (SAT) are done. The results go into the test record workbook, one line for each test. This document holds no results.")
    doc.h("Tests in total")
    doc.table(["Part", "Tests", "Where"], [[title, len(tests[n]), "Factory or office" if n == "FAT" else "Site"] for n, _, title in tl.SHEETS], [9, 2, 5])
    doc.h("Rules for all tests")
    doc.bullets(["Every test has a number. Write Pass, Fail or N/A, a name and a date at the time of the test. An empty line means that the test was not done.",
                 "A measured signal passes only when both values are written down and their difference is within the accepted difference. The client and the contractor agree this difference before the test.",
                 "N/A needs a reason. A failed test goes into the Punch List, and is repeated after the repair. The old result stays in the record.",
                 "If the design changes, tests of the changed part are done again."])
    doc.h("Safety")
    doc.bullets(["Only qualified and authorised people work on electrical panels, gas, refrigerant and pressure lines.", "Nobody starts, stops or adjusts equipment without the client's permission and somebody beside the equipment.",
                 "Fire, medical gas, lift and other life-safety systems are only read. They are never triggered or commanded for these tests.", "Stop the test when people, patients, products or equipment could be harmed, and tell the client."])
    doc.h("Before each stage")
    doc.table(["Stage", "Ready when"], [["FAT", "Approved drawings and IO list are at hand, the panel is complete, and the client is invited"], ["Installation checks", "The panel passed the FAT, and the area is released"],
                                        ["SAT", "The installation checks have passed, devices have addresses and labels, and instruments have a valid calibration"], ["Trial run", "No failed test blocks normal use"]], [4, 13])
    units = {}
    for r in tests["Signals"]:
        if r.get("numeric"):
            units.setdefault(str(r["point"].get("unit") or "no unit recorded"), set()).add(r["item"])
    if units:
        doc.h("Reference instruments")
        doc.p("Bring a calibrated instrument for each of these, or agree another way to compare. List them in the Instruments sheet.")
        doc.table(["Unit", "Needed for"], [[u, sc.short_tags(sorted(t))] for u, t in sorted(units.items())], [4, 13])
    agree = [r["no"] for rows in tests.values() for r in rows if tl.AGREE.lower() in r["accept"].lower()]
    lim = sum(bool(r.get("numeric")) for r in tests["Signals"])
    doc.h("Agree before the tests")
    doc.bullets([*([f"The accepted difference for {lim} measured signals"] if lim else []), *([f"The limits of {len(agree)} tests that say '{tl.AGREE}': {sc.short_tags(agree, 12)}"] if agree else []), *scope_lines(s)])
    for name, _, title in tl.SHEETS:
        if not tests[name]:
            continue
        doc.h(title)
        if name == "FAT" and any(p.get("status") == "existing" for p in s.panels):
            doc.p("Existing panels have no factory test. They are checked on site.")
        rows = []
        for (what, how, accept), rs in grouped(tests[name]).items():
            tags = sc.short_tags(dict.fromkeys(r["item"] for r in rs), 5)
            rows.append([what, tags, len(rs), how, accept])
        doc.table(["Test", "For", "Tests", "How", "Accept when"], rows, [4, 3.6, 1.2, 6.5, 6])
    doc.sign(["Contractor", "Client"])


def scope_lines(s):
    return s.open + s.notes


def om_manual(doc, c):
    s, info = c.scope, c.info
    know = json.loads(CHECKS.read_text(encoding="utf-8"))
    doc.p("For the people who use and look after the system. " + ("It uses what the test record says was installed." if c.judged else "Draft from the survey and the design. Make it again from the filled test record before handover."), bold=not c.judged)
    doc.h("What the system does")
    pr = s.data["project"]
    doc.p(sc.control_text(s.data))
    if isinstance(pr.get("objectives"), list):
        doc.bullets([o.get("objective") if isinstance(o, dict) else o for o in pr["objectives"]])
    elif pr.get("objectives"):
        doc.p(str(pr["objectives"]))
    doc.p(f"It reads {len(s.points)} values and states from {len(s.devices)} devices through {len(s.panels)} panel(s).")
    if s.safety:
        doc.p(f"Life-safety equipment is only read: {sc.compress_tags(sorted(s.safety))}. The safety system's own panel is always right. Never use this system in its place.")
    doc.h("Equipment")
    rows = []
    for b in c.items:
        r = b["rec"]
        rows.append([b["tag"], b["name"], s.where({"zone": r.get("Room id") or b["zone"]}) if b["confirmed"] else b["where"],
                     (" ".join(record.show(r[k]) for k in ("Make", "Model") if r[k]) or NONE) if b["confirmed"] else (" ".join(x for x in (b["make"], b["model"]) if x) or NONE) + (", planned" if b["make"] or b["model"] else ""),
                     (record.show(r["Panel"]) or NONE) if b["confirmed"] else b["panel"] or ("-" if b["kind"] != "device" else NONE), "Recorded on site" if b["confirmed"] else "From the survey, existing" if b["status"] == "existing" else "Planned"])
    doc.table(["Tag", "What", "Place", "Make and model", "Panel", "Source"], rows, [2.8, 4.2, 4, 3.5, 2.2, 2.6])
    doc.h("Every day")
    doc.bullets(["Open the dashboard and look at active alarms first, then at devices that send nothing.", "Check the time of a value before you act on it. An old value is not the present state.",
                 "If a value looks wrong, compare it with the device itself before you change anything.", "Write down each fault, what you did, and the time."])
    rules = s.data["design"].get("control_rules") or []
    if rules:
        doc.h("Automatic functions")
        doc.table(["Equipment", "What it does", "Rule", "Who may take over", "When the link is lost"], [[sc.compress_tags(r["assets"]), r.get("action"), r.get("rule"), r.get("override"), r.get("on_link_loss")] for r in rules], [3, 3.5, 4, 3, 4])
    alarms = [[p["tag"], p.get("description"), *(f"{p['alarm'][k]} {p.get('unit') or ''}".strip() if p["alarm"].get(k) is not None else "-" for k in ("low", "high")), p["alarm"].get("priority")] for p in s.points if isinstance(p.get("alarm"), dict)]
    doc.h("Alarms")
    if alarms:
        doc.table(["Signal", "What", "Low", "High", "Priority"], alarms, [4, 5, 2.5, 2.5, 3])
    else:
        doc.p("No alarm limits are recorded. Agree them with the client, and write them here before handover.")
    doc.h("Routine checks")
    doc.p("The times are general practice. Where the maker's manual or the law asks for more, that comes first.")
    kinds = {}
    for d in s.devices:
        k = next(k for k in know["devices"] if re.search(k["match"], sc.own_text(d), re.I))
        kinds.setdefault(k["name"], (k, []))[1].append(d["tag"])
    doc.table(["What", "Tags", "Routine", "Every year"], [["Panels", sc.compress_tags(p["tag"] for p in s.panels) or "-", f"{know['panel']['often']}: {know['panel']['check']}", know["panel"]["yearly"]]] +
              [[n, sc.short_tags(t), f"{k['often']}: {k['check']}", k["yearly"]] for n, (k, t) in kinds.items()], [3, 3.5, 6, 5])
    doc.table(["Platform", "What to do"], know["platform"], [4, 13])
    doc.h("When something is wrong")
    doc.table(["What you see", "Look at", "Then"], know["faults"], [4.5, 5.5, 7])
    doc.h("Before you repair or replace a device")
    doc.bullets(["Tell the users, because their trends and alarms stop.", "Follow the site's rules for isolating electricity, water and gas. Only qualified people open panels and lines.", "Write down the settings and the last counter value of the old device.",
                 "Set the new device to the same address, ratio and scale.", "Repeat its tests from the test record and update the as-built documents."])
    doc.h("Backups, service and spare parts")
    doc.table(["Item", "Detail"], [[k, record.show(info.get(k))] for k in ("Controller software version", "Platform software version", "Where the backups are kept", "Service contact", "Warranty from", "Warranty until")], [6, 11])
    doc.p("Logins are never written in this manual. Spare parts: agree the list with the makers, and keep it with this manual.")


def results_table(doc, rows, wide=True):
    doc.table(["Test no.", "Item", "What", "Result", "Seen or measured", "By", "Date", "Remarks"],
              [[r["no"], r["item"], r["what"], STATE[r["state"]] + (f": {r['why']}" if r["why"] else ""), seen(r), record.show(r["Tested by"]), record.show(r["when"] or r["Date"]), record.show(r["Remarks"])] for r in rows], [3.6, 2.6, 5, 3.2, 3.5, 2.4, 2, 3.4], empty="-")


def seen(r):
    parts = [record.show(r["Measured or seen"])]
    if r.get("numeric") and r.get("gap") is not None:
        parts.insert(0, f"reference {record.show(r['Reference value'])}, system {record.show(r['System value'])}, difference {r['gap']:g}" + (f", accepted {record.show(r['Accepted difference'])}" if r["Accepted difference"] is not None else ""))
    return "; ".join(x for x in parts if x)


def lists(doc, c):
    for name, cols in (("Deviations", ["No.", "Tag or test no.", "Planned or required", "What was done", "Reason", "Effect", "Decided by", "Status"]), ("Punch List", ["No.", "Tag or test no.", "What is open", "Blocks use", "Owner", "Due", "Closed on", "Status"])):
        doc.h({"Deviations": "Technical deviations", "Punch List": "Punch list"}[name])
        rows = c.rec[name]
        if rows:
            doc.table(["No.", *cols[1:]], [[record.show(r[k]) for k in cols] for r in rows], [1.3, 3, 4.5, 3.5, 3.5, 3, 2.6, 2])
        else:
            doc.p("The record lists none.")
    if c.judged["moves"]:
        doc.p("Differences that the record shows between plan and installation:", bold=True)
        doc.table(["Tag", "What", "Planned", "Installed"], c.judged["moves"], [4, 4, 5, 5])


def commissioning_report(doc, c):
    rows, j = c.judged["rows"], c.judged
    short, line = record.verdict(rows, c.rec)
    doc.p(f"State: {short}. {line}", bold=True)
    doc.p(f"Made on {c.today} from the test record. It holds only what the team recorded. A test without a complete entry is not counted as passed.")
    doc.h("Result by stage")
    t = record.totals(rows)
    doc.table(["Stage", "Tests", "Pass", "Fail", "N/A", "Incomplete", "No result", "State"], [[title, sum(t[n].values()), *t[n].values(), record.verdict(rows, c.rec, (n,))[0] if sum(t[n].values()) else "Nothing to test"] for n, _, title in tl.SHEETS], [7, 1.6, 1.6, 1.6, 1.6, 2.2, 2, 5], empty="-")
    doc.h("People and dates")
    doc.table(["Item", "Detail"], [[k, record.show(c.info.get(k))] for k in record.DETAILS[:11]], [6, 11])
    doc.h("Failed tests")
    bad = [r for r in rows if r["state"] == "fail"]
    results_table(doc, bad) if bad else doc.p("No test is recorded as failed.")
    part = [r for r in rows if r["state"] == "incomplete"]
    if part:
        doc.h("Entries that are not complete")
        doc.p("These have an entry, but something that the result needs is missing or does not agree.")
        results_table(doc, part)
    blank = {}
    for r in rows:
        if r["state"] == "blank":
            blank.setdefault(r["sheet"], []).append(r["no"])
    if blank:
        doc.h("Tests without a result")
        doc.table(["Stage", "Number", "Tests"], [[n, len(v), sc.short_tags(v, 25)] for n, v in blank.items()], [3, 2, 18])
    lists(doc, c)
    doc.h("Test instruments")
    tools = c.rec["Instruments"]
    if tools:
        cols = ["No.", "Instrument", "Make and model", "Serial number", "Calibrated on", "Valid until", "Certificate"]
        doc.table(cols, [[record.show(r[k]) for k in cols] for r in tools], [1.3, 4, 4, 3, 3, 3, 4])
    else:
        doc.p("The record lists no instruments.")
    if j["checks"]:
        doc.h("Questions about the record")
        doc.bullets(j["checks"])
    done = [r for r in rows if r["state"] in ("pass", "na")]
    if done:
        doc.h("Tests passed or not applicable")
        if len(done) > MOST_ROWS:
            doc.p(f"{len(done)} tests. The list is too long for this report: see the test record workbook.")
        else:
            results_table(doc, done)
    doc.sign(["Commissioning engineer", "Contractor", "Client"])


def as_built(doc, c):
    s, items = c.scope, c.items
    yes, no = [b for b in items if b["confirmed"]], [b for b in items if b["installed"] == "No"]
    rest = [b for b in items if not b["confirmed"] and b not in no]
    doc.p(f"Recorded on site: {len(yes)} of {len(items)} items." + (" Not complete." if rest else ""), bold=True)
    doc.p(f"Made on {c.today} from the test record. The tables and drawings show only what somebody recorded as built, with name and date. Planned values are not used in their place.")
    doc.h("As installed")
    if yes:
        doc.table(["Tag", "What", "Room", "Make and model", "Serial number", "Panel", "Cable", "Bus address", "Recorded by, on"],
                  [[b["tag"], b["name"], s.where({"zone": b["rec"]["Room id"]}) or NONE, " ".join(record.show(b["rec"][k]) for k in ("Make", "Model") if b["rec"][k]), record.show(b["rec"]["Serial number"]), record.show(b["rec"]["Panel"]),
                    ", ".join(x for x in (record.show(b["rec"]["Cable type"]), f"{record.show(b['rec']['Cable, m'])} m" if b["rec"]["Cable, m"] is not None else "") if x),
                    "In the test record" if re.search(r"\d+\.\d+\.\d+", record.show(b["rec"]["Address"])) else record.show(b["rec"]["Address"]), f"{b['rec']['Recorded by']}, {record.show(record.day(b['rec']['Date']))}"] for b in yes], [2.6, 3.6, 3.4, 3.4, 3, 2.2, 3.6, 1.9, 3])
    else:
        doc.p("Nothing is recorded as installed yet.")
    if no:
        doc.h("Planned but not installed")
        doc.table(["Tag", "What", "Remarks"], [[b["tag"], b["name"], record.show(b["rec"]["Remarks"])] for b in no], [4, 7, 10])
    if rest:
        doc.h("Not confirmed on site")
        doc.p(f"{len(rest)} items have no complete as-built entry: {sc.compress_tags(b['tag'] for b in rest)}.")
    doc.h("Changes from the plan")
    if c.judged["moves"]:
        doc.table(["Tag", "What", "Planned", "Installed"], c.judged["moves"], [4, 4, 5, 5])
    else:
        doc.p("The record shows no difference between plan and installation." + (" Unconfirmed items may still differ." if rest else ""))
    if yes:
        doc.h("Drawings")
        doc.p("Marks stand where the place was measured on site. An open mark shows only the room.")
        pictures(doc, s, [{**b, "zone": ""} if not b["rec"]["Room id"] else b for b in yes], c.tmp, built=True)
    doc.sign(["Contractor", "Client"])


def handover_report(doc, c):
    rows, rec = c.judged["rows"], c.rec
    short, line = record.verdict(rows, rec)
    given = rec["Handover"]
    late = [r for r in given if str(r["Given"]).lower() not in ("yes", "n/a")]
    loose = [r for r in given if str(r["Given"]).lower() == "yes" and not (r["Received by"] and record.day(r["Date"]))]
    unbuilt = [b["tag"] for b in c.items if not b["confirmed"] and b["installed"] != "No"]
    doc.p(f"Tests: {short}. {line}", bold=True)
    doc.p(f"Made on {c.today} from the test record. It is not an acceptance. The client accepts only by signing.")
    doc.h("Before the client signs")
    blocks = [r for r in record.open_rows(rec, "Punch List") if str(r["Blocks use"]).lower() == "yes"]
    todo = [*([line] if short != "All tests recorded as passed" else []), *([f"{len(blocks)} open punch list point(s) block the use: {', '.join(str(r['No.']) for r in blocks)}."] if blocks else []),
            *([f"{len(unbuilt)} items have no complete as-built entry."] if unbuilt else []), *([f"{len(late)} of {len(given)} handover items are not recorded as given."] if late else []),
            *([f"{len(loose)} handover items are marked as given, but without a receiver or a date."] if loose else []), *([f"{len(c.judged['checks'])} question(s) about the record are listed in the commissioning report."] if c.judged["checks"] else [])]
    doc.bullets(todo) if todo else doc.p("The record shows nothing that is still open.")
    doc.h("What is handed over")
    doc.table(["Kind", "What", "Given", "Reference", "Received by", "Date", "Remarks"], [[record.show(r[k]) for k in record.GIVEN] for r in given], [2.4, 6, 2, 3, 3.6, 2.2, 3.6], empty="-")
    doc.h("System")
    doc.table(["Item", "Detail"], [["Devices", len(c.scope.devices)], ["Panels", len(c.scope.panels)], ["Signals", len(c.scope.points)], ["Use of the system", sc.control_text(c.scope.data)],
                                   *([k, record.show(c.info.get(k))] for k in record.DETAILS[9:])], [6, 11])
    lists(doc, c)
    doc.sign(["Contractor", "Client", "Operator who takes over"])


def as_built_survey(c):
    """The survey with the recorded values, for the 3D page and the architecture drawings. Unconfirmed items keep their old status and are named."""
    data = copy.deepcopy(c.raw)
    rows = {r["tag"]: r for k in ("panels", "devices", "network_nodes") for r in data.get(k) or [] if r.get("tag")}
    absent, open_ = [], []
    for b in c.items:
        r, t = b["rec"], rows[b["tag"]]
        if b["installed"] == "No":
            absent.append(b["tag"])
        elif not b["confirmed"]:
            open_.append(b["tag"])
        else:
            t["status"] = "existing"
            t.pop("action", None)
            planned = b["status"] != "existing"  # what the survey saw stays; what was only planned does not
            for k in ("x", "y", "z", "make", "model", "serial", "address", "zone", "photo_values") if planned else ():
                t.pop(k, None)
            for k, col in (("make", "Make"), ("model", "Model"), ("serial", "Serial number"), ("address", "Address")):
                if r[col] is not None:
                    t[k] = record.show(r[col])
            for k, col in (("x", "x, m"), ("y", "y, m"), ("z", "Height z, m")):
                if record.number(r[col]) is not None:
                    t[k] = record.number(r[col])
            if r["Room id"] in c.scope.zones:
                t["zone"] = r["Room id"]
            if b["kind"] == "device":
                if r["Panel"] in sc.index(c.scope.panels):
                    t["panel"] = r["Panel"]
                cable = {k: v for k, v in (("type", record.show(r["Cable type"]) or None), ("length_m", record.number(r["Cable, m"]))) if v is not None}
                if planned:
                    t.pop("cable", None)
                if cable:
                    t["cable"] = {**cable, "existing": True}
    gone = {t for t in absent if rows[t] in (data.get("devices") or [])}
    # A replaced meter leaves the survey when its successor is confirmed
    old = {d["replaces"] for d in data.get("devices") or [] if d.get("replaces") and d["tag"] in {b["tag"] for b in c.items if b["confirmed"]}}
    if gone | old:
        data["devices"] = [d for d in data["devices"] if d["tag"] not in gone | old]
        data["points"] = [p for p in data.get("points") or [] if p["device"] not in gone | old]
        for d in data["devices"]:
            if d.get("replaces") in old | gone:
                d.pop("replaces")
            if d.get("covered_by") in old | gone:
                d.pop("covered_by")
            if d.get("reads"):
                d["reads"] = [t for t in d["reads"] if t not in old | gone]
        for b in data.get("boundaries") or []:
            if b.get("meters"):
                b["meters"] = [t for t in b["meters"] if t not in old | gone]
        for r in (data.get("design") or {}).get("control_rules") or []:
            r["assets"] = [t for t in r["assets"] if t not in old | gone]
    data.setdefault("gaps", [])
    if open_:
        data["gaps"].append({"item": f"As-built entry of {sc.compress_tags(open_)}", "why_it_matters": "These items still show planned values", "action": "Record them on site in the As-Built sheet", "owner": "Contractor"})
    if set(absent) - gone:
        data["gaps"].append({"item": f"Not installed: {sc.compress_tags(sorted(set(absent) - gone))}", "why_it_matters": "Other items may depend on them", "action": "Decide what takes their place", "owner": "Contractor"})
    return data


class Context:
    pass


MAKE = {"installation-schedule": (installation_schedule, "Installation schedule", True), "test-procedures": (test_procedures, "Test procedures: FAT, installation checks and SAT", True), "om-manual": (om_manual, "Operation and maintenance manual", False),
        "commissioning-report": (commissioning_report, "Testing and commissioning report", True), "as-built": (as_built, "As-built documentation", True), "handover-report": (handover_report, "Handover report", True)}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("survey")
    ap.add_argument("folder")
    ap.add_argument("--record", help="the filled test record")
    ap.add_argument("--only", nargs="+", choices=list(MAKE), metavar="NAME", help=f"only these: {', '.join(MAKE)}")
    ap.add_argument("--pdf", action="store_true", help="also save each document as PDF")
    ap.add_argument("--profile")
    a = ap.parse_args()
    raw = json.loads(pathlib.Path(a.survey).read_text(encoding="utf-8-sig")) if pathlib.Path(a.survey).exists() else {}
    data = sc.load(a.survey)
    sc.report_checks(data)
    c = Context()
    c.raw, c.scope, c.today = raw, tl.Scope(data), dt.date.today().isoformat()
    if not c.scope.devices and not c.scope.panels:
        sys.exit("The survey has no devices or panels, so there is nothing to install or test.")
    c.tests = tl.all_tests(c.scope)
    c.rec = record.read(a.record) if a.record else None
    c.judged = record.judge(c.rec, c.scope) if a.record else None
    c.info = c.rec["info"] if a.record else {}
    c.items = merged(c.scope, c.judged)
    names = a.only or [*BEFORE, *(AFTER if a.record else ())]
    late = [n for n in names if n in AFTER and not a.record]
    if late:
        ap.error(f"{', '.join(late)} needs --record, because it holds only what was recorded on site")
    out = pathlib.Path(a.folder)
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as c.tmp:
        for n in names:
            make, title, wide = MAKE[n]
            doc = Doc(title, house_style.load(a.survey, a.profile, data["project"], {**BEFORE, **AFTER}[n]), data["project"], wide)
            make(doc, c)
            doc.save(out / f"{n}.docx")
            print(f"Wrote {out / n}.docx")
            if a.pdf:
                pdf_out.beside(out / f"{n}.docx")
    for t in c.scope.open + c.scope.notes:
        print("CHECK", t)
    if c.judged:
        if not a.only:
            (out / "as-built-survey.json").write_text(json.dumps(as_built_survey(c), indent=1, ensure_ascii=False), encoding="utf-8")
            print(f"Wrote {out / 'as-built-survey.json'}")
        for t in c.judged["checks"]:
            print("CHECK", t)
        n = {k: sum(r["state"] == k for r in c.judged["rows"]) for k in STATE}
        print("Tests: " + ", ".join(f"{v} {STATE[k].lower()}" for k, v in n.items()))
        print("State: " + ". ".join(record.verdict(c.judged["rows"], c.rec)))


if __name__ == "__main__":
    main()
