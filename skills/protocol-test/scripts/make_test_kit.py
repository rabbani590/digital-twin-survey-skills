#!/usr/bin/env python3
"""Make the folder that the team takes to site: the connection list in Excel, the read-only test tool and a short guide. Contacts nothing.

Usage: python3 make_test_kit.py survey.json test-kit [--mapping integration-specification.xlsx] [--profile company-profile.json]
"""
import argparse
import pathlib
import re
import shutil
import sys

from openpyxl import load_workbook

import connection_list as cl
import engineering as en
import house_style
import survey_common as sc
from xlsx_common import save

HERE = pathlib.Path(__file__).resolve().parent
TOOL = ("read_devices.py", "wire.py", "decode.py", "connection_list.py", "xlsx_common.py")
WAY = {"Modbus RTU": "Modbus RTU", "Modbus ASCII": "Modbus ASCII", "Modbus TCP": "Modbus TCP", "BACnet/IP": "BACnet/IP", "BACnet MS/TP": "BACnet/IP", "MQTT": "MQTT", "OPC UA": "OPC UA"}
GUIDE = """HOW TO TEST ON SITE

The tool reads devices and compares them with the point map. It cannot write. It asks only the devices in connection-list.xlsx that are marked Yes.

Before the visit
1. Get permission from the owner of the control network, in writing. Agree the day, and who watches the plant.
2. Fill the yellow cells of connection-list.xlsx.
3. On the laptop: Python 3.9 or later, then: pip install openpyxl
   For a serial port also: pip install pyserial     For OPC UA also: pip install asyncua
4. See what would be asked. This contacts nothing:
   python3 read_devices.py connection-list.xlsx

On site
5. Connect the laptop where the owner says. Never open a live panel: a qualified electrician does that.
6. A serial bus has one master. Two masters disturb each other, and the plant may lose its readings or control.
   Test a serial bus only while its usual master is off the bus and the owner agreed.
   Some Modbus TCP devices accept only one connection. Ask the owner to watch that the usual system keeps reading.
7. Start with one device, and look at the result:
   python3 read_devices.py connection-list.xlsx --start --only EM-01
8. Then all allowed devices:
   python3 read_devices.py connection-list.xlsx --start
   Ctrl+C stops at once and keeps what was read.
9. Read the display of each device at the same moment, and write it under "Shown on the device".
   Compare without asking the devices again:
   python3 read_devices.py connection-list.xlsx --compare protocol-test-DATE.json

After the visit
10. Put the usual master back, and check with the owner that everything works as before.
11. Keep the .json and .xlsx result files together with this folder. They hold network addresses: do not send them around.
12. A reading is not a passed test. A person enters the result in the test record, with name and date.
"""


def mapping(path):
    """{point: {column of the list: value}} and {device: {...}} from the integration specification workbook."""
    try:
        wb = load_workbook(path, data_only=True)
    except Exception as e:
        sys.exit(f"Cannot read {path}: {e}")
    points, devices = {}, {}
    for sheet in ("Modbus", "BACnet", "OPC UA", "MQTT"):
        for r in (cl.rows_of(wb[sheet], "Point tag") if sheet in wb.sheetnames else None) or []:
            p, d = {}, devices.setdefault(r.get("Device"), {})
            if sheet == "Modbus":
                p = {"Register, object or topic": r.get("Register"), "Function code or field": r.get("Function code"), "Data type": r.get("Data type"), "Scale": r.get("Scale"), "Word and byte order": r.get("Word and byte order")}
                d["Unit or MAC"] = d.get("Unit or MAC") or r.get("Unit address")
            elif sheet == "BACnet":
                kind, no = r.get("Object type"), r.get("Object number")
                p = {"Register, object or topic": f"{kind}:{no}" if kind and no is not None else r.get("Object as written")}
                d["BACnet instance"] = d.get("BACnet instance") or r.get("Device instance")
                d["Unit or MAC"] = d.get("Unit or MAC") or r.get("MAC address")
            elif sheet == "OPC UA":
                p, d["Address"] = {"Register, object or topic": r.get("Node id"), "Data type": r.get("Data type")}, d.get("Address") or r.get("Endpoint")
            else:
                p = {"Register, object or topic": r.get("Topic"), "Function code or field": r.get("Field in the message"), "Data type": r.get("Data type")}
            points[r["Point tag"]] = {k: v for k, v in p.items() if v is not None}
    return points, {t: {k: v for k, v in d.items() if v is not None} for t, d in devices.items()}


def slug(text):
    return re.sub(r"[^A-Za-z0-9]+", "", str(text)).upper()


def rows(data, given=({}, {})):
    """Device rows, point rows and notes. Nothing is marked as allowed, and no proposed address is written."""
    assets, notes = sc.index(data["assets"]), []
    refused = {d["tag"] for d in en.connected(data) if assets.get(d.get("asset"), {}).get("monitor") is False}
    used = {**data, "devices": [d for d in data["devices"] if d["tag"] not in refused]}
    net = {t: r for r in en.networks(used) for t in r["devices"] if r["protocol"] != "Pulse"}
    devices, points, other = [], [], []
    for d in en.connected(used):
        r = net.get(d["tag"])
        if not r:
            continue
        way = WAY.get(r["protocol"], "")
        if not way:
            other.append(d["tag"])
        row = {"Device": d["tag"], "Description": d.get("description"), "Status": d.get("status", "unknown"), "Make": d.get("make"), "Model": d.get("model"), "Panel": d.get("panel"), "Protocol": r["protocol"],
               "Life safety": "Yes" if sc.is_life_safety(d, assets.get(d.get("asset"))) else "", "Connect by": way,
               "Port": cl.PORTS.get(way), "Test no.": f"COM-{r['panel']}-{slug(r['protocol'])}" + (f"-{r['read_through']}" if r["read_through"] else "") + "-01"}
        a = str(d.get("address") if d.get("address") is not None else "").strip()
        if a:
            m = re.fullmatch(r"([^:/\s]+)(?::(\d+))?", a)
            if r["protocol"] in ("Modbus RTU", "Modbus ASCII", "BACnet MS/TP"):
                row["Unit or MAC"] = a
            elif m and way != "OPC UA":
                row["Address"], row["Port"] = m[1], int(m[2]) if m[2] else row["Port"]
            else:
                row["Address"] = a
        for k, v in given[1].get(d["tag"], {}).items():
            row[k] = row.get(k) or v
        devices.append(row)
    known = {r["Device"] for r in devices}
    for p in data["points"]:
        if p["signal"] != "COMM" or p["device"] not in known:
            continue
        row = {"Point": p["tag"], "Description": p.get("description"), "Device": p["device"], "Unit": p.get("unit"), "Range": p.get("range"), "Register, object or topic": p.get("register"),
               "Data type": p.get("data_type"), "Scale": p.get("scale"), "Word and byte order": p.get("byte_order"), "Test no.": f"SIG-{p['tag']}"}
        for k, v in given[0].get(p["tag"], {}).items():
            if row.get(k) in (None, ""):
                row[k] = v
        points.append(row)
    if other:
        notes.append(f"This tool does not speak the protocol of {sc.compress_tags(other)}. Read them at their own gateway, or by MQTT when the gateway offers it.")
    if refused:
        notes.append(f"Left out, because the client does not want this equipment connected: {sc.compress_tags(refused)}")
    routed = [r["Device"] for r in devices if r["Protocol"] == "BACnet MS/TP"]
    if routed:
        notes.append(f"BACnet MS/TP devices are read through a BACnet router. Fill its address, the network number and the MAC address: {sc.compress_tags(routed)}")
    for word, column in (("register, object or topic", "Register, object or topic"),):
        empty = [r["Point"] for r in points if r.get(column) in (None, "")]
        if empty:
            notes.append(f"{len(empty)} of {len(points)} points have no {word}: {sc.short_tags(empty)}")
    safety = [r["Device"] for r in devices if r["Life safety"]]
    if safety:
        notes.append(f"Life-safety devices, not asked without the owner's permission on their own line: {sc.compress_tags(safety)}")
    return devices, points, notes


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("survey")
    ap.add_argument("output", help="new folder")
    ap.add_argument("--mapping", help="filled integration specification, for registers that the survey does not have")
    ap.add_argument("--profile")
    a = ap.parse_args()
    out = pathlib.Path(a.output)
    if (out / "connection-list.xlsx").exists():
        ap.error(f"{out} already holds a connection list, which may be filled in. Name a new folder")
    data = sc.load(a.survey)
    sc.report_checks(data)
    devices, points, notes = rows(data, mapping(a.mapping) if a.mapping else ({}, {}))
    if not devices:
        sys.exit("The survey has no device that is read over a network, so there is nothing to test.")
    wb = cl.workbook(data["project"], devices, points, notes)
    house_style.excel(wb, house_style.load(a.survey, a.profile, data["project"], "protocol"))
    out.mkdir(parents=True, exist_ok=True)
    save(wb, out / "connection-list.xlsx")
    for f in TOOL:
        shutil.copyfile(HERE / f, out / f)
    (out / "HOW-TO.txt").write_text(GUIDE, encoding="utf-8")
    for t in notes:
        print("CHECK", t)
    print(f"Wrote {out}: {len(devices)} devices and {len(points)} points. None is marked as allowed yet")


if __name__ == "__main__":
    main()
