#!/usr/bin/env python3
"""Write an ROI inputs file with sourced saving rates for the survey's site type.

Usage: python3 start_roi.py survey.json roi-inputs.json [--currency INR]
Costs are left empty (null) for the user to supply.
"""
import argparse
import json
import pathlib
import re
import sys

import survey_common as sc
from solution_document import profile

RATES = pathlib.Path(__file__).resolve().parent.parent / "references" / "saving-rates.json"


def saving(name, rate):
    return {"name": name, "baseline": None, "basis": "client", "source": "", "percent": {c: rate[c] for c in ("low", "base", "high")},
            "percent_basis": rate["basis"], "percent_source": f"{rate['source']} ({rate['url']})"}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("survey")
    ap.add_argument("output")
    ap.add_argument("--currency", default="")
    a = ap.parse_args()
    if pathlib.Path(a.output).exists():
        sys.exit(f"{a.output} already exists. Move it first, so that its figures are not lost.")
    survey = sc.load(a.survey)
    key, prof = profile(survey["project"])
    rates = json.loads(RATES.read_text(encoding="utf-8"))
    energy = rates["energy"][key]
    data = {"currency": a.currency, "period_years": 5, "first_year_percent": 50, "discount_percent": None,
            "capital": [{"name": "Equipment, installation and software setup", "amount": None, "basis": "quote", "source": ""}],
            "running": [{"name": "Hosting, licences and support", "amount": None, "basis": "quote", "source": ""}],
            "savings": [saving("Energy", energy), saving("Maintenance", rates["maintenance"])]}
    if any(d.get("system") == "water" and re.search(r"meter", str(d.get("description")), re.I) for d in survey["devices"]):
        data["savings"].append({"name": "Water", "baseline": None, "basis": "client", "source": "", "percent": {"low": None, "base": None, "high": None},
                                "percent_basis": "assumed", "percent_source": "No published rate is supplied. Agree one with the client, for example from measured night flow"})
    with open(a.output, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    print(f"Wrote {a.output} for a {prof['label']}")
    print(f"  Energy saving {energy['low']:g}% / {energy['base']:g}% / {energy['high']:g}% ({energy['basis']}): {energy['source']}")
    air = rates["compressed_air"]
    if key in air["applies_to"]:
        print("  If compressor electricity is known, it can be its own line at "
              f"{air['low']}% / {air['base']}% / {air['high']}%. Take it out of the energy line first. See references/roi-method.md")


if __name__ == "__main__":
    main()
