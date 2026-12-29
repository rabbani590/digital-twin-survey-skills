"""Run: python3 -m unittest discover -s tests   (from the skill folder)"""
import copy
import json
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

import openpyxl
from docx import Document
from docx.oxml import OxmlElement

SKILL = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "scripts"))
import design_model as dm  # noqa: E402
import engineering as en  # noqa: E402
import survey_common as sc  # noqa: E402

CLINIC = SKILL / "tests/files/clinic-design.json"
RAW = json.loads(CLINIC.read_text(encoding="utf-8"))


def survey(**parts):
    return {"project": {}, "design": {}, **{k: [] for k in sc.LISTS}, **copy.deepcopy(parts)}


def clinic(change=None):
    data = copy.deepcopy(RAW)
    if change:
        change(data)
    return dm.Design(survey(**data))


def words(path):
    doc = Document(path)
    return "\n".join([p.text for p in doc.paragraphs] + [c.text for t in doc.tables for r in t.rows for c in r.cells] + [p.text for s in doc.sections for p in s.header.paragraphs])


def cells(path, sheet):
    return [[c.value for c in r] for r in openpyxl.load_workbook(path, data_only=True)[sheet].iter_rows()]


class Files(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = pathlib.Path(cls.tmp.name)
        cls.said = cls.run_script(CLINIC, cls.out / "d").stdout

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    @staticmethod
    def run_script(*args):
        return subprocess.run([sys.executable, str(SKILL / "scripts/design_documents.py"), *map(str, args)], capture_output=True, text=True)

    def test_five_files(self):
        self.assertEqual(len(list((self.out / "d").iterdir())), 5)

    def test_design_is_a_draft_with_a_place_to_sign(self):
        text = words(self.out / "d/detailed-engineering-design.docx")
        self.assertIn("DRAFT. Not for construction", text)
        self.assertIn("Checked by a qualified engineer", text)
        self.assertNotRegex(text, r"(?i)complies with|compliant|conforms to|in accordance with")

    def test_client_files_hold_no_cost_and_no_reason(self):
        for name in ("detailed-engineering-design.docx", "functional-design-specification.docx"):
            text = words(self.out / "d" / name)
            self.assertNotIn("Made-up quote", text)
            self.assertNotIn("The board has no port to read", text)

    def test_3d_page_is_not_live(self):
        self.assertIn("It has no live connection to any protocol", words(self.out / "d/functional-design-specification.docx"))

    def test_mapping_keeps_unknown_registers_open(self):
        rows = {r[0]: r for r in cells(self.out / "d/integration-specification.xlsx", "Modbus")[3:]}
        self.assertEqual(rows["EM-01.KWH"][6:11], ["40071", 2, "FLOAT32", 1, "high word first"])
        self.assertEqual([v for v in rows["EM-01.KW"][5:11] if v not in (None, "")], [])

    def test_data_volume_formula(self):
        rows = cells(self.out / "d/integration-specification.xlsx", "Edge to Cloud")
        row = next(r for r in rows if r[0] == "DDC-01" and isinstance(r[1], int))
        if row[2] is None:
            self.skipTest("LibreOffice is needed for stored results")
        self.assertAlmostEqual(row[2], 30 * 100 * 1440 / 1e6)
        self.assertAlmostEqual(row[3], row[2] * 3)
        self.assertEqual(row[4], 30 * 1440 * 1095)

    def test_risk_level_formula(self):
        rows = cells(self.out / "d/risk-gap-traceability.xlsx", "Risks")[3:]
        if rows[0][9] is None:
            self.skipTest("LibreOffice is needed for stored results")
        for r in rows:
            self.assertEqual(r[9], dm.level(r[7], r[8]), r[0])

    def test_calculations_are_shown_as_given(self):
        f = self.out / "calc.json"
        f.write_text(json.dumps({"calculations": [
            {"item": "WT-01", "title": "Stored volume", "result": 10, "unit": "m3", "status": "Calculated", "inputs": [{"name": "Length", "from": "private-notes.xlsx"}]},
            {"item": "P-01", "title": "Pump head", "result": None, "unit": "m", "status": "Open", "missing": ["discharge pressure"]},
            {"item": "P-01", "title": "Pump efficiency", "result": 137.5, "unit": "%", "status": "Check the inputs"}]}))
        r = self.run_script(CLINIC, self.out / "c", "--only", "ded", "--calculations", f)
        self.assertEqual(r.returncode, 0, r.stderr)
        text = words(self.out / "c/detailed-engineering-design.docx")
        for word in ("Stored volume", "Missing: discharge pressure", "Not used"):
            self.assertIn(word, text)
        for word in ("137.5", "private-notes"):
            self.assertNotIn(word, text)
        self.assertEqual([p.name for p in (self.out / "c").iterdir()], ["detailed-engineering-design.docx"])

    def test_final_check_finds_nothing_to_stop(self):
        check = SKILL.parent / "final-check/scripts/final_check.py"
        if not check.exists():
            self.skipTest("the final-check skill is not beside this one")
        names = ("detailed-engineering-design.docx", "functional-design-specification.docx", "integration-specification.xlsx")
        r = subprocess.run([sys.executable, str(check), *(str(self.out / "d" / n) for n in names), "--client", "--survey", str(CLINIC)], capture_output=True, text=True)
        self.assertNotIn("STOP", r.stdout)

    def test_pdf_with_lost_rows_is_refused(self):
        import pdf_out
        if not pdf_out.shutil.which("pdftotext") or not pdf_out.office():
            self.skipTest("LibreOffice and pdftotext are needed")
        long, short = Document(), Document()
        for i in range(60):
            long.add_paragraph("Several ordinary words in this line")
        short.add_paragraph("Several ordinary words in this line")
        long.save(self.out / "long.docx")
        short.save(self.out / "short.docx")
        pdf = pdf_out.convert(self.out / "short.docx")
        self.assertEqual(pdf_out.lost_text(self.out / "short.docx", pdf), 0)
        self.assertGreater(pdf_out.lost_text(self.out / "long.docx", pdf), 90)

    def test_pdf_copy_keeps_the_header_with_two_rows(self):
        import pdf_out
        d = Document()
        t = d.add_table(rows=20, cols=2)
        t.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
        d.save(self.out / "a.docx")
        pdf_out.safe_copy(self.out / "a.docx", self.out / "b.docx")
        kept = [r.cells[1].paragraphs[0].paragraph_format.keep_with_next for r in Document(self.out / "b.docx").tables[0].rows]
        self.assertEqual(kept, [True] * 3 + [None] * 17)

    def test_empty_survey(self):
        f = self.out / "empty.json"
        f.write_text(json.dumps({"project": {"name": "Empty"}}))
        r = self.run_script(f, self.out / "e")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("no points", r.stdout)

    def test_start_decisions_never_overwrites(self):
        f = self.out / "new.json"
        self.assertEqual(self.run_script(CLINIC, "--start-decisions", f).returncode, 0)
        for d in json.loads(f.read_text())["decisions"]:
            self.assertTrue(all(not o["scores"] and not o["suggested_scores"] and o["cost"] is None for o in d["options"]))
        self.assertNotEqual(self.run_script(CLINIC, "--start-decisions", f).returncode, 0)


class Model(unittest.TestCase):
    def test_numbers_agree_with_the_shared_modules(self):
        x, data = clinic(), survey(**RAW)
        self.assertEqual(sc.panel_counts(x.data), sc.panel_counts(data))
        self.assertEqual(x.nets, en.networks(data))

    def test_trace_separates_stated_links_from_matches(self):
        rows, back = dm.trace(clinic())
        got = {r["item"]: r["basis"] for r in rows}
        self.assertEqual(got["EM-01"], "Stated in the survey")
        self.assertEqual(got["PT-01"], "Same tag. To confirm")
        self.assertEqual(got["LT-01"], "None recorded")
        self.assertIn("No item in the design", [r[5] for r in back if r[2].startswith("No air quality")][0])

    def test_given_ids_stay_and_others_do_not_clash(self):
        rows = dm.numbered([{"id": "F-01"}, {}, {"id": "F-03"}, {}], "F")
        self.assertEqual([r["id"] for r in rows], ["F-01", "F-02", "F-03", "F-04"])

    def test_life_safety_commands_are_left_out(self):
        def add(d):
            d["assets"].append({"tag": "FP-01", "name": "Fire pump", "system": "other"})
            d["devices"].append({"tag": "IF-FP", "description": "Fire pump interface", "asset": "FP-01", "status": "existing", "panel": "DDC-01"})
            d["points"] += [{"tag": "IF-FP.CMD", "device": "IF-FP", "description": "Start", "signal": "DO"}, {"tag": "IF-FP.RUN", "device": "IF-FP", "description": "Running", "signal": "DI"}]
        x = clinic(add)
        self.assertEqual([p["tag"] for p in x.unsafe], ["IF-FP.CMD"])
        self.assertFalse([f for f in x.functions if f["kind"] == "Command" and "IF-FP" in f["tags"]])
        self.assertIn("IF-FP", x.function_of)

    def test_refused_and_replaced_equipment(self):
        def change(d):
            next(a for a in d["assets"] if a["tag"] == "AHU-01")["monitor"] = False
            d["devices"].append({"tag": "EM-OLD", "description": "Old meter", "asset": "MDB-01", "status": "existing"})
            next(v for v in d["devices"] if v["tag"] == "EM-01")["replaces"] = "EM-OLD"
        x = clinic(change)
        state = {g["tag"]: g for g in dm.gap_rows(x)}
        self.assertEqual(state["AHU-01"]["state"], "Left out")
        self.assertIn("EM-OLD replaced by EM-01", state["MDB-01"]["gap"])
        self.assertFalse([d for d in x.devices if d.get("asset") == "AHU-01" or d["tag"] == "EM-OLD"])

    def test_wanted_values_that_no_point_gives(self):
        def change(d):
            next(a for a in d["assets"] if a["tag"] == "WT-01")["wanted_points"] = ["Tank level", "pH"]
        g = next(g for g in dm.gap_rows(clinic(change)) if g["tag"] == "WT-01")
        self.assertEqual(g["state"], "Open")
        self.assertIn("pH", g["gap"])
        self.assertNotIn("Tank level,", g["gap"])

    def test_compare(self):
        def d(a, b, **more):
            return {"criteria": [{"name": "A", "weight": 3}, {"name": "B", "weight": 1}], "options": [{"name": "X", **a}, {"name": "Y", **b}], **more}
        r = dm.compare(d({"scores": {"A": 5, "B": 1}}, {"scores": {"A": 2, "B": 5}}))
        self.assertEqual((r["totals"], r["best"]), ({"X": 4.0, "Y": 2.75}, "X"))
        self.assertIn("depends on the weights", r["says"])
        self.assertIsNone(dm.compare(d({"suggested_scores": {"A": 5, "B": 1}}, {"scores": {"A": 2, "B": 5}}))["best"])
        self.assertIn("missing", dm.compare(d({"scores": {"A": 5}}, {"scores": {"A": 2, "B": 5}}))["says"])
        self.assertIn("too close", dm.compare(d({"scores": {"A": 4, "B": 4}}, {"scores": {"A": 4, "B": 4}}))["says"])
        self.assertIn("not the highest", dm.compare(d({"scores": {"A": 5, "B": 5}}, {"scores": {"A": 2, "B": 5}}, chosen="Y"))["says"])
        no_weight = d({"scores": {"A": 5, "B": 5}}, {"scores": {"A": 1, "B": 1}})
        no_weight["criteria"][0]["weight"] = None
        self.assertIsNone(dm.compare(no_weight)["best"])

    def test_phases(self):
        rows, given, _ = dm.phases(clinic())
        self.assertFalse(given)
        self.assertEqual(rows[-1]["why"], "Commands come after the readings are trusted")
        rows, given, _ = dm.phases(clinic(lambda d: d["devices"][0].update(phase=2)))
        self.assertTrue(given)
        self.assertIn("EM-01", next(r for r in rows if r["title"] == "Phase 2")["tags"])

    def test_risks_name_their_cause(self):
        for r in dm.risks(clinic()):
            self.assertTrue(r["cause"], r["id"])
        self.assertEqual(dm.risks(dm.Design(survey())), [])

    def test_new_fields_are_checked(self):
        def errors(change):
            data = survey(**RAW)
            change(data)
            return " ".join(sc.check(data)[0])
        self.assertEqual(errors(lambda d: None), "")
        for change, word in ((lambda d: d["decisions"][0].update(decided_by=""), "decided_by"), (lambda d: d["decisions"][0]["options"][0].update(cost_source=""), "cost_source"),
                             (lambda d: d["decisions"][0]["options"][0]["scores"].update(Upkeep=9), "1 to 5"), (lambda d: d["findings"][0].update(leads_to=["XX-9"]), "XX-9"),
                             (lambda d: d["devices"][0].update(phase=0), "phase"), (lambda d: d["points"][0].update(alarm={"low": 5, "high": 1}), "below the high"),
                             (lambda d: d["gaps"][0].update(id="F-10"), "used twice"), (lambda d: d["risks"][0].update(impact="huge"), "impact")):
            self.assertRegex(errors(change), re.escape(word))


if __name__ == "__main__":
    unittest.main()
