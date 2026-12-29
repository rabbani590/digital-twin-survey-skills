"""Run: python3 -m unittest discover -s tests   (from the skill folder). All data and durations are invented."""
import contextlib
import datetime
import io
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

SKILL = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "scripts"))
import implementation_plan as ip  # noqa: E402

SURVEY = {"project": {"name": "Test", "site": "Invented Works", "site_type": "hospital", "example": True, "access_limits": ["Nights only"]},
          "floors": [{"id": "L0", "name": "Level 0"}, {"id": "L1", "name": "Level 1"}], "zones": [{"id": "Z0", "floor": "L0", "name": "Hall"}, {"id": "Z1", "floor": "L1", "name": "Ward"}],
          "assets": [{"tag": "O2", "name": "Medical oxygen manifold", "zone": "Z0"}, {"tag": "NO", "name": "Private", "zone": "Z0", "monitor": False}],
          "panels": [{"tag": "GW-1", "name": "Gateway", "zone": "Z0", "status": "new"}],
          "devices": [{"tag": "EM-1", "description": "Energy meter", "system": "electrical", "zone": "Z0", "status": "new", "cable": {"type": "x", "length_m": 5}},
                      {"tag": "PT-1", "description": "Pressure transmitter", "system": "other", "asset": "O2", "zone": "Z0", "status": "new"},
                      {"tag": "TH-1", "description": "Room sensor", "protocol": "LoRaWAN", "system": "air_quality", "zone": "Z1", "status": "new"},
                      {"tag": "NO-1", "description": "Refused", "system": "water", "asset": "NO", "zone": "Z0", "status": "new"},
                      {"tag": "OP-1", "description": "Option", "system": "water", "zone": "Z0", "status": "new", "scope": "optional"}],
          "points": [{"tag": "EM-1.P", "device": "EM-1", "signal": "COMM"}, {"tag": "TH-1.T", "device": "TH-1", "signal": "COMM"}]}
CHAIN = [{"id": "a", "name": "A", "phase": "Design", "days": 3, "basis": "client", "after": []}, {"id": "b", "name": "B", "phase": "Install", "days": 5, "basis": "client", "after": ["a"]},
         {"id": "c", "name": "C", "phase": "Install", "days": 2, "basis": "client", "after": ["a"]}, {"id": "d", "name": "D", "phase": "Hand over", "days": 1, "basis": "client", "after": ["b", "c"]}]


class Plan(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = pathlib.Path(t.name)
        (self.dir / "s.json").write_text(json.dumps(SURVEY), encoding="utf-8")
        self.data = ip.sc.load(str(self.dir / "s.json"))

    def run_(self, *args):
        return subprocess.run([sys.executable, str(SKILL / "scripts/implementation_plan.py"), str(self.dir / "s.json"), *map(str, args)], capture_output=True, text=True)

    def text(self):
        from docx import Document
        d = Document(str(self.dir / "p.docx"))
        return "\n".join([p.text for p in d.paragraphs] + [" | ".join(c.text for c in r.cells) for t in d.tables for r in t.rows])

    def test_tasks_follow_the_survey(self):
        rows = {t["id"]: t for t in ip.tasks(self.data)}
        self.assertIn("EM-1", rows["shutdown-power"]["content"])
        self.assertIn("PT-1", rows["specialist"]["content"])
        self.assertNotIn("shutdown-pipes", rows)
        self.assertIn("radio-test", rows)
        self.assertNotIn("command-test", rows)
        self.assertEqual(rows["order-devices"]["content"], "3 new devices")
        self.assertIn("1 new device", rows["install-level-1"]["content"])
        self.assertNotIn("new device", rows["install-level-0"]["content"])  # both have their own task
        self.assertFalse(ip.check({"tasks": list(rows.values())}))
        self.assertTrue(all("days" not in t for t in rows.values()))

    def test_phases(self):
        for d, extra in zip(self.data["devices"], ({"phase": 2}, {"priority": "low"}, {"priority": "high"})):
            d.update(extra)
        self.data["panels"][0]["tag"] = "GW-1"
        rows = {t["id"]: t for t in ip.tasks(self.data)}
        self.assertFalse(ip.check({"tasks": list(rows.values())}))
        self.assertIn("1 new device", rows["install-level-1-phase-1"]["content"])
        self.assertIn("install-level-0-phase-1", rows["shutdown-power-phase-2"]["after"])
        self.assertIn("shutdown-power-phase-2", rows["specialist-phase-3"]["after"])
        self.assertIn("specialist-phase-3", rows["point-test"]["after"])

    def test_schedule_worked_out_by_hand(self):
        plan, total = ip.schedule(CHAIN)
        self.assertEqual(total, 9)
        self.assertEqual({k: (v["start"], v["finish"], v["slack"]) for k, v in plan.items()}, {"a": (0, 3, 0), "b": (3, 8, 0), "c": (3, 5, 3), "d": (8, 9, 0)})
        plan, total = ip.schedule([{**CHAIN[0], "days": None}, *CHAIN[1:]])
        self.assertIsNone(total)
        self.assertIsNone(plan["d"]["start"])

    def test_calendar_skips_free_days(self):
        days = ip.calendar({"start_date": "2027-01-01", "working_days": ["Mon", "Tue", "Wed", "Thu", "Fri"], "holidays": ["2027-01-04"]}, 3)
        self.assertEqual(days, [datetime.date(2027, 1, 1), datetime.date(2027, 1, 5), datetime.date(2027, 1, 6)])

    def test_no_dates_without_durations(self):
        r = self.run_(self.dir / "p.docx")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("No end date can be given yet", self.text())
        self.assertNotIn("Slack", self.text())

    def test_full_plan_and_renewal(self):
        f = self.dir / "i.json"
        self.run_("--start", f)
        d = json.loads(f.read_text(encoding="utf-8"))
        self.assertTrue(all(t["days"] is None for t in d["tasks"]))
        for i, t in enumerate(d["tasks"]):
            t.update(days=2, basis="assumed" if i == 0 else "contractor", source="Invented")
        d["tasks"].append({"id": "mine", "name": "My own task", "phase": "Prepare", "days": 1, "basis": "client", "after": [], "own": True})
        d.update(start_date="2027-01-04", working_days=["Mon", "Tue", "Wed", "Thu", "Fri"])
        f.write_text(json.dumps(d), encoding="utf-8")
        r = self.run_(self.dir / "p.docx", "--inputs", f)
        self.assertEqual(r.returncode, 0, r.stderr)
        text = self.text()
        self.assertIn("from 4 Jan 2027", text)
        self.assertIn("1 of 17 durations are assumptions" if len(d["tasks"]) == 17 else f"1 of {len(d['tasks'])} durations", text)
        self.assertIn("My own task", text)
        changed = json.loads(json.dumps(SURVEY))
        changed["devices"].append({"tag": "EM-2", "description": "Energy meter", "system": "electrical", "zone": "Z0", "status": "new"})
        (self.dir / "s.json").write_text(json.dumps(changed), encoding="utf-8")
        self.assertIn("another work content", self.run_(self.dir / "p.docx", "--inputs", f).stderr)
        r = self.run_("--start", f)
        self.assertIn("CHECK shutdown-power: the work changed", r.stdout)
        kept = {t["id"]: t for t in json.loads(f.read_text(encoding="utf-8"))["tasks"]}
        self.assertEqual(kept["shutdown-power"]["days"], 2)
        self.assertIn("mine", kept)

    def test_wrong_inputs_are_named(self):
        bad = lambda i, **x: ip.check({"tasks": [{**t, **(x if n == i else {})} for n, t in enumerate(CHAIN)]})
        self.assertIn("circle", bad(0, after=["d"])[0])
        self.assertIn("not a task", bad(0, after=["zz"])[0])
        self.assertIn("needs a basis", bad(1, basis=None)[0])
        self.assertIn("reason", bad(1, basis="assumed")[0])
        self.assertIn("whole number", bad(1, days=1.5)[0])
        self.assertIn("used twice", " ".join(bad(1, id="a")))
        self.assertIn("working_days", ip.check({"tasks": CHAIN, "start_date": "2027-01-04"})[0])
        self.assertIn("real date", ip.check({"tasks": CHAIN, "start_date": "4 Jan", "working_days": ["Mon"]})[0])

    def test_large_site(self):
        big = {"project": {"name": "Big"}, "floors": [{"id": f"F{i}", "name": f"Floor {i}"} for i in range(40)], "zones": [{"id": f"Z{i}", "floor": f"F{i}", "name": f"R{i}"} for i in range(40)],
               "devices": [{"tag": f"S-{i}", "description": "Room sensor", "system": "air_quality", "zone": f"Z{i % 40}", "status": "new"} for i in range(2000)]}
        (self.dir / "s.json").write_text(json.dumps(big), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            rows = ip.tasks(ip.sc.load(str(self.dir / "s.json")))
        installs = [t for t in rows if t["id"].startswith("install-")]
        self.assertEqual(len(installs), ip.MOST_AREAS)
        self.assertEqual(sum(int(t["content"].split()[0]) for t in installs), 2000)
        self.assertEqual(self.run_(self.dir / "p.docx").returncode, 0)


if __name__ == "__main__":
    unittest.main()
