"""Run: python3 -m unittest discover -s tests   (from the skill folder). Uses drawn pictures and made-up data."""
import csv
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / "scripts"


class Photos(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = pathlib.Path(t.name)

    def run_it(self, script, *args, ok=True):
        r = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], capture_output=True, text=True, cwd=self.dir)
        self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def picture(self, name, text="PUMP 5.5 kW", size=(1200, 800), colour="white", gps=False):
        img = Image.new("RGB", size, colour)
        d = ImageDraw.Draw(img)
        for i in range(30):
            d.text((40 + 13 * i % 700, 20 + 25 * i), f"{text} {i}", fill="black", font_size=30)
        exif = Image.Exif()
        if gps:
            exif.get_ifd(0x8825)[2] = (1.0, 2.0, 3.0)
            exif[0x0112] = 6  # turned
        (self.dir / "photos").mkdir(exist_ok=True)
        img.save(self.dir / "photos" / name, exif=exif)

    def test_sheet(self):
        self.picture("a.jpg", gps=True)
        self.picture("b.jpg", gps=True)
        Image.new("RGB", (1200, 800), (10, 10, 10)).save(self.dir / "photos" / "dark.jpg")
        (self.dir / "photos" / "broken.jpg").write_text("no picture")
        text = self.run_it("photo_sheet.py", "photos", "work")
        for word in ("3 photos", "dark", "like a.jpg", "UNREAD  broken.jpg"):
            self.assertIn(word, text)
        with Image.open(self.dir / "work/copies/a.jpg") as img:
            self.assertFalse(dict(img.getexif()))
            self.assertGreater(img.height, img.width)  # upright
        self.assertTrue((self.dir / "work/sheet-01.jpg").exists())

    def read(self, path):
        with path.open(encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))

    def test_second_run_keeps_what_was_read(self):
        self.picture("a.jpg")
        self.run_it("photo_sheet.py", "photos", "work")
        f = self.dir / "work/photos.csv"
        rows = self.read(f)
        rows[0]["make"] = "Make A"
        with f.open("w", newline="", encoding="utf-8-sig") as h:
            w = csv.DictWriter(h, rows[0])
            w.writeheader()
            w.writerows(rows)
        self.picture("c.jpg", text="other", size=(800, 1200))
        self.run_it("photo_sheet.py", "photos", "work")
        self.assertEqual([r["make"] for r in self.read(f)], ["Make A", ""])

    def rows(self, *rows):
        (self.dir / "work").mkdir(exist_ok=True)
        cols = sorted({k for r in rows for k in r})
        with (self.dir / "work/photos.csv").open("w", newline="", encoding="utf-8") as h:
            w = csv.DictWriter(h, cols)
            w.writeheader()
            w.writerows(rows)

    def test_merge(self):
        survey = {"project": {"name": "T"}, "floors": [{"id": "G"}], "zones": [{"id": "Z", "floor": "G", "name": "Pump room"}],
                  "assets": [{"tag": "P-01", "name": "Pump", "system": "water", "zone": "Z", "make": "Make A", "rating": "5.5 kW"}]}
        (self.dir / "survey.json").write_text(json.dumps(survey))
        self.rows({"file": "copies/1.jpg", "shows": "nameplate", "tag": "P-01", "make": "MAKE-A", "model": "X1", "rating": "7.5 kW"},
                  {"file": "copies/2.jpg", "shows": "meter", "name": "Water meter", "system": "water", "zone": "Pump room", "reading": "120 m³", "display": "dead", "unclear": "model: last digit"},
                  {"file": "copies/3.jpg", "shows": "equipment", "type": "pump", "zone": "Roof plant", "private": "yes", "finding": "Leak at the seal"},
                  {"file": "copies/4.jpg"}, {"file": "copies/5.jpg", "shows": "skip"})
        text = self.run_it("photos_to_survey.py", "work/photos.csv", "new.json", "--survey", "survey.json", "--list", "list.xlsx")
        got = json.loads((self.dir / "new.json").read_text(encoding="utf-8"))
        a = {x["tag"]: x for x in got["assets"]}
        self.assertEqual((a["P-01"]["model"], a["P-01"]["rating"]), ("X1", "5.5 kW"))  # filled, and not overwritten
        gaps = " ".join(g["item"] for g in got["gaps"])
        self.assertIn("'5.5 kW' in the survey, but '7.5 kW'", gaps)
        self.assertIn("last digit", gaps)
        self.assertNotIn("MAKE-A", gaps)
        self.assertEqual(a["P-01"]["photos"][0]["file"], "work/copies/1.jpg")
        meter = got["devices"][0]
        self.assertEqual((meter["tag"], meter["status"], meter["zone"], meter["existing_condition"]), ("MT-01", "existing", "Z", "Display dead on the photo"))
        self.assertNotIn("photos", a["P-02"])
        self.assertNotIn("photos", got["findings"][0])
        self.assertIn("1 photo(s) have no 'shows'", text)
        self.assertTrue((self.dir / "list.xlsx").exists())

    def test_new_survey_and_bad_values(self):
        self.rows({"file": "copies/1.jpg", "shows": "panel", "name": "Main panel", "zone": "LV room"})
        self.run_it("photos_to_survey.py", "work/photos.csv", "new.json", "--name", "Example Mill")
        got = json.loads((self.dir / "new.json").read_text(encoding="utf-8"))
        self.assertEqual((got["project"]["name"], got["assets"][0]["tag"], got["zones"][0]["name"]), ("Example Mill", "PNL-01", "LV room"))
        self.rows({"file": "copies/1.jpg", "shows": "thing", "system": "gas"})
        text = self.run_it("photos_to_survey.py", "work/photos.csv", "new.json", ok=False)
        self.assertIn("shows must be", text)
        self.assertIn("system must be", text)


if __name__ == "__main__":
    unittest.main()
