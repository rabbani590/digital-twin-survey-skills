"""Run: python3 -m unittest discover -s tests   (from the skill folder)"""
import copy
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

SKILL = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "scripts"))
import roi  # noqa: E402
import solution_document as sd  # noqa: E402

INPUTS = {"currency": "INR", "period_years": 5, "first_year_percent": 50, "discount_percent": 10,
          "capital": [{"name": "Project", "amount": 1500000, "basis": "quote"}],
          "running": [{"name": "Support", "amount": 200000, "basis": "quote"}],
          "savings": [{"name": "Energy", "baseline": 8800000, "basis": "client", "percent": {"low": 4, "base": 7, "high": 9},
                       "percent_basis": "assumed"},
                      {"name": "Maintenance", "baseline": 2500000, "basis": "client", "percent": {"low": 0, "base": 8, "high": 12},
                       "percent_basis": "assumed"}]}


class Solution(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = pathlib.Path(t.name)

    def build(self, inputs=None, project=None, bom=None):
        from docx import Document
        (self.dir / "s.json").write_text(json.dumps({"project": project or {"site": "Site A"}}), encoding="utf-8")
        args = [sys.executable, str(SKILL / "scripts/solution_document.py"), str(self.dir / "s.json"), str(self.dir / "o.docx")]
        if inputs is not None:
            (self.dir / "r.json").write_text(json.dumps(inputs), encoding="utf-8")
            args += ["--roi", str(self.dir / "r.json")]
        if bom:
            args += ["--bom", str(bom)]
        r = subprocess.run(args, capture_output=True, text=True)
        if r.returncode:
            return r, ""
        d = Document(str(self.dir / "o.docx"))
        return r, "\n".join([p.text for p in d.paragraphs] + [c.text for t in d.tables for row in t.rows for c in row.cells])

    def test_hand_checked_figures(self):
        base, low = roi.result(INPUTS, "base"), roi.result(INPUTS, "low")
        self.assertAlmostEqual(base["gross"], 816000)
        self.assertAlmostEqual(base["cumulative"][-1], 1172000)
        self.assertAlmostEqual(base["payback"], 3 + 60000 / 616000)
        self.assertAlmostEqual(base["roi"], 78.13, 1)
        self.assertIsNone(low["payback"])

    def test_missing_inputs_give_a_document_without_a_return(self):
        r, text = self.build()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("figures are needed", text)
        broken = copy.deepcopy(INPUTS)
        broken["capital"][0]["amount"] = None
        r, text = self.build(broken)
        self.assertIn("Project: amount", text)
        self.assertNotIn("Payback", text)

    def test_example_figures_are_refused_for_a_real_site(self):
        bad = copy.deepcopy(INPUTS)
        bad["capital"][0]["basis"] = "example"
        self.assertNotEqual(self.build(bad)[0].returncode, 0)
        self.assertEqual(self.build(bad, {"site": "A", "example": True})[0].returncode, 0)

    def test_published_rate_needs_a_source(self):
        bad = copy.deepcopy(INPUTS)
        bad["savings"][0]["percent_basis"] = "published"
        self.assertNotEqual(self.build(bad)[0].returncode, 0)

    def test_bom_total_and_unpriced_lines(self):
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.title = "BOM"
        for row in (["Bill of materials"], ["Item", "Qty", "Unit", "Unit price (INR)"], [1, 2, "No.", 100], [2, 3, "No.", 50]):
            ws.append(row)
        wb.save(self.dir / "b.xlsx")
        self.assertEqual(roi.bom_total(self.dir / "b.xlsx"), (350, 0))
        ws.append([3, 1, "No.", None])
        wb.save(self.dir / "b.xlsx")
        _, text = self.build(INPUTS, bom=self.dir / "b.xlsx")
        self.assertIn("Prices for 1 BOM line", text)
        self.assertNotIn("Payback", text)

    def test_wording_follows_the_site(self):
        for project, label in (({"site_type": "manufacturing", "site_subtype": "Dairy"}, "food"), ({"site_type": "manufacturing"}, "manufacturing"),
                               ({"site_type": "real_estate", "site_subtype": "Hotel"}, "hospitality"), ({"site_type": "hospital"}, "healthcare"),
                               ({"site_type": "real_estate"}, "commercial"), ({"site_type": "other", "site_subtype": "Zoo"}, "site"), ({}, "site"),
                               ({"site_subtype": "Cold storage"}, "food"), ({"site_subtype": "Sewage treatment plant"}, "water"),
                               ({"site_type": "other", "site_subtype": "Museum, library or heritage building"}, "public"),
                               ({"site_type": "other", "site_subtype": "Power plant or substation"}, "power")):
            self.assertIn(label, sd.profile(project)["label"], project)


if __name__ == "__main__":
    unittest.main()
