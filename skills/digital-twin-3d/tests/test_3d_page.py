"""Run: python3 -m unittest discover -s tests   (from the skill folder)"""
import json
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import build_3d_page as page  # noqa: E402

L_ROOM = [[0, 0], [10, 0], [10, 3], [3, 3], [3, 10], [0, 10]]


class Page(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = pathlib.Path(t.name)

    def build(self, data, readings=None, ok=True):
        src, out = self.dir / "survey.json", self.dir / "page.html"
        src.write_text(json.dumps(data) if isinstance(data, dict) else pathlib.Path(data).read_text(encoding="utf-8"), encoding="utf-8")
        args = [sys.executable, str(SCRIPTS / "build_3d_page.py"), str(src), "-o", str(out)]
        if readings is not None:
            (self.dir / "r.csv").write_text(readings, encoding="utf-8")
            args += ["--readings", str(self.dir / "r.csv")]
        r = subprocess.run(args, capture_output=True, text=True)
        self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr)
        if not ok:
            return r.stderr
        self.stdout, self.html = r.stdout, out.read_text(encoding="utf-8")
        return json.loads(re.search(r'id="model">(.*?)</script>', self.html, re.S).group(1))

    def survey(self, **extra):
        return {"project": {"name": "T"}, "floors": [{"id": "G", "height_m": 4}], "zones": [{"id": "Z", "floor": "G", "polygon": L_ROOM}], **extra}

    def test_no_live_connection(self):
        self.build(self.survey(devices=[{"tag": "M1", "zone": "Z", "protocol": "MQTT"}]))
        self.assertIn("This page has no live connection", self.html)
        self.assertIn('<div id="badge">Survey data, not live</div>', self.html)
        self.assertIn("connect-src 'none'", self.html)
        self.assertFalse(re.findall(r"\bfetch\(|WebSocket|XMLHttpRequest|EventSource|sendBeacon", self.html))

    def test_site_types(self):
        for name in ("factory", "office-tower"):
            m = self.build(HERE / "files" / f"{name}.json")
            self.assertFalse([n for n in m["notes"] if "outside" in n or "overlap" in n], name)
            self.assertTrue(all(i["floor"] for i in m["equipment"] + m["points"]), name)

    def test_items_stay_inside_an_l_shaped_room(self):
        m = self.build(self.survey(assets=[{"tag": f"P{i}", "type": "pump", "zone": "Z"} for i in range(12)]))
        spots = [(e["x"], e["y"]) for e in m["equipment"]]
        self.assertTrue(all(page.wall_distance(L_ROOM, *s) > 0 for s in spots))
        self.assertEqual(len(set(spots)), 12)
        self.assertTrue(all(e["approx"] for e in m["equipment"]))
        self.assertGreater(page.wall_distance(L_ROOM, m["zones"][0]["cx"], m["zones"][0]["cy"]), 0)

    def test_position_in_the_notch_is_reported(self):
        m = self.build(self.survey(assets=[{"tag": "P1", "zone": "Z", "x": 8, "y": 8, "z": 0, "size_m": [1, 1, 1]}]))
        self.assertTrue(any("P1" in n and "outside" in n for n in m["notes"]))
        self.assertEqual((m["equipment"][0]["x"], m["equipment"][0]["approx"]), (8, []))

    def test_room_fits_in_the_notch_without_an_overlap(self):
        data = self.survey()
        data["zones"].append({"id": "N", "floor": "G", "x": 3, "y": 3, "length_m": 7, "width_m": 7})
        self.assertFalse(any("overlap" in n for n in self.build(data)["notes"]))
        data["zones"][1]["x"] = 2
        self.assertTrue(any("overlap" in n for n in self.build(data)["notes"]))

    def test_bad_polygons_stop(self):
        for poly in ([[0, 0], [1, 1]], [[0, 0], [4, 4], [4, 0], [0, 4]], [[0, 0], [1, 0], [2, 0]], "x"):
            data = self.survey()
            data["zones"][0]["polygon"] = poly
            self.assertIn("polygon", self.build(data, ok=False))

    def test_unmeasured_floor_uses_the_nearest_outline(self):
        data = self.survey()
        data["floors"].append({"id": "F1"})
        data["zones"] += [{"id": "A", "floor": "F1"}, {"id": "B", "floor": "F1"}]
        m = self.build(data)
        self.assertEqual([(z["x"], z["w"], z["d"], z["approx"]) for z in m["zones"][1:]], [(0, 5, 10, True), (5, 5, 10, True)])

    def test_asset_that_must_not_be_connected(self):
        m = self.build(self.survey(assets=[{"tag": "FP", "zone": "Z", "monitor": False}, {"tag": "P", "zone": "Z"}]))
        self.assertIn("not to be connected", str(m["equipment"][0]["details"]))
        self.assertEqual(m["equipment"][1]["details"], [])

    def test_buildings_stand_side_by_side(self):
        data = self.survey(assets=[{"tag": "P1", "type": "pump", "zone": "B1"}])
        data["floors"] = [{"id": "G", "building": "Main", "height_m": 4}, {"id": "F1", "building": "Main", "height_m": 4}, {"id": "P", "building": "Plant", "height_m": 5}]
        data["zones"] += [{"id": "A1", "floor": "F1"}, {"id": "B1", "floor": "P"}]
        m = self.build(data)
        f = {x["id"]: x for x in m["floors"]}
        self.assertEqual([f[i]["elev"] for i in ("G", "F1", "P")], [0, 4, 0])
        self.assertEqual([f[i]["level"] for i in ("G", "F1", "P")], [0, 1, 0])
        self.assertEqual(f["G"]["dx"], 0)
        self.assertGreater(f["P"]["dx"] + f["P"]["x"], 10)
        self.assertEqual(next(z for z in m["zones"] if z["id"] == "B1")["w"], page.ROOM[0])  # not the outline of the other building
        self.assertTrue(any("Plant" in n and "beside" in n for n in m["notes"]))

    def test_buildings_with_measured_places_stay_there(self):
        data = self.survey()
        data["floors"] = [{"id": "G", "building": "Main"}, {"id": "P", "building": "Plant"}]
        data["zones"].append({"id": "B1", "floor": "P", "x": 30, "y": 0, "length_m": 5, "width_m": 5})
        self.assertEqual([f["dx"] for f in self.build(data)["floors"]], [0, 0])

    def test_mezzanine_stays_inside_its_floor(self):
        data = self.survey()
        data["floors"] = [{"id": "G", "height_m": 6}, {"id": "M", "mezzanine_of": "G"}, {"id": "F1", "height_m": 4}]
        data["zones"] += [{"id": "MZ", "floor": "M"}, {"id": "T", "floor": "F1"}]
        f = {x["id"]: x for x in self.build(data)["floors"]}
        self.assertEqual(f["F1"]["elev"], 6)
        self.assertTrue(0 < f["M"]["elev"] and f["M"]["elev"] + f["M"]["h"] <= 6.001)
        self.assertEqual((f["M"]["level"], f["F1"]["level"]), (0, 1))

    def test_written_size_against_drawn_shape(self):
        data = self.survey()
        data["zones"][0].update(length_m=10, width_m=10.5)
        self.assertFalse(any("written size" in n for n in self.build(data)["notes"]))
        data["zones"][0]["width_m"] = 6
        self.assertTrue(any("written size" in n for n in self.build(data)["notes"]))

    def test_calculated_and_replaced_meters(self):
        m = self.build(self.survey(devices=[
            {"tag": "OLD", "zone": "Z", "status": "existing", "system": "water"}, {"tag": "NEW", "zone": "Z", "status": "new", "replaces": "OLD", "system": "water"},
            {"tag": "SUM", "zone": "Z", "status": "new", "source": "calculated", "formula": "NEW", "system": "water"}]))
        self.assertEqual([p["id"] for p in m["points"]], ["OLD", "NEW"])
        self.assertIn("replaced by NEW", str(m["points"][0]["details"]))

    def test_shapes(self):
        for row, shape in (({"type": "pump_panel"}, "cabinet"), ({"name": "Chilled water pump 2"}, "pump"), ({"type": "ahu"}, "ahu"),
                           ({"name": "Solar panels"}, "solar"), ({"type": "cooling_tower"}, "cooling_tower"), ({"name": "RO plant"}, "vessels"),
                           ({"name": "Product scale"}, "box"), ({"type": "oxygen_generator"}, "vessels"), ({"name": "Diesel generator"}, "generator"), ({"name": "Oxygen manifold"}, "manifold"),
                           ({"name": "Evaporative condenser 1"}, "evap_condenser"), ({"name": "Ammonia receiver"}, "receiver"), ({"type": "silo"}, "silo"), ({"type": "pipe", "name": "CHW pump header"}, "pipe"),
                           ({"name": "Cold room evaporator"}, "unit_cooler"), ({"name": "Milk pasteuriser"}, "pasteuriser"),  ({"type": "tanks"}, "tank")):
            self.assertEqual(page.equipment_shape(row)[0], shape, row)

    def test_viewer_draws_every_shape(self):
        viewer = (HERE.parent / "assets" / "viewer.template.html").read_text(encoding="utf-8")
        for shape in {c[1] for c in page.CATALOG} | {"box", "tank_box"}:
            self.assertRegex(viewer, rf"\n  {shape}: \(b, c, L, D, H\)")

    def test_readings(self):
        data = self.survey(devices=[{"tag": "D", "zone": "Z", "status": "new"}], points=[{"tag": "D.T", "device": "D", "signal": "AI"}])
        m = self.build(data, "\ufeffTimestamp;Point;Value\n2026-01-01;D.T;21\n2026-01-02;D.T;0\n2026-01-02;XX;1\n2026-01-03;D.T;\n")
        self.assertEqual(m["readings"]["rows"], [["D.T", "21", "2026-01-01", ""], ["D.T", "0", "2026-01-02", ""]])
        self.assertIn("XX", self.stdout)
        self.assertIn("tag", self.build(data, "a,b\n1,2\n", ok=False))
        self.assertIsNone(self.build(data)["readings"])

    def test_survey_text_cannot_become_markup(self):
        data = self.survey()
        data["project"]["name"] = "</script><img src=x onerror=alert(1)>__MODEL__"
        self.assertEqual(self.build(data)["site"]["name"], data["project"]["name"])
        self.assertNotIn("<img src=x", self.html)


if __name__ == "__main__":
    unittest.main()
