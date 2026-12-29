"""Run every skill on the example survey and compare the shared numbers.

    python3 -m unittest discover -s tests
"""
import json
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

import openpyxl

ROOT = pathlib.Path(__file__).resolve().parent.parent
SURVEY = ROOT / "examples" / "survey.json"


def run(script, *args):
    r = subprocess.run([sys.executable, str(ROOT / "skills" / script), *map(str, args)], capture_output=True, text=True)
    if r.returncode:
        raise AssertionError(f"{script} failed:\n{r.stdout}{r.stderr}")
    return r.stdout


class Pack(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = pathlib.Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def test_shared_files_in_sync(self):
        r = subprocess.run([sys.executable, str(ROOT / "tests" / "sync_shared.py"), "--check"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_plugin_file_is_up_to_date(self):
        r = subprocess.run([sys.executable, str(ROOT / "tests" / "build_plugin.py"), "--check"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_version_has_release_notes(self):
        version = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())["version"]
        self.assertEqual(re.search(r"^## (\S+)", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.M)[1], version)

    def test_boarding_bridge_is_no_converter(self):
        sys.path.insert(0, str(ROOT / "shared"))
        import survey_common as sc
        for name, want in (("Boarding bridge interface", False), ("Wireless bridge", True), ("RS-485 converter", True)):
            self.assertEqual(sc.carries_others({"description": name}), want, name)

    def test_protocol_spelling(self):
        sys.path.insert(0, str(ROOT / "shared"))
        import survey_common as sc
        for text, want in (("modbus rtu, BACnet MSTP", ["Modbus RTU", "BACnet MS/TP"]), ("Modbus TCP/IP", ["Modbus TCP"]), ("BACnet IP and MQTT", ["BACnet/IP", "MQTT"]),
                           ("M-Bus", ["M-Bus"]), ("Modbus", ["Modbus RTU"]), ("RS-485", []), (None, []), ("LoRaWAN; OPC-UA", ["LoRaWAN", "OPC UA"])):
            self.assertEqual(sc.protocols(text), want, text)

    def test_report(self):
        run("site-survey-report/scripts/survey_report.py", SURVEY, self.out / "report.docx")
        self.assertGreater((self.out / "report.docx").stat().st_size, 10_000)

    def test_io_and_bom_agree(self):
        text = run("io-summary/scripts/io_summary.py", SURVEY, self.out / "io.xlsx")
        self.assertIn("AI 5, AO 1, DI 6, DO 2, COMM 16", text)
        run("bom-preparation/scripts/bom.py", SURVEY, self.out / "bom.xlsx", "--io", self.out / "io.xlsx")
        rows = [[c.value for c in r] for r in openpyxl.load_workbook(self.out / "bom.xlsx")["BOM"]]
        modules = [r for r in rows if any(isinstance(v, str) and "module, " in v for v in r)]
        self.assertEqual(len(modules), 4)

    def test_equipment_without_signals(self):
        import json
        data = json.loads(SURVEY.read_text(encoding="utf-8"))
        data["devices"], data["points"] = [], []
        bare, filled = self.out / "bare.json", self.out / "filled.json"
        bare.write_text(json.dumps(data), encoding="utf-8")
        run("io-summary/scripts/suggest_points.py", bare, filled)
        self.assertTrue(all(p["assumed"] for p in json.loads(filled.read_text(encoding="utf-8"))["points"]))
        run("site-survey-report/scripts/survey_report.py", filled, self.out / "r.docx")
        run("bom-preparation/scripts/bom.py", filled, self.out / "b.xlsx")
        run("digital-twin-3d/scripts/build_3d_page.py", filled, "-o", self.out / "t.html")

    def test_solution_document(self):
        text = run("solution-document/scripts/solution_document.py", SURVEY, self.out / "s.docx",
                   "--roi", ROOT / "examples" / "roi-inputs.json")
        self.assertIn("payback 4.8 years", text)
        text = run("solution-document/scripts/solution_document.py", SURVEY, self.out / "n.docx")
        self.assertIn("ROI not calculated", text)

    def test_3d_page_is_offline(self):
        page = self.out / "twin.html"
        run("digital-twin-3d/scripts/build_3d_page.py", SURVEY, "-o", page)
        html = page.read_text(encoding="utf-8")
        self.assertNotRegex(html, r"<(script|link|img)[^>]+(src|href)=[\"']https?:")

    def test_large_site_without_sizes_or_panels(self):
        """An invented site: many devices, no room sizes, no panels. Lists must stay short and rooms must form a block."""
        import json
        from docx import Document
        kinds = [("EM", "Multifunction energy meter", "electrical", "Three phase, CT operated, Modbus RTU"), ("WM", "Water flow meter", "water", "Pulse output"),
                 ("TH", "Temperature humidity sensor", "air_quality", "4-20 mA")]
        survey = {"project": {"name": "Example Harbour Works", "site_type": "manufacturing", "example": True},
                  "floors": [{"id": "L0", "name": "Level 0"}, {"id": "L1", "name": "Level 1"}],
                  "zones": [{"id": f"R{i}", "floor": f"L{i % 2}", "name": f"Hall {i}"} for i in range(50)],
                  "devices": [{"tag": f"{p}-{i:03}", "description": n, "system": s, "spec": spec, "status": "new", "zone": f"R{i % 50}",
                               "purpose": "Track use", "priority": "medium"} for p, n, s, spec in kinds for i in range(1, 61)]}
        source, filled = self.out / "big.json", self.out / "big-p.json"
        source.write_text(json.dumps(survey), encoding="utf-8")
        r = subprocess.run([sys.executable, str(ROOT / "skills/site-survey-report/scripts/survey_report.py"), str(source), "--check"],
                           capture_output=True, text=True)
        self.assertLess(len(r.stderr.splitlines()), 10)
        run("io-summary/scripts/suggest_points.py", source, filled)
        self.assertLess(len(json.loads(filled.read_text(encoding="utf-8"))["gaps"]), 6)
        run("solution-document/scripts/solution_document.py", filled, self.out / "s.docx")
        self.assertLess(max(len(t.rows) for t in Document(self.out / "s.docx").tables), 20)
        run("bom-preparation/scripts/bom.py", filled, self.out / "b.xlsx")
        self.assertLess(openpyxl.load_workbook(self.out / "b.xlsx")["Not Counted"].max_row, 20)
        page = self.out / "big.html"
        run("digital-twin-3d/scripts/build_3d_page.py", filled, "-o", page)
        sys.path.insert(0, str(ROOT / "skills/digital-twin-3d/scripts"))
        import build_3d_page
        _, zones = build_3d_page.layout(build_3d_page.sc.load(str(source)), [])
        for floor in ("L0", "L1"):
            rooms = [z for z in zones if z["floor"] == floor]
            wide = max(z["x"] + z["w"] for z in rooms) - min(z["x"] for z in rooms)
            deep = max(z["y"] + z["d"] for z in rooms) - min(z["y"] for z in rooms)
            self.assertLess(max(wide, deep) / min(wide, deep), 2.5)
            self.assertEqual(len({(z["x"], z["y"]) for z in rooms}), len(rooms))

    def test_messy_trials(self):
        """Rough notes to all five outputs: scope stays as asked and private details stay out."""
        import json
        for site, private in (("textile-factory", ()), ("hotel", ("hotel123",)), ("hospital", ("J. Sample",)), ("airport", ()), ("mixed-use", ())):
            with self.subTest(site=site):
                source = ROOT / "tests" / "trials" / site / "survey.json"
                raw = source.read_text(encoding="utf-8")
                for word in private:
                    self.assertNotIn(word, raw)
                before, filled = json.loads(raw), self.out / f"{site}.json"
                run("io-summary/scripts/suggest_points.py", source, filled)
                after = json.loads(filled.read_text(encoding="utf-8"))
                if site in ("airport", "mixed-use"):  # these ask for equipment to be connected, so signals are added
                    self.assertGreater(len(after["points"]), len(after["devices"]))
                    self.assertFalse([p for p in after["points"] if p["signal"] in ("AO", "DO") and p.get("assumed")])
                else:
                    self.assertEqual(len(before["devices"]), len(after["devices"]))
                run("site-survey-report/scripts/survey_report.py", source, self.out / "r.docx")
                run("io-summary/scripts/io_summary.py", filled, self.out / "io.xlsx")
                run("bom-preparation/scripts/bom.py", filled, self.out / "bom.xlsx", "--io", self.out / "io.xlsx")
                run("digital-twin-3d/scripts/build_3d_page.py", filled, "-o", self.out / "t.html")
                run("solution-document/scripts/solution_document.py", filled, self.out / "s.docx")
                run("technical-specification/scripts/specification.py", filled, self.out / "spec.docx", "--bom", self.out / "bom.xlsx")
                self.assertIn("no end date", run("implementation-plan/scripts/implementation_plan.py", filled, self.out / "plan.docx"))


if __name__ == "__main__":
    unittest.main()
