"""The phone form and its files. Made-up data."""
import base64
import io
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

HERE = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = HERE / "scripts"


def form(person, items, part=1, parts=1, photos=None, ident=None):
    return {"form": "site-survey-form", "version": 1, "part": part, "parts": parts, "photos": photos or {}, "state": {
        "id": ident or person, "project": {"name": "Example Hotel", "site_subtype": "Hotel or resort", "surveyor": person, "survey_date": "2026-01-05"},
        "floors": [{"id": "x", "name": "Basement"}], "rooms": [{"id": "r", "floor": "x", "name": "Pump room", "length_m": "5,5"}],
        "items": items, "checks": {"Water source": {"answer": "Two wells"}}}}


class Form(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = pathlib.Path(t.name)

    def run_it(self, script, *args, ok=True):
        r = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], capture_output=True, text=True, cwd=self.dir)
        self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def convert(self, *forms):
        for n, f in enumerate(forms):
            (self.dir / f"{n}.json").write_text(json.dumps(f))
        said = self.run_it("form_to_survey.py", *[f"{n}.json" for n in range(len(forms))], "out")
        return json.loads((self.dir / "out" / "survey.json").read_text()), said

    def test_page(self):
        self.run_it("make_form.py", "f.html", "--site", "Hotel", "--name", "</script><b>")
        page = (self.dir / "f.html").read_text()
        self.assertNotIn("__SETUP__", page)
        self.assertNotIn("</script><b>", page)
        self.assertNotRegex(page, r"(src|href)=[\"']https?:")
        self.assertIn("no type", self.run_it("make_form.py", "f.html", "--site", "Moon base", ok=False))
        self.run_it("make_form.py", "--web", "w", "--name", "Secret", ok=False)

    def test_published_page_is_current(self):
        docs = HERE.parent.parent / "docs"
        if not docs.is_dir():
            self.skipTest("only in the repository")
        self.run_it("make_form.py", "--web", "w")
        for f in ("index.html", "sw.js"):
            self.assertEqual((self.dir / "w" / f).read_text(), (docs / f).read_text())

    def test_two_people_and_photos(self):
        b = io.BytesIO()
        Image.new("RGB", (40, 30), "red").save(b, "JPEG")
        pic = "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()
        a = form("Ana", [{"id": "1", "kind": "equipment", "room": "r", "tag": "P-01", "name": "Pump", "system": "water", "monitor": "yes", "photos": ["p", "gone"]},
                         {"id": "2", "kind": "wanted", "room": "r", "tag": "WM-01", "name": "Water meter", "cable": "25", "size": "DN80"},
                         {"id": "3", "kind": "existing", "room": "r", "tag": "EX-01", "name": "Inlet", "system": "water", "existing_condition": "Display dead", "photos": ["q"]}], photos={"p": pic, "q": pic})
        c = form("Ben", [{"id": "1", "kind": "equipment", "room": "r", "tag": "P-01", "name": "Pump", "system": "water", "photos": []}, {"id": "9", "kind": "problem", "room": "r", "name": "Leak", "system": "water"}])
        d, said = self.convert(a, c)
        self.assertEqual((len(d["floors"]), len(d["zones"]), d["zones"][0]["length_m"]), (1, 1, 5.5))
        self.assertEqual([x["tag"] for x in d["assets"]], ["P-01", "P-01-B"])
        self.assertTrue(any("given twice" in g["item"] for g in d["gaps"]))
        self.assertTrue(any("System of WM-01" in g["item"] for g in d["gaps"]))
        self.assertEqual(d["devices"][0]["cable"]["length_m"], 25)
        self.assertEqual(d["findings"][0]["evidence"], "Seen by Ben")
        self.assertIn("1 photo(s) are not in the files", said)
        self.assertIn("Two wells", (self.dir / "out" / "checklist-answers.md").read_text())
        self.assertNotIn("not used in the survey", self.run_it("survey_report.py", "out/survey.json", "r.docx"))
        self.run_it("form_to_survey.py", "0.json", "out", ok=False)

    def test_parts_and_wrong_file(self):
        _, said = self.convert(form("Ana", [], part=1, parts=2))
        self.assertIn("only 1 of 2", said)
        (self.dir / "x.json").write_text('{"form": 1}')
        self.assertIn("not a file from the survey form", self.run_it("form_to_survey.py", "x.json", "o2", ok=False))


if __name__ == "__main__":
    unittest.main()
