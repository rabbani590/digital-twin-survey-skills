import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

from docx import Document
from PIL import Image

SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / "scripts"


def run(script, *args, ok=True):
    r = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], capture_output=True, text=True)
    if ok and r.returncode:
        raise AssertionError(r.stdout + r.stderr)
    return r


def text(path):
    d = Document(path)
    return "\n".join([p.text for p in d.paragraphs] + [c.text for t in d.tables for row in t.rows for c in row.cells])


class Report(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = pathlib.Path(tmp.name)
        self.survey = {"project": {"name": "T"}, "floors": [{"id": "G"}], "zones": [{"id": "Z", "floor": "G"}],
                       "assets": [{"tag": "A-1", "zone": "Z", "monitor": False}],
                       "devices": [{"tag": f"D-{i}", "zone": "Z", "status": "new"} for i in range(3)]}

    def build(self, ok=True):
        (self.dir / "survey.json").write_text(json.dumps(self.survey), encoding="utf-8")
        return run("survey_report.py", self.dir / "survey.json", self.dir / "r.docx", ok=ok)

    def test_missing_values_are_shown_and_grouped(self):
        self.build()
        t = text(self.dir / "r.docx")
        self.assertIn("Not recorded", t)
        self.assertIn("Signals not listed yet: D-0 to D-2", t)
        self.assertIn("Recorded only", t)

    def test_high_priority_comes_first(self):
        self.survey["findings"] = [{"priority": "low", "observation": "small"}, {"priority": "high", "observation": "danger"}]
        self.build()
        t = text(self.dir / "r.docx")
        self.assertIn("Act on these now", t)
        self.assertLess(t.index("danger"), t.index("small"))

    def test_photo_loses_location_and_bad_paths_are_refused(self):
        im = Image.new("RGB", (3000, 2000), "red")
        exif = im.getexif()
        exif[0x010E] = "private"
        im.save(self.dir / "a.jpg", exif=exif)
        self.survey["findings"] = [{"priority": "low", "photos": [{"file": "a.jpg"}, {"file": "../outside.jpg"}, {"file": "gone.jpg"}]}]
        self.build()
        d = Document(self.dir / "r.docx")
        blobs = [r.target_part.blob for r in d.part.rels.values() if "image" in r.reltype]
        self.assertEqual(len(blobs), 1)
        self.assertNotIn(b"private", blobs[0])
        t = text(self.dir / "r.docx")
        self.assertIn("outside the survey folder", t)
        self.assertIn("gone.jpg: missing", t)

    def test_disagreements_are_found(self):
        (self.dir / "photos").mkdir()
        Image.new("RGB", (20, 20)).save(self.dir / "photos" / "unused.jpg")
        self.survey = {
            "project": {"name": "T", "summary": "The plan has 5 water meters. The Blue Ward has 12 beds."},
            "floors": [{"id": "G"}, {"id": "F"}],
            "zones": [{"id": "Z1", "floor": "G", "name": "Blue Ward", "notes": "10 beds"}, {"id": "Z2", "floor": "F", "name": "Store"},
                      {"id": "Z3", "floor": "G", "name": "Store"}],
            "assets": [{"tag": "P-1", "zone": "Z1", "pipe_dn_mm": 50}],
            "devices": [{"tag": f"WM-{i}", "description": "Water meter", "spec": "DN80", "asset": "P-1", "zone": "Z1", "status": "new"} for i in (1, 2)],
            "gaps": [{"item": "WM-1 to WM-3 route", "action": "TBC"}]}
        r = self.build()
        for text in ("'5 water meters', but the device list has 2", "more than one pipe size", "listed 2 times",
                     "more than one bed count: 10, 12", "names WM-3, which no list defines", "working note: 'TBC'",
                     "1 of 1 photos are not used", "Purpose or priority missing in the metering schedule: WM-1, WM-2"):
            self.assertIn(text, r.stderr)

    def test_consistent_survey_raises_no_question(self):
        self.survey["project"]["summary"] = "The plan has 3 flow meters."
        for d in self.survey["devices"]:
            d.update(description="Flow meter", spec="DN50", purpose="Find leaks", priority="high")
        r = self.build()
        self.assertNotIn("CHECK", r.stderr)
        t = text(self.dir / "r.docx")
        self.assertIn("Metering schedule", t)
        self.assertIn("Find leaks", t)

    def test_broken_link_stops_the_report(self):
        self.survey["assets"][0]["zone"] = "nowhere"
        self.assertNotEqual(self.build(ok=False).returncode, 0)


class Checklist(unittest.TestCase):
    def test_every_listed_type_builds(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = pathlib.Path(tmp, "c.docx")
            for name in run("survey_checklist.py", "--list").stdout.splitlines():
                run("survey_checklist.py", out, "--site", name, "--systems", "water")
                self.assertIn(f"This type of site: {name}", text(out))
            run("survey_checklist.py", out, "--site", "Space port")
            self.assertIn("Questions for the site contact", text(out))

    def test_source_marks_exist(self):
        import re
        refs = SCRIPTS.parent / "references"
        used = set(re.findall(r"\[(S\d+)\]", (refs / "survey-checklist.md").read_text(encoding="utf-8")))
        listed = set(re.findall(r"^\| (S\d+) \|", (refs / "sources.md").read_text(encoding="utf-8"), re.M))
        self.assertEqual(used, listed)


if __name__ == "__main__":
    unittest.main()
