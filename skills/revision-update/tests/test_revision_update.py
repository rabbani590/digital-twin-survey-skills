"""Run: python3 -m unittest discover -s tests   (from the skill folder). Uses made-up data."""
import copy
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = HERE / "scripts" / "compare_revisions.py"
PACKAGE = HERE.parent / "full-package" / "scripts" / "make_all.py"
sys.path.insert(0, str(HERE / "scripts"))
import compare_revisions as cr  # noqa: E402

OLD = {"project": {"name": "Example Mill", "revision": "R01"}, "floors": [{"id": "G"}], "zones": [{"id": "Z", "floor": "G", "name": "Hall"}],
       "panels": [{"tag": "C1", "zone": "Z", "status": "new"}], "assets": [{"tag": "P-01", "name": "Pump", "system": "water", "zone": "Z", "make": "Make A"}],
       "devices": [{"tag": f"WM-{i:02}", "description": "Water meter", "spec": "DN50, pulse", "system": "water", "zone": "Z", "status": "new", "panel": "C1", "cable": {"type": "2-core", "length_m": 10}} for i in range(1, 6)],
       "points": [{"tag": f"WM-{i:02}.F", "device": f"WM-{i:02}", "signal": "DI"} for i in range(1, 6)], "gaps": [{"item": "Pipe size"}]}


class Revisions(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = pathlib.Path(t.name)

    def run_it(self, script, *args, ok=True):
        r = subprocess.run([sys.executable, str(script), *map(str, args)], capture_output=True, text=True, cwd=self.dir)
        self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def test_evidence_sources_stay_out_of_the_client_list(self):
        for name, sheet in (("a", "Old sheet ZQX7"), ("b", "New sheet ZQX7")):
            data = {**OLD, "findings": [{"id": "F-1", "location": "P-01", "observation": "Leak", "evidence_items": [{"kind": "measured", "source": sheet}]}]}
            (self.dir / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")
        self.assertNotIn("ZQX7", self.run_it(SCRIPT, "a.json", "b.json", "--client"))
        self.assertIn("ZQX7", self.run_it(SCRIPT, "a.json", "b.json"))

    def test_next_number(self):
        for now, want in (("R01", "R02"), ("R09", "R10"), ("Rev 3", "Rev 4"), ("A", "B"), (2, "3"), (None, "R02"), ("v1.9", "v1.10")):
            self.assertEqual(cr.next_revision(now), want)

    def changed(self):
        new = copy.deepcopy(OLD)
        new["project"]["revision"] = "R02"
        for d in new["devices"][:4]:
            d["spec"] = "DN80, pulse"
        new["devices"].pop()
        new["points"].pop()
        new["devices"].append({"tag": "PT-01", "description": "Pressure transmitter", "spec": "0-10 bar, 4-20 mA", "system": "water", "zone": "Z", "status": "new", "panel": "C1", "cable": {"type": "2-core", "length_m": 5}})
        new["points"].append({"tag": "PT-01.P", "device": "PT-01", "signal": "AI"})
        new["assets"][0].update(make="Make B", rating="5 kW", serial="SN-1", photo_values={"make": {"photo": "a.jpg", "confidence": "high"}},
                                value_sources={"rating": {"file": "secret-list.xlsx", "confidence": "high"}})
        new["gaps"] = []
        return new

    def test_list_of_changes(self):
        (self.dir / "a.json").write_text(json.dumps(OLD))
        (self.dir / "b.json").write_text(json.dumps(self.changed()))
        text = self.run_it(SCRIPT, "a.json", "b.json", "c.docx")
        for line in ("R01 \u2192 R02", "changed WM-01 to WM-04 (Water meter), 4 items: specification: DN50, pulse \u2192 DN80, pulse", "removed WM-05", "added PT-01", "Make A \u2192 Make B", "closed Pipe size"):
            self.assertIn(line, text)
        self.assertIn("serial number", text)
        for private in ("Make", "SN-1", "read from photos", "read from documents", "secret-list"):
            self.assertNotIn(private, self.run_it(SCRIPT, "a.json", "b.json", "--client"))
        self.assertIn("No difference", self.run_it(SCRIPT, "a.json", "a.json"))

    def test_same_number_and_new_tag(self):
        new = copy.deepcopy(OLD)
        new["assets"][0]["tag"] = "P-10"
        (self.dir / "a.json").write_text(json.dumps(OLD))
        (self.dir / "b.json").write_text(json.dumps(new))
        text = self.run_it(SCRIPT, "a.json", "b.json")
        self.assertIn("both files are revision R01", text)
        self.assertIn("renamed P-01 (Pump): now P-10", text)

    def test_packages_show_quantities(self):
        (self.dir / "a.json").write_text(json.dumps(OLD))
        self.run_it(SCRIPT, "a.json", "--next", "b.json")
        self.assertEqual(json.loads((self.dir / "b.json").read_text())["project"]["revision"], "R02")
        self.run_it(SCRIPT, "a.json", "--next", "b.json", ok=False)  # never overwrites
        (self.dir / "b.json").write_text(json.dumps(self.changed()))
        self.run_it(PACKAGE, "a.json", "one")
        self.run_it(PACKAGE, "b.json", "two")
        text = self.run_it(SCRIPT, "one", "two", "c.docx", "--client")
        self.assertIn("Quantity: Water meter, DN50, pulse: 5 \u2192 0 No. (-5)", text)
        self.assertIn("Quantity: Water meter, DN80, pulse: 0 \u2192 4 No. (+4)", text)
        from docx import Document
        doc = Document(self.dir / "c.docx")
        self.assertIn("Quantities to buy", [p.text for p in doc.paragraphs])


if __name__ == "__main__":
    unittest.main()
