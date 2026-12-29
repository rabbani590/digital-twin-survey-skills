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

    def test_room_photo_is_shown(self):
        (self.dir / "photos").mkdir()
        Image.new("RGB", (40, 30), "red").save(self.dir / "photos" / "room.png")
        Image.new("RGB", (40, 30), "red").save(self.dir / "room.jpg")  # an upright copy with another ending
        self.survey["zones"][0]["photos"] = [{"file": "room.jpg", "caption": "Seen from the door"}]
        r = self.build()
        self.assertNotIn("photos are not used", r.stderr)
        self.assertIn("Z: Seen from the door", text(self.dir / "r.docx"))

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

    def test_feeder_meter_never_shows_the_main_breaker(self):
        def em(tag, spec, asset="MP-1", **k):
            return {"tag": tag, "description": "Energy meter", "system": "electrical", "spec": spec, "asset": asset, "zone": "Z",
                    "status": "new", "purpose": "Track use", "priority": "high", **k}
        self.survey["assets"] = [{"tag": "MP-1", "zone": "Z", "breaker_a": 1250}, {"tag": "CH-1", "zone": "Z", "breaker_a": 320, "pipe_dn_mm": 80},
                                 {"tag": "MP-2", "zone": "Z", "breaker_a": 900}]
        self.survey["devices"] = [em("EM-1", "200 A circuit, Modbus RTU"), em("EM-2", "CT 150/5 A, 100A MCCB"), em("EM-3", "Class 0.5, 5 A CT input"),
                                  em("EM-4", "Modbus RTU", "CH-1"), em("EM-5", "For an outgoing feeder", "MP-2")]
        r = self.build()
        rows = next(t for t in Document(self.dir / "r.docx").tables if "Pipe or breaker" in [c.text for c in t.rows[0].cells]).rows[1:]
        self.assertEqual({row.cells[1].text: row.cells[5].text for row in rows},
                         {"EM-1": "200 A", "EM-2": "100 A", "EM-3, EM-5": "Not recorded", "EM-4": "320 A"})
        self.assertIn("not recorded: EM-3, EM-5", r.stderr)

    def test_schedule_holds_meters_and_groups_sensors(self):
        self.survey["zones"] = [{"id": f"Z{i}", "floor": "G", "name": f"Hall {i}"} for i in range(30)]
        self.survey["assets"] = []
        self.survey["devices"] = [{"tag": f"TH-{i:02}", "description": "Temperature sensor", "zone": f"Z{i}", "status": "new",
                                   "purpose": f"Watch hall {i}", "priority": "low"} for i in range(30)]
        self.build()
        tables = Document(self.dir / "r.docx").tables
        self.assertNotIn("Metering schedule", text(self.dir / "r.docx"))
        rows = next(t for t in tables if t.rows[0].cells[0].text == "Sensor or device").rows
        self.assertEqual(len(rows), 2)
        self.assertEqual([c.text for c in rows[1].cells][:4], ["Temperature sensor", "G", "30", "TH-00 to TH-29"])
        self.assertIn("and 27 more", rows[1].cells[4].text)

    def test_disagreements_in_other_words_are_found(self):
        def wm(tag, kind, **k):
            return {"tag": tag, "description": kind, "zone": "Z1", "status": "new", "purpose": "Find leaks", "priority": "high", **k}
        self.survey = {
            "project": {"name": "T", "summary": "The plan has 4 water meters and 12 meters of cable. There are 2 hot water meters and 3 water flow meters."},
            "floors": [{"id": "G"}, {"id": "F"}],
            "zones": [{"id": "Z1", "floor": "G", "name": "Room 7"}, {"id": "Z2", "floor": "G", "name": "Blue room 7"}, {"id": "Z3", "floor": "F", "name": "Red room 7"},
                      {"id": "Z4", "floor": "G", "name": "Ward 2"}, {"id": "Z5", "floor": "G", "name": "Ward 2 store"}],
            "assets": [{"tag": "P-1", "zone": "Z1", "pipe_dn_mm": 50}, {"tag": "P-2", "zone": "Z1", "pipe_dn_mm": 40}],
            "devices": [wm("WM-1", "Water flow meter", spec="3 inch", asset="P-1"), wm("WM-2", "Water flow meter", spec='1 1/2" pipe', asset="P-2"),
                        wm("WM-3", "Water flow meter", spec="Size to be clarified"), wm("HM-1", "Hot water flow meter"), wm("HM-2", "Hot water flow meter")]}
        err = self.build().stderr
        self.assertIn("'4 water meters', but the device list has 5 (water flow meter 3, hot water flow meter 2)", err)
        self.assertIn("P-1: more than one pipe size, DN50 (P-1) and 3 inch, which is DN80 (WM-1)", err)
        self.assertIn("WM-3 still holds a working note: 'to be clarified'", err)
        self.assertIn("'Room 7' and 'Blue room 7' on G may be the same room", err)
        self.assertEqual(err.count("CHECK"), 4, err)

    def test_water_schedule_balance_and_diagram(self):
        """Invented site: a well fills a tank that feeds a kitchen and a garden. The garden line has no meter."""
        def pipe(tag, name, source, **k):
            return {"tag": tag, "name": name, "type": "pipe", "system": "water", "zone": "Z", "fed_by": source, **k}
        self.survey["assets"] = [{"tag": "BW", "name": "Borewell", "system": "water", "zone": "Z"}, {"tag": "TK", "name": "Roof tank", "system": "water", "zone": "Z", "fed_by": "BW"},
                                 pipe("L-1", "Kitchen line", "TK", pipe_dn_mm=40, pipe_material="CPVC"), pipe("L-2", "Garden line", "TK")]
        base = {"description": "Water meter", "system": "water", "zone": "Z", "purpose": "Balance", "priority": "high"}
        self.survey["devices"] = [{**base, "tag": "M-1", "asset": "TK", "status": "new", "spec": "DN50 inlet"}, {**base, "tag": "M-OLD", "asset": "L-1", "status": "existing", "spec": "dial only"},
                                  {**base, "tag": "M-2", "asset": "L-1", "status": "new", "replaces": "M-OLD"}, {**base, "tag": "M-3", "source": "calculated", "formula": "M-1 minus M-2"},
                                  {**base, "tag": "M-4", "covered_by": "M-1"}, {**base, "tag": "M-5", "asset": "BW", "status": "existing", "action": "integrate_or_replace"}]
        self.build()
        d, t = Document(self.dir / "r.docx"), text(self.dir / "r.docx")
        for want in ("Replace M-OLD: Water meter", "DN40, CPVC", "Calculated: M-1 minus M-2", "Covered by M-1", "Integrate, or replace if it has no output",
                     "Water flow and balance", "No: L-2 not metered", "Total: 5 measuring points", "Monitoring only"):
            self.assertIn(want, t)
        self.assertEqual(sum("image" in r.reltype for r in d.part.rels.values()), 1)
        first = next(x for x in d.tables if x.rows[0].cells[1].text == "Asset")
        self.assertNotIn("Kitchen line", " ".join(c.text for r in first.rows for c in r.cells))  # a pipe is not equipment

    def test_room_schedule_and_pressure_question(self):
        self.survey["project"]["site_type"] = "hospital"
        self.survey["zones"] = [{"id": "A", "floor": "G", "name": "Isolation room 1"}, {"id": "B", "floor": "G", "name": "Operating room 1"}]
        aq = {"system": "air_quality", "status": "new", "purpose": "Safe air", "priority": "high"}
        self.survey["assets"] = []
        self.survey["devices"] = [{**aq, "tag": "AQ-1", "description": "Air quality sensor", "spec": "CO2", "zone": "A"}, {**aq, "tag": "AQ-2", "description": "Air quality sensor", "spec": "CO2", "zone": "B"},
                                  {**aq, "tag": "DP-1", "description": "Negative pressure DP sensor", "zone": "A"}]
        r = self.build()
        rows = [[c.text for c in row.cells] for t in Document(self.dir / "r.docx").tables for row in t.rows]
        self.assertIn(["Isolation room 1", "G", "1", "-", "1", "2", "AQ-1, DP-1"], rows)
        self.assertIn(["Total", "2 rooms", "2", "-", "1", "3", "-"], rows)
        self.assertIn("set pressure direction, since only air quality is measured: Operating room 1", r.stderr)

    def test_plant_chapters_boundaries_and_ammonia(self):
        self.survey["project"]["summary"] = "There are 3 compressors. The system will automatically start the fans."
        self.survey["assets"] = [{"tag": t, "name": "Ammonia compressor", "system": "other", "zone": "Z", "group": g, "rating": "50 TR"} for t, g in (("C-1", "Plant A"), ("C-2", "Plant B"))]
        em = {"description": "Energy meter", "system": "electrical", "spec": "100 A circuit", "zone": "Z", "status": "existing"}
        self.survey["devices"] = [{**em, "tag": "E-1", "notes": "Feeds C-2"}, {**em, "tag": "E-2", "notes": "Feeds C-1"}, {**em, "tag": "E-3", "asset": "C-1"}, {**em, "tag": "E-4", "asset": "C-1", "status": "new", "purpose": "x", "priority": "low"}]
        self.survey["boundaries"] = [{"id": "A", "name": "Plant A", "includes": ["C-1"], "meters": ["E-1"]}, {"id": "B", "name": "Plant B", "includes": ["C-2"], "meters": ["E-2"]}]
        err, t = self.build().stderr, text(self.dir / "r.docx")
        self.assertEqual(err.count("may be swapped"), 2)
        for want in ("'3 compressors', but the asset list has 2", "speaks of automatic control", "nothing is recorded about leak detectors", "without suction and condensing temperature", "C-1 already has E-3, and E-4 is new"):
            self.assertIn(want, err)
        for want in ("Plant A\nEquipment", "Energy boundaries", "measured by E-1"):
            self.assertIn(want, t)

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
            for site, wants in (("Airport", ("escort", "Baggage hall", "Airfield lighting vault", "bonded", "Energy boundary")), ("commercial building", ("landlord", "Rising mains")),
                                ("office tower", ("Vacant", "Rising mains")), ("mixed use", ("landlord", "Shared plant")), ("shopping mall", ("Anchor stores",))):
                run("survey_checklist.py", out, "--site", site)
                for want in wants:
                    self.assertIn(want.lower(), text(out).lower(), (site, want))
            run("survey_checklist.py", out, "--site", "Space port")
            self.assertIn("Questions for the site contact", text(out))

    def test_source_marks_exist(self):
        import re
        refs = SCRIPTS.parent / "references"
        used = set(re.findall(r"\[(S\d+)\]", (refs / "survey-checklist.md").read_text(encoding="utf-8")))
        listed = set(re.findall(r"^\| (S\d+) \|", (refs / "sources.md").read_text(encoding="utf-8"), re.M))
        self.assertEqual(used, listed)


class GapCheck(unittest.TestCase):
    def test_what_did_we_miss(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey, out = pathlib.Path(tmp, "s.json"), pathlib.Path(tmp, "walk.docx")
            pump = {"type": "pump", "system": "water", "zone": "Z", "rating": "5 kW"}
            data = {"project": {"name": "T", "site_type": "real_estate", "site_subtype": "Hotel"}, "floors": [{"id": "G", "name": "Ground"}, {"id": "R", "name": "Roof"}],
                    "zones": [{"id": "Z", "floor": "G", "name": "Pump room", "length_m": 5, "width_m": 4}],
                    "assets": [{"tag": "P-1", "name": "Pump 1", **pump}, {"tag": "P-2", "name": "Pump 2", **pump},
                               {"tag": "P-3", "name": "Fire pump", **pump, "monitor": False},
                               {"tag": "P-4", "name": "Full pump", **pump, "monitor": True, "make": "A", "model": "B", "condition": "good", "photos": [{"file": "a.jpg"}], "integration": "Modbus"}],
                    "devices": [{"tag": "WM-1", "description": "Water meter", "spec": "Pulse", "system": "water", "zone": "Z", "status": "new"},
                                {"tag": "SUM", "description": "Total", "source": "calculated"}]}
            survey.write_text(json.dumps(data))
            script = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "gap_check.py"
            r = subprocess.run([sys.executable, str(script), str(survey), str(out)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("P-1, P-2 Pump: starter or drive", r.stdout)
            self.assertRegex(r.stdout, r"WM-1 Water meter: cable route.*pipe outside diameter.*straight pipe")
            self.assertIn("Nothing is recorded on: Roof", r.stdout)
            self.assertIn("laundry", r.stdout)
            for quiet in ("P-3", "P-4 Full", "SUM"):
                self.assertNotIn(quiet, r.stdout)
            self.assertTrue(out.exists())


if __name__ == "__main__":
    unittest.main()
