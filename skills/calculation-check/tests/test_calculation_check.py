"""The sites are invented. Each planted error must show as a difference."""
import copy
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

import openpyxl

HERE = pathlib.Path(__file__).resolve().parent
SKILLS = HERE.parents[1]
ROOT = SKILLS.parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import check_calculations as cc  # noqa: E402
import second_method as m  # noqa: E402

GLASS = SKILLS / "engineering-calculations/tests/files/glassworks.json"
OFFICE = shutil.which("soffice") or shutil.which("libreoffice")


def run(script, *args, ok=0):
    r = subprocess.run([sys.executable, str(SKILLS / script), *map(str, args)], capture_output=True, text=True)
    assert r.returncode == ok, r.stdout + r.stderr
    return r.stdout + r.stderr


def differ(rep):
    return [r for r in rep.rows if r["status"] == cc.DIFFERS]


class Method(unittest.TestCase):
    def test_published_examples(self):
        for r in m.published():
            self.assertTrue(r[5], r)

    def test_first_method_on_published_examples(self):
        """The formulas of the pack, on the same published examples."""
        sys.path.insert(0, str(SKILLS / "engineering-calculations/scripts"))
        import site_calc as s
        import survey_common as sc
        engineering = {"P": {"flow_m3h": 1440, "head_m": 54, "input_kw": 325, "density_kg_m3": 996}, "C": {"flow_m3h": 2310 * m.GPM, "supply_c": 44 / 1.8 - 32 / 1.8, "return_c": 54.4 / 1.8 - 32 / 1.8, "volts": 4160, "amps": 100, "power_factor": 0.9},
                       "B": {"input_kw": 627, "power_factor": 0.72}, "L": {"flow_m3h": 40 * m.GPM, "inside_diameter_mm": 50.8, "pipe_length_m": 8 * 0.3048, "roughness_c": 150}}
        kind = {"P": "pump", "C": "chiller", "B": "main panel", "L": "pipe"}
        data = {"project": {}, "design": {"target_power_factor": 0.95}, **{k: [] for k in sc.LISTS}, "assets": [{"tag": t, "name": kind[t], "type": kind[t], "engineering": e} for t, e in engineering.items()]}
        got = {(c.item, c.title): c.result for c in s.Site(data).run().calcs}
        for key, want, room in ((("P", "Hydraulic power as measured"), 211, 0.5), (("P", "Efficiency from electricity to water"), 65, 0.5), (("C", "Cooling in tons of refrigeration"), 1000, 5), (("C", "Active power"), 648.5, 0.2),
                                (("B", "Capacitor power to reach the target power factor"), 398, 0.5), (("L", "Friction loss in straight pipe"), 0.248 * 0.3048, 0.001)):
            self.assertAlmostEqual(got[key], want, delta=room, msg=key)

    def test_nothing_is_imported_from_the_checked_scripts(self):
        for f in ("second_method.py", "check_calculations.py"):
            text = (HERE.parent / "scripts" / f).read_text(encoding="utf-8")
            for name in ("site_calc", "survey_common", "engineering", "roi", "bom", "io_summary"):
                self.assertNotRegex(text, rf"(?m)^\s*(import|from) {name}\b")

    def test_channels_and_cable(self):
        self.assertEqual((m.with_spare(10, 20), m.with_spare(10, 33.3), m.with_spare(0, 20)), (12, 14, 0))
        self.assertEqual((m.fill(17, 16), m.fill(16, 16), m.fill(0, 8)), (2, 1, 0))
        self.assertEqual((m.metres_to_buy([100], 10), m.metres_to_buy([100.1], 10), m.metres_to_buy([100], 10, 305)), (110, 111, 305))
        self.assertIsNone(m.end_voltage(100, 5))

    def test_tag_ranges(self):
        self.assertEqual(cc.expand("FM-09 to FM-11, X-1, AHU-1-T to AHU-2-T"), ["FM-09", "FM-10", "FM-11", "X-1", "AHU-1-T", "AHU-2-T"])


class Calculations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = pathlib.Path(cls.tmp.name)
        run("engineering-calculations/scripts/calculate.py", GLASS, cls.out / "c.xlsx", "--json", cls.out / "c.json")
        cls.data = json.loads((cls.out / "c.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def check(self, data, survey=GLASS):
        f = self.out / "changed.json"
        f.write_text(json.dumps(data), encoding="utf-8")
        rep = cc.Report()
        cc.check_calculations(rep, cc.Survey(survey), f)
        return rep

    def test_right_results_agree_and_every_wrong_one_is_found(self):
        rep = self.check(self.data)
        self.assertFalse(differ(rep))
        self.assertGreater(rep.count(cc.AGREES), 25)
        self.assertEqual(rep.count(cc.SKIPPED), 0)
        for i, c in enumerate(self.data["calculations"]):
            if c["result"]:
                bad = copy.deepcopy(self.data)
                bad["calculations"][i]["result"] *= 1.03
                self.assertEqual([(r["item"], r["what"]) for r in differ(self.check(bad))], [(c["item"], c["title"])])

    def test_open_in_the_file_but_not_here(self):
        bad = copy.deepcopy(self.data)
        next(c for c in bad["calculations"] if c["title"] == "COP" and c["result"])["result"] = None
        self.assertEqual(len(differ(self.check(bad))), 1)

    def test_unknown_result_is_named_and_not_passed(self):
        bad = copy.deepcopy(self.data)
        bad["calculations"].append({**bad["calculations"][0], "title": "Something new", "result": 5})
        rep = self.check(bad)
        self.assertEqual([r["what"] for r in rep.rows if r["status"] == cc.SKIPPED], ["Something new"])

    def test_overlapping_bills_show(self):
        site = json.loads(GLASS.read_text(encoding="utf-8"))
        site["consumption"][1]["from"] = "2025-01-10"
        f = self.out / "overlap.json"
        f.write_text(json.dumps(site), encoding="utf-8")
        run("engineering-calculations/scripts/calculate.py", f, self.out / "o.xlsx", "--json", self.out / "o.json")
        self.assertIn("Average use per day", [r["what"] for r in differ(self.check(json.loads((self.out / "o.json").read_text(encoding="utf-8")), f))])

    @unittest.skipUnless(OFFICE, "LibreOffice is not installed")
    def test_workbook_and_output(self):
        said = run("calculation-check/scripts/check_calculations.py", GLASS, self.out / "k.xlsx", "--calculations", self.out / "c.xlsx", "--json", self.out / "k.json", "--strict")
        self.assertIn("not a check by an engineer", said)
        wb = openpyxl.load_workbook(self.out / "k.xlsx")
        self.assertEqual(wb.sheetnames, ["Read First", "Differences", "All Figures", "Not Compared", "Published Examples", "Method", "Engineer"])
        self.assertFalse([c.value for r in wb["Engineer"].iter_rows(min_row=4, min_col=2) for c in r if c.value])


@unittest.skipUnless(OFFICE, "LibreOffice stores the results that this test reads")
class Files(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = o = pathlib.Path(cls.tmp.name)
        cls.survey, cls.roi = ROOT / "examples/survey.json", ROOT / "examples/roi-inputs.json"
        (o / "prices.csv").write_text('description,spec,unit_price\nTank level transmitter,"0-4 m, 4-20 mA",12500.55\n', encoding="utf-8")
        run("io-summary/scripts/io_summary.py", cls.survey, o / "io.xlsx")
        run("bom-preparation/scripts/bom.py", cls.survey, o / "b.xlsx", "--prices", o / "prices.csv")
        run("solution-document/scripts/solution_document.py", cls.survey, o / "s.docx", "--roi", cls.roi)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def report(self, f, path, *more):
        rep = cc.Report()
        f(rep, *more, path) if more[0] == self.roi else f(rep, cc.Survey(more[0]), path)
        return rep

    def edited(self, name, sheet, cell, value):
        wb = openpyxl.load_workbook(self.out / name, data_only=True)
        wb[sheet][cell] = value
        wb.save(self.out / "edited.xlsx")
        return self.out / "edited.xlsx"

    def test_files_agree(self):
        for f, name, source in ((cc.check_io, "io.xlsx", self.survey), (cc.check_bom, "b.xlsx", self.survey), (cc.check_roi, "s.docx", self.roi)):
            rep = self.report(f, self.out / name, source)
            self.assertFalse(differ(rep) + [r for r in rep.rows if r["status"] == cc.SKIPPED], name)
            self.assertGreater(rep.count(cc.AGREES), 14)

    def test_planted_errors_in_io(self):
        for sheet, cell, value in (("Summary", "B9", 6), ("IO List", "A5", "NOT-A-TAG"), ("Modules", "F5", 2), ("Modules", "G7", 3), ("Network", "C2", 3), ("Network", "E2", 2), ("Gateway Sizing", "D10", 19), ("Gateway Sizing", "I10", 80)):
            self.assertTrue(differ(self.report(cc.check_io, self.edited("io.xlsx", sheet, cell, value), self.survey)), (sheet, cell))

    def test_planted_errors_in_bom(self):
        wb = openpyxl.load_workbook(self.out / "b.xlsx", data_only=True)
        rows = {str(r[2].value): r for r in wb["BOM"].iter_rows(min_row=5)}
        level, cable = rows["Tank level transmitter"], rows["2-core shielded 1.0 mm²"]
        heads = [c.value for c in wb["BOM"][4]]
        amount = level[heads.index("Amount")].coordinate
        qty = heads.index("Qty")
        for cell, value in ((level[qty].coordinate, 2), (amount, 12000), (cable[qty].coordinate, cable[qty].value + 1), (level[heads.index("Quantity basis")].coordinate, "PT-01")):
            self.assertTrue(differ(self.report(cc.check_bom, self.edited("b.xlsx", "BOM", cell, value), self.survey)), cell)

    def test_planted_errors_in_roi(self):
        for change in ({"discount_percent": 12}, {"first_year_percent": 100}, {"period_years": 4}):
            f = self.out / "roi.json"
            f.write_text(json.dumps({**json.loads(self.roi.read_text(encoding="utf-8")), **change}), encoding="utf-8")
            rep = cc.Report()
            cc.check_roi(rep, f, self.out / "s.docx")
            self.assertTrue(differ(rep), change)

    def test_formula_without_a_stored_result_is_not_passed(self):
        wb = openpyxl.load_workbook(self.out / "io.xlsx")
        wb.save(self.out / "bare.xlsx")  # openpyxl drops the stored results
        rep = self.report(cc.check_io, self.out / "bare.xlsx", self.survey)
        self.assertTrue([r for r in rep.rows if r["status"] == cc.SKIPPED and "stored result" in r["note"]])

    def test_survey_is_the_reference(self):
        """A survey that changed after the file was made shows as a difference."""
        data = json.loads(self.survey.read_text(encoding="utf-8"))
        data["points"].pop()
        f = self.out / "later.json"
        f.write_text(json.dumps(data), encoding="utf-8")
        self.assertTrue(differ(self.report(cc.check_io, self.out / "io.xlsx", f)))


if __name__ == "__main__":
    unittest.main()
