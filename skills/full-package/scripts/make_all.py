#!/usr/bin/env python3
"""Make every document from one survey file.

Usage: python3 make_all.py survey.json package [--roi roi-inputs.json] [--prices FILE] [--currency INR]
                           [--all-equipment] [--include-control] [--profile company-profile.json] [--plan plan-inputs.json] [--pdf]
"""
import argparse
import json
import pathlib
import re
import shutil
import subprocess
import sys

import house_style
import survey_common as sc

MADE = ("client/1-site-survey-report.docx", "client/2-io-summary.xlsx", "client/3-bom.xlsx", "client/4-digital-twin-3d.html", "client/5-solution-document.docx",
        "client/6-system-architecture.html", "client/7-technical-specification.docx", "client/8-implementation-plan.docx",
        "internal/boq.xlsx", "internal/bom-full.xlsx", "internal/supplier-price-request.xlsx", "internal/open-points-for-our-team.md", "internal/survey-used.json",
        "internal/engineering-calculations.xlsx", "internal/calculations.json", "internal/calculation-check.xlsx", "internal/calculation-check.json", "internal/evidence-scores.xlsx", "internal/evidence-scores.json",
        *(f"internal/design/{n}" for n in ("detailed-engineering-design.docx", "functional-design-specification.docx", "integration-specification.xlsx",
                                           "risk-gap-traceability.xlsx", "solution-options.docx")))
SKILLS = pathlib.Path(__file__).resolve().parents[2]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("survey")
    ap.add_argument("output", help="folder for the package")
    ap.add_argument("--roi", help="ROI inputs file with the client's costs")
    ap.add_argument("--prices", help="supplier prices for the BOM")
    ap.add_argument("--currency", default="")
    ap.add_argument("--profile")
    ap.add_argument("--plan", help="inputs file of the implementation plan, with durations")
    ap.add_argument("--pdf", action="store_true", help="also save each Word document as PDF. Needs LibreOffice")
    ap.add_argument("--all-equipment", action="store_true")
    ap.add_argument("--include-control", action="store_true")
    a = ap.parse_args()
    source, out = pathlib.Path(a.survey).resolve(), pathlib.Path(a.output).resolve()
    data = sc.load(str(source))
    sc.report_checks(data)  # stops on errors
    for f in (a.roi, a.prices, a.profile, a.plan):
        if f and not pathlib.Path(f).exists():
            ap.error(f"{f} does not exist")
    if out.exists() and any(out.iterdir()) and not (out / "internal" / "package.json").exists():
        ap.error(f"{out} holds other files. Name a new folder.")
    client, internal = out / "client", out / "internal"
    for d in (client, internal):
        d.mkdir(parents=True, exist_ok=True)
    for name in MADE:  # an old file must never stay in a new set
        (out / name).unlink(missing_ok=True)
        (out / name).with_suffix(".pdf").unlink(missing_ok=True)
    found = house_style.find(source, a.profile)
    look = ["--profile", str(found)] if found else []
    word = [*look, *(["--pdf"] if a.pdf else [])]
    results, skipped = {}, []

    def step(title, script, *args, keep=r"^(CHECK|ERROR|WARNING|NOTE)"):
        path = SKILLS / script
        if not path.exists():
            skipped.append(f"{title}: the {path.parts[-3]} skill is not installed beside this one")
            return False
        r = subprocess.run([sys.executable, str(path), *map(str, args)], capture_output=True, text=True, cwd=source.parent)
        said = [ln for ln in (r.stdout + r.stderr).splitlines() if re.match(keep, ln)]
        if r.returncode:
            sys.exit(f"{title} failed:\n" + "\n".join(said or (r.stderr or r.stdout).strip().splitlines()[-3:]))
        results[title] = said
        return True

    survey = internal / "survey-used.json"
    # Photos in the survey are named relative to it, so the working copy stays beside the original until the end.
    work = source.with_name(f".{source.stem}-package.json")
    try:
        extra = [f for f, on in (("--all-equipment", a.all_equipment), ("--include-control", a.include_control)) if on]
        if not step("Signals", "io-summary/scripts/suggest_points.py", source, work, *extra):
            shutil.copyfile(source, work)
        step("Survey report", "site-survey-report/scripts/survey_report.py", work, client / "1-site-survey-report.docx", *word)
        filled = sc.load(str(work))
        if filled["points"]:
            io = client / "2-io-summary.xlsx"
            use_io = step("IO summary", "io-summary/scripts/io_summary.py", work, io, *look)
        else:
            use_io = False
            skipped.append("IO summary: the survey names no signals and no equipment to connect")
        buys = any(d.get("status") == "new" for d in filled["devices"] + filled["panels"])
        if buys:
            step("BOM", "bom-preparation/scripts/bom.py", work, internal / "bom-full.xlsx", "--rfq", internal / "supplier-price-request.xlsx",
                 "--client", client / "3-bom.xlsx", "--boq", internal / "boq.xlsx", *(["--io", io] if use_io else []), *(["--prices", a.prices] if a.prices else []),
                 *(["--currency", a.currency] if a.currency else []), *look)
            step("Technical specification", "technical-specification/scripts/specification.py", work, client / "7-technical-specification.docx", "--bom", internal / "bom-full.xlsx", *word)
        else:
            skipped.append("BOM and technical specification: the survey has no new devices or panels")
        step("3D page", "digital-twin-3d/scripts/build_3d_page.py", work, "-o", client / "4-digital-twin-3d.html", *look)
        if filled["devices"] or filled["panels"]:
            step("System architecture", "system-architecture/scripts/draw_architecture.py", work, client / "6-system-architecture.html", *look)
        else:
            skipped.append("System architecture: the survey has no devices or panels")
        numbers = internal / "calculations.json"
        if filled.get("consumption") or any(x.get("engineering") for x in filled["assets"]):
            step("Engineering calculations", "engineering-calculations/scripts/calculate.py", work, internal / "engineering-calculations.xlsx", "--json", numbers)
        if filled["points"]:
            step("Engineering design", "engineering-design/scripts/design_documents.py", work, internal / "design", *(["--calculations", numbers] if numbers.exists() else []), *look)
        else:
            skipped.append("Engineering design: the survey names no signals")
        roi = pathlib.Path(a.roi).resolve() if a.roi else None
        blank = internal / "roi-inputs.json"
        if not roi and not blank.exists():
            step("ROI inputs", "solution-document/scripts/start_roi.py", work, blank, *(["--currency", a.currency] if a.currency else []))
        document = client / "5-solution-document.docx"
        if step("Solution document", "solution-document/scripts/solution_document.py", work, document, *(["--roi", roi] if roi else []), *word):
            for notes in client.glob("*-internal.md"):
                shutil.move(notes, internal / "open-points-for-our-team.md")
        made = [("--calculations", internal / "engineering-calculations.xlsx"), ("--io", client / "2-io-summary.xlsx"), ("--bom", internal / "bom-full.xlsx")]
        if roi and document.exists():
            made += [("--roi", roi), ("--solution", document)]
        given = [x for pair in made if pair[1].exists() for x in pair]
        if given:
            step("Calculation check", "calculation-check/scripts/check_calculations.py", work, internal / "calculation-check.xlsx", *given, "--json", internal / "calculation-check.json")
        known = [("--calculations", internal / "calculations.json"), ("--check", internal / "calculation-check.json")]
        step("Evidence scores", "evidence-score/scripts/evidence_score.py", work, internal / "evidence-scores.xlsx", *[x for pair in known if pair[1].exists() for x in pair], "--json", internal / "evidence-scores.json")
        plan = pathlib.Path(a.plan).resolve() if a.plan else None
        if not plan and not (internal / "plan-inputs.json").exists():
            step("Plan inputs", "implementation-plan/scripts/implementation_plan.py", work, "--start", internal / "plan-inputs.json")
        step("Implementation plan", "implementation-plan/scripts/implementation_plan.py", work, client / "8-implementation-plan.docx", *(["--inputs", plan] if plan else []), *word)
        shutil.copyfile(work, survey)
    finally:
        work.unlink(missing_ok=True)

    seen = set()
    for title, said in results.items():
        for ln in said:
            if ln not in seen:
                seen.add(ln)
                print(f"{ln}   [{title}]")
    counts = {"assets": len(filled["assets"]), "devices": len(filled["devices"]), "new_devices": sum(d.get("status") == "new" for d in filled["devices"]),
              "points": len(filled["points"]), "assumed_points": sum(bool(p.get("assumed")) for p in filled["points"]),
              "findings": len(filled["findings"]), "gaps": len(filled["gaps"])}
    files = sorted(str(f.relative_to(out)) for f in out.rglob("*") if f.is_file())
    (internal / "package.json").write_text(json.dumps({"project": filled["project"].get("name"), "revision": filled["project"].get("revision"), "counts": counts,
                                                       "skipped": skipped, "files": files}, indent=1, ensure_ascii=False), encoding="utf-8")
    for s in skipped:
        print("SKIPPED", s)
    print("Counts:", ", ".join(f"{v} {k.replace('_', ' ')}" for k, v in counts.items()))
    print(f"Wrote {out}: send only the files in 'client'")
    for f in files:
        print("  ", f)


if __name__ == "__main__":
    main()
