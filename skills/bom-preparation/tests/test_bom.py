"""Run: python3 -m unittest discover -s tests   (from the skill folder)"""
import csv
import json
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
    def test_only_new_devices_are_bought(self):
        got, left = lines(survey(devices=[dev("A"), dev("B"), dev("C", "existing"), dev("D", "unknown")]))
        self.assertEqual([x["qty"] for x in got if x["category"] == bom.FIELD], [2])
        self.assertEqual({x[0] for x in left if x[1] != "Cable"}, {"C", "D"})

    def test_module_boundary(self):
        for n, want in ((6, 1), (7, 2)):  # 6 x 1.2 = 7.2 fits 8 channels, 7 x 1.2 = 8.4 does not
            d = survey(devices=[dev("A")], points=[{"tag": f"A.{i}", "device": "A", "signal": "AI"} for i in range(n)])
            self.assertEqual([x["qty"] for x in lines(d)[0] if x["category"] == bom.IO], [want])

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

    def test_unknown_pipe_size(self):
        got = allowances(survey(devices=[dev("W", description="Water meter")]))["Isolation valve for inline meter"]
        self.assertEqual((got["qty"], got["status"]), (2, bom.CONFIRM))
        for spec, want in (("pulse", bom.CONFIRM), ("DN50, pulse", bom.SURVEY), ("clamp-on", bom.SURVEY)):
            self.assertEqual(lines(survey(devices=[dev("W", description="Water meter", spec=spec)]))[0][0]["status"], want)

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


if __name__ == "__main__":
    unittest.main()
