#!/usr/bin/env python3
"""Cut out and enlarge one part of an original photo, to read a nameplate or a display.

Usage: python3 photo_zoom.py photos/IMG_1.jpg part.png --box 0.2,0.3,0.6,0.5 [--turn 90] [--contrast]
--box is left, top, right, bottom as fractions of the upright photo, as seen on its copy.
"""
import argparse
import pathlib
import sys

try:
    from PIL import Image, ImageOps
except ImportError:
    sys.exit("pillow is needed: pip install pillow")
try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pass


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("photo")
    ap.add_argument("output")
    ap.add_argument("--box", default="0,0,1,1")
    ap.add_argument("--turn", type=float, default=0, help="degrees clockwise, for a plate that is not level")
    ap.add_argument("--contrast", action="store_true", help="grey, with stretched contrast, for a worn or shiny plate")
    a = ap.parse_args()
    if pathlib.Path(a.output).resolve() == pathlib.Path(a.photo).resolve():
        ap.error("write to a new file, so the original photo stays as taken")
    try:
        box = [float(v) for v in a.box.split(",")]
    except ValueError:
        box = []
    if len(box) != 4 or not (0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1):
        ap.error("--box needs left,top,right,bottom between 0 and 1")
    try:
        with Image.open(a.photo) as raw:
            img = ImageOps.exif_transpose(raw).convert("RGB")
    except OSError as e:
        sys.exit(f"Cannot open {a.photo}: {e}")
    w, h = img.size
    img = img.crop((int(box[0] * w), int(box[1] * h), max(int(box[2] * w), int(box[0] * w) + 1), max(int(box[3] * h), int(box[1] * h) + 1)))
    cut = img.size
    if a.turn:
        img = img.rotate(-a.turn, expand=True, resample=Image.Resampling.BICUBIC, fillcolor="white")
    if a.contrast:
        img = ImageOps.autocontrast(ImageOps.grayscale(img), cutoff=2)
    scale = min(6, 1600 / max(img.size))
    img = img.resize((max(1, round(img.width * scale)), max(1, round(img.height * scale))), Image.Resampling.LANCZOS)
    clean = Image.new(img.mode, img.size)
    clean.paste(img)
    clean.save(a.output)
    print(f"Wrote {a.output}: {cut[0]} x {cut[1]} pixels of the original, shown {scale:.1f} times as large")
    if max(cut) < 200:
        print("NOTE    very few pixels. Enlarging adds no detail, so treat unclear characters as unreadable")


if __name__ == "__main__":
    main()
