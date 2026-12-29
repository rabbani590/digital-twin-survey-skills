"""The three Word documents: detailed engineering design, functional design specification, and options with phases."""
import json
import pathlib
import re

import architecture
import design_model as dm
import engineering as en
import house_style
import survey_common as sc

MOST_DRAWINGS = 6
STANDARDS = pathlib.Path(__file__).resolve().parent.parent / "references" / "indian-standards.json"
DRAFT = "DRAFT. Not for construction"


class Word:
    def __init__(self, look, title, x, draft=""):
        from docx import Document
        from docx.shared import Cm, Pt, RGBColor
        self.Cm, self.Pt = Cm, Pt
        self.doc = doc = Document()
        doc.core_properties.author, doc.core_properties.title = "", title
        s = doc.sections[0]
        s.page_width, s.page_height, s.left_margin, s.right_margin = Cm(21), Cm(29.7), Cm(2), Cm(2)
        doc.styles["Normal"].font.name, doc.styles["Normal"].font.size = "Calibri", Pt(10.5)
        house_style.word(doc, look)
        if draft:
            run = s.header.paragraphs[0].add_run(("   |   " if house_style.line(look) else "") + draft)
            run.font.size, run.bold, run.font.color.rgb = Pt(8.5), True, RGBColor(0xA3, 0x47, 0)
        doc.add_heading(title, 0)
        if x.project.get("example"):
            self.para("This site and all its data are made up to show how the document looks.", "Example only.")
        about = [f"{k}: {x.project[f]}" for k, f in (("Client", "client"), ("Site", "site"), ("Survey date", "survey_date"), ("Revision", "revision")) if x.project.get(f)]
        if about:
            self.para("   |   ".join(about))

    def head(self, text, size=1):
        self.doc.add_heading(text, size)

    def para(self, text, lead=None, style=None):
        p = self.doc.add_paragraph(style=style)
        if lead:
            p.add_run(lead + " ").bold = True
        p.add_run(str(text))
        return p

    def bullets(self, items):
        for t in items:
            self.para(t, style="List Bullet")

    def table(self, headers, rows, widths, empty="Not recorded", bold_first=True):
        from docx.oxml import OxmlElement
        t = self.doc.add_table(rows=1, cols=len(headers), style="Light Grid Accent 1")
        t.autofit = False
        for c, h in zip(t.rows[0].cells, headers):
            c.text = h
        t.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
        for r in rows:
            row = t.add_row()
            row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
            for c, v in zip(row.cells, r):
                c.text = empty if v in (None, "") else str(v)
        for i, row in enumerate(t.rows):
            for j, (c, w) in enumerate(zip(row.cells, widths)):
                c.width = self.Cm(w)
                for p in c.paragraphs:
                    p.paragraph_format.space_after = self.Pt(2)
                    p.paragraph_format.keep_with_next = len(t.rows) <= 8 and i < len(t.rows) - 1
                    for run in p.runs:
                        run.font.size, run.bold = self.Pt(9), i == 0 or bold_first and j == 0
        for col, w in zip(t.columns, widths):
            col.width = self.Cm(w)
        self.doc.add_paragraph()

    def picture(self, canvas, what):
        image, (w, h) = canvas.png()
        self.para(what, f"{canvas.title}.").paragraph_format.keep_with_next = True
        self.doc.add_picture(image, width=self.Cm(w * min(17 / w, 19.5 / h)))
        self.doc.inline_shapes[-1]._inline.docPr.set("descr", f"{canvas.title}. {what}")

    def sign(self, who):
        self.head("Review and signature")
        self.para("This document stays a draft until a qualified engineer has checked it and signed here. Software prepared it from the survey, and that is not an engineering approval.")
        self.table(["Step", "Name", "Qualification or licence", "Signature", "Date"], [[w, "", "", "", ""] for w in who], [3.6, 4, 4, 3.2, 2.2], empty="")


def number(v, unit=""):
    return dm.OPEN if v is None else f"{v:g}{unit}"


def edge_rows(x):
    """The way of the data from each panel to the users."""
    n, out = x.system["nodes"], {}
    for l in x.system["links"]:
        if "system" in n[l["from"]] or n[l["from"]]["band"] == "Protocol converters":
            continue
        key = (n[l["to"]]["band"], architecture.title_of(n[l["to"]]), l["link"], architecture.LOOK[l["status"]][0])
        out.setdefault(key, []).append(l["from"])
    return [[sc.short_tags(src), to, how, status] for (_, to, how, status), src in sorted(out.items(), key=lambda i: -architecture.BANDS.index(i[0][0]))]


def standards(x):
    """Entries to check for this design, or None when the list is not in the pack."""
    if not STANDARDS.exists():
        return None
    entries = json.loads(STANDARDS.read_text(encoding="utf-8")).get("entries") or []
    domains = {d.get("system") for d in x.devices + x.raw["assets"]} | {"automation"}
    return [e for e in entries if e.get("status") == "current" and {"solution", "spec"} & set(e.get("documents") or []) and domains & set(e.get("domains") or [])]


def calculations(w, results):
    """Results of the engineering-calculations skill, as they stand. Nothing is calculated here."""
    rows = []
    for r in results:
        value = r.get("result")
        rows.append([r.get("item"), r.get("title"), "Open" if value is None else f"{value:g}" if sc.is_num(value) else value, r.get("unit") or "-", str(r.get("status") or "open").capitalize()])
    if rows:
        w.head("Equipment calculations")
        w.para("Taken from the engineering calculations. That workbook shows each formula and input.")
        w.table(["Item", "Calculation", "Result", "Unit", "Status"], rows, [3.4, 6, 2.6, 2, 3])


def detailed_design(x, look, path):
    w = Word(look, "Detailed engineering design", x, DRAFT)
    pr, ds = x.project, x.settings
    checks = dm.release_checks(x)
    left = [c for c in checks if c["open"]]
    w.para(f"{dm.many(len(left), 'release check')} of {len(checks)} still open. Do not order or build from this document. The list is under Release checks." if left else
           "All release checks are closed in the survey data. A qualified engineer must still check and sign this document.", "Status: draft.")

    w.head("Basis of design")
    if pr.get("scope"):
        w.para(pr["scope"], "Survey scope.")
    w.para(sc.control_text(x.raw), "What the system may do.")
    goals = pr.get("objectives") or []
    w.para("; ".join(str(g.get("objective") if isinstance(g, dict) else g) for g in goals) or "Not recorded. Ask the client before the design is released.", "Objectives.")
    w.table(["Design value", "Used here", "Where it comes from"], [
        ["Spare capacity", f"{x.spare:g}%", "Given" if ds.get("spare_percent") is not None else "Assumption"],
        ["Channels per I/O module", ", ".join(f"{k} {v}" for k, v in sc.module_channels(x.raw).items()), "Given" if ds.get("module_channels") else "Assumption"],
        ["Time between readings", f"{ds.get('poll_seconds') or en.POLL_SECONDS:g} s", "Agreed with the client" if ds.get("poll_seconds") else "Assumption"],
        ["Stored readings during a lost link", number(ds.get("buffer_hours"), " hours"), "Agreed with the client" if ds.get("buffer_hours") else "Open"],
        ["History", number(ds.get("history_days"), " days"), "Agreed with the client" if ds.get("history_days") else "Open"],
        ["Devices on one RS-485 trunk", f"{en.TRUNK_DEVICES}, with spare included", "RS-485 limit of 32 unit loads, with the controller"]], [5.4, 5.8, 5.8])
    if ds.get("assumptions"):
        w.para("", "Assumptions.").paragraph_format.keep_with_next = True
        w.bullets(ds["assumptions"])
    if pr.get("exclusions"):
        w.para("", "Not included.").paragraph_format.keep_with_next = True
        w.bullets(pr["exclusions"])

    w.head("Existing and proposed")
    gaps, rows = dm.gap_rows(x), []
    for s in [*dict.fromkeys(g["system"] for g in gaps)]:
        mine = [g for g in gaps if g["system"] == s]
        rows.append([s, len(mine), sum(g["today"] != "None" and g["today"] != "Not recorded" for g in mine), sum(g["state"] == "Covered by the design" for g in mine), sum(g["state"] == "Open" for g in mine),
                     sum(g["state"] in ("Left out", "Option only") for g in mine)])
    w.table(["System", "Items", "Measured or in place today", "Covered by the design", "Open", "Left out or option"], rows, [3.8, 2, 3.4, 3, 2, 2.8])
    w.para("The risk and gap register lists each item.")

    try:
        drawn = architecture.drawings(x.system, look["colour"])
    except ImportError:
        drawn = []
        w.para("The drawings are missing, because Pillow is not installed.")
    if drawn:
        w.head("System architecture")
        w.para("Dashed boxes are optional, or still to be confirmed.").paragraph_format.keep_with_next = True
        for _, canvas, what in drawn[:MOST_DRAWINGS]:
            w.picture(canvas, what)
        if len(drawn) > MOST_DRAWINGS:
            w.para(f"{len(drawn) - MOST_DRAWINGS} more drawings are in the system architecture file.")

    w.head("Field devices")
    w.para("Quantities are the base scope. The technical specification gives the full data of each new type.")
    for s in sc.SYSTEMS:
        groups = {}
        for d in x.devices:
            if (d.get("system") or "other") == s:
                groups.setdefault((dm.kind(d), d.get("spec") or "", x.status(d), en.protocol_of(d) or ""), []).append(d)
        if groups:
            w.head(dm.SYSTEM[s], 2)
            w.table(["Device", "Quantity", "Tags", "Data", "Link", "Status"], [[k, len(ds_), sc.short_tags(d["tag"] for d in ds_), spec, link or ", ".join(dict.fromkeys(p["signal"] for d in ds_ for p in x.of.get(d["tag"], []))), st]
                                                                              for (k, spec, st, link), ds_ in groups.items()], [3.8, 1.6, 3.6, 3.6, 2.4, 2])

    w.head("Panels, controllers and gateways")
    counts, channels, power = sc.panel_counts(x.data), sc.module_channels(x.raw), en.power(x.data, x.models)
    rows, loads = [], []
    for tag, c in counts.items():
        g, p = x.gates.get(tag, {}), x.panels.get(tag, {})
        name = dm.panel_name(tag)
        mods = [f"{sc.modules_needed(c[s], x.spare, channels[s])} x {s}" for s in sc.HARDWIRED if c[s]]
        rows.append([name, x.status(p) if p else "Open", ", ".join(f"{s} {c[s]}" for s in sc.HARDWIRED if c[s]) or "None", ", ".join(mods) or "None", c["COMM"], g.get("serial_ports", 0),
                     "; ".join(f"{k}: {v.lower()}" for k, v in g.get("protocols", {}).items()) or "None"])
        mine = [r for r in power if r["panel"] == tag]
        known = sum(r["watts"] or 0 for r in mine)
        unknown = [r["device"] for r in mine if r["watts"] is None]
        size = "Not known" if unknown and not known else ("At least " if unknown else "") + f"{known * (1 + en.SUPPLY_MARGIN / 100):g} W"
        loads.append([name, f"{known:g} W" if known or not unknown else "Not known", size, sc.short_tags(unknown) if unknown else "None", p.get("power_available") or "", p.get("spare_space") or ""])
    w.table(["Panel", "Status", "Wired points", f"Modules with {x.spare:g}% spare", "Network points", "RS-485 ports", "Protocols, and the panel's own list"], rows, [2.4, 2, 2.8, 2.8, 1.8, 1.6, 3.6])
    w.para(f"Field device load at {en.VOLTS} V, with {en.SUPPLY_MARGIN}% reserve. The controller and its modules are not in it.").paragraph_format.keep_with_next = True
    w.table(["Panel", "Known load", "Supply size", "Devices with no known load", "Power at the panel", "Space"], loads, [2.4, 2, 2.6, 4, 3.4, 2.6])

    if x.nets:
        w.head("Field networks")
        w.table(["Panel", "Network", "Devices", "Points", "Trunks", "Measured cable", "To correct"],
                [[dm.panel_name(r["panel"]), r["protocol"] + (f", through {r['read_through']}" if r["read_through"] else ""), len(r["devices"]), r["points"], r["trunks"] or "-",
                  (number(r["length_m"], " m") if r["length_m"] is not None else "None") + (f", {len(r['length_missing'])} not measured" if r["length_missing"] else "") if r["kind"] in ("serial", "bus") else "-", "; ".join(r["checks"]) or "Nothing"] for r in x.nets],
                [2.4, 3.4, 1.7, 1.5, 1.5, 2.9, 3.6])
        w.para("The integration specification holds the address and data list of each device.")
    cables = [c for c in en.cables(x.data) if c["status"] != "Existing"]
    if cables:
        w.head("New cables")
        kinds = {}
        for c in cables:
            kinds.setdefault(c["type"], []).append(c)
        w.table(["Cable", "Runs", "Measured length", "Runs without a length", "Runs through a floor"], [[k, len(v), f"{sum(c['length_m'] or 0 for c in v):g} m", sum(c["length_m"] is None for c in v), sum("Passes a floor" in c["note"] for c in v)] for k, v in kinds.items()], [6, 2, 3, 3, 3])
        w.para("Lengths are without waste. The cable schedule of the BOM lists each run.")

    w.head("From the panels to the users")
    w.table(["From", "To", "Link", "Status"], edge_rows(x), [5, 5, 4.4, 2.6])
    w.para("The rules for security, storage and lost links are in the integration specification.")

    if x.commands():
        w.head("Control")
        w.para("Life-safety equipment is only read. The local control at the equipment always wins.")
        w.table(["Equipment", "Command", "Rule", "Who may override", "If the link fails"], dm.control_rows(x), [3.2, 4, 3.6, 3, 3.2])

    calculations(w, x.calculations)

    w.head("How the numbers are worked out")
    w.table(["Number", "Rule"], [["I/O modules", "Points x (1 + spare), divided by the channels of one module, rounded up. For each panel and signal type apart"],
                                 ["RS-485 trunks", f"Devices x (1 + spare), divided by {en.TRUNK_DEVICES}, rounded up"],
                                 ["24 V supply", f"Sum of the known device loads x {1 + en.SUPPLY_MARGIN / 100:g}. A two-wire transmitter counts {en.VOLTS} V x {en.LOOP_MA} mA"]], [4.4, 12.6])

    listed = standards(x)
    w.head("Standards to check")
    if listed:
        w.para("If the site is in India, a qualified engineer must confirm which of these apply, with the edition and local adoption. Naming a standard here does not say that the design meets it.")
        w.table(["Standard", "Title", "Edition", "Checked"], [[e.get("number"), e.get("title"), e.get("edition"), (e.get("checked_on") or "") + ("" if e.get("verified") else " (not verified)")] for e in listed], [4.4, 7, 2.6, 3])
    else:
        w.para("The engineer must name the standards, editions and local rules that apply. This document does not say that the design meets any standard.")

    if x.decisions:
        w.head("Design decisions")
        w.table(["No.", "Question", "Decision", "Decided by"], [[d["id"], d.get("question"), d.get("chosen") if d.get("status") == "decided" else "Open", " ".join(filter(None, [d.get("decided_by"), d.get("date")])) or "-"] for d in x.decisions], [1.6, 7, 5, 3.4])

    w.head("Release checks")
    w.para("Close each open line before anyone orders or builds from this design.")
    w.table(["What must be true", "Result", "Open items"], [[c["check"], "Closed" if not c["open"] else f"Open: {len(c['open'])}", sc.short_tags(c["open"], 5) if c["open"] else "-"] for c in checks], [7, 2.4, 7.6])
    w.sign(["Prepared", "Checked by a qualified engineer", "Approved for the client"])
    w.doc.save(path)
    return {"checks": len(checks), "open": len(left)}


SYSTEM_FUNCTIONS = (
    ("Collect", "Give each reading its time at the source, its unit and a quality mark", "A reading without a time is not stored", "Compare the time of ten readings with a reference clock"),
    ("Lost device", "Mark the values of a silent device as old and raise one alarm for the device, not one for each value", "All devices of one bus silent: one alarm for the bus", "Disconnect one device, then one bus"),
    ("Lost link", "Keep readings in the gateway, and send them in order when the link is back", "Storage full: the oldest readings go first, and the loss is logged", "Cut the link for the agreed time, then check for gaps"),
    ("Restart", "Come back after a power cut without help, and send no command by itself", "A device that does not come back raises an alarm", "Switch the panel off and on"),
    ("Alarm handling", "Detect, notify, acknowledge, assign, correct, and check that the value is back to normal. Log each step with name and time", "Nobody acknowledges: tell the next person", "Follow one alarm to closure"),
    ("History", "Keep readings for the agreed time. Show gaps as gaps", "A changed or corrected value keeps the first value and the name of the person", "Read back a day, with a gap in it"),
    ("Access", "Named accounts, each with the least rights that the work needs", "Repeated wrong logins lock the account and are logged", "Try each action with each role"),
    ("3D page", "Shows survey data, and readings loaded from a file. It has no live connection to any protocol", "Old or missing readings are shown as such", "Open the page without a network"))


def functional_design(x, look, path):
    w = Word(look, "Functional design specification", x, "DRAFT. For review")
    w.para(f"What the system does, function by function, in a form that can be tested. It has {dm.many(len(x.functions), 'function')} for the equipment and {len(SYSTEM_FUNCTIONS)} for the system itself.")
    w.para(sc.control_text(x.raw), "Limits.")
    w.para("Life-safety equipment is only read. The system does not replace fire, gas, medical or lift alarms.")
    if x.unsafe:
        w.para(f"Left out, because life-safety equipment is only read: {sc.short_tags(p['tag'] for p in x.unsafe)}.", "Commands removed.")
    if not x.functions:
        w.para("The survey has no points yet, so there are no equipment functions. Add the points first.")
    guess = sum(bool(p.get("assumed")) for p in x.points)
    if guess:
        w.para(f"{guess} of {dm.many(len(x.points), 'point')} come from standard practice. Confirm them on site.", "Assumed points.")

    w.head("Functions for each system")
    for s in sc.SYSTEMS:
        mine = [f for f in x.functions if f["system"] == s]
        if not mine:
            continue
        w.head(dm.SYSTEM[s], 2)
        w.table(["No.", "Function", "Devices", "Equipment or place", "Values", "Why"], [[f["id"], f["name"], sc.short_tags(f["tags"], 4), f["where"], f["values"], f["purpose"] or "Not recorded"] for f in mine], [2, 3.4, 3, 2.8, 3.6, 2.2])
    seen = {f["kind"]: f for f in x.functions}
    if seen:
        w.head("How each type of function works")
        w.table(["Type", "Normal", "When something is wrong", "How it is tested"], [[k, f["normal"], f["fault"], f["proof"]] for k, f in seen.items()], [2, 5.2, 5.2, 4.6])

    w.head("Alarms")
    rows, bare = dm.alarm_rows(x)
    if rows:
        groups = {}
        for tag, name, when, delay, first in rows:
            groups.setdefault((name, when, delay, first), []).append(tag)
        w.table(["Points", "Alarm", "When", "Delay", "Priority"], [[sc.short_tags(t, 4), *k] for k, t in groups.items()], [4.6, 4.4, 3.6, 2.2, 2.2])
    if bare:
        w.para(f"{dm.many(len(bare), 'measured value')} without limits: {sc.short_tags(bare)}. The client or the datasheet must give them.", "Limits to agree.")
    if not rows and not bare:
        w.para("No alarm points are recorded.")

    if x.commands():
        w.head("Control")
        w.para("No command is connected before its whole line is filled and agreed.")
        w.table(["Equipment", "Command", "Rule", "Who may override", "If the link fails"], dm.control_rows(x), [3.2, 4, 3.6, 3, 3.2])
        w.para("The order for each command: check that the local switch allows it, check the rule, send the command, wait for the answer from the equipment, and raise an alarm when the answer does not come.", "Sequence.")
    if x.raw["boundaries"]:
        w.head("Balances")
        w.table(["Balance", "Meters", "Covers", "Leaves out"], [[b.get("name") or b.get("id"), sc.short_tags(b.get("meters") or []), sc.short_tags(b.get("includes") or []), ", ".join(map(str, b.get("excludes") or [])) or "Nothing recorded"] for b in x.raw["boundaries"]], [4, 4.4, 4.4, 4.2])

    w.head("Functions of the system itself")
    w.table(["No.", "Function", "Normal", "When something is wrong", "How it is tested"], [[f"FN-SY-{i:02}", *r] for i, r in enumerate(SYSTEM_FUNCTIONS, 1)], [2, 2.4, 5, 4, 3.6])
    keep = [("Time between readings", "poll_seconds", " s"), ("Storage during a lost link", "buffer_hours", " hours"), ("History", "history_days", " days")]
    w.table(["Value", "Agreed"], [[n, number(x.settings.get(k), u)] for n, k, u in keep], [8, 9])
    w.head("Users")
    w.table(["Role", "May see", "May do"], [["Operator", "Values, alarms and drawings", "Acknowledge an alarm and add a note" + (". Send a command that the rule allows" if x.commands() else "")], ["Engineer", "The same, with history and device state", "Change alarm limits. Each change is logged"],
                                             ["Manager", "Reports and open alarms", "Read"], ["Administrator", "Accounts and settings", "Give and take away access"]], [3.4, 6.4, 7.2])
    w.para("These roles are a proposal. The client names the people.")
    w.sign(["Prepared", "Checked by a qualified engineer", "Agreed by the client"])
    w.doc.save(path)
    return {"functions": len(x.functions)}


def options(x, look, path):
    w = Word(look, "Solution options and phased strategy", x, "INTERNAL")
    w.para("Weights and scores come from people. This document only adds them up, and shows when the result is too thin to use.")
    if not x.decisions:
        w.para("No question is recorded yet. Run the script with --start-decisions to get the questions that this survey leaves open.")
    for d in x.decisions:
        r = dm.compare(d)
        w.head(f"{d['id']}: {d.get('question') or 'Question not recorded'}")
        if d.get("status") == "decided":
            w.para(f"{d['chosen']}, by {d['decided_by']}{', ' + str(d['date']) if d.get('date') else ''}. {str(d.get('reason') or 'No reason is recorded. Add it').rstrip('.')}.", "Decided:")
        w.para(r["says"], "Result.")
        for lead, key in (("Based on:", "based_on"), ("Brings:", "results_in")):
            if d.get(key):
                w.para(sc.short_tags(d[key]) + ".", lead)
        opts = d.get("options") or []
        if opts:
            w.table(["Option", "What it is", "For", "Against", "Evidence"], [[o["name"], o.get("description"), o.get("gains"), o.get("limits"), o.get("evidence") or "None yet"] for o in opts], [2.8, 3.8, 3.6, 3.8, 3])
        crit = d.get("criteria") or []
        if any(o.get("values") for o in opts) or any(c.get("needed") for c in crit):
            w.para("Compared with what the site needs", None).paragraph_format.keep_with_next = True
            wide = 11 / max(1, len(opts))
            w.table(["Criterion", "Needed", *(o["name"] for o in opts)], [[c["name"], c.get("needed") or dm.OPEN, *((o.get("values") or {}).get(c["name"]) for o in opts)] for c in crit], [3, 3, *[wide] * len(opts)])
        if r["names"] and len(opts) > 1:
            def cell(o, n):
                a, b = (o.get("scores") or {}).get(n), (o.get("suggested_scores") or {}).get(n)
                return f"{a:g}" if a is not None else f"{b:g} (suggested)" if b is not None else "No score"
            wide = 11.5 / len(opts)
            weight = {c["name"]: "Not given" if c.get("weight") is None else f"{c['weight']:g}" for c in crit}
            rows = [[n, weight[n], *(cell(o, n) for o in opts)] for n in r["names"]]
            rows.append(["Weighted score, of 5", "", *("-" if r["totals"][o["name"]] is None else f"{r['totals'][o['name']]:.2f}" for o in opts)])
            w.table(["Criterion", "Weight", *(o["name"] for o in opts)], rows, [3.5, 2, *[wide] * len(opts)], empty="")
        if any(o.get("cost") is not None for o in opts):
            w.table(["Option", "Cost", "Source"], [[o["name"], f"{o['cost']:,.0f}" if o.get("cost") is not None else "Not priced", o.get("cost_source") or "-"] for o in opts], [6, 4, 7])
            w.para("The cost is beside the score and is not mixed into it, unless cost is one of the criteria.")

    w.head("Phased strategy")
    rows, given, ranked = dm.phases(x)
    w.para("What comes first and why. The implementation plan holds tasks and durations.")
    if not given:
        w.para("The survey gives no phases, so this order is a proposal" + (" from the client's priorities." if ranked else ". Ask the client which readings matter most."), "Proposal.")
    w.table(["Phase", "What", "Why then", "Ready when"], [[r["title"], r["items"], r["why"], r["ready"]] for r in rows] or [["None", "The survey has no new devices", "-", "-"]], [3, 5.6, 4.2, 4.2])
    w.doc.save(path)
    return {"decisions": len(x.decisions), "phases": len(rows)}
