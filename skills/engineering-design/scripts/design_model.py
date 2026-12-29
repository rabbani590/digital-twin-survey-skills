"""What the design documents say, worked out once from survey.json: numbers, functions, risks, gaps, links from finding to item, options and phases.

Quantities come from survey_common.py, engineering.py and architecture.py, so that they agree with the IO summary, the BOM and the drawings.
Nothing here fills a gap. A value that nobody gave is None or "To agree", and it becomes an open point.
"""
import re

import architecture
import engineering as en
import survey_common as sc

SYSTEM = {"electrical": "Electricity", "water": "Water", "hvac": "HVAC", "air_quality": "Air quality", "other": "Other systems"}
CODE = {"electrical": "EL", "water": "WA", "hvac": "HV", "air_quality": "AQ", "other": "OT"}
STATUS = {k: v[0] for k, v in architecture.LOOK.items()}
OPEN = "To agree"
ALARM = r"\b(alarm|trip|fault|leak|smoke|fail(ure|ed)?|overload|low level|high level|overflow|emergency|tamper|dirty|blocked)\b"
RADIO_ONLY = "Wireless. No cable"


class Design:
    """The survey with one view for all documents."""

    def __init__(self, raw, settings=None):
        settings = settings or {}
        if raw["design"].get("spare_percent") is None and settings.get("spare_percent") is not None:
            raw["design"]["spare_percent"] = settings["spare_percent"]
        if isinstance(settings.get("module_channels"), dict):
            raw["design"]["module_channels"] = {**settings["module_channels"], **(raw["design"].get("module_channels") or {})}
        self.models = [m for m in settings.get("models") or [] if isinstance(m, dict) and all(m.get(k) for k in ("match", "make", "model", "source"))]
        self.calculations = []
        self.raw, self.project, self.settings = raw, raw["project"], raw["design"]
        self.system = architecture.build(raw)
        self.assets, self.panels, self.zones = sc.index(raw["assets"]), sc.index(raw["panels"]), sc.index(raw["zones"], "id")
        self.old = sc.replaced(raw)
        self.refused = {t for t, a in self.assets.items() if a.get("monitor") is False}
        every = sc.index(raw["devices"])
        self.unsafe = [p for p in raw["points"] if p["signal"] in ("AO", "DO") and sc.is_life_safety(every[p["device"]], self.assets.get(every[p["device"]].get("asset")))]
        stop = {p["tag"] for p in self.unsafe}
        usable = [d for d in raw["devices"] if d["tag"] not in self.old and d.get("asset") not in self.refused]
        self.calculated = [d for d in usable if sc.not_a_device(d)]
        self.options = [d for d in usable if not sc.in_base(d) and not sc.not_a_device(d)]
        self.devices = [d for d in usable if sc.in_base(d) and not sc.not_a_device(d)]
        self.kit = sc.index(self.devices)
        self.points = [p for p in raw["points"] if p["device"] in self.kit and p["tag"] not in stop]
        self.of = {}
        for p in self.points:
            self.of.setdefault(p["device"], []).append(p)
        # The base scope, in the shape that engineering.py reads
        self.data = {**raw, "devices": self.devices, "points": self.points}
        self.spare = sc.spare_percent(raw)
        self.nets = en.networks(self.data, self.spare)
        self.gates = sc.index(en.gateways(self.data, self.spare, self.nets), "panel")
        self.address = en.device_addresses(self.data)
        self.through = sc.read_by(self.data)
        self.findings = numbered(raw["findings"], "F")
        self.gaps = numbered(sc.group_gaps(raw["gaps"]), "G")
        self.decisions = raw["decisions"]
        self.new = [d for d in self.devices if d.get("status") == "new"]
        self.functions = functions(self)
        self.function_of = {t: f["id"] for f in reversed(self.functions) for t in f["tags"]}

    def panel_of(self, d):
        return d.get("panel") or self.through.get(d["tag"], {}).get("panel")

    def place(self, row):
        z = self.zones.get(row.get("zone"), {})
        return z.get("name") or row.get("zone") or ""

    def status(self, row):
        return STATUS[architecture.status_of(row)]

    def commands(self):
        return [p for p in self.points if p["signal"] in ("AO", "DO")]


def numbered(rows, letter):
    """Rows with an 'id'. A row without one gets the next free number, which can change when rows are added."""
    used, out, n = {r.get("id") for r in rows}, [], 0
    for r in rows:
        if not r.get("id"):
            n += 1
            while f"{letter}-{n:02}" in used:
                n += 1
            r = {**r, "id": f"{letter}-{n:02}", "id_given": False}
        out.append(r)
    return out


def panel_name(tag):
    return "No panel chosen" if tag == "UNASSIGNED" else tag


def many(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


def kind(d):
    """'Energy meter 3' and 'Energy meter 4' are one kind."""
    return re.sub(r"[\s#-]*\d+[a-z]?$", "", str(d.get("description") or d["tag"]), flags=re.I) or d["tag"]


def limits(p):
    a = p.get("alarm") or {}
    unit = f" {p['unit']}" if p.get("unit") else ""
    return ", ".join(f"{k} {a[k]:g}{unit}" for k in ("low", "high") if a.get(k) is not None)


# ---------------------------------------------------------------- functions

def functions(x):
    """One function for each kind of device in each system: measure, alarm, command, calculate. Numbers follow the order of the survey."""
    out, count = [], {}

    def add(system, group, **row):
        code = CODE.get(system, group)
        count[code] = count.get(code, 0) + 1
        out.append({"id": f"FN-{code}-{count[code]:02}", "system": system, "kind": group, **row})

    groups = {}
    for d in x.devices:
        groups.setdefault((d.get("system") or "other", kind(d)), []).append(d)
    for system in sc.SYSTEMS:
        for (s, name), ds in groups.items():
            if s != system:
                continue
            tags = [d["tag"] for d in ds]
            pts = [p for t in tags for p in x.of.get(t, [])]
            if not pts:
                continue
            read = [p for p in pts if p["signal"] not in ("AO", "DO")]
            where = sc.short_tags(dict.fromkeys(d["asset"] for d in ds if d.get("asset"))) or ", ".join(list(dict.fromkeys(filter(None, map(x.place, ds))))[:4])
            why = next((str(d["purpose"]) for d in ds if d.get("purpose")), "")
            if read:
                add(system, "Read", name=f"Read {name[0].lower() + name[1:] if name[1:2].islower() else name}", tags=tags, where=where, purpose=why, values=values(read), points=len(read),
                    normal="Read each value at the agreed interval, and store it with its unit, time and quality",
                    fault="Keep the last value, mark it as old, and raise a communication alarm. Never show zero in place of a missing value",
                    proof="Compare each value with a reading taken at the equipment at the same time")
            state = [p for p in read if p["signal"] in ("DI", "COMM") and not p.get("alarm") and re.search(ALARM, str(p.get("description")), re.I)]
            limit = [p for p in read if p.get("alarm")]
            if state or limit:
                add(system, "Alarm", name=f"Alarm from {name[0].lower() + name[1:] if name[1:2].islower() else name}", tags=tags, where=where, purpose=why, values=values(state + limit), points=len(state + limit),
                    normal="Raise the alarm when the state is active, or when the value passes its limit for the whole delay. Clear it when the value is back",
                    fault="A lost signal is its own alarm. It never counts as normal",
                    proof="Create each alarm once at the device or by simulation, and follow it to closure")
            done = [p for p in pts if p["signal"] in ("AO", "DO")]
            if done:
                add(system, "Command", name=f"Command through {name[0].lower() + name[1:] if name[1:2].islower() else name}", tags=tags, where=where, purpose=why, values=values(done), points=len(done),
                    normal="Send the command only under the control rule, and compare the answer from the equipment with the command",
                    fault="Do what the control rule says for a lost link. The local control at the equipment always wins",
                    proof="Test each command with the operator present, then test the local override and the lost link")
    for d in x.calculated:
        add(d.get("system") or "other", "Calculate", name=f"Calculate {d.get('description') or d['tag']}", tags=[d["tag"]], where=d.get("asset") or "", purpose=d.get("purpose") or "",
            values=str(d.get("formula") or (f"Reading of {d['covered_by']}" if d.get("covered_by") else "Formula to agree")), points=0,
            normal="Work out the value from readings of the same time, and mark it as calculated", fault="Show no value while an input is missing", proof="One worked example, checked by hand")
    return out


def values(points):
    """'Active energy (kWh), Trip (state) and 3 more'."""
    named = list(dict.fromkeys(f"{p.get('description') or p['tag']}" + (f" ({p['unit']})" if p.get("unit") else "") for p in points))
    return ", ".join(named[:8]) + (f" and {len(named) - 8} more" if len(named) > 8 else "")


def alarm_rows(x):
    """[(point, limit or state, delay, priority)]. Analog values without limits are counted, not filled."""
    out, bare = [], []
    for p in x.points:
        if p["signal"] in ("AO", "DO"):
            continue
        a = p.get("alarm") or {}
        if a:
            out.append([p["tag"], p.get("description") or "", limits(p) or "State is active", f"{a['delay_s']:g} s" if a.get("delay_s") is not None else OPEN, str(a.get("priority") or OPEN).capitalize() if a.get("priority") else OPEN])
        elif p["signal"] in ("DI", "COMM") and re.search(ALARM, str(p.get("description")), re.I):
            out.append([p["tag"], p.get("description") or "", "State is active", OPEN, OPEN])
        elif p["signal"] == "AI":
            bare.append(p["tag"])
    return out, bare


def control_rows(x):
    """[(equipment, command, rule, override, on link loss, safe state known)] for every command point in the base scope."""
    rules, out, told = x.settings.get("control_rules") or [], [], set()
    by_asset = {}
    for p in x.commands():
        d = x.kit[p["device"]]
        by_asset.setdefault(d.get("asset") or d["tag"], []).append(p)
    for r in rules:
        mine = [(t, p) for t, ps in by_asset.items() for p in ps if t in r["assets"] or p["device"] in r["assets"]]
        if mine:
            told |= {p["tag"] for _, p in mine}
            out.append([sc.short_tags(dict.fromkeys(t for t, _ in mine)), r.get("action") or values([p for _, p in mine]), r.get("rule") or OPEN, r.get("override") or OPEN, r.get("on_link_loss") or OPEN])
    alike = {}
    for t, ps in by_asset.items():
        left = [p for p in ps if p["tag"] not in told]
        if left:
            alike.setdefault(values(left), []).append(t)
    return out + [[sc.short_tags(tags), what, OPEN, OPEN, OPEN] for what, tags in alike.items()]


# ---------------------------------------------------------------- open points and the release check

def need_registers(x):
    return [p for p in x.points if p["signal"] == "COMM" and not p.get("register")]


def release_checks(x):
    """[(what must be true before anyone builds from the design, open items, where they are)]."""
    wired = [d for d in x.new if not en.is_wireless(d) and x.of.get(d["tag"])]
    comm = {p["device"] for p in x.points if p["signal"] == "COMM"}
    nets_open = [n["name"] or t for t, n in x.system["nodes"].items() if n.get("implied")]
    unlisted = [f"{panel_name(g['panel'])}: {p}" for g in x.gates.values() for p, s in g["protocols"].items() if s != "Listed"]
    unknown = [r["device"] for r in en.power(x.data, x.models) if r["watts"] is None]
    checks = [
        ("Every item is known to be new or existing", [d["tag"] for d in x.devices + x.raw["panels"] if d.get("status") not in ("new", "existing")]),
        ("Every existing meter is either kept or replaced", [d["tag"] for d in x.devices if d.get("action") == "integrate_or_replace"]),
        ("Every device has a panel", [d["tag"] for d in x.devices if x.of.get(d["tag"]) and not x.panel_of(d)]),
        ("Every network device has a clear protocol", [d["tag"] for d in x.devices if d["tag"] in comm and en.kind_of(en.protocol_of(d)) in ("unclear", "other")]),
        ("Every panel is known to read its protocols", unlisted),
        ("Every network device has an agreed address", [t for t, (a, s) in x.address.items() if s not in ("Seen on site", "Given in the survey")]),
        ("Every network value has its register, object or topic", [p["tag"] for p in need_registers(x)]),
        ("No network rule is broken", [f"{panel_name(r['panel'])}, {r['protocol']}" for r in x.nets if r["checks"]]),
        ("Every new cable has a type and a measured length", [d["tag"] for d in wired if not (d.get("cable") or {}).get("existing") and not (sc.is_num((d.get("cable") or {}).get("length_m")) and (d.get("cable") or {}).get("type"))]),
        ("Every new device has a known power supply load", unknown),
        ("Every new panel has a place and a power supply", [p["tag"] for p in x.raw["panels"] if p.get("status") == "new" and not (p.get("zone") and p.get("power_available") and not re.search(r"to be confirmed|not confirmed|unknown", str(p["power_available"]), re.I))]),
        ("The network and platform are agreed", nets_open),
        ("Every point is confirmed on site", [p["tag"] for p in x.points if p.get("assumed")]),
        ("Every command has a rule, an override and a safe state", [r[0] for r in control_rows(x) if OPEN in r]),
        ("Alarm limits are agreed", alarm_rows(x)[1] + [r[0] for r in alarm_rows(x)[0] if OPEN in r]),
        ("No design decision is open", [d["id"] for d in x.decisions if d.get("status") != "decided"]),
        ("No survey gap is open", [g["id"] for g in x.gaps])]
    return [{"check": c, "open": o} for c, o in checks]


# ---------------------------------------------------------------- risks

def risks(x):
    """Risks that people named, then risks that the survey itself shows. The ratings of the second kind are proposals for the risk review."""
    out = [{"source": "Named by a person", "status": "open", "category": "Project", **r} for r in x.raw["risks"]]
    ids, n = {r["id"] for r in out}, 0
    everything = " ".join(str(x.project.get(k) or "") for k in ("access_limits", "scope"))

    def add(category, risk, cause, effect, likelihood, impact, response, owner="To name"):
        nonlocal n
        n += 1
        while f"R-{n:02}" in ids:
            n += 1
        out.append({"id": f"R-{n:02}", "category": category, "risk": risk, "cause": cause, "effect": effect, "likelihood": likelihood, "impact": impact,
                    "response": response, "owner": owner, "status": "open", "source": "Shown by the survey"})
    for f in x.findings:
        if f.get("priority") == "high" and f.get("urgent") is not False:
            add("Site condition", f"A fault seen on site gets worse: {f.get('observation') or f['id']}", f"{f['id']}, {f.get('location') or 'place not recorded'}. Evidence: {f.get('evidence') or 'not recorded'}",
                "Damage, loss of supply or injury before the project starts", "high", "high", f.get("recommendation") or "Inspect now, apart from this project", "Client")
    electrical = [d["tag"] for d in x.new if sc.is_electrical(d)]
    if electrical:
        add("Safety", "Work inside live electrical panels", f"{many(len(electrical), 'new electrical device')} to fit: {sc.short_tags(electrical)}", "Electric shock, arc flash or an unplanned loss of supply",
            "medium", "high", "Plan a shutdown for each panel. Only authorised electrical staff open it, under the site's permit system", "Client and installer")
    inline = [d["tag"] for d in x.new if re.search(r"flow ?meter|water meter|btu meter|heat meter|flow transmitter", sc.own_text(d), re.I) and not re.search(r"clamp|ultrasonic strap", sc.own_text(d), re.I)]
    if inline:
        add("Installation", "Pipes must be drained or cut to fit the meters", f"No clamp-on type is recorded for {sc.short_tags(inline)}", "Water or cooling is off for longer than the client expects", "medium", "medium",
            "Agree shutdown times and isolation valves for each line, or compare a clamp-on meter in the options", "Client and installer")
    safe = [d["tag"] for d in x.devices if sc.is_life_safety(d, x.assets.get(d.get("asset")))]
    if safe or x.unsafe:
        add("Safety", "The new system disturbs life-safety equipment", f"Linked to life-safety equipment: {sc.short_tags(safe or [p['tag'] for p in x.unsafe])}", "A fire, lift or medical system does not work as approved", "low", "high",
            "Read volt-free contacts or the maker's port only, send no command, and get written approval from the owner of that system", "Client")
    if x.commands():
        bad = [r[0] for r in control_rows(x) if OPEN in r]
        add("Operation", "A command acts at the wrong time", f"{many(len(x.commands()), 'command point')}" + (f". No full rule yet for {'; '.join(bad[:3])}" if bad else ". Each one has a rule"),
            "Equipment stops, floods or runs against the operator", "medium" if bad else "low", "high", "Connect no command before its rule, override and safe state are agreed and tested", "Client")
    comm = [d for d in x.devices if any(p["signal"] == "COMM" for p in x.of.get(d["tag"], []))]
    unclear = [d["tag"] for d in comm if en.kind_of(en.protocol_of(d)) in ("unclear", "other")]
    if unclear:
        add("Integration", "Devices cannot be read as planned", f"No clear protocol for {sc.short_tags(unclear)}", "Extra converters, or meters that must be replaced", "medium", "high", "Read the nameplate and the manual, then test one device of each kind", "Survey team")
    blind = sorted({d["tag"] for d in comm if d.get("status") != "new" and any(not p.get("register") for p in x.of[d["tag"]])})
    if blind:
        add("Integration", "The maker of existing equipment does not give its data list", f"No registers or objects yet for {sc.short_tags(blind)}", "Values are missing or wrong, and the work takes longer", "medium", "medium", "Ask for the register map or object list now. Read one device before the design is released", "Client and maker")
    lost = [f"{panel_name(g['panel'])} for {p}" for g in x.gates.values() for p, s in g["protocols"].items() if s == "Not listed"]
    if lost:
        add("Integration", "The chosen panel cannot read a protocol", f"Not on the panel's list: {'; '.join(lost[:5])}", "A converter or another gateway is needed", "high", "medium", "Confirm with the supplier, or add a converter to the BOM", "Design engineer")
    broken = [f"{panel_name(r['panel'])}, {r['protocol']}: {c}" for r in x.nets for c in r["checks"]]
    if broken:
        add("Network", "A network rule is broken", "; ".join(broken[:3]) + (f" and {len(broken) - 3} more" if len(broken) > 3 else ""), "Devices drop out or cannot be reached", "high", "medium", "Correct the design as the checks say", "Design engineer")
    radio = [d["tag"] for d in x.devices if en.is_wireless(d)]
    if radio:
        add("Network", "Radio signal is too weak in part of the building", f"{many(len(radio), 'radio device')}: {sc.short_tags(radio)}. No radio test is recorded in this survey file", "Missing readings, or more gateways", "medium", "medium",
            "Test the signal at the worst places, such as basements and plant rooms, before ordering", "Survey team")
    hub = max(x.gates.values(), key=lambda g: g["points"], default=None)
    if hub and len(x.gates) == 1 and hub["points"] and hub["panel"] != "UNASSIGNED":
        add("Network", "One gateway is a single point of failure", f"{panel_name(hub['panel'])} carries all {many(hub['points'], 'network point')}", "All readings stop together", "low", "medium", "Store readings in the gateway, keep a spare or a saved configuration, and alarm on a lost gateway", "Design engineer")
    waiting = [n["name"] or t for t, n in x.system["nodes"].items() if n.get("implied") and n["band"] in ("Network", "Platform")]
    if waiting:
        add("Cyber security", "The path to the platform is not agreed with site IT", f"Still to confirm: {', '.join(waiting[:4])}", "Late approval, or an unsafe connection into the building network", "medium", "high", "Meet site IT early. Agree a separate network, outgoing connections only, encryption and named accounts", "Client IT")
    assumed = [p["tag"] for p in x.points if p.get("assumed")]
    if assumed:
        add("Scope", "The point list changes after a site check", f"{len(assumed)} of {many(len(x.points), 'point')} come from standard practice, not from the survey", "Module, licence and cost changes", "medium", "medium", "Confirm the points on site before the BOM is ordered", "Survey team")
    bare = [d["tag"] for d in x.new if not en.is_wireless(d) and x.of.get(d["tag"]) and not sc.is_num((d.get("cable") or {}).get("length_m")) and not (d.get("cable") or {}).get("existing")]
    if bare:
        add("Cost", "Cable cost is higher than planned", f"No measured route for {sc.short_tags(bare)}", "Extra cost, or a bus above its length limit", "high", "medium", "Measure the routes before ordering", "Survey team")
    old = [t for t in x.old if t in sc.index(x.raw["devices"])]
    if old:
        add("Operation", "History breaks when a meter is replaced", f"{many(len(old), 'meter')} replaced: {sc.short_tags(old)}", "Bills and trends do not match before and after", "medium", "low", "Write down the last reading of the old meter and the first of the new one, with photos", "Installer")
    if x.project.get("access_limits"):
        add("Schedule", "Work stops because of access limits", "; ".join(map(str, x.project["access_limits"][:4])), "Longer installation", "medium", "medium", "Agree a weekly access plan, permits and escorts before work starts", "Client")
    elif x.new:
        add("Schedule", "Access limits are not known", "The survey records none" + (f". Scope: {everything}" if everything.strip() and len(everything) < 120 else ""), "Longer installation", "medium", "medium", "Ask for working hours, permits and shutdown rules", "Client")
    return out


def level(likelihood, impact):
    n = {"low": 1, "medium": 2, "high": 3}
    if likelihood not in n or impact not in n:
        return "To rate"
    score = n[likelihood] * n[impact]
    return "High" if score >= 6 else "Medium" if score >= 3 else "Low"


# ---------------------------------------------------------------- existing against proposed

def gap_rows(x):
    """One row for each asset, each room with its own devices, and the panels, network and platform."""
    devices = {}
    for d in x.raw["devices"]:
        if not sc.not_a_device(d):
            devices.setdefault(d.get("asset") or f"zone:{d.get('zone') or ''}", []).append(d)
    calculated = {}
    for d in x.raw["devices"]:
        if sc.not_a_device(d) and d.get("asset"):
            calculated.setdefault(d["asset"], []).append(d["tag"])
    out = []

    def row(area, tag, name, system, condition, ds, refused=False, wanted=()):
        # what is there today, whatever happens to it later
        today = [d for d in ds if d.get("status") == "existing"]
        fresh = [d for d in ds if d.get("status") == "new" and sc.in_base(d)]
        later = [d for d in ds if not sc.in_base(d)]
        open_ = [d for d in ds if d.get("status") not in ("new", "existing")]
        kept = [d for d in today if d["tag"] not in x.old and sc.in_base(d)]
        swapped = [d for d in today if d["tag"] in x.old]
        says = []
        if refused:
            state, says = "Left out", ["The client decided not to connect it"]
        else:
            if swapped:
                says.append(f"{sc.short_tags(d['tag'] for d in swapped)} replaced by {sc.short_tags(x.old[d['tag']] for d in swapped)}")
            if kept:
                says.append(f"{sc.short_tags(d['tag'] for d in kept)} kept and read")
            if fresh and not today:
                says.append("Not measured today")
            if calculated.get(tag):
                says.append(f"Calculated: {sc.short_tags(calculated[tag])}")
            if not ds:
                says.append("Not measured today, and nothing is proposed" + ("" if x.assets.get(tag, {}).get("monitor") else ". The client has not decided"))
            missing = [w for w in wanted if not covered(w, [p for d in ds for p in x.of.get(d["tag"], [])])]
            if missing:
                says.append(f"Asked for, but not found by name in the points: {', '.join(missing)}")
            if open_:
                says.append(f"New or existing not known: {sc.short_tags(d['tag'] for d in open_)}")
            state = "Open" if missing or open_ or not ds and not calculated.get(tag) else "Covered by the design" if fresh else "Option only" if later and not kept else "No change needed"
        about = lambda rows: "; ".join(f"{d['tag']} {d.get('description') or ''}".strip() + (f" ({d['existing_condition']})" if d.get("existing_condition") and d.get("status") == "existing" else "") for d in rows[:6]) + (f" and {len(rows) - 6} more" if len(rows) > 6 else "")
        out.append({"area": area, "tag": tag, "name": name, "system": system, "condition": condition, "today": about(today) or "None", "proposed": about(fresh) or ("Option: " + about(later) if later else "None"), "gap": ". ".join(says) or "None", "state": state})
    for a in x.raw["assets"]:
        row("Equipment", a["tag"], a.get("name") or "", SYSTEM.get(a.get("system"), "Not recorded"), a.get("condition") or "Not recorded", devices.get(a["tag"], []), a["tag"] in x.refused, a.get("wanted_points") or ())
    for key, ds in devices.items():
        if key.startswith("zone:"):
            by = {}
            for d in ds:
                by.setdefault(d.get("system"), []).append(d)
            for system, mine in by.items():
                row("Room", key[5:] or "No room recorded", x.place(mine[0]), SYSTEM.get(system, "Not recorded"), "", mine)
    for p in x.raw["panels"]:
        new = p.get("status") == "new"
        need = [w for w, k in (("free space", "spare_space"), ("a power supply", "power_available")) if not p.get(k)]
        out.append({"area": "Panels", "tag": p["tag"], "name": p.get("name") or "", "system": "Control", "condition": "", "today": "None" if new else "Installed", "proposed": "New panel" if new else "Reused" if p.get("status") == "existing" else "To confirm",
                    "gap": f"Not recorded: {' and '.join(need)}" if need else "Space and power are recorded", "state": "Open" if need or p.get("status") not in ("new", "existing") else "Covered by the design"})
    for t, n in x.system["nodes"].items():
        if n["band"] in ("Edge", "Network", "Platform", "Applications") or n.get("implied"):
            state = n["status"]
            out.append({"area": "Network and platform", "tag": t, "name": n["name"], "system": n["band"], "condition": "", "today": "In place" if state == "existing" else "Not recorded" if state == "confirm" else "None",
                        "proposed": "Reused" if state == "existing" else "To confirm" if state == "confirm" else STATUS[state], "gap": n["text"] if n.get("implied") else "Named in the survey", "state": "Open" if state == "confirm" else "No change needed" if state == "existing" else "Covered by the design"})
    return out


def covered(wanted, points):
    words = [w for w in re.findall(r"[a-z0-9]+", str(wanted).lower()) if len(w) > 1 or w.isdigit()] or [str(wanted).lower()]
    return any(all(re.search(rf"\b{re.escape(w)}", f"{p.get('description')} {p['tag']} {p.get('unit')}".lower()) for w in words) for p in points)


# ---------------------------------------------------------------- traceability

def trace(x):
    """(one row for each new item, one row for each finding). Each link says if the survey states it or if only the tag matches."""
    rows, used = [], {}
    decided = {}
    for d in x.decisions:
        for t in d.get("results_in") or []:
            decided.setdefault(t, []).append(d)
    texts = {f["id"]: " ".join(str(f.get(k) or "") for k in ("location", "observation", "recommendation")) for f in x.findings + x.gaps}
    texts.update({g["id"]: f"{g.get('item') or ''} {g.get('action') or ''}" for g in x.gaps})
    spans = {i: sc.tag_ranges(t) for i, t in texts.items()}
    items = [("Device", d) for d in x.new] + [("Option", d) for d in x.options] + [("Panel", p) for p in x.raw["panels"] if p.get("status") == "new"] + [("Network", n) for n in x.raw["network_nodes"] if n.get("status") == "new"]
    for what, d in items:
        mine = decided.get(d["tag"], [])
        chosen = {m["id"] for m in mine}
        stated = [f for f in x.findings if d["tag"] in (f.get("leads_to") or []) or chosen & set(f.get("leads_to") or []) or any(f["id"] in (m.get("based_on") or []) for m in mine)]
        by_tag = [] if stated else [f for f in x.findings if sc.names_tag(d["tag"], texts[f["id"]], spans[f["id"]]) or d.get("asset") and sc.names_tag(d["asset"], texts[f["id"]], spans[f["id"]])]
        old = d.get("replaces")
        cause = stated or by_tag
        for f in cause:
            used.setdefault(f["id"], {"stated": [], "tag": []})["stated" if stated else "tag"].append(d["tag"])
        about = "; ".join(f"{f['id']}: {f.get('observation') or ''}" for f in cause) or (f"Existing {old} is replaced" if old else "")
        basis = "Stated in the survey" if stated else "Same tag. To confirm" if by_tag else "Existing meter is replaced" if old else "Purpose only" if d.get("purpose") else "None recorded"
        signals = x.of.get(d["tag"], [])
        rows.append({"item": d["tag"], "what": d.get("description") or d.get("name") or "", "type": what, "observation": about, "basis": basis,
                     "decision": "; ".join(f"{m['id']}: {m.get('chosen') or 'open'}" for m in mine) or "None recorded", "reason": "; ".join(str(m["reason"]) for m in mine if m.get("reason")),
                     "purpose": d.get("purpose") or "", "points": len(signals), "assumed": sum(bool(p.get("assumed")) for p in signals), "function": x.function_of.get(d["tag"], ""),
                     "gaps": ", ".join(g["id"] for g in x.gaps if sc.names_tag(d["tag"], texts[g["id"]], spans[g["id"]]))})
    back = []
    for f in x.findings:
        u = used.get(f["id"], {"stated": [], "tag": []})
        leads = [t for t in f.get("leads_to") or [] if t not in u["stated"]]
        result = "; ".join(filter(None, [f"Answered by {sc.short_tags(u['stated'])}" if u["stated"] else "", f"Also leads to {', '.join(leads)}" if leads else "", f"Same equipment as {sc.short_tags(u['tag'])}. To confirm" if u["tag"] else ""]))
        back.append([f["id"], f.get("location") or "", f.get("observation") or "", str(f.get("priority") or "Not rated").capitalize(), f.get("recommendation") or "", result or "No item in the design. Repair it apart, or decide"])
    return rows, back


# ---------------------------------------------------------------- options

def compare(decision):
    """Weighted totals from the scores that people gave, and what can be said about the result.

    Total = sum(score x weight) / sum(weight). Suggested scores are used only for an indication and never recommend."""
    options, criteria = decision.get("options") or [], [c for c in decision.get("criteria") or [] if c.get("weight") != 0]
    names, weights = [c["name"] for c in criteria], [1 if c.get("weight") is None else c["weight"] for c in criteria]
    unweighted = [c["name"] for c in criteria if c.get("weight") is None]
    guess, missing, totals, equal = False, [], {}, {}
    for o in options:
        got = []
        for n in names:
            v = (o.get("scores") or {}).get(n)
            if v is None:
                v = (o.get("suggested_scores") or {}).get(n)
                guess = guess or v is not None
            got.append(v)
            if v is None:
                missing.append(f"{o['name']}: {n}")
        full = names and None not in got
        totals[o["name"]] = round(sum(a * b for a, b in zip(got, weights)) / sum(weights), 2) if full else None
        equal[o["name"]] = round(sum(got) / len(got), 2) if full else None
    out = {"names": names, "weights": weights, "totals": totals, "missing": missing, "guess": guess, "best": None, "says": ""}
    if len(options) < 2 or not names:
        out["says"] = "No comparison yet. It needs at least two options and one criterion."
    elif missing:
        out["says"] = f"No recommendation yet. {many(len(missing), 'score')} missing: {'; '.join(missing[:4])}{' and more' if len(missing) > 4 else ''}."
    else:
        rank = sorted(totals, key=lambda k: -totals[k])
        first, second = rank[:2]
        lead = round(totals[first] - totals[second], 2)
        even = max(equal, key=lambda k: equal[k])
        if lead < 0.2:
            out["says"] = f"{first} ({totals[first]:.2f}) and {second} ({totals[second]:.2f}) are too close to separate. Decide on the criterion that matters most."
        else:
            steady = " It also leads when all criteria count the same." if equal[first] == max(equal.values()) else f" With equal weights {even} leads, so the result depends on the weights."
            out["says"] = f"{first} leads with {totals[first]:.2f} of 5, ahead of {second} with {totals[second]:.2f}.{steady}"
            if not guess and not unweighted:
                out["best"] = first
                out["says"] = f"Recommended: {out['says']}"
        if guess:
            out["says"] = f"Indication only, because some scores are suggestions that nobody has confirmed. {out['says']}"
        elif unweighted:
            out["says"] = f"Indication only, because nobody gave a weight for {', '.join(unweighted)}. {out['says']}"
    chosen = decision.get("chosen")
    if chosen and out["best"] and chosen != out["best"]:
        out["says"] += f" The decision is {chosen}, which is not the highest score. The reason must explain it."
    return out


def starter(x):
    """Questions that this survey leaves open, with options and general points for and against. No scores: people give them."""
    out, n = [], 0
    c = lambda *names: [{"name": k, "weight": None, "needed": ""} for k in names]
    o = lambda name, description, gains, limits_: {"name": name, "description": description, "gains": gains, "limits": limits_, "scores": {}, "suggested_scores": {}, "values": {}, "evidence": "", "cost": None, "cost_source": ""}
    taken = " ".join(str(d.get("question")) for d in x.decisions).lower()

    def ask(key, question, based, results, criteria, options):
        nonlocal n
        if re.search(key, taken):
            return
        n += 1
        while f"D-{n:02}" in {d.get("id") for d in x.decisions}:
            n += 1
        out.append({"id": f"D-{n:02}", "question": question, "status": "open", "chosen": "", "reason": "", "decided_by": "", "date": "", "based_on": based, "results_in": results, "criteria": criteria, "options": options})
    # A choice that the survey has already made for each device is not asked again
    link = [d["tag"] for d in x.new if any(p["signal"] == "COMM" for p in x.of.get(d["tag"], [])) and not en.protocol_of(d)]
    if link:
        ask(r"meters? (be )?(read|connect)|wired|wireless", f"How are the {many(len(link), 'new network device')} without a protocol connected?", [], link, c("Fits the building", "Reading interval", "Installation work", "Upkeep over ten years", "Cost"),
            [o("Wired RS-485 bus", "Meters share a bus cable to the panel", "Steady readings at short intervals, no batteries", "Cable routes and fire stopping. One bus is limited in length and devices"),
             o("LoRaWAN radio", "Battery or powered devices send to a radio gateway", "Little cable, simple to extend", "Needs a radio test. Small messages, longer intervals, and batteries to replace"),
             o("Site Ethernet", "Meters with a network port on the site network", "Fast, and simple to find faults", "A port, an address and IT approval for each device")])
    either = [d["tag"] for d in x.devices if d.get("action") == "integrate_or_replace"]
    if either:
        ask(r"integrat|replace", f"Are the {many(len(either), 'existing meter')} read as they are, or replaced?", [], either, c("Accuracy for the purpose", "Shutdown needed", "Risk of failure", "Cost"),
            [o("Read the existing meters", "Connect their port or pulse output", "No shutdown, less material", "Needs a working output, the data list and a known accuracy"),
             o("Replace with new meters", "New meters with a known protocol", "One type, known accuracy, full data list", "Shutdown, more cost, and a break in the history")])
    given = [m for m in x.raw["network_nodes"] if m.get("kind") in ("cloud", "server")]
    if not given:
        ask(r"platform|cloud|host", "Where does the platform run?", [], [], c("Data rules of the client", "Works without internet", "Upkeep by the client", "Growth to more sites", "Yearly cost"),
            [o("On a server at the site", "The platform runs in the building", "Works without internet, data stays on site", "The client looks after the server, backups and updates"),
             o("In the cloud", "Gateways send data out to a hosted platform", "No server on site, simple access from other sites", "Needs internet, a data agreement and a yearly fee"),
             o("Both", "A local store with a copy in the cloud", "Keeps working when the internet is down", "Two systems to keep in step")])
    zones = {p.get("network_zone") or p.get("zone") for p in x.raw["panels"]}
    floors = {x.zones.get(d.get("zone"), {}).get("floor") for d in x.new} - {None}
    if len(x.new) > 20 and len(floors) > 2 and len(zones) < 2:
        ask(r"gateway|panel", f"One central panel, or one for each area? The new devices are on {len(floors)} floors.", [], [p["tag"] for p in x.raw["panels"]], c("Cable length", "Effect of one failure", "Space and power", "Cost"),
            [o("One central panel", "All cables come to one place", "One panel to power and look after", "Long cables, and one failure stops everything"), o("One panel for each area", "Smaller panels near the devices", "Short cables, and a failure stays local", "More panels, power supplies and network points")])
    return out


# ---------------------------------------------------------------- phases

def phases(x):
    """[(title, items, why, ready when)] without dates. A phase given in the survey wins. Otherwise the client's priorities, and commands always after readings."""
    given = {d["tag"]: d["phase"] for d in x.new if d.get("phase")}
    urgent = [f for f in x.findings if f.get("priority") == "high" and f.get("urgent") is not False]
    out = [{"title": "Before phase 1", "items": f"{many(len(urgent), 'urgent finding')} to repair" + (f": {', '.join(f['id'] for f in urgent[:8])}" if urgent else "") + f". {many(sum(bool(c['open']) for c in release_checks(x)), 'open release check')}",
            "why": "Repairs do not wait for the project, and nothing is ordered from an open design", "ready": "Urgent findings are closed, and an engineer has released the design", "tags": []}] if x.new else []
    marks, control = {}, {p["device"] for p in x.commands()}
    ranked = any(d.get("priority") for d in x.new)
    for d in x.new:
        t = d["tag"]
        marks[t] = given.get(t) or ({"high": 1, "medium": 2, "low": 3}.get(d.get("priority"), 1) if ranked else 1)
    last = max(marks.values(), default=0)
    late = [t for t in marks if t in control and t not in given]
    for i in sorted(set(marks.values())):
        mine = [d for d in x.new if marks[d["tag"]] == i and d["tag"] not in late]
        if not mine:
            continue
        first = {x.panel_of(d) for d in mine} - {None}
        seen = {t for r in out for t in r["tags"]}
        boxes = [p for p in x.panels if p in first and p not in seen and x.panels[p].get("status") == "new"]
        names = {}
        for d in mine:
            names[kind(d)] = names.get(kind(d), 0) + 1
        why = "Phase given in the survey" if all(d["tag"] in given for d in mine) else "The client's priority" if ranked else "No priority is recorded, so the readings stay together"
        out.append({"title": f"Phase {i}", "items": (f"Panels {', '.join(boxes)}. " if boxes else "") + ", ".join(f"{n} x {k}" for k, n in list(names.items())[:8]) + (f" and {len(names) - 8} more kinds" if len(names) > 8 else ""),
                    "why": why + (", with the panels that these devices need" if boxes else ""), "ready": "Readings agree with the equipment, and someone acts on them", "tags": boxes + [d["tag"] for d in mine]})
    old = {d["tag"] for d in x.devices if d.get("status") == "existing"} & control
    if late or old:
        out.append({"title": f"Phase {last + 1}", "items": f"Commands through {sc.short_tags(sorted(old) + late)}", "why": "Commands come after the readings are trusted", "ready": "Each command is tested with the operator, with the local override and a lost link", "tags": late})
    if x.options:
        out.append({"title": "Later, if the client agrees", "items": sc.short_tags(d["tag"] for d in x.options), "why": "Optional or conditional scope, priced apart", "ready": "The client orders it", "tags": [d["tag"] for d in x.options]})
    return out, bool(given), ranked
