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


class IoSummary(unittest.TestCase):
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

    def test_every_template_builds(self):
        types = json.loads((SCRIPTS.parent / "references/point-templates.json").read_text(encoding="utf-8"))["equipment_types"]
        for key, t in types.items():
            if t.get("read_only"):
                signals = {p["signal"] for g in ("wired", "bus", "no_bus") for p in t.get(g, [])}
                self.assertFalse(signals & {"AO", "DO"}, key)
        path = self.survey(assets=[{"tag": f"A{i}", "name": k.replace("_", " "), "system": t["system"]}
                                   for i, (k, t) in enumerate(types.items())])
        data, _ = self.suggest(path, "--include-control")
        self.assertEqual({d["asset"] for d in data["devices"]}, {a["tag"] for a in data["assets"]})
        self.assertTrue(all(p["assumed"] for p in data["points"]))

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
        data, text = self.suggest(path)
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


if __name__ == "__main__":
    unittest.main()
