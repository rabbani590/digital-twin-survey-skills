#!/usr/bin/env python3
"""Prepare a folder of site photos for reading: upright copies, numbered contact sheets and a list to fill in.

Usage: python3 photo_sheet.py photos/ work/
Never changes the original photos. The copies hold no position or camera data.
"""
import argparse
import csv
import pathlib
import sys

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps, ImageStat
except ImportError:
    sys.exit("pillow is needed: pip install pillow")
try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pass

COLUMNS = ("file", "taken", "quality", "shows", "tag", "name", "type", "system", "zone", "make", "model", "rating", "reading", "display", "unclear", "finding", "private", "caption")
KINDS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".bmp", ".tif", ".tiff"}
ACROSS, DOWN, CELL = 4, 3, 420


def fingerprint(img):
    small = ImageOps.grayscale(img).resize((9, 8))
    p = small.tobytes()
    return sum((p[r * 9 + c] > p[r * 9 + c + 1]) << (r * 8 + c) for r in range(8) for c in range(8))


def quality(img):
    """Words for photos that are probably unreadable."""
    grey = ImageOps.grayscale(img)
    grey.thumbnail((1000, 1000))
    light = ImageStat.Stat(grey).mean[0]
    edges = grey.filter(ImageFilter.Kernel((3, 3), (0, 1, 0, 1, -4, 1, 0, 1, 0), 1, 128)).crop((2, 2, grey.width - 2, grey.height - 2))
    sharp = ImageStat.Stat(edges).var[0]
    out = [w for w, bad in (("dark", light < 40), ("washed out", light > 225), ("maybe blurred", sharp < 25)) if bad]
    if min(img.size) < 600:
        out.append("small")
    return ", ".join(out) or "ok"


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folder")
    ap.add_argument("output")
    a = ap.parse_args()
    folder, out = pathlib.Path(a.folder).resolve(), pathlib.Path(a.output).resolve()
    if not folder.is_dir():
        sys.exit(f"{folder} is not a folder")
    files = sorted((f for f in folder.rglob("*") if f.suffix.lower() in KINDS and not f.name.startswith(".") and out not in f.parents), key=lambda f: str(f).lower())
    if not files:
        sys.exit("No photos found")
    target = out / "photos.csv"
    done = {}
    if target.exists():  # keep what was already read, so that new photos can be added later
        with target.open(encoding="utf-8-sig", newline="") as f:
            done = {r["file"]: r for r in csv.DictReader(f)}
    (out / "copies").mkdir(parents=True, exist_ok=True)
    rows, thumbs, seen, failed = [], [], {}, []
    for f in files:
        name = f.relative_to(folder).as_posix()
        try:
            with Image.open(f) as raw:
                exif = raw.getexif()
                taken = str(exif.get_ifd(0x8769).get(0x9003) or exif.get(0x0132) or "")
                img = ImageOps.exif_transpose(raw).convert("RGB")
        except Exception:
            failed.append(name)
            continue
        state = quality(img)
        mark = fingerprint(img)
        twin = next((n for n, m in seen.items() if bin(m ^ mark).count("1") <= 3), None)
        seen[name] = mark
        img.thumbnail((2000, 2000))
        copy = Image.new("RGB", img.size)
        copy.paste(img)
        flat = name.replace("/", "__").rsplit(".", 1)[0] + ".jpg"
        copy.save(out / "copies" / flat, quality=88)
        row = {**dict.fromkeys(COLUMNS, ""), **(done.get(f"copies/{flat}") or {}), "file": f"copies/{flat}", "taken": taken, "quality": state + (f"; like {twin}" if twin else "")}
        rows.append(row)
        thumbs.append((len(rows), name, copy))
    font = ImageFont.load_default(size=20)
    for s in range(0, len(thumbs), ACROSS * DOWN):
        part = thumbs[s:s + ACROSS * DOWN]
        sheet = Image.new("RGB", (ACROSS * CELL, -(-len(part) // ACROSS) * CELL), "white")
        d = ImageDraw.Draw(sheet)
        for i, (n, name, img) in enumerate(part):
            x, y = i % ACROSS * CELL, i // ACROSS * CELL
            t = img.copy()
            t.thumbnail((CELL - 10, CELL - 40))
            sheet.paste(t, (x + 5, y + 32))
            d.text((x + 6, y + 4), f"{n}  {name[-32:]}", fill="black", font=font)
        sheet.save(out / f"sheet-{s // (ACROSS * DOWN) + 1:02}.jpg", quality=85)
    with target.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, COLUMNS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} photos, {-(-len(thumbs) // (ACROSS * DOWN))} contact sheet(s) in {out}")
    for r in rows:
        if r["quality"] != "ok":
            print(f"LOOK    {r['file']}: {r['quality']}")
    for n in failed:
        print(f"UNREAD  {n}: this file could not be opened. Export it as JPG")


if __name__ == "__main__":
    main()
