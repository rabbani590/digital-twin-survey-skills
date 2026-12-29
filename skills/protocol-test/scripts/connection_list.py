"""The connection list: an Excel workbook that says who allowed the test, which devices may be asked, and what to ask them."""
import datetime as dt
import sys

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from xlsx_common import INPUT, Workbook, page, put, table

HEAD = 4
WAYS = ("Modbus TCP", "Modbus RTU", "Modbus ASCII", "RTU over TCP", "BACnet/IP", "MQTT", "OPC UA")
PORTS = {"Modbus TCP": 502, "BACnet/IP": 47808, "MQTT": 8883, "OPC UA": 4840}
PERMISSION = (("Site", "As the owner calls it"), ("Permission given by", "Name and role. This person must be allowed to decide about the control network"), ("Permission given on", "Date"), ("Valid until", "Last day of the test"),
              ("Tested by", "Name of the person at the laptop"), ("Tested on", "Real devices, or Simulator for a practice run"),
              ("Usual serial master is stopped", "Yes only when the owner agreed and the controller that normally reads this serial bus is off the bus. Needed for Modbus RTU, ASCII and RTU over TCP"),
              ("Remarks", "Never write a password here"))
DEVICES = ["Device", "Description", "Status", "Make", "Model", "Panel", "Protocol", "Life safety", "Test allowed", "Life-safety permission", "Connect by", "Address", "Port", "Unit or MAC", "BACnet network", "BACnet instance",
           "List starts at", "Speed", "Parity", "Stop bits", "User name", "Remarks", "Test no."]
POINTS = ["Point", "Description", "Device", "Unit", "Range", "Register, object or topic", "Function code or field", "Data type", "Scale", "Word and byte order", "Shown on the device", "Accepted difference", "Remarks", "Test no."]
DEVICE_ENTRY, POINT_ENTRY = DEVICES[8:22], POINTS[5:13]
HELP = (
    "1. Permission: fill every yellow cell. Without a name and valid dates the tool contacts nothing.",
    "2. Devices: write Yes under 'Test allowed' for each device that the owner allows. An empty cell means no.",
    "3. Life-safety devices also need the name and date of the owner's permission on their own line. They are only read.",
    "4. Address: the IP address of the device, or the serial port of the laptop such as COM3. One address for each line, never a range.",
    "5. Unit or MAC: the Modbus unit address, or the BACnet MS/TP address behind a router. Fill 'BACnet network' only for a device behind a router.",
    "6. List starts at: 0 or 1, as the maker's register list counts. Leave it empty only when the list prints 40001, 30001 or 10001 for the first register.",
    "7. Points: registers, objects, topics and nodes come from the maker's list for the exact model, never from a similar one.",
    "8. Function code or field: 3 for holding registers, 4 for input registers. For MQTT, the name of the field in the message.",
    "9. Shown on the device: read it from the display at the moment of the test. Accepted difference: agreed by people before the test.",
    "10. Never write a password in this file. The tool asks for it when it is needed and does not save it.")


def choice(ws, column, first, last, options):
    v = DataValidation(type="list", formula1=f'"{",".join(options)}"', allow_blank=True)
    v.error, v.showErrorMessage = f"Choose {', '.join(options)}, or leave the cell empty", True
    ws.add_data_validation(v)
    v.add(f"{column}{first}:{column}{last}")


def workbook(project, devices, points, notes):
    """The list as a workbook. 'devices' and 'points' are lists of {column: value}."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Read First"
    put(ws, 1, 1, f"Connection list: {project.get('name') or 'Untitled'}", bold=True, wrap=False)
    if project.get("example"):
        put(ws, 2, 1, "Made-up example data.", wrap=False)
    lines = [*HELP, "", *(["Open before the test:"] if notes else []), *notes]
    for i, t in enumerate(lines, 4):
        put(ws, i, 1, t)
    ws.column_dimensions["A"].width = 130
    page(ws)

    ws = wb.create_sheet("Permission")
    put(ws, 1, 1, "Who allowed this test", bold=True, wrap=False)
    put(ws, 2, 1, "The test reads devices on the owner's control network. Dates as 2026-03-31.", wrap=False)
    table(ws, HEAD, ["Detail", "Entry", "What to write"], [[k, (project.get("site") or "") if k == "Site" else "", w] for k, w in PERMISSION], [32, 44, 90])
    rows = {k: HEAD + i for i, (k, _) in enumerate(PERMISSION, 1)}
    for r in rows.values():
        ws.cell(r, 2).fill = INPUT
    choice(ws, "B", rows["Tested on"], rows["Tested on"], ("Real devices", "Simulator"))
    choice(ws, "B", rows["Usual serial master is stopped"], rows["Usual serial master is stopped"], ("Yes", "No"))
    page(ws)

    for name, cols, entry, rows, wide, note in (
            ("Devices", DEVICES, DEVICE_ENTRY, devices, {"Device": 16, "Description": 28, "Protocol": 16, "Life-safety permission": 24, "Connect by": 15, "Address": 26, "Remarks": 26, "Test no.": 26}, "Only devices with 'Test allowed' = Yes are asked. Ask for one line first and look at the result."),
            ("Points", POINTS, POINT_ENTRY, points, {"Point": 24, "Description": 30, "Device": 16, "Register, object or topic": 28, "Function code or field": 16, "Word and byte order": 20, "Remarks": 24, "Test no.": 26}, "Yellow cells are open. A point with a missing entry is not read, and the result says what is missing.")):
        ws = wb.create_sheet(name)
        put(ws, 1, 1, f"{name} of the test", bold=True, wrap=False)
        put(ws, 2, 1, note, wrap=False)
        end = table(ws, HEAD, cols, [[r.get(c) if r.get(c) is not None else "" for c in cols] for r in rows], [wide.get(c, 12) for c in cols]) - 1
        for r in range(HEAD + 1, end + 1):
            for c in entry:
                ws.cell(r, cols.index(c) + 1).fill = INPUT
        at = lambda c: get_column_letter(cols.index(c) + 1)
        if name == "Devices" and rows:
            for c, options in (("Test allowed", ("Yes", "No")), ("Connect by", WAYS), ("List starts at", ("0", "1")), ("Parity", ("None", "Even", "Odd")), ("Stop bits", ("1", "2"))):
                choice(ws, at(c), HEAD + 1, end, options)
        if rows:
            ws.auto_filter.ref = f"A{HEAD}:{get_column_letter(len(cols))}{end}"
        ws.freeze_panes, ws.print_title_rows = f"B{HEAD + 1}", f"{HEAD}:{HEAD}"
        page(ws)
    return wb


def rows_of(ws, first):
    """[{column: value}] of a sheet whose header row starts with 'first'."""
    grid = ws.iter_rows(values_only=True)
    head = next((r for r in grid if r and str(r[0] or "").strip() == first), None)
    if head is None:
        return None
    out = []
    for r in grid:
        line = {str(h).strip(): (v.strip() if isinstance(v, str) else v) for h, v in zip(head, r) if h}
        line = {k: None if v == "" else v for k, v in line.items()}
        if any(v is not None for v in line.values()):
            out.append(line)
    return out


def read(path):
    try:
        wb = load_workbook(path, data_only=True)
    except Exception as e:
        sys.exit(f"Cannot read {path}: {e}")
    out = {}
    for sheet, cols in (("Permission", ["Detail", "Entry"]), ("Devices", DEVICES), ("Points", POINTS)):
        rows = rows_of(wb[sheet], cols[0]) if sheet in wb.sheetnames else None
        if rows is None:
            sys.exit(f"{path}: the sheet '{sheet}' is missing. Use the list that make_test_kit.py made")
        lost = [c for c in cols if rows and c not in rows[0]]
        if lost:
            sys.exit(f"{path}, sheet '{sheet}': column missing: {', '.join(lost)}")
        out[sheet] = rows
    out["Permission"] = {r["Detail"]: r["Entry"] for r in out["Permission"]}
    return out


def day(v):
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    for f in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d %b %Y", "%d %B %Y"):
        try:
            return dt.datetime.strptime(str(v or "").strip(), f).date()
        except ValueError:
            pass
    return None
