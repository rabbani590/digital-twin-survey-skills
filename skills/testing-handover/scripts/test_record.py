#!/usr/bin/env python3
"""Make the test record: one Excel workbook with every installation check, FAT, SAT and commissioning test, to fill in on site.

Usage: python3 test_record.py survey.json test-record.xlsx [--update filled-record.xlsx] [--profile company-profile.json]
"""
import argparse
import pathlib
import sys

import record
import survey_common as sc
import test_list as tl


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("survey")
    ap.add_argument("output")
    ap.add_argument("--update", metavar="OLD", help="a filled record of an earlier survey revision, whose entries are carried over")
    ap.add_argument("--profile")
    a = ap.parse_args()
    out = pathlib.Path(a.output)
    if a.update and pathlib.Path(a.update).resolve() == out.resolve():
        ap.error("give the new workbook another name, so that the filled one stays as it was")
    if out.exists():  # results from site exist only once
        ap.error(f"{out} exists already and may hold results. Choose a new name, or use --update {out} with a new name")
    data = sc.load(a.survey)
    sc.report_checks(data)
    scope = tl.Scope(data)
    if not scope.devices and not scope.panels:
        sys.exit("The survey has no devices or panels, so there is nothing to test.")
    old = record.read(a.update) if a.update else None
    told = record.write(a.survey, a.output, scope, a.profile, old)
    for t in scope.open + scope.notes:
        print("CHECK", t)
    if old:
        print(f"Kept {told['kept']} entries.")
        if told["again"]:
            print(f"CHECK must be tested again, because what they depend on changed: {', '.join(told['again'])}")
        if told["gone"]:
            print(f"CHECK no longer in the survey, moved to 'No Longer Tested': {', '.join(told['gone'])}")
    print(f"Wrote {a.output}: {told['tests']} tests" + ("" if old else ", all without a result"))


if __name__ == "__main__":
    main()
