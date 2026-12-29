"""Run: python3 -m unittest discover -s tests   (from the skill folder). All data is invented."""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

SKILL = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "scripts"))
import pdf_out  # noqa: E402
import specification as sp  # noqa: E402

BOM = SKILL.parent / "bom-preparation" / "scripts" / "bom.py"


def survey(**more):
    out = {"project": {"name": "Test", "site": "Invented Works", "site_type": "manufacturing", "example": True},
           "floors": [{"id": "L0", "name": "Level 0"}], "zones": [{"id": "Z", "floor": "L0", "name": "Hall"}],
           "assets": [{"tag": "A-1", "name": "Pump", "system": "water", "zone": "Z"}, {"tag": "A-2", "name": "Private pump", "system": "water", "zone": "Z", "monitor": False}],
           "panels": [{"tag": "GW-1", "name": "Gateway", "zone": "Z", "status": "new"}],
           "devices": [{"tag": f"AHU-{i}-PT", "description": "Pressure transmitter", "spec": "0-10 bar, 4-20 mA", "system": "water", "asset": "A-1", "zone": "Z", "status": "new", "panel": "GW-1",
                        "cable": {"type": "2-core", "length_m": 10}} for i in range(1, 5)] +
                      [{"tag": "WM-9", "description": "Water meter", "spec": "Modbus RTU", "system": "water", "asset": "A-1", "zone": "Z", "status": "new", "panel": "GW-1", "protocol": "Modbus RTU", "replaces": "WM-1"},
                       {"tag": "WM-1", "description": "Old water meter", "system": "water", "asset": "A-1", "zone": "Z", "status": "existing"},
                       {"tag": "XX-1", "description": "Refused sensor", "system": "water", "asset": "A-2", "zone": "Z", "status": "new"},
                       {"tag": "OP-1", "description": "Optional sensor", "system": "water", "asset": "A-1", "zone": "Z", "status": "new", "scope": "optional"}],
           "points": [{"tag": f"AHU-{i}-PT.P", "device": f"AHU-{i}-PT", "description": "Pressure", "signal": "AI"} for i in range(1, 5)] + [{"tag": "WM-9.V", "device": "WM-9", "description": "Volume", "signal": "COMM"}]}
    out.update(more)
    return out


@unittest.skipUnless(BOM.exists(), "needs the bom-preparation skill beside this one")
class Specification(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = pathlib.Path(t.name)

    def run_(self, script, *args, env=None):
        return subprocess.run([sys.executable, str(script), *map(str, args)], capture_output=True, text=True, env=env)

    def build(self, data, *args, env=None):
        from docx import Document
        (self.dir / "s.json").write_text(json.dumps(data), encoding="utf-8")
        r = self.run_(SKILL / "scripts/specification.py", self.dir / "s.json", self.dir / "o.docx", *args, env=env)
        if r.returncode:
            return r, "", []
        d = Document(str(self.dir / "o.docx"))
        rows = [[c.text for c in row.cells] for t in d.tables for row in t.rows]
        return r, "\n".join([p.text for p in d.paragraphs] + [" | ".join(x) for x in rows]), rows

    def test_quantities_and_states(self):
        r, text, rows = self.build(survey())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("BOM does not hold", r.stderr)
        self.assertIn("4 No. Proposed", text)
        self.assertIn("AHU-1-PT to AHU-4-PT", text)
        self.assertIn("Replacement: WM-1 by WM-9", text)
        self.assertIn(["Measuring range", "0-10 bar", "Survey"], rows)
        self.assertIn(["Accuracy", "To confirm", "Not recorded"], rows)
        self.assertNotIn("Refused sensor", text)
        self.assertIn(["Optional", "Optional sensor", "To confirm", "1", "OP-1"], rows)
        self.assertIn("makes no claim that the design or a product meets a standard", text)
        for claim in ("complies with", "compliant with", "conforms to", "in accordance with", "certified to"):
            self.assertNotIn(claim, text.lower())

    def test_value_filled_in_the_bom_is_used_and_marked(self):
        from openpyxl import load_workbook
        (self.dir / "s.json").write_text(json.dumps(survey()), encoding="utf-8")
        r = self.run_(BOM, self.dir / "s.json", self.dir / "b.xlsx", "--client", self.dir / "c.xlsx")
        self.assertEqual(r.returncode, 0, r.stderr)
        wb = load_workbook(self.dir / "b.xlsx")
        ws = wb["Technical Data"]
        row = next(r for r in range(1, ws.max_row) if ws.cell(r, 3).value == "Accuracy")
        ws.cell(row, 4).value = "0.5%"
        wb.save(self.dir / "b.xlsx")
        _, _, rows = self.build(survey(), "--bom", self.dir / "b.xlsx")
        self.assertIn(["Accuracy", "0.5%", "Filled in the BOM after the survey"], rows)
        # the client copy lacks the counting basis, so it is refused in plain words
        r, _, _ = self.build(survey(), "--bom", self.dir / "c.xlsx")
        self.assertIn("not the client copy", r.stderr)
        # a survey that changed after the BOM is noticed
        later = survey()
        later["devices"].append({"tag": "TT-7", "description": "Temperature sensor", "system": "water", "asset": "A-1", "zone": "Z", "status": "new"})
        r, _, _ = self.build(later, "--bom", self.dir / "b.xlsx")
        self.assertIn("does not hold: TT-7", r.stderr)

    def test_almost_empty_survey(self):
        r, text, _ = self.build({"project": {"name": "Bare"}, "devices": [{"tag": "X-1", "status": "new"}]})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("X-1", text)

    def test_ranges(self):
        tags = ["AHU-1-SAT", "AHU-2-SAT", "AHU-2-RAT", "AHU-9-SAT", "FM-02", "Z"]
        self.assertEqual(sp.tags_in("AHU-1-SAT to AHU-4-SAT, FM-01 to FM-03, Z", tags), {"AHU-1-SAT", "AHU-2-SAT", "FM-02", "Z"})

    def test_standards_only_current_and_marked(self):
        entry = {"number": "T 1", "title": "Invented", "edition": "2020", "status": "current", "documents": ["spec"], "domains": ["water"], "used_for": "Test", "verified": True, "checked_on": "2026-01-01"}
        path = self.dir / "list.json"
        path.write_text(json.dumps({"entries": [entry, {**entry, "number": "T 2", "verified": False}, {**entry, "number": "T 3", "status": "superseded"}, {**entry, "number": "T 4", "domains": ["hvac"]},
                                                {**entry, "number": "T 5", "documents": ["bom"]}]}), encoding="utf-8")
        rows = sp.standards({"devices": [{"system": "water"}]}, [], path)
        self.assertEqual([(r[0], r[4]) for r in rows], [("T 1", "Source checked 2026-01-01"), ("T 2", "Not verified")])

    def test_pdf_missing_office_keeps_the_word_file(self):
        if any(os.path.exists(p) for p in pdf_out.PLACES):
            self.skipTest("LibreOffice is in a fixed place")
        (self.dir / "o.pdf").write_text("old")
        r, text, _ = self.build(survey(), "--pdf", env={**os.environ, "PATH": str(self.dir)})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("LibreOffice is not installed", r.stderr)
        self.assertTrue(text)
        self.assertFalse((self.dir / "o.pdf").exists())
        r = self.run_(SKILL / "scripts/pdf_out.py", self.dir / "o.docx", env={**os.environ, "PATH": str(self.dir)})
        self.assertEqual(r.returncode, 3)

    @unittest.skipUnless(pdf_out.office(), "needs LibreOffice")
    def test_pdf(self):
        r, _, _ = self.build(survey(), "--pdf")
        self.assertEqual((self.dir / "o.pdf").read_bytes()[:5], b"%PDF-", r.stderr)


if __name__ == "__main__":
    unittest.main()
