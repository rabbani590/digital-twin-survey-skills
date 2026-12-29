"""Copy the shared files into every skill. Use --check to only compare."""
import pathlib
import shutil
import sys

root = pathlib.Path(__file__).resolve().parent.parent
stale = []
XLSX = ("io-summary", "bom-preparation", "engineering-design", "testing-handover", "protocol-test", "ot-security")
XLSX_ONLY = ("engineering-calculations", "document-reader", "engineering-hours", "calculation-check", "evidence-score")  # workbooks, without the network calculations
SIZES = (*XLSX, "technical-specification", "implementation-plan", "system-architecture", "solution-document")  # skills that read the engineering results
WORD = ("technical-specification", "implementation-plan", "engineering-design", "ot-security")
PDF = ("site-survey-report", "solution-document", *WORD, "testing-handover")
DRAWS = ("system-architecture", "solution-document", "engineering-design")
STANDARDS = ("site-survey-report", "io-summary", "bom-preparation", "solution-document", "final-check", "technical-specification", "engineering-design")
PROOF = ("evidence-score", "engineering-design")  # skills that show how well a recommendation is supported
NO_STYLE = ("final-check", "photo-reader", "document-reader", "engineering-calculations", "calculation-check", "evidence-score")  # skills that make no styled document
NO_SURVEY = ("company-setup", "final-check", "calculation-check")  # calculation-check has its own reader on purpose
for skill in sorted((root / "skills").iterdir()):
    files = [("house_style.py", "scripts")] if skill.name not in NO_STYLE else []
    if skill.name not in NO_SURVEY:
        files += [("survey_common.py", "scripts"), ("survey-format.md", "references")]
    if skill.name in XLSX + XLSX_ONLY:
        files.append(("xlsx_common.py", "scripts"))
    if skill.name in SIZES:
        files.append(("engineering.py", "scripts"))
    if skill.name in WORD:
        files.append(("word_common.py", "scripts"))
    if skill.name in PDF:
        files.append(("pdf_out.py", "scripts"))
    if skill.name in DRAWS:
        files.append(("architecture.py", "scripts"))
    if skill.name in PROOF:
        files.append(("evidence.py", "scripts"))
    if skill.name in STANDARDS:
        files.append(("indian-standards.json", "references"))
    for src, dst in files:
        a, b = root / "shared" / src, skill / dst / src
        if not b.exists() or a.read_bytes() != b.read_bytes():
            stale.append(str(b.relative_to(root)))
            if "--check" not in sys.argv:
                b.parent.mkdir(exist_ok=True)
                shutil.copyfile(a, b)
if "--check" in sys.argv and stale:
    sys.exit("Out of date: " + ", ".join(stale))
print("Shared files are in sync" if not stale else "Updated: " + ", ".join(stale))
