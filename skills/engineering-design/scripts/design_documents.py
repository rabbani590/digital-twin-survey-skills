#!/usr/bin/env python3
"""Make the engineering design documents of a survey.

Usage: python3 design_documents.py survey.json FOLDER [--only ded,fds,integration,risk,options] [--pdf] [--calculations calculations.json] [--profile company-profile.json]
       python3 design_documents.py survey.json --start-decisions decisions.json

The second form writes the questions that the survey leaves open, with options but without scores. Fill it, and copy the list into 'decisions' of survey.json.
"""
import argparse
import json
import pathlib
import sys

import design_model
import house_style
import pdf_out
import survey_common as sc

# key: (file, title)
FILES = {"ded": ("detailed-engineering-design.docx", "Detailed engineering design"), "fds": ("functional-design-specification.docx", "Functional design specification"),
         "integration": ("integration-specification.xlsx", "Integration specification"), "risk": ("risk-gap-traceability.xlsx", "Risk, gap and traceability register (internal)"),
         "options": ("solution-options.docx", "Solution options and phases (internal)")}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("survey")
    ap.add_argument("folder", nargs="?")
    ap.add_argument("--only", help=f"some of: {', '.join(FILES)}")
    ap.add_argument("--start-decisions", metavar="FILE")
    ap.add_argument("--calculations", help="results of the engineering-calculations skill, shown in the detailed design")
    ap.add_argument("--pdf", action="store_true", help="also save the Word documents as PDF. Needs LibreOffice")
    ap.add_argument("--profile")
    a = ap.parse_args()
    if bool(a.folder) == bool(a.start_decisions):
        ap.error("give a folder, or --start-decisions with a file name")
    wanted = [k.strip() for k in a.only.split(",")] if a.only else list(FILES)
    if set(wanted) - set(FILES):
        ap.error(f"--only knows {', '.join(FILES)}")
    data = sc.load(a.survey)
    sc.report_checks(data)
    x = design_model.Design(data, house_style.read(house_style.find(a.survey, a.profile)))
    if a.calculations:
        try:
            found = json.loads(pathlib.Path(a.calculations).read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as e:
            sys.exit(f"Cannot read {a.calculations}: {e}")
        found = found.get("calculations") if isinstance(found, dict) else found
        if not isinstance(found, list) or not all(isinstance(r, dict) for r in found):
            sys.exit(f"{a.calculations}: expected the calculations.json of the engineering-calculations skill")
        x.calculations = found
    if a.start_decisions:
        path = pathlib.Path(a.start_decisions)
        if path.exists():
            ap.error(f"{path} exists. Name a new file, so that no scores are lost")
        found = design_model.starter(x)
        path.write_text(json.dumps({"decisions": found}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Wrote {path}: {design_model.many(len(found), 'open question')}")
        for d in found:
            print(f"  {d['id']}: {d['question']}")
        return
    try:
        import docx  # noqa: F401
    except ImportError:
        sys.exit("python-docx is needed: pip install python-docx")
    import register_files
    import word_files
    make = {"ded": word_files.detailed_design, "fds": word_files.functional_design, "options": word_files.options, "integration": register_files.integration, "risk": register_files.register}
    out = pathlib.Path(a.folder)
    out.mkdir(parents=True, exist_ok=True)
    if not x.points:
        print("CHECK the survey has no points. Run suggest_points.py from the io-summary skill first, or most tables stay empty")
    for p in x.unsafe:
        print(f"CHECK {p['tag']}: command on life-safety equipment, left out")
    for c in design_model.release_checks(x):
        if c["open"]:
            print(f"CHECK open: {c['check']} ({len(c['open'])}: {sc.short_tags(c['open'], 3)})")
    for k in wanted:
        name, title = FILES[k]
        look = house_style.load(a.survey, a.profile, data["project"], k)
        said = make[k](x, look, out / name)
        print(f"Wrote {out / name}: {title}. " + ", ".join(f"{v} {w}" for w, v in said.items()))
        if a.pdf and name.endswith(".docx"):
            pdf_out.beside(out / name)


if __name__ == "__main__":
    main()
