"""Run: python3 -m unittest discover -s tests   (from the skill folder). Uses made-up documents."""
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

from docx import Document
from openpyxl import Workbook

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "final_check.py"


class Final(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = pathlib.Path(t.name)

    def word(self, name, *texts, rows=()):
        d = Document()
        for t in texts:
            d.add_paragraph(t)
        if rows:
            t = d.add_table(rows=0, cols=len(rows[0]))
            for r in rows:
                for c, v in zip(t.add_row().cells, r):
                    c.text = v
        d.save(self.dir / name)

    def check(self, *args, stop=False):
        r = subprocess.run([sys.executable, str(SCRIPT), str(self.dir), *args], capture_output=True, text=True)
        self.assertEqual(r.returncode, int(stop), r.stdout + r.stderr)
        return r.stdout

    def test_clean_file_passes(self):
        self.word("a.docx", "Example Mill has 3 pumps. The pump P-01 has a DN50 outlet and a 5.5 kW motor.")
        self.assertIn("No problem found", self.check("--expect", "Example Mill", "--not", "Other Mill"))

    def test_text_that_must_not_go_out(self):
        for text, word in (("As an AI I cannot see the photo.", "leftover"), ("See filecite turn0file1.", "leftover"), ("Password: abc12345", "password is written"),
                           ("Report for Other Mill.", "Other Mill"), ("Cost price per unit", "file for the client"), ("Total: #REF!", "pasted")):
            with self.subTest(text=text):
                self.word("a.docx", text)
                got = self.check("--client", "--not", "Other Mill", stop=True)
                self.assertIn(word, got)
                self.assertNotIn("abc12345", got)

    def test_open_placeholders_and_doubled_words(self):
        self.word("a.docx", "Flow in the the riser is [Client name] TBC.")
        got = self.check()
        for word in ("doubled", "[Client name]", "TBC"):
            self.assertIn(word, got)

    def test_facts_that_differ_between_files(self):
        self.word("report.docx", "Total 24 meters.", "Revision R02", rows=[["WM-01", "Raw water", "DN50"], ["WM-02", "Riser", "DN80"], ["EM-01", "Feeder", "200 A"]])
        self.word("offer.docx", "The offer has 26 meters in total.", "Revision R01", rows=[["WM-01", "Raw water", "DN65"], ["WM-02", "Riser", "DN80"], ["EM-01", "Feeder", "200A"]])
        got = self.check()
        self.assertIn("WM-01, pipe size: offer.docx: DN65; report.docx: DN50", got)
        self.assertIn("total meters", got)
        self.assertIn("revisions differ", got)
        self.assertNotIn("WM-02", got)
        self.assertNotIn("EM-01", got)

    def test_claims_of_compliance(self):
        for text in ("The panel complies with IS 732:2019.", "All work is in accordance with the applicable standards.", "The site is NBC compliant.", "The design meets the requirements of the CEA regulations."):
            with self.subTest(text=text):
                self.word("a.docx", text)
                self.assertIn("claim of compliance", self.check())
        for text in ("Earthing is to be checked against IS 3043:2018.", "The installer must comply with the site's safety rules.", "This survey does not show that the site complies with any standard.",
                     "The layout is in accordance with the drawing.", "Quote with evidence of conformity to IS 694:2010."):
            with self.subTest(text=text):
                self.word("a.docx", text)
                self.assertNotIn("claim of compliance", self.check())

    def test_replaced_editions(self):
        for text, want in (("See NBC 2016 for the shafts.", "SP 7:2026 replaced"), ("Fire alarm to IS 2189 : 2008.", "IS 2189:2026 replaced"), ("CT to IS 2705.", "IS 16227"),
                           ("Meter boxes to IS 2401:1973.", "withdrawn"), ("Earthing to IS 3043:1987.", "IS 3043:2018"), ("Cable to IS 7098 (Part 1):1988.", "IS 7098 (Part 1):2025")):
            with self.subTest(text=text):
                self.word("a.docx", text)
                got = self.check()
                self.assertIn(want, got)
                self.assertEqual(got.count("- CHECK"), 1, got)
        self.word("a.docx", "IS 3043:2018, IS 7098 (Part 1):2025, IS 7098 (Part 2):2011, SP 7:2026, IS/IEC 62305-2:2010 and IS 16444 (Part 1):2015.", "SP 7:2026 replaced NBC 2016.", "Successor of the National Building Code of India 2016.")
        self.assertIn("No problem found", self.check())

    def test_workbook(self):
        wb = Workbook()
        wb.active["A1"] = "#REF!"
        wb.create_sheet("Costs").sheet_state = "hidden"
        wb.active.column_dimensions["C"].hidden = True
        wb.save(self.dir / "b.xlsx")
        got = self.check("--client", stop=True)
        for word in ("#REF! in Sheet!A1", "'Costs' is hidden", "hidden rows or columns: C"):
            self.assertIn(word, got)

    def test_comments_and_tracked_changes(self):
        d = Document()
        p = d.add_paragraph("Text ")
        from docx.oxml import OxmlElement
        ins = OxmlElement("w:ins")
        ins.append(p.add_run("added")._r)
        p._p.append(ins)
        d.save(self.dir / "c.docx")
        self.assertIn("tracked changes", self.check(stop=True))

    def test_against_the_survey(self):
        survey = self.dir / "survey.json"
        survey.write_text(json.dumps({"project": {"site": "Example Mill"}, "assets": [{"tag": "P-01"}], "devices": [{"tag": "WM-01"}, {"tag": "WM-02"}]}))
        self.word("a.docx", "Example Mill. Total 3 devices: WM-01, WM-02 and WM-09.")
        got = self.check("--survey", str(survey))
        self.assertIn("WM-09", got)
        self.assertIn("the survey has 2", got)

    def test_broken_file(self):
        (self.dir / "x.docx").write_text("not a document")
        self.assertIn("cannot be opened", self.check(stop=True))


if __name__ == "__main__":
    unittest.main()
