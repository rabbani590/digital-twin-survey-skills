"""Floor drawings with a numbered mark for each panel and device. Needs Pillow."""
import math

from PIL import Image, ImageDraw, ImageFont

import survey_common as sc

WIDE, PAD, MARK = 1700, 70, 24
COLOURS = {"panel": "1F3A4D", "network": "6B4E9B", "device": "C2571A"}


def font(size):
    try:
        return ImageFont.load_default(size)
    except TypeError:  # Pillow before 10.1
        return ImageFont.load_default()


def plain(t):
    return str(t).replace("²", "2").replace("³", "3").encode("latin-1", "replace").decode("latin-1")


def corners(z):
    if z.get("polygon"):
        return [tuple(c) for c in z["polygon"]]
    if all(sc.is_num(z.get(k)) for k in ("x", "y", "length_m", "width_m")) and z["length_m"] and z["width_m"]:
        x, y, w, d = z["x"], z["y"], z["length_m"], z["width_m"]
        return [(x, y), (x + w, y), (x + w, y + d), (x, y + d)]
    return None


def rooms_of(zones):
    """[(zone, corners, measured)]. Rooms without a place or size stand in a block beside the measured ones."""
    out = [(z, corners(z), True) for z in zones if corners(z)]
    loose = [z for z in zones if not corners(z)]
    left = max((x for _, c, _ in out for x, _ in c), default=-1) + 1
    top = min((y for _, c, _ in out for _, y in c), default=0)
    side = math.ceil(math.sqrt(len(loose))) if loose else 1
    for i, z in enumerate(loose):
        x, y = left + i % side * 6.5, top + i // side * 5.5
        out.append((z, [(x, y), (x + 6, y), (x + 6, y + 5), (x, y + 5)], False))
    return out


def inside(pt, poly):
    x, y, hit = *pt, False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def draw(zones, items, path, title):
    """items: [{'n', 'zone', 'x', 'y', 'kind'}]. Sets 'placed' in each to 'Measured' or 'Approximate'. Returns False when no room is known."""
    rooms = rooms_of(zones)
    if not rooms:
        return False
    shape = {z["id"]: (c, ok) for z, c, ok in rooms}
    count = {}
    for it in items:
        c, ok = shape[it["zone"]]
        if ok and sc.is_num(it["x"]) and sc.is_num(it["y"]):
            it["at"], it["placed"] = (it["x"], it["y"]), "Measured"
        else:
            k = count[it["zone"]] = count.get(it["zone"], 0) + 1
            xs, ys = [p[0] for p in c], [p[1] for p in c]
            spots = [(min(xs) + (max(xs) - min(xs)) * a / 8, min(ys) + (max(ys) - min(ys)) * b / 8) for b in range(2, 8) for a in range(1, 8)]
            spots = [p for p in spots if inside(p, c)] or [c[0]]
            it["at"], it["placed"] = spots[(k - 1) * 2 % len(spots)], "Approximate"
    xs = [p[0] for _, c, _ in rooms for p in c] + [i["at"][0] for i in items]
    ys = [p[1] for _, c, _ in rooms for p in c] + [i["at"][1] for i in items]
    x0, y1 = min(xs), max(ys)
    across, deep = max(max(xs) - x0, 1), max(y1 - min(ys), 1)
    scale = min((WIDE - 2 * PAD) / across, 1500 / deep)
    w, h = WIDE, int(deep * scale) + 2 * PAD + 90
    at = lambda p: (PAD + (p[0] - x0) * scale, PAD + 50 + (y1 - p[1]) * scale)  # y points up, as on a plan
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    d.text((PAD, 24), plain(title), fill="#1F3A4D", font=font(32))
    for z, c, ok in rooms:
        pts = [at(p) for p in c]
        d.polygon(pts, fill="#F4F6F8" if ok else "#FFFFFF")
        for a, b in zip(pts, pts[1:] + pts[:1]):
            n = 1 if ok else max(2, int(math.dist(a, b) // 16))
            for i in range(0, n, 2):  # dashed when nobody measured the room
                f, g = i / n, (i + 1) / n
                d.line([(a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f), (a[0] + (b[0] - a[0]) * g, a[1] + (b[1] - a[1]) * g)], fill="#8294A3", width=3)
        left, top, right = min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts)
        name, f = plain(z.get("name") or z["id"]), font(23)
        while len(name) > 4 and f.getlength(name) > right - left - 14:
            name = name[:-2].rstrip(". ") + "."
        d.text((left + 8, top + 6), name, fill="#5A6B78", font=f)
    taken = []
    for it in items:
        true = at(it["at"])
        spot = true
        for step in range(1, 400):  # move aside until the mark is free
            if all(math.dist(spot, t) > 2 * MARK + 4 for t in taken) and MARK < spot[0] < w - MARK and 70 < spot[1] < h - 60:
                break
            r, a = 9 * math.sqrt(step), step * 2.4
            spot = (true[0] + r * math.cos(a) * 1.6, true[1] + r * math.sin(a) * 1.6)
        taken.append(spot)
        colour = "#" + COLOURS[it["kind"]]
        if spot != true:
            d.line([true, spot], fill=colour, width=2)
            d.ellipse([true[0] - 4, true[1] - 4, true[0] + 4, true[1] + 4], fill=colour)
        it["spot"] = spot
    for it in items:
        (x, y), colour, ok = it["spot"], "#" + COLOURS[it["kind"]], it["placed"] == "Measured"
        d.ellipse([x - MARK, y - MARK, x + MARK, y + MARK], fill=colour if ok else "white", outline=colour, width=3)
        d.text((x, y), str(it["n"]), fill="white" if ok else colour, font=font(25 if it["n"] < 100 else 20), anchor="mm")
    x = PAD
    for kind, label in (("panel", "Panel"), ("network", "Network equipment"), ("device", "Device")):
        if any(i["kind"] == kind for i in items):
            d.ellipse([x, h - 42, x + 20, h - 22], fill="#" + COLOURS[kind])
            d.text((x + 28, h - 44), label, fill="#333333", font=font(22))
            x += 70 + int(font(22).getlength(label))
    words = ("Filled: measured place. " if any(i["placed"] == "Measured" for i in items) else "") + ("Open: place not measured. " if any(i["placed"] != "Measured" for i in items) else "") + ("Dashed room: size or place not measured." if any(not ok for *_, ok in rooms) else "")
    d.text((x, h - 44), words, fill="#333333", font=font(22))
    im.save(path, optimize=True)
    return True
