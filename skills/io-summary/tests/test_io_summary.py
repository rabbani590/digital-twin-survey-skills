"""Run: python3 -m unittest discover -s tests   (from the skill folder)"""
import collections
import csv
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / "scripts"


def run(script, *args):
    return subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], capture_output=True, text=True)


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = pathlib.Path(t.name)

    def survey(self, **data):
        path = self.dir / "survey.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def suggest(self, path, *extra):
        out = self.dir / "out.json"
        r = run("suggest_points.py", path, out, *extra)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(out.read_text(encoding="utf-8")), r.stdout


class IoSummary(Base):
    def test_every_template_builds(self):
        types = json.loads((SCRIPTS.parent / "references/point-templates.json").read_text(encoding="utf-8"))["equipment_types"]
        for key, t in types.items():
            if t.get("read_only"):
                signals = {p["signal"] for g in ("wired", "bus", "no_bus") for p in t.get(g, [])}
                self.assertFalse(signals & {"AO", "DO"}, key)
        path = self.survey(assets=[{"tag": f"A{i}", "name": k.replace("_", " "), "system": t["system"],
                                    "notes": "CO2 and temperature" if k == "iaq_sensor" else ""}
                                   for i, (k, t) in enumerate(types.items())])
        data, _ = self.suggest(path, "--include-control")
        self.assertEqual({d["asset"] for d in data["devices"]}, {a["tag"] for a in data["assets"]})
        self.assertTrue(all(p["assumed"] for p in data["points"]))

    def test_airport_equipment_is_read_only_and_places_are_ignored(self):
        names = {"PBB": ("Boarding bridge gate 4", "other"), "PCA": ("PCA unit", "hvac"), "AHU": ("Air handling unit, departures", "hvac"), "CCR": ("Constant current regulator", "electrical"), "BHS": ("Baggage carousel", "other")}
        path = self.survey(assets=[{"tag": t, "name": n, "system": s, "monitor": True} for t, (n, s) in names.items()])
        data, _ = self.suggest(path, "--include-control")
        self.assertEqual({d["asset"] for d in data["devices"]}, set(names))
        of = {d["tag"]: d["asset"] for d in data["devices"]}
        self.assertEqual({of[p["device"]] for p in data["points"] if p["signal"] in ("AO", "DO")}, {"AHU"})
        data, text = self.suggest(self.survey(assets=[{"tag": "X", "name": "Diesel tank, water level", "system": "other", "monitor": True}]))
        self.assertFalse(data["points"])

    def test_air_quality_needs_named_parameters(self):
        base = {"description": "Air quality sensor", "system": "air_quality", "status": "new"}
        path = self.survey(devices=[{**base, "tag": "AQ-1"}, {**base, "tag": "AQ-2", "spec": "CO2, humidity, carbon monoxide"}])
        data, text = self.suggest(path)
        self.assertEqual({p["tag"] for p in data["points"]}, {"AQ-2.CO2", "AQ-2.RH", "AQ-2.CO"})
        self.assertIn("QUESTION: what should AQ-1 measure?", text)
        self.assertTrue(any(g["item"] == "What to measure with AQ-1" for g in data["gaps"]))

    def test_temperature_and_humidity_do_not_answer_air_quality(self):
        devices = [{"tag": "AQ-1", "description": "Air quality, temperature and humidity sensor", "status": "new"},
                   {"tag": "AQ-2", "description": "Air quality sensor", "spec": "PM2.5, temperature", "status": "new"}]
        data, text = self.suggest(self.survey(devices=devices))
        self.assertEqual({p["tag"] for p in data["points"]}, {"AQ-1.TMP", "AQ-1.RH", "AQ-2.PM25", "AQ-2.TMP"})
        self.assertIn("QUESTION: which pollutants should AQ-1 measure?", text)
        self.assertIn("Which pollutants to measure with AQ-1", [g["item"] for g in data["gaps"]])

    def test_hospital_gas_meters_by_their_plain_names(self):
        names = ["Oxygen flow meter", "CO2 flow meter", "N2O flow meter", "Vacuum flow meter", "Air flow meter"]
        devices = [{"tag": f"G-{i}", "description": n, "spec": "1 inch, 7 bar" if n.startswith("Air") else "1 inch", "system": "other", "status": "new"} for i, n in enumerate(names)]
        devices += [{"tag": "R-1", "description": "CO2 sensor", "spec": "Room, 4-20 mA", "system": "air_quality", "status": "new"},
                    {"tag": "E-1", "description": "Energy meter", "spec": "Oxygen plant panel", "system": "electrical", "status": "new"}]
        path = self.survey(devices=devices)
        raw = json.loads(path.read_text(encoding="utf-8"))
        raw["project"] = {"name": "T", "site_type": "hospital"}
        path.write_text(json.dumps(raw), encoding="utf-8")
        data, _ = self.suggest(path)
        gas = [g["item"] for g in data["gaps"] if "medical gas flow meter" in g["item"]]
        self.assertEqual(gas, ["10 assumed points on G-0 to G-4 (medical gas flow meter)"])
        self.assertEqual({p["tag"] for p in data["points"] if p["device"] == "R-1"}, {"R-1.CO2"})
        self.assertIn("E-1.KWH", {p["tag"] for p in data["points"]})

    def test_drive_on_a_compressor_reads_the_drive(self):
        data, text = self.suggest(self.survey(
            assets=[{"tag": "C-1", "name": "Refrigeration compressor", "system": "other"}],
            devices=[{"tag": "D-1", "description": "VFD interface", "asset": "C-1", "status": "new"}, {"tag": "D-2", "description": "Controller gateway", "asset": "C-1", "status": "new"},
                     {"tag": "D-3", "description": "Ammonia flow meter", "asset": "C-1", "status": "new"}, {"tag": "D-4", "description": "New vibration transmitter", "asset": "C-1", "status": "new"}]))
        by = {}
        for p in data["points"]:
            by.setdefault(p["device"], set()).add(p["tag"].split(".")[1])
        self.assertIn("HZ", by["D-1"])
        self.assertIn("PS", by["D-2"])
        self.assertIn("DEN", by["D-3"])
        self.assertEqual(by["D-4"], {"VIB"})

    def test_client_wishes_replace_the_standard_list(self):
        wishes = ["Return air temperature", "Supply air temperature", "Temperature setpoint", "Actuator command", "Actuator feedback", "Filter status", "Fire damper status", "On/off", "Colour of the door"]
        path = self.survey(assets=[{"tag": "AHU-1", "name": "AHU", "system": "hvac", "wanted_points": wishes}])
        data, text = self.suggest(path)
        self.assertEqual({p["tag"].split(".")[-1] for p in data["points"]}, {"RAT", "SAT", "SP", "CHVF", "FLT", "FDS", "RUN"})
        self.assertIn("'Actuator command' on AHU-1 is a command", text)
        self.assertIn("'Colour of the door' on AHU-1 has no standard signal", text)
        self.assertIn("CHV", {p["tag"].split(".")[-1] for p in self.suggest(path, "--include-control")[0]["points"]})

    def test_replaced_covered_and_converter_devices_get_no_points(self):
        base = {"description": "Electromagnetic water meter", "system": "water"}
        data, text = self.suggest(self.survey(devices=[{**base, "tag": "W-OLD", "status": "existing"}, {**base, "tag": "W-1", "status": "new", "replaces": "W-OLD"},
            {**base, "tag": "W-2", "status": "new", "covered_by": "W-1"}, {**base, "tag": "W-3", "status": "new", "source": "calculated"},
            {"tag": "B-1", "description": "LoRaWAN pulse counter", "status": "new", "reads": ["W-1"]}]))
        self.assertEqual({p["device"] for p in data["points"]}, {"W-1"})
        self.assertIn("pass on the signals", text)

    def test_water_quality_needs_named_parameters(self):
        base = {"description": "Water quality sensor", "system": "water", "status": "new"}
        data, text = self.suggest(self.survey(devices=[{**base, "tag": "Q-1"}, {**base, "tag": "Q-2", "spec": "pH, free chlorine"}]))
        self.assertEqual({p["tag"] for p in data["points"]}, {"Q-2.PH", "Q-2.CL"})
        self.assertIn("what should Q-1 measure in the water", text)

    def test_meter_names(self):
        names = ["Multifunction energy meter", "Multi-function energy meter", "Multi-function meter", "Medical gas flow meter"]
        data, _ = self.suggest(self.survey(devices=[{"tag": f"M-{i}", "description": n, "status": "new"} for i, n in enumerate(names)]))
        self.assertEqual({p["device"] for p in data["points"]}, {"M-0", "M-1", "M-2", "M-3"})

    def test_same_assumption_is_one_gap(self):
        data, _ = self.suggest(self.survey(devices=[{"tag": f"EM-{i:02}", "description": "Energy meter", "status": "new"} for i in range(1, 41)]))
        self.assertEqual([g["item"] for g in data["gaps"]], ["240 assumed points on EM-01 to EM-40 (energy meter)"])

    def test_control_is_opt_in_and_never_on_fire_pumps(self):
        path = self.survey(assets=[{"tag": "FP", "name": "Fire pump 1", "system": "water"},
                                   {"tag": "P", "name": "Transfer pump 1", "system": "water"}])
        self.assertFalse({p["signal"] for p in self.suggest(path)[0]["points"]} & {"AO", "DO"})
        data, _ = self.suggest(path, "--include-control")
        self.assertEqual([p["device"] for p in data["points"] if p["signal"] == "DO"], ["IF-P"])

    def test_read_only_equipment_never_gets_commands(self):
        names = ["Lift 1", "Escalator 2", "Fire pump", "Gas detector", "CO sensor", "Autoclave", "Medical gas",
                 "Medical vacuum plant", "Isolation room pressure monitor", "Fume hood", "Furnace", "Diesel tank"]
        data, _ = self.suggest(self.survey(assets=[{"tag": f"A{i}", "name": n} for i, n in enumerate(names)]),
                               "--include-control")
        self.assertEqual({d["asset"] for d in data["devices"]}, {f"A{i}" for i in range(len(names))})
        self.assertFalse({p["signal"] for p in data["points"]} & {"AO", "DO"})

    def test_surveyed_equipment_is_left_alone_and_unknown_is_reported(self):
        path = self.survey(assets=[{"tag": "P", "name": "Pump", "system": "water"}, {"tag": "L", "name": "Weighbridge"}],
                           devices=[{"tag": "D", "asset": "P"}],
                           points=[{"tag": "D.1", "device": "D", "signal": "DI"}])
        data, text = self.suggest(path, "--all-equipment")
        self.assertEqual(len(data["points"]), 1)
        self.assertIn("L: no standard points", text)

    def test_counts_and_module_rounding(self):
        path = self.survey(panels=[{"tag": "R1"}], devices=[{"tag": "D", "panel": "R1"}],
                           points=[{"tag": f"P{i}", "device": "D", "signal": "AI"} for i in range(7)])
        r = run("io_summary.py", path, self.dir / "x.xlsx", "--csv", self.dir / "x.csv")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("AI 7", r.stdout)
        self.assertIn("20% spare: AI 2", r.stdout)  # 7 x 1.2 = 8.4 channels, so two modules of 8
        with open(self.dir / "x.csv", encoding="utf-8-sig") as f:
            self.assertEqual(collections.Counter(x["Signal"] for x in csv.DictReader(f)), {"AI": 7})

    def test_broken_link_stops(self):
        path = self.survey(points=[{"tag": "P", "device": "missing", "signal": "AI"}])
        self.assertNotEqual(run("io_summary.py", path, self.dir / "x.xlsx").returncode, 0)


class Scope(Base):
    TRIALS = pathlib.Path(__file__).resolve().parent / "trials"

    def test_trials_fill_only_what_was_asked_for(self):
        for name in ("hospital", "hotel", "textile-factory"):
            before = json.loads((self.TRIALS / f"{name}.json").read_text(encoding="utf-8"))
            data, text = self.suggest(self.TRIALS / f"{name}.json")
            with self.subTest(name):
                self.assertEqual({d["tag"] for d in data["devices"]}, {d["tag"] for d in before["devices"]})
                self.assertEqual({p["device"] for p in data["points"]}, {d["tag"] for d in before["devices"]})
                self.assertIn("0 not matched", text)
                self.assertIn("Not filled", text)
                r = run("io_summary.py", self.dir / "out.json", self.dir / "x.xlsx")
                self.assertEqual(r.returncode, 0, r.stderr)

    def test_all_equipment_still_respects_monitor_false(self):
        for name in ("hospital", "hotel", "textile-factory"):
            data, _ = self.suggest(self.TRIALS / f"{name}.json", "--all-equipment")
            declined = {a["tag"] for a in data["assets"] if a.get("monitor") is False}
            self.assertTrue(declined)
            self.assertFalse(declined & {d.get("asset") for d in data["devices"]})

    def test_monitor_true_is_filled(self):
        data, text = self.suggest(self.survey(assets=[
            {"tag": "A", "name": "AHU", "monitor": True}, {"tag": "B", "name": "AHU"}, {"tag": "C", "name": "AHU", "monitor": False}]))
        self.assertEqual({d["asset"] for d in data["devices"]}, {"A"})
        self.assertIn("B (AHU)", text)

    def test_several_panels_ask_a_question(self):
        path = self.survey(assets=[{"tag": "A", "name": "AHU"}], panels=[{"tag": "P1"}, {"tag": "P2"}])
        self.assertIn("QUESTION: which panel", self.suggest(path)[1])
        data, text = self.suggest(path, "--panel", "P2")
        self.assertNotIn("QUESTION", text)
        self.assertEqual({d["panel"] for d in data["devices"]}, {"P2"})

    def test_device_output_follows_the_survey(self):
        data, _ = self.suggest(self.survey(devices=[
            {"tag": "W", "description": "Temperature humidity sensor", "protocol": "LoRaWAN"},
            {"tag": "C", "description": "CO sensor", "spec": "4-20 mA"},
            {"tag": "M", "description": "Energy meter", "spec": "pulse output"}]))
        got = collections.Counter((p["device"], p["signal"]) for p in data["points"])
        self.assertEqual(got, {("W", "COMM"): 2, ("C", "AI"): 1, ("M", "DI"): 1})

    def test_ambiguous_and_misspelt_names_are_never_guessed(self):
        data, text = self.suggest(self.survey(assets=[{"tag": "B", "name": "Boiler"}, {"tag": "C", "name": "Chillar"}]))
        self.assertEqual(data["points"], [])
        self.assertIn("Could be: steam boiler, hot water boiler", text)
        self.assertIn("Did you mean: chiller", text)

    def test_quantity_field_stops_instead_of_undercounting(self):
        path = self.survey(assets=[{"tag": "A", "name": "AHU", "quantity": 5}])
        r = run("suggest_points.py", path, self.dir / "o.json")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("quantity", r.stderr)


class EquipmentList(Base):
    def convert(self, text):
        path = self.dir / "list.csv"
        path.write_text(text, encoding="utf-8")
        out = self.dir / "from-list.json"
        r = run("list_to_survey.py", path, out, "--project", "Test")
        return r, json.loads(out.read_text(encoding="utf-8")) if out.exists() else None

    def test_expands_and_flags_unclear_quantities(self):
        r, data = self.convert("name,quantity,tag,floor,monitor,source\nAHU,3,,Roof,yes,ahu 3 nos\nAHU,1,AHU-02,,,\nCold room,3-4,,,no,3 or 4\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([a["tag"] for a in data["assets"]], ["AHU-01", "AHU-03", "AHU-04", "AHU-02", "COLD-ROOM"])
        self.assertIn("'3-4' in the notes", data["gaps"][0]["item"])
        self.assertEqual([a.get("monitor") for a in data["assets"]], [True, True, True, None, False])

    def test_refuses_to_overwrite_or_accept_a_rating_as_a_quantity(self):
        self.assertNotEqual(self.convert("name,quantity\nTransformer,1000\n")[0].returncode, 0)
        self.assertEqual(self.convert("name\nAHU\n")[0].returncode, 0)
        self.assertNotEqual(self.convert("name\nAHU\n")[0].returncode, 0)

    def test_every_template_names_its_evidence(self):
        d = json.loads((SCRIPTS.parent / "references/point-templates.json").read_text(encoding="utf-8"))
        for key, t in d["equipment_types"].items():
            self.assertTrue(t["sources"] or t["practice_only"], key)
            self.assertLessEqual(set(t["sources"]), set(d["sources"]))


if __name__ == "__main__":
    unittest.main()
