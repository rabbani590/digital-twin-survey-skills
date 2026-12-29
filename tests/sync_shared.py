"""Copy the shared files into every skill. Use --check to only compare."""
import pathlib
import shutil
import sys

root = pathlib.Path(__file__).resolve().parent.parent
stale = []
XLSX = ("io-summary", "bom-preparation", "engineering-design")
DRAWS = ("system-architecture", "solution-document", "engineering-design")
NO_STYLE = ("final-check", "photo-reader")  # skills that make no styled document
NO_SURVEY = ("company-setup", "final-check")  # skills that never read a survey
for skill in sorted((root / "skills").iterdir()):
    files = [("house_style.py", "scripts")] if skill.name not in NO_STYLE else []
    if skill.name not in NO_SURVEY:
        files += [("survey_common.py", "scripts"), ("survey-format.md", "references")]
    if skill.name in XLSX:
        files += [("xlsx_common.py", "scripts"), ("engineering.py", "scripts")]
    if skill.name in DRAWS:
        files += [("architecture.py", "scripts"), ("engineering.py", "scripts")]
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
