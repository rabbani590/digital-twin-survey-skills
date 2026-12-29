"""Run: python3 -m unittest discover -s tests   (from the skill folder). Needs the other skills beside it."""
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent.parent
TRIALS = HERE.parents[1] / "tests" / "trials"
SCRIPT = HERE / "scripts" / "make_all.py"
SURVEY = {"project": {"name": "Example Mill", "site_type": "manufacturing"}, "floors": [{"id": "G"}], "zones": [{"id": "Z", "floor": "G", "name": "Hall"}],
          "assets": [{"tag": "P-01", "name": "Booster pump", "type": "pump", "system": "water", "zone": "Z", "monitor": True, "photos": [{"file": "pump.jpg"}]}],
          "panels": [{"tag": "C1", "zone": "Z", "status": "new"}]}


class Package(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = pathlib.Path(t.name)

    def make(self, survey, *args, ok=True):
        source = self.dir / "survey.json"
        source.write_text(json.dumps(survey), encoding="utf-8")
        r = subprocess.run([sys.executable, str(SCRIPT), str(source), str(self.dir / "out"), *args], capture_output=True, text=True)
        self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def test_everything_from_one_survey(self):
        from PIL import Image
        Image.new("RGB", (80, 60), "grey").save(self.dir / "pump.jpg")
        self.make(SURVEY, "--currency", "INR")
        self.assertEqual(sorted(p.name[0] for p in (self.dir / "out/client").iterdir()), list("12345678"))
        names = {p.name for p in (self.dir / "out/internal").iterdir()}
        self.assertLessEqual({"bom-full.xlsx", "boq.xlsx", "supplier-price-request.xlsx", "roi-inputs.json", "plan-inputs.json", "survey-used.json", "package.json", "open-points-for-our-team.md", "design"}, names)
        self.assertEqual(len(list((self.dir / "out/internal/design").iterdir())), 5)
        pack = json.loads((self.dir / "out/internal/package.json").read_text())
        self.assertGreater(pack["counts"]["points"], 0)
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["out", "pump.jpg", "survey.json"])  # nothing is left beside the survey
        self.make({**SURVEY, "assets": [], "panels": []})
        self.assertFalse((self.dir / "out/client/3-bom.xlsx").exists())  # an old BOM does not stay
        self.assertFalse(list((self.dir / "out/internal/design").iterdir()))  # nor an old design
        self.make(SURVEY)  # a second run into the same package works, and keeps the ROI inputs

    def test_other_folders_are_not_touched(self):
        (self.dir / "out").mkdir()
        (self.dir / "out" / "mine.txt").write_text("x")
        self.assertIn("other files", self.make(SURVEY, ok=False))

    def test_survey_error_stops(self):
        self.assertIn("ERROR", self.make({**SURVEY, "assets": [{"tag": "A", "zone": "missing"}]}, ok=False))

    def test_nothing_to_buy(self):
        text = self.make({**SURVEY, "assets": [], "panels": []})
        self.assertIn("SKIPPED BOM", text)
        self.assertIn("SKIPPED IO", text)

    def test_messy_trials(self):
        for site in ("hotel", "textile-factory"):
            with self.subTest(site=site):
                self.make(json.loads((TRIALS / site / "survey.json").read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
