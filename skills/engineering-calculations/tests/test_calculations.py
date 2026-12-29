"""The site is invented. Expected values were worked out by hand from the formulas."""
import copy
import json
import math
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

import openpyxl

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import site_calc as s  # noqa: E402
import survey_common as sc  # noqa: E402

SITE = json.loads((HERE / "files" / "glassworks.json").read_text(encoding="utf-8"))


def site(**asset):
    """A survey with one asset, worked out."""
    data = {"project": {}, "design": asset.pop("design", {}), **{k: [] for k in sc.LISTS}, "assets": [{"tag": "X", "name": "X", **asset}]}
    assert not sc.check(data)[0], sc.check(data)[0]
    return s.Site(data).run()


def of(done, title, item=None):
    return next(c for c in done.calcs if c.title == title and item in (None, c.item))


class Calculations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.done = s.Site(sc.load(str(HERE / "files" / "glassworks.json"))).run()

    def near(self, title, item, want, places=2):
        self.assertAlmostEqual(of(self.done, title, item).result, want, places, title)

    def test_values_worked_out_by_hand(self):
        self.near("Volume from inside dimensions", "TK-01", 6 * 5 * 2.8)
        self.near("Usable volume", "TK-01", 6 * 5 * 2.5)
        self.near("Loss during the night test", "TK-01", 30 * 0.04 / 6)
        self.near("Hydraulic power as measured", "P-01", 5.4936)          # 1000 x 9.81 x 42/3600 x 48 / 1000
        self.near("Efficiency from electricity to water", "P-01", 52.82)   # 5.4936 / 10.4
        self.near("Energy per year", "P-01", 10.4 * 9 * 310)
        self.near("Saving if the pump works at its rated efficiency", "P-01", (10.4 - 5.4936 / 0.666) * 2790, 0)
        self.near("Saving at the head that the system needs", "P-01", 10.4 * 8 / 48 * 2790)
        self.near("Water speed in the pipe", "L-01", 2.321, 3)             # 0.0116667 / 0.00502655
        self.near("Apparent power", "TR-01", 345.02)                      # 1.73205 x 415 x 480 / 1000
        self.near("Load on the transformer", "TR-01", 69.0)
        self.near("Capacitor power to reach the target power factor", "TR-01", 303.62 * (0.53974 - 0.20306), 1)
        self.near("Cooling delivered", "CH-01", 156.28)                   # 32/3.6 x 4.186 x 4.2
        self.near("COP", "CH-01", 3.397, 3)
        self.near("Load on the chiller", "CH-01", 156.277 / (60 * 3.517) * 100)
        self.near("Not accounted for", "Factory water, water", 270)
        self.near("Share not accounted for", "Factory water, water", 10)
        self.near("Storage time of the clean water tanks together", "Site", (75 + 20) / 90 * 24)
        self.near("Use per m² and year", "Grid supply, electricity", 542000 / 5200, 1)

    def test_friction_formula_agrees_with_the_source_in_feet(self):
        ft = 0.3048
        q, d, length = 42 / 3600 / ft ** 3, 0.08 / ft, 120 / ft
        feet = 4.727 * 130 ** -1.852 * d ** -4.871 * length * q ** 1.852
        self.assertAlmostEqual(of(self.done, "Friction loss in straight pipe").result / (feet * ft), 1, 3)

    def test_workbook_gives_the_same_numbers(self):
        if not (shutil.which("soffice") or shutil.which("libreoffice")):
            self.skipTest("LibreOffice is not installed")
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            r = subprocess.run([sys.executable, str(HERE.parent / "scripts/calculate.py"), str(HERE / "files/glassworks.json"), str(tmp / "c.xlsx"), "--json", str(tmp / "c.json")], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            rows = {x[0]: x for x in openpyxl.load_workbook(tmp / "c.xlsx", data_only=True)["Results"].iter_rows(min_row=5, values_only=True)}
            out = json.loads((tmp / "c.json").read_text())
            self.assertGreater(len(out["calculations"]), 40)
            for c in out["calculations"]:
                if c["status"] == s.OPEN:
                    self.assertEqual(rows[c["ref"]][3], "Open", c)
                    self.assertTrue(c["missing"])
                else:
                    self.assertAlmostEqual(rows[c["ref"]][3], c["result"], 3, c)
            wb = openpyxl.load_workbook(tmp / "c.xlsx", data_only=True)
            for ws in wb:
                for row in ws.iter_rows(values_only=True):
                    self.assertFalse([x for x in row if isinstance(x, str) and x.startswith("#")], ws.title)

    def test_missing_input_stays_open_and_is_named(self):
        done = site(type="pump", rating="11 kW")
        c = of(done, "Hydraulic power as measured")
        self.assertEqual((c.status, c.result, c.missing), (s.OPEN, None, ["Flow (m³/h)", "Total head (m)"]))
        self.assertFalse(done.savings)
        self.assertEqual(of(done, "Energy per year").missing, ["Electrical input power, measured (kW)", "Running hours (h/day)"])  # the motor rating is not a measurement

    def test_assumptions_are_marked(self):
        done = site(type="tank", rating="5,000 L")
        c = of(done, "Usable volume")
        self.assertEqual((c.result, c.status), (5, s.ASSUMES))
        done = site(type="tank", name="Domestic and fire tank", rating="5,000 L")
        self.assertEqual(of(done, "Usable volume").missing, ["Fire reserve (m³)"])

    def test_impossible_results_are_not_presented(self):
        done = site(type="pump", engineering={"flow_m3h": 100, "head_m": 50, "input_kw": 5, "hours_per_day": 5, "pump_efficiency_percent": 70, "motor_efficiency_percent": 90})
        self.assertEqual(of(done, "Efficiency from electricity to water").status, s.CHECK)
        self.assertFalse(done.savings)
        done = site(type="chiller", engineering={"flow_m3h": 30, "supply_c": 12, "return_c": 7, "input_kw": 40})
        self.assertEqual(of(done, "Cooling delivered").status, s.CHECK)
        self.assertEqual(of(done, "COP").status, s.CHECK)

    def test_contradictions(self):
        said = " ".join(t for _, t in self.done.checks)
        for part in ("84 m³ against 100 m³", "more than the motor rating of 2.2 kW", "E-05: 2323 kWh/day"):
            self.assertIn(part, said)
        data = copy.deepcopy(SITE)
        for k in sc.LISTS:
            data.setdefault(k, [])
        data["consumption"][1]["from"] = "2025-01-20"
        data["consumption"][-1]["to"] = "2025-12-30"
        done = s.Site(data).run()
        said = " ".join(t for _, t in done.checks)
        self.assertIn("E-01 and E-02 cover the same days", said)
        self.assertIn("do not cover the same days, so no balance is made", said)
        self.assertFalse([c for c in done.calcs if c.title == "Not accounted for"])

    def test_other_liquid_needs_its_own_values(self):
        self.assertIn("Density of glycol mix (kg/m³)", of(self.done, "Cooling delivered", "CH-02").missing)

    def test_single_phase_and_unknown_phase(self):
        c = of(site(phases=1, engineering={"volts": 230, "amps": 10, "power_factor": 0.9}), "Active power")
        self.assertAlmostEqual(c.result, 2.07)
        done = site(engineering={"volts": 230, "amps": 10, "power_factor": 0.9})
        self.assertFalse(done.calcs)
        self.assertIn("Record 'phases'", done.checks[0][1])

    def test_ratings_in_words(self):
        for text, field, want in (("7.5 kW", "motor_kw", 7.5), ("10 HP, 2900 rpm", "motor_kw", 7.457), ("1,250 kVA", "rated_kva", 1250), ("120 TR", "rated_cooling_kw", 422.04), ("20 m³/h at 45 m head", "rated_head_m", 45),
                                  ("20 m³/h at 45 m head", "rated_flow_m3h", 20), ("20 m³/h", "volume_m3", None), ("5.5 kW / 7.5 kW", "motor_kw", None), ("400 V", "motor_kw", None)):
            self.assertEqual(s.in_text(text, s.PLATE[field]), want, (text, field))

    def test_kinds(self):
        for name, want in (("Chilled water pump 1", "pump"), ("Pump panel", ""), ("Tank to garden line", "pipe"), ("Cooling tower fan", "air"), ("Water-cooled chiller 2", "chiller"), ("Chiller panel", ""), ("Overhead tank", "tank"), ("Office printer", ""), ("Heat pump 1", "")):
            self.assertEqual(s.kind({"name": name}), want, name)

    def test_monitoring_points(self):
        data = sc.load(str(HERE / "files" / "glassworks.json"))
        points, left = s.monitoring(data)
        row = {(p["tags"][0], p["measure"]): p for p in points}
        self.assertEqual(row["TR-01", "Electrical energy"]["status"], "Have, existing")
        self.assertEqual(row["TK-01", "Level"]["status"], "In the survey, new")
        self.assertEqual(row["P-01", "Water flow"]["status"], "Missing")
        self.assertIn("DN100, about 42 m³/h", row["P-01", "Water flow"]["select"])
        self.assertEqual({t for t, _ in left}, {"FP-01", "TK-03"})
        data["assets"][3]["monitor"] = False
        self.assertIn("P-01", {t for t, _ in s.monitoring(data)[1]})

    def test_format_errors_are_reported(self):
        data = {"project": {}, "design": {"target_power_factor": 1.2}, **{k: [] for k in sc.LISTS}, "assets": [{"tag": "X", "engineering": {"flow": 1, "power_factor": 1.4, "supply_c": -5}}],
                "consumption": [{"id": "a", "medium": "water", "unit": "m³", "from": "2025-02-30", "to": "2025-03-01"}]}
        said = " ".join(sc.check(data)[0])
        for part in ("engineering.flow is not a known field", "engineering.power_factor is not", "'from' must be a date", "target_power_factor"):
            self.assertIn(part, said)
        self.assertNotIn("supply_c", said)

    def test_empty_and_large_site(self):
        self.assertEqual(s.Site({"project": {}, "design": {}, **{k: [] for k in sc.LISTS}}).run().calcs, [])
        data = {"project": {}, "design": {}, **{k: [] for k in sc.LISTS}, "assets": [{**SITE["assets"][3], "tag": f"P-{i:04}"} for i in range(1500)]}
        self.assertGreater(len(s.Site(data).run().calcs), 10000)


if __name__ == "__main__":
    unittest.main()
