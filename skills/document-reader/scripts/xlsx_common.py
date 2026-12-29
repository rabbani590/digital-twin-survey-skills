"""Small openpyxl helpers for the IO summary and BOM workbooks."""
import pathlib
import shutil
import subprocess
import sys
import tempfile

try:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, PatternFill
    from openpyxl.styles import Font as _Font
    from openpyxl.utils import get_column_letter
except ImportError:
    sys.exit("openpyxl is needed: pip install openpyxl")

HEAD = PatternFill("solid", fgColor="1F3A4D")
INPUT = PatternFill("solid", fgColor="FFF4CC")


def Font(**kw):
    """One typeface everywhere. openpyxl leaves it unset, which prints as a serif font."""
    return _Font(**{"name": "Calibri", "size": 11, **kw})


class Formula(str):
    """Marks text that is a formula. All other text is written as text, so that a
    survey value such as '=1+1' or '-20-50' never runs as a formula."""


def put(ws, row, col, value, bold=False, fill=None, fmt=None, wrap=True):
    c = ws.cell(row, col)
    if isinstance(value, Formula):
        c.value = str(value)
    elif isinstance(value, str):
        c.value = value
        c.data_type = "s"
    else:
        c.value = value
    c.alignment = Alignment(vertical="top", wrap_text=wrap and isinstance(value, str) and not isinstance(value, Formula))
    if bold:
        c.font = Font(bold=True)
    if fill:
        c.fill = fill
    if fmt:
        c.number_format = fmt
    return c


def table(ws, row, headers, rows, widths=None):
    """Write a header and rows. Returns the first free row."""
    for i, h in enumerate(headers, 1):
        c = put(ws, row, i, h)
        c.font, c.fill = Font(bold=True, color="FFFFFF"), HEAD
        column = [r[i - 1] for r in rows if len(r) >= i and r[i - 1] not in (None, "")]
        if column and all(isinstance(v, (int, float, Formula)) for v in column):
            c.alignment = Alignment(horizontal="right", vertical="top", wrap_text=True)
    for r in rows:
        row += 1
        for i, v in enumerate(r, 1):
            put(ws, row, i, v)
    for i, w in enumerate(widths or [], 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    return row + 1


def page(ws, landscape=True):
    ws.page_setup.orientation = "landscape" if landscape else "portrait"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True


def save(wb, path):
    """Save, then let LibreOffice store the formula results when it is installed.
    Without it the formulas are still correct and calculate when Excel opens the file."""
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    office = shutil.which("soffice") or shutil.which("libreoffice")
    if not office:
        return
    with tempfile.TemporaryDirectory() as tmp:
        try:
            subprocess.run([office, f"-env:UserInstallation={pathlib.Path(tmp, 'profile').as_uri()}", "--headless",
                            "--convert-to", "xlsx", "--outdir", tmp, str(path)],
                           check=True, capture_output=True, timeout=120)
            shutil.copyfile(pathlib.Path(tmp, path.name), path)
        except (subprocess.SubprocessError, OSError):
            print("Note: formula results are calculated when the file is opened.", file=sys.stderr)
