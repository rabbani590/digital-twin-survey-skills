"""Every installation check and test that a survey calls for, as plain rows. No result is ever written here."""
import re

import engineering as en
import survey_common as sc

AGREE = "To be agreed before the test"
FLOW = r"flow|water meter|btu|heat meter|thermal energy|steam meter|gas meter"
CLAMP = r"clamp|strap|ultrasonic,? external"
NUMERIC = re.compile(r"^(?!.*\b(status|state|alarm|trip|run|fault|on/off)\b)", re.I)
COUNTER = r"^(k|M)?Wh$|^kVA(r)?h$|^m³$|^m3$|^L$|^l$|^KL$|^kL$|litre|pulse"


class Scope:
    """The part of the survey that is installed and tested, and what was left out and why."""

    def __init__(self, data):
        self.data, self.notes, self.open = data, [], []
        options = [d["tag"] for d in data["devices"] if not sc.in_base(d) and not sc.not_a_device(d)]
        if options:
            self.notes.append(f"Optional or conditional, so not in these documents: {sc.compress_tags(options)}")
        assets = sc.index(data["assets"])
        refused = [d["tag"] for d in en.connected(data) if assets.get(d.get("asset"), {}).get("monitor") is False]
        if refused:
            self.notes.append(f"Left out, because the client does not want this equipment connected: {sc.compress_tags(refused)}")
        self.devices = [d for d in en.connected(data) if d["tag"] not in refused]
        self.by_tag, self.assets = sc.index(self.devices), assets
        self.safety = {d["tag"] for d in self.devices if sc.is_life_safety(d, assets.get(d.get("asset")))}
        rows = [p for p in data["points"] if p["device"] in self.by_tag]
        banned = [p["tag"] for p in rows if p["signal"] in ("AO", "DO") and p["device"] in self.safety]
        if banned:
            self.notes.append(f"Commands on life-safety equipment are not tested, because the system must never send them. Remove them from the survey: {sc.compress_tags(banned)}")
        self.points = [p for p in rows if p["tag"] not in banned]
        self.used = {**data, "devices": self.devices, "points": self.points}
        self.panels = data["panels"]
        self.nodes = [n for n in data["network_nodes"] if sc.in_base(n)]
        self.replaced = {new: old for old, new in sc.replaced(data).items() if new in self.by_tag}
        self.zones, self.floors = sc.index(data["zones"], "id"), sc.index(data["floors"], "id")
        undecided = [d["tag"] for d in self.devices if d.get("status", "unknown") == "unknown" or d.get("action") == "integrate_or_replace"]
        if undecided:
            self.open.append(f"Decide whether these are new, kept or replaced: {sc.compress_tags(undecided)}")
        homeless = [d["tag"] for d in self.devices if not d.get("panel") and any(p["device"] == d["tag"] for p in self.points) and d["tag"] not in sc.read_by(data)]
        if homeless:
            self.open.append(f"Choose the panel or gateway for: {sc.compress_tags(homeless)}")
        assumed = [p["tag"] for p in self.points if p.get("assumed")]
        if assumed:
            self.open.append(f"{len(assumed)} signals come from standard practice, not from the survey. Confirm them before the tests: {sc.short_tags(assumed)}")
        no_range = [p["tag"] for p in self.points if p["signal"] in ("AI", "AO") and not p.get("range")]
        if no_range:
            self.open.append(f"Give the measuring range of: {sc.short_tags(no_range)}")

    def where(self, item):
        z = self.zones.get(item.get("zone"))
        if not z:
            return ""
        return ", ".join(dict.fromkeys(str(x) for x in (z.get("name") or z["id"], self.floors.get(z["floor"], {}).get("name") or z["floor"])))


def text_of(d):
    return sc.own_text(d)


def is_flow(d):
    return bool(re.search(FLOW, text_of(d), re.I)) and not sc.is_electrical(d)


def needs(d, scope):
    """(what must be ready first, shutdown or permission) before one device is fitted."""
    asset = scope.assets.get(d.get("asset"), {})
    if d["tag"] in scope.safety:
        return "Permission of the client's safety officer. Only the licensed safety contractor works on this equipment"
    if sc.is_medical_gas(d, asset, scope.data["project"].get("site_type") == "hospital"):
        return "Permission of the hospital. Only an authorised medical gas contractor opens the line"
    if sc.is_refrigerant_line(d, asset):
        return "Only a qualified refrigeration contractor opens the line"
    if d.get("status") == "existing":
        return "Permission to connect to the existing device"
    if sc.is_electrical(d):
        return "Planned shutdown and a qualified electrician, with the supply proved dead"
    if is_flow(d) and not re.search(CLAMP, text_of(d), re.I):
        return "Line closed, emptied and released by the client"
    if re.search(r"level", text_of(d), re.I) and not re.search(CLAMP, text_of(d), re.I):
        return "Opening on the tank released by the client. Keep drinking water clean"
    if re.search(r"pressure|immersion|thermowell|valve|actuator", text_of(d), re.I) and not re.search(r"duct|room|filter|differential pressure switch|air", text_of(d), re.I):
        return "Line closed or an isolating valve fitted, released by the client"
    return "Access to the room"


def mounting(d):
    """How the position and mounting of one type are checked."""
    t = text_of(d)
    if sc.is_electrical(d):
        return "Check the CT ratio, the direction and the phase of each CT, the voltage connections and their fuses. Never open a CT circuit under load."
    if is_flow(d):
        return "Check the flow direction arrow, the straight pipe before and after the meter against the maker's manual, and that the pipe is full."
    if re.search(r"valve|actuator", t, re.I):
        return "Check that the actuator is fixed to the valve, moves freely by hand, and can be reached for service."
    if re.search(r"level", t, re.I):
        return "Check the mounting height, the empty and full levels, and that nothing stands in the way of the sensor."
    if re.search(r"pressure", t, re.I):
        return "Check the connection for leaks, the isolating valve or tubing, and high and low side when it measures a difference."
    if re.search(r"temperature|humidity|air quality|co2|\biaq\b", t, re.I):
        return "Check that the sensor is away from doors, sun, outlets and heat, or fully in the duct or pocket, as the maker's manual asks."
    return "Compare with the maker's installation manual."


def row(no, item, where, what, how, accept, depends="", **more):
    return {"no": no, "item": item, "where": where, "what": what, "how": how, "accept": accept, "depends": depends, **more}


def installation(s):
    out, cables = [], {c["from"]: c for c in en.cables(s.used)}
    for p in s.panels:
        t = p["tag"]
        if p.get("status") == "existing":
            out.append(row(f"INS-{t}-01", t, s.where(p), "Existing panel: space and supply", "With the client, check the free space, the free channels and the supply. Only a qualified electrician opens the panel.",
                           "There is room, supply and channels for the added devices", "Existing panel"))
            continue
        out.append(row(f"INS-{t}-01", t, s.where(p), "Position, fixing and access", "Compare with the installation schedule. Open the door fully.", "In the planned place, firmly fixed, door opens and labels can be read", s.where(p)))
        out.append(row(f"INS-{t}-02", t, s.where(p), "Supply and earthing", "A qualified electrician checks the breaker, the earth connection and the supply voltage.", f"Matches the approved panel drawing. Earth resistance limit: {AGREE.lower()}", "Panel supply"))
        out.append(row(f"INS-{t}-03", t, s.where(p), "Cable entry, labels and cleanliness", "Look at the glands, cable labels, terminal numbers and the inside of the panel.", "Entries closed, every cable labelled at both ends, no loose parts or dust", "Panel labels"))
    for n in s.nodes:
        if n.get("status") == "new" and n["kind"] in ("switch", "router", "firewall", "gateway", "edge", "server"):
            out.append(row(f"INS-{n['tag']}-01", n["tag"], s.where(n), f"{n.get('name') or n['kind']}: position, supply and label", "Compare with the installation schedule.", "In place, supplied, labelled and accessible", n["kind"]))
    for d in s.devices:
        t, c = d["tag"], cables.get(d["tag"])
        kind = f"{d.get('description') or ''} {d.get('spec') or ''}".strip()
        if d.get("status") == "existing":
            out.append(row(f"INS-{t}-01", t, s.where(d), "Existing device: right one, and in working order", "Compare the nameplate with the survey. Write down its present reading or state.", "It is the device named in the survey and it works", f"Existing, {kind}"))
        else:
            out.append(row(f"INS-{t}-01", t, s.where(d), "Type, position and mounting", f"Compare the nameplate with the order. {mounting(d)}", f"As ordered: {kind}. As the maker's manual asks" if kind else "As ordered, and as the maker's manual asks", kind,
                           together="The type and size that were ordered, mounted as the maker's manual asks"))
        if t in s.replaced:
            out.append(row(f"INS-{t}-OLD", t, s.where(d), f"Old device {s.replaced[t]} taken out of use", "Write down its last reading and serial number. Take a photo.", "Last reading recorded, old device removed or marked as out of use", s.replaced[t]))
        if c and c["status"] != "Existing":
            fire = " The opening between the floors is closed with fire stopping." if "fire stopping" in c["note"] else ""
            out.append(row(f"INS-{t}-CAB", t, f"{t} to {c['to']}", "Cable: route, labels, continuity and insulation", "Disconnect the electronics at both ends first. Test each core, then the insulation with the voltage that the cable maker allows. Measure the length.",
                           f"{c['type']}, labelled {c['cable']} at both ends, no break or short circuit. Insulation limit: {AGREE.lower()}.{fire}", f"{c['type']}, {c['to']}, {c['to_floor'] or 'floor not recorded'}",
                           together=f"The planned cable type, labelled at both ends, no break or short circuit. Insulation limit: {AGREE.lower()}. Openings between floors are closed with fire stopping"))
        elif en.is_wireless(d) and d.get("status") != "existing":
            out.append(row(f"INS-{t}-CAB", t, s.where(d), "Battery or supply, and radio signal at the final place", "Read the signal strength on the device or gateway with doors closed.", f"Lowest signal strength: {AGREE.lower()}", en.protocol_of(d)))
    return out


def fat(s):
    """Factory tests of what is new: panels, network equipment and the software."""
    out, counts, spare, size = [], sc.panel_counts(s.used), sc.spare_percent(s.data), sc.module_channels(s.data)
    by_panel = {}
    for r in en.networks(s.used, spare):
        if not r["read_through"] and r["protocol"] not in ("Pulse", "Not recorded"):
            by_panel.setdefault(r["panel"], {}).setdefault(r["protocol"], []).extend(r["devices"])
    for p in s.panels:
        t = p["tag"]
        if p.get("status") == "existing":
            continue
        n = 0

        def add(what, how, accept, depends=""):
            nonlocal n
            n += 1
            out.append(row(f"FAT-{t}-{n:02}", t, "Factory", what, how, accept, depends))
        add("Panel against the approved drawing", "Compare parts, layout, sizes and labels with the drawing and its revision number.", "Every part matches the approved drawing", "Panel drawing")
        add("Wiring", "Panel without supply. Check each wire from terminal to terminal and pull each one gently.", "Every wire is where the drawing shows it, and firm", "Panel drawing")
        add("Power supply", "Switch on. Measure the 24 V supply without load and with all modules on.", "Inside the voltage range that the maker of the controller gives", "24 V supply")
        n = 9
        for sig in sc.HARDWIRED:
            used = counts.get(t, {}).get(sig, 0)
            n += 1  # each signal type keeps its number
            if not used:
                continue
            total = sc.modules_needed(used, spare, size[sig]) * size[sig]
            how = {"AI": "Feed a known signal into every channel at the low end, the middle and the high end.", "AO": "Command 0, 50 and 100% on every channel and measure the output.",
                   "DI": "Close and open every channel.", "DO": "Switch every channel on and off, and check the relay."}[sig]
            out.append(row(f"FAT-{t}-{n:02}", t, "Factory", f"{sig} channels", how, f"All {total} channels work: {used} used and {total - used} free, by the planned module sizes", f"{used} {sig} used, {total} channels"))
        n = 19
        for protocol, tags in sorted(by_panel.get(t, {}).items()):
            add(f"{protocol} communication", "Connect one device of each type, or a simulator, and read its values.", "The values on the controller equal those on the device or simulator", protocol)
        n = 29
        add("Restart after a power failure", "Switch the supply off and on again.", "The controller starts by itself, keeps its settings, and all outputs go to their safe state", "Restart")
        add("Loss of the network", "Take out the network cable, wait, and put it back.", f"The controller goes on working. Time for which readings are stored: {AGREE.lower()}", "Network loss")
        add("Clock, versions and access", "Read the clock and the software version. Try to log in with the maker's default login.", "Clock and time zone are right, the version is written down, and the default login no longer works", "Access")
    known = [n for n in s.nodes if n["kind"] in ("application", "cloud", "server", "edge")]
    name = ", ".join(n.get("name") or n["tag"] for n in known) or "Platform and dashboards"
    for i, (what, how, accept) in enumerate((
            ("Points on the platform", "Compare the list of points on the platform with the IO summary.", f"All {len(s.points)} points are there, with the right name, unit and place"),
            ("History", "Feed known values for a while and read them back.", "Stored with the right time. " + (f"One reading every {s.data['design']['poll_seconds']:g} s" if s.data["design"].get("poll_seconds") else f"Reading interval: {AGREE.lower()}")),
            ("Alarm message", "Bring one simulated value outside its limit and back.", "The alarm appears, can be acknowledged and clears, and reaches the right people"),
            ("User rights", "Log in once for each type of user.", "Each type of user sees and does only what was agreed"),
            ("Backup and restore", "Make a backup and restore it on a test system.", "The restored system shows the same points and settings")), 1):
        out.append(row(f"FAT-PLATFORM-{i:02}", name, "Factory or office", what, how, accept, f"{len(s.points)} points" if i == 1 else what))
    return out


def numeric(p, d):
    """True when the test compares two numbers."""
    if p["signal"] == "AI":
        return True
    if p["signal"] in ("AO", "DO"):
        return False
    said = f"{p.get('description') or ''} {p['tag']}"
    return bool(p.get("unit")) and bool(NUMERIC.search(said))


def signals(s):
    out = []
    for p in s.points:
        d = s.by_tag[p["device"]]
        unit, span, num = str(p.get("unit") or ""), str(p.get("range") or ""), numeric(p, d)
        name = p.get("description") or p["tag"]
        if d["tag"] in s.safety:
            num = False
            how, accept = "Compare with what the safety system shows on its own panel. Do not trigger the safety system for this test.", "Both show the same state or value"
        elif p["signal"] == "AO":
            how, accept = "With the client's permission, command 0, 50 and 100% and watch the device. Then give back the old setting.", "The device follows each command, and its feedback agrees"
        elif p["signal"] == "DO":
            how, accept = "With the client's permission and with somebody beside the equipment, switch it on and off.", "The equipment follows, and the local switch or stop button still has priority"
        elif num and re.search(COUNTER, unit, re.I):
            how, accept = "Write down the counter on the device and on the system. After some use, compare the two increases.", "The two increases agree within the accepted difference"
        elif num:
            how = ("Compare with the display of the device, and with a calibrated instrument where possible." if p["signal"] == "COMM" else "Compare with a calibrated instrument at the same place. Do this at a low, a middle and a high value if the process allows.")
            accept = "Agrees within the accepted difference, with the right unit and decimals"
            how += " Write down the pair with the largest difference."
        elif p["signal"] == "DI":
            how, accept = "See both states while the equipment is used normally, or at the terminals with the client's permission.", "Both states show correctly, and are not reversed"
        else:
            how, accept = "Compare the system with the display or state of the device.", "Both show the same"
        out.append(row(f"SIG-{p['tag']}", d["tag"], s.where(d), f"{name}, {p['signal']}" + (f", {span} {unit}".rstrip() if span else f", {unit}" if unit else ""), how, accept,
                       "; ".join(x for x in (p["signal"], f"{span} {unit}".strip(), d.get("panel") or "no panel", en.protocol_of(d) or "") if x), numeric=num, point=p))
    return out


def slug(text):
    return re.sub(r"[^A-Za-z0-9]+", "", str(text)).upper()


def communication(s):
    out = []
    for r in en.networks(s.used):
        if r["protocol"] == "Pulse":
            continue
        base = f"COM-{r['panel']}-{slug(r['protocol'])}" + (f"-{r['read_through']}" if r["read_through"] else "")
        where = f"{r['panel']}" + (f", through {r['read_through']}" if r["read_through"] else "")
        tags, dep = sc.compress_tags(r["devices"]), f"{r['protocol']}; {sc.compress_tags(sorted(r['devices']))}"
        n = len(r["devices"])
        out.append(row(f"{base}-01", tags, where, f"{r['protocol']}: every device answers", "Read the address of each device on site and write it in the As-Built sheet. Then read each device from the panel or gateway.",
                       f"{'The device answers' if n == 1 else f'All {n} devices answer'}, and no address is used twice", dep))
        if r["kind"] == "serial":
            out.append(row(f"{base}-02", tags, where, "Bus wiring", "Check speed and parity on every device, the order of the devices, the resistor at both ends of the line, and the screen.",
                           f"Same settings everywhere, one line without branches, ends closed. Planned lines: {r['trunks']}", dep))
        if r["kind"] == "radio":
            out.append(row(f"{base}-02", tags, where, "Radio signal", "Read the signal of each device at the gateway in normal use of the building.", f"Lowest signal strength: {AGREE.lower()}", dep))
        out.append(row(f"{base}-03", tags, where, "Lost readings", "Let it run for the agreed time and count the missing readings.", f"Length of the run and allowed share of missing readings: {AGREE.lower()}", dep))
    hosts = [p["tag"] for p in s.panels if any(d.get("panel") == p["tag"] for d in s.devices)]
    for t in hosts:
        out.append(row(f"COM-{t}-UP-01", t, s.where(sc.index(s.panels)[t]), "Panel to platform, loss and return of the link", "With the client's permission, take out the network cable for a while and put it back.",
                       "An alarm shows the loss, local functions go on, and the link returns by itself. Stored readings arrive with their own time, if storage was agreed", "Link to the platform"))
    return out


def functions(s):
    out, seen = [], {}
    names = {**s.by_tag, **s.assets}
    for r in s.data["design"].get("control_rules") or []:
        tags = [t for t in r["assets"] if t not in s.safety]
        if not tags:
            continue
        seen[tags[0]] = seen.get(tags[0], 0) + 1
        no, dep = f"CTL-{tags[0]}-{seen[tags[0]]:02}", "; ".join(str(r.get(k) or "") for k in ("action", "rule", "override", "on_link_loss"))
        item, where = sc.compress_tags(tags), s.where(names.get(tags[0], {}))
        out.append(row(f"{no}-A", item, where, f"Control: {r.get('action') or 'action not recorded'}", "With the client's permission, bring the condition about slowly, or simulate it at the input.", f"Works as agreed: {r.get('rule') or AGREE.lower()}", dep))
        out.append(row(f"{no}-B", item, where, "Taking over by hand", "Take over while the automatic function is active.", f"{r.get('override') or 'Who may take over: ' + AGREE.lower()}. The hand command wins", dep))
        out.append(row(f"{no}-C", item, where, "Loss of the link during control", "Take out the network cable while the function is active.", str(r.get("on_link_loss") or f"Behaviour: {AGREE.lower()}"), dep))
    for p in s.points:
        a = p.get("alarm")
        if not isinstance(a, dict):
            continue
        d, unit = s.by_tag[p["device"]], str(p.get("unit") or "")
        for k in ("low", "high"):
            if a.get(k) is None:
                continue
            how = "Compare the limit with the settings only. Do not trigger the safety system." if d["tag"] in s.safety else "Simulate a value beyond the limit and back, at the input or in the test mode."
            delay = f", after {a['delay_s']} s" if a.get("delay_s") is not None else ""
            out.append(row(f"ALM-{p['tag']}-{k.upper()}", d["tag"], s.where(d), f"{k.capitalize()} alarm of {p.get('description') or p['tag']}", how, f"Alarm at {a[k]} {unit}".rstrip() + f"{delay}. It clears by itself or after acknowledgement, as agreed", f"{k} {a[k]} {unit}{delay}"))
    for d in s.data["devices"]:
        if d.get("source") == "calculated" and sc.in_base(d):
            out.append(row(f"FUN-{d['tag']}", d["tag"], "Platform", f"Calculated value: {d.get('description') or d['tag']}", "Read all inputs at one moment and calculate the value by hand.", f"Equal to the hand calculation: {d.get('formula') or 'formula ' + AGREE.lower()}", str(d.get("formula") or "")))
    for b in s.data["boundaries"]:
        if b.get("meters") and b.get("id"):
            out.append(row(f"BAL-{b['id']}", sc.compress_tags(b["meters"]), b.get("name") or b["id"], "Balance of main meter and sub-meters", "Compare the main meter with the sum of its sub-meters over the same period.", f"The difference can be explained. Accepted difference: {AGREE.lower()}", sc.compress_tags(b["meters"])))
    if s.safety:
        out.append(row("FUN-SAFETY", sc.compress_tags(sorted(s.safety)), "Site", "Life-safety equipment is only read", "Look for any command to this equipment in the controller and on the platform.", "There is none. The safety system works the same with the new system switched off", sc.compress_tags(sorted(s.safety))))
    for no, what, how, accept in (
            ("FUN-DASHBOARD", "Dashboards and reports", "Open each page with a user of the client. Compare ten values with the devices.", "Pages, names, units and places are right, and the client's users can find their way"),
            ("FUN-RESTART", "Restart of the whole system", "With the client's permission, switch the system off and on.", "Everything returns without help, and no equipment starts by surprise"),
            ("FUN-RUN", "Trial run", "Let the complete system run in normal use for the agreed time.", f"Length of the run and allowed faults: {AGREE.lower()}")):
        out.append(row(no, "System", "Site", what, how, accept, "System"))
    return out


SHEETS = (("FAT", fat, "Factory acceptance test"), ("Installation", installation, "Installation checks"), ("Signals", signals, "Site acceptance test: signal by signal"),
          ("Communication", communication, "Site acceptance test: communication"), ("Functions", functions, "Site acceptance test: functions and trial run"))


def all_tests(s):
    out = {name: make(s) for name, make, _ in SHEETS}
    seen = set()
    for rows in out.values():
        for r in rows:
            base, n = r["no"], 2
            while r["no"] in seen:  # two tags that look the same after shortening
                r["no"], n = f"{base}~{n}", n + 1
            seen.add(r["no"])
    return out


def built_items(s):
    """Everything that gets an as-built line: panels, network equipment and devices."""
    out = []
    for kind, rows in (("panel", s.panels), ("network", [n for n in s.nodes if n["kind"] in ("switch", "router", "firewall", "gateway", "edge", "server")]), ("device", s.devices)):
        for r in rows:
            c = r.get("cable") or {}
            out.append({"tag": r["tag"], "kind": kind, "name": r.get("description") or r.get("name") or "", "status": r.get("status", "unknown"), "row": r, "where": s.where(r),
                        "make": r.get("make") or "", "model": r.get("model") or "", "serial": r.get("serial") or "", "panel": r.get("panel") or "", "zone": r.get("zone") or "",
                        "x": r.get("x"), "y": r.get("y"), "z": r.get("z"), "cable_type": c.get("type") or "", "cable_m": c.get("length_m"), "address": str(r.get("address") or "")})
    return out


HANDOVER = (("Documents", "As-built documents and drawings"), ("Documents", "Operation and maintenance manual"), ("Documents", "Makers' manuals and datasheets"), ("Documents", "Test record with all results"),
            ("Documents", "Calibration certificates of the test instruments"), ("Documents", "Certificates and warranty papers of the devices"), ("Documents", "Approved panel drawings, last revision"),
            ("Software", "Backup of the controller and gateway settings"), ("Software", "Backup of the platform, with the restore steps"), ("Software", "Licences, in the client's name"),
            ("Software", "List of user accounts. Give the logins by a separate, safe way"), ("Software", "Access of the project team removed or agreed"), ("Material", "Spare parts, with a list"), ("Material", "Keys and special tools"),
            ("Training", "Operators"), ("Training", "Maintenance team"), ("Training", "System administrator"), ("Agreement", "Open points with owner and date"), ("Agreement", "Who to call for faults, and in what time they answer"))
