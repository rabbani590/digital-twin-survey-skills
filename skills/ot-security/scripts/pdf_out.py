#!/usr/bin/env python3
"""Save Word documents as PDF with LibreOffice.

Usage: python3 pdf_out.py FILE_OR_FOLDER ... [--out FOLDER]

A folder means every .docx in it. Each PDF gets the name of its document. The document itself is not changed.
Ends with code 3 when LibreOffice is not installed, and with code 1 when a file could not be converted.
"""
import argparse
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

MISSING = ("LibreOffice is not installed, so no PDF was made. Install it from https://www.libreoffice.org "
           "(on Debian or Ubuntu: apt install libreoffice-writer), or open the document in Word and choose Save as PDF.")
PLACES = ("/Applications/LibreOffice.app/Contents/MacOS/soffice", r"C:\Program Files\LibreOffice\program\soffice.exe",
          r"C:\Program Files (x86)\LibreOffice\program\soffice.exe")
UNCHECKED = "WARNING pdftotext is not installed, so the text of the PDF was not compared with the Word file. Compare them before you send the PDF."
SECONDS = 180


class NoOffice(Exception):
    pass


def office():
    return next((p for p in (shutil.which("soffice"), shutil.which("libreoffice"), *PLACES) if p and os.path.exists(p)), None)


def lost_text(document, pdf):
    """Percent of the document's words that the PDF lacks. 0 below 3%, or when pdftotext is not installed."""
    if not shutil.which("pdftotext"):
        return 0
    with zipfile.ZipFile(document) as z:
        xml = z.read("word/document.xml").decode("utf-8", "ignore")
    words = lambda t: len(re.findall(r"[^\W\d_]{3,}", t))
    text = " ".join("".join(re.findall(r"<w:t(?: [^>]*)?>([^<]*)</w:t>", p)) for p in xml.split("</w:p>"))
    have = words(subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True, text=True, encoding="utf-8", errors="replace").stdout)
    need = words(re.sub(r"&\w+;", " ", text))
    lost = round(100 * (need - have) / need) if need else 0
    return lost if lost >= 3 else 0


def safe_copy(source, target):
    """A copy for LibreOffice in which each table keeps its repeated header with the first two rows. When only one row fits
    under the header at the end of a page, LibreOffice can lose all later rows. This covers the tables of every document."""
    try:
        from docx import Document
    except ImportError:
        shutil.copyfile(source, target)
        return
    d = Document(str(source))
    for t in d.element.body.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}tbl"):
        rows = t.tr_lst
        if len(rows) > 2 and rows[0].xpath("./w:trPr/w:tblHeader"):
            for row in rows[:min(3, len(rows) - 1)]:
                for p in row.xpath("./w:tc/w:p"):
                    p.get_or_add_pPr().keepNext_val = True
    d.save(str(target))


def convert(source, folder=None):
    """Write the PDF beside the document, or into the folder, and return its path. Raises NoOffice or OSError."""
    source = pathlib.Path(source).resolve()
    program = office()
    if not program:
        raise NoOffice(MISSING)
    target = pathlib.Path(folder).resolve() if folder else source.parent
    target.mkdir(parents=True, exist_ok=True)
    final = target / f"{source.stem}.pdf"
    with tempfile.TemporaryDirectory() as tmp:
        # An own user profile, so that an open LibreOffice window does not block the conversion
        copy = pathlib.Path(tmp, "in", source.name)
        copy.parent.mkdir()
        safe_copy(source, copy)
        try:
            r = subprocess.run([program, f"-env:UserInstallation={pathlib.Path(tmp, 'profile').as_uri()}", "--headless", "--convert-to", "pdf", "--outdir", tmp, str(copy)],
                               capture_output=True, text=True, timeout=SECONDS)
        except subprocess.TimeoutExpired:
            raise OSError(f"{source.name}: no PDF after {SECONDS} seconds")
        made = pathlib.Path(tmp, final.name)
        # LibreOffice may report success without writing a file, so the file itself is checked
        if not made.exists() or made.read_bytes()[:5] != b"%PDF-":
            raise OSError(f"{source.name}: LibreOffice made no PDF. {(r.stderr or r.stdout).strip()[-200:]}".strip())
        lost = lost_text(source, made)
        if lost:
            raise OSError(f"{source.name}: the PDF lacks {lost}% of the text, which is a fault in LibreOffice. Open the document in Word and choose Save as PDF")
        shutil.copyfile(made, final)
    return final


def beside(document):
    """For the --pdf option: the PDF beside a document that was just written. A problem gives a warning, and the Word file stays."""
    old = pathlib.Path(document).with_suffix(".pdf")
    try:
        old.unlink(missing_ok=True)  # an old PDF must never stay beside a new document
        print(f"Wrote {convert(document)}")
        if not shutil.which("pdftotext"):
            print(UNCHECKED, file=sys.stderr)
        return True
    except (NoOffice, OSError) as e:
        print(f"WARNING {e}", file=sys.stderr)
        return False


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--out", help="folder for the PDF files. Without it, each PDF goes beside its document")
    a = ap.parse_args()
    files = []
    for p in map(pathlib.Path, a.paths):
        if p.is_dir():
            files += sorted(f for f in p.rglob("*.docx") if not f.name.startswith(("~$", ".")))
        elif p.is_file() and p.suffix.lower() == ".docx":
            files.append(p)
        else:
            ap.error(f"{p} is not a Word document or a folder")
    if not files:
        ap.error("no .docx files found")
    if a.out and len({f.stem for f in files}) < len(files):
        ap.error("two documents have the same name, so one PDF would replace the other. Leave out --out")
    bad = 0
    for f in files:
        try:
            print(f"Wrote {convert(f, a.out)}")
            if not shutil.which("pdftotext"):
                print(UNCHECKED, file=sys.stderr)
        except NoOffice as e:
            print(f"ERROR {e}", file=sys.stderr)
            sys.exit(3)
        except OSError as e:
            print(f"ERROR {e}", file=sys.stderr)
            bad += 1
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
