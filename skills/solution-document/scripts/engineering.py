#!/usr/bin/env python3
"""Network, protocol, power and cable calculations from survey.json. Standard library only.

The master copy is shared/engineering.py. The IO summary, the BOM and any diagram read the same results.

    python3 engineering.py survey.json     prints the results as JSON

Limits come from published sources, listed with their links in the IO skill's references/io-rules.md.
A value that nobody recorded is None, never a guess.
"""
import json
import math
import re
import sys

import survey_common as sc

# How each protocol of survey_common.PROTOCOLS travels
KIND = {"BACnet MS/TP": "serial", "Modbus RTU": "serial", "Modbus ASCII": "serial", "BACnet/IP": "ip", "Modbus TCP": "ip", "OPC UA": "ip", "MQTT": "ip", "SNMP": "ip", "OCPP": "ip",
        "LoRaWAN": "radio", "EnOcean": "radio", "Zigbee": "radio", "Wi-Fi": "radio", "Wireless": "radio", "M-Bus": "bus", "KNX": "bus", "DALI": "bus",
        "BACnet, type not stated": "unclear", "Modbus, type not stated": "unclear"}
TRUNK_DEVICES = 31    # one RS-485 trunk without a repeater: 32 unit loads, including the controller
ADDRESSES = {"Modbus RTU": (1, 247), "Modbus ASCII": (1, 247), "BACnet MS/TP": (0, 127)}
TRUNK_METRES = {"Modbus RTU": 1000, "Modbus ASCII": 1000, "BACnet MS/TP": 1200}
ETHERNET_METRES = 100
VOLTS = 24
LOOP_MA = 21          # a two-wire transmitter signals a fault at 21 mA, just above its 20 mA full scale
OHM_KM = {0.5: 39, 0.75: 26, 1: 19.5, 1.5: 13.3, 2.5: 7.98, 4: 4.95, 6: 3.3}  # flexible bare copper at 20 °C
# Assumptions. The workbooks show them in yellow cells, so that people can change them.
SUPPLY_MARGIN = 25    # percent
BAUD = 9600
RESPONSE_MS = 50      # time a meter takes to answer
POLL_SECONDS = 60
VALUE_BYTES = 100     # one value with its name, unit and time stamp


def protocols_in(text):
    """The network protocols named in the text, read by survey_common.protocols. A bare 'Modbus' or 'BACnet' stays open, because it does not say which port is needed."""
    out = []
    for part in re.split(r"[,;+&\n]|\s/\s|\band\b|\bor\b", str(text or "")):
        for name in sc.protocols(part) or (["Wireless"] if re.search(r"wireless", part, re.I) else []):
            if name == "BACnet/IP" and not re.search(r"\b(ip|sc|ethernet)\b", part, re.I) or name == "Modbus RTU" and not re.search(r"\brtu\b|485|serial", part, re.I):
                name = f"{name[:6]}, type not stated"
            if name in KIND and name not in out:
                out.append(name)
    return [n for n in out if not ("not stated" in n and any(o.startswith(n[:6]) and o != n for o in out)) and not (n == "Wireless" and len(out) > 1)]


def protocol_of(d):
    """The protocol of one device: the exact name, the survey's own words when unknown here, or None."""
    said = d.get("protocol")
    return next(iter(protocols_in(said)), None) or (str(said) if said else None)


def kind_of(protocol):
    return KIND.get(protocol, "other")


def is_wireless(d):
    return kind_of(protocol_of(d)) == "radio"


def trunks(devices, spare):
    """RS-485 trunks for this many devices plus spare."""
    return math.ceil(round(devices * (1 + spare / 100), 6) / TRUNK_DEVICES) if devices else 0


def poll_seconds(protocol, points, trunk_count=1, baud=BAUD, answer_ms=RESPONSE_MS):
    """Time to read every point once, one request for each two-register value. The slowest case, for Modbus only."""
    chars, bits = {"Modbus RTU": (17 + 7, 11), "Modbus ASCII": (36, 10)}.get(protocol, (0, 0))
    return round(math.ceil(points / max(1, trunk_count)) * (chars * bits / baud + answer_ms / 1000), 1) if chars else None


def connected(data):
    """Devices that pass data to the system. A replaced meter, a calculated value and an option are not among them."""
    old = sc.replaced(data)
    return [d for d in data["devices"] if d["tag"] not in old and not sc.not_a_device(d) and sc.in_base(d)]


def busiest(values, trunk_count):
    """The largest total on one trunk when the devices are shared as evenly as possible. The survey does not say which trunk a device is on, so the real one can be higher."""
    loads = [[0, 0] for _ in range(max(1, trunk_count))]
    for v in sorted(values, reverse=True):
        spot = min((x for x in loads if x[1] < TRUNK_DEVICES), default=loads[0])
        spot[0], spot[1] = spot[0] + v, spot[1] + 1
    return max(x[0] for x in loads)


def networks(data, spare=None):
    """One row per bus, network or radio group: who hosts it, what is on it, what it needs, and what is wrong with it."""
    spare = sc.spare_percent(data) if spare is None else spare
    behind, comm, groups = sc.read_by(data), {}, {}
    for p in data["points"]:
        if p["signal"] == "COMM":
            comm[p["device"]] = comm.get(p["device"], 0) + 1
    for d in connected(data):
        reader = behind.get(d["tag"])
        protocol = protocol_of(d)
        if reader and re.search(r"pulse", sc.own_text(reader), re.I):
            protocol = "Pulse"
        if not protocol and d["tag"] not in comm:
            continue
        panel = d.get("panel") or (reader or {}).get("panel") or "UNASSIGNED"
        # Each converter has its own bus. Pulse counters share one row, because a pulse needs no bus
        groups.setdefault((panel, reader["tag"] if reader and protocol != "Pulse" else None, protocol or "Not recorded"), []).append(d)
    rows, hosts = [], {}
    for (panel, reader, protocol), ds in sorted(groups.items(), key=str):
        kind, tags = kind_of(protocol), [d["tag"] for d in ds]
        if protocol == "Pulse":
            reader = sc.compress_tags(dict.fromkeys(behind[t]["tag"] for t in tags if t in behind)) or None
        points = sum(comm.get(t, 0) for t in tags)
        n = trunks(len(ds), spare) if kind == "serial" else None
        # A cable that is already there may still be part of the trunk, so its unknown length is reported as well.
        known = [d["cable"]["length_m"] for d in ds if sc.is_num((d.get("cable") or {}).get("length_m"))]
        missing = [d["tag"] for d in ds if not sc.is_num((d.get("cable") or {}).get("length_m"))]
        row = {"panel": panel, "read_through": reader, "protocol": protocol, "kind": kind, "devices": tags, "points": points, "trunks": n,
               "busiest_points": busiest([comm.get(t, 0) for t in tags], n or 1),
               "length_m": sum(known) if known and kind in ("serial", "bus") else None, "length_missing": missing if kind in ("serial", "bus") else [],
               "read_seconds": None, "checks": []}
        row["read_seconds"] = poll_seconds(protocol, row["busiest_points"])
        say = row["checks"].append
        for d in ds:
            named = protocols_in(d.get("protocol"))
            if len(named) > 1 and protocol == named[0]:
                say(f"{d['tag']} lists {', '.join(named)}. {protocol} is used here. Record only the one that will be connected")
        if protocol in TRUNK_METRES and row["length_m"] and busiest(known, n) > TRUNK_METRES[protocol]:
            say(f"{row['length_m']:g} m of cable on {n} trunk(s) is above {TRUNK_METRES[protocol]} m on at least one of them. Add a trunk or a repeater")
        if protocol in ADDRESSES:
            low, high = ADDRESSES[protocol]
            seen = {}
            for d in ds:
                a = str(d.get("address") if d.get("address") is not None else "").strip()
                if not a:
                    continue
                if not a.isdigit() or not low <= int(a) <= high:
                    say(f"{d['tag']}: address '{a}' is outside {low} to {high}")
                else:
                    seen.setdefault(int(a), []).append(d["tag"])
            for a, same in seen.items():
                if len(same) > 1:
                    say(f"address {a} is used by {sc.compress_tags(same)}" + (". They can work only on different trunks" if n > 1 else ""))
        if kind == "ip":
            far = [d["tag"] for d in ds if ((d.get("cable") or {}).get("length_m") or 0) > ETHERNET_METRES]
            if far:
                say(f"copper Ethernet run above {ETHERNET_METRES} m: {sc.compress_tags(far)}. Use fibre or a switch on the way")
            for d in ds:
                if d.get("address") and protocol != "MQTT":  # an MQTT address is the broker's
                    hosts.setdefault((panel, str(d["address"]).strip().lower()), []).append((d["tag"], row))
        if kind == "unclear":
            say(f"{protocol}. Read it from the nameplate or manual, because it decides the port and the cable")
        if protocol == "Not recorded":
            say("signals are read over a network, but no protocol is recorded")
        rows.append(row)
    for same in hosts.values():  # an IP address belongs to one device, whatever protocol it speaks
        if len(same) > 1:
            same[0][1]["checks"].append(f"{sc.compress_tags(sorted(t for t, _ in same))} have the same network address. Correct only when one gateway serves them all")
    return rows


def device_addresses(data):
    """{device: (address, 'Seen on site' | 'Proposed' | 'To assign')}. Nothing is proposed on a bus that holds an existing device with an unknown address."""
    devices, out = sc.index(data["devices"]), {}
    for row in networks(data):
        ds = [devices[t] for t in row["devices"]]
        limits = ADDRESSES.get(row["protocol"])
        blind = any(d.get("status") != "new" and d.get("address") in (None, "") for d in ds)
        used = {int(str(d["address"])) for d in ds if str(d.get("address") if d.get("address") is not None else "").strip().isdigit()}
        # Two trunks have their own numbers, but one plain series for both is easier to keep
        free = iter(n for n in range(max(1, limits[0]), limits[1] + 1) if n not in used) if limits else iter(())
        for d in ds:
            if d.get("address") not in (None, ""):
                out[d["tag"]] = (str(d["address"]), "Seen on site" if d.get("status") == "existing" else "Given in the survey")
            else:
                n = None if blind or not limits else next(free, None)
                out[d["tag"]] = (str(n), "Proposed") if n is not None else ("", "Read the existing addresses first" if blind and limits else "To assign")
    return out


def supports(panel, protocol, extra=()):
    """Can this panel read the protocol? 'Listed', 'Not listed' or 'To confirm'."""
    named = protocols_in(panel.get("protocol")) + list(extra)
    if protocol in named or protocol in protocols_in(panel.get("spec")):
        return "Listed"
    if not named or kind_of(protocol) in ("unclear", "other") or any("not stated" in n and n.split(",")[0] == protocol.split()[0].split("/")[0] for n in named):
        return "To confirm"
    return "Not listed"


def gateways(data, spare=None, rows=None, frames=None):
    """One row per panel that carries network devices: points, ports, protocols, and which of them the panel is known to support."""
    spare = sc.spare_percent(data) if spare is None else spare
    panels, behind, neighbours, out = sc.index(data["panels"]), sc.read_by(data), {}, {}
    for r in networks(data, spare) if rows is None else rows:
        g = out.setdefault(r["panel"], {"panel": r["panel"], "devices": 0, "direct_devices": 0, "points": 0, "points_with_spare": 0, "serial_ports": 0, "ip_devices": 0, "radio_devices": 0,
                                        "protocols": {}, "read_seconds": None})
        g["points"] += r["points"]
        # A converter counts once for the panel, not once for each meter behind it
        neighbours.setdefault(r["panel"], set()).update(behind[t]["tag"] if t in behind else t for t in r["devices"])
        if r["protocol"] == "Pulse":
            continue
        g["devices"] += len(r["devices"])
        if r["read_through"]:
            continue  # the converter is the panel's own neighbour, not the meters behind it
        g["serial_ports"] += r["trunks"] or 0
        g["ip_devices"] += len(r["devices"]) if r["kind"] == "ip" else 0
        g["radio_devices"] += len(r["devices"]) if r["kind"] == "radio" else 0
        if r["read_seconds"] is not None:
            g["read_seconds"] = max(g["read_seconds"] or 0, r["read_seconds"])
        if r["protocol"] != "Not recorded":
            g["protocols"][r["protocol"]] = supports(panels.get(r["panel"], {}), r["protocol"], (frames or {}).get(r["panel"], ()))
    for g in out.values():
        g["direct_devices"] = len(neighbours[g["panel"]])
        g["points_with_spare"] = math.ceil(round(g["points"] * (1 + spare / 100), 6))
    return list(out.values())


def frame_limits(frame, need):
    """Why a company controller cannot carry these network devices, from the figures that the company settings give."""
    out = []
    for key, have, word in (("serial_ports", need["serial_ports"], "RS-485 ports"), ("max_devices", need["direct_devices"], "network devices"), ("max_comm_points", need["points_with_spare"], "network points")):
        if sc.is_num(frame.get(key)) and have > frame[key]:
            out.append(f"{have} {word} needed, {frame[key]} available")
    named = offered(frame.get("protocols"))
    lost = [p for p in need["protocols"] if named and p not in named and not maybe(p, named) and kind_of(p) in ("serial", "ip", "bus")]
    return out + ([f"no {', '.join(lost)}"] if lost else [])


def frame_unknowns(frame, need):
    """What the company settings do not say about a controller that must carry these network devices."""
    out = [word for key, have, word in (("serial_ports", need["serial_ports"], "RS-485 ports"), ("max_devices", need["direct_devices"], "device limit"), ("max_comm_points", need["points"], "network point limit"))
           if have and not sc.is_num(frame.get(key))]
    named = offered(frame.get("protocols"))
    if need["protocols"] and not named or any(p not in named and (maybe(p, named) or kind_of(p) in ("radio", "other")) for p in need["protocols"]):
        out.append("protocols")
    return out


def offered(names):
    """The protocols of a datasheet list. A name that is not known here stays as written, so a spelling mistake never reads as 'nothing listed'."""
    return [n for p in names or [] for n in protocols_in(p) or [str(p)]]


def maybe(protocol, named):
    """True when one side names only the family, such as 'Modbus', and the other may be the same."""
    family = lambda p: re.split(r"[ /,]", p)[0]
    return any(family(n) == family(protocol) and ("not stated" in n or "not stated" in protocol) for n in named)


def compare(model, sizes, protocols):
    """(what fits, what does not, what is still open) between a model of the settings and the recorded pipe sizes and protocols."""
    good, bad, ask = [], [], []
    if sizes and model.get("dn"):
        low, high = model["dn"]
        (good if all(low <= s <= high for s in sizes) else bad).append(f"DN{', DN'.join(f'{s:g}' for s in sizes)} against DN{low:g} to DN{high:g}")
    elif sizes or model.get("dn"):
        ask.append("pipe size")
    have = offered(model.get("protocols"))
    lost = [p for p in protocols if have and p not in have and not maybe(p, have)]
    if lost:
        bad.append(f"{', '.join(lost)} is not offered, only {', '.join(have)}")
    elif protocols and all(p in have for p in protocols):
        good.append(", ".join(protocols))
    elif protocols or have:
        ask.append("protocol")
    return good, bad, ask


PASSIVE = r"\bpt\s?100\b|\bpt\s?1000\b|\bntc\b|thermistor|dry contact|volt-?free|(float|level|flow|pressure|door|limit|current) switch|\breed\b"


def load_of(d, models=(), pipe_dn=None):
    """(watts or None, where the figure comes from) for the 24 V supply of the panel. None in watts and a reason when it is not fed from there."""
    text = f"{sc.own_text(d)} {d.get('notes') or ''}"
    if d.get("status") != "new":
        return 0, "Existing, has its own supply"
    low_volt = re.search(r"\b24\s?v", text, re.I)
    if (sc.is_electrical(d) or re.search(r"\b(110|120|220|230|240|400|415)\s?v\b|mains", text, re.I)) and not low_volt:
        return 0, "Mains or measuring supply. Not fed from the panel"  # also when the survey gives its watts
    if sc.is_num(d.get("power_w")):
        return d["power_w"], "Given in the survey"
    if is_wireless(d) or re.search(r"battery|self[- ]powered", text, re.I):
        return 0, "Wireless or battery. Not fed from the panel"
    dn = next(iter(sc.pipe_sizes(sc.own_text(d))), None) or pipe_dn
    sizes, protocols = [float(dn)] if dn else [], [p for p in [protocol_of(d)] if p]
    for m in models:
        if sc.is_num(m.get("power_w")) and re.search(str(m["match"]), sc.own_text(d), re.I) and not compare(m, sizes, protocols)[1]:
            return m["power_w"], f"{m['make']} {m['model']}: {m['source']}"
    if re.search(r"loop[- ]powered|(2|two)[- ]wire", text, re.I):
        return round(VOLTS * LOOP_MA / 1000, 2), f"Calculated: {VOLTS} V x {LOOP_MA} mA"
    if re.search(PASSIVE, text, re.I) and not re.search(r"transmitter|4\s*-\s*20|0\s*-\s*10\s*v|modbus|bacnet", text, re.I):
        return 0, "Passive sensor or contact"
    return None, "Not recorded. Take it from the datasheet"


def wire_size(cable_type):
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:mm²|mm2|sq\.?\s?mm|sqmm)", str(cable_type or ""), re.I)
    return float(m[1]) if m else None


def power(data, models=()):
    """One row per new device that is connected to a panel."""
    behind, assets, rows = sc.read_by(data), sc.index(data["assets"]), []
    for d in connected(data):
        if d.get("status") != "new":
            continue
        pipe = assets.get(d.get("asset"), {}).get("pipe_dn_mm")
        watts, why = load_of(d, models, pipe if sc.is_num(pipe) else None)
        cable = d.get("cable") or {}
        size = wire_size(cable.get("type"))
        own_run = kind_of(protocol_of(d)) not in ("serial", "bus")  # on a bus the current of all devices shares one cable
        rows.append({"panel": d.get("panel") or behind.get(d["tag"], {}).get("panel") or "UNASSIGNED", "device": d["tag"], "description": d.get("description") or "", "watts": watts, "source": why,
                     "length_m": cable.get("length_m") if own_run else None, "mm2": size, "ohm_km": OHM_KM.get(size) if own_run else None})
    return rows


def cables(data):
    """One row per cable run, for the cable schedule."""
    zones, floors, panels, behind = sc.index(data["zones"], "id"), sc.index(data["floors"], "id"), sc.index(data["panels"]), sc.read_by(data)
    floor = lambda x: zones.get(x.get("zone"), {}).get("floor")
    signals, rows = {}, []
    for p in data["points"]:
        s = signals.setdefault(p["device"], {})
        s[p["signal"]] = s.get(p["signal"], 0) + 1
    for d in connected(data):
        c = d.get("cable")
        if not c:
            continue
        reader, panel = behind.get(d["tag"]), panels.get(d.get("panel"), {})
        end, notes = reader or panel, []
        kind = kind_of(protocol_of(d))
        if kind in ("serial", "bus"):
            notes.append("Bus cable: length from the previous device")
        if kind == "ip" and (c.get("length_m") or 0) > ETHERNET_METRES:
            notes.append(f"Above {ETHERNET_METRES} m for copper Ethernet")
        if floor(d) and floor(end) and floor(d) != floor(end):
            notes.append("Passes a floor: fire stopping")
        if not end:
            notes.append("No panel chosen")
        name = floors.get(floor(d), {}).get("name") or floor(d) or ""
        rows.append({"cable": f"C-{d['tag']}", "from": d["tag"], "from_floor": name, "to": end.get("tag") or "UNASSIGNED",
                     "to_floor": floors.get(floor(end), {}).get("name") or floor(end) or "", "type": c.get("type") or "Not recorded",
                     "length_m": c.get("length_m"), "signals": ", ".join(f"{n} {s}" for s, n in signals.get(d["tag"], {}).items()),
                     "status": "Existing" if c.get("existing") else "New" if d.get("status") in ("new", "existing") else "To confirm", "note": ". ".join(notes)})
    return rows


def nodes(data):
    """New network equipment that the survey names in 'network_nodes', in the base scope."""
    return [n for n in data.get("network_nodes") or [] if isinstance(n, dict) and n.get("status") == "new" and sc.in_base(n)]


def is_bridge_box(panel):
    """A wireless bridge or interface box passes data to a gateway. It needs no internet connection of its own."""
    text = f"{panel.get('name')} {panel.get('spec')}"
    return bool(re.search(sc.BRIDGE + r"|i/?o box|\bnode\b", text, re.I)) and not re.search(r"gateway", text, re.I)


def needed(data, spare=None):
    """Gateways and converters that the devices need and the survey does not list. The BOM and the drawings both read this, so they agree.

    Each row: item, quantity, given (the number comes from the survey), panel (for a protocol converter), protocol, to, devices.
    """
    old, floors, zones = sc.replaced(data), sc.index(data["floors"], "id"), sc.index(data["zones"], "id")
    devices = [d for d in data["devices"] if d["tag"] not in old and not sc.not_a_device(d)]
    floor = lambda x: zones.get(x.get("zone"), {}).get("floor")
    named = [f"{n.get('kind')} {n.get('name')} {n.get('spec')} {n.get('protocol')}" for n in data.get("network_nodes") or [] if sc.in_base(n) and n.get("status") in ("new", "existing")]
    covers = lambda rx: any(re.search(rx, t, re.I) for t in named)
    out = []

    def add(item, quantity, users, **more):
        out.append({"item": item, "quantity": quantity, "given": False, "panel": None, "protocol": None, "to": None, "devices": [t["tag"] for t in users], **more})
    enocean = [d for d in devices if protocol_of(d) == "EnOcean"]
    if enocean and not covers("enocean") and not any("enocean" in f"{p.get('name')} {p.get('spec')} {p.get('protocol')}".lower() for p in data["panels"]):
        add("EnOcean gateway", len({floor(d) for d in enocean}), enocean, protocol="EnOcean")
    behind, panels = sc.read_by(data), sc.index(data["panels"])
    for g in gateways(data, spare):
        for proto in [p for p, state in g["protocols"].items() if state == "Not listed" and kind_of(p) in ("serial", "ip", "bus") and p != "M-Bus"]:
            users = [d for d in devices if sc.in_base(d) and d["tag"] not in behind and (d.get("panel") or "UNASSIGNED") == g["panel"] and protocol_of(d) == proto]
            add("Protocol converter", 1, users, panel=g["panel"], protocol=proto, to=", ".join(protocols_in(panels[g["panel"]].get("protocol"))))
    for key, item in (("lora", "LoRaWAN gateway"), ("m-bus", "M-Bus level converter")):
        users = [d for d in devices if key in f"{d.get('protocol')} {d.get('spec') if sc.carries_others(d) else ''}".lower()]
        if key == "lora":
            users += [p for p in data["panels"] if is_bridge_box(p) and "lora" in f"{p.get('name')} {p.get('spec')} {p.get('protocol')}".lower()]
            listed = any(re.search(r"lora.*gateway", f"{p.get('name')} {p.get('spec')}", re.I) for p in data["panels"])
        else:  # a meter behind a listed M-Bus converter or master is already served
            users = [d for d in users if not re.search(r"m-?bus", sc.own_text(behind.get(d["tag"], {})), re.I) and not (d.get("reads") and re.search(r"m-?bus", sc.own_text(d), re.I))]
            listed = False
        if users and not listed and not covers("lora" if key == "lora" else r"m-?bus"):
            given = data["design"].get("gateway_count") if key == "lora" else None
            add(item, given or len({floors.get(floor(t), {}).get("building") for t in users}), users, given=bool(given), protocol="LoRaWAN" if key == "lora" else "M-Bus")
    return out


def main():
    if len(sys.argv) != 2 or sys.argv[1].startswith("-"):
        sys.exit(__doc__)
    data = sc.load(sys.argv[1])
    errors, _ = sc.check(data)
    if errors:
        sys.exit("\n".join(errors))
    rows = networks(data)
    print(json.dumps({"networks": rows, "gateways": gateways(data, rows=rows), "power": power(data), "cables": cables(data), "needed": needed(data)}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
