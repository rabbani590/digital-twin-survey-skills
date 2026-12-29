"""Run: python3 -m unittest discover -s tests   (from the skill folder)"""
import copy
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

SKILL = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "scripts"))
import architecture as ar  # noqa: E402
import survey_common as sc  # noqa: E402

WORKS = json.loads((SKILL / "tests/files/works.json").read_text(encoding="utf-8"))
BLANK = {"project": {}, "design": {}, **{k: [] for k in sc.LISTS}}


def model(**parts):
    return ar.build({**copy.deepcopy(BLANK), **parts})


def works():
    return ar.build({**copy.deepcopy(BLANK), **copy.deepcopy(WORKS)})


def texts(canvas):
    return " ".join(op[3] for op in canvas.ops if op[0] == "text")


class Model(unittest.TestCase):
    def test_marks(self):
        m = works()
        got = {t: m["nodes"][t]["status"] for t in ("EM-01", "PC-01", "EM-04", "LM-02", "TT-01", "LoRaWAN gateway", "SW-01", "APP-02")}
        self.assertEqual(got, {"EM-01": "existing", "PC-01": "proposed", "EM-04": "replacement", "LM-02": "optional", "TT-01": "confirm",
                               "LoRaWAN gateway": "confirm", "SW-01": "existing", "APP-02": "optional"})

    def test_what_is_left_out(self):
        m = works()
        self.assertFalse({"EM-OLD", "XX-01"} & set(m["nodes"]))
        self.assertEqual(len(m["left_out"]), 2)

    def test_life_safety_is_only_read(self):
        links = {x["from"]: x for x in works()["links"]}
        self.assertFalse(links["IF-FP"]["control"])
        self.assertNotIn("DO", links["IF-FP"]["link"])
        self.assertTrue(links["IF-P01"]["control"])
        self.assertTrue(any("IF-FP.CMD" in c for c in works()["confirm"]))

    def test_converter_and_recorded_network(self):
        to = {}
        for x in works()["links"]:
            to.setdefault(x["from"], []).append(x["to"])
        self.assertEqual(to["WM-01"], ["PC-01"])
        self.assertEqual(to["GW-01"], ["SW-01"])
        self.assertNotIn("Digital twin platform", works()["nodes"])  # the survey names its own platform
        self.assertNotIn("Site network", works()["nodes"])

    def test_nothing_is_invented(self):
        """Without network facts, everything above the panel is marked To confirm, and no protocol or product is named."""
        m = model(panels=[{"tag": "GW-01", "status": "new"}], devices=[{"tag": "T-1", "description": "Sensor", "panel": "GW-01", "status": "new"}])
        extra = [n for n in m["nodes"].values() if n["tag"] not in ("GW-01", "T-1")]
        self.assertTrue(extra and all(n["status"] == "confirm" for n in extra))
        said = " ".join(texts(c) for _, c, _ in ar.drawings(m))
        for word in ("MQTT", "AWS", "Azure", "Modbus", "Ethernet", "live"):
            self.assertNotIn(word, said)

    def test_listed_lorawan_gateway_is_not_added_again(self):
        d = [{"tag": "T-1", "description": "Sensor", "panel": "G", "status": "new", "protocol": "LoRaWAN"}]
        self.assertNotIn("LoRaWAN gateway", model(panels=[{"tag": "G", "name": "LoRaWAN gateway", "status": "new"}], devices=d)["nodes"])
        self.assertIn("LoRaWAN gateway", model(panels=[{"tag": "G", "name": "Panel", "status": "new"}], devices=d)["nodes"])

    def test_boarding_bridge_is_no_converter(self):
        m = model(panels=[{"tag": "G"}], devices=[{"tag": "B", "description": "Boarding bridge network interface", "panel": "G"}], points=[{"tag": "B.1", "device": "B", "signal": "COMM"}])
        self.assertEqual(m["nodes"]["B"]["band"], "Field devices")

    def test_device_without_panel(self):
        m = model(devices=[{"tag": "T-1", "description": "Sensor", "status": "new"}])
        self.assertEqual(m["links"][0]["to"], "Panel to be chosen")
        self.assertTrue(ar.drawings(m))

    def test_empty_survey(self):
        self.assertEqual(ar.drawings(model()), [])

    def test_signals_agree_with_the_io_count(self):
        data = {**copy.deepcopy(BLANK), **copy.deepcopy(WORKS)}
        base = sc.panel_counts(sc.without_options(data))
        self.assertEqual(ar.build(data)["signals"]["GW-01"], base["GW-01"])

    def test_converters_that_read_each_other(self):
        m = model(devices=[{"tag": a, "description": "Pulse converter", "reads": [b], "status": "new"} for a, b in (("A", "B"), ("B", "A"))])
        self.assertTrue(any("never reach a panel" in c for c in m["confirm"]))
        ar.drawings(m)

    def test_converter_behind_a_converter(self):
        m = model(panels=[{"tag": "G"}], devices=[{"tag": "M", "description": "Meter"}, {"tag": "C1", "description": "Pulse converter", "reads": ["M"]},
                                                  {"tag": "C2", "description": "Bus converter", "reads": ["C1"], "panel": "G"}])
        said = " ".join(texts(c) for _, c, _ in ar.drawings(m))
        self.assertIn("through C1", said)

    def test_missing_converter_and_enocean(self):
        m = model(floors=[{"id": "A"}, {"id": "B"}], zones=[{"id": "ZA", "floor": "A"}, {"id": "ZB", "floor": "B"}], panels=[{"tag": "D", "protocol": "BACnet/IP", "status": "new"}],
                  devices=[{"tag": "M1", "description": "Meter", "protocol": "Modbus RTU", "panel": "D"}, *({"tag": f"E{z}", "description": "Switch", "protocol": "EnOcean", "zone": z, "panel": "D"} for z in ("ZA", "ZB"))])
        conv = "Protocol converter, Modbus RTU to BACnet/IP, D"
        self.assertEqual((m["nodes"][conv]["status"], m["nodes"]["EnOcean gateway"]["status"]), ("confirm", "confirm"))
        self.assertTrue(m["nodes"]["EnOcean gateway"]["name"].startswith("2 x"))
        way = {x["from"]: (x["to"], x["link"]) for x in m["links"]}
        self.assertEqual((way["M1"][0], way[conv]), (conv, ("D", "BACnet/IP")))
        ar.drawings(m)

    def test_gateway_only_for_an_option(self):
        m = model(panels=[{"tag": "G"}], devices=[{"tag": "L", "description": "Meter", "protocol": "LoRaWAN", "panel": "G", "scope": "optional"}])
        self.assertEqual(m["nodes"]["LoRaWAN gateway"]["status"], "optional")

    def test_load_comes_from_the_sizing(self):
        import engineering as en
        data = {**copy.deepcopy(BLANK), **copy.deepcopy(WORKS)}
        want = {g["panel"]: g for g in en.gateways(sc.without_options(data))}
        m = ar.build(data)
        self.assertEqual(m["loads"]["GW-01"], want["GW-01"])
        self.assertIn("Network load", " ".join(texts(c) for _, c, _ in ar.drawings(m)))

    def test_uplink_is_not_the_field_bus(self):
        self.assertEqual(ar.uplink({"protocol": "Modbus RTU, MQTT"}, False), "MQTT")
        self.assertEqual(ar.uplink({"protocol": "Modbus RTU"}, False), ar.OPEN)
        self.assertEqual(ar.uplink({"protocol": "Modbus RTU"}, True), "Modbus RTU")

    def test_the_survey_is_not_changed(self):
        data = {**copy.deepcopy(BLANK), **copy.deepcopy(WORKS)}
        before = copy.deepcopy(data)
        ar.drawings(ar.build(data))
        self.assertEqual(data, before)


class Drawing(unittest.TestCase):
    def canvases(self):
        return [c for _, c, _ in ar.drawings(works())]

    def test_boxes_do_not_overlap_and_stay_inside(self):
        for c in self.canvases():
            boxes = [op[1:5] for op in c.ops if op[0] == "rect" and op[5] not in ("C9D1D8", "1F3A4D") and op[3] != 26]
            for i, (x, y, w, h) in enumerate(boxes):
                self.assertTrue(x >= 0 and x + w <= c.w and y + h <= c.h, c.title)
                for x2, y2, w2, h2 in boxes[i + 1:]:
                    self.assertFalse(x < x2 + w2 and x2 < x + w and y < y2 + h2 and y2 < y + h, c.title)

    def test_every_device_is_named_once(self):
        field = [c for c in self.canvases() if c.title.startswith("Field")]
        said = " ".join(texts(c) for c in field)
        for tag in ("WM-01 to WM-03", "EM-01 to EM-03", "EM-04", "LM-02", "IF-FP"):
            self.assertIn(tag, said)
        self.assertIn("Replaces EM-OLD", said)

    def test_svg_and_png(self):
        for c in self.canvases():
            ET.fromstring(c.svg())
            self.assertEqual(c.png(1)[0].read(4), b"\x89PNG")
        c = ar.Canvas("t & <t>")
        c.box(0, 0, 200, 80, [("<b>&\"", "title")], "existing")
        ET.fromstring(c.svg())

    def test_png_text(self):
        self.assertEqual(ar.plain("10 m\u00b3/h \u00d7 2, caf\u00e9, 4\u201320 mA"), "10 m3/h x 2, cafe, 4-20 mA")

    def test_protocol_words(self):
        for device, want in (({"protocol": "modbus rtu"}, "Modbus RTU"), ({"protocol": "Modbus"}, "Modbus"), ({"protocol": "Own bus"}, "Own bus"),
                             ({"spec": "0-10 bar, 4-20 mA"}, "4-20 mA"), ({}, ar.OPEN)):
            self.assertEqual(ar.link_of(device, []), want)

    def test_large_site(self):
        panels = [{"tag": f"GW-{i:02}", "name": f"Panel {i}", "status": "new"} for i in range(40)]
        devices = [{"tag": f"D-{i:04}", "description": f"Sensor {i % 90}", "status": "new", "panel": f"GW-{i % 40:02}", "protocol": "LoRaWAN" if i % 2 else "Modbus RTU"} for i in range(2000)]
        out = ar.drawings(model(panels=panels, devices=devices))
        self.assertLess(len(out), 25)
        for _, c, _ in out:
            self.assertLessEqual(c.h, 1700)
        self.assertEqual(texts(out[1][1]).count("20 panels"), 2)  # half of them are fed by the LoRaWAN gateway


class Command(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = pathlib.Path(t.name)

    def run_it(self, survey, ok=True):
        (self.dir / "s.json").write_text(json.dumps(survey), encoding="utf-8")
        r = subprocess.run([sys.executable, str(SKILL / "scripts/draw_architecture.py"), str(self.dir / "s.json"), str(self.dir / "a.html"),
                            "--images", str(self.dir / "img")], capture_output=True, text=True)
        self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def test_page_and_images(self):
        (self.dir / "img").mkdir()
        (self.dir / "img/3-field-devices-9.png").write_bytes(b"old")
        (self.dir / "img/mine.png").write_bytes(b"x")
        self.run_it(WORKS)
        page = (self.dir / "a.html").read_text(encoding="utf-8")
        self.assertNotRegex(page, r"(src|href)=[\"']https?:")
        self.assertIn("CLOUD-01", page)
        names = {p.name for p in (self.dir / "img").iterdir()}
        self.assertIn("1-system-architecture.svg", names)
        self.assertIn("mine.png", names)
        self.assertNotIn("3-field-devices-9.png", names)

    def test_empty_survey_says_so(self):
        self.assertIn("Nothing to draw", self.run_it({"project": {}}, ok=False))

    def test_network_errors(self):
        node = {"tag": "A", "kind": "switch", "links": ["B"]}
        for nodes, said in (([node], "links 'B' is not defined"), ([node, {"tag": "B", "kind": "router", "links": ["A"]}], "form a loop"),
                            ([{"tag": "A", "kind": "magic"}], "kind must be"), ([{"tag": "GW-01", "kind": "switch"}], "duplicate tag")):
            self.assertIn(said, self.run_it({"panels": [{"tag": "GW-01"}], "network_nodes": nodes}, ok=False))
        self.assertIn("connects_to 'Z'", self.run_it({"panels": [{"tag": "GW-01", "connects_to": "Z"}]}, ok=False))


if __name__ == "__main__":
    unittest.main()
