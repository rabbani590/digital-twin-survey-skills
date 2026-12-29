"""Run: python3 -m unittest discover -s tests   (from the skill folder)"""
import json
import pathlib
import re
import shutil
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

    def test_like_equipment_stands_in_a_row_without_overlap(self):
        data = self.survey(assets=[{"tag": f"CH{i}", "type": "chiller", "zone": "Z"} for i in range(4)] + [{"tag": "P1", "type": "pump", "zone": "Z", "x": 15, "y": 10}])
        data["zones"] = [{"id": "Z", "floor": "G", "x": 0, "y": 0, "length_m": 30, "width_m": 20}]
        e = self.build(data)["equipment"]
        for i, a in enumerate(e):
            for b in e[i + 1:]:
                self.assertTrue(abs(a["x"] - b["x"]) >= (a["w"] + b["w"]) / 2 or abs(a["y"] - b["y"]) >= (a["d"] + b["d"]) / 2, (a["id"], b["id"]))
        self.assertTrue(len({c["x"] for c in e[:4]}) == 1 or len({c["y"] for c in e[:4]}) == 1)
        self.assertEqual((e[4]["x"], e[4]["y"]), (15, 10))

    def test_cabinets_and_room_sensors_stand_at_a_wall(self):
        m = self.build(self.survey(assets=[{"tag": "DB", "type": "panel", "zone": "Z"}], panels=[{"tag": "GW", "zone": "Z", "status": "new"}], devices=[{"tag": "IAQ", "zone": "Z"}]))
        for e in m["equipment"]:
            self.assertLess(page.wall_distance(L_ROOM, e["x"], e["y"]), .5)
            self.assertGreater(page.wall_distance(L_ROOM, e["x"], e["y"]), 0)
        self.assertLess(page.wall_distance(L_ROOM, m["points"][0]["x"], m["points"][0]["y"]), .2)

    def test_full_room_and_clashing_measurements_are_reported(self):
        data = self.survey(assets=[{"tag": f"CT{i}", "type": "cooling tower", "zone": "Z"} for i in range(6)])
        self.assertTrue(any("no clear space" in n for n in self.build(data)["notes"]))
        box = {"zone": "Z", "x": 1.5, "y": 1.5, "z": 0, "size_m": [1, 1, 1]}
        self.assertTrue(any("A and B" in n and "overlap" in n for n in self.build(self.survey(assets=[{"tag": "A", **box}, {"tag": "B", **box, "x": 2}]))["notes"]))
        self.assertFalse(any("overlap" in n for n in self.build(self.survey(assets=[{"tag": "A", **box}, {"tag": "B", **box, "z": 1}]))["notes"]))

    def test_status_facts_reach_the_page(self):
        m = self.build(self.survey(
            assets=[{"tag": "P1", "zone": "Z", "condition": "poor", "pipe_dn_mm": 80, "photos": [{"file": "private/a.jpg", "caption": "Seal"}]}],
            panels=[{"tag": "GW", "zone": "Z", "status": "new", "connects_to": "PLC"}, {"tag": "PLC", "zone": "Z", "status": "existing"}],
            devices=[{"tag": "OLD", "zone": "Z", "status": "existing"}, {"tag": "NEW", "zone": "Z", "status": "new", "replaces": "OLD", "panel": "GW"},
                     {"tag": "OPT", "zone": "Z", "status": "new", "scope": "optional", "panel": "GW"}],
            points=[{"tag": "N.F", "device": "NEW", "signal": "AI"}, {"tag": "O.F", "device": "OPT", "signal": "AI"}],
            findings=[{"location": "P1", "priority": "high"}, {"location": "P1", "priority": "high", "urgent": False}]))
        asset, gateway, _ = m["equipment"]
        old, new, opt = m["points"]
        self.assertEqual((asset["condition"], gateway["to"], old["replaced_by"], new["replaces"], opt["scope"]), ("poor", "PLC", "NEW", "OLD", "optional"))
        self.assertIn(["Pipe size", "DN 80"], asset["details"])
        self.assertIn(["Photos in survey", "Seal (a.jpg)"], asset["details"])
        self.assertIn(["Signals wired, base scope", "AI 1"], gateway["details"])  # the option is not counted
        self.assertEqual([f["urgent"] for f in m["findings"]], [True, False])

    def test_team_only_fields_stay_out(self):
        m = self.build(self.survey(devices=[{"tag": "M", "zone": "Z", "serial": "SER-1", "address": "10.0.0.9", "power_w": 6, "photo_values": {"model": {"photo": "x.jpg", "confidence": "high"}}}]))
        self.assertNotRegex(json.dumps(m), "SER-1|10.0.0.9|x.jpg")
        self.assertIn(["Power use", "6 W"], m["points"][0]["details"])

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_history_and_old_values(self):
        viewer = (HERE.parent / "assets" / "viewer.template.html").read_text(encoding="utf-8")
        code = viewer[viewer.index("const number = v"):viewer.index("const round = n")]
        script = """
const box = {}, $ = id => box[id] || (box[id] = {options: [{value: "readings"}], setAttribute() {}}), state = {layers: {}, at: null};
const pointOf = {A: {range: "0-10", unit: "bar"}, B: {}, C: {}}; let loaded = {}, loadedFile = ""; const refresh = () => {}, drawInfo = () => {}, requestAnimationFrame = f => f();
""" + code + """
const out = {}, rows = [];
for (let h = 10; h < 24; h++) rows.push(["A", h === 23 ? "11" : "5", `2026-01-01 ${h}:00`, ""]);
for (let h = 10; h < 14; h++) rows.push(["B", "1", `2026-01-01T${h}:00`, ""]);
useReadings(rows.reverse(), "f.csv");
out.end = [latest("A").value, outside(pointOf.A, latest("A")), isOld("A"), isOld("B"), $("badge").textContent];
$("when").value = 3; goTo(3); out.back = [latest("A").value, outside(pointOf.A, latest("A")), isOld("B"), $("badge").textContent];
goTo(0); out.none = latest("C");
useReadings([["A", "1", "01/02/2026", ""], ["A", "2", "02/02/2026", ""]], "g.csv"); out.other = [latest("A").value, $("history").hidden, isOld("A")];
console.log(JSON.stringify(out));"""
        r = subprocess.run(["node", "-e", script], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads(r.stdout)
        self.assertEqual(got["end"], ["11", True, False, True, "Loaded readings, not live · newest 2026-01-01 23:00"])
        self.assertEqual(got["back"][:3], ["5", False, False])
        self.assertIn("not live · history at 2026-01-01", got["back"][3])
        self.assertIsNone(got["none"])
        self.assertEqual(got["other"], ["2", True, False])


if __name__ == "__main__":
    unittest.main()
