"""Make the files in examples/engineering again, from the made-up clinic. Every figure, name and answer in them is invented.

Usage: python3 tests/make_samples.py [folder]
"""
import copy
import csv
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

import docx
import openpyxl

ROOT = pathlib.Path(__file__).resolve().parent.parent
MADE_UP = "Made up for this example"
PERSON = "Example Tester"


def run(skill, script, *args, cwd=None):
    r = subprocess.run([sys.executable, str(ROOT / "skills" / skill / "scripts" / script), *map(str, args)], capture_output=True, text=True, cwd=cwd)
    if r.returncode:
        sys.exit(f"{skill}/{script} failed:\n{r.stdout}{r.stderr}")
    return r.stdout


def survey():
    """The clinic of examples/survey.json, with the figures that the engineering skills need."""
    s = copy.deepcopy(json.loads((ROOT / "examples" / "survey.json").read_text(encoding="utf-8")))
    s["design"].update(poll_seconds=60, buffer_hours=72, history_days=1095, operating_days=365, target_power_factor=0.98,
                       control_rules=[{"assets": ["P-01"], "action": "Start and stop", "rule": "On at 2.5 bar, off at 4 bar", "override": "Maintenance lead",
                                       "on_link_loss": "Pump stays under its local pressure switch"}])
    s["design"]["assumptions"] += [f"Operating days, target power factor, measurements, bills and registers: {MADE_UP.lower()}."]
    a = {x["tag"]: x for x in s["assets"]}
    a["P-01"]["engineering"] = {"flow_m3h": 12, "head_m": 38, "input_kw": 3.1, "hours_per_day": 2, "rated_flow_m3h": 14, "rated_head_m": 40, "motor_kw": 5.5,
                                "pump_efficiency_percent": 62, "motor_efficiency_percent": 88}
    a["WT-01"]["engineering"] = {"inside_length_m": 2.3, "inside_width_m": 2.3, "water_depth_m": 1.9, "low_level_m": 0.3, "volume_m3": 10, "daily_use_m3": 24}
    a["MDB-01"]["engineering"] = {"volts": 415, "amps": 140, "power_factor": 0.88}
    months = (("01", 31, 28400, 255600, 745), ("02", 28, 26100, 234900, 668), ("03", 31, 29300, 263700, 752))
    s["consumption"] = [row for m, last, kwh, cost, water in months for row in (
        {"id": f"E-{m}", "name": f"Electricity bill 2025-{m}", "medium": "electricity", "unit": "kWh", "from": f"2025-{m}-01", "to": f"2025-{m}-{last}", "quantity": kwh,
         "cost": cost, "source": MADE_UP},
        {"id": f"W-{m}", "name": f"Water bill 2025-{m}", "medium": "water", "unit": "m3", "from": f"2025-{m}-01", "to": f"2025-{m}-{last}", "quantity": water, "source": MADE_UP})]
    for d in s["devices"]:
        if d["tag"] == "EM-01":
            d["address"] = "1"
    for p in s["points"]:
        if p["tag"] in ("EM-01.KWH", "EM-01.KW"):  # the other registers stay open, as on a real job
            p.update(register={"EM-01.KWH": "40071", "EM-01.KW": "40013"}[p["tag"]], data_type="FLOAT32", scale=1, byte_order="high word first")
        if p["tag"] == "PT-01.P":
            p["alarm"] = {"low": 1.5, "high": 6, "delay_s": 30, "priority": "high"}
    proof = {0: [{"kind": "photo", "what": "Water on the plinth below the seal", "source": "Example photo 12", "date": "2026-01-15", "checked": True}],
             1: [{"kind": "seen", "what": "No meter on the closed panel door", "date": "2026-01-15"},
                 {"kind": "bill", "what": "Only one monthly figure for the whole clinic", "source": "Example electricity bills"}],
             2: [{"kind": "seen", "what": "Date label missing", "date": "2026-01-15"}]}  # the fourth finding stays without evidence
    for n, f in enumerate(s["findings"]):
        f["id"] = f"F-{n + 1:02}"
        if n in proof:
            f["evidence_items"] = proof[n]
    s["findings"][1]["leads_to"], s["findings"][2]["leads_to"] = ["EM-01"], ["DP-01"]
    s["risks"] = [{"id": "R-01", "risk": "The clinic changes its opening hours", "cause": "Said in the kick-off", "effect": "Less time for work", "likelihood": "low",
                   "impact": "medium", "response": "Ask each month", "owner": "Client"}]
    s["decisions"] = [
        {"id": "D-01", "question": "How is the main board metered?", "status": "decided", "chosen": "New Modbus meter", "reason": "The board has no port to read",
         "decided_by": "Client engineer", "date": "2026-01-20", "based_on": ["F-02"], "results_in": ["EM-01"],
         "criteria": [{"name": "Cable work", "weight": 2, "needed": "No new route through the laboratory"}, {"name": "Upkeep", "weight": 3}],
         "options": [{"name": "New Modbus meter", "description": "CT meter in the board", "gains": "All values", "limits": "Needs a shutdown", "evidence": "F-02",
                      "scores": {"Cable work": 4, "Upkeep": 5}, "values": {"Cable work": "8 m in the same room"},
                      "evidence_items": [{"kind": "document", "what": "Board has space for the meter", "source": "Example panel drawing"}]},
                     {"name": "Clamp logger", "description": "Battery logger", "gains": "No shutdown", "limits": "Batteries to change", "evidence": "Data sheet still to come",
                      "scores": {"Cable work": 5, "Upkeep": 2}}]},
        {"id": "D-02", "question": "Where does the platform run?", "status": "open", "criteria": [{"name": "Works without internet", "weight": 2}],
         "options": [{"name": "On site", "suggested_scores": {"Works without internet": 5}, "evidence": "Local server"},
                     {"name": "Cloud", "suggested_scores": {"Works without internet": 2}, "evidence": "Needs a link"}]}]
    return s


def sheet_rows(ws, first):
    """Header names and the data rows of a sheet whose header row starts with 'first'."""
    top = next(r[0].row for r in ws.iter_rows() if r[0].value == first)
    names = {c.value: c.column for c in ws[top] if c.value}
    return names, [r for r in range(top + 1, ws.max_row + 1) if ws.cell(r, 1).value]


def fill(ws, first, answers):
    names, rows = sheet_rows(ws, first)
    at = {ws.cell(r, 1).value: r for r in rows}
    for key, values in answers.items():
        for name, v in values.items():
            ws.cell(at[key], names[name]).value = v


def security(book):
    wb = openpyxl.load_workbook(book)
    who = {"Answered by": "Example site IT", "Date": "2026-02-02"}
    fill(wb["Questions"], "No.", {
        "GOV-01": {"Answer": "No", "Evidence or reason": "Nobody is named yet", "Owner": "Facility manager", "Due": "2026-03-31", **who},
        "GOV-02": {"Answer": "Partly", "Evidence or reason": "Agreed in words, not written down", "Owner": "Site IT", "Due": "2026-03-31", **who},
        "INV-01": {"Answer": "Yes", "Evidence or reason": "Equipment list of January 2026 shown", **who},
        "INV-02": {"Answer": "Not known", **who}})
    wb.save(book)


def test_results(book):
    wb = openpyxl.load_workbook(book)
    who = {"Tested by": PERSON, "Date": "2026-05-04"}
    fill(wb["FAT"], "Test no.", {
        "FAT-DDC-01-01": {"Result": "Pass", "Measured or seen": "Matches drawing revision B", **who},
        "FAT-DDC-01-02": {"Result": "Fail", "Remarks": "Two wires without a label", **who}})
    fill(wb["Signals"], "Test no.", {
        "SIG-EM-01.KW": {"Reference value": 88.4, "System value": 88.6, "Accepted difference": 1, "Result": "Pass", "Measured or seen": "Display and system read together", **who},
        "SIG-PT-01.P": {"Reference value": 3.8, "System value": 3.8, "Accepted difference": 0.1, "Result": "Pass", "Remarks": "Tester's name and date left out on purpose"}})
    wb.save(book)


def hours(log):
    wb = openpyxl.load_workbook(log)
    ws = wb["Planned"]
    plan = {"Site visit": 16, "Site survey report": 12, "IO summary": 8, "BOM and BOQ": 10}
    for r in range(2, ws.max_row + 1):
        name = ws.cell(r, 3).value
        if name in plan:
            for c, v in ((6, plan[name]), (7, "Estimate"), (8, MADE_UP), (9, "Yes")):
                ws.cell(r, c).value = v
    project = ws.cell(2, 1).value
    rec = [("Site visit", 15, "New work", None, None), ("Site survey report", 10, "New work", None, None), ("Site survey report", 4, "Rework", "R02", "Pipe size corrected"),
           ("IO summary", 6, "New work", None, None), ("BOM and BOQ", 9, "New work", None, None), ("BOM and BOQ", 3, "Waiting", None, "Waited for the CT size")]
    for n, (item, h, kind, rev, why) in enumerate(rec, 2):
        for c, v in enumerate((project, item, h, kind, rev, why, "2026-01"), 1):
            wb["Recorded"].cell(n, c).value = v
    wb.save(log)


def documents(out):
    """Two short documents that disagree about the pump, and what the document reader makes of them."""
    src = out / "document-reader" / "source"
    src.mkdir(parents=True)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Pumps"
    for r in (["Tag", "Name", "Make", "Flow (LPM)", "Motor (HP)"], ["P-01", "Booster pump 1", "Example Pumps", 233, 7.5], ["P-02", "Booster pump 2", "Example Pumps", 233, 7.5]):
        ws.append(r)
    wb.save(src / "pump-list.xlsx")
    d = docx.Document()
    d.add_heading("Site notes, Example Clinic (made up)", 1)
    d.add_paragraph("Booster pump P-01 stands in the plant room. Nameplate: make Sample Flow, motor 5.5 kW.")
    d.save(src / "site-notes.docx")
    work = pathlib.Path(tempfile.mkdtemp())
    run("document-reader", "read_documents.py", src, work)
    table = next((work / "tables").glob("*.csv"))
    values = work / "values.csv"
    run("document-reader", "add_table.py", table, values, "--kind", "asset", "--columns", "Tag=item", "Name=name", "Make=make", "Flow (LPM)=rated_flow_m3h:lpm", "Motor (HP)=motor_kw:hp",
        "--set", "type=pump", "system=water")
    with values.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    rows.append({"kind": "asset", "item": "P-01", "field": "make", "value": "Sample Flow", "file": "site-notes.docx", "place": "paragraph 2", "method": "text",
                 "quote": "make Sample Flow", "confidence": "high"})
    with values.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    said = run("document-reader", "documents_to_survey.py", values, work / "survey.json", "--name", "Example Clinic, from documents", "--register", work / "register.xlsx")
    if "CONFLICT" not in said:
        sys.exit("The two documents should disagree about the make of P-01:\n" + said)
    for name in ("survey.json", "register.xlsx"):
        shutil.copy(work / name, out / "document-reader" / name)
    shutil.rmtree(work)


def main():
    out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "examples" / "engineering").resolve()
    if out.exists() and not (out / "survey.json").exists():
        sys.exit(f"{out} is not a samples folder")
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    s = out / "survey.json"
    s.write_text(json.dumps(survey(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp = pathlib.Path(tempfile.mkdtemp())
    run("engineering-calculations", "calculate.py", s, out / "calculations.xlsx", "--json", tmp / "calc.json")
    run("io-summary", "io_summary.py", s, tmp / "io.xlsx")
    run("bom-preparation", "bom.py", s, tmp / "bom.xlsx")
    run("calculation-check", "check_calculations.py", s, out / "calculation-check.xlsx", "--calculations", out / "calculations.xlsx", "--io", tmp / "io.xlsx", "--bom", tmp / "bom.xlsx",
        "--json", tmp / "check.json")
    run("evidence-score", "evidence_score.py", s, out / "evidence-scores.xlsx", "--calculations", tmp / "calc.json", "--check", tmp / "check.json")
    run("engineering-design", "design_documents.py", s, out / "engineering-design", "--calculations", tmp / "calc.json")
    run("protocol-test", "make_test_kit.py", s, tmp / "kit")
    shutil.copy(tmp / "kit" / "connection-list.xlsx", out / "protocol-test-connection-list.xlsx")
    run("ot-security", "assessment.py", "questions", s, out / "security-answers.xlsx")
    security(out / "security-answers.xlsx")
    run("ot-security", "assessment.py", "report", s, out / "security-answers.xlsx", out / "security-assessment.docx")
    record = out / "testing-handover" / "test-record.xlsx"
    record.parent.mkdir()
    run("testing-handover", "test_record.py", s, record)
    test_results(record)
    run("testing-handover", "site_documents.py", s, record.parent, "--record", record, "--only", "installation-schedule", "test-procedures", "commissioning-report")
    run("engineering-hours", "hours_log.py", out / "hours-log.xlsx", "--survey", s, "--bom", tmp / "bom.xlsx")
    hours(out / "hours-log.xlsx")
    run("engineering-hours", "hours_report.py", out / "hours-log.xlsx", out / "hours-report.xlsx")
    documents(out)
    shutil.rmtree(tmp)
    print(f"Wrote {sum(f.is_file() for f in out.rglob('*'))} files in {out}")


if __name__ == "__main__":
    main()
