"""Draw who supplies whom from 'fed_by', with the meters marked. It uses the same data as the tables, so it cannot disagree with them."""
import io
import textwrap

import survey_common as sc

BOX_W, BOX_H, GAP_X, GAP_Y, PAD = 280, 92, 60, 22, 20
MAX_NODES = 45
NEW, OLD = (0, 114, 178), (90, 100, 110)


def layers(assets):
    """[[tag]] by distance from the source, or None if the links form a loop or there is too little to draw."""
    by_tag = {a["tag"]: a for a in assets}
    parent = {t: a.get("fed_by") for t, a in by_tag.items() if a.get("fed_by") in by_tag}
    linked = set(parent) | set(parent.values())
    if len(linked) < 3 or len(linked) > MAX_NODES:
        return None
    depth = {}
    for t in linked:
        seen, n = [t], t
        while n in parent:
            n = parent[n]
            if n in seen:
                return None
            seen.append(n)
        depth[t] = len(seen) - 1
    children = {}
    for t in by_tag:
        if t in parent:
            children.setdefault(parent[t], []).append(t)
    order = []

    def walk(t):
        order.append(t)
        for c in children.get(t, []):
            walk(c)
    for t in by_tag:
        if t in linked and t not in parent:
            walk(t)
    return [[t for t in order if depth[t] == d] for d in range(max(depth.values()) + 1)], parent, order


def draw(assets, devices):
    """(PNG stream, (width, height)) or None."""
    plan = layers(assets)
    if not plan:
        return None
    from PIL import Image, ImageDraw, ImageFont
    try:
        font, small = ImageFont.load_default(20), ImageFont.load_default(17)
    except TypeError:  # Pillow before 10.1 has one small font only
        font = small = ImageFont.load_default()
    cols, parent, order = plan
    names = {a["tag"]: a for a in assets}
    children, row, pos = {}, 0, {}
    for t, p in parent.items():
        children.setdefault(p, []).append(t)
    for t in reversed(order):  # children first, so each parent sits level with its first child
        kids = [c for c in order if c in children.get(t, [])]
        pos[t] = min(pos[c] for c in kids) if kids else row
        row += 0 if kids else 1
    high = max(pos.values())
    pos = {t: high - y for t, y in pos.items()}
    depth = {t: i for i, col in enumerate(cols) for t in col}
    size = (PAD * 2 + len(cols) * BOX_W + (len(cols) - 1) * GAP_X, PAD * 2 + (high + 1) * (BOX_H + GAP_Y) + 40)
    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)

    def corner(t):
        return PAD + depth[t] * (BOX_W + GAP_X), PAD + pos[t] * (BOX_H + GAP_Y)
    for t, p in parent.items():
        (x1, y1), (x2, y2) = corner(p), corner(t)
        a, b, mid = (x1 + BOX_W, y1 + BOX_H // 2), (x2, y2 + BOX_H // 2), x2 - GAP_X // 2
        d.line([a, (mid, a[1]), (mid, b[1]), b], fill=OLD, width=3)
        d.polygon([(b[0], b[1]), (b[0] - 12, b[1] - 7), (b[0] - 12, b[1] + 7)], fill=OLD)
    for t in order:
        x, y = corner(t)
        d.rounded_rectangle([x, y, x + BOX_W, y + BOX_H], 8, fill=(240, 245, 248), outline=(31, 58, 77), width=2)
        lines = textwrap.wrap(f"{t}  {names[t].get('name') or ''}", 25)[:2]
        for i, text in enumerate(lines):
            d.text((x + 10, y + 7 + i * 23), text, fill="black", font=font)
        meters = [m for m in devices if m.get("asset") == t]
        new, old = [m["tag"] for m in meters if m.get("status") != "existing"], [m["tag"] for m in meters if m.get("status") == "existing"]
        text = "; ".join(f"{word} {sc.compress_tags(tags)}" for word, tags in (("New:", new), ("Existing:", old)) if tags)
        if text:
            d.text((x + 10, y + BOX_H - 27), text if len(text) < 32 else text[:29] + "...", fill=NEW if new else OLD, font=small)
    d.text((PAD, size[1] - 36), "Blue: proposed or undecided meter. Grey: existing meter.", fill="black", font=small)
    out = io.BytesIO()
    im.save(out, "PNG")
    out.seek(0)
    return out, size
