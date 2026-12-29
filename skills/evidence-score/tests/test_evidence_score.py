"""The sites are invented. Scores were worked out by hand from the rules."""
import copy
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

import openpyxl

HERE = pathlib.Path(__file__).resolve().parent
SKILLS, ROOT = HERE.parents[1], HERE.parents[2]
sys.path.insert(0, str(HERE.parent / "scripts"))
import evidence as ev  # noqa: E402
import evidence_score as es  # noqa: E402
import survey_common as sc  # noqa: E402

GLASS = SKILLS / "engineering-calculations/tests/files/glassworks.json"
CLINIC = SKILLS / "engineering-design/tests/files/clinic-design.json"
MEASURED = {"kind": "measured", "what": "0.04 m in 6 h", "source": "Night sheet ZQX7"}
PHOTO = {"kind": "photo", "source": "photos/seal-ZQX7.jpg"}


def run(script, *args):
    r = subprocess.run([sys.executable, str(SKILLS / script), *map(str, args)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout


def survey(**kw):
    return {"project": {}, "design": {}, **{k: [] for k in sc.LISTS}, **kw}


def finding(**kw):
    data = survey(zones=[{"id": "Z", "name": "Pump room", "floor": "G"}], floors=[{"id": "G"}], assets=[{"tag": "P-01", "zone": "Z"}], findings=[{"location": "P-01", "observation": "Seal leak", "recommendation": "Replace the seal", **kw}])
    assert not sc.check(data)[0], sc.check(data)[0]
    return ev.score(es.findings(data)[0][0]["rows"])


class Rules(unittest.TestCase):
    def test_findings(self):
        self.assertEqual(finding()[:2], (None, "Blocked"))
        self.assertEqual(finding(evidence="Looks wet")[:2], (35, "Weak"))            # (1x3 + 0 + 4) / 20
        self.assertEqual(finding(evidence_items=[{"kind": "seen"}])[:2], (50, "Fair"))  # (2x3 + 0 + 4) / 20
        self.assertEqual(finding(photos=[{"file": "a.jpg"}])[:2], (65, "Fair"))      # (3x3 + 0 + 4) / 20
        self.assertEqual(finding(evidence_items=[MEASURED, PHOTO])[:2], (95, "Strong"))  # (4x3 + 3 + 4) / 20

    def test_assumption_holds_the_score_down(self):
        self.assertEqual(finding(evidence_items=[{"kind": "assumed", "checked": True}])[:2], (35, "Weak"))
        value, band, why = ev.score([ev.row("a", 1, "", 1, True)] + [ev.row("b", 4, "", 9)])
        self.assertEqual((value, band), (49, "Weak"))
        self.assertIn("Held at 49", why)

    def test_missing_needed_evidence_blocks_whatever_else_is_there(self):
        self.assertIsNone(ev.score([ev.row("a", 0, "", 1, True)] + [ev.row("b", 4, "", 99)])[0])

    def test_checked_and_repeated_evidence(self):
        self.assertEqual(ev.grade({**PHOTO, "checked": True})[0], 4)
        self.assertEqual(ev.grade({"kind": "published", "source": "https://example.org", "checked": True})[0], 2)
        self.assertEqual(finding(evidence_items=[PHOTO, dict(PHOTO)])[0], 65)  # the same photo twice is one source

    def test_survey_check(self):
        base = {"location": "x", "observation": "y"}
        for bad in ("text", [1], [{"kind": "guess"}], [{"kind": "measured"}], [{"kind": "published", "source": "a book"}], [{"kind": "seen", "checked": "yes"}]):
            self.assertTrue(sc.check(survey(findings=[{**base, "evidence_items": bad}]))[0], bad)
            self.assertTrue(sc.check(survey(decisions=[{"id": "D", "options": [{"name": "A", "evidence_items": bad}]}]))[0], bad)

    def test_options_do_not_use_judgement_scores(self):
        data = json.loads(CLINIC.read_text(encoding="utf-8"))
        before = [ev.score(i["rows"]) for i in es.options(sc.load(str(CLINIC)))]
        for d in data["decisions"]:
            for o in d["options"]:
                o["scores"], o["suggested_scores"] = {c["name"]: 5 for c in d["criteria"]}, {}
        self.assertEqual(before, [ev.score(i["rows"]) for i in es.options(data)])


class Savings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = o = pathlib.Path(cls.tmp.name)
        run("engineering-calculations/scripts/calculate.py", GLASS, o / "c.xlsx", "--json", o / "c.json")
        run("calculation-check/scripts/check_calculations.py", GLASS, o / "k.xlsx", "--calculations", o / "c.json", "--json", o / "k.json")
        cls.data, cls.calc, cls.check = sc.load(str(GLASS)), json.loads((o / "c.json").read_text()), json.loads((o / "k.json").read_text())

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def scores(self, data=None, check=None):
        return {i["id"]: ev.score(i["rows"]) for i in es.savings(data or self.data, self.calc, check)}

    def test_agreement_does_not_prove_readings(self):
        got = self.scores(check=self.check)
        self.assertEqual({b for _, b, _ in got.values()}, {"Weak"})  # nobody recorded where the readings come from
        self.assertGreater(got["P-01: Saving from shorter running hours"][0], self.scores()["P-01: Saving from shorter running hours"][0])

    def test_a_difference_blocks(self):
        bad = copy.deepcopy(self.check)
        for r in bad["results"]:
            if r["what"] == "Hydraulic power as measured":
                r["status"] = "Differs"
        got = self.scores(check=bad)
        self.assertEqual(got["P-01: Saving if the pump works at its rated efficiency"][1], "Blocked")
        self.assertNotEqual(got["P-01: Saving from shorter running hours"][1], "Blocked")

    def test_recorded_sources_raise_it(self):
        data = copy.deepcopy(self.data)
        for c in data["consumption"]:
            c["source"] = "Meter log"
        self.assertEqual(self.scores(data, self.check)["Factory water, water: Not accounted for"][:2], (100, "Strong"))


class Output(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = pathlib.Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.data = json.loads(CLINIC.read_text(encoding="utf-8"))
        self.data["findings"][0]["evidence_items"] = [MEASURED, PHOTO]
        self.data["findings"].append({"location": "Lab", "observation": "Noise", "recommendation": "Look at it"})
        for o in self.data["decisions"][0]["options"]:
            o["evidence_items"] = [MEASURED]
        self.source = self.out / "s.json"
        self.source.write_text(json.dumps(self.data), encoding="utf-8")

    @unittest.skipUnless(shutil.which("soffice") or shutil.which("libreoffice"), "LibreOffice is not installed")
    def test_live_formulas_give_the_same_scores(self):
        run("evidence-score/scripts/evidence_score.py", self.source, self.out / "e.xlsx", "--json", self.out / "e.json")
        want = json.loads((self.out / "e.json").read_text(encoding="utf-8"))["recommendations"]
        rows = list(openpyxl.load_workbook(self.out / "e.xlsx", data_only=True)["Scores"].iter_rows(min_row=6, values_only=True))
        self.assertEqual([(r[2], r[5], r[6]) for r in rows], [(i["id"], "Blocked" if i["score"] is None else i["score"], i["band"]) for i in want])
        self.assertIn("Blocked", [i["band"] for i in want])
        self.assertIn("Strong", [i["band"] for i in want])

    def test_design_document_shows_it_apart_from_the_judgement(self):
        run("engineering-design/scripts/design_documents.py", self.source, self.out / "d")
        text = zipfile.ZipFile(self.out / "d/solution-options.docx").read("word/document.xml").decode()
        self.assertIn("How well each option is supported", text)
        self.assertIn("does not change the weighted score", text)

    def test_sources_stay_out_of_client_files(self):
        run("full-package/scripts/make_all.py", self.source, self.out / "pkg")
        files = [f for f in (self.out / "pkg/client").rglob("*") if f.is_file()]
        self.assertGreater(len(files), 5)
        for f in files:
            text = " ".join(zipfile.ZipFile(f).read(n).decode("utf-8", "ignore") for n in zipfile.ZipFile(f).namelist()) if zipfile.is_zipfile(f) else f.read_text(encoding="utf-8")
            self.assertNotIn("ZQX7", text, f.name)

if __name__ == "__main__":
    unittest.main()
