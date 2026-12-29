"""Run: python3 -m unittest discover -s tests   (from the skill folder)"""
import csv
import json
import os
import shutil
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import bom  # noqa: E402
import survey_common as sc  # noqa: E402

RULES = json.loads(bom.RULES.read_text(encoding="utf-8"))


def survey(**kw):
    d = {"project": {"name": "T"}, "design": {}, "floors": [{"id": "G"}], "zones": [{"id": "Z", "floor": "G"}],
         "panels": [{"tag": "P1", "zone": "Z", "status": "new"}], **kw}
    for k in sc.LISTS:
        d.setdefault(k, [])
    return d


def dev(tag, status="new", system="water", **kw):
    return {"tag": tag, "status": status, "system": system, "zone": "Z", "panel": "P1", "description": "Sensor", "spec": "x", **kw}


def allowances(d):
    return {x["description"]: x for x in bom.allowance_lines(d, sc.panel_counts(d), 20, RULES)}


def lines(d):
    return bom.survey_lines(d, sc.panel_counts(d), sc.spare_percent(d), sc.module_channels(d), {})


class Counting(unittest.TestCase):
    def test_listed_m_bus_converter_is_not_bought_twice(self):
        meter = dev("H", "existing", description="Heat meter", protocol="M-Bus")
        self.assertIn("M-Bus level converter", allowances(survey(devices=[meter])))
        converter = dev("C", description="M-Bus converter", protocol="Modbus RTU", reads=["H"])
        self.assertNotIn("M-Bus level converter", allowances(survey(devices=[meter, converter])))

    def test_undecided_gateway_does_not_remove_the_allowance(self):
        node = {"tag": "GW-1", "name": "Roof gateway", "kind": "gateway", "spec": "LoRaWAN"}
        meter = dev("L", description="Leak sensor", protocol="LoRaWAN")
        self.assertIn("LoRaWAN gateway", allowances(survey(devices=[meter], network_nodes=[node])))
        self.assertNotIn("LoRaWAN gateway", allowances(survey(devices=[meter], network_nodes=[{**node, "status": "existing"}])))

    def test_only_new_devices_are_bought(self):
        got, left = lines(survey(devices=[dev("A"), dev("B"), dev("C", "existing"), dev("D", "unknown")]))
        self.assertEqual([x["qty"] for x in got if x["category"] == bom.FIELD], [2])
        self.assertEqual({x[0] for x in left if x[1] != "Cable"}, {"C", "D"})

    def test_cable_of_a_replaced_meter_is_not_bought(self):
        cable = lambda m: {"type": "2-core", "length_m": m}
        d = survey(devices=[dev("OLD", "existing", cable=cable(50)), dev("NEW", replaces="OLD", cable=cable(10))])
        got = {x["description"]: x["qty"] for x in lines(d)[0] if x["category"] == bom.CABLE}
        self.assertEqual(got, {"2-core": 11})
        self.assertEqual(allowances(d)["Conduit or cable tray with fixings"]["qty"], 10)

    def test_module_boundary(self):
        for n, want in ((6, 1), (7, 2)):  # 6 x 1.2 = 7.2 fits 8 channels, 7 x 1.2 = 8.4 does not
            d = survey(devices=[dev("A")], points=[{"tag": f"A.{i}", "device": "A", "signal": "AI"} for i in range(n)])
            self.assertEqual([x["qty"] for x in lines(d)[0] if x["category"] == bom.IO], [want])

    def test_question_about_a_tag_range(self):
        d = survey(devices=[dev(t, description="Flow meter", spec=t, pipe=1) for t in ("FM-01", "FM-05", "FM-09")],
                   gaps=[{"item": "Pipe size of FM-02 to FM-08"}])
        self.assertEqual([bool(bom.open_question(x, d)) for x in d["devices"]], [False, True, False])

    def test_unclear_air_sensor_and_medical_gas_wait(self):
        d = survey(devices=[dev("A", system="air_quality", description="Air quality sensor", spec="Modbus RTU"),
                            dev("B", system="air_quality", description="Air quality sensor", spec="CO2, Modbus RTU"),
                            dev("C", system="other", description="Medical gas flow meter", spec="DN25, pulse"),
                            dev("D", description="Dissolved oxygen sensor", spec="0-20 mg/l")])
        got = {x["basis"]: x for x in lines(d)[0] if x["category"] == bom.FIELD}
        self.assertEqual([got[t]["status"] for t in "ABCD"], [bom.CONFIRM, bom.SURVEY, bom.CONFIRM, bom.SURVEY])
        self.assertIn("specialist", got["C"]["note"])

    def test_temperature_and_humidity_do_not_answer_air_quality(self):
        d = survey(devices=[dev("A", system="air_quality", description="Air quality, temperature and humidity sensor", spec="Modbus RTU"),
                            dev("B", system="air_quality", description="Temperature humidity sensor", spec="Modbus RTU")],
                   points=[{"tag": "A.TMP", "device": "A", "signal": "COMM", "description": "Temperature"}])
        got = {x["basis"]: x for x in lines(d)[0] if x["category"] == bom.FIELD}
        self.assertEqual([got[t]["status"] for t in "AB"], [bom.CONFIRM, bom.SURVEY])
        self.assertIn("pollutants", got["A"]["note"])

    def test_no_strainer_on_sewage(self):
        clean = allowances(survey(devices=[dev("A", description="Water meter", spec="DN50")]))
        self.assertTrue(any(k.startswith("Strainer") for k in clean))
        d = survey(assets=[{"tag": "S", "name": "Sewage line"}], devices=[dev("A", description="Flow meter", spec="DN50", asset="S")])
        got = allowances(d)
        self.assertFalse(any(k.startswith("Strainer") for k in got))
        self.assertIn("Isolation valve for inline meter", got)

    def test_unmeasured_cable_is_flagged(self):
        d = survey(devices=[dev("A", cable={"type": "C", "length_m": 10}), dev("B", cable={"type": "C"})])
        got, left = lines(d)
        c = next(x for x in got if x["category"] == bom.CABLE)
        self.assertEqual((c["qty"], c["status"]), (11, bom.CONFIRM))
        self.assertIn(["B", "Cable: C", "Length not measured"], left)

    def test_suggested_device_and_missing_cable(self):
        got, left = lines(survey(devices=[dev("A"), dev("B", notes="Added from standard practice, not seen on site")]))
        self.assertEqual((got[0]["qty"], got[0]["status"]), (2, bom.CONFIRM))
        self.assertEqual([x[0] for x in left if x[1] == "Cable"], ["A", "B"])

    def test_ct_quantity(self):
        a = [{"tag": "M", "zone": "Z", "phases": 1}]
        for d, want in ((dev("E", system="electrical", spec="CT operated 100/5 A", description="Three-phase meter"), 3),
                        (dev("E", system="electrical", spec="CT operated 100/5 A", asset="M"), 1)):
            self.assertEqual(allowances(survey(assets=a, devices=[d]))["Current transformer"]["qty"], want)
        for spec in ("direct connected", "with CTs 100/5 A", "CTs included"):
            self.assertNotIn("Current transformer", allowances(survey(devices=[dev("E", system="electrical", spec=spec)])))

    def test_meter_without_connection_type(self):
        for spec, want in (("Modbus", bom.CONFIRM), ("direct connected", bom.SURVEY), ("for CT 100/5 A", bom.SURVEY)):
            d = survey(devices=[dev("E", system="electrical", description="Energy meter", spec=spec)])
            self.assertEqual(lines(d)[0][0]["status"], want, spec)

    def test_unknown_pipe_size(self):
        got = allowances(survey(devices=[dev("W", description="Water meter")]))["Isolation valve for inline meter"]
        self.assertEqual((got["qty"], got["status"]), (2, bom.CONFIRM))
        for spec, want in (("pulse", bom.CONFIRM), ("DN50, pulse", bom.SURVEY), ("clamp-on", bom.SURVEY)):
            self.assertEqual(lines(survey(devices=[dev("W", description="Water meter", spec=spec)]))[0][0]["status"], want)

    def test_not_monitored_asset_is_never_bought(self):
        d = survey(assets=[{"tag": "M1", "zone": "Z", "monitor": False}], devices=[dev("A", asset="M1"), dev("B")],
                   points=[{"tag": "A.1", "device": "A", "signal": "AI"}])
        self.assertEqual([x[0] for x in bom.drop_declined(d)], ["A"])
        self.assertEqual(([x["tag"] for x in d["devices"]], d["points"]), (["B"], []))

    def test_open_question_holds_the_line(self):
        meter = dev("FM-01", description="Flow meter", spec="DN100", asset="BW-1")
        for gap, want in (({"item": "Pipe at BW-1 may not run full"}, bom.CONFIRM), ({"item": "FM-01 type"}, bom.CONFIRM),
                          ({"item": "Position of FM-01"}, bom.SURVEY), ({"item": "Pipe size at BW-10"}, bom.SURVEY)):
            got = lines(survey(assets=[{"tag": "BW-1", "zone": "Z"}], devices=[meter], gaps=[gap]))[0][0]
            self.assertEqual(got["status"], want, gap)

    def test_nothing_new_adds_no_accessories(self):
        self.assertEqual(allowances(survey(panels=[], devices=[dev("A", "existing", panel=None)])), {})


class EndToEnd(unittest.TestCase):
    def run_bom(self, tmp, d, *args):
        p = pathlib.Path(tmp, "s.json")
        p.write_text(json.dumps(d), encoding="utf-8")
        return subprocess.run([sys.executable, str(ROOT / "scripts/bom.py"), str(p), str(pathlib.Path(tmp, "b.xlsx")), *args],
                              capture_output=True, text=True)

    def test_rfq_round_trip_with_hostile_text(self):
        from openpyxl import load_workbook
        d = survey(devices=[dev("A", description="=1+1", spec="-20-50 °C"), dev("B")])
        with tempfile.TemporaryDirectory() as tmp:
            rfq = pathlib.Path(tmp, "r.csv")
            r = self.run_bom(tmp, d, "--rfq", str(rfq))
            self.assertEqual(r.returncode, 0, r.stderr)
            with rfq.open(encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
            self.assertTrue(rows[0]["description"].startswith("'="))
            for i, x in enumerate(rows, 1):
                x["unit_price"] = str(i)
            with rfq.open("w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, rows[0])
                w.writeheader()
                w.writerows(rows)
            r = self.run_bom(tmp, d, "--prices", str(rfq))
            self.assertIn(f"{len(rows)} priced", r.stdout)
            c = load_workbook(pathlib.Path(tmp, "b.xlsx"))["BOM"]["C5"]
            self.assertEqual((c.value, c.data_type), ("=1+1", "s"))

    def test_company_profile(self):
        from openpyxl import load_workbook
        d = survey(devices=[dev("A", cable={"type": "C", "length_m": 101})],
                   points=[{"tag": f"A.{i}", "device": "A", "signal": "AI"} for i in range(6)])
        prof = {"company": "Co", "spare_percent": 50, "cable_drum_m": 100, "preferred_makes": [{"match": "sensor", "make": "Mk"}],
                "accessories": {"skip": ["cable gland"], "change": {"Conduit or cable tray with fixings": {"description": "PVC conduit"}}},
                "columns": [{"field": "blank", "heading": "HSN"}, {"field": "description"}, {"field": "make"}, {"field": "qty"}]}
        with tempfile.TemporaryDirectory() as tmp:
            f = pathlib.Path(tmp, "company-profile.json")
            f.write_text(json.dumps(prof))
            r = self.run_bom(tmp, d)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("  200 m    C ", r.stdout)  # 101 + 10% = 112 m, two drums
            self.assertIn("PVC conduit", r.stdout)
            self.assertNotIn("Cable gland", r.stdout)
            self.assertIn("2 No.  AI module", r.stdout)  # 6 x 1.5 = 9 channels
            wb = load_workbook(pathlib.Path(tmp, "b.xlsx"))
            rows = [[c.value for c in x][:4] for x in wb["BOM"].iter_rows(min_row=4, max_row=5)]
            self.assertEqual(rows, [["HSN", "Description", "Make / model", "Qty"], [None, "Sensor", "Mk or equal", 1]])
            d["design"] = {"spare_percent": 0}  # the project value wins
            self.assertIn("1 No.  AI module", self.run_bom(tmp, d).stdout)
            self.assertIn("Cable gland", self.run_bom(tmp, d, "--no-profile").stdout)
            f.write_text('{"accessories": {"skip": ["Cabel gland"]}, "colums": []}')
            r = self.run_bom(tmp, d)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("Cabel gland", r.stderr)
            self.assertIn("colums", r.stderr)

    def test_xlsx_rfq_round_trip(self):
        from openpyxl import load_workbook
        d = survey(devices=[dev("A", description="=1+1")])
        with tempfile.TemporaryDirectory() as tmp:
            rfq = pathlib.Path(tmp, "r.xlsx")
            self.assertEqual(self.run_bom(tmp, d, "--rfq", str(rfq)).returncode, 0)
            wb = load_workbook(rfq)
            self.assertEqual(wb.active["B4"].data_type, "s")
            wb.active["H4"] = 1250.5
            wb.save(rfq)
            self.assertIn("1 priced", self.run_bom(tmp, d, "--prices", str(rfq)).stdout)

    def test_example_profile_loads(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = self.run_bom(tmp, survey(devices=[dev("A")]), "--profile", str(ROOT / "assets/company-profile.example.json"))
            self.assertEqual(r.returncode, 0, r.stderr)

    def held(self, d):
        return {x["basis"].split(";")[0].split(",")[0].strip(): x["status"] == bom.CONFIRM for x in lines(d)[0] if x["category"] == bom.FIELD}

    def test_ammonia_lines_wait_for_the_specialist(self):
        d = survey(assets=[{"tag": "C1", "name": "Ammonia compressor", "system": "hvac", "zone": "Z", "medium": "ammonia"}],
                   devices=[dev("PT", system="hvac", asset="C1", description="Pressure transmitter", spec="0-25 bar, 4-20 mA"),
                            dev("GD", system="air_quality", description="Ammonia gas detector", spec="0-100 ppm, 4-20 mA"),
                            dev("RT", system="air_quality", description="Room temperature sensor", spec="0-50 °C, 4-20 mA")])
        got = self.held(d)
        self.assertEqual((got["PT"], got["GD"], got["RT"]), (True, False, False))

    def test_options_and_replaced_meters(self):
        from openpyxl import load_workbook
        d = survey(devices=[dev(f"M{i}", description="Water meter", spec="DN50, pulse") for i in range(3)]
                   + [dev("OPT", description="Water meter", spec="DN50, pulse", scope="optional"),
                      dev("KEEP", "existing", description="Pressure switch"), dev("OLD", "existing", description="Dial water meter", spec="DN50"),
                      dev("NEW", description="Water meter", spec="DN50, pulse", replaces="OLD"),
                      dev("SUM", description="Total water", source="calculated", formula="M0 + M1")])
        with tempfile.TemporaryDirectory() as tmp:
            r = self.run_bom(tmp, d)
            self.assertEqual(r.returncode, 0, r.stderr)
            wb = load_workbook(pathlib.Path(tmp, "b.xlsx"))
            text = {n: " | ".join(str(c) for row in wb[n].iter_rows(values_only=True) for c in row if c is not None) for n in wb.sheetnames}
            self.assertIn("4 No.  Water meter", r.stdout)  # three plus the replacement, without the option
            self.assertIn("OPT", text["Options"])
            self.assertIn("KEEP", text["Existing Equipment"])
            self.assertNotIn("OLD", text["Existing Equipment"])
            self.assertNotIn("Total water", text["BOM"])

    def test_one_router_for_many_bridges(self):
        d = survey(panels=[], devices=[dev(f"BR{i}", panel=None, protocol="LoRaWAN", description="Modbus to LoRaWAN converter", spec="RS-485", reads=[f"EM{i}"]) for i in range(18)]
                   + [dev(f"EM{i}", "existing", system="electrical", panel=None, description="Energy meter") for i in range(18)])
        routers = [x for x in lines(d)[0] + list(allowances(d).values()) if "router" in x["description"].lower()]
        self.assertLessEqual(sum(x["qty"] for x in routers), 1)

    def test_lorawan_gateway_gets_internet(self):
        d = survey(project={"name": "T", "network": ["cellular"]}, panels=[], devices=[dev("S1", panel=None, protocol="LoRaWAN")])
        self.assertEqual([x["qty"] for x in allowances(d).values() if "router" in x["description"].lower()], [1])
        d["panels"] = [{"tag": "P1", "zone": "Z", "status": "new"}]  # its router serves the gateway too
        self.assertEqual([x["qty"] for x in allowances(d).values() if "router" in x["description"].lower()], [1])

    def test_surveyed_relay_is_not_bought_twice(self):
        start = lambda t: {"tag": f"{t}.S", "device": t, "signal": "DO", "description": "Start command"}
        name = "Interposing relay for motor start"
        d = survey(devices=[dev("R1", description="Interposing relay")], points=[start("R1")])
        self.assertNotIn(name, allowances(d))
        d = survey(devices=[dev("R1", description="Interposing relay"), dev("M1", description="Starter interface"), dev("M2", description="Starter interface")], points=[start("M1"), start("M2")])
        self.assertEqual(allowances(d)[name]["qty"], 1)

    def test_frames_universal_channels_and_panel_text(self):
        d = survey(devices=[dev("A")], points=[{"tag": f"A.{i}", "device": "A", "signal": "DO"} for i in range(6)])
        d["panels"][0]["spec"] = "IP54"
        small, big = {"name": "Small", "DO": 4, "universal": 4}, {"name": "Big", "DO": 8, "universal": 8}
        pick = lambda frames: bom.controller_plan(d, sc.panel_counts(d), 20, frames)[0]["frame"]
        self.assertEqual(pick([small, big]), "Big")
        self.assertEqual(pick([{**small, "universal_outputs": True}, big]), "Small")
        got = bom.survey_lines(d, sc.panel_counts(d), 20, sc.module_channels(d), {}, 0, [big])[0]
        self.assertIn("listed separately", next(x["note"] for x in got if x["category"] == bom.PANEL))

    def test_no_strainer_on_reactor_or_reject_lines(self):
        for name in ("Bioreactor feed", "Collection tank outlet", "RO reject line"):
            d = survey(assets=[{"tag": "S", "name": name}], devices=[dev("A", description="Flow meter", spec="DN50", asset="S")])
            self.assertFalse(any(k.startswith("Strainer") for k in allowances(d)), name)

    def test_bus_on_many_floors_holds_the_gateway(self):
        d = survey(floors=[{"id": f"F{i}"} for i in range(5)], zones=[{"id": f"Z{i}", "floor": f"F{i}"} for i in range(5)] + [{"id": "Z", "floor": "F0"}],
                   devices=[dev(f"E{i}", system="electrical", zone=f"Z{i}", protocol="Modbus RTU") for i in range(5)])
        d["panels"][0]["spec"] = "IP54"
        panel = lambda: next(x["status"] for x in lines(d)[0] if x["category"] == bom.PANEL)
        self.assertEqual(panel(), bom.CONFIRM)
        d["devices"] = d["devices"][:3]
        self.assertEqual(panel(), bom.SURVEY)

    def test_meter_read_by_pulse_counter_needs_no_bus(self):
        d = survey(devices=[dev(f"E{i}", "existing", system="electrical", panel=None, protocol="Modbus RTU") for i in range(3)]
                   + [dev("PC", description="Pulse counter", protocol="LoRaWAN", reads=["E0", "E1", "E2"])])
        self.assertNotIn("RS-485 end-of-line resistor", allowances(d))
        row = bom.existing_rows(d)[0]
        self.assertIn("Read by PC", row)
        self.assertIn("pulse", row[-1].lower())

    def test_flow_meter_with_a_quality_remark_and_long_lists(self):
        d = survey(devices=[dev("A", description="Flow meter", purpose="Compare with water quality"), dev("B", description="Water quality sensor")])
        self.assertEqual([bom.unclear_water(x, d) for x in d["devices"]], [False, True])
        self.assertLess(len(bom.served_text([f"Machine {chr(65 + i % 26)}{chr(65 + i // 26)}" for i in range(200)])), 200)

    def test_billing_meters_and_airport_radio_wait(self):
        d = survey(project={"name": "T", "site_subtype": "Airport"}, devices=[dev("T1", system="electrical", description="Tenant energy meter", spec="Direct connected, 63 A circuit", purpose="Tenant billing"),
                                                                             dev("S1", description="Room sensor", protocol="LoRaWAN")])
        field = {x["basis"]: x for x in lines(d)[0] if x["category"] == bom.FIELD}
        self.assertEqual((field["T1"]["status"], field["S1"]["status"]), (bom.CONFIRM, bom.SURVEY))
        said = " ".join(t for k, t in bom.checks(d, [], [], [], {}, 20, sc.module_channels(d)) if k == "Airport")
        self.assertIn("approval", said)
        self.assertIn("S1", said)

    def test_conditional_replacement_keeps_the_old_meter(self):
        d = survey(devices=[dev("OLD", "existing"), dev("NEW", replaces="OLD", scope="conditional")])
        self.assertEqual(sc.replaced(d), {})
        d["devices"][1]["scope"] = "base"
        self.assertEqual(sc.replaced(d), {"OLD": "NEW"})

    def test_client_copy_hides_prices_and_makes(self):
        import zipfile
        d = survey(devices=[dev("A", description="Water meter", spec="DN50, pulse", make="SecretMake")])
        with tempfile.TemporaryDirectory() as tmp:
            rfq, client = pathlib.Path(tmp, "r.csv"), pathlib.Path(tmp, "c.xlsx")
            self.run_bom(tmp, d, "--rfq", str(rfq))
            with rfq.open(encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
            for x in rows:
                x["unit_price"] = "98765.43"
            with rfq.open("w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, rows[0])
                w.writeheader()
                w.writerows(rows)
            r = self.run_bom(tmp, d, "--prices", str(rfq), "--client", str(client))
            self.assertEqual(r.returncode, 0, r.stderr)
            with zipfile.ZipFile(client) as z:
                raw = " ".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist())
            self.assertIn("Water meter", raw)
            for secret in ("98765", "SecretMake", "<f>"):
                self.assertNotIn(secret, raw)

    def test_no_labour_norms_means_empty_hours(self):
        from openpyxl import load_workbook
        with tempfile.TemporaryDirectory() as tmp:
            self.run_bom(tmp, survey(devices=[dev("A", description="Water meter", spec="DN50, pulse")]), "--no-profile")
            wb = load_workbook(pathlib.Path(tmp, "b.xlsx"))
            numbers = [c for row in wb["Man-hours"].iter_rows(values_only=True) for c in row if isinstance(c, float)]
            self.assertEqual(numbers, [])

    def test_extras(self):
        d = survey(devices=[dev("A", cable={"type": "C", "length_m": 10})])
        with tempfile.TemporaryDirectory() as tmp:
            x = pathlib.Path(tmp, "x.json")
            x.write_text('[{"replaces": "Cable gland", "qty": 0}]')
            r = self.run_bom(tmp, d, "--extras", str(x))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertNotIn("Cable gland", r.stdout)
            x.write_text('[{"replaces": "Sensor", "qty": 0}]')
            self.assertNotEqual(self.run_bom(tmp, d, "--extras", str(x)).returncode, 0)


class Advanced(unittest.TestCase):
    """BOQ, technical data, sourced models, power and network checks, on invented sites."""

    def build(self, data, *args, profile=None, ok=True):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = self.dir = pathlib.Path(tmp.name)
        (d / "s.json").write_text(json.dumps(data), encoding="utf-8")
        if profile:
            (d / "company-profile.json").write_text(json.dumps(profile), encoding="utf-8")
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "bom.py"), "s.json", "b.xlsx", *args], cwd=d, capture_output=True, text=True)
        self.assertEqual(r.returncode == 0, ok, r.stderr)
        return r

    def need_results(self):
        if not (shutil.which("soffice") or shutil.which("libreoffice")):
            self.skipTest("LibreOffice is not installed, so the formula results were not checked")

    def sheet(self, name, book="b.xlsx"):
        from openpyxl import load_workbook
        wb = load_workbook(self.dir / book, data_only=True)
        return [list(r) for r in wb[name].iter_rows(values_only=True)] if name in wb.sheetnames else []

    def meters(self, **kw):
        return survey(devices=[dev("FM-01", description="Water flow meter", spec="DN50, Modbus RTU", protocol="Modbus RTU", cable={"type": "2-core 1.0 mm²", "length_m": 20}, **kw),
                               dev("PT-01", description="Pressure transmitter", spec="0-10 bar, 4-20 mA, loop powered", cable={"type": "2-core 1.0 mm²", "length_m": 100}),
                               dev("LT-01", description="Level transmitter", spec="0-4 m, 4-20 mA", cable={"type": "2-core 1.0 mm²"}),
                               dev("OP-01", description="Spare sensor", spec="4-20 mA", scope="optional")],
                      points=[{"tag": "FM-01.V", "device": "FM-01", "signal": "COMM"}, {"tag": "PT-01.P", "device": "PT-01", "signal": "AI"}])

    def test_boq(self):
        prices = [["description", "spec", "unit_price"], ["Water flow meter", "DN50, Modbus RTU", "100"], ["Spare sensor", "4-20 mA", "7"]]
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp, "p.csv")
            with open(p, "w", newline="", encoding="utf-8") as f:
                csv.writer(f).writerows(prices)
            self.build(self.meters(), "--boq", "q.xlsx", "--prices", str(p))
        rows = self.sheet("BOQ", "q.xlsx")
        text = " ".join(str(v) for r in rows for v in r)
        self.assertNotIn("Installation and wiring", text)  # each item has its own installation rate
        self.assertNotIn("Spare sensor", text)
        self.assertIn("Spare sensor", str(self.sheet("Optional items", "q.xlsx")))
        meter = next(r for r in rows if str(r[1]).startswith("Water flow meter"))
        self.assertEqual((meter[3], meter[4], meter[9]), (1, 100, "Mandatory"))
        self.assertIn("Accessory, allowance", {r[9] for r in rows})
        total = next(i for i, r in enumerate(rows) if r[1] == "Total before tax")
        self.need_results()
        self.assertEqual(rows[total][8], 100)
        empty = sum(r[2] is not None and r[3] is not None and v is None for r in rows[4:total] for v in (r[4], r[6]))
        self.assertIn(f"{empty} rate cell(s) are empty", rows[total + 3][1])  # the meter has a supply rate and no installation rate

    def test_unmeasured_quantity_is_rate_only(self):
        d = survey(devices=[dev("A", cable={"type": "2-core 1.0 mm²"})])
        self.build(d, "--boq", "q.xlsx")
        self.assertIn("Rate only", {r[3] for r in self.sheet("BOQ", "q.xlsx")})

    def test_technical_data_keeps_unknowns_open(self):
        self.build(self.meters(), "--rfq", "r.xlsx")
        rows = {(r[1], r[2]): r[3] for r in self.fill(self.sheet("Technical Data")[3:])}
        self.assertEqual(rows["Pressure transmitter", "Measuring range"], "0-10 bar")
        self.assertEqual(rows["Pressure transmitter", "Accuracy"], "To confirm")
        self.assertEqual(rows["Water flow meter", "Pipe size"], "DN50")
        self.assertEqual([r[0] for r in self.sheet("Quotation terms", "r.xlsx")], ["Please state", *bom.TERMS])
        self.assertTrue({"Currency", "Valid until", "Taxes and duties", "Warranty period and what it covers"} <= set(bom.TERMS))

    def fill(self, rows):
        last = None
        for r in rows:
            last = r[1] or last
            yield [r[0], last, *r[2:]]

    def test_models_need_a_source_and_must_fit(self):
        small = {"match": "flow meter", "make": "Make S", "model": "S1", "source": "Datasheet S1", "dn": [15, 40]}
        right = {"match": "flow meter", "make": "Make R", "model": "R1", "source": "Datasheet R1", "dn": [40, 80], "protocols": ["Modbus RTU"], "power_w": 6}
        self.build(self.meters(), profile={"models": [small, right]})
        made = {r[2]: r[4] for r in self.sheet("Makes and Models")[3:]}
        self.assertTrue(made["Make S"].startswith("Does not fit: DN50"))
        self.assertTrue(made["Make R"].startswith("Fits"))
        self.assertIn("Make R R1 or equal", {v for r in self.sheet("BOM") for v in r})
        r = self.build(self.meters(), profile={"models": [{"match": "x", "make": "M", "model": "1"}]}, ok=False)
        self.assertIn("needs source", r.stderr)

    def test_power_sheet_says_when_it_is_not_final(self):
        self.build(self.meters(power_w=6))
        loads = {r[1]: r for r in self.sheet("Power")}
        self.assertEqual((loads["Water flow meter"][4], loads["Pressure transmitter"][4], loads["Level transmitter"][4]), (6, .5, None))
        panel = next(r for r in self.sheet("Power") if r[0] == "P1")
        self.need_results()
        self.assertAlmostEqual(panel[2], 6.5)
        self.assertIn("Not final", panel[1])
        # 2 x 100 m x 19.5 ohm/km x 0.5 W / 24 V
        self.assertAlmostEqual(loads["Pressure transmitter"][9], 2 * 100 * 19.5 / 1000 * .5 / 24, places=4)

    def test_controller_must_carry_the_network(self):
        d = survey(devices=[dev(f"M{i}", description="Energy meter", spec="Direct connected", system="electrical", protocol="Modbus RTU") for i in range(1, 41)],
                   points=[{"tag": f"M{i}.E", "device": f"M{i}", "signal": "COMM"} for i in range(1, 41)])
        small, big = {"name": "Small", "DI": 8, "serial_ports": 1}, {"name": "Big", "DI": 16, "serial_ports": 2, "protocols": ["Modbus RTU"]}
        plan = bom.controller_plan(d, sc.panel_counts(d), 20, [small, big])[0]
        self.assertEqual((plan["frame"], plan["refused"]), ("Big", ["Small: 2 RS-485 ports needed, 1 available"]))
        plan = bom.controller_plan(d, sc.panel_counts(d), 20, [{"name": "Old", "DI": 8}])[0]
        self.assertEqual(plan["frame"], "")  # nothing says that it reads meters

    def test_protocol_converter_and_radio_gateways(self):
        d = survey(devices=[dev("A", protocol="Modbus RTU"), dev("E", protocol="EnOcean", system="air_quality")], points=[{"tag": "A.V", "device": "A", "signal": "COMM"}])
        self.assertNotIn("Protocol converter", allowances(d))
        self.assertEqual(allowances(d)["EnOcean gateway"]["qty"], 1)
        d["panels"][0]["protocol"] = "BACnet/IP"
        self.assertEqual(allowances(d)["Protocol converter"]["spec"], "Modbus RTU to BACnet/IP")

    def test_listed_network_equipment_replaces_the_allowance(self):
        d = survey(devices=[dev("A", protocol="LoRaWAN"), dev("B", protocol="Modbus TCP"), dev("C", protocol="Modbus TCP")])
        self.assertTrue({"LoRaWAN gateway", "Ethernet switch"} <= set(allowances(d)))
        d["network_nodes"] = [{"tag": "GW-1", "name": "Roof gateway", "kind": "gateway", "status": "new", "spec": "LoRaWAN, outdoor"}, {"tag": "SW-1", "name": "Plant switch", "kind": "switch", "status": "existing"}]
        got = allowances(d)
        self.assertFalse({"LoRaWAN gateway", "Ethernet switch", "Plant switch"} & set(got))
        self.assertEqual(got["Roof gateway"]["qty"], 1)

    def test_cable_schedule_agrees_with_the_bom(self):
        self.build(self.meters())
        rows = self.sheet("Cable Schedule")
        self.assertEqual([r[6] for r in rows[4:7]], [20, 100, "Not measured"])
        line = next(r for r in self.sheet("BOM") if "2-core 1.0 mm²" in r)
        total = next(r for r in rows[8:] if r[0] == "2-core 1.0 mm²")
        self.need_results()
        self.assertIn(total[4], line)
        self.assertEqual(total[4], 132)

    def test_model_comparison(self):
        def result(device, **model):
            ln = {"description": device["description"], "spec": device.get("spec") or ""}
            return bom.schedules.candidates([device], ln, [{"match": "meter", "make": "M", "model": "1", "source": "S", **model}], bom.size_of({}))[0]
        meter = lambda **kw: dev("A", description="Water flow meter", **kw)
        self.assertIn("Fits: DN50", result(meter(spec="2 inch"), dn=[40, 80])[1])
        for said, listed, usable in (("Modbus", ["Modbus RTU"], True), ("Modbus RTU", ["Modbus"], True), ("Modbus RTU", ["Modbsu"], False), ("Modbus RTU", ["Modbus TCP"], False), (None, ["Modbus RTU"], True)):
            _, text, ok = result(meter(protocol=said), protocols=listed)
            self.assertEqual(ok, usable, (said, listed))
            if ok:
                self.assertIn("Compare: protocol", text, (said, listed))

    def test_load_comes_from_a_model_that_fits(self):
        small = {"match": "meter", "make": "S", "model": "1", "source": "S", "dn": [15, 40], "power_w": 2}
        right = {**small, "make": "R", "dn": [40, 80], "power_w": 6}
        d = survey(devices=[dev("A", description="Water flow meter", spec="DN50"), dev("B", description="Water flow meter", asset="PIPE")], assets=[{"tag": "PIPE", "pipe_dn_mm": 65}])
        self.assertEqual([r["watts"] for r in bom.en.power(d, [small, right])], [6, 6])

    def test_controller_without_network_data_is_not_confirmed(self):
        d = survey(devices=[dev("M1", protocol="Modbus RTU"), dev("S1")], points=[{"tag": "M1.V", "device": "M1", "signal": "COMM"}, {"tag": "S1.P", "device": "S1", "signal": "DI"}])
        small, known = {"name": "Small", "DI": 4}, {"name": "Known", "DI": 16, "serial_ports": 1, "max_devices": 30, "max_comm_points": 100, "protocols": ["Modbus RTU"]}
        lines = lambda frames: {ln["description"]: ln for ln in bom.survey_lines(d, sc.panel_counts(d), 20, sc.module_channels(d), {}, frames=frames)[0]}
        self.assertEqual(lines([small])["Small"]["status"], bom.CONFIRM)
        self.assertIn("RS-485 ports", lines([small])["Small"]["note"])
        self.assertEqual(lines([small, known])["Known"]["status"], bom.SURVEY)

    def test_undecided_network_equipment_keeps_the_allowance(self):
        d = survey(devices=[dev("B", protocol="Modbus TCP"), dev("C", protocol="Modbus TCP")], network_nodes=[{"tag": "SW-1", "name": "Switch", "kind": "switch"}])
        self.assertIn("Ethernet switch", allowances(d))

    def test_price_request_csv_cannot_hold_a_formula(self):
        d = survey(devices=[dev(f"A{i}", description=x + "=1+1", spec=f"DN{i}") for i, x in enumerate(("", "\t", " ", "\r\n"), 15)])
        models = [{"match": "1", "make": "\t=2+2", "model": "X", "source": "S"}]
        self.build(d, "--rfq", "r.csv", profile={"models": models})
        with open(self.dir / "r.csv", newline="", encoding="utf-8-sig") as f:
            cells = [c for r in csv.reader(f) for c in r]
        self.assertTrue(any("2+2" in c for c in cells))
        self.assertFalse([c for c in cells if c.lstrip()[:1] in ("=", "+", "@")])

    def test_a_failed_run_keeps_the_old_files(self):
        self.build(self.meters(), "--rfq", "r.csv", "--boq", "q.xlsx")
        before = {p.name: p.read_bytes() for p in self.dir.glob("[brq].*")}
        d = self.meters()
        d["devices"][0]["description"] = "Changed meter"
        (self.dir / "s.json").write_text(json.dumps(d), encoding="utf-8")
        code = "import sys, bom\ndef fail(*a): raise OSError('disk full')\nbom.boq.write = fail\nsys.argv = ['bom.py', 's.json', 'b.xlsx', '--rfq', 'r.csv', '--boq', 'q.xlsx']\nbom.main()"
        r = subprocess.run([sys.executable, "-c", code], cwd=self.dir, env={**os.environ, "PYTHONPATH": str(ROOT / "scripts")}, capture_output=True, text=True)
        self.assertIn("disk full", r.stderr)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.dir.glob("[brq].*")})


if __name__ == "__main__":
    unittest.main()
