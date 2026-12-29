"""python3 -m unittest discover -s tests

All results here are invented, only to test how the scripts judge them.
"""
import datetime as dt
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

from docx import Document
from openpyxl import load_workbook

HERE = pathlib.Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
SURVEY = HERE.parents[2] / "examples" / "survey.json"
sys.path.insert(0, str(SCRIPTS))
import record  # noqa: E402
import survey_common as sc  # noqa: E402
import test_list as tl  # noqa: E402

DAY = dt.date(2026, 3, 2)


def run(script, *args, ok=True):
    r = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], capture_output=True, text=True)
    if ok and r.returncode:
        raise AssertionError(r.stdout + r.stderr)
    return r


def text(path):
    d = Document(path)
    return "\n".join([p.text for p in d.paragraphs] + [c.text for t in d.tables for r in t.rows for c in r.cells])


def rows(ws):
    head = [c.value for c in ws[record.HEAD]]
    return {r[0].value: dict(zip(head, r)) for r in ws.iter_rows(min_row=record.HEAD + 1) if r[0].value}


def enter(row, **values):
    for k, v in values.items():
        row[k.replace("_", " ")].value = v


def pass_all(wb):
    for name, _, _ in tl.SHEETS:
        for r in rows(wb[name]).values():
            enter(r, Result="Pass", Tested_by="A. Tester", Date=DAY, Measured_or_seen="Seen")
            if r.get("Difference") is not None and r["Difference"].value:
                enter(r, Reference_value=20, System_value=20.1, Accepted_difference=0.5)
    rooms = {b["tag"]: b["zone"] for b in tl.built_items(tl.Scope(sc.load(str(SURVEY))))}
    for r in rows(wb["As-Built"]).values():
        enter(r, Installed="Yes", Recorded_by="A. Tester", Date=DAY, Room_id=rooms[r["Tag"].value])
        r["Serial number"].value = f"SN-{r['Tag'].value}"


class Handover(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = pathlib.Path(cls.tmp.name)
        cls.blank = cls.dir / "blank.xlsx"
        run("test_record.py", SURVEY, cls.blank)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def judge(self, change, survey=SURVEY, everything=True):
        wb = load_workbook(self.blank)
        if everything:
            pass_all(wb)
        change(wb)
        path = self.dir / f"{self.id().split('.')[-1]}.xlsx"
        wb.save(path)
        rec, scope = record.read(path), tl.Scope(sc.load(str(survey)))
        j = record.judge(rec, scope, dt.date(2026, 6, 1))
        return {r["no"]: r for r in j["rows"]}, j, rec

    def variant(self, change):
        data = json.loads(SURVEY.read_text(encoding="utf-8"))
        change(data)
        path = self.dir / f"{self.id().split('.')[-1]}.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_new_workbook_holds_no_result(self):
        wb = load_workbook(self.blank)
        for name, _, _ in tl.SHEETS:
            for no, r in rows(wb[name]).items():
                for c in record.ENTRY + (["Reference value", "System value", "Accepted difference"] if name == "Signals" else []):
                    self.assertIn(r[c].value, (None, ""), f"{no} {c}")
        for tag, r in rows(wb["As-Built"]).items():
            for c in record.BUILT_ENTRY:
                self.assertIn(r[c].value, (None, ""), f"{tag} {c}")

    def test_every_new_item_and_signal_is_tested(self):
        data = sc.load(str(SURVEY))
        tests = tl.all_tests(tl.Scope(data))
        self.assertEqual({r["no"] for r in tests["Signals"]}, {f"SIG-{p['tag']}" for p in data["points"]})
        done = {r["item"] for r in tests["Installation"]}
        self.assertEqual(done, {x["tag"] for x in data["devices"] + data["panels"]})
        numbers = [r["no"] for v in tests.values() for r in v]
        self.assertEqual(len(numbers), len(set(numbers)))

    def test_blank_record_is_never_a_pass(self):
        out = self.dir / "blank-docs"
        said = run("site_documents.py", SURVEY, out, "--record", self.blank).stdout
        self.assertIn("Tests: 0 pass, 0 fail, 0 n/a, 0 incomplete, 82 no result", said)
        self.assertIn("State: Not started", said)
        built = text(out / "as-built.docx")
        self.assertIn("Nothing is recorded as installed yet", built)
        self.assertNotIn("600/5", built)  # planned values do not appear as built
        self.assertIn("19 of 19 handover items are not recorded as given", text(out / "handover-report.docx"))
        after = json.loads((out / "as-built-survey.json").read_text(encoding="utf-8"))
        before = json.loads(SURVEY.read_text(encoding="utf-8"))
        self.assertEqual([d["status"] for d in after["devices"]], [d["status"] for d in before["devices"]])

    def test_complete_record(self):
        got, j, rec = self.judge(lambda wb: None)
        self.assertEqual({r["state"] for r in got.values()}, {"pass"})
        self.assertEqual(record.verdict(j["rows"], rec)[0], "All tests recorded as passed")
        self.assertEqual(j["checks"], [])

    def test_incomplete_entries_do_not_pass(self):
        def change(wb):
            s, i = rows(wb["Signals"]), rows(wb["Installation"])
            s["SIG-PT-01.P"]["Accepted difference"].value = None
            s["SIG-LT-01.L"]["System value"].value = 25
            s["SIG-EM-01.KW"]["Reference value"].value = None
            s["SIG-IF-P01.RUN"]["Measured or seen"].value = None
            i["INS-EM-01-01"]["Tested by"].value = None
            i["INS-PT-01-01"]["Date"].value = None
            i["INS-LT-01-01"]["Date"].value = dt.date(2027, 1, 1)
            i["INS-WM-01-01"]["Result"].value = "OK"
            i["INS-DP-01-01"]["Result"].value = "N/A"
            i["INS-CV-01-01"]["Result"].value = None
        got, j, rec = self.judge(change)
        for no, why in (("SIG-PT-01.P", "no accepted difference"), ("SIG-LT-01.L", "is above"), ("SIG-EM-01.KW", "missing"), ("SIG-IF-P01.RUN", "nothing in Measured"), ("INS-EM-01-01", "no name"), ("INS-PT-01-01", "no date"),
                        ("INS-LT-01-01", "future"), ("INS-WM-01-01", "not Pass"), ("INS-DP-01-01", "without a reason"), ("INS-CV-01-01", "no result")):
            self.assertEqual(got[no]["state"], "incomplete", no)
            self.assertIn(why, got[no]["why"], no)
        self.assertEqual(record.verdict(j["rows"], rec)[0], "Not complete")

    def test_failure_stays_a_failure(self):
        def change(wb):
            r = rows(wb["Signals"])["SIG-PT-01.P"]
            enter(r, Result="Fail", Tested_by=None, Date=None, System_value=None)
        got, j, rec = self.judge(change)
        self.assertEqual(got["SIG-PT-01.P"]["state"], "fail")
        self.assertEqual(record.verdict(j["rows"], rec)[0], "Not passed")
        self.assertTrue(any("SIG-PT-01.P: failed, but it is not in the Punch List" in c for c in j["checks"]))

    def test_open_points_block_the_clean_state(self):
        def change(wb):
            r = rows(wb["Punch List"])["P01"]
            r["Tag or test no."].value, r["What is open"].value = "PT-01", "Label missing"
        _, j, rec = self.judge(change)
        self.assertEqual(record.verdict(j["rows"], rec)[0], "Tests done, open points remain")

    def test_calibration_and_as_built_checks(self):
        def change(wb):
            rows(wb["Signals"])["SIG-PT-01.P"]["Instrument"].value = "I01"
            rows(wb["Signals"])["SIG-LT-01.L"]["Instrument"].value = "I09"
            enter(rows(wb["Instruments"])["I01"], Instrument="Reference gauge", Valid_until=dt.date(2026, 1, 1))
            b = rows(wb["As-Built"])
            b["PT-01"]["Serial number"].value = "SN-LT-01"
            b["PT-01"]["Cable, m"].value = 40
            enter(b["WM-01"], Installed="No")
        got, j, _ = self.judge(change)
        said = "\n".join(j["checks"])
        for part in ("the calibration of I01 ended on 2026-01-01", "instrument I09 is not in", "serial number sn-lt-01 is used for", "not in Deviations: PT-01, WM-01"):
            self.assertIn(part, said)
        self.assertIn(("PT-01", "Cable, m", "20", "40"), j["moves"])
        self.assertEqual(got["INS-WM-01-01"]["state"], "incomplete")

    def test_update_keeps_results_and_asks_for_changed_tests_again(self):
        wb = load_workbook(self.blank)
        pass_all(wb)
        old, new = self.dir / "r1.xlsx", self.dir / "r2.xlsx"
        wb.save(old)

        def change(data):
            next(p for p in data["points"] if p["tag"] == "PT-01.P")["range"] = "0-16"
            data["devices"] = [d for d in data["devices"] if d["tag"] != "IAQ-03"]
            data["points"] = [p for p in data["points"] if p["device"] != "IAQ-03"]
        survey = self.variant(change)
        self.assertIn("does not belong to this survey", run("site_documents.py", survey, self.dir / "x", "--record", old, ok=False).stderr)
        said = run("test_record.py", survey, new, "--update", old).stdout
        self.assertRegex(said, r"tested again.*SIG-PT-01\.P")
        self.assertRegex(said, r"No Longer Tested.*IAQ-03")
        wb = load_workbook(new)
        r = rows(wb["Signals"])
        self.assertIn(r["SIG-PT-01.P"]["Result"].value, (None, ""))
        self.assertIn("Pass on 2026-03-02, when it was: AI; 0-10 bar", r["SIG-PT-01.P"]["Earlier results"].value)
        self.assertEqual(r["SIG-LT-01.L"]["Result"].value, "Pass")
        self.assertEqual(rows(wb["As-Built"])["PT-01"]["Serial number"].value, "SN-PT-01")
        run("site_documents.py", survey, self.dir / "y", "--record", new, "--only", "commissioning-report")

    def test_filled_workbook_is_never_overwritten(self):
        for args in ((SURVEY, self.blank), (SURVEY, self.blank, "--update", self.blank)):
            before = self.blank.read_bytes()
            self.assertNotEqual(run("test_record.py", *args, ok=False).returncode, 0)
            self.assertEqual(self.blank.read_bytes(), before)

    def test_reports_need_the_record(self):
        r = run("site_documents.py", SURVEY, self.dir / "z", "--only", "as-built", ok=False)
        self.assertIn("needs --record", r.stderr)

    def test_life_safety_is_never_commanded(self):
        def change(data):
            data["devices"].append({"tag": "FP-01", "description": "Fire pump panel interface", "system": "other", "status": "existing", "panel": "DDC-01", "zone": "GF-PLANT"})
            data["points"] += [{"tag": "FP-01.RUN", "device": "FP-01", "signal": "DI", "description": "Running"}, {"tag": "FP-01.CMD", "device": "FP-01", "signal": "DO", "description": "Start"}]
            data["design"]["control_rules"] = [{"assets": ["FP-01"], "action": "Start"}]
        scope = tl.Scope(sc.load(str(self.variant(change))))
        tests = tl.all_tests(scope)
        numbers = {r["no"] for v in tests.values() for r in v}
        self.assertIn("SIG-FP-01.RUN", numbers)
        self.assertNotIn("SIG-FP-01.CMD", numbers)
        self.assertFalse([n for n in numbers if n.startswith("CTL-")])
        self.assertIn("Do not trigger", next(r for r in tests["Signals"] if r["no"] == "SIG-FP-01.RUN")["how"])
        self.assertTrue(any("FP-01.CMD" in n for n in scope.notes))
        self.assertIn("2 DO used", next(r for r in tests["FAT"] if r["what"] == "DO channels")["depends"])

    def test_optional_and_refused_items_are_left_out(self):
        def change(data):
            next(d for d in data["devices"] if d["tag"] == "IAQ-02")["scope"] = "optional"
            next(x for x in data["assets"] if x["tag"] == "WT-01")["monitor"] = False
        scope = tl.Scope(sc.load(str(self.variant(change))))
        self.assertFalse({"IAQ-02", "LT-01", "WM-01"} & set(scope.by_tag))
        self.assertEqual(len(scope.notes), 2)

    def test_alarm_limits_and_control_rules_become_tests(self):
        def change(data):
            next(p for p in data["points"] if p["tag"] == "PT-01.P")["alarm"] = {"low": 0, "high": 8, "delay_s": 10}
            data["design"]["control_rules"] = [{"assets": ["P-01"], "action": "Start the pump", "rule": "Below 3 bar", "on_link_loss": "Local pressure switch takes over"}]
        tests = {r["no"]: r for r in tl.all_tests(tl.Scope(sc.load(str(self.variant(change)))))["Functions"]}
        self.assertIn("Alarm at 8 bar, after 10 s", tests["ALM-PT-01.P-HIGH"]["accept"])
        self.assertIn("ALM-PT-01.P-LOW", tests)  # a limit of 0 is a limit
        self.assertEqual(tests["CTL-P-01-01-C"]["accept"], "Local pressure switch takes over")
        self.assertIn("to be agreed", tests["CTL-P-01-01-B"]["accept"])

    def test_as_built_survey(self):
        wb = load_workbook(self.blank)
        b = rows(wb["As-Built"])
        enter(b["PT-01"], Installed="Yes", Make="Example make", Recorded_by="A. Tester", Date=DAY, Room_id="GF-PLANT")
        b["PT-01"]["x, m"].value, b["PT-01"]["y, m"].value = 3.5, 2.5
        enter(b["LT-01"], Installed="Yes", Make="Nobody signed")
        enter(b["IAQ-02"], Installed="No", Recorded_by="A. Tester", Date=DAY)
        path, out = self.dir / "part.xlsx", self.dir / "part"
        wb.save(path)
        run("site_documents.py", SURVEY, out, "--record", path)
        data = sc.load(str(out / "as-built-survey.json"))
        d = sc.index(data["devices"])
        self.assertEqual((d["PT-01"]["status"], d["PT-01"]["make"], d["PT-01"]["x"]), ("existing", "Example make", 3.5))
        self.assertNotIn("cable", d["PT-01"])  # nobody recorded it
        self.assertEqual(d["LT-01"]["status"], "new")
        self.assertNotIn("make", d["LT-01"])
        self.assertNotIn("IAQ-02", d)
        self.assertEqual(sc.check(data)[0], [])
        built = text(out / "as-built.docx")
        self.assertIn("Recorded on site: 1 of 14 items", built)
        self.assertNotIn("Nobody signed", built)

    @unittest.skipUnless(shutil.which("soffice") or shutil.which("libreoffice"), "LibreOffice is not installed")
    def test_pdf(self):
        run("site_documents.py", SURVEY, self.dir / "pdf", "--only", "test-procedures", "--pdf")
        self.assertEqual((self.dir / "pdf" / "test-procedures.pdf").read_bytes()[:4], b"%PDF")

    def test_dates(self):
        for given, want in (("2026-03-31", dt.date(2026, 3, 31)), ("31/03/2026", dt.date(2026, 3, 31)), (dt.datetime(2026, 3, 31), dt.date(2026, 3, 31)), ("yesterday", None), (None, None)):
            self.assertEqual(record.day(given), want)

    def test_survey_with_little_data(self):
        survey = self.variant(lambda d: (d.clear(), d.update({"devices": [{"tag": "WM-1", "description": "Water meter"}], "points": [{"tag": "WM-1.F", "device": "WM-1", "signal": "AI"}]})))
        rec = self.dir / "little.xlsx"
        self.assertIn("Choose the panel", run("test_record.py", survey, rec).stdout)
        run("site_documents.py", survey, self.dir / "little", "--record", rec)
        self.assertIn("No room recorded", text(self.dir / "little" / "installation-schedule.docx"))


if __name__ == "__main__":
    unittest.main()
