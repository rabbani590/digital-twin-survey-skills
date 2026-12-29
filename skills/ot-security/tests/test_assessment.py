"""python3 -m unittest discover -s tests"""
import datetime as dt
import json
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

import openpyxl
from docx import Document

SKILL = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "scripts"))
import assessment as at

SURVEY = {
    "project": {"name": "Example Works", "example": True, "network": ["lan", "cellular"]}, "floors": [{"id": "G", "name": "Ground"}], "zones": [{"id": "Z", "floor": "G", "name": "Plant room"}],
    "assets": [], "panels": [{"tag": "GW-1", "name": "Gateway", "zone": "Z", "status": "existing"}],
    "network_nodes": [{"tag": "CLOUD", "name": "Platform", "kind": "cloud", "status": "new"}],
    "devices": [{"tag": "EM-1", "description": "Energy meter", "system": "electrical", "status": "existing", "zone": "Z", "panel": "GW-1", "protocol": "Modbus TCP"}],
    "points": [{"tag": "EM-1.E", "device": "EM-1", "description": "Energy", "signal": "COMM", "unit": "kWh"}]}


def text_of(path):
    d = Document(str(path))
    return "\n".join([p.text for p in d.paragraphs] + [c.text for t in d.tables for r in t.rows for c in r.cells])


class Assessment(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = pathlib.Path(tmp.name)
        self.survey = self.out / "survey.json"
        self.survey.write_text(json.dumps(SURVEY), encoding="utf-8")

    def call(self, *args):
        r = subprocess.run([sys.executable, str(SKILL / "scripts" / "assessment.py"), *map(str, args)], capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def fill(self, path, answers):
        wb = openpyxl.load_workbook(path)
        for r in wb["Questions"].iter_rows(min_row=5):
            for k, v in answers.get(r[0].value, {}).items():
                r[at.COLS.index(k)].value = v
        wb.save(path)

    def test_questions_follow_the_survey(self):
        ids = {q["id"] for q in at.wanted(at.Site(at.sc.load(str(self.survey))))}
        self.assertIn("NET-04", ids)
        self.assertFalse(ids & {"WIR-01", "CTL-01", "SAF-01"})
        data = json.loads(json.dumps(SURVEY))
        data["devices"].append({"tag": "FA-1", "description": "Fire alarm interface", "system": "other", "status": "existing", "zone": "Z", "panel": "GW-1", "protocol": "LoRaWAN"})
        data["points"] += [{"tag": "EM-1.S", "device": "EM-1", "signal": "DO"}]
        self.survey.write_text(json.dumps(data), encoding="utf-8")
        self.assertLessEqual({"WIR-01", "CTL-01", "SAF-01"}, {q["id"] for q in at.wanted(at.Site(at.sc.load(str(self.survey))))})

    def test_empty_answers_are_open(self):
        self.assertEqual(self.call("questions", self.survey, self.out / "a.xlsx")[0], 0)
        self.assertNotEqual(self.call("questions", self.survey, self.out / "a.xlsx")[0], 0)  # answers are never replaced
        code, said = self.call("report", self.survey, self.out / "a.xlsx", self.out / "r.docx")
        self.assertEqual(code, 0, said)
        self.assertIn("in place 0", said)
        self.assertIn("nothing can be said", text_of(self.out / "r.docx"))

    def test_answers(self):
        self.call("questions", self.survey, self.out / "a.xlsx")
        who = {"Answered by": "Site IT", "Date": dt.date.today().isoformat()}
        self.fill(self.out / "a.xlsx", {"GOV-01": {"Answer": "Yes", "Evidence or reason": "Letter of appointment seen", **who}, "NET-01": {"Answer": "Yes", **who}, "ACC-01": {"Answer": "No", **who}, "BAK-01": {"Answer": "Partly"},
                                       "SUP-01": {"Answer": "N/A", **who}, "TRN-01": {"Answer": "Not known", **who}, "LOG-01": {"Answer": "Yes", "Evidence or reason": "Seen", "Answered by": "Site IT", "Date": "2999-01-01"}})
        code, said = self.call("report", self.survey, self.out / "a.xlsx", self.out / "r.docx")
        self.assertEqual(code, 0, said)
        self.assertIn("weaknesses 2", said)
        self.assertIn("in place 1,", said)
        for no in ("NET-01: answered Yes, but no evidence", "SUP-01", "LOG-01"):
            self.assertIn(no, said)
        text = text_of(self.out / "r.docx")
        self.assertIn("Change every factory password", text)
        self.assertIn("cellular", text)
        code, said = self.call("questions", self.survey, self.out / "b.xlsx", "--update", self.out / "a.xlsx")
        self.assertIn("7 with an answer", said)

    def test_password_stops_the_report(self):
        self.call("questions", self.survey, self.out / "a.xlsx")
        self.fill(self.out / "a.xlsx", {"ACC-01": {"Answer": "No", "Evidence or reason": "password: example1"}})
        code, said = self.call("report", self.survey, self.out / "a.xlsx", self.out / "r.docx")
        self.assertNotEqual(code, 0)
        self.assertNotIn("example1", said)
        self.assertFalse((self.out / "r.docx").exists())

    def test_no_claim_and_every_source_is_listed(self):
        self.call("questions", self.survey, self.out / "a.xlsx")
        self.call("report", self.survey, self.out / "a.xlsx", self.out / "r.docx")
        self.assertNotRegex(text_of(self.out / "r.docx"), re.compile(r"complies with|compliant|conforms to|in accordance with|certified to|meets the requirements", re.I))
        names = " ".join(s["id"] for s in at.LIST["sources"])
        for q in at.LIST["questions"]:
            self.assertIn(q["priority"], at.ORDER)
            for part in q["source"].split("; "):
                self.assertIn("CISA 1 to 5" if part.startswith("CISA") else part.split(",")[0], names, q["id"])

    def test_it_contacts_nothing(self):
        code = (SKILL / "scripts" / "assessment.py").read_text(encoding="utf-8")
        self.assertNotRegex(code, r"import (socket|requests|urllib|http)|nmap|subprocess")


if __name__ == "__main__":
    unittest.main()
