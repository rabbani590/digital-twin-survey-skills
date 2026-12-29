"""Native Word charts for python-docx, with no extra packages. They stay sharp and can be restyled in Word."""
from xml.sax.saxutils import escape

from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import parse_xml
from docx.shared import Cm

C = "http://schemas.openxmlformats.org/drawingml/2006/chart"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
GREY, DARK = "D9D9D9", "404040"


def _text(size=900, bold=False):
    return (f'<c:txPr><a:bodyPr/><a:p><a:pPr><a:defRPr sz="{size}" b="{int(bold)}"><a:solidFill><a:srgbClr val="{DARK}"/></a:solidFill>'
            '<a:latin typeface="Calibri"/></a:defRPr></a:pPr><a:endParaRPr lang="en-US"/></a:p></c:txPr>')


def _title(text, size=1100):
    return (f'<c:title><c:tx><c:rich><a:bodyPr/><a:p><a:r><a:rPr lang="en-US" sz="{size}" b="{int(size > 1000)}"><a:latin typeface="Calibri"/></a:rPr><a:t>{escape(text)}</a:t></a:r></a:p>'
            '</c:rich></c:tx><c:overlay val="0"/></c:title>')


def _series(i, name, cats, values, look):
    n = len(cats)
    pts = "".join(f'<c:pt idx="{k}"><c:v>{escape(str(v))}</c:v></c:pt>' for k, v in enumerate(cats))
    vals = "".join(f'<c:pt idx="{k}"><c:v>{v!r}</c:v></c:pt>' for k, v in enumerate(values))
    return (f'<c:ser><c:idx val="{i}"/><c:order val="{i}"/><c:tx><c:v>{escape(name)}</c:v></c:tx>{look}<c:cat><c:strLit><c:ptCount val="{n}"/>{pts}</c:strLit></c:cat>'
            f'<c:val><c:numLit><c:formatCode>General</c:formatCode><c:ptCount val="{n}"/>{vals}</c:numLit></c:val>')


def _axes(cat_pos, val_pos, fmt, unit, cross, reverse):
    grid = f'<c:majorGridlines><c:spPr><a:ln w="6350"><a:solidFill><a:srgbClr val="{GREY}"/></a:solidFill></a:ln></c:spPr></c:majorGridlines>'
    line = '<c:spPr><a:ln w="12700"><a:solidFill><a:srgbClr val="7F7F7F"/></a:solidFill></a:ln></c:spPr>'
    crosses = '<c:crosses val="autoZero"/>' if cross is None else f'<c:crossesAt val="{cross!r}"/>'
    return (f'<c:catAx><c:axId val="1"/><c:scaling><c:orientation val="{"maxMin" if reverse else "minMax"}"/></c:scaling><c:delete val="0"/>'
            f'<c:axPos val="{cat_pos}"/><c:numFmt formatCode="General" sourceLinked="0"/><c:majorTickMark val="none"/><c:minorTickMark val="none"/>'
            f'<c:tickLblPos val="low"/>{line}{_text()}<c:crossAx val="2"/>{crosses}<c:auto val="1"/><c:lblAlgn val="ctr"/><c:lblOffset val="100"/><c:noMultiLvlLbl val="0"/></c:catAx>'
            f'<c:valAx><c:axId val="2"/><c:scaling><c:orientation val="minMax"/></c:scaling><c:delete val="0"/><c:axPos val="{val_pos}"/>{grid}'
            f'{_title(unit, 900)}<c:numFmt formatCode="{fmt}" sourceLinked="0"/><c:majorTickMark val="none"/><c:minorTickMark val="none"/><c:tickLblPos val="nextTo"/>'
            f'<c:spPr><a:ln><a:noFill/></a:ln></c:spPr>{_text()}<c:crossAx val="1"/><c:crosses val="{"max" if reverse else "autoZero"}"/>'
            f'<c:crossBetween val="{"between" if reverse else "midCat"}"/></c:valAx>')


def _add(doc, plot, title, alt, height):
    xml = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><c:chartSpace xmlns:c="{C}" xmlns:a="{A}"><c:roundedCorners val="0"/>'
           f'<c:chart>{_title(title)}<c:autoTitleDeleted val="0"/><c:plotArea><c:layout/>{plot}</c:plotArea>'
           f'<c:legend><c:legendPos val="b"/><c:overlay val="0"/>{_text()}</c:legend><c:plotVisOnly val="1"/></c:chart>'
           '<c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr></c:chartSpace>')
    n = sum(1 for r in doc.part.rels.values() if r.reltype == RT.CHART) + 1
    part = Part(PackURI(f"/word/charts/chart{n}.xml"), "application/vnd.openxmlformats-officedocument.drawingml.chart+xml", xml.encode("utf-8"), doc.part.package)
    rid = doc.part.relate_to(part, RT.CHART)
    quoted = escape(alt, {'"': "&quot;"})
    p = doc.add_paragraph()
    p.add_run()._r.append(parse_xml(
        f'<w:drawing xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
        f'xmlns:a="{A}"><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{Cm(17)}" cy="{Cm(height)}"/>'
        f'<wp:docPr id="{100 + n}" name="Chart {n}" descr="{quoted}"/><wp:cNvGraphicFramePr/><a:graphic><a:graphicData uri="{C}">'
        f'<c:chart xmlns:c="{C}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" r:id="{rid}"/>'
        '</a:graphicData></a:graphic></wp:inline></w:drawing>'))


def lines(doc, title, alt, unit, cats, series, fmt="#,##0"):
    """series: [(name, values, hex colour, width in points)]"""
    body = ""
    for i, (name, values, colour, width) in enumerate(series):
        fill = f'<a:solidFill><a:srgbClr val="{colour}"/></a:solidFill>'
        look = (f'<c:spPr><a:ln w="{int(width * 12700)}">{fill}</a:ln></c:spPr><c:marker><c:symbol val="circle"/><c:size val="5"/>'
                f'<c:spPr>{fill}<a:ln>{fill}</a:ln></c:spPr></c:marker>')
        body += _series(i, name, cats, values, look) + '<c:smooth val="0"/></c:ser>'
    plot = (f'<c:lineChart><c:grouping val="standard"/><c:varyColors val="0"/>{body}<c:marker val="1"/><c:axId val="1"/><c:axId val="2"/></c:lineChart>'
            + _axes("b", "l", fmt, unit, None, False))
    _add(doc, plot, title, alt, 8)


def tornado(doc, title, alt, unit, cats, series, centre, fmt="#,##0"):
    """Bars that start at `centre`. series: [(name, values, hex colour)]"""
    body = ""
    for i, (name, values, colour) in enumerate(series):
        look = f'<c:spPr><a:solidFill><a:srgbClr val="{colour}"/></a:solidFill></c:spPr><c:invertIfNegative val="0"/>'
        body += _series(i, name, cats, values, look) + "</c:ser>"
    plot = (f'<c:barChart><c:barDir val="bar"/><c:grouping val="clustered"/><c:varyColors val="0"/>{body}<c:gapWidth val="60"/><c:overlap val="100"/>'
            f'<c:axId val="1"/><c:axId val="2"/></c:barChart>' + _axes("l", "b", fmt, unit, centre, True))
    _add(doc, plot, title, alt, 3.6 + 0.9 * len(cats))
