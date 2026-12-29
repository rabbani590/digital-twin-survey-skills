"""Run: python3 -m unittest discover -s tests   (from the skill folder). All projects and hours are invented."""
import datetime
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

import openpyxl

SKILL = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "scripts"))
import hours_common as hc  # noqa: E402
import hours_report as hr  # noqa: E402

SURVEY = {"project": {"name": "Invented Works", "example": True}, "assets": [{"tag": "P-1", "name": "Pump"}, {"tag": "P-2", "name": "Pump"}],
          "panels": [{"tag": "GW-1", "name": "Gateway", "status": "new"}],
          "devices": [{"tag": "PT-1", "description": "Pressure transmitter", "system": "water", "status": "new"}, {"tag": "EM-1", "description": "Meter", "system": "electrical", "status": "existing"}],
          "points": [{"tag": "PT-1.P", "device": "PT-1", "signal": "AI"}, {"tag": "EM-1.E", "device": "EM-1", "signal": "COMM"}]}
PLAN = {"tasks": [{"id": "design", "phase": "Design", "name": "Finish the documents", "who": "Engineer", "days": 5}, {"id": "approval", "phase": "Design", "name": "Approve", "who": "Client"},
                  {"id": "training", "phase": "Hand over", "name": "Train the users", "who": "Engineer", "days": 3}, {"id": "install-x", "phase": "Install", "name": "Install in Hall", "who": "Installer"}]}
PLANNED = [["A", "Document", "IO summary", "signal", 100, 20, "Own estimate", "", "Yes"], ["A", "Document", "BOM and BOQ", "new device or panel", 10, 8, "Own estimate", "", "No"],
           ["A", "Task", "Site visit", "equipment item", 5, None, None, "", "Yes"], ["B", "Document", "IO summary", "signal", 50, 10, "Quotation", "", "Yes"],
           ["B", "Task", "Train the users", "task", 1, 4, "Own estimate", "", "Yes"]]
DONE = [["A", "IO list", 16, "New work", None, None, "2026-04"], ["A", "IO summary", 8, "Rework", "R02", "Client change", "2026-05"], ["A", "IO summary", 5, "Waiting", None, None, "2026-05"],
        ["A", "BOM and BOQ", 2, "New work", None, None, "2026-05"], ["B", "IO summary", 9, "New work", None, None, "2026-06"], ["A", "Site visit", 6, "New work", None, None, "2026-04"]]
OLD = [["Old 1", "IO summary", "signal", 100, 40, "Recorded", "Job folder"], ["Old 2", "IO summary", "signal", 100, 90, "Estimate", "From memory"]]


class Hours(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = pathlib.Path(t.name)
        self.log = self.dir / "log.xlsx"

    def run_(self, script, *args, ok=True):
        r = subprocess.run([sys.executable, str(SKILL / "scripts" / script), *map(str, args)], capture_output=True, text=True, cwd=self.dir)
        self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        return r.stdout + r.stderr

    def write(self, planned=PLANNED, recorded=DONE, baseline=OLD):
        wb = hc.new_log()
        for name, rows in (("Planned", planned), ("Recorded", recorded), ("Baseline", baseline)):
            for r in rows:
                wb[name].append(r)
        wb.save(self.log)

    def rows(self, name, path=None):
        return [list(r) for r in openpyxl.load_workbook(path or self.log, data_only=True)[name].iter_rows(min_row=2, values_only=True) if any(r)]

    def test_log_from_a_survey_has_no_hours(self):
        (self.dir / "s.json").write_text(json.dumps(SURVEY))
        (self.dir / "p.json").write_text(json.dumps(PLAN))
        self.run_("hours_log.py", self.log, "--survey", "s.json", "--plan", "p.json")
        rows = {r[2]: r for r in self.rows("Planned")}
        self.assertEqual([rows[n][4] for n in ("Site visit", "IO summary", "BOM and BOQ", "System architecture")], [2, 2, 2, 2])
        self.assertIn("Install in Hall", rows)
        self.assertFalse({"Finish the documents", "Approve"} & set(rows))
        self.assertTrue(all(r[5] is None and r[6] is None for r in rows.values()))  # days in the plan are not hours

    def test_second_run_keeps_the_entries(self):
        (self.dir / "s.json").write_text(json.dumps(SURVEY))
        self.run_("hours_log.py", self.log, "--survey", "s.json")
        wb = openpyxl.load_workbook(self.log)
        row = next(r for r in wb["Planned"].iter_rows(min_row=2) if r[2].value == "IO summary")
        row[5].value, row[6].value, row[8].value = 7, "Own estimate", "Yes"
        wb.save(self.log)
        more = json.loads(json.dumps(SURVEY))
        more["points"].append({"tag": "PT-1.Q", "device": "PT-1", "signal": "AI"})
        (self.dir / "s.json").write_text(json.dumps(more))
        said = self.run_("hours_log.py", self.log, "--survey", "s.json")
        self.assertIn("quantity changed from 2 to 3", said)
        rows = [r for r in self.rows("Planned") if r[2] == "IO summary"]
        self.assertEqual([(r[4], r[5], r[8]) for r in rows], [(3, 7, "Yes")])

    def test_site_work_from_the_bom(self):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Man-hours"
        for r in ([], [], [], ["Work group", "Points", "a", "b", "c", "d", "Hours per point", "Total hours"], ["Meter X", 4, 1, 0.5, None, None, None, None], ["Sensor Y", 2]):
            ws.append(r or [None, "-"])
        ws.cell(8, 1, "Coordination (%)")
        ws.cell(8, 8, 10)
        wb.save(self.dir / "b.xlsx")
        (self.dir / "s.json").write_text(json.dumps(SURVEY))
        (self.dir / "p.json").write_text(json.dumps(PLAN))
        self.run_("hours_log.py", self.log, "--survey", "s.json", "--plan", "p.json", "--bom", "b.xlsx")
        rows = {r[2]: r for r in self.rows("Planned")}
        self.assertEqual((rows["Meter X"][5], rows["Meter X"][6], rows["Sensor Y"][5]), (6, "BOM man-hours", None))
        self.assertAlmostEqual(rows["Coordination of the site work"][5], 0.6)
        self.assertNotIn("Install in Hall", rows)
        self.assertIn("Train the users", rows)

    def test_figures(self):
        self.write()
        m = hr.model([self.log])
        rows = {(x["project"], x["item"]): x for x in m["rows"]}
        self.assertEqual(rows["A", "IO summary"]["work"], 24)  # waiting is apart, "IO list" is the IO summary
        self.assertIsNone(rows["B", "Train the users"]["work"])
        notes = "\n".join(m["notes"])
        for text in ("B: Train the users is finished, but no working hours", "A: Site visit is finished and has no plan", "it is an estimate"):
            self.assertIn(text, notes)
        self.assertEqual([b["project"] for b in m["baseline"]], ["Old 1"])

    @unittest.skipUnless(shutil.which("soffice") or shutil.which("libreoffice"), "needs LibreOffice for the formula results")
    def test_workbook_formulas(self):
        self.write()
        said = self.run_("hours_report.py", self.log, "r.xlsx")
        self.assertIn("planned 30 h, recorded 33 h (+3 h, +10%)", said)
        wb = openpyxl.load_workbook(self.dir / "r.xlsx", data_only=True)
        for ws in wb:
            for r in ws.iter_rows(values_only=True):
                self.assertFalse([v for v in r if isinstance(v, str) and v.startswith(("#", "Err:"))], ws.title)
        facts = {r[0]: r[1] for r in wb["Summary"].iter_rows(min_row=4, max_row=15, values_only=True)}
        self.assertEqual([facts[k] for k in ("Projects", "Work hours recorded", "Rework hours", "Waiting hours", "Lines without recorded hours", "Finished lines compared with their plan", "Over (+) or under (-) plan, hours")],
                         [2, 41, 8, 5, 1, 2, 3])
        a = next(r for r in wb["Projects"].iter_rows(min_row=5, values_only=True) if r[1] == "A")
        self.assertEqual((a[5], a[6], a[10], a[11], a[12], a[13]), (28, 32, 1, 20, 24, 4))
        self.assertAlmostEqual(a[8], 0.25)
        io = next(r for r in wb["Documents and tasks"].iter_rows(min_row=5, values_only=True) if r[2] == "IO summary")
        self.assertEqual(io[4:7], (2, 150, 33))
        self.assertAlmostEqual(io[7], 0.22)
        self.assertAlmostEqual(io[8], 0.18)
        self.assertAlmostEqual(io[9], 0.24)
        base = {r[1]: r for r in wb["Against baseline"].iter_rows(min_row=5, values_only=True)}
        self.assertAlmostEqual(base["IO summary"][11], -0.45)
        self.assertEqual(base["IO summary"][12], "45% fewer hours per unit. Few projects, so take it with care")
        self.assertEqual(base["Site visit"][12], "No recorded baseline")
        status = {(r[1], r[3]): r[17] for r in wb["Lines"].iter_rows(min_row=5, values_only=True)}
        self.assertEqual([status[k] for k in (("A", "IO summary"), ("A", "BOM and BOQ"), ("B", "IO summary"), ("B", "Train the users"), ("A", "Site visit"))],
                         ["Over plan", "Not finished", "Under plan", "No hours recorded", "No plan"])

    @unittest.skipUnless(shutil.which("soffice") or shutil.which("libreoffice"), "needs LibreOffice for the formula results")
    def test_empty_and_odd_names(self):
        self.write([["=1+1", "Task", ">5*", "task", 1, 3, "Own estimate", "", "Yes"], ["=1+1", "Task", "Other", "task", 1, 3, "Own estimate", "", "Yes"]], [["=1+1", ">5*", 2, None, None, None, None]], [])
        wb = openpyxl.load_workbook(self.log)  # project names that look like a formula must be text
        for ws in (wb["Planned"], wb["Recorded"]):
            for r in ws.iter_rows(min_row=2, max_col=1):
                if r[0].value:
                    r[0].data_type = "s"
        wb.save(self.log)
        self.assertIn("No time saved can be stated", self.run_("hours_report.py", self.log, "r.xlsx"))
        out = openpyxl.load_workbook(self.dir / "r.xlsx", data_only=True)
        self.assertEqual([(r[1], r[12], r[17]) for r in out["Lines"].iter_rows(min_row=5, values_only=True)], [("=1+1", 2, "Under plan"), ("=1+1", None, "No hours recorded")])
        self.assertEqual(out["Projects"]["I5"].value, "Type missing")
        self.run_("hours_log.py", "empty.xlsx", "--blank")
        self.run_("hours_report.py", "empty.xlsx", "e.xlsx")

    def test_no_baseline_from_the_same_project_or_unit(self):
        self.write(baseline=[["A", "IO summary", "signal", 100, 40, "Recorded", "x"], ["Old", "IO summary", "document", 1, 40, "Recorded", "x"], ["Old", "BOM", "new device or panel", 5, 4, "Recorded", ""]])
        m = hr.model([self.log])
        self.assertEqual(len(m["baseline"]), 1)
        self.assertFalse([1 for _, _, old, done in hr.compare(m) if old and done])
        self.assertIn("No time saved can be stated", self.run_("hours_report.py", self.log, "r.xlsx"))

    def test_bad_rows_are_named_and_not_counted(self):
        self.write(recorded=[["A", "IO summary", "1,500", "New work"], ["A", "IO summary", -2, "New work"], ["", "IO summary", 2], ["A", "IO summry", 3, "Fun"], ["A", "IO summary", 4, "New work"], ["A", "IO summary", 4, "New work"]])
        m = hr.model([self.log])
        self.assertEqual(sum(r["hours"] for r in m["recorded"]), 11)
        notes = "\n".join(m["notes"])
        for text in ("'1,500' under Hours", "'-2' under Hours", "Recorded row 4: not counted", "'Fun' under Type", "Is it 'IO summary'?", "Is it recorded twice?"):
            self.assertIn(text, notes)

    def test_import_adds_up_and_leaves_names_out(self):
        (self.dir / "t.csv").write_text("Date,Employee,Project Name,Task,Hours,Comment\n2026-04-01,Sample Person,A,IO list,4,x\n2026-04-02,Other Person,A,IO summary,1:30,x\n2026-05-02,Other Person,a,BOM,2,x\n"
                                        "03/04/2026,Other Person,A,BOM,2,x\n,,,Total,9.5,\n")
        self.write(recorded=[])
        said = self.run_("hours_log.py", self.log, "--import", "t.csv")
        self.assertIn("Employee", said)
        self.assertIn("row 5: not imported, the month", said)
        self.assertEqual([(r[0], r[1], r[2], r[6]) for r in self.rows("Recorded")], [("A", "IO summary", 5.5, "2026-04"), ("a", "BOM and BOQ", 2, "2026-05")])
        self.assertNotIn("Person", json.dumps([[str(c) for c in r] for s in hc.SHEETS for r in self.rows(s)]))
        self.assertIn("nothing was imported", self.run_("hours_log.py", self.log, "--import", "t.csv", ok=False))
        self.assertEqual(len(self.rows("Recorded")), 2)

    def test_import_with_named_columns(self):
        (self.dir / "t.csv").write_text("Code;Qty;Name\nIO summary;2,5;Sample Person\n")
        self.assertIn("--columns", self.run_("hours_log.py", self.log, "--import", "t.csv", "--project", "A", ok=False))
        said = self.run_("hours_log.py", self.log, "--import", "t.csv", "--project", "A", "--columns", "Work item=Code", "Hours=Qty")
        self.assertIn("Imported 2.5 hours", said)

    def test_hours_and_months(self):
        for v, want in ((1.5, 1.5), ("1:30", 1.5), ("2,5 h", 2.5), (datetime.time(1, 30), 1.5), (datetime.timedelta(hours=30), 30), ("1,500", None), ("eight", None), (True, None)):
            self.assertEqual(hc.hours_of(v), want, v)
        for v, want in (("2026-04-05", "2026-04"), (datetime.datetime(2026, 4, 5), "2026-04"), ("25/04/2026", "2026-04"), ("04/25/2026", "2026-04"), ("03/04/2026", None), ("Apr 2026", "2026-04"), ("", ""), ("soon", None)):
            self.assertEqual(hc.month_of(v), want, v)

    def test_report_never_overwrites_the_log(self):
        self.write()
        self.run_("hours_report.py", self.log, self.log, ok=False)

    def test_name_column_is_pointed_out(self):
        self.write()
        wb = openpyxl.load_workbook(self.log)
        wb["Recorded"].cell(1, 8, "Employee")
        wb["Recorded"].cell(2, 8, "Sample Person")
        wb.save(self.log)
        m = hr.model([self.log])
        self.assertIn("may name people", "\n".join(m["notes"]))
        self.assertNotIn("Sample Person", str(m))


if __name__ == "__main__":
    unittest.main()
