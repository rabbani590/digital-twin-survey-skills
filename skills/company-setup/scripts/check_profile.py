#!/usr/bin/env python3
"""Check company-profile.json and make a sample page.

Usage: python3 check_profile.py company-profile.json [--sample sample.docx]
"""
import argparse
import json
import pathlib
import subprocess
import sys
import tempfile

import house_style

BOM = pathlib.Path(__file__).resolve().parents[2] / "bom-preparation" / "scripts" / "bom.py"
SURVEY = {"project": {"name": "Sample project", "number": "001", "site": "Sample site", "client": "Sample client", "revision": "R01",
                      "survey_date": "2026-01-15", "example": True},
          "floors": [{"id": "G"}], "zones": [{"id": "Z", "floor": "G"}], "panels": [{"tag": "P", "zone": "Z", "status": "new"}],
          "devices": [{"tag": "D", "zone": "Z", "status": "new", "panel": "P", "system": "water", "description": "Pressure transmitter", "spec": "0-10 bar, 4-20 mA"}],
          "points": [{"tag": "D.P", "device": "D", "signal": "AI"}]}


def luminance(hexed):
    parts = [int(hexed[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    parts = [p / 12.92 if p <= .03928 else ((p + .055) / 1.055) ** 2.4 for p in parts]
    return .2126 * parts[0] + .7152 * parts[1] + .0722 * parts[2]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("profile")
    ap.add_argument("--sample", help="write a sample Word page")
    a = ap.parse_args()
    settings = house_style.read(a.profile)
    bad = house_style.problems(settings.get("document") or {})
    if BOM.exists():  # the BOM skill checks makes, modules, accessories and columns
        with tempfile.TemporaryDirectory() as tmp:
            source = pathlib.Path(tmp, "survey.json")
            source.write_text(json.dumps(SURVEY), encoding="utf-8")
            r = subprocess.run([sys.executable, str(BOM), str(source), str(pathlib.Path(tmp, "b.xlsx")), "--profile", a.profile], capture_output=True, text=True)
            if r.returncode:
                bad += [ln.removeprefix(f"{a.profile}: ") for ln in r.stderr.splitlines() if ln.startswith(f"{a.profile}: ")] or [r.stderr.strip().splitlines()[-1]]
    else:
        print("NOTE    The BOM skill is not installed here, so makes, modules and accessories are not checked.")
    if bad:
        sys.exit("\n".join(f"ERROR   {b}" for b in dict.fromkeys(bad)))
    look = house_style.load(None, a.profile, SURVEY["project"], "report")
    if 1.05 / (luminance(look["colour"]) + .05) < 4.5:
        print(f"WARNING colour #{look['colour']} is too light: white heading text on it is hard to read")
    print("Header:", house_style.line(look) or "(empty)")
    print("Logo:", pathlib.Path(look["logo"]).name if look.get("logo") else "none")
    print("Preferred makes:", len(settings.get("preferred_makes") or []))
    if a.sample:
        from docx import Document
        doc = Document()
        house_style.word(doc, look)
        doc.add_heading("Sample page", 0)
        doc.add_paragraph("This page shows your header, footer, colour and font. The project number and revision are made up.")
        doc.add_heading("A section heading", 1)
        doc.add_paragraph("Normal text in your documents looks like this.")
        doc.save(a.sample)
        print(f"Wrote {a.sample}")


if __name__ == "__main__":
    main()
