#!/usr/bin/env python3
"""Build an IO summary workbook from survey.json.

Usage: python3 io_summary.py survey.json io-summary.xlsx [--csv io-list.csv]
"""
import argparse
import csv
import pathlib
import re

import engineering as en
import house_style
import survey_common as sc
from suggest_points import reject_quantities
from xlsx_common import INPUT, Font, Formula, Workbook, page, put, save, table

LIST_HEAD = ["Point tag", "Point", "Device", "Device description", "System", "Asset", "Zone", "Panel", "Signal",
             "Unit", "Range", "Protocol", "Device status", "Assumed"]
AWS_KB, AZURE_KB = 5, 4  # size of one charged message, see references/io-rules.md


def count_block(ws, row, title, field_col, values, end):
    """A table of point counts by signal, written as formulas over the IO List. Returns the total row."""
    put(ws, row, 1, title, bold=True, wrap=False)
    head = row + 1
    rows = []
    for i, v in enumerate(values, head + 1):
        cells = [Formula(f"=SUMPRODUCT(('IO List'!${field_col}$2:${field_col}${end}=$A{i})*('IO List'!$I$2:$I${end}={c}${head}))")
                 for c in "BCDEF"]
        rows.append([v, *cells, Formula(f"=SUM(B{i}:E{i})"), Formula(f"=SUM(B{i}:F{i})")])
    last = head + len(values)
    rows.append(["Total"] + [Formula(f"=SUM({c}{head + 1}:{c}{last})") for c in "BCDEFGH"])
    table(ws, head, [title.replace("Points by ", "").capitalize(), *sc.SIGNALS, "Hardwired", "All points"], rows,
          [30, 9, 9, 9, 9, 9, 12, 12])
    for c in ws[last + 1]:
        c.font = Font(bold=True)
    return last + 1


def network_sheets(wb, data, nets, spare, listed):
    """Network, Gateway Sizing and Comm Map: what is read over a network, what the gateway must carry, and where each value comes from."""
    ws = wb.create_sheet("Network")
    rows = []
    for i, r in enumerate(nets, 2):
        length = f"{r['length_m']:g}" if r["length_m"] is not None else ""
        if r["length_missing"] and r["kind"] in ("serial", "bus"):
            length = f"{length} + " * bool(length) + f"{len(r['length_missing'])} not measured"
        rows.append([r["panel"], r["protocol"], len(r["devices"]), r["points"],
                     Formula(f"=ROUNDUP(ROUND(C{i}*(1+Modules!$B$1/100),6)/{en.TRUNK_DEVICES},0)") if r["kind"] == "serial" else "",
                     sc.compress_tags(sorted(r["devices"])), r["read_through"] or "Directly", length, "; ".join(r["checks"])])
    table(ws, 1, ["Panel", "Protocol", "Devices", "Points", "RS-485 trunks", "Device tags", "Read through", "Bus cable, m", "To correct"], rows,
          [20, 22, 10, 10, 14, 50, 16, 20, 50])
    page(ws)

    ws, seconds = wb.create_sheet("Gateway Sizing"), data["design"].get("poll_seconds")
    put(ws, 1, 1, "What each gateway or controller must carry. Yellow cells are assumptions: change them and the results follow.", wrap=False)
    given = [("Spare allowance (%)", Formula("=Modules!$B$1"), "From the Modules sheet"),
             ("Time between two readings sent to the platform, s", seconds or en.POLL_SECONDS, "Given in the survey" if seconds else "Assumption"),
             ("Size of one value with name, unit and time, bytes", en.VALUE_BYTES, "Assumption"),
             ("Serial speed, baud", en.BAUD, "Assumption. Must be the same for every device on a trunk"),
             ("Time a meter takes to answer, ms", en.RESPONSE_MS, "Assumption. See the meter's manual")]
    for i, (name, value, why) in enumerate(given, 3):
        put(ws, i, 1, name)
        put(ws, i, 2, value, fill=None if isinstance(value, Formula) else INPUT)
        put(ws, i, 3, why, wrap=False)
    gates = en.gateways(data, spare, nets)
    rows = []
    for i, g in enumerate(gates, 10):
        told = {"Listed": "listed on the panel", "Not listed": "NOT listed on the panel, so a converter or another gateway may be needed", "To confirm": "to confirm with the supplier"}
        rows.append([g["panel"], g["devices"], g["points"], Formula(f"=ROUNDUP(ROUND(C{i}*(1+$B$3/100),6),0)"), g["serial_ports"], g["ip_devices"], g["radio_devices"],
                     "; ".join(f"{p}: {told[v]}" for p, v in g["protocols"].items()) or "None",
                     Formula(f"=C{i}*$B$5*86400/$B$4*30/1000000"),
                     Formula(f"=ROUNDUP(C{i}*$B$5/{AWS_KB * 1024},0)*86400/$B$4"), Formula(f"=ROUNDUP(C{i}*$B$5/{AZURE_KB * 1024},0)*86400/$B$4")])
    end = table(ws, 9, ["Panel or gateway", "Network devices", "Network points", "Points with spare", "RS-485 ports", "Ethernet devices", "Radio devices", "Protocols, and what is known of the panel",
                        "Data per 30 days, MB", "AWS IoT Core message units per day", "Azure IoT Hub message units per day"], rows, [44, 11, 11, 11, 10, 10, 10, 50, 13, 16, 16])
    for r in range(10, end):
        ws.cell(r, 9).number_format, ws.cell(r, 10).number_format, ws.cell(r, 11).number_format = "0.0", "#,##0", "#,##0"
    put(ws, end, 1, f"Message units: all values of a panel in one message, charged in blocks of {AWS_KB} KB by AWS and {AZURE_KB} KB by Azure. MB is the values only, without connection overhead.", wrap=False)
    modbus = [r for r in nets if r["read_seconds"] is not None and r["points"]]
    if modbus:
        put(ws, end + 2, 1, "Time to read one Modbus trunk once, slowest case: one request for each value", bold=True, wrap=False)
        rows = []
        for i, r in enumerate(modbus, end + 4):
            chars, bits = (24, 11) if r["protocol"] == "Modbus RTU" else (36, 10)  # both messages, with the RTU pauses, for one two-register value
            rows.append([f"{r['panel']}, {r['protocol']}" + (f", through {r['read_through']}" if r["read_through"] else ""), r["points"], r["trunks"], r["busiest_points"],
                         Formula(f"=D{i}*({chars}*{bits}/$B$6+$B$7/1000)"), Formula(f'=IF(E{i}>$B$4,"Too slow: add a trunk, raise the speed or read less often","Fits in the reading interval")')])
        last = table(ws, end + 3, ["Trunk", "Points", "Trunks", "Points on the fullest trunk", "Seconds", "Result"], rows)
        for r in range(end + 4, last):
            ws.cell(r, 5).number_format = "0.0"
        put(ws, last, 1, "The survey does not say which device is on which trunk, so the devices are shared as evenly as possible. A less even split is slower.", wrap=False)
    page(ws)

    comm = [r for r in listed if r[8] == "COMM"]
    if comm:
        ws, devices, own = wb.create_sheet("Comm Map"), sc.index(data["devices"]), sc.index(data["points"])
        address, through = en.device_addresses(data), sc.read_by(data)
        rows = []
        for r in comm:
            d, p, (number, state) = devices[r[2]], own[r[0]], address.get(r[2], ("", "To assign"))
            rows.append([r[0], r[1], r[2], r[3], en.protocol_of(d) or "Not recorded", through.get(r[2], {}).get("tag", "Directly"), r[7], number, state,
                         str(p.get("register") or ""), r[9], r[10], seconds or "", ""])
        put(ws, 1, 1, "Fill the yellow cells from the maker's register map or object list. Proposed addresses are free numbers, to be set at commissioning.", wrap=False)
        end = table(ws, 3, ["Point tag", "Point", "Device", "Device description", "Protocol", "Read through", "Panel or gateway", "Device address", "Address is", "Register, object or topic",
                            "Unit", "Range", "Reading interval, s", "Tested on"], rows, [22, 28, 15, 28, 20, 14, 16, 12, 24, 22, 9, 12, 12, 12])
        for r in range(4, end):
            for c in (8, 10, 13, 14):
                if ws.cell(r, c).value in (None, ""):
                    ws.cell(r, c).fill = INPUT
        ws.freeze_panes, ws.auto_filter.ref, ws.print_title_rows = "B4", f"A3:N{end - 1}", "3:3"
        page(ws)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("survey")
    ap.add_argument("output")
    ap.add_argument("--csv", help="also write the IO list as CSV")
    ap.add_argument("--profile", help="company settings; company-profile.json beside the survey is used if it exists")
    a = ap.parse_args()
    data = sc.load(a.survey)
    look, settings = house_style.load(a.survey, a.profile, data["project"], "io"), house_style.read(house_style.find(a.survey, a.profile))
    if data["design"].get("spare_percent") is None and settings.get("spare_percent") is not None:
        data["design"]["spare_percent"] = settings["spare_percent"]
    if isinstance(settings.get("module_channels"), dict):  # a value in the survey always wins
        data["design"]["module_channels"] = {**settings["module_channels"], **(data["design"].get("module_channels") or {})}
    reject_quantities(data)
    warnings = sc.report_checks(data)
    if not data["points"]:
        raise SystemExit("The survey has no points, so there is nothing to summarise. Run suggest_points.py first.")
    extra = {}
    for d in data["devices"]:
        if not sc.in_base(d):
            n = sum(p["device"] == d["tag"] for p in data["points"])
            extra.setdefault(d["scope"], [[], 0])
            extra[d["scope"]][0].append(d["tag"])
            extra[d["scope"]][1] += n
    data = sc.without_options(data)
    devices, panels = sc.index(data["devices"]), sc.index(data["panels"])
    counts = sc.panel_counts(data)
    spare, channels = sc.spare_percent(data), sc.module_channels(data)

    listed = []
    for p in sorted(data["points"], key=lambda p: (devices[p["device"]].get("panel") or "~",
                                                   sc.SIGNALS.index(p["signal"]), p["tag"])):
        d = devices[p["device"]]
        listed.append([p["tag"], p.get("description", ""), d["tag"], d.get("description", ""),
                       d.get("system") or "not recorded", d.get("asset") or "none", d.get("zone", ""),
                       d.get("panel") or "UNASSIGNED", p["signal"], p.get("unit", ""), str(p.get("range") or ""),
                       d.get("protocol", ""), d.get("status", "unknown"), "yes" if p.get("assumed") else "no"])
        if p["signal"] in ("AI", "AO") and not p.get("range"):
            warnings.append(f"point {p['tag']}: analog signal with no range")
    monitored = {d.get("asset") for d in data["devices"] if any(p["device"] == d["tag"] for p in data["points"])}
    left_out = []
    for asset in data["assets"]:
        if asset.get("monitor") is False:
            left_out.append(asset["tag"])
            if asset["tag"] in monitored:
                warnings.append(f"asset {asset['tag']}: marked as not monitored, but it has points in the count")
        elif asset["tag"] not in monitored:
            warnings.append(f"asset {asset['tag']}: no points, so not in the IO count")
    nets = en.networks(data, spare)
    warnings = sc.group_warnings(warnings) + [f"{r['panel']}, {r['protocol']}: {c}" for r in nets for c in r["checks"] if r["protocol"] != "Not recorded"]
    assumed = sum(r[13] == "yes" for r in listed)
    end = len(listed) + 1

    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    put(ws, 1, 1, f"IO summary: {data['project'].get('name', 'Untitled')}", bold=True, wrap=False)
    about = [f"Site: {data['project']['site']}" if data["project"].get("site") else "", f"Survey date: {data['project'].get('survey_date', 'not recorded')}",
             "Made-up example data" if data["project"].get("example") else ""]
    put(ws, 2, 1, ". ".join(x for x in about if x), wrap=False)
    put(ws, 3, 1, f"{len(listed)} points: {len(listed) - assumed} surveyed, {assumed} assumed from standard practice. "
                  f"Open checks: {len(warnings)}.", wrap=False)
    put(ws, 4, 1, "COMM points are read over a network and use no IO channel.", wrap=False)
    put(ws, 5, 1, sc.control_text(data), wrap=False)
    row = count_block(ws, 7, "Points by panel", "H", list(counts), end)
    panel_row = {p: 9 + i for i, p in enumerate(counts)}
    row = count_block(ws, row + 2, "Points by system", "E", list(dict.fromkeys(r[4] for r in listed)), end)
    count_block(ws, row + 2, "Points by asset", "F", sorted({r[5] for r in listed}), end)
    page(ws)

    ws = wb.create_sheet("IO List")
    table(ws, 1, LIST_HEAD, listed, [20, 28, 15, 30, 13, 12, 15, 14, 9, 9, 11, 14, 14, 11])
    ws.freeze_panes, ws.auto_filter.ref = "B2", f"A1:N{end}"
    ws.print_title_rows = "1:1"
    page(ws)

    ws = wb.create_sheet("Modules")
    put(ws, 1, 1, "Spare allowance (%)", bold=True)
    put(ws, 1, 2, spare, fill=INPUT)
    put(ws, 2, 1, "Yellow cells can be changed. Channels per module must match the controller you choose.", wrap=False)
    rows, r = [], 4
    for panel, c in counts.items():
        for col, sig in zip("BCDE", sc.HARDWIRED):
            if not c[sig]:
                continue
            r += 1
            note = "Existing panel: check free channels first" if panels.get(panel, {}).get("status") == "existing" else ""
            if panel == "UNASSIGNED":
                note = "Choose a panel before ordering modules"
            rows.append([panel, sig, Formula(f"=Summary!{col}{panel_row[panel]}"), Formula(f"=C{r}*(1+$B$1/100)"),
                         channels[sig], Formula(f"=ROUNDUP(ROUND(D{r},6)/E{r},0)"), Formula(f"=F{r}*E{r}-C{r}"), note])
    table(ws, 4, ["Panel", "Signal", "Points used", "With spare", "Channels per module", "Modules needed",
                  "Free channels", "Note"], rows, [22, 10, 12, 12, 12, 12, 12, 42])
    for i in range(5, r + 1):
        ws.cell(i, 5).fill = INPUT
        ws.cell(i, 4).number_format = "0.0"
    page(ws)

    if nets:
        network_sheets(wb, data, nets, spare, listed)

    ws = wb.create_sheet("Checks")
    notes = [["Open", w] for w in warnings]
    for scope, (tags, n) in extra.items():
        notes.append([f"{scope.capitalize()} scope", f"{n} points not counted here: {sc.compress_tags(tags)}"])
    virtual = [d["tag"] for d in data["devices"] if sc.not_a_device(d)]
    if virtual:
        notes.append(["Not wired", f"Calculated, or covered by another meter: {sc.compress_tags(virtual)}"])
    if left_out:
        notes.append(["Out of scope", f"Marked as not monitored, so not counted: {sc.compress_tags(left_out)}"])
    assumed_by_action = {}
    for g in sc.group_gaps(data["gaps"]):
        m = re.fullmatch(r"(\d+) assumed points on (.*)", str(g.get("item", "")))
        if m:
            assumed_by_action.setdefault(g.get("action", ""), []).append(f"{m[2]}: {m[1]}")
        else:
            notes.append(["Survey gap", f"{g.get('item', '')}: {g.get('action', '')}"])
    notes += [["Assumed points", f"{action}. Applies to {'; '.join(items)}"] for action, items in assumed_by_action.items()]
    notes += [["Assumption", str(t)] for t in data["design"].get("assumptions") or []]
    table(ws, 1, ["Type", "Detail"], notes or [["None", "No open checks"]], [16, 100])
    page(ws)
    house_style.excel(wb, look)
    save(wb, a.output)

    if a.csv:
        path = pathlib.Path(a.csv)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            csv.writer(f).writerows([LIST_HEAD] + listed)

    for panel, c in counts.items():
        mods = {s: sc.modules_needed(c[s], spare, channels[s]) for s in sc.HARDWIRED}
        print(f"{panel}: " + ", ".join(f"{s} {c[s]}" for s in sc.SIGNALS) + f" | modules with {spare}% spare: "
              + ", ".join(f"{s} {n}" for s, n in mods.items() if n))
    print(f"Wrote {a.output}: {len(listed)} points ({assumed} assumed), {len(warnings)} open check(s)")


if __name__ == "__main__":
    main()
