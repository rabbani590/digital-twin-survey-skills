#!/usr/bin/env python3
"""Open survey documents and lay out their content for reading: text, tables, drawing objects and page pictures.

Usage: python3 read_documents.py FILE_OR_FOLDER [...] work/ [--units mm] [--pictures all] [--max-pages 60]

Writes work/documents.json (what was read, place by place), work/text/, work/tables/*.csv and work/pages/*.png, and prints what could not be read.
--units gives the unit of a CAD drawing that does not state one: mm, cm, m, inch or ft.
"""
import argparse
import csv
import datetime
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

PICTURES = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp", ".heic", ".heif")
OLD_OFFICE = {".doc": "docx", ".xls": "xlsx", ".rtf": "docx", ".odt": "docx", ".ods": "xlsx"}
CLOSED = {".dwf": "DWF", ".dwfx": "DWFx", ".dgn": "MicroStation DGN", ".rvt": "Revit", ".rfa": "Revit family", ".ifc": "IFC model", ".skp": "SketchUp", ".vsd": "Visio", ".vsdx": "Visio",
          ".step": "STEP", ".stp": "STEP", ".iges": "IGES", ".igs": "IGES", ".sldprt": "SolidWorks", ".sldasm": "SolidWorks", ".ipt": "Inventor", ".nwd": "Navisworks", ".nwc": "Navisworks", ".edb": "ETABS"}
DWG_YEAR = {"AC1009": "R12", "AC1012": "R13", "AC1014": "R14", "AC1015": "2000", "AC1018": "2004", "AC1021": "2007", "AC1024": "2010", "AC1027": "2013", "AC1032": "2018"}
METRES = {"mm": 0.001, "cm": 0.01, "m": 1, "inch": 0.0254, "ft": 0.3048}
INSUNITS = {1: "inch", 2: "ft", 4: "mm", 5: "cm", 6: "m"}
MAX_ROWS = 5000       # of one sheet
MAX_ENTITIES = 200000  # of one drawing
A3 = 842 * 1191 * 1.05


class Unreadable(Exception):
    """The reason, in words for the user."""


def clean(v):
    if v is None:
        return ""
    if isinstance(v, datetime.datetime) and not (v.hour or v.minute or v.second):
        v = v.date()
    if isinstance(v, float) and v == int(v) and abs(v) < 1e15:
        v = int(v)
    return re.sub(r"\s+", " ", str(v)).strip()


class Doc:
    """What one file gave. A place is where a person finds the value again, such as 'page 3' or 'Pumps row 4'."""

    def __init__(self, path, key, work, opt):
        self.path, self.key, self.work, self.opt = path, key, work, opt
        self.places, self.tables, self.pictures, self.notes, self.info = {}, [], [], [], {}

    def table(self, name, head, rows, places):
        """Save a table as CSV with the place of each row in the first column."""
        if not rows:
            return
        file = self.work / "tables" / f"{self.key}-{re.sub(r'[^A-Za-z0-9]+', '-', name).strip('-').lower()[:40] or 'table'}.csv"
        n, stem = 2, file.stem
        while file.exists():
            file, n = file.with_name(f"{stem}-{n}.csv"), n + 1
        names = []
        for i, h in enumerate(head):  # a heading that is missing or used twice still needs its own name
            h = clean(h) or f"column {i + 1}"
            names.append(h if h not in names and h != "place" else f"{h} ({i + 1})")
        with open(file, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["place", *names])
            w.writerows([p, *map(clean, r)] for p, r in zip(places, rows))
        self.tables.append({"file": f"tables/{file.name}", "name": name, "rows": len(rows), "columns": names})

    def grid(self, name, rows, places):
        """A table whose heading row is not known: the row with most filled text cells among the first ones."""
        rows = [[clean(c) for c in r] for r in rows]
        if not rows:
            return
        for r, p in zip(rows, places):
            if any(r):
                self.places[p] = " | ".join(c for c in r if c)
        words = [sum(bool(c) and not re.fullmatch(r"[\d.,%/ -]+", c) for c in r) for r in rows[:15]]
        at = words.index(max(words))
        width = max(len(r) for r in rows)
        keep = [i for i in range(at + 1, len(rows)) if any(rows[i])]
        if max(words) > 1 and keep:
            self.table(name, rows[at] + [""] * (width - len(rows[at])), [rows[i] + [""] * (width - len(rows[i])) for i in keep], [places[i] for i in keep])

    def picture(self, image, name):
        file = self.work / "pages" / f"{self.key}-{name}.png"
        image.save(file)
        self.pictures.append(f"pages/{file.name}")


def read_pdf(d):
    try:
        import pypdfium2
    except ImportError:
        raise Unreadable("PDF needs the pypdfium2 package: pip install pypdfium2 pdfplumber")
    try:
        pdf = pypdfium2.PdfDocument(str(d.path))
    except pypdfium2.PdfiumError as e:
        raise Unreadable("it is locked with a password. Ask for an open copy" if "password" in str(e).lower() else f"the PDF is damaged ({e})")
    try:
        import pdfplumber
        tables = pdfplumber.open(d.path)
    except ImportError:
        tables = None
        d.notes.append("tables were read as plain text only, because pdfplumber is not installed")
    n = len(pdf)
    if n > d.opt.max_pages:
        d.notes.append(f"only the first {d.opt.max_pages} of {n} pages were read. Use --max-pages {n}")
    cad = bool(re.search(r"autocad|dwg|cad", pdf.get_metadata_dict().get("Creator") or "", re.I))
    look = []
    for i in range(min(n, d.opt.max_pages)):
        page, place = pdf[i], f"page {i + 1}"
        text = page.get_textpage().get_text_bounded().replace("\r", "")
        w, h = page.get_size()
        images = sum(1 for o in page.get_objects(filter=[3], max_depth=2))
        large, empty = w * h > A3, len(re.sub(r"\s", "", text)) < 30
        if text.strip():
            d.places[place] = text
        curves = 0
        if tables and not large and not empty:
            plain = tables.pages[i]
            curves = len(plain.curves) + len(plain.lines)
            if curves < 3000:  # a drawing has thousands of lines, and none of them are table borders
                for t, found in enumerate(plain.extract_tables(), 1):
                    where = f"{place} table {t}" if t > 1 else f"{place} table"
                    d.grid(where, found, [f"{where} row {r}" for r in range(1, len(found) + 1)])
            plain.close()
        drawing = large or cad or curves >= 3000
        if empty or drawing or images or d.opt.pictures == "all":
            look.append(f"{i + 1} ({'no text, only a picture' if empty else 'drawing' if drawing else 'has pictures'})")
            longest = 2200 if drawing or empty else 1600
            d.picture(page.render(scale=longest / max(w, h)).to_pil(), f"p{i + 1:03}")
    if look:
        d.notes.append("look at the picture of page " + ", ".join(look))
    if cad:
        d.info["cad_print"] = True
        d.notes.append("printed from a CAD program: lettering drawn as lines is missing from the text, and symbols are not counted. Ask for the DXF")


def read_xlsx(d, path=None):
    try:
        import openpyxl
    except ImportError:
        raise Unreadable("Excel needs the openpyxl package: pip install openpyxl")
    path = path or d.path
    try:
        values, formulas = openpyxl.load_workbook(path, data_only=True), openpyxl.load_workbook(path, read_only=True)
    except Exception as e:  # openpyxl raises many kinds for a locked or damaged file
        raise Unreadable(f"the workbook is locked or damaged ({type(e).__name__})")
    for ws in values.worksheets:
        if ws.sheet_state != "visible":
            d.notes.append(f"sheet '{ws.title}' is hidden. It was read, but ask whether it is still valid")
        if ws.max_row > MAX_ROWS:
            d.notes.append(f"sheet '{ws.title}': only the first {MAX_ROWS} of {ws.max_row} rows were read")
        rows = [list(r) for r in ws.iter_rows(max_row=min(ws.max_row, MAX_ROWS), values_only=True)]
        for m in ws.merged_cells.ranges:  # a merged area name counts for each of its rows
            top = rows[m.min_row - 1][m.min_col - 1] if m.min_row <= len(rows) else None
            if m.min_col == m.max_col and top is not None:
                for r in range(m.min_row, min(m.max_row, len(rows))):
                    rows[r][m.min_col - 1] = top
        d.grid(ws.title, rows, [f"{ws.title} row {i}" for i in range(1, len(rows) + 1)])
        bad = [f"{c.coordinate} {c.value}" for r in ws.iter_rows(max_row=MAX_ROWS) for c in r if isinstance(c.value, str) and re.fullmatch(r"#(REF!|DIV/0!|VALUE!|N/A|NAME\?|NUM!|NULL!)", c.value)]
        if bad:
            d.notes.append(f"sheet '{ws.title}' has error cells: {', '.join(bad[:5])}{' and more' if len(bad) > 5 else ''}")
        empty = sum(1 for rf, rv in zip(formulas[ws.title].iter_rows(max_row=MAX_ROWS, values_only=True), rows) for f, v in zip(rf, rv) if isinstance(f, str) and f.startswith("=") and v is None)
        if empty:
            d.notes.append(f"sheet '{ws.title}': {empty} formula(s) have no stored result. Open and save the file in Excel, then read it again")
        if getattr(ws, "_images", None):
            d.notes.append(f"sheet '{ws.title}' holds {len(ws._images)} picture(s), which were not read")


def read_csv(d):
    raw = d.path.read_bytes()
    for code in ("utf-8-sig", "cp1252"):
        try:
            text = raw.decode(code)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("latin-1")
    if d.path.suffix.lower() == ".txt" or d.path.suffix.lower() == ".md":
        for i, line in enumerate(text.splitlines(), 1):
            if line.strip():
                d.places[f"line {i}"] = line.strip()
        return
    try:
        dialect = csv.Sniffer().sniff(text[:5000], ",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(text.splitlines(), dialect))[:MAX_ROWS]
    d.grid("rows", rows, [f"row {i}" for i in range(1, len(rows) + 1)])


def read_docx(d, path=None):
    try:
        import docx
        from docx.table import Table
        from docx.text.paragraph import Paragraph
    except ImportError:
        raise Unreadable("Word needs the python-docx package: pip install python-docx")
    try:
        doc = docx.Document(str(path or d.path))
    except Exception as e:
        raise Unreadable(f"the Word file is locked or damaged ({type(e).__name__})")
    p = t = 0
    for part in doc.element.body.iterchildren():
        if part.tag.endswith("}p"):
            p += 1
            text = Paragraph(part, doc).text.strip()
            if text:
                d.places[f"paragraph {p}"] = text
        elif part.tag.endswith("}tbl"):
            t += 1
            rows = []
            for r in Table(part, doc).rows:
                cells = []
                for c in r.cells:  # a merged cell comes back once for each column
                    cells.append("" if cells and c._tc is last else c.text)
                    last = c._tc
                rows.append(cells)
            d.grid(f"table {t}", rows, [f"table {t} row {i}" for i in range(1, len(rows) + 1)])
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    boxes = []
    for box in doc.element.body.iter(W + "txbxContent"):  # flow charts are often drawn with text boxes
        text = clean(" ".join("".join(t.text or "" for t in line.iter(W + "t")) for line in box.iter(W + "p")))
        if text and (not boxes or boxes[-1] != text):  # Word keeps each box twice, for old versions
            boxes.append(text)
    d.places.update({f"text box {i}": text for i, text in enumerate(boxes, 1)})
    if boxes:
        d.notes.append(f"{len(boxes)} text box(es) were read, but not the lines and arrows between them. Look at the original for the flow")
    images = [r for r in doc.part.rels.values() if "image" in r.reltype and not r.is_external]
    if images:
        folder = d.work / "pages" / f"{d.key}-photos"
        folder.mkdir(exist_ok=True)
        for i, r in enumerate(images, 1):
            (folder / f"{i:03}{pathlib.PurePosixPath(str(r.target_part.partname)).suffix}").write_bytes(r.target_part.blob)
        d.notes.append(f"{len(images)} picture(s) saved in pages/{folder.name}. Use the photo-reader skill for equipment photos")


def plain_text(e):
    try:
        return clean(e.plain_text() if e.dxftype() in ("TEXT", "MTEXT", "ATTRIB", "ATTDEF") else "")
    except Exception:
        return ""


def read_dxf(d, path=None):
    try:
        import ezdxf
        from ezdxf import recover
    except ImportError:
        raise Unreadable("DXF needs the ezdxf package: pip install ezdxf")
    try:
        doc, audit = recover.readfile(str(path or d.path))
    except (OSError, ezdxf.DXFError) as e:
        raise Unreadable(f"this is not a valid DXF file ({e})")
    if audit.has_errors:
        d.notes.append(f"the drawing has {len(audit.errors)} damaged object(s), which may be missing")
    said = INSUNITS.get(doc.header.get("$INSUNITS", 0))
    unit = d.opt.units or said
    k = METRES.get(unit)
    if d.opt.units and said and said != d.opt.units:
        d.notes.append(f"the drawing says its unit is {said}, but {d.opt.units} was used as asked")
    if not k:
        d.notes.append("the drawing does not state its unit, so no length was converted. Compare a known dimension, then run again with --units")
    d.info.update(unit=unit or "not stated", cad_version=doc.dxfversion)
    where = lambda v: round(v * k, 3) if k else round(v, 3)
    u = "m" if k else "drawing units"
    texts, blocks, shapes, dims, layers, seen = [], [], [], [], {}, 0
    xrefs = [b.name for b in doc.blocks if b.block is not None and b.block.dxf.get("flags", 0) & 12]
    if xrefs:
        d.notes.append(f"parts of the drawing are in other files, which are not here: {', '.join(xrefs[:5])}")

    def take(e, layout, depth=0):
        nonlocal seen
        seen += 1
        if seen > MAX_ENTITIES:
            return
        kind, layer = e.dxftype(), e.dxf.get("layer", "0")
        if not depth:
            layers.setdefault(layer, {}).setdefault(kind, 0)
            layers[layer][kind] += 1
        if kind in ("TEXT", "MTEXT", "ATTRIB"):
            text, at = plain_text(e), e.dxf.get("insert")
            if text and at is not None:
                texts.append([text, layer, where(at.x), where(at.y), layout, depth > 0])
        elif kind == "INSERT":
            values = {a.dxf.tag: plain_text(a) or clean(a.dxf.get("text")) for a in e.attribs}
            name = e.dxf.name
            if name in xrefs:
                return
            count = max(1, e.dxf.get("row_count", 1)) * max(1, e.dxf.get("column_count", 1))
            if not name.startswith("*"):
                blocks.append([name, layer, where(e.dxf.insert.x), where(e.dxf.insert.y), values, layout, count])
            if depth < 3:
                try:
                    for inner in e.virtual_entities():
                        if inner.dxftype() in ("TEXT", "MTEXT", "INSERT"):
                            take(inner, layout, depth + 1)
                except Exception:
                    d.notes.append(f"block '{name}' could not be opened")
            for a in e.attribs:
                take(a, layout, depth + 1)
        elif kind in ("LWPOLYLINE", "POLYLINE") and layout == "model space" and not depth:
            pts = [(p[0], p[1]) for p in e.get_points("xy")] if kind == "LWPOLYLINE" else [(v.dxf.location.x, v.dxf.location.y) for v in e.vertices] if e.is_2d_polyline else []
            if len(pts) > 1 and pts[0] == pts[-1]:
                pts, closed = pts[:-1], True
            else:
                closed = e.closed if kind == "LWPOLYLINE" else e.is_closed
            if closed and 3 <= len(pts) <= 60:
                shapes.append((layer, pts, e.has_arc))
        elif kind == "DIMENSION":
            try:
                v = e.get_measurement()
            except Exception:
                return
            if isinstance(v, (int, float)):
                typed = clean(e.dxf.get("text"))
                dims.append([where(v), typed if typed not in ("", "<>") else "", layer, layout])

    for layout in doc.layouts:
        name = "model space" if layout.name == "Model" else f"sheet {layout.name}"
        for e in layout:
            take(e, name)
    if seen > MAX_ENTITIES:
        d.notes.append(f"only the first {MAX_ENTITIES} objects were read")
    for place in dict.fromkeys(t[4] for t in texts):
        d.places[place] = "\n".join(t[0] for t in texts if t[4] == place)
    d.table("cad text", ["text", "layer", f"x ({u})", f"y ({u})"], [t[:4] for t in texts], [t[4] for t in texts])
    rooms = find_rooms(d, shapes, [t for t in texts if t[4] == "model space"], blocks, where, k, u)
    names = list(dict.fromkeys(n for b in blocks for n in b[4]))
    places = [f"block {i}" for i in range(1, len(blocks) + 1)]
    rows = [[b[0], b[1], b[2], b[3], b[6], b[5], rooms.get(i, ""), *(b[4].get(n, "") for n in names)] for i, b in enumerate(blocks)]
    for p, r in zip(places, rows):
        d.places[p] = " | ".join(clean(c) for c in r if c not in ("", None))
    d.table("cad blocks", ["block", "layer", f"x ({u})", f"y ({u})", "copies", "on", "inside room", *names], rows, places)
    totals = {}
    for b in blocks:
        totals[b[0]] = totals.get(b[0], 0) + b[6]
    d.table("cad block count", ["block", "count"], sorted(totals.items(), key=lambda t: -t[1]), ["whole drawing"] * len(totals))
    d.table("cad dimensions", [f"measured ({u})", "typed over it", "layer"], [m[:3] for m in dims], [m[3] for m in dims])
    typed = 0
    for m in dims:
        n = re.fullmatch(r"\d+(?:\.\d+)?", m[1].replace(",", ""))
        if n and k and not any(abs(float(n[0]) * f - m[0]) <= 0.02 * max(m[0], 0.01) for f in METRES.values()):
            typed += 1
    if typed:
        d.notes.append(f"{typed} dimension(s) have a typed number that differs from the drawn length. See 'typed over it' in the dimension table")
    d.table("cad layers", ["layer", "objects"], [[n, ", ".join(f"{c} {t}" for t, c in sorted(v.items()))] for n, v in sorted(layers.items())], ["whole drawing"] * len(layers))
    draw(d, doc)


def inside(x, y, pts):
    hit = False
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def find_rooms(d, shapes, texts, blocks, where, k, u):
    """Closed outlines that hold text, as a table. They are candidates: an outline can also be a machine or a title box. Returns {block number: room text}."""
    found = []
    for layer, pts, arcs in shapes:
        pts = [(where(x), where(y)) for x, y in pts]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        area = abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]))) / 2
        if k and not 1 <= area <= 50000:
            continue
        found.append((area, layer, pts, arcs, max(xs) - min(xs), max(ys) - min(ys), min(xs), min(ys)))
    found.sort(key=lambda f: f[0])
    used, held, rows, spots = set(), {}, [], [(i, b) for i, b in enumerate(blocks) if b[5] == "model space"]
    for area, layer, pts, arcs, wide, deep, x, y in found:
        words = [i for i, t in enumerate(texts) if i not in used and inside(t[2], t[3], pts)]
        used.update(words)  # the smallest outline around a text owns it
        own = [texts[i][0] for i in words if not texts[i][5]] or [texts[i][0] for i in words]  # a room label may itself be a block
        if own:
            name = " / ".join(own)[:200]
            within = [(i, b) for i, b in spots if i not in held and inside(b[2], b[3], pts)]
            held.update({i: name for i, _ in within})
            rows.append([name, layer, round(x, 3), round(y, 3), round(wide, 3), round(deep, 3), round(area, 2),
                         "" if area > 0.98 * wide * deep else json.dumps([[round(a, 3), round(b, 3)] for a, b in pts]),
                         ", ".join(next((v for v in b[4].values() if v), b[0]) for _, b in within)[:300], "curved side drawn straight" if arcs else ""])
    places = [f"room {i}" for i in range(1, len(rows) + 1)]
    for p, r in zip(places, rows):
        d.places[p] = " | ".join(clean(c) for c in r if c != "")
    d.table("cad rooms", ["text inside", "layer", f"x ({u})", f"y ({u})", f"length ({u})", f"width ({u})", "area" + (" (m²)" if k else ""), "polygon", "blocks inside", "note"], rows, places)
    return held


def draw(d, doc):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from ezdxf.addons.drawing import Frontend, RenderContext
        from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration
        from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
    except ImportError:
        d.notes.append("no picture of the drawing was made, because matplotlib is not installed")
        return
    try:
        fig = plt.figure(figsize=(16, 11), dpi=140)
        ax = fig.add_axes((0, 0, 1, 1))
        Frontend(RenderContext(doc), MatplotlibBackend(ax), config=Configuration(background_policy=BackgroundPolicy.WHITE, color_policy=ColorPolicy.BLACK)).draw_layout(doc.modelspace())
        file = d.work / "pages" / f"{d.key}-model.png"
        fig.savefig(file)
        plt.close(fig)
        d.pictures.append(f"pages/{file.name}")
    except Exception as e:
        d.notes.append(f"no picture of the drawing was made ({type(e).__name__})")


def read_dwg(d):
    with open(d.path, "rb") as f:
        code = f.read(6).decode("ascii", "replace")
    if not code.startswith("AC"):
        raise Unreadable("this is not a DWG file")
    year = f"AutoCAD {DWG_YEAR.get(code, code)} format"
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        oda, libre = shutil.which("ODAFileConverter"), shutil.which("dwg2dxf")
        out = tmp / "out" / f"{d.path.stem}.dxf"
        out.parent.mkdir()
        try:
            if libre:
                subprocess.run([libre, "-y", "-o", str(out), str(d.path)], capture_output=True, timeout=300)
            elif oda:
                (tmp / "in").mkdir()
                shutil.copyfile(d.path, tmp / "in" / d.path.name)
                subprocess.run([oda, str(tmp / "in"), str(out.parent), "ACAD2018", "DXF", "0", "1"], capture_output=True, timeout=300)
        except (OSError, subprocess.SubprocessError):
            pass
        if not out.exists() or not out.stat().st_size:
            raise Unreadable(f"DWG ({year}) can't be opened here. In AutoCAD use Save As, AutoCAD DXF, or convert it with the free ODA File Converter, and send the DXF. A PDF print also works, with less detail")
        d.notes.append(f"converted from DWG ({year}) before reading. Compare a few items with the original")
        read_dxf(d, out)


def read_picture(d):
    try:
        from PIL import Image, ImageOps
    except ImportError:
        raise Unreadable("pictures need the pillow package: pip install pillow")
    if d.path.suffix.lower() in (".heic", ".heif"):
        try:
            import pillow_heif
            pillow_heif.register_heif_opener()
        except ImportError:
            raise Unreadable("HEIC needs the pillow-heif package. Or export the photo as JPG")
    try:
        with Image.open(d.path) as im:
            for i in range(getattr(im, "n_frames", 1)):
                im.seek(i)
                page = ImageOps.exif_transpose(im).convert("RGB")
                page.thumbnail((2400, 2400))
                page.info.clear()  # no position data in the copy
                d.picture(page, f"p{i + 1:03}")
    except Exception as e:
        raise Unreadable(f"the picture is damaged ({type(e).__name__})")
    d.notes.append("a picture has no text to extract. Read it by eye, and use method 'handwritten' or 'drawing'")


def read_old(d):
    office = shutil.which("soffice") or shutil.which("libreoffice")
    want = OLD_OFFICE[d.path.suffix.lower()]
    if not office:
        raise Unreadable(f"the old format needs LibreOffice. Save it as {want} and send it again")
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([office, f"-env:UserInstallation={pathlib.Path(tmp, 'profile').as_uri()}", "--headless", "--convert-to", want, "--outdir", tmp, str(d.path)], capture_output=True, timeout=180)
        made = pathlib.Path(tmp, f"{d.path.stem}.{want}")
        if not made.exists():
            raise Unreadable(f"it could not be converted. Save it as {want} and send it again")
        (read_docx if want == "docx" else read_xlsx)(d, made)
    d.notes.append(f"converted from {d.path.suffix} before reading")


READERS = {".pdf": read_pdf, ".xlsx": read_xlsx, ".xlsm": read_xlsx, ".csv": read_csv, ".tsv": read_csv, ".txt": read_csv, ".md": read_csv, ".docx": read_docx, ".dxf": read_dxf, ".dwg": read_dwg,
           **{s: read_picture for s in PICTURES}, **{s: read_old for s in OLD_OFFICE}}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("sources", nargs="+")
    ap.add_argument("work", help="folder for the results")
    ap.add_argument("--units", choices=METRES)
    ap.add_argument("--pictures", choices=("needed", "all"), default="needed", help="page pictures: only where text is not enough, or all")
    ap.add_argument("--max-pages", type=int, default=60)
    opt = ap.parse_args()
    work = pathlib.Path(opt.work).resolve()
    if work.exists() and any(work.iterdir()) and not (work / "documents.json").exists():
        ap.error(f"{work} holds other files. Name a new folder")
    files = []
    for s in map(pathlib.Path, opt.sources):
        if not s.exists():
            ap.error(f"{s} does not exist")
        files += sorted(f for f in s.rglob("*") if f.is_file() and not f.name.startswith((".", "~$")) and work not in f.resolve().parents) if s.is_dir() else [s]
    for part in ("text", "tables", "pages"):
        shutil.rmtree(work / part, ignore_errors=True)
        (work / part).mkdir(parents=True)
    out = []
    for n, path in enumerate(files, 1):
        d, problem = Doc(path, f"{n:02}", work, opt), None
        kind = path.suffix.lower()
        try:
            if kind in CLOSED:
                raise Unreadable(f"{CLOSED[kind]} files can't be read here. Export a DXF or a PDF")
            if kind not in READERS:
                raise Unreadable(f"files of type '{kind or 'none'}' can't be read here")
            READERS[kind](d)
        except Unreadable as e:
            problem = str(e)
        except Exception as e:  # one bad file must not stop the others
            problem = f"it could not be read ({type(e).__name__}: {e})"
        row = {"key": d.key, "file": path.name, "path": os.path.relpath(path.resolve(), work), "read": problem is None, "problem": problem, "notes": list(dict.fromkeys(d.notes)), "info": d.info, "tables": d.tables, "pictures": d.pictures, "places": d.places}
        out.append(row)
        if d.places:
            (work / "text" / f"{d.key}.txt").write_text("\n".join(f"[{p}] {t}" for p, t in d.places.items()), encoding="utf-8")
        size = sum(len(t) for t in d.places.values())
        print(f"{'READ   ' if row['read'] else 'NOT READ'} {d.key} {path.name}: " + (problem or f"{size} characters, {len(d.tables)} table(s), {len(d.pictures)} picture(s)"))
        for note in row["notes"]:
            print(f"   NOTE {note}")
    same = {}
    for r in out:
        same.setdefault(r["file"].lower(), []).append(r["key"])
    for name, keys in same.items():
        if len(keys) > 1:
            print(f"NOTE    {name} is there {len(keys)} times ({', '.join(keys)}). Use the key instead of the file name")
    (work / "documents.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {work / 'documents.json'}: {sum(r['read'] for r in out)} of {len(out)} file(s) read")


if __name__ == "__main__":
    main()
