"""Run: python3 -m unittest discover -s tests   (from the skill folder)"""
import copy
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

SKILL = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "scripts"))
import roi  # noqa: E402
import solution_document as sd  # noqa: E402

INPUTS = {"currency": "INR", "period_years": 5, "first_year_percent": 50, "discount_percent": 10,
          "capital": [{"name": "Project", "amount": 1500000, "basis": "quote"}],
          "running": [{"name": "Support", "amount": 200000, "basis": "quote"}],
          "savings": [{"name": "Energy", "baseline": 8800000, "basis": "client", "percent": {"low": 4, "base": 7, "high": 9},
                       "percent_basis": "assumed"},
                      {"name": "Maintenance", "baseline": 2500000, "basis": "client", "percent": {"low": 0, "base": 8, "high": 12},
                       "percent_basis": "assumed"}]}


class Solution(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = pathlib.Path(t.name)

    def build(self, inputs=None, project=None, bom=None, survey=None):
        from docx import Document
        (self.dir / "s.json").write_text(json.dumps({"project": project or {"site": "Site A"}, **(survey or {})}), encoding="utf-8")
        args = [sys.executable, str(SKILL / "scripts/solution_document.py"), str(self.dir / "s.json"), str(self.dir / "o.docx")]
        if inputs is not None:
            (self.dir / "r.json").write_text(json.dumps(inputs), encoding="utf-8")
            args += ["--roi", str(self.dir / "r.json")]
        if bom:
            args += ["--bom", str(bom)]
        r = subprocess.run(args, capture_output=True, text=True)
        if r.returncode:
            return r, ""
        d = Document(str(self.dir / "o.docx"))
        return r, "\n".join([p.text for p in d.paragraphs] + [c.text for t in d.tables for row in t.rows for c in row.cells])

    def test_hand_checked_figures(self):
        base, low = roi.result(INPUTS, "base"), roi.result(INPUTS, "low")
        self.assertAlmostEqual(base["gross"], 816000)
        self.assertAlmostEqual(base["cumulative"][-1], 1172000)
        self.assertAlmostEqual(base["payback"], 3 + 60000 / 616000)
        self.assertAlmostEqual(base["roi"], 78.13, 1)
        self.assertIsNone(low["payback"])

    def test_missing_inputs_give_a_document_without_a_return(self):
        r, text = self.build()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("How savings will be measured", text)
        self.assertIn("project cost", (self.dir / "o-internal.md").read_text(encoding="utf-8"))
        self.assertNotIn("yearly running cost", text)
        broken = copy.deepcopy(INPUTS)
        broken["capital"][0]["amount"] = None
        r, text = self.build(broken)
        self.assertIn("Project: cost", r.stdout)
        self.assertNotIn("Payback", text)

    def test_budget_limit_when_only_the_project_cost_is_missing(self):
        d = copy.deepcopy(INPUTS)
        d["capital"][0]["amount"] = None
        self.assertAlmostEqual(roi.budget(d, "base", 5), 208000 + 4 * 616000)
        self.assertEqual(roi.budget(d, "low", 1), 0)
        text = self.build(d)[1]
        self.assertIn("highest project cost", text)
        self.assertIn("INR 2,672,000", text)
        d["running"][0]["amount"] = None
        self.assertNotIn("highest project cost", self.build(d)[1])

    def test_sensitivity_limits_really_break_even(self):
        ranked = roi.sensitivity(INPUTS)
        self.assertEqual([x["name"] for x in ranked], ["Energy", "Project", "Support", "Maintenance"])  # 5.5, 3, 2 and 1.8 lakh
        for x in ranked:
            i = next(i for i, r in enumerate(INPUTS[x["group"]]) if r["name"] == x["name"])
            if x["limit"] is not None:
                self.assertAlmostEqual(roi.result(roi.scaled(INPUTS, x["group"], i, x["limit"]), "base")["cumulative"][-1], 0, 3)

    def test_urgent_findings_stand_apart_from_the_sale(self):
        text = self.build(INPUTS, survey={"findings": [{"priority": "high", "observation": "Gas smell", "recommendation": "Call the contractor"},
                                                       {"priority": "low", "observation": "Old label"}]})[1]
        self.assertIn("Act now, with or without this project", text)
        self.assertEqual(text.count("Gas smell"), 1)
        story = text[text.index("ROI story"):text.index("Delivery plan")]
        self.assertNotIn("Gas smell", story)
        self.assertNotIn("Act now", self.build(INPUTS)[1])

    def test_a_design_question_is_not_shown_as_urgent(self):
        text = self.build(survey={"findings": [{"priority": "high", "urgent": False, "observation": "Rating unclear"}]})[1]
        self.assertNotIn("Act now", text)
        self.assertIn("Rating unclear", text)

    def test_survey_checks_are_grouped_in_plain_words(self):
        self.assertEqual(sd.plain_checks(["device A: no points", "device B: no points"]), ["Signals still to be listed: A, B"])

    def test_long_tag_lists_become_ranges(self):
        tags = [t for i in range(1, 41) for t in (f"AQ-{i:02}", f"DP-{i:02}")]
        self.assertEqual(sd.plain_checks([f"device {t}: no points" for t in tags]), ["Signals still to be listed: AQ-01 to AQ-40, DP-01 to DP-40"])
        self.assertEqual(sd.sc.short_tags([f"X-{i}" for i in range(0, 40, 2)]).split(" and more")[1], " (20 in total)")

    def test_large_site_stays_readable_and_internal_notes_stay_inside(self):
        """Invented hotel without a laundry: 90 boards, open survey data, optional meters."""
        from docx import Document
        survey = {"floors": [{"id": "G"}], "zones": [{"id": "Z", "floor": "G"}], "assets": [{"tag": f"DB-{i}", "name": f"Distribution board {i}", "system": "electrical"} for i in range(90)]
                  + [{"tag": "C", "name": "Ammonia reciprocating compressor", "system": "other", "monitor": True}],
                  "devices": [{"tag": f"EM-{i}", "description": "Energy meter", "system": "electrical", "asset": f"DB-{i}", "status": "new", **({"scope": "optional"} if i > 79 else {})} for i in range(90)],
                  "gaps": [{"item": "Free space in DB-1", "action": "Agree a shutdown", "owner": "Client"}, {"item": "Cable type", "action": "Measure", "owner": "Surveyor"}]}
        r, text = self.build(project={"site": "Invented Hotel", "site_subtype": "Hotel", "objectives": ["Cut waste at night"]}, survey=survey)
        self.assertEqual(r.returncode, 0, r.stderr)
        for t in Document(str(self.dir / "o.docx")).tables:
            for row in t.rows:
                for c in row.cells:
                    self.assertLess(len(c.text.split()), 41, c.text)
        for word in ("aundry", "no cable", "zone recorded", "standard practice", "Cable type"):
            self.assertNotIn(word, text)
        for want in ("80 x Distribution board", "80 x Energy meter", "Options.", "Agree a shutdown", "Cut waste at night", "The system only reads"):
            self.assertIn(want, text)
        inside = (self.dir / "o-internal.md").read_text(encoding="utf-8")
        self.assertIn("Cable type: Measure", inside)
        self.assertIn("Laundry" if "Laundry" in inside else "laundry", inside)

    def test_control_rules_decisions_and_water_layers(self):
        survey = {"floors": [{"id": "G"}], "zones": [{"id": "Z", "floor": "G"}], "panels": [{"tag": "C1", "status": "new"}],
                  "assets": [{"tag": "P1", "name": "Booster pump", "system": "water"}, {"tag": "F1", "name": "Exhaust fan", "system": "hvac"},
                             {"tag": "T1", "name": "Fire tank", "system": "water"}, {"tag": "L1", "name": "Fire tank to garden line", "system": "water", "type": "pipe"}],
                  "devices": [{"tag": "I1", "description": "Starter interface", "system": "water", "asset": "P1", "panel": "C1", "status": "new"},
                              {"tag": "I2", "description": "Starter interface", "system": "hvac", "asset": "F1", "panel": "C1", "status": "new"},
                              {"tag": "LT", "description": "Level sensor", "system": "water", "asset": "T1", "status": "new"},
                              {"tag": "WM", "description": "Water meter", "system": "water", "asset": "L1", "status": "new"}],
                  "points": [{"tag": "I1.S", "device": "I1", "signal": "DO", "description": "Start command"}, {"tag": "I2.S", "device": "I2", "signal": "DO", "description": "Start command"}],
                  "design": {"control_rules": [{"assets": ["P1"], "rule": "Tank level below 40%", "on_link_loss": "Float switch runs the pump"}]}}
        r, text = self.build(survey=survey)
        self.assertEqual(r.returncode, 0, r.stderr)
        for want in ("What the system controls", "Tank level below 40%", "Float switch runs the pump", "Client to decide", "Agree how these are run, by setpoint, schedule or operator: Exhaust fan", "Name who may override the system for: Booster pump; Exhaust fan", "Give the pipe size for WM", "height and volume of Fire tank", "Agree working times"):
            self.assertIn(want, text)
        self.assertIn("control_rules", (self.dir / "o-internal.md").read_text(encoding="utf-8"))
        layers = {x[0]: x[1] for x in sd.content.layers("water", survey["assets"][2:], [])}
        self.assertEqual(layers, {"Storage": "Fire tank", "Distribution": "Fire tank to garden line"})
        self.assertNotIn("What the system controls", self.build(survey={**survey, "points": [], "design": {}})[1])
        survey["assets"][1]["name"] = "Smoke extract fan"
        r, text = self.build(survey=survey)
        self.assertNotIn("2 signals", text)
        self.assertNotIn("Agree how these are run", text)
        self.assertIn("Left out, because life-safety equipment is only monitored: I2.S", (self.dir / "o-internal.md").read_text(encoding="utf-8"))
        self.assertIn("I2.S", r.stderr)
        survey["design"]["control_rules"][0]["assets"] = ["NOPE"]
        self.assertNotEqual(self.build(survey=survey)[0].returncode, 0)

    def test_airport_and_tenant_wording(self):
        survey = {"assets": [{"tag": "S", "name": "Shop feeder", "system": "electrical"}, {"tag": "P", "name": "Boarding bridge", "system": "other", "monitor": True}],
                  "devices": [{"tag": "T", "description": "Tenant energy meter", "system": "electrical", "asset": "S", "status": "new"}]}
        r, text = self.build(project={"site": "Invented field", "site_subtype": "Airport"}, survey=survey)
        self.assertEqual(r.returncode, 0, r.stderr)
        for want in ("Common at an airport", "share supplies", "Main meter less all tenant meters", "who may see them", "Name the approver for each operator", "aircraft is on the stand"):
            self.assertIn(want, text)
        self.assertIn("multi-tenant commercial property", self.build(project={"site": "X", "site_subtype": "IT or business park"})[0].stdout)

    def test_nothing_is_proposed_for_refused_or_undecided_assets(self):
        r, text = self.build(survey={
            "assets": [{"tag": "A", "name": "Vendor machine", "monitor": False}, {"tag": "B", "name": "Pump"}, {"tag": "C", "name": "Fan"}],
            "devices": [{"tag": "D1", "description": "Wrong sensor", "asset": "A", "status": "new"},
                        {"tag": "D2", "description": "Pump meter", "asset": "B", "status": "new"}],
            "points": [{"tag": "P1", "device": "D1", "signal": "AI"}, {"tag": "P2", "device": "D2", "signal": "AI"}]})
        self.assertNotIn("Wrong sensor", text)
        self.assertIn("1 signal:", text)
        self.assertIn("Not connected, by decision: Vendor machine.", text)
        self.assertIn("Recorded, no decision yet: Fan.", text)
        self.assertIn("D1", r.stderr)

    def test_the_story_only_claims_what_is_connected(self):
        hospital = {"site": "H", "site_type": "hospital"}
        ahu = {"assets": [{"tag": "AHU", "name": "Ward AHU", "system": "hvac"}]}
        text = self.build(INPUTS, hospital, survey=ahu)[1]
        self.assertNotIn("sees air handling", text)
        self.assertIn("not in the design yet: Ward AHU", text)
        full = {"assets": [{"tag": s, "system": s, "monitor": True} for s in ("hvac", "water", "electrical")]}
        text = self.build(INPUTS, hospital, survey=full)[1]
        self.assertIn("sees air handling", text)
        self.assertNotIn("Coverage.", text)

    def test_charts_are_in_the_file(self):
        import zipfile
        from xml.dom.minidom import parseString
        self.build(INPUTS)
        with zipfile.ZipFile(self.dir / "o.docx") as z:
            names = [n for n in z.namelist() if n.startswith("word/charts/")]
            self.assertEqual(len(names), 2)
            for n in names:
                parseString(z.read(n))

    def test_every_site_profile_has_a_rate_with_a_source(self):
        rates = json.loads((SKILL / "references/saving-rates.json").read_text(encoding="utf-8"))["energy"]
        self.assertEqual(set(rates), set(json.loads(sd.PROFILES.read_text(encoding="utf-8"))))
        for r in rates.values():
            self.assertTrue(0 < r["low"] <= r["base"] <= r["high"] and r["url"].startswith("https://"))

    def test_started_inputs_have_no_costs(self):
        (self.dir / "s.json").write_text(json.dumps({"project": {"site_subtype": "Hotel"}}), encoding="utf-8")
        cmd = [sys.executable, str(SKILL / "scripts/start_roi.py"), str(self.dir / "s.json"), str(self.dir / "n.json")]
        self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
        d = json.loads((self.dir / "n.json").read_text(encoding="utf-8"))
        self.assertEqual(d["savings"][0]["percent"]["base"], 3)
        self.assertTrue(all(r["amount"] is None for r in d["capital"] + d["running"]) and all(r["baseline"] is None for r in d["savings"]))
        self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)  # never overwrites

    def test_example_figures_are_refused_for_a_real_site(self):
        bad = copy.deepcopy(INPUTS)
        bad["capital"][0]["basis"] = "example"
        self.assertNotEqual(self.build(bad)[0].returncode, 0)
        self.assertEqual(self.build(bad, {"site": "A", "example": True})[0].returncode, 0)

    def test_published_rate_needs_a_source(self):
        bad = copy.deepcopy(INPUTS)
        bad["savings"][0]["percent_basis"] = "published"
        self.assertNotEqual(self.build(bad)[0].returncode, 0)

    def test_bom_total_and_unpriced_lines(self):
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.title = "BOM"
        for row in (["Bill of materials"], ["Item", "Qty", "Unit", "Unit price (INR)"], [1, 2, "No.", 100], [2, 3, "No.", 50]):
            ws.append(row)
        wb.save(self.dir / "b.xlsx")
        self.assertEqual(roi.bom_total(self.dir / "b.xlsx"), (350, 0))
        ws.append([3, 1, "No.", None])
        wb.save(self.dir / "b.xlsx")
        r, text = self.build(INPUTS, bom=self.dir / "b.xlsx")
        self.assertIn("prices for 1 BOM line", r.stdout)
        self.assertNotIn("Payback", text)

    def test_wording_follows_the_site(self):
        for project, label in (({"site_type": "manufacturing", "site_subtype": "Dairy"}, "food"), ({"site_type": "manufacturing"}, "manufacturing"),
                               ({"site_type": "real_estate", "site_subtype": "Hotel"}, "hospitality"), ({"site_type": "hospital"}, "healthcare"),
                               ({"site_type": "real_estate"}, "commercial"), ({"site_type": "other", "site_subtype": "Zoo"}, "site"), ({}, "site"),
                               ({"site_subtype": "Cold storage"}, "food"), ({"site_subtype": "Sewage treatment plant"}, "water"),
                               ({"site_type": "other", "site_subtype": "Museum, library or heritage building"}, "public"),
                               ({"site_type": "other", "site_subtype": "Power plant or substation"}, "power")):
            self.assertIn(label, sd.profile(project)[1]["label"], project)

    def test_architecture_drawings(self):
        from docx import Document
        self.build(survey={"panels": [{"tag": "GW-01", "status": "new"}],
                           "devices": [{"tag": "T-1", "description": "Room sensor", "status": "new", "panel": "GW-01"},
                                       {"tag": "T-2", "description": "Spare sensor", "status": "new", "panel": "GW-01", "scope": "optional"}]})
        doc = Document(self.dir / "o.docx")
        self.assertIn("System architecture", [p.text for p in doc.paragraphs])
        self.assertEqual(len(doc.inline_shapes), 3)
        self.assertTrue(all(s._inline.docPr.get("descr") for s in doc.inline_shapes))
        self.assertIn("Architecture: Platform", (self.dir / "o-internal.md").read_text(encoding="utf-8"))
        self.build()  # nothing to connect, so no empty chapter
        self.assertNotIn("System architecture", [p.text for p in Document(self.dir / "o.docx").paragraphs])


if __name__ == "__main__":
    unittest.main()
