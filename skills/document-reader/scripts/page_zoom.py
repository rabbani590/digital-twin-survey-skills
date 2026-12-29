#!/usr/bin/env python3
"""Enlarge part of a PDF page or picture, to read small print or handwriting.

Usage: python3 page_zoom.py FILE part.png --box 0.5,0.7,1,1 [--page 1] [--turn 90] [--contrast]
The box is left, top, right, bottom as shares of the page, from 0 to 1.
"""
import argparse


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("file")
    ap.add_argument("output")
    ap.add_argument("--box", default="0,0,1,1")
    ap.add_argument("--page", type=int, default=1)
    ap.add_argument("--turn", type=float, default=0, help="degrees clockwise")
    ap.add_argument("--contrast", action="store_true")
    a = ap.parse_args()
    try:
        box = [float(v) for v in a.box.split(",")]
        assert len(box) == 4 and 0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1
    except (ValueError, AssertionError):
        ap.error("--box needs left,top,right,bottom between 0 and 1")
    if a.file.lower().endswith(".pdf"):
        import pypdfium2
        pdf = pypdfium2.PdfDocument(a.file)
        if not 1 <= a.page <= len(pdf):
            ap.error(f"the file has {len(pdf)} page(s)")
        page = pdf[a.page - 1]
        w, h = page.get_size()
        scale = min(1800 / max((box[2] - box[0]) * w, (box[3] - box[1]) * h), 12)
        im = page.render(scale=scale, crop=(box[0] * w, (1 - box[3]) * h, (1 - box[2]) * w, box[1] * h)).to_pil()
    else:
        from PIL import Image, ImageOps
        im = ImageOps.exif_transpose(Image.open(a.file)).convert("RGB")
        im = im.crop((int(box[0] * im.width), int(box[1] * im.height), int(box[2] * im.width), int(box[3] * im.height)))
        f = 1800 / max(im.size)
        im = im.resize((max(1, round(im.width * f)), max(1, round(im.height * f))), Image.LANCZOS)
    if a.contrast:
        from PIL import ImageOps
        im = ImageOps.autocontrast(im.convert("L"), cutoff=2)
    if a.turn:
        im = im.rotate(-a.turn, expand=True, fillcolor="white")
    im.save(a.output)
    print(f"Wrote {a.output}: {im.width} x {im.height}")


if __name__ == "__main__":
    main()
