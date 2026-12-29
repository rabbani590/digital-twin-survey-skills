"""Pack all skills into one file for the Claude apps. Use --check to only compare."""
import pathlib
import sys
import zipfile

root = pathlib.Path(__file__).resolve().parent.parent
target = root / "install" / "digital-twin-survey-skills.zip"
files = [root / ".claude-plugin" / "plugin.json", root / "LICENSE", root / "requirements.txt"]
files += sorted(f for f in (root / "skills").rglob("*") if f.is_file() and not {"tests", "__pycache__"} & set(f.relative_to(root).parts))
want = {f.relative_to(root).as_posix(): f.read_bytes() for f in files}
have = {}
if target.exists():
    with zipfile.ZipFile(target) as z:
        have = {n: z.read(n) for n in z.namelist()}
if have == want:
    print("The plugin file is up to date")
elif "--check" in sys.argv:
    sys.exit("The plugin file is out of date. Run python3 tests/build_plugin.py")
else:
    target.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in want.items():
            z.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), data, zipfile.ZIP_DEFLATED)
    print(f"Wrote {target.relative_to(root)}: {len(want)} files, {target.stat().st_size // 1024} KB")
