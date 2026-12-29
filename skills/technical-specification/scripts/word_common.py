"""Word helpers for the technical specification, the implementation plan and the design documents."""
import sys

import house_style

EMPTY = "Not recorded"
BLANK = "\u200b"  # an empty cell on purpose


class Page:
    """An A4 document in the company look."""

    def __init__(self, look):
        try:
            from docx import Document
            from docx.shared import Cm, Pt
        except ImportError:
            sys.exit("python-docx is needed: pip install python-docx")
        self.Cm, self.Pt, self.look = Cm, Pt, look
        self.doc = Document()
        s = self.doc.sections[0]
        s.page_width, s.page_height = Cm(21), Cm(29.7)
        s.left_margin = s.right_margin = Cm(2)
        self.doc.styles["Normal"].font.name, self.doc.styles["Normal"].font.size = "Calibri", Pt(10.5)
        house_style.word(self.doc, look)

    def heading(self, text, level=1):
        return self.doc.add_heading(text, level)

    def para(self, text, lead=None, style=None):
        p = self.doc.add_paragraph(style=style)
        if lead:
            p.add_run(lead + " ").bold = True
        p.add_run(str(text))
        return p

    def bullets(self, items, style="List Bullet"):
        for t in items:
            self.para(t, style=style)

    def shade(self, cell, colour):
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        el = OxmlElement("w:shd")
        for k, v in (("val", "clear"), ("color", "auto"), ("fill", colour)):
            el.set(qn(f"w:{k}"), v)
        cell._tc.get_or_add_tcPr().append(el)

    def link(self, cell, url):
        """Make the text of a cell a web link."""
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        p = cell.paragraphs[0]
        el = OxmlElement("w:hyperlink")
        el.set(qn("r:id"), self.doc.part.relate_to(url, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True))
        for run in list(p.runs):
            run.font.underline = True
            el.append(run._r)
        p._p.append(el)

    def table(self, headers, rows, widths, size=9, bold_first=True, mark=None):
        """Widths in cm, 17 in all. 'mark' is a text that gets a yellow cell, because someone must still settle it."""
        from docx.oxml import OxmlElement
        t = self.doc.add_table(rows=1, cols=len(headers), style="Light Grid Accent 1")
        t.autofit = False
        rows = [list(headers), *rows]
        for _ in rows[1:]:
            t.add_row()
        cells = list(t._cells)  # read once: asking python-docx for each cell is slow on long tables
        t.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
        for col, w in zip(t.columns, widths):
            col.width = self.Cm(w)
        for i, values in enumerate(rows):
            t._tbl.tr_lst[i].get_or_add_trPr().append(OxmlElement("w:cantSplit"))
            for j, v in enumerate(values):
                c = cells[i * len(headers) + j]
                c.width = self.Cm(widths[j])
                c.text = EMPTY if v in (None, "") else str(v)
                if mark and i and c.text.startswith(mark):
                    self.shade(c, "FFF2CC")
                for p in c.paragraphs:
                    p.paragraph_format.space_after = self.Pt(2)
                    # Short tables stay whole. Long ones keep the header with two rows: LibreOffice can lose all later rows
                    # in the PDF when only one row fits under a repeated header at the end of a page.
                    p.paragraph_format.keep_with_next = i < len(rows) - 1 and (len(rows) <= 11 or i < 3)
                    for run in p.runs:
                        run.font.size = self.Pt(size)
                        run.bold = i == 0 or bold_first and j == 0
        self.doc.add_paragraph()
        return t

    def save(self, path):
        import pathlib
        pathlib.Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.doc.save(path)


def intro(page, project, title):
    """Title, example mark, and one line with the client and the dates."""
    page.doc.add_heading(title, 0)
    if project.get("example"):
        page.para("This site and all its figures are made up to show how the document looks.", lead="Example only.")
    said = [f"{name}: {project[key]}" for name, key in (("Client", "client"), ("Site", "site"), ("Survey date", "survey_date"), ("Revision", "revision")) if project.get(key)]
    if said:
        page.para("   |   ".join(said))
