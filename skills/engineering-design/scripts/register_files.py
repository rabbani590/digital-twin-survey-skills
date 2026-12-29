"""The two workbooks: integration specification, and the risk, gap and traceability register."""
import re

import design_model as dm
import engineering as en
import house_style
import survey_common as sc
from word_files import edge_rows
from xlsx_common import INPUT, Formula, Workbook, page, put, save, table

REGISTERS = {"INT16": 1, "UINT16": 1, "INT32": 2, "UINT32": 2, "FLOAT32": 2, "INT64": 4, "UINT64": 4, "FLOAT64": 4}
FAMILY = {"Modbus RTU": "Modbus", "Modbus ASCII": "Modbus", "Modbus TCP": "Modbus", "Modbus, type not stated": "Modbus", "BACnet/IP": "BACnet", "BACnet MS/TP": "BACnet", "BACnet, type not stated": "BACnet",
          "OPC UA": "OPC UA", "MQTT": "MQTT", "LoRaWAN": "LoRaWAN"}
# What the two ends must agree for each protocol before any value is read. Sources are in references/protocol-notes.md
SETTINGS = {
    "Modbus RTU": "Speed, parity and stop bits, the same for the whole trunk. Unit address 1 to 247, used once on a trunk. Termination at both ends",
    "Modbus ASCII": "Speed, parity and data bits, the same for the whole trunk. Never on one trunk with RTU",
    "Modbus TCP": "IP address, port (502 unless the device says otherwise), unit address, and how many clients the device accepts",
    "BACnet MS/TP": "Speed, the same for the whole trunk. MAC address 0 to 127, highest address, and a device instance that is unique on the whole BACnet network",
    "BACnet/IP": "IP address, UDP port (47808 unless changed), and a unique device instance. A broadcast device (BBMD) or foreign device registration when devices are on different subnets",
    "OPC UA": "Endpoint address, security mode and policy, certificates trusted by hand on both sides, and a named user",
    "MQTT": "Broker address, TLS, one identity for each client, topic rights, quality of service, and what is sent when a client is lost",
    "LoRaWAN": "Frequency plan for the country, join keys handed over apart from this file, sending interval, and the decoder of the payload",
    "M-Bus": "Primary or secondary address, speed, and the unit loads that the converter can feed",
    "EnOcean": "Frequency for the country, device profile, and which gateway has learned each device"}
REQUIREMENTS = (
    ("Network", "The control network is kept apart from office and guest networks, with only the needed ports open", "A fault or attack on one side stays there", "Port list signed by site IT, and a test from the other network"),
    ("Network", "Gateways start every connection outwards. No port is opened from the internet to the site", "The site cannot be reached from outside", "Scan or firewall rules shown by site IT"),
    ("Security", "Every link that leaves the control network is encrypted, and the certificate is checked", "Readings and passwords cannot be read or changed on the way", "Connection with a wrong certificate is refused"),
    ("Security", "Each gateway, service and person has its own account. Factory passwords are changed. Project documents hold no passwords", "One lost account can be closed alone", "Account list without passwords, checked by the client"),
    ("Security", "Read only is the default. The right to write is given for each point with an approved command", "No one switches equipment by accident", "A write to a read-only point is refused"),
    ("Data", "Each value carries its point tag, unit, time in UTC and a quality mark", "Values from different systems can be compared", "Sample of the data, compared with the point list"),
    ("Data", "A value sent twice is stored once, by point tag and time", "A delivery that is repeated does not raise the consumption", "Send one message twice"),
    ("Resilience", "The gateway stores readings while the link is down, and sends them in order later", "No gap in energy and water totals", "Cut the link for the agreed time"),
    ("Resilience", "All clocks follow one time source", "Peak demand and events are in the right order", "Compare the clocks of all gateways"),
    ("Resilience", "The settings of every gateway are saved after each change, and a new unit can be loaded from them", "A broken gateway is back quickly", "Load the saved settings into a spare or a simulator"),
    ("Ownership", "The client owns the data, and can export it in an open format", "The client is free to change the platform", "Export of one month"))


def blanks(ws, first, end, columns):
    """Yellow for each value that someone must still fill in."""
    for r in range(first, end):
        for c in columns:
            if ws.cell(r, c).value in (None, ""):
                ws.cell(r, c).fill = INPUT


def sheet(wb, title, note, headers, rows, widths, fill=(), text=0):
    ws = wb.create_sheet(title)
    put(ws, 1, 1, note, wrap=False)
    end = table(ws, 3, headers, rows, widths)
    blanks(ws, 4, end, fill)
    ws.freeze_panes, ws.print_title_rows = "B4", "3:3"
    if rows:
        ws.auto_filter.ref = f"A3:{ws.cell(3, len(headers)).column_letter}{end - 1}"
    page(ws)
    return ws, end


def path_name(x, d, p):
    """A proposed name for the platform: system/place/device/value, from the survey's own tags."""
    clean = lambda t: re.sub(r"[^a-z0-9]+", "-", str(t).lower()).strip("-") or "none"
    value = p["tag"][len(d["tag"]):].lstrip(".-_/ ") if p["tag"].startswith(d["tag"]) else p["tag"]
    return "/".join(map(clean, (d.get("system") or "other", d.get("zone") or "no-zone", d["tag"], value or p["tag"])))


def integration(x, look, path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Read First"
    comm = [p for p in x.points if p["signal"] == "COMM"]
    waiting = len(dm.need_registers(x))
    put(ws, 1, 1, f"Integration specification: {x.project.get('name') or 'Untitled'}", bold=True, wrap=False)
    lines = ([f"Site: {x.project['site']}"] if x.project.get("site") else []) + ["Draft. A qualified engineer must check it before anything is connected."] + (["Made-up example data."] if x.project.get("example") else []) + [
        f"{len(comm)} network points on {len({p['device'] for p in comm})} devices. {waiting} still need a register, object or topic from the maker's list.",
        f"{len(x.points) - len(comm)} wired points need no mapping. The IO summary lists them.",
        "Yellow cells are open. Fill them from the maker's documents or a test on the device, never from a similar model.",
        "A proposed address or name is a free one. Nobody has set it yet.",
        "Life-safety equipment is only read. Points marked Write need an approved control rule.",
        "Never write passwords, join keys or certificates in this file. The 3D page has no live connection and is not part of this specification."]
    for i, t in enumerate(lines, 3):
        put(ws, i, 1, t, wrap=False)
    ws.column_dimensions["A"].width = 120
    page(ws)

    rows = []
    for r in x.nets:
        g = x.gates.get(r["panel"], {})
        rows.append([dm.panel_name(r["panel"]), r["protocol"], r["read_through"] or "Directly", len(r["devices"]), r["points"], r["trunks"] or "", SETTINGS.get(r["protocol"], "Agree the settings with the maker"),
                     g.get("protocols", {}).get(r["protocol"], "Behind a converter" if r["read_through"] else "To confirm"), "; ".join(r["checks"])])
    sheet(wb, "Interfaces", "Every field network, and what both ends must agree.", ["Panel or gateway", "Protocol", "Read through", "Devices", "Points", "RS-485 trunks", "To agree before the first reading", "On the panel's list", "To correct"], rows,
          [22, 22, 16, 9, 9, 10, 60, 16, 44])
    rows = []
    for r in x.nets:
        for t in r["devices"]:
            d = x.kit[t]
            address, state = x.address.get(t, ("", "To assign"))
            known = d.get("status") != "new"  # the make of a new device is not decided here
            lacking = sum(not p.get("register") for p in x.of.get(t, []) if p["signal"] == "COMM")
            rows.append([t, d.get("description") or "", x.status(d), dm.panel_name(r["panel"]), r["protocol"], r["read_through"] or "Directly", address, state, (d.get("make") or "") if known else "New: see the BOM", (d.get("model") or "") if known else "New: see the BOM",
                         "Complete" if not lacking else f"{lacking} values open", ""])
    sheet(wb, "Devices", "One row for each device on a network.", ["Device", "Description", "Status", "Panel or gateway", "Protocol", "Read through", "Address", "Address is", "Make", "Model", "Data list", "Test read on"], rows,
          [16, 30, 13, 18, 20, 16, 12, 26, 18, 18, 16, 13], (7, 9, 10, 12))

    net_of = {t: r for r in x.nets for t in r["devices"]}
    maps = {}
    for p in comm:
        d = x.kit[p["device"]]
        protocol = (net_of.get(d["tag"]) or {}).get("protocol") or en.protocol_of(d) or "Not recorded"
        maps.setdefault(FAMILY.get(protocol, "Other"), []).append((d, p, protocol))
    poll = x.settings.get("poll_seconds") or ""
    for family in ("Modbus", "BACnet", "OPC UA", "MQTT", "LoRaWAN", "Other"):
        rows, given = [], maps.get(family)
        if not given:
            continue
        for d, p, protocol in given:
            address, reg, kind = x.address.get(d["tag"], ("", ""))[0], str(p.get("register") or ""), str(p.get("data_type") or "")
            base = [p["tag"], p.get("description") or "", d["tag"], protocol]
            if family == "Modbus":
                rows.append(base + [address, "", reg, REGISTERS.get(kind.upper(), ""), kind, p.get("scale"), p.get("byte_order") or "", p.get("unit") or "", "Read", poll, ""])
            elif family == "BACnet":
                m = re.search(r"\b(AI|AO|AV|BI|BO|BV|MSI|MSO|MSV|analog[- ]\w+|binary[- ]\w+|multi-?state[- ]\w+)\b[\s:,-]*(\d+)", reg, re.I)
                rows.append(base + [address if protocol == "BACnet MS/TP" else "", "", m[1] if m else "", int(m[2]) if m else "", "" if m else reg, p.get("unit") or "", "Read", "", poll, ""])
            elif family == "OPC UA":
                rows.append(base + ["", reg, kind, p.get("unit") or "", "Read", poll, ""])
            elif family == "MQTT":
                rows.append(base + [reg, "", kind, p.get("unit") or "", "", "", poll, ""])
            elif family == "LoRaWAN":
                rows.append(base + [reg, kind, p.get("scale"), p.get("unit") or "", poll, ""])
            else:
                rows.append(base + [address, reg, kind, p.get("scale"), p.get("unit") or "", poll, ""])
        start = ["Point tag", "Point", "Device", "Protocol"]
        head, note, wide = {
            "Modbus": (["Unit address", "Function code", "Register", "Registers", "Data type", "Scale", "Word and byte order", "Unit", "Access", "Reading interval, s", "Tested on"],
                       "Write the register as the maker prints it, and say if the list starts at 0 or 1. Function code 03 reads holding registers and 04 reads input registers.", [9, 9, 12, 9, 11, 9, 18, 9, 9, 11, 12]),
            "BACnet": (["MAC address", "Device instance", "Object type", "Object number", "Object as written", "Unit", "Access", "By change or by polling", "Reading interval, s", "Tested on"],
                       "The device instance must be unique on the whole BACnet network. Read the Present Value of each object.", [9, 12, 12, 10, 20, 9, 9, 16, 11, 12]),
            "OPC UA": (["Endpoint", "Node id", "Data type", "Unit", "Access", "Sampling interval, s", "Tested on"], "Write the node id with its namespace. The namespace number can change after a server update, so note the namespace address as well.", [28, 34, 12, 9, 9, 12, 12]),
            "MQTT": (["Topic", "Field in the message", "Data type", "Unit", "Quality of service", "Retained", "Interval, s", "Tested on"], "Topics are case sensitive. Level 1 delivery can bring a message twice, so the platform stores each reading once.", [40, 18, 12, 9, 10, 10, 10, 12]),
            "LoRaWAN": (["Field in the decoder", "Data type", "Scale", "Unit", "Sending interval, s", "Tested on"], "The decoder comes from the maker. Keep the join keys out of this file.", [26, 12, 9, 9, 13, 12]),
            "Other": (["Address", "Register, object or field", "Data type", "Scale", "Unit", "Reading interval, s", "Tested on"], "No standard sheet fits these. Settle the protocol first, because it decides the port and the converter.", [12, 26, 12, 9, 9, 11, 12])}[family]
        n = len(start)
        skip = {"BACnet": {"Object as written"}}.get(family, set())
        if family == "BACnet" and not any(r[3] == "BACnet MS/TP" for r in rows):
            skip.add("MAC address")
        sheet(wb, family, note, start + head, rows, [22, 28, 15, 20, *wide], [n + i for i, h in enumerate(head, 1) if h not in skip and h != "Unit"])

    rows = [[p["tag"], p.get("description") or "", p["signal"], p.get("unit") or "", path_name(x, x.kit[p["device"]], p), "Write, with an approved rule" if p["signal"] in ("AO", "DO") else "Read", "Confirm on site" if p.get("assumed") else "From the survey"] for p in x.points]
    twice = {r[4] for r in rows if sum(q[4] == r[4] for q in rows) > 1} if len({r[4] for r in rows}) < len(rows) else set()
    for r in rows:
        if r[4] in twice:
            r[4] += "/" + re.sub(r"[^a-z0-9]+", "-", r[0].lower()).strip("-")
    sheet(wb, "Platform Names", "One name for each value on the platform: system/place/device/value. A proposal, built from the tags of the survey.", ["Point tag", "Point", "Signal", "Unit", "Proposed name", "Access", "Point is"], rows, [22, 30, 9, 9, 56, 26, 18])

    ws = wb.create_sheet("Edge to Cloud")
    put(ws, 1, 1, "The way of the data from the panels to the users", bold=True, wrap=False)
    at = table(ws, 2, ["From", "To", "Link", "Status"], edge_rows(x) or [["None", "", "", ""]], [44, 34, 26, 16, 16, 16, 16]) + 1
    put(ws, at, 1, "Data volume and storage. Yellow cells are assumptions or open: change them and the results follow.", bold=True, wrap=False)
    base = at + 1
    given = [("Time between two readings, s", poll or en.POLL_SECONDS, "Agreed with the client" if poll else "Assumption, as in the IO summary"),
             ("Size of one value with name, unit and time, bytes", en.VALUE_BYTES, "Assumption, as in the IO summary"),
             ("Storage in the gateway when the link is down, hours", x.settings.get("buffer_hours"), "Agreed with the client" if x.settings.get("buffer_hours") else "Open. The client must agree it"),
             ("History, days", x.settings.get("history_days"), "Agreed with the client" if x.settings.get("history_days") else "Open. The client must agree it")]
    for i, (name, v, why) in enumerate(given, base):
        put(ws, i, 1, name)
        put(ws, i, 2, v, fill=None if why.startswith("Agreed") else INPUT)
        put(ws, i, 3, why)
    counts, first = sc.panel_counts(x.data), base + 6
    rows = []
    for i, (tag, c) in enumerate(counts.items(), first):
        open_ = lambda cell, f: Formula(f'=IF({cell}="","Open",{f})')
        rows.append([dm.panel_name(tag), sum(c.values()), Formula(f"=B{i}*$B${base + 1}*86400/$B${base}/1000000"), open_(f"$B${base + 2}", f"B{i}*$B${base + 1}*$B${base + 2}*3600/$B${base}/1000000"),
                     open_(f"$B${base + 3}", f"B{i}*86400/$B${base}*$B${base + 3}")])
    end = table(ws, first - 1, ["Panel or gateway", "Values", "Data per day, MB", "Storage in the gateway, MB", "Readings kept"], rows)
    for r in range(first, end):
        ws.cell(r, 3).number_format, ws.cell(r, 4).number_format, ws.cell(r, 5).number_format = "0.0", "0.0", "#,##0"
    put(ws, end, 1, "Wired and network values together. Connection overhead is not included. MB is one million bytes.", wrap=False)
    page(ws)

    sheet(wb, "Requirements", "Rules for the links, the data and the accounts. The client and site IT must agree each one.", ["No.", "Subject", "Requirement", "Why", "How it is proven", "Agreed by", "Date"],
          [[f"IR-{i:02}", *r, "", ""] for i, r in enumerate(REQUIREMENTS, 1)], [9, 14, 60, 44, 46, 18, 13], (6, 7))
    limits_ = []
    for g in x.gates.values():
        limits_ += [[dm.panel_name(g["panel"]), f"{p}: {s.lower()} on the panel", "A converter or another gateway may be needed" if s == "Not listed" else "The supplier must confirm it"] for p, s in g["protocols"].items() if s != "Listed"]
    limits_ += [[f"{dm.panel_name(r['panel'])}, {r['protocol']}", c, "Correct the design"] for r in x.nets for c in r["checks"]]
    for t, (a, s) in x.address.items():
        if s == "Read the existing addresses first":
            limits_.append([t, "An existing device on this bus has an unknown address", "Read all addresses before a new device is added, so that no two are equal"])
    limits_ += [[n["name"] or t, n["text"] or "Not in the survey", "Agree it with site IT and the client"] for t, n in x.system["nodes"].items() if n.get("implied")]
    if x.unsafe:
        limits_.append([sc.short_tags(p["tag"] for p in x.unsafe), "Command on life-safety equipment", "Left out. The system may only read it"])
    sheet(wb, "Limits", "What can stop the integration, as far as the survey shows.", ["Where", "Limit or dependency", "What it needs"], limits_ or [["None", "The survey shows none", ""]], [34, 70, 60])
    house_style.excel(wb, look)
    save(wb, path)
    return {"network points": len(comm), "without a register": waiting}


def register(x, look, path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Risks"
    put(ws, 1, 1, "Risk register. Ratings in yellow are proposals from the survey data: the risk review confirms or changes them. High is 6 or more, medium 3 or more, with low 1, medium 2, high 3.", wrap=False)
    rows = []
    for i, r in enumerate(dm.risks(x), 4):
        rate = Formula(f'=IF(OR(H{i}="",I{i}=""),"To rate",IF(MATCH(H{i},{{"low","medium","high"}},0)*MATCH(I{i},{{"low","medium","high"}},0)>=6,"High",IF(MATCH(H{i},{{"low","medium","high"}},0)*MATCH(I{i},{{"low","medium","high"}},0)>=3,"Medium","Low")))')
        rows.append([r["id"], r.get("category"), r.get("risk"), r.get("cause"), r.get("effect"), r["source"], r.get("status") or "open", r.get("likelihood"), r.get("impact"), rate, r.get("response"), r.get("owner") or "To name"])
    end = table(ws, 3, ["No.", "Subject", "Risk", "What shows it", "Effect", "Source", "Status", "Likelihood", "Impact", "Level", "Response", "Owner"], rows, [8, 14, 34, 46, 32, 16, 10, 11, 11, 10, 46, 18])
    for r in range(4, end):
        if ws.cell(r, 6).value != "Named by a person":
            ws.cell(r, 8).fill = ws.cell(r, 9).fill = INPUT
        for c in (8, 9):
            if not ws.cell(r, c).value:
                ws.cell(r, c).fill = INPUT
    ws.freeze_panes, ws.print_title_rows = "D4", "3:3"
    page(ws)

    gaps = dm.gap_rows(x)
    sheet(wb, "Gap Analysis", "What is there today against what is proposed.", ["Part", "Tag or room", "Name", "System", "Condition", "Today", "Proposed", "Finding", "Result"],
          [[g[k] for k in ("area", "tag", "name", "system", "condition", "today", "proposed", "gap", "state")] for g in gaps], [20, 18, 28, 16, 13, 46, 46, 50, 20])
    items, back = dm.trace(x)
    sheet(wb, "Traceability", "Why each new item is in the design. 'Same tag' is only a match by name: a person must confirm it, or write 'leads_to' in the survey.",
          ["Item", "Description", "Type", "Observation", "The link is", "Decision", "Reason", "Purpose", "Function", "Points", "Assumed points", "Open gaps"],
          [[r[k] for k in ("item", "what", "type", "observation", "basis", "decision", "reason", "purpose", "function", "points", "assumed", "gaps")] for r in items] or [["None", "The survey has no new items"] + [""] * 10],
          [16, 30, 10, 50, 22, 26, 36, 30, 13, 9, 10, 14])
    sheet(wb, "Findings", "What happens with each finding of the survey.", ["No.", "Place", "Observation", "Priority", "Recommendation", "In the design"], back or [["None", "", "", "", "", ""]], [9, 28, 48, 11, 48, 46])
    rows = [[g["id"], g.get("item") or "", g.get("why_it_matters") or "", g.get("action") or "", g.get("owner") or "To name", "", ""] for g in x.gaps]
    rows += [["Check", c["check"], "Needed before the design is released", f"{len(c['open'])} open: {sc.short_tags(c['open'])}", "Design engineer", "", ""] for c in dm.release_checks(x) if c["open"] and c["check"] != "No survey gap is open"]
    sheet(wb, "Open Points", "Survey gaps and release checks that are still open.", ["No.", "Point", "Why it matters", "Action", "Owner", "Due", "Closed on"], rows or [["None"] + [""] * 6], [9, 44, 44, 54, 20, 12, 12], (6, 7))
    house_style.excel(wb, look)
    save(wb, path)
    return {"risks": len(dm.risks(x)), "items traced": len(items), "without a reason": sum(r["basis"] == "None recorded" for r in items)}
