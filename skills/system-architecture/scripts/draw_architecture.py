#!/usr/bin/env python3
"""Draw the system architecture of a survey: one offline page with the drawings and a connection table, and each drawing as a picture.

Usage: python3 draw_architecture.py survey.json architecture.html [--images FOLDER] [--profile company-profile.json]
"""
import argparse
import html
import pathlib
import sys

import architecture
import house_style
import survey_common as sc

CSS = """body{font:15px/1.5 "Segoe UI",Helvetica,Arial,sans-serif;color:#1d252c;margin:0;background:#fff}main{max-width:1240px;margin:0 auto;padding:24px}
h1,h2{color:COLOUR;line-height:1.25}h1{margin:0 0 4px}h2{margin:32px 0 4px}.meta{color:#4f5963;margin:0 0 12px}.example{border-left:4px solid #a34700;padding:6px 12px;background:#fdf1e3}
.scroll{overflow-x:auto}svg{display:block;width:100%;min-width:760px;height:auto;border:1px solid #c9d1d8}table{border-collapse:collapse;width:100%;margin-top:8px}
th,td{border:1px solid #c9d1d8;padding:6px 8px;text-align:left;vertical-align:top}th{background:COLOUR;color:#fff}tr{break-inside:avoid}
@media print{@page{margin:12mm}main{padding:0;max-width:none}section{break-inside:avoid}svg{min-width:0;max-height:250mm;border:0}.scroll{overflow:visible}}"""


def page(model, drawn, look):
    e = html.escape
    title = f"System architecture: {model['site']}" if model["site"] else "System architecture"
    out = ["<!doctype html>", '<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
           f"<title>{e(title)}</title><style>{CSS.replace('COLOUR', '#' + look['colour'])}</style></head><body><main>", f"<h1>{e(title)}</h1>"]
    if house_style.line(look):
        out.append(f'<p class="meta">{e(house_style.line(look))}</p>')
    if model["example"]:
        out.append('<p class="example">Example only. This site is made up.</p>')
    out.append("<p>Drawn from the site survey. Dashed boxes are optional or still to be confirmed.</p>")
    for name, canvas, what in drawn:
        out.append(f'<section><h2>{e(canvas.title)}</h2><p>{e(what)}</p><div class="scroll">{canvas.svg()}</div></section>')
    out.append("<h2>Connections</h2><div class=\"scroll\"><table><thead><tr>" + "".join(f"<th>{h}</th>" for h in ("From", "Quantity", "To", "Link", "Cable", "Direction", "Status")) + "</tr></thead><tbody>")
    out += ["<tr>" + "".join(f"<td>{e(str(v))}</td>" for v in row) + "</tr>" for row in architecture.connections(model)]
    out.append("</tbody></table></div>")
    loads = architecture.gateway_loads(model)
    if loads:
        out.append(f"<h2>Load on each panel</h2><p>Base scope. The spare is {model['spare']:g}%. Compare these with the limits in the maker's datasheet.</p><div class=\"scroll\"><table><thead><tr>"
                   + "".join(f"<th>{h}</th>" for h in ("Panel", "Network devices", "Network points", "Points with spare", "RS-485 ports", "IP devices", "Radio devices", "Does the panel read it?")) + "</tr></thead><tbody>")
        out += ["<tr>" + "".join(f"<td>{e(str(v))}</td>" for v in row) + "</tr>" for row in loads]
        out.append("</tbody></table></div>")
    for head, rows in (("To confirm", model["confirm"]), ("Not drawn", model["left_out"])):
        if rows:
            out.append(f"<h2>{head}</h2><ul>" + "".join(f"<li>{e(r)}</li>" for r in rows) + "</ul>")
    out.append("<p>An engineer must check this architecture before anything is ordered or connected.</p>")
    foot = "   |   ".join(x for x in (look.get("confidentiality"), look.get("contact")) if x)
    return "\n".join([*out, f'<p class="meta">{e(foot)}</p>' if foot else "", "</main></body></html>\n"])


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("survey")
    ap.add_argument("output", help="the .html page")
    ap.add_argument("--images", help="folder for each drawing as PNG and SVG")
    ap.add_argument("--profile")
    a = ap.parse_args()
    data = sc.load(a.survey)
    sc.report_checks(data)
    look = house_style.load(a.survey, a.profile, data["project"], "architecture")
    model = architecture.build(data)
    try:
        drawn = architecture.drawings(model, look["colour"])
        if not drawn:
            sys.exit("Nothing to draw: the survey has no devices and no panels. Run suggest_points.py from the io-summary skill first, or add them.")
        if a.images:
            folder = pathlib.Path(a.images)
            folder.mkdir(parents=True, exist_ok=True)
            for old in [f for f in folder.iterdir() if f.suffix in (".png", ".svg") and f.name.startswith(architecture.FILES)]:
                old.unlink()  # an old page must not stay in a new set
            for name, canvas, _ in drawn:
                (folder / f"{name}.png").write_bytes(canvas.png()[0].getvalue())
                (folder / f"{name}.svg").write_text(canvas.svg(), encoding="utf-8")
    except ImportError:
        sys.exit("Pillow is needed: pip install pillow")
    pathlib.Path(a.output).write_text(page(model, drawn, look), encoding="utf-8")
    for c in model["confirm"]:
        print("CHECK", c)
    for c in model["left_out"]:
        print("NOTE not drawn:", c)
    print(f"Wrote {a.output}: {len(drawn)} drawing{'s' if len(drawn) > 1 else ''}" + (f", also as PNG and SVG in {a.images}" if a.images else ""))


if __name__ == "__main__":
    main()
