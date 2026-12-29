#!/usr/bin/env python3
"""Read the devices of a connection list and compare them with the point map. Read only: it has no way to write.

Usage: python3 read_devices.py connection-list.xlsx                       shows what would be asked, contacts nothing
       python3 read_devices.py connection-list.xlsx --start [--only TAG ...]   asks the devices that are marked as allowed
       python3 read_devices.py connection-list.xlsx --compare RESULT.json      compares saved readings again, contacts nothing
"""
import argparse
import datetime as dt
import getpass
import ipaddress
import json
import math
import os
import pathlib
import re
import sys
import time

import connection_list as cl
import decode as dc
import wire
from xlsx_common import PatternFill, Workbook, page, put, save, table

SERIAL = ("Modbus RTU", "Modbus ASCII", "RTU over TCP")
SILENT_LIMIT, REFUSED_LIMIT, HOST_LIMIT = 2, 10, 3  # then the device, or the whole address, is left alone
COLOURS = {"Agrees": "D5EBD3", "Read": "D5EBD3", "Differs": "F8D0CC", "Outside the range": "F8D0CC", "Refused": "F8D0CC", "No answer": "F8D0CC", "Order open": "FFF4CC", "Not tested": "FFF4CC"}
MEANING = (("Agrees", "The value read is within the accepted difference of the value on the display"), ("Read", "A value came back. Nobody has compared it with the display yet"),
           ("Differs", "The value read is not the value on the display"), ("Outside the range", "The value is outside the range of the survey, or is not a number"), ("Order open", "Data came back, but the map lacks the word order. All possible values are listed"),
           ("Refused", "The device answered with an error, mostly because the point map is wrong"), ("No answer", "Nothing came back"), ("Not tested", "Not allowed, or the list lacks an entry"))


def permission(entries, today):
    """What is missing before anything may be contacted."""
    bad = [f"Permission: '{k}' is empty" for k in ("Site", "Permission given by", "Permission given on", "Valid until", "Tested by", "Tested on") if not entries.get(k)]
    start, end = cl.day(entries.get("Permission given on")), cl.day(entries.get("Valid until"))
    for k, v in (("Permission given on", start), ("Valid until", end)):
        if entries.get(k) and not v:
            bad.append(f"Permission: the date '{entries[k]}' under '{k}' cannot be read")
    if start and start > today:
        bad.append("Permission: the date is in the future")
    if end and end < today:
        bad.append(f"Permission: it ended on {end}")
    if entries.get("Tested on") and entries["Tested on"] not in ("Real devices", "Simulator"):
        bad.append("Permission: 'Tested on' must be Real devices or Simulator")
    return bad


def host_of(address, way):
    """One address that may be contacted, or Open with the reason."""
    a = dc.text(address)
    if not a:
        raise dc.Open("address is missing")
    try:
        ip = ipaddress.ip_address(a)
    except ValueError:
        if way == "MQTT" and re.fullmatch(r"(?=.{1,253}$)[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?", a) and not re.fullmatch(r"[\d.-]+", a):
            return a
        raise dc.Open(f"'{a}' is not one IP address. Ranges and names are not accepted") from None
    if ip.version != 4:
        raise dc.Open("only IPv4 addresses are read")
    if ip.is_multicast or ip.is_unspecified or str(ip).endswith(".255"):
        raise dc.Open(f"{a} is an address for many devices at once")
    if way != "MQTT" and not ip.is_private:
        raise dc.Open(f"{a} is a public address. A control device should not be reachable there: report it to the owner, and test from inside the site")
    return a


def settle(d, entries):
    """The connection of one device line, or Open with what is missing."""
    way = d["Connect by"]
    if str(d["Test allowed"] or "").lower() != "yes":
        raise dc.Open("not marked as allowed")
    if d["Life safety"] and not d["Life-safety permission"]:
        raise dc.Open("life-safety device without the owner's permission on its line")
    if way not in cl.WAYS:
        raise dc.Open("this tool does not speak its protocol" if not way else f"'{way}' is not a way to connect")
    if way in SERIAL and str(entries.get("Usual serial master is stopped") or "").lower() != "yes":
        raise dc.Open("the usual serial master is not confirmed as stopped. Two masters on one bus disturb the plant")
    c = {"way": way, "unit": None, "network": None, "instance": None, "user": None}
    if way == "OPC UA":
        m = re.fullmatch(r"opc\.tcp://([^:/\s]+)(?::(\d+))?(/\S*)?", dc.text(d["Address"])) or re.fullmatch(r"([\d.]+)()()", dc.text(d["Address"]))
        if not m:
            raise dc.Open("address must look like opc.tcp://192.168.1.20:4840/path")
        port = dc.whole(m[2] or d["Port"] or 4840, 1, 65535, "port")
        c["host"] = f"opc.tcp://{host_of(m[1], way)}:{port}{m[3] or ''}"
        return c
    if way in ("Modbus RTU", "Modbus ASCII"):
        c["host"] = dc.text(d["Address"])
        if not re.fullmatch(r"COM\d+|/dev/[\w./-]+", c["host"]):
            raise dc.Open("address must be the serial port of the laptop, such as COM3 or /dev/ttyUSB0")
        c["speed"] = dc.whole(d["Speed"], 300, 921600, "speed")
        c["parity"], c["stop"] = dc.text(d["Parity"]).lower(), dc.whole(d["Stop bits"], 1, 2, "stop bits")
        if c["parity"] not in ("none", "even", "odd"):
            raise dc.Open("parity is missing")
    else:
        c["host"] = host_of(d["Address"], way)
        c["port"] = dc.whole(d["Port"] or cl.PORTS.get(way), 1, 65535, "port")
    if way in SERIAL:
        c["unit"] = dc.whole(d["Unit or MAC"], 1, 247, "unit address")  # 0 would speak to all devices
    elif way == "Modbus TCP":
        c["unit"] = dc.whole(255 if d["Unit or MAC"] is None else d["Unit or MAC"], 1, 255, "unit address")
    elif way == "BACnet/IP":
        if d["BACnet network"] is not None:
            c["network"], c["unit"] = dc.whole(d["BACnet network"], 1, 65534, "BACnet network"), dc.whole(d["Unit or MAC"], 0, 254, "MAC address")
        elif d["Protocol"] == "BACnet MS/TP":
            raise dc.Open("BACnet network number of the router is missing")
        c["instance"] = None if d["BACnet instance"] is None else dc.whole(d["BACnet instance"], 0, wire.ANY_INSTANCE - 1, "BACnet instance")
    elif way == "MQTT":
        c["user"] = d["User name"] and str(d["User name"])
    return c


def question(p, d, way):
    """What to ask for one point, or Open with what is missing."""
    said = p["Register, object or topic"]
    if way in (*SERIAL, "Modbus TCP"):
        f, a = dc.register(said, p["Function code or field"], d["List starts at"])
        if f in (1, 2):
            return {"function": f, "address": a, "count": 1, "type": "BOOL"}
        kind = dc.data_type(p["Data type"])
        count = dc.TYPES[kind][0]
        if a + count > 65536:
            raise dc.Open("register is outside 0 to 65535")
        dc.order(p["Word and byte order"]), dc.scale(p["Scale"])
        return {"function": f, "address": a, "count": count, "type": kind}
    dc.scale(p["Scale"])
    if way == "BACnet/IP":
        k, n = dc.bacnet_object(said)
        return {"object": k, "number": n}
    t = dc.text(said)
    if not t:
        raise dc.Open("topic is missing" if way == "MQTT" else "node id is missing")
    if way == "MQTT" and re.search(r"[+#]", t):
        raise dc.Open("write the exact topic, without + or #")
    if way == "OPC UA" and not re.fullmatch(r"(ns=\d+;)?[isgb]=.+", t):
        raise dc.Open("node id must look like ns=2;s=Meter1.kWh")
    return {"topic": t}


def plan(book, only=()):
    """[(device row, connection or None, why not)], and the same for its points."""
    out, points = [], {}
    for p in book["Points"]:
        points.setdefault(p["Device"], []).append(p)
    seen = [d["Device"] for d in book["Devices"]]
    twice = {t for t in seen if seen.count(t) > 1}
    if twice:
        sys.exit(f"Devices has these tags twice: {', '.join(map(str, sorted(twice)))}")
    lost = sorted({str(t) for t in points if t not in seen} | {t for t in only if t not in map(str, seen)})
    if lost:
        sys.exit(f"Not in the Devices sheet: {', '.join(lost)}")
    for d in book["Devices"]:
        if only and str(d["Device"]) not in only:
            continue
        try:
            c, why = settle(d, book["Permission"]), ""
        except dc.Open as e:
            c, why = None, str(e)
        rows = []
        for p in points.get(d["Device"], []):
            try:
                q, bad = question(p, d, c["way"]) if c else None, why
            except dc.Open as e:
                q, bad = None, str(e)
            rows.append({"row": p, "ask": q, "why": bad})
        out.append({"row": d, "link": c, "why": why, "points": rows})
    return out


def same_place(items):
    """Devices that would be asked at one and the same place."""
    at = {}
    for x in items:
        c = x["link"]
        if c and c["way"] not in ("MQTT", "OPC UA"):
            at.setdefault((c["host"], c.get("port"), c["network"], c["unit"]), []).append(str(x["row"]["Device"]))
    return [t for t in at.values() if len(t) > 1]


# ---------------------------------------------------------------- asking

class Run:
    """Asks one question at a time and keeps the raw answer of each."""

    def __init__(self, a, say=print):
        self.a, self.say, self.lines, self.silent = a, say, {}, {}

    def line(self, c):
        """The open connection for a device. A serial port stays open for all its devices."""
        key = (c["way"], c["host"], c.get("port"), c.get("speed"), c.get("parity"), c.get("stop"))
        if key not in self.lines:
            for k in [k for k in self.lines]:  # never more than one connection at a time
                self.lines.pop(k).close()
            t = self.a.timeout
            self.lines[key] = (wire.ModbusTCP(c["host"], c["port"], t) if c["way"] == "Modbus TCP" else wire.BACnet(c["host"], c["port"], t) if c["way"] == "BACnet/IP"
                               else wire.ModbusRTU(wire.SocketLine(c["host"], c["port"], t)) if c["way"] == "RTU over TCP"
                               else (wire.ModbusASCII if c["way"] == "Modbus ASCII" else wire.ModbusRTU)(wire.SerialLine(c["host"], c["speed"], c["parity"], c["stop"], t)))
        return self.lines[key]

    def ask(self, c, job):
        """(answer, seconds). The pause comes first, so that questions never follow each other at once."""
        time.sleep(self.a.pause)
        start = time.monotonic()
        try:
            return job(self.line(c)), round(time.monotonic() - start, 3)
        except (wire.Silent, wire.Unusable):
            for k in list(self.lines):  # the next question starts on a clean connection
                self.lines.pop(k).close()
            raise

    def one(self, x):
        """All questions to one Modbus or BACnet device."""
        c, out = x["link"], {"answered": False, "about": {}, "seconds": None}
        silent = refused = 0
        place = (c["way"], c["host"])
        if self.silent.get(place, 0) >= HOST_LIMIT:
            stop = f"{HOST_LIMIT} devices in a row at {c['host']} did not answer, so the rest there was not asked"
            for p in x["points"]:
                if p["ask"]:
                    p.update(state="No answer", why=stop)
            return {**out, "why": stop}
        first_error = ""
        if c["way"] == "BACnet/IP":
            try:
                n = wire.ANY_INSTANCE if c["instance"] is None else c["instance"]
                (_, real), out["seconds"] = self.ask(c, lambda w: w.read(8, n, 75, c["network"], c["unit"]))
                out["answered"], out["about"]["BACnet instance"] = True, real
                for name, prop in (("Name", 77), ("Maker", 121), ("Model", 70), ("Firmware", 44)):
                    try:
                        out["about"][name] = self.ask(c, lambda w: w.read(8, real, prop, c["network"], c["unit"]))[0]
                    except (wire.Refused, wire.Unusable):
                        pass
            except wire.Refused as e:
                out["answered"], first_error = True, f"BACnet instance {c['instance']}: {e}" if c["instance"] is not None else "it does not tell its BACnet instance. Fill it in to check that this is the right device"
            except (wire.Silent, wire.Unusable) as e:
                silent, first_error = silent + 1, str(e)
        for p in x["points"]:
            q = p["ask"]
            if not q:
                continue
            if silent >= SILENT_LIMIT or refused >= REFUSED_LIMIT:
                p.update(state="No answer" if silent >= SILENT_LIMIT else "Not tested", why=f"not asked, because the device {'did not answer' if silent >= SILENT_LIMIT else 'refused'} {silent or refused} questions in a row")
                continue
            p["time"] = dt.datetime.now().astimezone().isoformat(timespec="seconds")
            try:
                if c["way"] == "BACnet/IP":
                    got, s = self.ask(c, lambda w: w.read(q["object"], q["number"], 85, c["network"], c["unit"]))
                    p["value"], p["extra"] = got, {}
                    for name, prop in (("unit", 117), ("flags", 111)) if q["object"] <= 2 else (("flags", 111),):
                        try:
                            p["extra"][name] = self.ask(c, lambda w: w.read(q["object"], q["number"], prop, c["network"], c["unit"]))[0]
                        except (wire.Refused, wire.Unusable):
                            pass
                else:
                    got, s = self.ask(c, lambda w: w.read(c["unit"], q["function"], q["address"], q["count"]))
                    p["raw"] = got.hex()
                p["seconds"], out["answered"], silent, refused = s, True, 0, 0
                out["seconds"] = out["seconds"] or s
            except wire.Refused as e:
                p.update(state="Refused", why=str(e))
                out["answered"], refused, silent = True, refused + 1, 0
            except (wire.Silent, wire.Unusable) as e:
                if p.get("value") is not None:  # the value is there, only the unit or flags are not
                    continue
                p.update(state="No answer", why=str(e))
                silent += 1
                first_error = first_error or str(e)
        asked = c["way"] == "BACnet/IP" or any(p["ask"] for p in x["points"])
        self.silent[place] = 0 if out["answered"] or not asked else self.silent.get(place, 0) + 1
        return {**out, "why": first_error if asked else "no point of this device can be asked yet"}

    def messages(self, group):
        """All devices of one MQTT broker or one OPC UA server, in one connection."""
        c, now = group[0]["link"], lambda: dt.datetime.now().astimezone().isoformat(timespec="seconds")
        want = [p for x in group for p in x["points"] if p["ask"]]
        topics = list(dict.fromkeys(p["ask"]["topic"] for p in want))
        got, why = {}, ""
        if topics:
            try:
                if c["way"] == "MQTT":
                    secret, tls = None, c["port"] != 1883
                    if c["user"]:
                        if not tls:
                            raise wire.Refused("a login over port 1883 would send the password unencrypted, so it was not tried")
                        secret = os.environ.get("SITE_TEST_MQTT_PASSWORD") or getpass.getpass(f"Password of {c['user']} at {c['host']} (not saved): ")
                    self.say(f"Listening at {c['host']} for up to {self.a.listen:g} s")
                    got = wire.mqtt_listen(c["host"], c["port"], topics, self.a.listen, c["user"], secret, tls, self.a.ca, self.a.timeout)
                else:
                    got = wire.opcua_read(c["host"], topics, self.a.timeout, self.a.pause)
            except (wire.Silent, wire.Refused, wire.Unusable) as e:
                why, got = str(e), dict.fromkeys(topics, e)
        for p in want:
            g = got[p["ask"]["topic"]]
            p["time"] = now()
            if isinstance(g, Exception):
                p.update(state="Refused" if isinstance(g, wire.Refused) else "No answer", why=str(g))
            elif c["way"] == "MQTT":
                p["message"], p["extra"] = g[0].decode("utf-8", "replace")[:2000], {"stored": g[1]}
            else:
                v = g[0]
                p["value"] = v if isinstance(v, (bool, int, float, str)) or v is None else str(v)
                p["extra"] = {"status": g[1], "time": g[2].isoformat() if g[2] else ""}
        out = []
        for x in group:
            mine = [p for p in x["points"] if p["ask"]]
            out.append({"answered": any("state" not in p for p in mine), "about": {}, "seconds": None, "why": why or ("" if mine else "no point of this device can be asked yet")})
        return out

    def all(self, items):
        groups, done = {}, 0
        for x in items:
            if x["link"]:
                c = x["link"]
                key = (c["way"], c["host"], c.get("port"), c["user"]) if c["way"] in ("MQTT", "OPC UA") else ("one", id(x))
                groups.setdefault(key, []).append(x)
        try:
            for key, group in groups.items():
                self.say(f"Reading {', '.join(str(x['row']['Device']) for x in group)}")
                try:
                    results = [self.one(group[0])] if key[0] == "one" else self.messages(group)
                except Exception as e:  # a surprise at one device must not lose the readings of the others
                    fault = f"fault in the tool: {type(e).__name__}: {e}"
                    results = [{"answered": False, "about": {}, "seconds": None, "why": fault} for _ in group]
                    for p in (p for x in group for p in x["points"]):
                        if p["ask"] and not {"raw", "value", "message", "state"} & set(p):
                            p.update(state="No answer", why=fault)
                for x, r in zip(group, results):
                    x["result"] = r
                    done += 1
        except KeyboardInterrupt:
            self.say("Stopped. What was read is kept.")
            for x in items:
                if x["link"] and "result" not in x:
                    x["result"] = {"answered": any(p.get("raw") or "value" in p for p in x["points"]), "about": {}, "seconds": None, "why": "the test was stopped"}
                for p in x["points"]:
                    if p["ask"] and not {"raw", "value", "message", "state"} & set(p):
                        p.update(state="Not tested", why="the test was stopped")
        finally:
            for w in self.lines.values():
                w.close()
        return done


# ---------------------------------------------------------------- judging

def judge(p, way):
    """State and reason of one point, from its raw answer. A person decides if the test is passed."""
    row, notes = p["row"], []
    if "state" in p:
        return {"state": p["state"], "value": None, "why": p.get("why", "")}
    if not p["ask"]:
        return {"state": "Not tested", "value": None, "why": p["why"]}
    seen, allowed = dc.number(row["Shown on the device"]), dc.number(row["Accepted difference"])
    try:
        factor = dc.scale(row["Scale"])
    except dc.Open as e:
        return {"state": "Not tested", "value": None, "why": str(e)}
    v = p.get("value")
    if "raw" in p:
        raw, kind = bytes.fromhex(p["raw"]), p["ask"]["type"]
        if kind == "BOOL":
            v = raw[0] & 1
        else:
            how = dc.order(row["Word and byte order"])
            if how is None and len(raw) > 2:
                every = {k: x * (factor or 1) for k, x in dc.readings(raw, kind).items()}
                if len(set(raw)) > 1:
                    fits = [k for k, x in every.items() if seen is not None and dc.close(x, seen, max(allowed or 0, abs(seen) * .005))]
                    return {"state": "Order open", "value": None, "why": "word order is missing. " + "; ".join(f"{k}: {show(x)}" for k, x in every.items())
                            + (f". Only '{fits[0]}' is near the display. Check it with a second reading" if len(fits) == 1 else "")}
            how = how or "high word first"
            v = dc.value(raw, kind, how)
            if set(raw) == {255} or kind == "INT16" and raw == b"\x80\0":
                notes.append("this pattern often means that the device has no value")
            if factor is None and not kind.startswith("FLOAT"):
                notes.append("no scale in the map, so this is the raw number")
            if seen is not None and not (isinstance(v, float) and not math.isfinite(v)) and not dc.close(v * (factor or 1), seen, max(allowed or 0, abs(seen) * .005)):
                hint = dc.reasons(raw, kind, how, factor, seen, allowed)
                if hint:
                    notes.append(f"the display value would fit with {' or '.join(hint)}. Check the maker's list and a second reading")
    elif "message" in p:
        try:
            v = dc.message(p["message"].encode("utf-8"), row["Function code or field"])
        except dc.Open as e:
            return {"state": "Refused", "value": None, "why": str(e)}
        if p["extra"].get("stored"):
            notes.append("the broker had stored this message, so its age is not known")
    extra = p.get("extra") or {}
    flags = extra.get("flags")
    if isinstance(flags, list) and len(flags) == 4:
        on = [w for w, f in zip(("in alarm", "fault", "overridden", "out of service"), flags) if f]
        if on:
            notes.append(f"the device reports: {', '.join(on)}")
    if extra.get("unit") is not None:
        name = dc.UNITS.get(extra["unit"], f"BACnet unit {extra['unit']}")
        if row["Unit"] and extra["unit"] in dc.UNITS and dc.unit_name(name) != dc.unit_name(row["Unit"]) or bool(row["Unit"]) and name == "":
            notes.append(f"unit on the device is {name or 'not set'}, and the survey says {row['Unit']}")
    if way == "OPC UA" and extra.get("status") not in ("Good", "", None):
        notes.append(f"status {extra['status']}")
    n = v if isinstance(v, (int, float)) and not isinstance(v, bool) else dc.number(v)
    if n is None:
        return {"state": "Read", "value": show(v), "why": ". ".join(notes)}
    if not math.isfinite(n):
        return {"state": "Outside the range", "value": str(n), "why": ". ".join(["the bytes are not a number. Check data type and word order", *notes])}
    n = n * (factor or 1)
    state, span = "Read", dc.limits(row["Range"])
    if span and not span[0] <= n <= span[1]:
        state = "Outside the range"
        notes.insert(0, f"range of the survey is {row['Range']}")
    if seen is not None:
        gap = abs(n - seen)
        if allowed is None:
            notes.insert(0, f"display {show(seen)}, difference {show(gap)}. The accepted difference is missing")
        else:
            fits = round(gap, 9) <= allowed
            state = "Differs" if not fits else state if state != "Read" else "Agrees"
            notes.insert(0, f"display {show(seen)}, difference {show(gap)}, accepted {show(allowed)}")
    return {"state": state, "value": float(f"{n:.7g}"), "why": ". ".join(notes)}


def show(v):
    return f"{v:.7g}" if isinstance(v, float) else "" if v is None else str(v)


def asked(p, c):
    q = p["ask"]
    if not q:
        return ""
    if "function" in q:
        return f"unit {c['unit']}, function {q['function']:02}, address {q['address']} in the message, {q['count']} {'bit' if q['function'] < 3 else 'register' + ('s' if q['count'] > 1 else '')}"
    if "object" in q:
        return f"{next(k for k, v in dc.OBJECTS.items() if v == q['object'])}:{q['number']}, present value"
    return q["topic"]


def record(items, book, started):
    """The result as plain data. Passwords are never in it."""
    devices, points = [], []
    for x in items:
        r, c, d = x.get("result"), x["link"] or {}, x["row"]
        devices.append({"device": d["Device"], "description": d["Description"], "make": d["Make"], "model": d["Model"], "protocol": d["Protocol"], "connect_by": d["Connect by"], "test_no": d["Test no."],
                        "place": " ".join(str(v) for v in (c.get("host"), c.get("port"), f"network {c['network']}" if c.get("network") else None, f"unit {c['unit']}" if c.get("unit") is not None else None) if v),
                        "state": "Not tested" if not r or not r["answered"] and "asked yet" in r["why"] else "Answered" if r["answered"] else "No answer", "why": r["why"] if r else x["why"], "seconds": r and r["seconds"], "about": r["about"] if r else {}})
        for p in x["points"]:
            points.append({"point": p["row"]["Point"], "device": d["Device"], "way": c.get("way"), "asked": asked(p, c), **{k: p[k] for k in ("row", "ask", "why", "state", "raw", "value", "message", "extra", "time", "seconds") if k in p}})
    e = book["Permission"]
    local = any((x["link"] or {}).get("host", "").replace("opc.tcp://", "").startswith(("127.", "localhost")) for x in items)
    return {"tool": "protocol-test, read only", "started": started, "simulated": e["Tested on"] != "Real devices" or local, "permission": {k: cl.day(v).isoformat() if cl.day(v) else v for k, v in e.items()}, "devices": devices, "points": points}


def report(result, path, source):
    """The result as a workbook. It gives states and evidence, never 'Pass'."""
    for p in result["points"]:
        p["row"] = {**dict.fromkeys(cl.POINTS), **p["row"]}
        p["judged"] = judge(p, p["way"])
    wb, sim, e = Workbook(), result["simulated"], result["permission"]
    first = "SIMULATED. This is no evidence for the site. " if sim else ""
    ws = wb.active
    ws.title = "Result"
    put(ws, 1, 1, f"Protocol test: {e.get('Site') or ''}", bold=True, wrap=False)
    n = lambda rows, s: sum(r == s for r in rows)
    dev, pts = [d["state"] for d in result["devices"]], [p["judged"]["state"] for p in result["points"]]
    lines = [first.strip(), f"Started {result['started']}. Tested by {e.get('Tested by')}. Permission by {e.get('Permission given by')}, {e.get('Permission given on')} to {e.get('Valid until')}.",
             f"Devices: {n(dev, 'Answered')} answered, {n(dev, 'No answer')} did not answer, {n(dev, 'Not tested')} not tested.",
             "The tool only read. A state is not a passed test: a person enters the result in the test record.", "This file holds network addresses. Do not send it around."]
    for i, t in enumerate((t for t in lines if t), 2):
        put(ws, i, 1, t, wrap=False)
    at = table(ws, 9, ["Points", "Number", "Meaning"], [[k, n(pts, k), m] for k, m in MEANING], [30, 12, 100])
    if e.get("Remarks"):
        put(ws, at + 1, 1, f"Remarks: {e['Remarks']}", wrap=False)
    page(ws)

    def sheet(title, note, cols, rows, widths, colour=None):
        ws = wb.create_sheet(title)
        put(ws, 1, 1, first + note, wrap=False)
        end = table(ws, 3, cols, rows, widths)
        for r in range(4, end) if colour else ():
            c = ws.cell(r, colour)
            if c.value in COLOURS or c.value == "Answered":
                c.fill = PatternFill("solid", fgColor=COLOURS.get(c.value, "D5EBD3"))
        ws.freeze_panes, ws.print_title_rows = "B4", "3:3"
        page(ws)
    rows = []
    for d in result["devices"]:
        a = d["about"]
        notes = [d["why"]] if d["why"] else []
        for k, plan in (("Maker", d["make"]), ("Model", d["model"])):
            x, y = (re.sub(r"[^a-z0-9]", "", str(t or "").lower()) for t in (a.get(k), plan))
            if x and y and x not in y and y not in x:
                notes.append(f"{k.lower()} on the device is '{a[k]}', and the survey says '{plan}'")
        rows.append([d["device"], d["description"] or "", d["protocol"] or "", d["place"], d["state"], d["seconds"] if d["seconds"] is not None else "", "; ".join(f"{k}: {v}" for k, v in a.items()), ". ".join(notes)])
    sheet("Devices", "Did each device answer, and what does it say about itself?", ["Device", "Description", "Protocol", "Place", "State", "Answer time, s", "Says about itself", "Remarks"], rows, [16, 28, 16, 30, 13, 11, 44, 60], 5)
    rows = [[p["point"], p["row"]["Description"] or "", p["device"], p["judged"]["state"], p["judged"]["value"] if p["judged"]["value"] is not None else "", p["row"]["Unit"] or "", p["row"]["Range"] or "", p["row"]["Shown on the device"] if p["row"]["Shown on the device"] is not None else "",
             p["judged"]["why"], p["asked"], p.get("raw") or p.get("message") or ("" if p.get("value") is None else str(p["value"])), p.get("time") or ""] for p in result["points"]]
    sheet("Points", "What was read, against the point map.", ["Point", "Description", "Device", "State", "Value read", "Unit", "Range", "Shown on the device", "Why", "Asked", "Raw answer", "Time"], rows, [24, 28, 15, 16, 13, 9, 12, 12, 60, 44, 26, 25], 4)
    lines, groups, when = [], {}, result["started"][:16].replace("T", " ")
    for d in result["devices"]:
        groups.setdefault(d["test_no"], []).append(d)
    for no, ds in groups.items():
        lost, left = [d["device"] for d in ds if d["state"] == "No answer"], [d["device"] for d in ds if d["state"] == "Not tested"]
        if len(left) < len(ds):
            lines.append([no or "", f"{first}Read by the test laptop on {when}: {len(ds) - len(lost) - len(left)} of {len(ds)} answered." + (f" No answer: {', '.join(lost)}." if lost else "") + (f" Not tested: {', '.join(left)}." if left else "") + f" File {source}"])
    for p in result["points"]:
        j = p["judged"]
        if j["state"] not in ("Not tested", "No answer"):
            lines.append([p["row"]["Test no."] or "", f"{first}Read by the test laptop on {(p.get('time') or when)[:16].replace('T', ' ')}: " + (f"{show(j['value'])} {p['row']['Unit'] or ''}".strip() if j["value"] is not None else j["state"].lower()) + (f", {j['why']}" if j["state"] in ("Differs", "Outside the range", "Refused") else "") + f". File {source}"])
    sheet("For The Test Record", "Evidence for the test record. It shows what the laptop read, not what the panel or platform shows. Copy a line to 'Measured or seen', then decide the result yourself.", ["Test no.", "Evidence"], lines, [34, 130])
    save(wb, path)
    return dev, pts


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("list", help="connection-list.xlsx")
    ap.add_argument("--start", action="store_true", help="contact the allowed devices")
    ap.add_argument("--only", nargs="+", default=[], metavar="TAG")
    ap.add_argument("--compare", metavar="RESULT.json", help="compare saved readings with the values now in the list")
    ap.add_argument("--pause", type=float, default=.5, help="seconds between two questions, 0.1 or more (default 0.5)")
    ap.add_argument("--timeout", type=float, default=3, help="seconds to wait for an answer (default 3)")
    ap.add_argument("--listen", type=float, default=120, help="seconds to wait for MQTT messages (default 120, at most 900)")
    ap.add_argument("--ca", help="certificate of the MQTT broker's own authority")
    ap.add_argument("--output", help="folder for the results (default: beside the list)")
    a = ap.parse_args()
    if not .1 <= a.pause <= 60 or not .1 <= a.timeout <= 60 or not 1 <= a.listen <= 900:
        ap.error("--pause and --timeout take 0.1 to 60 seconds, --listen 1 to 900")
    if a.start and a.compare:
        ap.error("--compare contacts nothing, so it cannot be used with --start")
    book = cl.read(a.list)
    folder = pathlib.Path(a.output or pathlib.Path(a.list).parent)
    now = dt.datetime.now().astimezone()
    base = folder / f"protocol-test-{now:%Y-%m-%d-%H%M%S}"
    if a.compare:
        try:
            result = json.loads(pathlib.Path(a.compare).read_text(encoding="utf-8"))
            points = result["points"]
        except (OSError, ValueError, KeyError, TypeError) as e:
            sys.exit(f"Cannot read {a.compare}: {e}")
        rows, settings = {p["Point"]: p for p in book["Points"]}, {d["Device"]: d for d in book["Devices"]}
        changed = []
        for p in points:
            new = rows.get(p["point"])
            if not new:
                continue
            if p.get("ask"):
                try:
                    again = question(new, settings[p["device"]], p["way"])
                except (dc.Open, KeyError):
                    again = None
                if not again or {**again, "type": 0} != {**p["ask"], "type": 0}:
                    changed.append(p["point"])  # the old answer belongs to another question
                    continue
                p["ask"] = again
            p["row"] = new
        if changed:
            print(f"CHECK these points now ask something else, so read them again: {', '.join(map(str, changed))}")
        base = folder / f"{pathlib.Path(a.compare).stem}-compared-{now:%H%M%S}"
        source = pathlib.Path(a.compare).name
    else:
        items = plan(book, a.only)
        stop = permission(book["Permission"], now.date())
        go = [x for x in items if x["link"]]
        clash = same_place(items)
        for t in clash:
            print(f"CHECK the same address is given for {', '.join(t)}")
        if not a.start:
            for t in stop:
                print("CHECK", t)
            for x in items:
                n = sum(bool(p["ask"]) for p in x["points"])
                print(f"{x['row']['Device']}: " + (f"would ask {n} of {len(x['points'])} points by {x['link']['way']} at {x['link']['host']}" if x["link"] else f"not asked: {x['why']}"))
                for p in x["points"]:
                    if x["link"] and not p["ask"]:
                        print(f"  {p['row']['Point']}: {p['why']}")
            print("Nothing was contacted. Add --start to read the devices.")
            return
        if stop:
            sys.exit("Nothing was contacted.\n" + "\n".join(stop))
        if clash:
            sys.exit("Nothing was contacted. Correct the addresses first.")
        if not go:
            sys.exit("Nothing was contacted. No device can be asked:\n" + "\n".join(f"{x['row']['Device']}: {x['why']}" for x in items[:20]))
        print(f"Permission by {book['Permission']['Permission given by']}. Asking {len(go)} of {len(items)} devices, one question at a time. Ctrl+C stops.")
        Run(a).all(items)
        result = record(items, book, now.isoformat(timespec="seconds"))
        folder.mkdir(parents=True, exist_ok=True)
        base.with_suffix(".json").write_text(json.dumps(result, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        source = f"{base.name}.json"
    dev, pts = report(result, base.with_suffix(".xlsx"), source)
    if result["simulated"]:
        print("CHECK this was a simulated test. It is no evidence for the site")
    print("Devices: " + ", ".join(f"{s.lower()} {dev.count(s)}" for s in ("Answered", "No answer", "Not tested")))
    print("Points: " + ", ".join(f"{s.lower()} {pts.count(s)}" for s, _ in MEANING if pts.count(s)))
    print(f"Wrote {base.with_suffix('.xlsx')}")


if __name__ == "__main__":
    main()
