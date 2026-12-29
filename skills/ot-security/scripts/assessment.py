#!/usr/bin/env python3
"""Security assessment of a site's control network, from the survey and from answers that people give. It contacts no device and tests no login.

Usage: python3 assessment.py questions survey.json security-answers.xlsx [--update OLD.xlsx] [--profile company-profile.json]
       python3 assessment.py report survey.json security-answers.xlsx security-assessment.docx [--pdf] [--profile company-profile.json]
"""
import argparse
import datetime as dt
import json
import pathlib
import re
import sys

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

import engineering as en
import house_style
import pdf_out
import survey_common as sc
import word_common as wc
from xlsx_common import INPUT, Formula, Workbook, page, put, save, table

LIST = json.loads((pathlib.Path(__file__).resolve().parent.parent / "references" / "questions.json").read_text(encoding="utf-8"))
HEAD, COLS = 4, ["No.", "Subject", "Question", "Why it matters", "From the survey", "Answer", "Evidence or reason", "Answered by", "Date", "Priority", "Action", "Owner", "Due", "Source"]
ENTRY = COLS[5:9] + COLS[11:13]
ANSWERS = ("Yes", "Partly", "No", "Not known", "N/A")
PLAIN = ("Modbus RTU", "Modbus ASCII", "Modbus TCP", "BACnet MS/TP", "BACnet/IP", "Modbus, type not stated", "BACnet, type not stated")
ORDER = {"high": 0, "medium": 1, "low": 2}
SECRET = r"\b(password|passwd|pwd|passcode|pin code|api key)\b\s*(?:is|:|=)\s*\S{3,}"


class Site:
    """What the survey says about the control network. A thing that it does not name is reported as not named, never as absent."""

    def __init__(self, data):
        self.data, self.project = data, data["project"]
        self.nets = [r for r in en.networks(data) if r["protocol"] != "Pulse"]
        assets = sc.index(data["assets"])
        self.devices = en.connected(data)
        self.safety = [d["tag"] for d in self.devices if sc.is_life_safety(d, assets.get(d.get("asset")))]
        self.plain = {r["protocol"]: r["devices"] for r in self.nets if r["protocol"] in PLAIN}
        self.radio = [t for r in self.nets if r["kind"] == "radio" for t in r["devices"]]
        self.nodes = [n for n in data["network_nodes"] if sc.in_base(n)]
        self.cloud = [n for n in self.nodes if n["kind"] in ("cloud", "application")]
        self.walls = [n for n in self.nodes if n["kind"] == "firewall"]
        self.commands = [p["tag"] for p in data["points"] if p["signal"] in ("AO", "DO")]
        self.scope = self.project.get("control_scope")
        said = self.project.get("network") or []
        self.ways = [str(x).lower() for x in (said if isinstance(said, list) else [said])]
        kit = [*data["panels"], *(d for d in self.devices if d["tag"] in {t for r in self.nets for t in r["devices"]})]
        self.nameless = [x["tag"] for x in kit if x.get("status") == "existing" and not (x.get("make") and x.get("model"))]

    def applies(self, key):
        """False only when the survey shows that the subject does not exist."""
        return {"plain": bool(self.plain), "wireless": bool(self.radio) or "wifi" in self.ways, "safety": bool(self.safety), "control": bool(self.commands) or self.scope in ("operator_approved", "automatic")}.get(key, True)

    def hint(self, no):
        """What the survey adds to one question."""
        tags = sc.short_tags
        return {
            "INV-01": f"No make or model recorded: {tags(self.nameless)}" if self.nameless else "",
            "INV-02": f"Network equipment in the survey: {tags([n['tag'] for n in self.nodes])}" if self.nodes else "The survey names no network equipment",
            "NET-01": f"Firewall in the survey: {tags([n['tag'] for n in self.walls])}" if self.walls else "The survey names no firewall. Ask site IT",
            "NET-04": "; ".join(f"{p}: {len(t)} device{'s' if len(t) > 1 else ''}" for p, t in self.plain.items()),
            "REM-03": "The survey names a cellular connection" if "cellular" in self.ways else "",
            "WIR-01": "; ".join(x for x in (tags(self.radio) if self.radio else "", "Wi-Fi is named" if "wifi" in self.ways else "") if x),
            "CLD-01": f"In the survey: {tags([n['tag'] for n in self.cloud])}" if self.cloud else "The survey names no platform yet",
            "CTL-01": "; ".join(x for x in (f"Commands: {tags(self.commands)}" if self.commands else "", f"Control scope: {self.scope}" if self.scope else "") if x),
            "SAF-01": f"Life-safety equipment that is read: {tags(self.safety)}" if self.safety else ""}.get(no, "")


def wanted(site):
    return [q for q in LIST["questions"] if site.applies(q["applies"])]


def write(site, path, look, old=None):
    wb = Workbook()
    ws = wb.active
    ws.title = "Read First"
    put(ws, 1, 1, f"Security questions: {site.project.get('name') or 'Untitled'}", bold=True, wrap=False)
    lines = [*(["Made-up example data."] if site.project.get("example") else []), "Go through the questions with site IT and the facility team. Nobody has to touch or test a device for this.",
             "Yes: it is in place. Write what you saw, or who said it, under Evidence. Without evidence, a name and a date it stays open.", "Partly or No: it becomes a weakness in the report.",
             "Not known, or an empty cell: it stays open. It never counts as in place.", "N/A: write the reason.", "Never write a password, key or network address in this file.",
             "The finished file shows the weak points of the site. Give it only to the people whom the client names.", "The priorities are a proposal from general practice. Change them when the site needs it."]
    for i, t in enumerate(lines, 3):
        put(ws, i, 1, t, wrap=False)
    ws.column_dimensions["A"].width = 130
    page(ws)
    ws = wb.create_sheet("Questions")
    put(ws, 1, 1, "Questions about the control network", bold=True, wrap=False)
    put(ws, 2, 1, "Fill the yellow cells. Dates as 2026-03-31.", wrap=False)
    before, rows, kept = {r["No."]: r for r in old or []}, [], 0
    for q in wanted(site):
        was = before.pop(q["id"], {})
        kept += bool(was.get("Answer"))
        rows.append([q["id"], q["subject"], q["question"], q["why"], site.hint(q["id"]), *(was.get(c) or "" for c in COLS[5:9]), was.get("Priority") or q["priority"], q["action"], was.get("Owner") or "", was.get("Due") or "", q["source"]])
    end = table(ws, HEAD, COLS, rows, [9, 18, 50, 34, 32, 12, 36, 18, 12, 10, 44, 18, 12, 28]) - 1
    for r in range(HEAD + 1, end + 1):
        for c in ENTRY:
            ws.cell(r, COLS.index(c) + 1).fill = INPUT
    for c, options in (("Answer", ANSWERS), ("Priority", tuple(ORDER))):
        v = DataValidation(type="list", formula1=f'"{",".join(options)}"', allow_blank=True)
        v.error, v.showErrorMessage = f"Choose {', '.join(options)}", True
        ws.add_data_validation(v)
        at = get_column_letter(COLS.index(c) + 1)
        v.add(f"{at}{HEAD + 1}:{at}{end}")
    ws.auto_filter.ref = f"A{HEAD}:{get_column_letter(len(COLS))}{end}"
    ws.freeze_panes, ws.print_title_rows = f"D{HEAD + 1}", f"{HEAD}:{HEAD}"
    page(ws)
    f = get_column_letter(COLS.index("Answer") + 1)
    count = [[a, Formula(f"=COUNTIF('Questions'!${f}${HEAD + 1}:${f}${end},\"{a}\")")] for a in ANSWERS]
    at = len(lines) + 5
    table(wb["Read First"], at, ["Answer", "Number"], [*count, ["No answer yet", Formula(f"={len(rows)}-SUM(B{at + 1}:B{at + 5})")]], [130, 12])
    house_style.excel(wb, look)
    save(wb, path)
    return len(rows), kept, [n for n, r in before.items() if r.get("Answer")]


def read(path):
    try:
        ws = load_workbook(path, data_only=True)["Questions"]
    except Exception as e:
        sys.exit(f"Cannot read {path}: {e}")
    grid = ws.iter_rows(values_only=True)
    head = next((r for r in grid if r and r[0] == "No."), ())
    lost = [c for c in COLS if c not in head]
    if lost:
        sys.exit(f"{path}: column missing: {', '.join(lost)}")
    out = []
    for r in grid:
        line = {c: (r[head.index(c)].strip() if isinstance(r[head.index(c)], str) else r[head.index(c)]) or None for c in COLS}
        if line["No."]:
            out.append(line)
    return out


def day(v):
    if isinstance(v, (dt.datetime, dt.date)):
        return v.date() if isinstance(v, dt.datetime) else v
    for f in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return dt.datetime.strptime(str(v or ""), f).date()
        except ValueError:
            pass
    return None


def judge(rows, site, today=None):
    """[(question, row, state, why)]. States: in place, weakness, open, not applicable. Only 'in place' is good news, and it needs proof."""
    today, known, out = today or dt.date.today(), {q["id"]: q for q in LIST["questions"]}, []
    have = {}
    for r in rows:
        if r["No."] not in known or r["No."] in have:
            sys.exit(f"Question {r['No.']} is {'there twice' if r['No.'] in have else 'not known'}. Make the workbook again with --update, which keeps the answers")
        have[r["No."]] = r
    for q in wanted(site):
        r = have.get(q["id"])
        if not r:
            out.append((q, dict.fromkeys(COLS), "open", "not in the workbook"))
            continue
        said, when, bad = str(r["Answer"] or "").lower(), day(r["Date"]), []
        if not r["Answered by"]:
            bad.append("no name")
        if not when:
            bad.append("no date")
        elif when > today:
            bad.append("the date is in the future")
        if said in ("yes", "n/a") and not r["Evidence or reason"]:
            bad.append("no evidence" if said == "yes" else "no reason")
        if not said:
            state, why = "open", "no answer"
        elif said == "not known":
            state, why = "open", "nobody could say"
        elif said in ("no", "partly"):
            state, why = "weakness", ", ".join(bad)
        elif said in ("yes", "n/a"):
            state, why = ("open", f"answered {r['Answer']}, but {', '.join(bad)}") if bad else ("in place" if said == "yes" else "not applicable", "")
        else:
            state, why = "open", f"answer '{r['Answer']}' is not on the list"
        out.append((q, r, state, why))
    return out


def level(q, r):
    return str(r["Priority"] or q["priority"]).lower() if str(r["Priority"] or q["priority"]).lower() in ORDER else q["priority"]


def document(site, judged, path, look):
    p, pr = wc.Page(look), site.project
    wc.intro(p, pr, "Security assessment of the control network")
    p.para("This document shows weak points of the site. Give it only to the people whom the client has named.", lead="Restricted.")
    of = lambda s: sorted((x for x in judged if x[2] == s), key=lambda x: ORDER[level(x[0], x[1])])
    weak, open_, good, na = of("weakness"), of("open"), of("in place"), of("not applicable")
    p.heading("Result")
    if len(open_) == len(judged):
        p.para(f"No question has a complete answer yet, so nothing can be said about the security of this site. {len(judged)} questions are open.")
    else:
        p.para(f"Of {len(judged)} questions, {len(weak)} show a weakness, {len(open_)} are open, {len(good)} are reported as in place" + (f" and {len(na)} do not apply" if na else "") + ". An open question is a possible weakness until somebody answers it.")
    urgent = [x for x in weak if level(x[0], x[1]) == "high"]
    if urgent:
        p.para("To act on first:")
        p.bullets([f"{r['Action'] or q['action']} ({q['id']})" for q, r, _, _ in urgent[:8]], style="List Number")
    p.para("This is a first look from answers and from the survey. Nobody tested the network, and this document does not say that the site is secure or follows any standard or law. A security specialist must confirm it before money is spent or protection is relied on.")

    p.heading("What the survey shows")
    if site.nets:
        rows = [[r["protocol"], r["panel"] if r["panel"] != "UNASSIGNED" else "Panel not chosen", len(r["devices"]), "No login or encryption in the common version" if r["protocol"] in PLAIN else "Depends on its settings"] for r in site.nets]
        p.table(["Protocol", "Panel or gateway", "Devices", "Protection of its own"], rows, [4, 4.5, 2, 6.5])
    else:
        p.para("The survey names no device that is read over a network.")
    if site.nodes:
        p.table(["Network equipment", "Kind", "Status", "Sends data to"], [[n.get("name") or n["tag"], n["kind"], n.get("status", "unknown"), ", ".join(n.get("links") or []) or "Not recorded"] for n in site.nodes], [6, 3, 3, 5])
    notes = [t for ok, t in (
        (not site.walls, "The survey names no firewall. That does not mean there is none."),
        (bool(site.plain) and bool(site.cloud), "Devices with unprotected protocols feed a platform outside the control network. The gateway between them is the place to protect."),
        ("cellular" in site.ways, "A cellular connection is named. It is a way into the site that does not pass the site's firewall."),
        (bool(site.commands), f"The survey holds {len(site.commands)} command signals, so an attack or a mistake could move equipment."),
        (bool(site.safety), f"Life-safety equipment is connected and must only be read: {sc.short_tags(site.safety)}."),
        (bool(site.nameless), f"Existing equipment without make or model, so nobody can look up known weaknesses: {sc.short_tags(site.nameless)}.")) if ok]
    p.bullets(notes)
    groups = [["Field devices and controllers", "Sensors, meters, panels", "Only the panels and gateways of the system"], *([["Life safety", sc.short_tags(site.safety), "Read only, through an interface agreed with the safety contractor"]] if site.safety else []),
              ["Gateways and servers on site", ", ".join(n.get("name") or n["tag"] for n in site.nodes if n["kind"] in ("gateway", "edge", "server")) or "To confirm", "Controllers inside, platform outside, started from the site"],
              ["Service access", "Laptops and remote access of suppliers", "Switched on for each job only"], ["Office, guest and other networks", "To confirm with site IT", "None, unless on the written list"]]
    p.heading("Proposed groups of equipment", 2)
    p.para("A starting point for the talk with site IT. Equipment with the same need for protection stands together, and each connection between groups is allowed one by one.")
    p.table(["Group", "Holds", "May talk to"], groups, [4.5, 6, 6.5])

    p.heading("Weaknesses and actions")
    if weak:
        p.table(["No.", "Priority", "What was found", "Why it matters", "Action", "Owner and date"],
                [[q["id"], level(q, r).capitalize(), f"{q['subject']}: {r['Answer'].lower()}. {r['Evidence or reason'] or 'No detail given'}" + (f" ({why})" if why else ""), q["why"], r["Action"] or q["action"], f"{r['Owner'] or 'To name'}, {shown(r['Due']) or 'no date'}"] for q, r, _, why in weak],
                [1.7, 1.7, 4.4, 3.1, 3.9, 2.2], size=8, mark=None)
    else:
        p.para("No answer names a weakness." + (" Many questions are still open." if open_ else ""))
    p.heading("Open questions")
    if open_:
        p.table(["No.", "Priority", "Question", "Why it is open"], [[q["id"], level(q, r).capitalize(), q["question"], why.capitalize()] for q, r, _, why in open_], [1.7, 1.8, 9.5, 4], size=8.5)
    else:
        p.para("None.")
    p.heading("Reported as in place")
    if good:
        p.para("These answers were given by the people named. They were not tested.")
        p.table(["No.", "Question", "Evidence", "Answered by"], [[q["id"], q["question"], r["Evidence or reason"], f"{r['Answered by']}, {shown(r['Date'])}"] for q, r, _, _ in good], [1.7, 6.5, 5.6, 3.2], size=8.5)
    else:
        p.para("Nothing yet.")
    if na:
        p.heading("Does not apply", 2)
        p.table(["No.", "Question", "Reason"], [[q["id"], q["question"], r["Evidence or reason"]] for q, r, _, _ in na], [1.7, 8.3, 7], size=8.5)
    p.heading("Sources and limits")
    p.para(f"{LIST['about']} The table says how far each source was read.")
    t = p.table(["Source", "Name", "How it was used"], [[s["id"], s["name"], s["note"]] for s in LIST["sources"]], [3.6, 6.4, 7], size=8.5)
    for i, s in enumerate(LIST["sources"], 1):
        p.link(t.rows[i].cells[1], s["link"])
    p.save(path)
    return {"weaknesses": len(weak), "open": len(open_), "in place": len(good), "not applicable": len(na)}


def shown(v):
    return day(v).isoformat() if day(v) else str(v or "")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="job", required=True)
    a = sub.add_parser("questions", help="make the workbook with the questions")
    a.add_argument("survey")
    a.add_argument("output")
    a.add_argument("--update", metavar="OLD", help="a filled workbook whose answers are carried over")
    b = sub.add_parser("report", help="make the Word report from the filled workbook")
    b.add_argument("survey")
    b.add_argument("answers")
    b.add_argument("output")
    b.add_argument("--pdf", action="store_true")
    for x in (a, b):
        x.add_argument("--profile")
    a = ap.parse_args()
    data = sc.load(a.survey)
    sc.report_checks(data)
    site = Site(data)
    look = house_style.load(a.survey, a.profile, data["project"], "security")
    if a.job == "questions":
        if pathlib.Path(a.output).exists():
            ap.error(f"{a.output} exists already and may hold answers. Choose a new name, or use --update {a.output} with a new name")
        n, kept, gone = write(site, a.output, look, read(a.update) if a.update else None)
        if gone:
            print(f"CHECK these answers no longer belong to the survey and were left out: {', '.join(gone)}")
        print(f"Wrote {a.output}: {n} questions, {kept} with an answer carried over")
        return
    judged = judge(read(a.answers), site)
    secret = [q["id"] for q, r, _, _ in judged if any(re.search(SECRET, str(v or ""), re.I) for k, v in r.items() if k in ENTRY)]
    if secret:
        sys.exit(f"The answers to {', '.join(secret)} seem to hold a password. Take it out of the workbook first, and have it changed")
    told = document(site, judged, a.output, look)
    for q, r, state, why in judged:
        if why and r["Answer"]:
            print(f"CHECK {q['id']}: {why}")
    print(f"Wrote {a.output}: " + ", ".join(f"{k} {v}" for k, v in told.items()))
    if a.pdf:
        pdf_out.beside(a.output)


if __name__ == "__main__":
    main()
