"""Run every skill on the example survey and compare the shared numbers.

    python3 -m unittest discover -s tests
"""
import ast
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

    def test_specification_agrees_with_the_bom(self):
        """The specification reads the BOM by its column names, so a renamed column must fail here."""
        from docx import Document
        run("bom-preparation/scripts/bom.py", SURVEY, self.out / "b.xlsx")
        run("technical-specification/scripts/specification.py", SURVEY, self.out / "t.docx", "--bom", self.out / "b.xlsx")
        rows = list(openpyxl.load_workbook(self.out / "b.xlsx")["Controller Sizing"].iter_rows(min_row=2, values_only=True))
        text = "\n".join(c.text for t in Document(str(self.out / "t.docx")).tables for r in t.rows for c in r.cells)
        self.assertTrue(rows)
        for r in rows:
            self.assertIn(f"Devices: {r[2]}. Points: {r[3]}", text)

    def test_tags_inside_ranges(self):
        sys.path.insert(0, str(ROOT / "shared"))
        import survey_common as sc
        for tag, want in (("AHU-2-SAT", True), ("AHU-4-SAT", True), ("AHU-5-SAT", False), ("AHU-2-RAT", False), ("XAHU-2-SAT", False), ("FM-03", True), ("FM-09", False)):
            self.assertEqual(sc.names_tag(tag, "AHU-1-SAT to AHU-4-SAT, FM-01 to FM-05"), want, tag)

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

    def test_drawings_and_bom_agree(self):
        """Gateways and converters that the survey does not list have the same number in the BOM and in the drawings."""
        import json
        for folder in ("bom-preparation", "system-architecture"):
            sys.path.insert(0, str(ROOT / "skills" / folder / "scripts"))
        import architecture
        import survey_common as sc
        items = ("LoRaWAN gateway", "EnOcean gateway", "M-Bus level converter", "Protocol converter")
        mixed = {"project": {"name": "Example Mix"}, "floors": [{"id": "A", "building": "1"}, {"id": "B", "building": "2"}],
                 "zones": [{"id": "ZA", "floor": "A"}, {"id": "ZB", "floor": "B"}], "panels": [{"tag": "DDC-1", "zone": "ZA", "status": "new", "protocol": "BACnet/IP"}],
                 "devices": [{"tag": f"{p[0]}{z}", "description": "Sensor", "system": "hvac", "status": "new", "zone": f"Z{z}", "panel": "DDC-1", "protocol": p}
                             for p in ("LoRaWAN", "EnOcean", "M-Bus") for z in "AB"]
                 + [{"tag": "EM-1", "description": "Energy meter", "system": "electrical", "status": "new", "zone": "ZA", "panel": "DDC-1", "protocol": "Modbus RTU"}],
                 "points": [{"tag": "EM-1.E", "device": "EM-1", "signal": "COMM"}]}
        source = self.out / "mixed.json"
        source.write_text(json.dumps(mixed), encoding="utf-8")
        for path in (source, SURVEY, ROOT / "skills/system-architecture/tests/files/works.json", *(ROOT / "tests/trials" / s / "survey.json" for s in ("airport", "hotel", "mixed-use"))):
            with self.subTest(survey=path.parent.name + "/" + path.name):
                run("bom-preparation/scripts/bom.py", path, self.out / "b.xlsx")
                rows = [r for r in openpyxl.load_workbook(self.out / "b.xlsx")["BOM"].iter_rows(values_only=True) if r[2] in items]
                bought = sorted((r[2], r[5]) for r in rows)
                model = architecture.build(sc.load(str(path)))
                drawn = []
                for n in model["nodes"].values():
                    name = next((i for i in items if i in n["name"] and n.get("implied") and n["status"] == "confirm"), None)
                    if name:
                        drawn.append((name, int(n["name"].split(" x ")[0]) if " x " in n["name"] else 1))
                self.assertEqual(bought, sorted(drawn))
                if path == source:
                    self.assertEqual(bought, [("EnOcean gateway", 2), ("LoRaWAN gateway", 2), ("M-Bus level converter", 2), ("Protocol converter", 1)])

    def test_protocol_kit_uses_the_numbers_of_the_test_record(self):
        """The protocol test names its evidence by the test numbers of testing-handover, so both must make the same ones."""
        code = ("import sys, json; sys.path[:0] = [sys.argv[1] + '/protocol-test/scripts', sys.argv[1] + '/testing-handover/scripts']; import make_test_kit as m, test_list as t, survey_common as sc; d = sc.load(sys.argv[2]); "
                "a, b, _ = m.rows(d); print(json.dumps([sorted({r['Test no.'] for r in a + b}), [r['no'] for rows in t.all_tests(t.Scope(d)).values() for r in rows]]))")
        filled = self.out / "filled.json"
        for path in (SURVEY, *(ROOT / "tests/trials" / s / "survey.json" for s in ("airport", "hotel", "hospital", "mixed-use"))):
            with self.subTest(survey=path.parent.name):
                run("io-summary/scripts/suggest_points.py", path, filled)
                r = subprocess.run([sys.executable, "-c", code, str(ROOT / "skills"), str(filled)], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)
                mine, theirs = json.loads(r.stdout)
                self.assertTrue(mine)
                self.assertFalse(set(mine) - set(theirs))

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

    def test_every_document_has_its_own_code(self):
        source = (ROOT / "shared" / "house_style.py").read_text(encoding="utf-8")
        codes = ast.literal_eval(re.search(r"^CODES = (\{.*?\})", source, re.S | re.M)[1])
        self.assertEqual(len(set(codes.values())), len(codes))
        guide = (ROOT / "skills" / "company-setup" / "SKILL.md").read_text(encoding="utf-8")
        for name, code in codes.items():
            self.assertIn(f"`{name}` ({code})", guide)
        users = {}
        for f in (ROOT / "skills").glob("*/scripts/*.py"):
            if f.parts[-3] == "company-setup":  # its sample page looks like a report
                continue
            for name in re.findall(r'house_style\.load\([^\n]*, "(\w+)"\)', f.read_text(encoding="utf-8")):
                users.setdefault(name, set()).add(f.parts[-3])
        self.assertIn("security", users)
        self.assertEqual({n: s for n, s in users.items() if len(s) > 1 or n not in codes}, {})

    def test_engineering_samples_are_up_to_date(self):
        r = subprocess.run([sys.executable, str(ROOT / "tests" / "make_samples.py"), str(self.out / "samples")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        kept, made = ROOT / "examples" / "engineering", self.out / "samples"
        names = lambda folder: sorted(f.relative_to(folder).as_posix() for f in folder.rglob("*") if f.is_file())
        self.assertEqual(names(kept), names(made))
        self.assertEqual((kept / "survey.json").read_text(encoding="utf-8"), (made / "survey.json").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
