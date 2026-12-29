"""Check the shared list of Indian standards.

    python3 -m unittest discover -s tests
"""
import datetime
import json
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = json.loads((ROOT / "shared" / "indian-standards.json").read_text(encoding="utf-8"))
FIELDS = {"id": str, "number": str, "title": str, "edition": str, "publisher": str, "kind": str, "status": str, "replaces": list, "domains": list, "used_for": str,
          "documents": list, "link": str, "checked_on": str, "verified": bool, "evidence": str, "note": str}


class Standards(unittest.TestCase):
    def test_every_entry_is_complete(self):
        self.assertEqual(len({e["id"] for e in DATA["entries"]}), len(DATA["entries"]))
        for e in DATA["entries"]:
            with self.subTest(id=e["id"]):
                self.assertEqual({k: type(v) for k, v in e.items()}, FIELDS)
                self.assertTrue(all(e[k] for k in FIELDS if k not in ("replaces", "verified", "note")))
                self.assertIn(e["kind"], ("law", "code", "standard", "manual", "guideline"))
                self.assertIn(e["status"], ("current", "superseded", "draft"))
                self.assertLessEqual(set(e["domains"]), {"electrical", "water", "hvac", "air_quality", "automation", "fire", "energy"})
                self.assertLessEqual(set(e["documents"]), {"report", "io", "bom", "solution", "spec"})
                self.assertRegex(e["link"], r"^https://\S+$")
                datetime.date.fromisoformat(e["checked_on"])
                self.assertEqual(e["evidence"].startswith("Not verified"), not e["verified"])

    def test_no_replaced_edition_is_also_current(self):
        current = {e["number"] for e in DATA["entries"] if e["status"] == "current"}
        self.assertFalse(current & {r for e in DATA["entries"] for r in e["replaces"]})

    def test_the_list_claims_no_compliance(self):
        for e in DATA["entries"]:
            for phrase in DATA["wording"]["forbidden"]:
                self.assertNotRegex(" ".join(str(v) for v in e.values()), re.compile(phrase, re.I), e["id"])

    def test_skills_that_use_the_list_point_to_it(self):
        for copy in ROOT.glob("skills/*/references/indian-standards.json"):
            self.assertIn("indian-standards.json", (copy.parent.parent / "SKILL.md").read_text(encoding="utf-8"), copy)


if __name__ == "__main__":
    unittest.main()
