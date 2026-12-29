"""Run: python3 -m unittest discover -s tests   (from the skill folder). Uses made-up data."""
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent.parent
SKILLS = HERE.parent
SURVEY = {"project": {"name": "T", "number": "77", "site": "Example Mill", "revision": "R02"}, "floors": [{"id": "G"}], "zones": [{"id": "Z", "floor": "G"}],
          "panels": [{"tag": "P", "zone": "Z", "status": "new"}],
          "devices": [{"tag": "D", "zone": "Z", "status": "new", "panel": "P", "system": "water", "description": "Sensor", "spec": "4-20 mA"}],
          "points": [{"tag": f"D.{i}", "device": "D", "signal": "AI"} for i in range(6)]}


class Setup(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = pathlib.Path(t.name)
        (self.dir / "survey.json").write_text(json.dumps(SURVEY))
        from PIL import Image
        Image.new("RGB", (60, 20), "green").save(self.dir / "logo.png")

    def profile(self, **doc):
        top = {k: doc.pop(k) for k in ("spare_percent",) if k in doc}
        (self.dir / "company-profile.json").write_text(json.dumps({**top, "document": {"company": "Example & Co", "logo": "logo.png", **doc}}))

    def run_it(self, script, *args, ok=True):
        r = subprocess.run([sys.executable, str(SKILLS / script), *map(str, args)], capture_output=True, text=True, cwd=self.dir)
        self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def test_check(self):
        self.profile(number="AB-{project}-{type}-{revision}", colour="#F0F0A0")
        text = self.run_it("company-setup/scripts/check_profile.py", "company-profile.json", "--sample", "s.docx")
        self.assertIn("AB-001-SSR-R01", text)
        self.assertIn("too light", text)
        self.profile(number="{projct}", colour="green", colr="x")
        text = self.run_it("company-setup/scripts/check_profile.py", "company-profile.json", ok=False)
        for word in ("{projct}", "six hex", "colr"):
            self.assertIn(word, text)

    def test_template_is_valid(self):
        self.run_it("company-setup/scripts/check_profile.py", HERE / "assets/company-profile.template.json")

    def test_every_output_carries_the_settings(self):
        from docx import Document
        from openpyxl import load_workbook
        self.profile(number="AB-{project}-{type}-{revision}", colour="#1F5A3D", font="Arial", confidentiality="Private", spare_percent=50)
        for script, out, code in (("site-survey-report/scripts/survey_report.py", "r.docx", "SSR"), ("solution-document/scripts/solution_document.py", "s.docx", "SOL")):
            self.run_it(script, "survey.json", out)
            doc = Document(self.dir / out)
            head = doc.sections[0].header.paragraphs[0]
            self.assertIn(f"Example & Co   |   AB-77-{code}-R02", head.text)
            self.assertTrue(head._p.xpath(".//pic:pic"))
            self.assertEqual((str(doc.styles["Heading 1"].font.color.rgb), doc.styles["Normal"].font.name), ("1F5A3D", "Arial"))
            self.assertIn("Private", doc.sections[0].footer.paragraphs[0].text)
        self.run_it("io-summary/scripts/io_summary.py", "survey.json", "i.xlsx")
        self.run_it("bom-preparation/scripts/bom.py", "survey.json", "b.xlsx", "--client", "c.xlsx")
        for out, code, sheet in (("i.xlsx", "IO", "IO List"), ("b.xlsx", "BOM", "BOM"), ("c.xlsx", "BOM", "BOM")):
            ws = load_workbook(self.dir / out)[sheet]
            self.assertIn(f"AB-77-{code}-R02", ws.oddHeader.left.text, out)
            self.assertIn("1F5A3D", {str(c.fill.fgColor.rgb)[-6:] for row in ws.iter_rows(max_row=5) for c in row}, out)
        self.assertEqual(load_workbook(self.dir / "i.xlsx")["Modules"]["B1"].value, 50)
        self.run_it("digital-twin-3d/scripts/build_3d_page.py", "survey.json", "-o", "t.html")
        page = (self.dir / "t.html").read_text(encoding="utf-8")
        self.assertIn("AB-77-3D-R02", page)
        self.assertIn("data:image/png", page)

    def test_no_half_number(self):
        from docx import Document
        self.profile(number="AB-{client}-{type}")
        self.assertIn("no client", self.run_it("site-survey-report/scripts/survey_report.py", "survey.json", "r.docx"))
        self.assertNotIn("AB-", Document(self.dir / "r.docx").sections[0].header.paragraphs[0].text)


if __name__ == "__main__":
    unittest.main()
