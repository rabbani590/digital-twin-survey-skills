"""Client wording for the solution document. Every line is chosen from what the survey holds, never from the site type alone."""
import re

import survey_common as sc

# Subjects a general sentence may mention, and the words in a survey that prove the site has them.
SUBJECTS = ((r"laundr", r"laundr"), (r"kitchen", r"kitchen|canteen|restaurant"), (r"hot water", r"hot water|boiler|calorifier|heat pump|geyser"), (r"chilled water|chiller", r"chill"),
            (r"air handling", r"\bahu|air handling|fahu"), (r"refrigerat|cold room", r"refrigerat|cold (room|stor)|freez|ammonia"), (r"compressed air", r"compressed air|air compressor"),
            (r"steam", r"steam|boiler"), (r"furnace", r"furnace|kiln|oven"), (r"lift|escalator", r"\blift|elevator|escalator"), (r"lighting|\blit\b", r"light"), (r"tenant", r"tenant"),
            (r"dyeing|washing", r"dye|wash"), (r"humidification", r"humidif"), (r"batter", r"batter|\bups\b"), (r"transformer", r"transformer"), (r"halls?\b", r"\bhall|ballroom|banquet"),
            (r"overflow|tank", r"tank|sump"), (r"\bco2\b", r"co2"), (r"dock", r"dock"), (r"cooling|cooled|ventilation", r"chill|\bahu|air handling|\bfan|cooling|\bac\b|vrf|split|hvac"),
            (r"pump", r"pump"), (r"water", r"water"))


def survey_text(data):
    """Names and descriptions of what is on this site."""
    rows = data["assets"] + data["zones"] + data["devices"] + data["findings"]
    return " ".join(str(v) for r in rows for k, v in r.items() if k in ("name", "type", "medium", "description", "observation", "location") and v).lower()


def true_here(lines, data):
    """(sentences whose subjects are all on this site, the rest)."""
    text = survey_text(data)
    keep = [t for t in lines if all(re.search(proof, text) for rx, proof in SUBJECTS if re.search(rx, t, re.I))]
    return keep, [t for t in lines if t not in keep]


TENANT = r"\btenant|\bshop\b|retail unit|anchor store|concession|food (court|outlet)|airline|\blounge"
GATE = r"boarding bridge|aerobridge|jet bridge|400 ?hz|ground power unit|pre-? ?conditioned air|\bpca\b"

# (layer, words in the asset name, what the team can do with it)
LAYERS = {
    "electrical": (("Supply", r"transformer|generator|\bdg\b|incom|\bht\b|vcb|solar|\bpv\b|\bups\b|grid", "See total use and peak demand, and know which source is running"),
                   ("Tenants", TENANT, "Give each tenant its own figure, and explain every charge"),
                   ("Common areas", r"common[- ]area|\blobby|landlord|car ?park|parking|corridor", "See what the landlord pays for, and cut use at night"),
                   ("Gates", GATE, "Compare use with the time an aircraft is on the stand"),
                   ("Airfield lighting", r"airfield|runway|taxiway|constant current regulator", "See state and use. Air traffic control keeps every command"),
                   ("Main boards", r"^(?!.*(\blifts?\b|elevator|escalator|\bahu|fahu|\bfcu|air handl|\bfans?\b|chiller|compressor)).*(panel|board|\blt\b|mdb|switch)", "Split the bill by feeder and spot overload or poor power factor"),
                   ("Plant and areas", r"", "Find what runs when it is not needed")),
    "water": (("Reuse", r"reuse|recycled|treated (sewage|effluent)|\bstp\b|\betp\b|sewage|effluent", "Show how much water is recovered and where it goes"),
              ("Source", r"bore|municipal|source|incoming|tanker|well\b|mains", "Know what comes in from each source"),
              ("Treatment", r"\bro\b|soften|treatment|filter|wtp", "Compare product with reject and act when quality drifts"),
              ("Storage", r"tank|sump|reservoir", "Avoid overflow and dry running"),
              ("Distribution", r"", "Find leaks and see the use of each area")),
    "hvac": (("Gates", GATE, "Compare use with the time an aircraft is on the stand"),
             ("Tenants", TENANT, "Record cooling after hours for each tenant"),
             ("Plant", r"chill|tower|boiler|vrf|pump|heat exchanger", "Watch efficiency, not only running state"),
             ("Air handling", r"ahu|air handling|fan|fcu|fahu|\bcsu\b", "Match running hours to use, and change filters on condition"),
             ("Rooms and other units", r"", "Hold comfort without cooling empty space")),
    "air_quality": (("Rooms", r"", "See when a room leaves its agreed limits, and keep the record"),),
    "other": (("Gates", GATE, "Compare use with the time an aircraft is on the stand"),
              ("Baggage", r"baggage|reclaim belt|arrival belt", "See faults early, and stop belts that carry no bags. The operator keeps control"),
              ("Plant", r"", "See condition and running state in one place"),)}

SOFTWARE = {
    "electrical": ("Energy", "Use, demand and power quality by feeder, with comparison to earlier periods", "Costs are split by area, and waste at night is visible"),
    "water": ("Water", "Flow and volume by line, balance between points, tank levels", "Leaks and overflow are found in hours, not at the next bill"),
    "hvac": ("Cooling and ventilation", "Running state, temperatures and efficiency of plant and air units", "Faults are seen before people complain"),
    "air_quality": ("Indoor air", "Readings by room against agreed limits, with history", "Room conditions can be shown for any past day"),
    "other": ("Plant condition", "Running state, alarms and key values of connected equipment", "One place to look when something stops")}

ROLES = (("Operator", "Live values, alarms and the 3D view", "Acknowledge an alarm and add a note"),
         ("Engineer", "History, trends and comparisons", "Assign work, change alarm limits"),
         ("Manager", "Monthly use, cost and open actions", "Read reports and approve changes"))

ALERTS = "Detect, notify, acknowledge, assign, investigate, correct, and verify that the reading is back to normal."

GROUPS = (("Control", r"control (rule|logic|philosophy)|setpoint|override|link (fail|loss)|fail[- ]?safe"),
          ("Tenants and operators", r"tenant|landlord|lease|airline|operator approv"),
          ("Installation and access", r"access|shutdown|permit|route|cable|position|space|ceiling|power supply|install|pipe size|drain"),
          ("Existing equipment", r"existing|register|protocol|panel|breaker|\bct\b|model|output|integrat|vendor|nameplate|rating"),
          ("Commercial and connectivity", r"network|wi-?fi|sim\b|internet|price|budget|contract|warranty|cloud|gateway|cost"),
          ("Operation and measures of success", r""))
INTERNAL = r"surveyor|survey team|estimator|designer|design engineer|controls engineer|our |integrator|not assigned"


def layers(system, assets, devices):
    """[(layer, what is covered, benefit)] with counts instead of long name lists."""
    out, left, used = [], list(assets), set()
    for name, rx, benefit in LAYERS[system]:
        mine = [a for a in left if re.search(rx, f"{a.get('name')} {a.get('type')}", re.I) and not (name == "Storage" and sc.is_line(a))]
        left = [a for a in left if a not in mine]
        tags = {a["tag"] for a in mine}
        kit = [d for d in devices if d.get("asset") in tags]
        used |= {d["tag"] for d in kit}
        if mine:
            out.append([name, mine, kit, benefit])
    rest = [d for d in devices if d["tag"] not in used]
    if rest:
        if out and out[-1][0] == LAYERS[system][-1][0]:
            out[-1][2] = out[-1][2] + rest
        else:
            out.append([LAYERS[system][-1][0], [], rest, LAYERS[system][-1][2]])
    if system == "water":
        out.sort(key=lambda x: ("Source", "Treatment", "Storage", "Distribution", "Reuse").index(x[0]))
    return [[name, named(mine) or "Rooms or shared areas", named(kit, "description") or "To be chosen", benefit] for name, mine, kit, benefit in out]


def named(rows, field="name", most=4):
    """'15 x ammonia compressor, 2 x pump and 3 more'."""
    counts = {}
    for r in rows:
        text = re.sub(r"[\s#-]*\d+[a-z]?$", "", str(r.get(field) or r["tag"]), flags=re.I) or str(r.get(field))
        single = sum(re.sub(r"[\s#-]*\d+[a-z]?$", "", str(x.get(field) or x["tag"]), flags=re.I) == text for x in rows) == 1
        counts[str(r.get(field) or r["tag"]) if single else text] = counts.get(text, 0) + 1
    parts = [f"{n} x {k}" if n > 1 else k for k, n in sorted(counts.items(), key=lambda x: -x[1])]
    rest = sum(sorted(counts.values(), reverse=True)[most:])
    return ", ".join(parts[:most]) + (f" and {rest} more" if rest else "")


def decisions(data, undecided):
    """({group: [(decision, effect, owner)]}, gaps that are our own work). Only what the client can answer goes to the client."""
    groups, ours = {}, []
    for g in sc.group_gaps(data["gaps"]):
        item, owner = str(g.get("item") or ""), str(g.get("owner") or "not assigned")
        if re.search(INTERNAL, owner, re.I) or re.search(r"assumed points|standard practice", item, re.I):
            ours.append(g)
            continue
        text = f"{item} {g.get('action')}"
        name = next(n for n, rx in GROUPS if re.search(rx, text, re.I))
        groups.setdefault(name, []).append((". ".join(x.rstrip(".") for x in (item, str(g.get("action") or "")) if x), g.get("why_it_matters") or "The design cannot be closed without it", owner))
    said = " ".join(f"{g.get('item')} {g.get('action')}" for g in data["gaps"])
    fresh, assets = [d for d in data["devices"] if d.get("status") == "new"], sc.index(data["assets"])

    def ask(group, known, decision, effect):
        if not re.search(known, said, re.I):
            groups.setdefault(group, []).append((decision, effect, "Client"))
    unsized = [d["tag"] for d in fresh if re.search(r"water meter|flow ?meter|btu meter|heat meter", sc.own_text(d), re.I) and "clamp" not in sc.own_text(d).lower()
               and not sc.pipe_sizes(sc.own_text(d)) and not assets.get(d.get("asset"), {}).get("pipe_dn_mm")]
    if unsized:
        ask("Existing equipment", r"pipe size|diameter|\bdn\b", f"Give the pipe size for {sc.short_tags(unsized, 3)}", "These meters cannot be ordered before")
    tanks = [assets[d["asset"]] for d in fresh if re.search(r"level", str(d.get("description")), re.I) and re.search(r"tank|sump|reservoir", str(assets.get(d.get("asset"), {}).get("name")), re.I)]
    tanks = [a for a in tanks if not sc.is_line(a) and not (a.get("rating") or a.get("size_m"))]
    if tanks:
        ask("Existing equipment", r"tank|sump", f"Give the height and volume of {named(tanks)}", "The level cannot be shown as a volume without them")
    if any(p.get("status") == "new" for p in data["panels"]):
        ask("Installation and access", r"(gateway|panel).*(place|position|space|location)|(place|position|space|location).*(gateway|panel)", "Agree the place and power supply of each new panel or gateway", "Cable routes and radio coverage depend on it")
    if fresh and not data["project"].get("access_limits"):
        ask("Installation and access", r"access|shutdown", "Agree working times, permits and shutdowns", "The installation plan and its price depend on them")
    for i, known, text in ((2, r"control (rule|logic|philosophy)|setpoint", "Agree how these are run, by setpoint, schedule or operator"), (3, r"override", "Name who may override the system for"),
                           (4, r"link (fail|loss)|loss of (link|communication)|fail[- ]?safe", "Agree what these do when the link fails")):
        open_ = [x[0] for x in controls(data) if not x[i]]
        if open_:
            ask("Control", known, f"{text}: {'; '.join(open_[:3])}{f' and {len(open_) - 3} more groups' if len(open_) > 3 else ''}", "No command is connected before this is agreed")
    tenant = [d for d in data["devices"] if re.search(r"meter", str(d.get("description")), re.I) and is_tenant(d, assets)]
    if tenant:
        ask("Tenants and operators", r"tenant.*(bill|data|read)|(bill|data|read).*tenant", "Decide if tenant readings are used for billing, and who may see them", "It sets the meter accuracy, the approval and the access rights")
    if re.search(r"airport|airfield", f"{data['project'].get('site_subtype')} {data['project'].get('site')}", re.I):
        ask("Tenants and operators", r"operator.*(approv|agree)|(approv|agree).*operator", "Name the approver for each operator's systems, passes and radio use", "Nothing is connected or mounted without it")
    if undecided:
        groups.setdefault("Operation and measures of success", []).append((f"Connect these or leave them out: {named(undecided)}", "They are not in the design or the price", "Client"))
    return {n: groups[n] for n, _ in GROUPS if n in groups}, ours


def is_tenant(d, assets):
    host = assets.get(d.get("asset"), {})
    return bool(re.search(TENANT, f"{d.get('description')} {host.get('name')} {host.get('type')}", re.I))


def controls(data):
    """[(equipment, what the system does, rule or '', who can override or '', what happens when the link fails or '')] from the command points and design.control_rules."""
    devices, assets, out, told = sc.index(data["devices"]), sc.index(data["assets"]), [], set()
    commands = {}
    for p in data["points"]:
        if p.get("signal") in ("AO", "DO") and p.get("device") in devices:
            commands.setdefault(devices[p["device"]].get("asset") or p["device"], []).append(str(p.get("description") or p["tag"]))
    rows = {**devices, **assets}
    for r in data["design"].get("control_rules") or []:
        tags = [t for t in r["assets"] if t in rows]
        told |= set(tags)
        done = list(dict.fromkeys(x for t in tags for x in commands.get(t, [])))
        if done:
            out.append((named([{"tag": t, "name": rows[t].get("name") or rows[t].get("description")} for t in tags]), r.get("action") or ", ".join(done[:4]), r.get("rule") or "", r.get("override") or "", r.get("on_link_loss") or ""))
    alike = {}
    for t, done in commands.items():
        if t not in told:
            alike.setdefault(tuple(sorted(set(done))), []).append({"tag": t, "name": rows[t].get("name") or rows[t].get("description")})
    for done, items in alike.items():
        out.append((named(items), ", ".join(done[:4]) + (f" and {len(done) - 4} more" if len(done) > 4 else ""), "", "", ""))
    return out


def rules(data, meters):
    """Calculation rules that this design needs."""
    out = []
    assets = sc.index(data["assets"])
    hosts = {d.get("asset") for d in meters if d.get("asset")}
    nested = []
    for t in hosts:
        p, seen = assets.get(t, {}).get("fed_by"), {t}
        while p and p not in seen:
            if p in hosts:
                nested.append((p, t))
                break
            seen.add(p)
            p = assets.get(p, {}).get("fed_by")
    for d in data["devices"]:
        if d.get("source") == "calculated":
            out.append((d.get("description") or d["tag"], d.get("formula") or "Formula to be agreed", "Shown as calculated, not as a meter"))
        elif d.get("covered_by"):
            out.append((d.get("description") or d["tag"], f"Reading of {d['covered_by']}", "Not counted twice"))
    for b in data["boundaries"]:
        out.append((f"Energy of {b.get('name') or b.get('id')}", sc.compress_tags(b.get("meters") or []) or "No meter yet", "Only its own machines, each counted once"))
    tenant = [d for d in meters if is_tenant(d, assets)]
    if tenant:
        shared = any(re.search(r"common[- ]area|landlord", f"{d.get('description')} {assets.get(d.get('asset'), {}).get('name')}", re.I) for d in meters)
        out.append(("Use with no meter of its own", "Main meter less tenant and common-area meters", "Shared plant and losses. Missing readings are shown apart, not hidden here") if shared else
                   ("Common areas and shared plant", "Main meter less all tenant meters", "Vacant units and missing readings are shown apart, not hidden here"))
    if nested:
        out.append(("Site or area total", "The meter nearest the supply", "A meter and the meters it feeds are never added together"))
    if any(re.search(r"tank|sump", str(a.get("name")), re.I) and a.get("system") == "water" for a in data["assets"]) and any(d.get("system") == "water" for d in meters):
        out.append(("Water balance", "Water in, water out and tank level", "The change in stored water is part of the balance"))
    if any(re.search(r"circulat", f"{assets.get(d.get('asset'), {}).get('name')} {d.get('description')}", re.I) for d in meters):
        out.append(("Circulation", "Flow in a closed loop", "Never shown as consumption"))
    if meters:
        out.append(("Missing reading", "Any meter", "Shown as not available, never as zero"))
    return out


def acceptance(data, controls):
    """[(activity, evidence)] for what this design contains."""
    devices = data["devices"]
    out = [("Installation", "Photo and position of each item, matched to its tag")] if any(d.get("status") == "new" for d in devices) else []
    if any(p.get("signal") in ("AI", "DI") for p in data["points"]) or devices:
        out.append(("Readings", "Each value compared with a reading on site at the same time"))
    if any(p.get("signal") == "COMM" for p in data["points"]):
        out.append(("Communication", "Every network device answers for an agreed period without gaps"))
    if any(d.get("source") == "calculated" for d in devices) or data["boundaries"]:
        out.append(("Calculations", "One worked example of each calculated value"))
    if controls:
        out.append(("Commands", "Each command tested with the operator present, and the local control shown to win"))
    return out + [("Alerts", "One test alert followed from detection to closure"), ("Handover", "Training held, documents and access handed over")]
