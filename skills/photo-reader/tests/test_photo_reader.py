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
        self.picture("b.jpg", gps=True, size=(1210, 806))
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

    def photo(self, name, seed, size=(1200, 800)):
        """A made-up scene that differs with each seed."""
        import random
        rnd = random.Random(seed)
        img = Image.new("RGB", size, "white")
        d = ImageDraw.Draw(img)
        for _ in range(60):
            x, y = rnd.randrange(size[0]), rnd.randrange(size[1])
            d.rectangle((x, y, x + rnd.randrange(40, 300), y + rnd.randrange(40, 300)), fill=tuple(rnd.randrange(256) for _ in range(3)))
        path = self.dir / "photos" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        img.save(path)
        return img

    def save(self, rows):
        with (self.dir / "work/photos.csv").open("w", newline="", encoding="utf-8-sig") as h:
            w = csv.DictWriter(h, list(rows[0]))
            w.writeheader()
            w.writerows(rows)

    def test_repeats_order_and_names(self):
        for n in (1, 2, 10):
            self.photo(f"IMG_{n}.jpg", n)
        self.photo("IMG_1.png", 77)  # another photo with the same stem
        (self.dir / "photos/z copy.jpg").write_bytes((self.dir / "photos/IMG_2.jpg").read_bytes())
        with Image.open(self.dir / "photos/IMG_10.jpg") as img:  # resaved smaller and lighter
            img.resize((900, 600)).point(lambda v: min(255, v + 12)).save(self.dir / "photos/zz.jpg", quality=60)
        text = self.run_it("photo_sheet.py", "photos", "work")
        rows = self.read(self.dir / "work/photos.csv")
        self.assertEqual([r["original"] for r in rows], ["IMG_1.jpg", "IMG_1.png", "IMG_2.jpg", "IMG_10.jpg", "z copy.jpg", "zz.jpg"])
        self.assertEqual(len({r["file"] for r in rows}), 6)
        self.assertEqual([r["same_as"] for r in rows], ["", "", "", "", "copies/IMG_2.jpg", ""])  # alike is only a hint
        self.assertIn("SAME?   copies/zz.jpg looks like IMG_10.jpg", text)
        self.assertEqual(text.count("SAME?"), 1)

    def test_second_run_is_safe(self):
        self.photo("1.jpg", 1)
        self.photo("2.jpg", 2)
        self.run_it("photo_sheet.py", "photos", "work")
        rows = self.read(self.dir / "work/photos.csv")
        rows[0].update(shows="nameplate", make="Make A")
        rows[1].update(shows="meter", tag="M-1")
        self.save([rows[0], rows[1], {**rows[1], "tag": "M-2"}])  # two meters on one photo
        (self.dir / "photos/2.jpg").rename(self.dir / "photos/renamed.jpg")
        self.photo("1.jpg", 9)  # a new photo under a used name
        text = self.run_it("photo_sheet.py", "photos", "work")
        rows = self.read(self.dir / "work/photos.csv")
        self.assertEqual([(r["original"], r["tag"], r["make"]) for r in rows], [("1.jpg", "", ""), ("renamed.jpg", "M-1", ""), ("renamed.jpg", "M-2", "")])
        self.assertIn("CHANGED 1.jpg", text)
        self.assertIn("Make A", (self.dir / "work/photos-before.csv").read_text(encoding="utf-8-sig"))

    def test_tags_from_names(self):
        self.photo("Pump room/P-01_plate.jpg", 1)
        self.photo("Pump room/P-011.jpg", 2)
        (self.dir / "s.json").write_text(json.dumps({"floors": [{"id": "G"}], "zones": [{"id": "Z1", "floor": "G", "name": "Pump room"}], "assets": [{"tag": "P-01", "zone": "Z1"}]}))
        self.run_it("photo_sheet.py", "photos", "work", "--survey", "s.json")
        self.assertEqual({(r["original"][-10:], r["tag"], r["zone"]) for r in self.read(self.dir / "work/photos.csv")}, {("_plate.jpg", "P-01", "Z1"), ("/P-011.jpg", "", "Z1")})

    def test_zoom(self):
        self.photo("a.jpg", 1)
        self.run_it("photo_zoom.py", "photos/a.jpg", "part.png", "--box", "0.5,0.5,0.75,0.75", "--turn", "10", "--contrast")
        with Image.open(self.dir / "part.png") as img:
            self.assertGreater(max(img.size), 1500)
        self.run_it("photo_zoom.py", "photos/a.jpg", "part.png", "--box", "0.5,0.5,0.4,0.75", ok=False)
        self.run_it("photo_zoom.py", "photos/a.jpg", "photos/a.jpg", ok=False)

    def merge(self, *rows, extra=()):
        self.rows(*rows)
        text = self.run_it("photos_to_survey.py", "work/photos.csv", "new.json", *extra)
        return text, json.loads((self.dir / "new.json").read_text(encoding="utf-8"))

    def test_low_confidence_is_held_back(self):
        text, got = self.merge({"file": "1.jpg", "shows": "nameplate", "tag": "P-01", "type": "water_pump", "make": "Make A", "model": "X18", "serial": "SN12?4", "rating": "5.5 kW", "confidence": "high; model=low; rating=medium"},
                               {"file": "2.jpg", "shows": "nameplate", "tag": "P-02", "make": "Make B", "confidence": "high; tag=low", "finding": "Bare wires", "priority": "high"})
        pump, = got["assets"]
        self.assertEqual((pump["make"], pump["rating"]), ("Make A", "5.5 kW"))
        self.assertNotIn("model", pump)
        self.assertNotIn("serial", pump)
        self.assertEqual({k: v["confidence"] for k, v in pump["photo_values"].items()}, {"make": "high", "rating": "medium", "type": "high"})
        gaps = " ".join(g["item"] for g in got["gaps"])
        for words in ("model was read as 'X18'", "'SN12?4'", "may show P-02", "not yet confirmed: 1 on P-01"):
            self.assertIn(words, gaps)
        self.assertEqual((got["findings"][0]["priority"], got["findings"][0]["location"]), ("high", "Place not recorded"))  # a danger is kept, the doubtful tag is not
        self.assertIn("2 value(s) held back and 1 used but not confirmed", text)

    def test_rating_checks(self):
        sys.path.insert(0, str(SCRIPTS))
        import photo_common as pc
        for good in ("5.5 kW 415 V 10.5 A 50 Hz 2900 rpm", "400/690 V 28/16 A 15 kW cos φ 0.85", "0.37 kW 230 V 2.6 A 1 ph", "1000 kVA 11000/433 V 52.5/1333 A", "7.5 kW / 10 HP",
                     "630 A", "350 kW cooling, 110 kW input 415 V 190 A", "11 kV", "24 V DC 2 A 5 kW", "", "11,000 V 1,000 kVA 52.5 A", "DN50", "5,5 kW 400 V 10,6 A"):
            self.assertEqual(pc.rating_doubts(good), [], good)
        for bad in ("55 kW 415 V 10.5 A", "5.5 kW 415 V 105 A", "7.5 kW / 15 HP", "100 kVA 11000/433 V 52.5/1333 A", "5.5 kW 50 Hz 2200 rpm"):
            self.assertTrue(pc.rating_doubts(bad), bad)
        row = {"rating": "55 kW 415 V 10.5 A", "confidence": "high"}
        self.assertEqual(pc.judge(row, "rating")[0], "low")
        self.assertEqual(pc.judge({**row, "checked": "rating"}, "rating")[0], "high")
        self.assertEqual(pc.judge({"model": "X1", "confidence": "high", "quality": "maybe blurred"}, "model")[0], "medium")
        self.assertEqual(pc.judge({"reading": "1204", "confidence": "high"}, "reading")[0], "medium")

    def test_serials_and_conflicts(self):
        base = {"shows": "nameplate", "type": "water_pump", "confidence": "high"}
        _, got = self.merge({**base, "file": "1.jpg", "make": "Make A", "serial": "SN-1234"}, {**base, "file": "2.jpg", "serial": "sn1234", "rating": "5.5 kW"},
                            {**base, "file": "3.jpg", "tag": "P-07", "serial": "SN-9999", "model": "M1"}, {**base, "file": "4.jpg", "tag": "P-08", "serial": "SN-9999"},
                            {**base, "file": "5.jpg", "tag": "P-07", "model": "M2"},
                            {**base, "file": "6.jpg", "same_as": "1.jpg", "make": "Wrong"})
        tags = {a["tag"]: a for a in got["assets"]}
        self.assertEqual(set(tags), {"P-01", "P-07", "P-08"})
        self.assertEqual((tags["P-01"]["make"], tags["P-01"]["rating"], len(tags["P-01"]["photos"])), ("Make A", "5.5 kW", 2))
        self.assertNotIn("model", tags["P-07"])  # equal confidence, different values: neither is used
        gaps = " ".join(g["item"] for g in got["gaps"])
        self.assertIn("P-07 and P-08 have the same serial number", gaps)
        self.assertIn("different values for model", gaps)
        self.assertEqual([r["tag"] for r in self.read(self.dir / "work/photos.csv")][:2], ["P-01", "P-01"])  # the next run keeps the tags

    def test_one_machine_on_two_photos_is_pointed_out(self):
        wide = {"file": "1.jpg", "shows": "equipment", "type": "chiller", "make": "Make A", "zone": "Roof", "confidence": "high", "unclear": "serial: too small"}
        plate = {**wide, "file": "2.jpg", "shows": "nameplate", "serial": "SN-1234", "unclear": ""}
        text, got = self.merge(wide, plate)
        self.assertIn("SAME?   CH-01, CH-02", text)
        again = self.run_it("photos_to_survey.py", "work/photos.csv", "new.json")  # still said when the tags are in the list
        self.assertIn("SAME?   CH-01, CH-02", again)
        text, got = self.merge({**wide, "tag": "CH-01"}, {**plate, "tag": "CH-01"})
        self.assertNotIn("SAME?", text)
        self.assertEqual(len(got["assets"]), 1)
        self.assertNotIn("too small", " ".join(g["item"] for g in got["gaps"]))  # the other photo shows it
        self.assertIn("0 value(s) to check", self.run_it("photo_check.py", "work/photos.csv", "check.xlsx"))
        text, _ = self.merge(wide, {**wide, "name": "second"})
        self.assertNotIn("SAME?", text)  # two machines on one photo
        text, _ = self.merge({**wide, "serial": "SN-7777"}, plate)
        self.assertNotIn("SAME?", text)

    def test_merging_twice_adds_nothing(self):
        rows = ({"file": "1.jpg", "shows": "meter", "type": "energy_meter", "reading": "12 kWh", "output": "RS485 terminals", "rating": "415 V, 5 W", "finding": "Loose cover", "zone": "LV room", "confidence": "high"},
                {"file": "2.jpg", "shows": "room", "floor": "First floor", "zone": "LV room"}, {"file": "3.jpg", "shows": "room", "floor": "Ground floor", "zone": "LV room"})
        _, one = self.merge(*rows)
        self.assertEqual((one["devices"][0]["tag"], one["devices"][0]["power_w"]), ("EM-01", 5))
        self.assertEqual(sorted(len(z.get("photos", [])) for z in one["zones"]), [0, 1, 1])
        self.run_it("photos_to_survey.py", "work/photos.csv", "again.json", "--survey", "new.json")
        two = json.loads((self.dir / "again.json").read_text(encoding="utf-8"))
        self.assertEqual(one, two)

    def test_check_sheet(self):
        import openpyxl
        self.photo("a.jpg", 1)
        self.photo("b.jpg", 2)
        self.run_it("photo_sheet.py", "photos", "work")
        rows = self.read(self.dir / "work/photos.csv")
        rows[0].update(shows="nameplate", tag="P-01", make="Make A", model="X18", rating="=5 kW", confidence="high; model=low; rating=medium", unclear="serial: worn")
        rows[1].update(shows="nameplate", tag="P-02", model="Y1", serial="77889", confidence="medium; tag=high", private="yes")
        self.save(rows)
        text = self.run_it("photo_check.py", "work/photos.csv", "check.xlsx")
        self.assertIn("5 value(s) to check: 1 low, 3 medium, 1 not readable", text)
        wb = openpyxl.load_workbook(self.dir / "check.xlsx")
        ws = wb["To check"]
        self.assertEqual(len(ws._images), 1)  # the private photo is not shown
        line = {(ws.cell(r, 2).value, ws.cell(r, 4).value): r for r in range(3, ws.max_row + 1)}
        self.assertEqual(ws.cell(line["P-01", "rating"], 5).data_type, "s")
        for key, answer, right in ((("P-01", "model"), "wrong", "X13"), (("P-01", "serial"), None, 4455), (("P-01", "rating"), "correct", None), (("P-02", "model"), "cannot read", None), (("P-02", "serial"), "maybe", None)):
            ws.cell(line[key], 8).value, ws.cell(line[key], 9).value = answer, right
        wb.save(self.dir / "check.xlsx")
        text = self.run_it("photo_check.py", "work/photos.csv", "--answers", "check.xlsx")
        self.assertIn("4 answer(s)", text)
        self.assertIn("'maybe' was not understood", text)
        a, b = self.read(self.dir / "work/photos.csv")
        self.assertEqual((a["model"], a["serial"], a["rating"], a["unclear"], b["model"], b["serial"]), ("X13", "4455", "=5 kW", "", "", "77889"))
        self.assertIn("not readable", b["unclear"])
        text = self.run_it("photo_check.py", "work/photos.csv", "--answers", "check.xlsx")  # an old sheet changes nothing any more
        self.assertIn("Make a new sheet", text)
        self.run_it("photos_to_survey.py", "work/photos.csv", "new.json")
        pump = json.loads((self.dir / "new.json").read_text(encoding="utf-8"))["assets"][0]
        self.assertTrue(pump["photo_values"]["model"]["checked"])

    def test_where_each_photo_went(self):
        import openpyxl
        self.merge({"file": "1.jpg", "shows": "equipment", "tag": "AHU-1", "confidence": "high"}, {"file": "2.jpg", "same_as": "1.jpg"}, {"file": "3.jpg"}, {"file": "4.jpg", "shows": "skip"},
                   {"file": "5.jpg", "shows": "room"}, extra=("--list", "list.xlsx"))
        got = [r[6].value for r in openpyxl.load_workbook(self.dir / "list.xlsx")["Where each photo went"].iter_rows(min_row=2)]
        self.assertEqual(got, ["Photos, AHU-1", "Not used: repeats 1.jpg", "Not used: not read yet", "Not used: skipped by the reader", "Not used: no room or tag written"])

    def test_documents_from_photos(self):
        """Photos to survey to every document: room photos are shown, confidence notes stay with us."""
        import re
        import zipfile
        skills = SCRIPTS.parent.parent
        if not (skills / "full-package").exists():
            self.skipTest("the other skills are not installed")
        for n in (1, 2, 3):
            self.photo(f"{n}.jpg", n)
        self.run_it("photo_sheet.py", "photos", "work")
        rows = self.read(self.dir / "work/photos.csv")
        rows[0].update(shows="nameplate", type="water_pump", name="Transfer pump", make="Make A", serial="SN-556677", rating="5.5 kW 415 V 10.5 A", confidence="medium", zone="Pump room")
        rows[1].update(shows="meter", type="water_meter", name="Water meter", reading="120 m³", confidence="high", zone="Pump room")
        rows[2].update(shows="room", zone="Pump room")
        self.save(rows)
        self.run_it("photos_to_survey.py", "work/photos.csv", "new.json")
        r = subprocess.run([sys.executable, str(skills / "full-package/scripts/make_all.py"), "new.json", "out"], capture_output=True, text=True, cwd=self.dir)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        report = next((self.dir / "out/client").glob("*report.docx"))
        with zipfile.ZipFile(report) as z:
            self.assertEqual(sum(n.startswith("word/media/") for n in z.namelist()), 3)
        for f in (self.dir / "out/client").iterdir():
            if f.suffix == ".html":
                text = f.read_text(encoding="utf-8")
            else:
                with zipfile.ZipFile(f) as z:
                    text = " ".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist() if n.endswith(".xml"))
            for word in ("photo_values", "SN-556677"):
                self.assertNotIn(word, re.sub(r"<[^>]+>", "", text) + text, f.name)

    def test_types_match_the_io_summary(self):
        templates = SCRIPTS.parent.parent / "io-summary/references/point-templates.json"
        if not templates.exists():
            self.skipTest("the IO summary skill is not installed")
        types = json.loads((SCRIPTS.parent / "assets/equipment-types.json").read_text(encoding="utf-8"))["types"]
        self.assertEqual(set(types), set(json.loads(templates.read_text(encoding="utf-8"))["equipment_types"]))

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
        self.rows({"file": "1.jpg", "shows": "thing", "system": "gas", "confidence": "80%", "same_as": "none.jpg"})
        text = self.run_it("photos_to_survey.py", "work/photos.csv", "new.json", ok=False)
        self.assertIn("confidence must be", text)
        self.assertIn("'none.jpg' is not a photo", text)
        self.assertIn("shows must be", text)
        self.assertIn("system must be", text)


if __name__ == "__main__":
    unittest.main()
