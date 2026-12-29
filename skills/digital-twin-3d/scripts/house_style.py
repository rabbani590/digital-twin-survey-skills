"""Company look for every output: name, logo, document number, colour, font and confidentiality line.

The settings are the 'document' part of company-profile.json. Everything is optional.
"""
import json
import pathlib
import re
import sys

NAME = "company-profile.json"
HOME = pathlib.Path.home() / ".claude" / NAME
TEXT = ("company", "logo", "number", "confidentiality", "colour", "font", "contact")
CODES = {"report": "SSR", "checklist": "CHK", "io": "IO", "bom": "BOM", "3d": "3D", "solution": "SOL", "changes": "CHG", "architecture": "ARC", "specification": "SPC", "plan": "IMP",
         "ded": "DED", "fds": "FDS", "integration": "INT", "risk": "RSK", "options": "OPT",
         "installation": "INS", "tests": "TPR", "record": "TST", "commissioning": "TCR", "handover": "HOR", "manual": "OMM", "asbuilt": "ABD", "hours": "HRS", "security": "SEC", "protocol": "PTC"}
PLACES = ("project", "type", "site", "client", "revision", "date", "year")
DARK = "1F3A4D"


def find(survey, given=None):
    """The file named by the user, else the one beside the survey, else the one saved for all projects."""
    if given:
        return pathlib.Path(given)
    beside = pathlib.Path(survey).resolve().parent / NAME if survey else HOME
    return next((p for p in (beside, HOME) if p.exists()), None)


def read(path):
    if path is None:
        return {}
    try:
        found = json.loads(pathlib.Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        sys.exit(f"Cannot read {path}: {e}")
    if not isinstance(found, dict):
        sys.exit(f"{path}: the top level must be an object")
    return found


def problems(doc):
    """What is wrong with a 'document' part."""
    if not isinstance(doc, dict):
        return ["document must be an object"]
    bad = [f"unknown document setting '{k}' (use {', '.join((*TEXT, 'type_codes'))})" for k in doc if k not in (*TEXT, "type_codes")]
    bad += [f"document.{k} must be text" for k in TEXT if doc.get(k) is not None and not isinstance(doc[k], str)]
    if doc.get("colour") and not re.fullmatch(r"#?[0-9a-fA-F]{6}", str(doc["colour"])):
        bad.append("document.colour must have six hex digits, such as #1F3A4D")
    for p in re.findall(r"\{(.*?)\}", str(doc.get("number") or "")):
        if p not in PLACES:
            bad.append(f"document.number: unknown part {{{p}}} (use {', '.join('{%s}' % x for x in PLACES)})")
    codes = doc.get("type_codes") or {}
    if not isinstance(codes, dict) or any(k not in CODES or not isinstance(v, str) for k, v in codes.items()):
        bad.append(f"document.type_codes must give text for {', '.join(CODES)}")
    return bad


def load(survey, given, project, kind):
    """The look for one document. 'kind' is a key of CODES. A number with a missing part is left out, never half filled."""
    path = find(survey, given)
    settings = read(path)
    doc = settings.get("document") or {}
    bad = problems(doc)
    if bad:
        sys.exit("\n".join(f"{path}: {b}" for b in bad))
    look = {k: doc[k] for k in TEXT if doc.get(k)}
    if not look.get("company") and settings.get("company"):
        look["company"] = str(settings["company"])
    look["colour"] = str(look.get("colour") or DARK).lstrip("#").upper()
    if look.get("logo"):
        logo = (path.resolve().parent / look["logo"]).resolve()
        if logo.is_file():
            look["logo"] = str(logo)
        else:
            print(f"WARNING logo {look.pop('logo')} was not found, so it is left out", file=sys.stderr)
    date = str(project.get("survey_date") or "")
    year = re.search(r"\b(?:19|20)\d\d\b", date)
    values = {"project": project.get("number"), "type": {**CODES, **(doc.get("type_codes") or {})}[kind], "site": project.get("site"),
              "client": project.get("client"), "revision": project.get("revision"), "date": date, "year": year and year.group()}
    lacking = [p for p in re.findall(r"\{(.*?)\}", look.get("number", "")) if not values[p]]
    if lacking:
        print(f"WARNING no document number, because the project has no {' or '.join(lacking)}", file=sys.stderr)
        look.pop("number")
    elif look.get("number"):
        look["number"] = re.sub(r"\{(.*?)\}", lambda m: str(values[m[1]]), look["number"])
    look["revision"] = str(project.get("revision") or "")
    return look


def line(look):
    return "   |   ".join(x for x in (look.get("company"), look.get("number"), f"Revision {look['revision']}" if look.get("revision") else "") if x)


def word(doc, look):
    """Heading colour, font, header and footer of a python-docx document. Call it before adding text."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor
    for n in ("Title", "Heading 1", "Heading 2"):
        doc.styles[n].font.color.rgb = RGBColor.from_string(look["colour"])
        if look.get("font"):
            doc.styles[n].font.name = look["font"]
            fonts = doc.styles[n].element.get_or_add_rPr().get_or_add_rFonts()
            for k in ("asciiTheme", "hAnsiTheme"):
                fonts.attrib.pop(qn(f"w:{k}"), None)
    if look.get("font"):
        doc.styles["Normal"].font.name = look["font"]
    head, foot = doc.sections[0].header.paragraphs[0], doc.sections[0].footer.paragraphs[0]
    if look.get("logo"):
        try:
            head.add_run().add_picture(look["logo"], height=Cm(1))
            head.add_run("   ")
        except Exception:
            print("WARNING the logo could not be read, so it is left out. Use a PNG or JPG file.", file=sys.stderr)
    head.add_run(line(look)).font.size = Pt(8.5)
    before = "   |   ".join(x for x in (look.get("confidentiality"), look.get("contact")) if x)
    foot.add_run(before + "   |   " if before else "").font.size = Pt(8.5)
    foot.add_run("Page ").font.size = Pt(8.5)
    for kind, text in (("begin", None), (None, "PAGE"), ("end", None)):
        run = foot.add_run()
        run.font.size = Pt(8.5)
        el = OxmlElement("w:fldChar" if kind else "w:instrText")
        if kind:
            el.set(qn("w:fldCharType"), kind)
        else:
            el.text = text
        run._r.append(el)


def excel(wb, look):
    """Header, footer, heading colour and font of every sheet, for printing and on screen."""
    from copy import copy
    from openpyxl.styles import PatternFill
    fill = PatternFill("solid", fgColor=look["colour"])
    safe = lambda t: str(t).replace("&", "&&")
    for ws in wb.worksheets:
        for place, text in ((ws.oddHeader.left, line(look)), (ws.oddFooter.left, "   |   ".join(x for x in (look.get("confidentiality"), look.get("contact")) if x))):
            if text:
                place.text = safe(text)
        ws.oddFooter.right.text = "Page &P of &N"
        if look["colour"] == DARK and not look.get("font"):
            continue
        for row in ws.iter_rows():
            for c in row:
                if c.fill.fill_type == "solid" and str(c.fill.fgColor.rgb)[-6:] == DARK:
                    c.fill = fill
                if look.get("font") and (c.value is not None):
                    f = copy(c.font)
                    f.name, f.scheme = look["font"], None
                    c.font = f
