#!/usr/bin/env python3
"""Prepare a folder of site photos for reading: upright copies, numbered contact sheets and a list to fill in.

Usage: python3 photo_sheet.py photos/ work/ [--survey survey.json]
Never changes the original photos. The copies hold no position or camera data.
Run it again after adding photos: what was already read is kept.
"""
import argparse
import datetime
import hashlib
import pathlib
import re
import shutil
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

import photo_common as pc
import survey_common as sc

KINDS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".bmp", ".tif", ".tiff"}
ACROSS, DOWN, CELL = 4, 3, 420
NEAR = 20  # of 128 bits. Different real photos were at least 33 apart in a check of 123
TOGETHER = 120  # seconds between photos of one stop


def natural(path):
    """IMG_2 before IMG_10, so that the photos stay in the order in which they were taken."""
    return [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in re.split(r"(\d+)", str(path).lower()) if p]


def fingerprint(img):
    """128 bits: does the light rise or fall from one cell to the next, across and down?"""
    grey = ImageOps.grayscale(img)
    a, b = grey.resize((9, 8)).tobytes(), grey.resize((8, 9)).tobytes()
    bits = [a[r * 9 + c] > a[r * 9 + c + 1] for r in range(8) for c in range(8)] + [b[r * 8 + c] > b[r * 8 + c + 8] for r in range(8) for c in range(8)]
    return sum(v << i for i, v in enumerate(bits))


def quality(img):
    """Words for photos that are probably unreadable."""
    grey = ImageOps.grayscale(img)
    grey.thumbnail((1000, 1000))
    light = ImageStat.Stat(grey).mean[0]
    edges = grey.filter(ImageFilter.Kernel((3, 3), (0, 1, 0, 1, -4, 1, 0, 1, 0), 1, 128)).crop((2, 2, grey.width - 2, grey.height - 2))
    sharp = ImageStat.Stat(edges).var[0] if min(edges.size) > 0 else 0
    out = [w for w, bad in (("dark", light < 40), ("washed out", light > 225), ("maybe blurred", sharp < 25)) if bad]
    if min(img.size) < 600:
        out.append("small")
    return ", ".join(out) or "ok"


def seconds(taken):
    try:
        return datetime.datetime.strptime(taken[:19], "%Y:%m:%d %H:%M:%S").timestamp()
    except ValueError:
        return None


def from_name(name, survey):
    """Tag and room that the file name or its folder already gives, such as 'Pump room/P-01 nameplate.jpg'."""
    if not survey:
        return {}
    path = pathlib.PurePosixPath(name)
    text = " ".join(path.with_suffix("").parts).replace("_", " ")
    tags = [t for t in (r.get("tag") for r in survey["assets"] + survey["devices"]) if sc.names_tag(t, text)]
    rooms = {z["id"] for z in survey["zones"] for folder in path.parts[:-1] if pc.words(folder) in {pc.words(z["id"]), pc.words(z.get("name"))} - {""}}
    return {**({"tag": tags[0]} if len(tags) == 1 else {}), **({"zone": rooms.pop()} if len(rooms) == 1 else {})}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folder")
    ap.add_argument("output")
    ap.add_argument("--survey", help="survey.json, to fill in tags and rooms that the file and folder names already give")
    a = ap.parse_args()
    folder, out = pathlib.Path(a.folder).resolve(), pathlib.Path(a.output).resolve()
    if not folder.is_dir():
        sys.exit(f"{folder} is not a folder")
    survey = sc.load(a.survey) if a.survey else None
    files = sorted((f for f in folder.rglob("*") if f.suffix.lower() in KINDS and not f.name.startswith(".") and out not in f.parents), key=lambda f: natural(f.relative_to(folder)))
    if not files:
        sys.exit("No photos found")
    target = out / "photos.csv"
    before = pc.read(target) if target.exists() else []
    (out / "copies").mkdir(parents=True, exist_ok=True)
    by_id, by_name, taken_names = {}, {}, set()
    for r in before:
        if r.get("id"):
            by_id.setdefault(r["id"], []).append(r)
        by_name.setdefault(r.get("original") or r["file"], []).append(r)
        taken_names.add(r["file"].lower())
    photos, failed, changed, kept = [], [], [], set()
    names = {f.relative_to(folder).as_posix() for f in files}
    for f in files:
        name = f.relative_to(folder).as_posix()
        try:
            mark = hashlib.sha1(f.read_bytes()).hexdigest()[:12]
            with Image.open(f) as raw:
                exif = raw.getexif()
                taken = str(exif.get_ifd(0x8769).get(0x9003) or exif.get(0x0132) or "")
                img = ImageOps.exif_transpose(raw).convert("RGB")
        except Exception:
            failed.append(name)
            continue
        flat = "copies/" + name.replace("/", "__").rsplit(".", 1)[0] + ".jpg"
        rows = by_name.get(name) or [r for r in by_name.get(flat, []) if not r.get("original")]
        if rows and rows[0].get("id") and rows[0]["id"] != mark:
            changed.append(name)  # another photo under a used name: its old reading must not stay
            flat, rows = rows[0]["file"], []
        elif not rows:  # the same photo under a new name keeps its reading
            rows = [r for r in by_id.get(mark, []) if r.get("original") not in names and id(r) not in kept]
        if rows:
            flat = rows[0]["file"]
        elif name not in changed and flat.lower() in taken_names:  # IMG_1.jpg and IMG_1.png are two photos
            flat = f"{flat[:-4]}-{mark[:6]}.jpg"
        taken_names.add(flat.lower())
        kept.update(map(id, rows))
        state, print_ = quality(img), fingerprint(img)
        img.thumbnail((2000, 2000))
        copy = Image.new("RGB", img.size)
        copy.paste(img)
        copy.save(out / flat, quality=88)
        photos.append({"name": name, "file": flat, "id": mark, "taken": taken, "quality": state, "print": print_, "rows": rows, "image": copy})
    first, repeats, near = {}, 0, []
    for p in sorted(photos, key=lambda p: not any(r.get("shows") for r in p["rows"])):  # of equal photos, the one already read counts
        first.setdefault(p["id"], p)
    group, last = 0, None
    for i, p in enumerate(photos):
        p["like"], p["same"] = None, ""
        if first[p["id"]] is not p:
            p["same"] = first[p["id"]]["file"]
            repeats += 1
        else:
            best = min(((bin(q["print"] ^ p["print"]).count("1"), q["name"]) for q in photos[:i] if q["id"] != p["id"]), default=(999, ""))
            if best[0] <= NEAR:
                p["like"] = best[1]
                near.append(p)
        now = seconds(p["taken"])
        if now is None:
            p["group"], last = "", None
            continue
        if last is None or abs(now - last) > TOGETHER:
            group += 1
        p["group"], last = str(group), now
    rows, filled = [], 0
    for p in photos:
        facts = {"file": p["file"], "original": p["name"], "id": p["id"], "taken": p["taken"], "group": p["group"], "quality": p["quality"] + (f"; like {p['like']}" if p["like"] else "")}
        for r in p["rows"] or [{}]:
            row = {**r, **facts}
            if p["same"] and not row.get("same_as"):
                row["same_as"] = p["same"]
            if not row.get("shows"):
                for k, v in from_name(p["name"], survey).items():
                    if not row.get(k):
                        row[k] = v
                        filled += 1
            rows.append(row)
    lost = [r for r in before if id(r) not in kept and any(r.get(k) for k in ("shows", "tag", "make", "model", "rating", "reading", "finding"))]
    if lost:  # never throw a reading away
        backup, n = out / "photos-before.csv", 2
        while backup.exists():
            backup, n = out / f"photos-before-{n}.csv", n + 1
        shutil.copyfile(target, backup)
    pc.write(target, rows)
    font = ImageFont.load_default(size=20)
    for old in out.glob("sheet-*.jpg"):
        old.unlink()
    for s in range(0, len(photos), ACROSS * DOWN):
        part = photos[s:s + ACROSS * DOWN]
        sheet = Image.new("RGB", (ACROSS * CELL, -(-len(part) // ACROSS) * CELL), "white")
        d = ImageDraw.Draw(sheet)
        for i, p in enumerate(part):
            x, y = i % ACROSS * CELL, i // ACROSS * CELL
            t = p["image"].copy()
            t.thumbnail((CELL - 10, CELL - 40))
            sheet.paste(t, (x + 5, y + 32))
            d.text((x + 6, y + 4), f"{s + i + 1}  {p['name'][-32:]}", fill="black", font=font)
        sheet.save(out / f"sheet-{s // (ACROSS * DOWN) + 1:02}.jpg", quality=85)
    print(f"{len(photos)} photos, {-(-len(photos) // (ACROSS * DOWN))} contact sheet(s) in {out}")
    for p in photos:
        if p["quality"] != "ok":
            print(f"LOOK    {p['file']}: {p['quality']}")
    for p in near:
        print(f"SAME?   {p['file']} looks like {p['like']}. Compare them: two equal machines also look alike")
    if repeats:
        print(f"NOTE    {repeats} photo(s) are exact copies of another one. They are marked in same_as and will be left out")
    if filled:
        print(f"NOTE    {filled} tag(s) or room(s) filled in from file and folder names. Confirm them on the photo")
    for n in changed:
        print(f"CHANGED {n}: another photo now has this name. Read it again")
    if lost:
        print(f"NOTE    {len(lost)} earlier reading(s) have no photo any more. The old list is saved as {backup.name}")
    for n in failed:
        print(f"UNREAD  {n}: this file could not be opened. Export it as JPG")


if __name__ == "__main__":
    main()
