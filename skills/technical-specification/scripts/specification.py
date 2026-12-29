#!/usr/bin/env python3
"""Build a Word technical specification from survey.json and the BOM workbook that was made from it.

Usage: python3 specification.py survey.json specification.docx [--bom bom.xlsx] [--pdf] [--profile company-profile.json]

Quantities, sizes and required values are read from the full BOM workbook, so that both documents agree. Values that an
engineer typed into its Technical Data and Power sheets are used too. Without --bom, the bom-preparation skill beside this
one makes the workbook in a temporary folder. A value that nobody gave stays "To confirm".
"""
import argparse
import json
import pathlib
import re
import subprocess
import sys
import tempfile

import engineering as en
import house_style
import pdf_out
import survey_common as sc
import word_common as wc

OPEN = "To confirm"
FIELD, IO, SOFTWARE, SERVICE = "Field devices", "I/O modules", "Software", "Services"
STATE = {"Survey": "Counted in the survey", "Allowance": "Engineering allowance", "Confirm first": "To confirm before the order"}
BOM_SCRIPT = pathlib.Path(__file__).resolve().parents[2] / "bom-preparation" / "scripts" / "bom.py"
STANDARDS = pathlib.Path(__file__).resolve().parent.parent / "references" / "indian-standards.json"
LONG = 220  # characters in one cell


def rows_of(wb, name, needed):
    """The rows below the header that holds all the needed names, as {header: value}. The first blank row ends the table."""
    if name not in wb.sheetnames:
        return []
    it = wb[name].iter_rows(values_only=True)
    for head in it:
        names = [str(h or "").strip().lower() for h in head]
        if all(n in names for n in needed):
            out = []
            for r in it:
                if not any(v not in (None, "") for v in r):
                    break
                out.append(dict(zip(names, r)))
            return out
    return []


def read_bom(path):
    try:
        from openpyxl import load_workbook
    except ImportError:
        sys.exit("openpyxl is needed: pip install openpyxl")
    try:
        wb = load_workbook(path, data_only=True)
    except Exception as e:
        sys.exit(f"Cannot read {path}: {e}")
    lines = [r for r in rows_of(wb, "BOM", ("item", "category", "description", "qty", "status")) if r.get("item") and r.get("description")]
    if not lines or "quantity basis" not in lines[0]:
        sys.exit(f"{path}: this is not a full BOM workbook of the bom-preparation skill. Use the full BOM, not the client copy.")
    technical, item = {}, None
    for r in rows_of(wb, "Technical Data", ("item", "requirement", "value asked")):
        item = r["item"] or item
        technical.setdefault(item, []).append((r["requirement"], r["value asked"], r.get("taken from")))
    margin = next((r[1] for r in wb["Power"].iter_rows(max_row=3, values_only=True) if str(r[0]).startswith("Margin")), en.SUPPLY_MARGIN) if "Power" in wb.sheetnames else None
    return {"lines": lines, "technical": technical, "options": rows_of(wb, "Options", ("description",)),
            "controllers": rows_of(wb, "Controller Sizing", ("controller or panel",)), "existing": rows_of(wb, "Existing Equipment", ("tag", "device")),
            "holds": rows_of(wb, "Holds", ("hold", "what must be settled")), "power": rows_of(wb, "Power", ("load", "load of one, w")), "margin": margin}


def make_bom(survey, folder, profile):
    if not BOM_SCRIPT.exists():
        sys.exit("Name the BOM workbook with --bom. The bom-preparation skill, which makes it, is not installed beside this one.")
    out = pathlib.Path(folder) / "bom.xlsx"
    r = subprocess.run([sys.executable, str(BOM_SCRIPT), str(survey), str(out), *(["--profile", profile] if profile else [])], capture_output=True, text=True)
    if r.returncode:
        sys.exit("The BOM could not be made:\n" + (r.stderr or r.stdout).strip()[-1500:])
    return out


def qty(ln):
    n = ln.get("qty")
    return f"{n:g} {ln.get('unit') or ''}".strip() if sc.is_num(n) else "To be measured"


def cut(text):
    text = str(text or "")
    return text if len(text) <= LONG else text[:LONG].rsplit(" ", 1)[0] + " ... (full text in the BOM)"


def wanted(data):
    """The survey as the BOM counts it: base scope, without assets that the client does not want connected."""
    data = sc.without_options(data)
    refused = {a["tag"] for a in data["assets"] if a.get("monitor") is False}
    out = {d["tag"] for d in data["devices"] if d.get("asset") in refused}
    return {**data, "devices": [d for d in data["devices"] if d["tag"] not in out], "points": [p for p in data["points"] if p["device"] not in out]}


def tags_in(basis, tags):
    """The tags that a BOM line names, by themselves or inside a range such as 'AHU-1-SAT to AHU-4-SAT'."""
    number, found = r"(.*?)(\d+)([-.][A-Za-z][\w.-]*)?", set()
    parts = [x.strip() for x in str(basis or "").split(", ")]
    ends = [[re.fullmatch(number, y) for y in p.split(" to ")] for p in parts if p.count(" to ") == 1]
    for t in tags:
        m = re.fullmatch(number, t)
        if t in parts or m and any(a and b and (a[1], a[3]) == (b[1], b[3]) == (m[1], m[3]) and int(a[2]) <= int(m[2]) <= int(b[2]) for a, b in ends):
            found.add(t)
    return found


def compare(data, lines):
    """Differences between the survey and the BOM, so that an old workbook is noticed."""
    buy = {d["tag"] for d in data["devices"] if not sc.not_a_device(d) and (d.get("status") == "new" or d.get("status", "unknown") == "unknown" and d.get("action") == "integrate_or_replace")}
    field = [ln for ln in lines if ln["category"] == FIELD]
    out = []
    lost = buy - set().union(*(tags_in(ln.get("quantity basis"), buy) for ln in field))
    if lost:
        out.append(f"new devices of the survey that the BOM does not hold: {sc.short_tags(sorted(lost))}")
    total = sum(ln["qty"] for ln in field if sc.is_num(ln["qty"]))
    if not lost and total != len(buy):
        out.append(f"the BOM holds {total:g} field devices and the survey {len(buy)}")
    return out


def standards(data, lines, path=None):
    """Rows from the shared list for the systems of this design. Only current editions, and "not verified" where the official source was not opened."""
    path = path or STANDARDS
    if not path.exists():
        return []
    systems = {d.get("system") for d in data["devices"]}
    wanted_ = {s for s in ("electrical", "water", "hvac", "air_quality") if s in systems} | {"automation"} | ({"energy"} if "electrical" in systems else set())
    if any(re.search(r"fire stopping", str(ln["description"]), re.I) for ln in lines):
        wanted_.add("fire")
    out = []
    for e in json.loads(path.read_text(encoding="utf-8"))["entries"]:
        if e.get("status") == "current" and "spec" in (e.get("documents") or []) and wanted_ & set(e.get("domains") or []):
            seen = f"Source checked {e['checked_on']}" if e.get("verified") and e.get("checked_on") else "Not verified"
            title = str(e.get("title") or "")
            number = str(e.get("number") or e.get("id"))
            out.append([number, "; ".join(x for x in (title if title != number else "", e.get("used_for")) if x), e.get("edition") or OPEN, e.get("note") or "-", seen, e.get("link") or ""])
    return out


def kind_of_supply(ln, devices, old):
    """Proposed, replacement or not decided, for one BOM line."""
    named = tags_in(ln.get("quantity basis"), [d["tag"] for d in devices])
    mine = [d for d in devices if d["tag"] in named]
    swaps = [f"{d['replaces']} by {d['tag']}" for d in mine if d.get("replaces") and d["replaces"] in old]
    either = [d["tag"] for d in mine if d.get("action") == "integrate_or_replace"]
    out = []
    if either:
        out.append(f"Integrate the existing device or replace it, not decided: {sc.short_tags(either)}")
    if swaps:
        out.append(f"Replacement: {'; '.join(swaps[:6])}" + (f" and {len(swaps) - 6} more" if len(swaps) > 6 else ""))
    if len(mine) > len(either) + len(swaps) or not mine:
        out.append("Proposed")
    return ". ".join(out)


def network_rows(data, spare):
    out = []
    for r in en.networks(data, spare):
        size = ""
        if r["trunks"]:
            size = f"{len(r['devices'])} x {1 + spare / 100:g} / {en.TRUNK_DEVICES}, rounded up = {r['trunks']} trunk{'s' if r['trunks'] > 1 else ''}"
        length = f"{r['length_m']:g} m recorded" if r["length_m"] else ""
        if r["length_missing"]:
            length = ", ".join(x for x in (length, f"{len(r['length_missing'])} length(s) not measured") if x)
        where = "No panel chosen" if r["panel"] == "UNASSIGNED" else r["panel"]
        out.append([where + (f", through {r['read_through']}" if r["read_through"] else ""), OPEN if r["protocol"] == "Not recorded" else r["protocol"],
                    f"{len(r['devices'])}: {sc.short_tags(r['devices'])}", size or "Not a serial bus", length or "Does not apply", ". ".join(r["checks"]) or "None found"])
    return out


def build(data, bom, look, output):
    pr, devices, old = data["project"], data["devices"], sc.replaced(data)
    base, spare = wanted(data), sc.spare_percent(data)
    lines = bom["lines"]
    page = wc.Page(look)
    wc.intro(page, pr, f"Technical specification for {pr.get('site') or pr.get('name') or 'the site'}")
    opens = sum(1 for v in bom["technical"].values() for x in v if x[1] in (None, "", OPEN))
    asked = sum(len(v) for v in bom["technical"].values())

    page.heading("1. Purpose and state")
    page.para("This document says what each device, controller, network and cable of the project must do. Quantities and sizes come from the site survey and the bill of materials.")
    if asked:
        page.para(f"{asked - opens} of {asked} required values are recorded. {opens} are still to confirm, marked in yellow.", lead="State.")
    page.para("Not for ordering until the yellow values and the open points in the last section are settled and a qualified engineer has checked the document.", lead="Use.")
    page.table(["Word", "Meaning"], [
        ["Existing", "Already on site. Not supplied under this specification"], ["Proposed", "New, to be supplied"],
        ["Replacement", "New, takes the place of the named existing device"], ["Optional or conditional", "Priced apart. Not part of the quantities in sections 3 to 7"],
        [STATE["Survey"], "The quantity was counted or measured on site"], [STATE["Allowance"], "The quantity follows a counting rule, not a count on site"],
        [STATE["Confirm first"], "A size, a length or a decision is missing"]], [5, 12])

    page.heading("2. General requirements")
    page.para("These are usual requirements for this kind of work. The engineer confirms them for this project.")
    general = ["Offer a datasheet for each device, and state every deviation from the values below.",
               "No make is named here. The offered make and model must meet the required values.",
               "Give the register, object or topic list of every device that is read over a network.",
               "Label each device, panel and both ends of each cable with the tag used in this document.",
               "Local controls and safety systems keep authority. Life-safety equipment is only read, never commanded.",
               "A qualified person carries out electrical work, and isolates and proves dead before connecting."]
    page.bullets(general)
    page.para(sc.control_text(base), lead="Use of the system.")
    if pr.get("access_limits"):
        page.para("Site limits:")
        page.bullets(pr["access_limits"])

    page.heading("3. Field devices")
    field = [ln for ln in lines if ln["category"] == FIELD]
    if not field:
        page.para("The survey names no new field devices.")
    for ln in field:
        page.heading(f"{ln['item']} {ln['description']}", 2)
        first = len(page.doc.paragraphs)
        page.para(f"{qty(ln).rstrip('.')}. {kind_of_supply(ln, base['devices'], old)}. {STATE.get(ln['status'], ln['status'])}.", lead="Quantity:")
        page.para(cut(ln.get("quantity basis")), lead="Tags:")
        if ln.get("specification"):
            page.para(ln["specification"], lead="From the survey:")
        rows = [[a, b or OPEN, c if b not in (None, "", OPEN) else "Not recorded"] for a, b, c in bom["technical"].get(ln["item"], [])]
        # A value that someone typed into the BOM after the survey must not look like a survey value
        rows = [[a, b, "Filled in the BOM after the survey" if c == "Not recorded" and b != OPEN else c] for a, b, c in rows]
        if rows:
            for p in page.doc.paragraphs[first:]:
                p.paragraph_format.keep_with_next = True
            page.table(["Requirement", "Required value", "Taken from"], rows, [5, 8, 4], mark=OPEN)

    page.heading("4. Controllers, gateways and I/O modules")
    if bom["controllers"]:
        page.para(f"Points are multiplied by {1 + spare / 100:g}, which leaves {spare:g}% spare, and rounded up for each signal type.")
        page.table(["Panel", "Wired points with spare", "Network devices and points with spare", "RS-485 ports", "Protocols it must read", "Controller"],
                   [["No panel chosen" if r["controller or panel"] == "UNASSIGNED" else r["controller or panel"], r.get("wired points x spare, rounded up"),
                     f"Devices: {r['network devices that it reads directly'] or 0}. Points: {r['network points with spare'] or 0}", r.get("rs-485 ports") or "0", r.get("protocols, and whether the panel lists them"),
                     r.get("chosen controller") or OPEN] for r in bom["controllers"]], [2.4, 4.2, 3.1, 1.6, 3.5, 2.2], mark=OPEN)
        page.para("'Not listed' or 'to confirm' means that nobody has yet shown that the panel can read this protocol.")
    modules = [ln for ln in lines if ln["category"] == IO]
    if modules:
        page.table(["Item", "Module", "Quantity", "How it was counted", "State"],
                   [[m["item"], " ".join(str(x) for x in (m["description"], m.get("specification")) if x), qty(m), cut(m.get("quantity basis")), STATE.get(m["status"], m["status"])] for m in modules], [1.6, 4.4, 2, 5.6, 3.4])
    if not bom["controllers"] and not modules:
        page.para("The survey lists no signals and no panel yet, so no controller can be sized.")

    page.heading("5. Communication")
    rows = network_rows(base, spare)
    if rows:
        page.para(f"One RS-485 trunk carries at most {en.TRUNK_DEVICES} devices beside its controller, without a repeater.")
        page.table(["Panel", "Protocol", "Devices", "Trunks", "Cable", "Check"], rows, [2.4, 2.5, 4, 3, 2.4, 2.7], mark=OPEN)
        found = en.device_addresses(base)
        missing = [t for t, (a, _) in found.items() if not a]
        if missing:
            page.para(f"{len(missing)} network device{' has' if len(missing) == 1 else 's have'} no address yet. The IO summary holds the address list.")
    else:
        page.para("The survey records no device that is read over a network.")
    nodes = [n for n in data["network_nodes"] if n.get("tag") or n.get("name")]
    if nodes:
        page.table(["Network item", "Kind", "State", "Specification", "Protocol"],
                   [[n.get("name") or n["tag"], n.get("kind"), ("Optional" if n.get("scope") == "optional" else "Conditional" if n.get("scope") == "conditional" else
                                                               {"new": "Proposed", "existing": "Existing"}.get(n.get("status"), OPEN)), n.get("spec") or OPEN, n.get("protocol") or OPEN] for n in nodes], [4, 2.4, 2.4, 5.2, 3], mark=OPEN)

    if bom["power"]:
        page.heading("6. Power")
        page.para(f"Supply needed = sum of all loads x {1 + bom['margin'] / 100:g}. The {bom['margin']:g}% on top is an assumption. The result is final only when no load is missing.")
        panels = {}
        for r in bom["power"]:
            panels.setdefault(r["panel"], []).append(r)
        rows = []
        for p, rs in panels.items():
            known = sum((r["qty"] or 0) * r["load of one, w"] for r in rs if sc.is_num(r["load of one, w"]))
            lacking = [str(r["load"]) for r in rs if not sc.is_num(r["load of one, w"])]
            rows.append(["No panel chosen" if p == "UNASSIGNED" else p, f"{known:g} W", "; ".join(lacking) or "None",
                         OPEN if lacking else f"{known * (1 + bom['margin'] / 100):.1f} W, then the next standard size"])
        page.table(["Panel", "Known load at 24 V DC", "Loads still missing", "Supply needed"], rows, [2.8, 3, 7.2, 4], mark=OPEN)
    else:
        page.heading("6. Power")
        page.para("The survey records no device that takes 24 V DC from a panel.")

    page.heading("7. Cables, panels, accessories, software and services")
    rest = [ln for ln in lines if ln["category"] not in (FIELD, IO)]
    for category in dict.fromkeys(ln["category"] for ln in rest):
        page.heading(category, 2)
        page.table(["Item", "Description and specification", "Quantity", "How it was counted", "State"],
                   [[ln["item"], ln["description"] + (f". {ln['specification']}" if ln.get("specification") else ""), qty(ln), cut(ln.get("quantity basis")), STATE.get(ln["status"], ln["status"])]
                    for ln in rest if ln["category"] == category], [1.6, 5.6, 2, 4.6, 3.2])
    if any((d.get("cable") or {}).get("length_m") for d in base["devices"]):
        page.para("The cable schedule in the BOM workbook lists each run.")

    n = 8
    if bom["existing"]:
        page.heading(f"{n}. Existing equipment that stays")
        page.para("Not supplied. The last column must be settled on site before the device can be read.")
        page.table(["Tag", "Device and location", "Make and model", "Output", "Read by", "Confirm on site"],
                   [[r["tag"], ", ".join(str(x) for x in (r["device"], r.get("location")) if x), r.get("make and model"), r.get("output"), r.get("panel or bridge"), r.get("confirm before integration")] for r in bom["existing"]],
                   [2, 3.8, 2.4, 3, 2, 3.8])
        n += 1
    extra = [d for d in data["devices"] if not sc.in_base(d) and not sc.not_a_device(d)]
    if extra:
        page.heading(f"{n}. Optional and conditional items")
        page.para("Priced apart, and not in the quantities above.")
        groups = {}
        for d in extra:
            groups.setdefault((d["scope"].capitalize(), d.get("description") or d["tag"], d.get("spec") or OPEN), []).append(d["tag"])
        page.table(["Scope", "Item", "Specification", "Quantity", "Tags"], [[*k, len(v), sc.short_tags(v)] for k, v in groups.items()], [2.4, 4.4, 5.2, 1.8, 3.2], mark=OPEN)
        n += 1

    page.heading(f"{n}. Standards")
    page.para("This document makes no claim that the design or a product meets a standard. Before the order, the engineer agrees the standards and their current editions with the client and the local authority, "
              "and the supplier gives a certificate for each claim.")
    listed = standards(base, lines)
    if listed:
        page.para("If the site is in India, the design and the offers are to be checked against these. A qualified person confirms the edition, the amendments and what the state, the local body and the client have adopted. "
                  "'Not verified' means that the official source was not opened.")
        t = page.table(["Number", "Title and use", "Edition", "Note", "State"], [r[:5] for r in listed], [3.2, 5, 2, 4.6, 2.2], size=8, mark="Not verified")
        for row, r in zip(t.rows[1:], listed):
            if str(r[5]).startswith("https://"):
                page.link(row.cells[0], r[5])  # the number leads to the source
    n += 1

    page.heading(f"{n}. Tests and documents")
    tests = [["Before delivery", "Datasheets, and calibration or test certificates where the engineer asks for them"], ["Installation", "Position, tag and photo of each device. Each cable tested before it is connected"]]
    signals = {p["signal"] for p in base["points"]}
    if signals & {"AI", "DI"}:
        tests.append(["Wired signals", "Each value compared with a reading on site at the same time"])
    if "COMM" in signals:
        tests.append(["Network values", "Each register compared with the display of the device. Lost connections counted over an agreed period"])
    if signals & {"AO", "DO"}:
        tests.append(["Commands", "Each command approved by the client, and tested with the operator present. The local control must win"])
    tests.append(["Handover", "As-built drawings, point list with addresses, settings backup, manuals and certificates"])
    page.table(["Stage", "Evidence"], tests, [4, 13])
    page.para("The agreed period, the allowed difference and who signs are to be confirmed.")
    n += 1

    page.heading(f"{n}. Open points")
    held = [[h["hold"], cut(h.get("items")), h["what must be settled"]] for h in bom["holds"]]
    if held:
        page.para("Do not order these items before the point is settled. The numbers are those of the BOM.")
        page.table(["Hold", "Items", "What must be settled"], held, [1.6, 6, 9.4])
    gaps = sc.group_gaps(data["gaps"])
    if gaps:
        page.para("Missing in the survey:")
        page.table(["Subject", "What to do", "Owner"], [[g.get("item"), g.get("action") or OPEN, g.get("owner") or "To be named"] for g in gaps], [6, 7.6, 3.4])
    if not held and not gaps:
        page.para("None recorded.")
    if data["design"].get("assumptions"):
        page.heading("Assumptions", 2)
        page.bullets(data["design"]["assumptions"])
    page.save(output)
    return field, asked, opens, held


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("survey")
    ap.add_argument("output")
    ap.add_argument("--bom", help="full BOM workbook made from this survey")
    ap.add_argument("--pdf", action="store_true", help="also save a PDF beside the document. Needs LibreOffice")
    ap.add_argument("--profile", help="company settings; company-profile.json beside the survey is used if it exists")
    a = ap.parse_args()
    if not a.output.lower().endswith(".docx"):
        ap.error("the output must end in .docx")
    data = sc.load(a.survey)
    sc.report_checks(data)
    look = house_style.load(a.survey, a.profile, data["project"], "specification")
    with tempfile.TemporaryDirectory() as tmp:
        bom = read_bom(a.bom or make_bom(a.survey, tmp, a.profile))
    for text in compare(wanted(data), bom["lines"]):
        print(f"WARNING {text}. Make the BOM again from this survey, so that both documents agree", file=sys.stderr)
    field, asked, opens, held = build(data, bom, look, a.output)
    print(f"Wrote {a.output}: {len(bom['lines'])} BOM items, {len(field)} kinds of field device, {opens} of {asked} required values to confirm, {len(held)} holds")
    if a.pdf:
        pdf_out.beside(a.output)


if __name__ == "__main__":
    main()
