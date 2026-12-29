#!/usr/bin/env python3
"""Check finished documents before they are sent: errors, leftovers, wrong names, and facts that differ between files.

Usage: python3 final_check.py FILE_OR_FOLDER ... [--client] [--survey survey.json] [--expect "Site name"] [--not "Other client"] [--report check.md]
Reads .docx, .xlsx, .html and, when pdftotext is installed, .pdf. Changes nothing.
"""
import argparse
import html
import io
import json
import pathlib
import re
import shutil
import subprocess
import sys
import warnings
import zipfile

warnings.filterwarnings("ignore", module="openpyxl")
KINDS = (".docx", ".xlsx", ".xlsm", ".html", ".htm", ".pdf")
LEFTOVER = (r"\b(TODO|FIXME|XXX+|lorem ipsum|as an ai\b|i cannot verify|filecite|contentReference|oaicite|turn\d+(?:file|search|view)\d+|"
            r"here is the (?:updated|revised|final) (?:report|document|version)|certainly!|sure, here|insert (?:text|image|photo|table|name) here|"
            r"your (?:company|name) here|error! (?:reference|bookmark)[^.]{0,40})")
PLACEHOLDER = r"(\[(?:[A-Z][\w ]{2,30}|insert[^\]]{0,40}|\.{3}|_{2,})\]|<(?:insert|name|date|client)[^>]{0,30}>|\bTBC\b|\bTBD\b|\?\?+|_{5,})"
DOUBLED = r"\b(the|and|of|to|in|is|for|a|with|on|at|by)\s+\1\b"
SECRET = r"\b(password|passwd|pwd|passcode|pin code|api key)\b\s*(?:is|:|=)\s*(\S{3,})"
COST = r"\b(cost price|our cost|purchase price|landed cost|margin|mark-?up|supplier price|dealer price|discount from supplier)\b"
ERRORS = ("#REF!", "#VALUE!", "#NAME?", "#DIV/0!", "#N/A", "#NUM!", "#NULL!")
TAG = r"\b[A-Z]{1,6}(?:-[A-Z0-9]{1,6}){0,3}-?\d{1,4}[A-Z]?\b"
# Facts that must be the same wherever one tag is described: name, pattern, unit
FACTS = (("pipe size", r"\bDN\s?(\d{2,4})\b", "DN{}"), ("current rating", r"\b(\d{2,4}(?:\.\d+)?)\s?A\b(?!\w)", "{} A"), ("power", r"\b(\d+(?:\.\d+)?)\s?kW\b", "{} kW"),
         ("capacity", r"\b(\d+(?:\.\d+)?)\s?TR\b", "{} TR"), ("volume", r"\b(\d+(?:\.\d+)?)\s?(?:m³|m3|KL|kL)\b(?!/)", "{} m³"))
THINGS = r"(assets?|devices?|points|signals|sensors|meters|energy meters|water meters|flow meters|panels|gateways|pumps|chillers|ahus|rooms|floors|beds|findings)"
# "The panel complies with IS 732" needs proof. "Must comply", "to be checked" and "no compliance is claimed" do not claim anything
CLAIM = (r"\b(compl(?:y|ies|ied) with|(?:fully )?compliant (?:with|to)|in (?:full )?(?:compliance|conformity|accordance) with|conform(?:s|ed)? (?:to|with)|"
         r"(?:meets?|satisf(?:y|ies)) (?:all )?(?:the )?(?:requirements? of|applicable)|certified (?:to|as per)|(?:code|standards?|IS|NBC|BIS|CEA)[- ]compliant)\b")
RULE = r"(\b(?:IS|SP|IEC|ISO|NBC|NBCS|NEC|CEA|BIS|CPHEEO|ECBC|ECSBC)\b|\b(?i:standards?|codes?|regulations?|laws?|rules|norms|bye-?laws)\b)"
NO_CLAIM = r"\b(not|no|never|cannot|must|shall|should|to be|to confirm|check(?:ed)?|verif(?:y|ied)|whether|if|ask)\b"
CITED = r"\b(?:IS|SP)(?:/(?:IEC|ISO)(?:/TR|/TS)?)?[ -]?(\d{1,5}(?:-\d{1,2}(?!\d))*)\s*(?:\(?\s*Part\s*(\d+)[^):\d]{0,20}\)?)?\s*[:\u2013-]\s*((?:19|20)\d\d)\b"
STANDARDS = pathlib.Path(__file__).resolve().parent.parent / "references" / "indian-standards.json"
REVISION = r"\b(?:rev(?:ision)?\.?\s*[:#]?\s*|R)(\d{1,2})\b"


class Doc:
    def __init__(self, path):
        self.path, self.name = path, path.name
        self.blocks, self.issues = [], []  # blocks: paragraphs, or one table row as one text

    @property
    def text(self):
        return "\n".join(self.blocks)

    def add(self, level, what):
        if (level, what) not in self.issues:
            self.issues.append((level, what))


def gps(blob):
    try:
        from PIL import Image
        return bool(Image.open(io.BytesIO(blob)).getexif().get_ifd(0x8825))
    except Exception:
        return False


def read_word(d):
    try:
        from docx import Document
    except ImportError:
        sys.exit("python-docx is needed: pip install python-docx")
    doc = Document(d.path)
    for p in doc.element.body.iter("{%s}p" % doc.element.nsmap["w"]):
        if not any(a.tag.endswith("}tc") for a in p.iterancestors()):
            d.blocks.append("".join(t.text or "" for t in p.iter() if t.tag.endswith("}t")))
    for t in doc.tables:
        for r in t.rows:
            cells = []
            for c in r.cells:
                if not cells or c.text != cells[-1]:
                    cells.append(c.text)
            d.blocks.append(" | ".join(cells))
    for s in doc.sections:
        for part in (s.header, s.footer, s.first_page_header, s.first_page_footer):
            d.blocks += [p.text for p in part.paragraphs]
    with zipfile.ZipFile(d.path) as z:
        names, xml = z.namelist(), z.read("word/document.xml").decode("utf-8", "ignore")
        if "word/comments.xml" in names and "<w:comment " in z.read("word/comments.xml").decode("utf-8", "ignore"):
            d.add("STOP", "comments are still in the document")
        if re.search(r"<w:(ins|del)[ >]", xml):
            d.add("STOP", "tracked changes are still in the document")
        if "<w:vanish/>" in xml:
            d.add("CHECK", "hidden text")
        for n in names:
            if n.startswith("word/media/") and gps(z.read(n)):
                d.add("CHECK", f"photo {pathlib.Path(n).name} still holds the GPS position where it was taken")
    author = doc.core_properties.author
    if author and author.lower() not in ("python-docx", "openpyxl"):
        d.add("NOTE", f"file properties name the author '{author}'")


def read_excel(d, client):
    try:
        from openpyxl import load_workbook
    except ImportError:
        sys.exit("openpyxl is needed: pip install openpyxl")
    values, raw = load_workbook(d.path, data_only=True), load_workbook(d.path)
    empty = full = 0
    for ws in raw.worksheets:
        shown = values[ws.title]
        if ws.sheet_state != "visible":
            d.add("STOP" if client else "CHECK", f"sheet '{ws.title}' is hidden")
        hidden = [k for k, c in ws.column_dimensions.items() if c.hidden] + [str(k) for k, r in ws.row_dimensions.items() if r.hidden]
        if hidden:
            d.add("STOP" if client else "CHECK", f"sheet '{ws.title}' has hidden rows or columns: {', '.join(hidden[:8])}")
        for row in ws.iter_rows():
            cells = []
            for c in row:
                v = shown[c.coordinate].value
                formula = c.data_type == "f"
                if formula:
                    empty, full = empty + (v is None), full + (v is not None)
                if str(v) in ERRORS or c.data_type == "e" or formula and "#REF!" in str(c.value):
                    d.add("STOP", f"{v if str(v) in ERRORS else '#REF!'} in {ws.title}!{c.coordinate}")
                if formula and re.search(r"\[[^\]]+\.xls|\[\d+\]", str(c.value)):
                    d.add("STOP", f"{ws.title}!{c.coordinate} reads another workbook, which the reader does not have")
                if c.comment:
                    d.add("STOP" if client else "CHECK", f"note on cell {ws.title}!{c.coordinate}")
                if v not in (None, ""):
                    cells.append(str(v))
            if cells:
                d.blocks.append(" | ".join(cells))
    if empty and not full:  # a formula may give an empty text on purpose
        d.add("CHECK", f"{empty} formula{'s have' if empty > 1 else ' has'} no stored result, so phones and previews show empty cells. Open the file in Excel and save it")
    if raw.properties.creator and raw.properties.creator.lower() != "openpyxl":
        d.add("NOTE", f"file properties name the author '{raw.properties.creator}'")


def read_page(d):
    raw = d.path.read_text(encoding="utf-8", errors="replace")
    if re.search(r"<(?:script|link|img|iframe)[^>]+(?:src|href)=[\"']https?:", raw):
        d.add("CHECK", "the page loads parts from the internet, so it does not work offline")
    model = re.search(r'<script type="application/json"[^>]*>(.*?)</script>', raw, re.S)
    if model:
        try:
            def walk(x):
                if isinstance(x, dict):
                    flat = [str(v) for v in x.values() if isinstance(v, (str, int, float)) and not str(v).startswith("data:")]
                    d.blocks.append(" | ".join(flat))
                    for v in x.values():
                        walk(v)
                elif isinstance(x, list):
                    for v in x:
                        walk(v) if isinstance(v, (dict, list)) else d.blocks.append(str(v))
            walk(json.loads(model[1]))
        except ValueError:
            pass
    plain = re.sub(r"<(script|style)\b.*?</\1>", " ", raw, flags=re.S)
    d.blocks += [html.unescape(t).strip() for t in re.split(r"<[^>]+>", plain) if t.strip()]


def read(path, client):
    d = Doc(path)
    kind = path.suffix.lower()
    try:
        if kind == ".docx":
            read_word(d)
        elif kind in (".xlsx", ".xlsm"):
            read_excel(d, client)
        elif kind == ".pdf":
            if not shutil.which("pdftotext"):
                d.add("CHECK", "not read, because pdftotext is not installed")
            else:
                d.blocks = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True).stdout.splitlines()
                if not "".join(d.blocks).strip():
                    d.add("CHECK", "no text could be read. It may be a scan: check it by eye")
        else:
            read_page(d)
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as e:
        d.add("STOP", f"the file cannot be opened: {e}")
    return d


def around(text, m, wide=45):
    return re.sub(r"\s+", " ", text[max(0, m.start() - wide):m.end() + wide]).strip()


def look(d, client, others, expected):
    """What one document shows by itself."""
    text = d.text
    for m in re.finditer(LEFTOVER, text, re.I):
        d.add("STOP", f"leftover text '{m[0]}': \u2026{around(text, m)}\u2026")
    # A quantity that is marked Confirm first is open on purpose
    text_open = "\n".join(b for b in d.blocks if not ("Confirm first" in b and re.search(r"\bTBD\b", b)))
    for m in list(re.finditer(PLACEHOLDER, text_open))[:5]:
        d.add("CHECK", f"open placeholder '{m[0]}': \u2026{around(text_open, m)}\u2026")
    for m in list(re.finditer(DOUBLED, text, re.I))[:5]:
        d.add("CHECK", f"doubled word: \u2026{around(text, m, 25)}\u2026")
    for m in re.finditer(SECRET, text, re.I):
        d.add("STOP", f"a {m[1].lower()} is written in the text. Remove it")
    for m in list(re.finditer(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b", text))[:3]:
        d.add("CHECK", f"network address {m[0]}")
    if d.path.suffix.lower() == ".docx":
        for e in ERRORS:
            if e in text:
                d.add("STOP", f"{e} was pasted from a spreadsheet")
    if client:
        for m in list(re.finditer(COST, text, re.I))[:3]:
            d.add("STOP", f"'{m[0]}' in a file for the client: \u2026{around(text, m)}\u2026")
        if re.search(r"internal|for our team", d.name, re.I):
            d.add("STOP", "the file name says that it is internal")
    for o in others:
        m = re.search(rf"\b{re.escape(o)}\b", f"{d.name}\n{text}", re.I)
        if m:
            d.add("STOP", f"names '{o}', which does not belong to this project: \u2026{around(chr(10).join((d.name, text)), m)}\u2026")
    if text.strip():
        for e in expected:
            if e.lower() not in text.lower():
                d.add("CHECK", f"does not mention '{e}'")


def editions(entries):
    """{(number, part): (year, text)} of the listed current standards, such as ('16444', '1'): (2015, 'IS 16444 (Part 1):2015')."""
    out = {}
    for e in entries:
        m = re.match(r"((?:IS|SP)[/A-Z]*) (\d+(?:-\d+)*)", e["number"])
        if not m or e["status"] != "current":
            continue
        for first, last, year in re.findall(r"(?:\(Parts? (\d+)(?: (?:to|and) (\d+))?\))?:(\d{4})", e["number"]):
            for part in range(int(first), int(last or first) + 1) if first else [""]:
                out[m[2], str(part)] = int(year), f"{m[1]} {m[2]}{f' (Part {part})' if part else ''}:{year}"
    return out


def standards(d, listed):
    """Claims of compliance, and editions that the list of Indian standards shows as replaced or withdrawn."""
    now = editions(listed)
    old = [(re.sub(r"\\? ", r"\\s*", re.escape(n)).replace(":", r"\s*[:\u2013-]\s*"), n, e) for e in listed for n in e["replaces"] + ([e["number"]] if e["status"] == "superseded" else [])]
    for b in d.blocks:
        for part in re.split(r"(?<=[.;!?])\s+|\s\|\s", b):
            m = re.search(CLAIM, part, re.I)
            if m and re.search(RULE, part) and not re.search(NO_CLAIM, part, re.I):
                d.add("CHECK", f"claim of compliance, which needs recorded evidence: \u2026{around(part, m)}\u2026")
        if re.search(r"\b(replac|supersed|withdr|successor|older|previous|earlier)", b, re.I):
            continue  # the text itself says that it is an old edition
        told = set()
        for pattern, name, e in old:
            if re.search(rf"\b{pattern}(?!\d)", b):
                told.add(re.sub(r"\D+", "", name))
                d.add("CHECK", f"names {name}, " + ("which is withdrawn" if e["status"] == "superseded" else f"which {e['number']} replaced") + f" (list checked {e['checked_on']})")
        for number, part, year in re.findall(CITED, b):
            have = now.get((number, part))
            if have and int(year) < have[0] and number + part + year not in told:
                d.add("CHECK", f"names the {year} edition of a standard. The list has {have[1]}")


def facts(d):
    """{(tag, fact): values} from paragraphs and table rows that describe exactly one tag."""
    out = {}
    for b in d.blocks:
        tags = {t for t in re.findall(TAG, b) if not re.match(r"(DN|PN|IP|RS|R|ISO|IEC|IS|EN|CAT|PM|CO)-?\d", t)}
        if len(tags) != 1:
            continue
        for name, pattern, show in FACTS:
            found = {f"{float(v):g}" for v in re.findall(pattern, b)}
            if len(found) == 1:  # two values in one line are usually a range, or a meter and its breaker
                out.setdefault((*tags, name, show), set()).update(found)
    return out


def totals(d):
    out = {}
    for b in d.blocks:
        for pattern, n, thing in ((rf"\btotal (?:of |number of )?(\d[\d,]*) {THINGS}\b", 1, 2), (rf"\b(\d[\d,]*) {THINGS} in total\b", 1, 2),
                                  (rf"\btotal (?:number of )?{THINGS}\s*(?:[:|=]|is|are)\s*(\d[\d,]*)\b", 2, 1), (rf"^\s*(\d[\d,]*) {THINGS}:", 1, 2)):
            for m in re.finditer(pattern, b, re.I):
                word = m[thing].lower()
                out.setdefault({"signals": "points"}.get(word, word if word.endswith("s") else word + "s"), set()).add(int(m[n].replace(",", "")))
    return out


def compare(docs, same=None):
    """Facts that differ between two documents. `same` holds totals that both count, such as with and without options."""
    out = []
    for collect, label in ((facts, None), (totals, "total")):
        seen = {}
        for d in docs:
            for key, values in collect(d).items():
                seen.setdefault(key, []).append((d.name, values))
        for key, rows in sorted(seen.items(), key=str):
            if label and set().union(*(v for _, v in rows)) <= (same or {}).get(key, set()):
                continue
            if len(rows) > 1 and not set.intersection(*(v for _, v in rows)):
                show = key[2] if label is None else "{}"
                said = "; ".join(f"{n}: {', '.join(show.format(x) for x in sorted(v, key=float))}" for n, v in rows)
                out.append(("CHECK", f"{key[0]}, {key[1]}: {said}" if label is None else f"total {key}: {said}"))
            elif label and len(rows) == 1 and len(rows[0][1]) > 1:
                out.append(("CHECK", f"{rows[0][0]} gives different totals for {key}: {', '.join(map(str, sorted(rows[0][1])))}"))
    seen = {}
    for d in docs:
        found = re.findall(REVISION, "\n".join([d.name, *d.blocks[:12], *d.blocks[-12:]]), re.I)
        if found:
            seen.setdefault(min(int(x) for x in found) if len(set(found)) == 1 else tuple(sorted({int(x) for x in found})), []).append(d.name)
    if len(seen) > 1:
        out.append(("CHECK", "revisions differ: " + "; ".join(f"{', '.join(n)}: {k if isinstance(k, int) else ' and '.join(map(str, k))}" for k, n in seen.items())))
    return out


def against_survey(docs, path):
    try:
        s = json.loads(pathlib.Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        sys.exit(f"Cannot read {path}: {e}")
    out, pr = [], s.get("project") or {}
    known = {str(r.get("tag")) for k in ("assets", "panels", "devices", "points", "network_nodes") for r in s.get(k) or []}
    shapes = {re.sub(r"\d+", "0", t) for t in known}
    counts = {"assets": len(s.get("assets") or []), "devices": len(s.get("devices") or []), "points": len(s.get("points") or []), "findings": len(s.get("findings") or [])}
    options = {str(r.get("tag")) for r in s.get("devices") or [] if r.get("scope") in ("optional", "conditional")}
    same = {k: {v} for k, v in counts.items()}
    same["devices"].add(counts["devices"] - len(options))
    same["points"].add(sum(1 for p in s.get("points") or [] if str(p.get("device")) not in options))
    for d in docs:
        strange = sorted({t for t in re.findall(TAG, d.text) if t not in known and re.sub(r"\d+", "0", t) in shapes and not any(k.startswith(t) or t.startswith(k) for k in known)})
        if strange:
            out.append(("CHECK", f"{d.name}: tags that are not in the survey: {', '.join(strange[:12])}"))
        for thing, values in totals(d).items():
            if thing in counts and not same[thing] & values:
                out.append(("CHECK", f"{d.name}: {', '.join(map(str, sorted(values)))} {thing}, but the survey has {counts[thing]}"))
    return out, [str(pr[k]) for k in ("site",) if pr.get(k)], same


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--client", action="store_true", help="the files go to a client: hidden sheets, notes and cost words stop them")
    ap.add_argument("--survey", help="survey.json that the documents were made from")
    ap.add_argument("--expect", action="append", default=[], help="a name that every document must hold; repeat for more")
    ap.add_argument("--not", dest="others", action="append", default=[], help="a name that must not appear, such as another client; repeat for more")
    ap.add_argument("--report", help="also write the result as a .md file")
    a = ap.parse_args()
    files = []
    for p in map(pathlib.Path, a.paths):
        if not p.exists():
            sys.exit(f"{p} does not exist")
        files += sorted(f for f in p.rglob("*") if f.suffix.lower() in KINDS and not f.name.startswith(("~$", "."))) if p.is_dir() else [p]
    if not files:
        sys.exit("No .docx, .xlsx, .html or .pdf files found")
    unread = [f.name for f in files if f.suffix.lower() not in KINDS]
    docs = [read(f, a.client) for f in files if f.suffix.lower() in KINDS]
    across, expected, same = [], list(a.expect), None
    if a.survey:
        across, names, same = against_survey(docs, a.survey)
        expected += names
    try:
        listed = json.loads(STANDARDS.read_text(encoding="utf-8"))["entries"]
    except (OSError, ValueError, KeyError):
        listed = []
    for d in docs:
        look(d, a.client, a.others, expected)
        standards(d, listed)
    across += compare(docs, same)
    order = ("STOP", "CHECK", "NOTE")
    lines, count = [], dict.fromkeys(order, 0)
    for name, issues in [(d.name, d.issues) for d in docs] + [("Between the documents", across)]:
        shown, kinds = [], {}
        for level, what in sorted(issues, key=lambda i: order.index(i[0])):
            count[level] += 1
            k = (level, re.split(r"[':#\d]", what)[0])
            kinds[k] = kinds.get(k, 0) + 1
            if kinds[k] <= 12:
                shown.append(f"- {level}: {what}")
        shown += [f"- {level}: {n - 12} more of the kind '{what.strip()}'" for (level, what), n in kinds.items() if n > 12]
        if shown:
            lines += [f"## {name}", *shown, ""]
    clean = [d.name for d in docs if not d.issues]
    if clean:
        lines += ["Nothing found in: " + ", ".join(clean), ""]
    if unread:
        lines += ["Not checked: " + ", ".join(unread), ""]
    verdict = ("Do not send yet." if count["STOP"] else "Look at the CHECK lines, then it can go out." if count["CHECK"] else "No problem found by this check.")
    lines.insert(0, f"{verdict} {len(docs)} files: {count['STOP']} to fix, {count['CHECK']} to check, {count['NOTE']} notes.\n")
    print("\n".join(lines))
    if a.report:
        pathlib.Path(a.report).write_text("# Final check\n\n" + "\n".join(lines) + "\n", encoding="utf-8")
    sys.exit(1 if count["STOP"] else 0)


if __name__ == "__main__":
    main()
