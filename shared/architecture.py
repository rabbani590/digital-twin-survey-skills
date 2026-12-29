"""System architecture from a survey: what is connected to what, drawn as PNG and SVG.

The master copy is shared/architecture.py. Run `python3 tests/sync_shared.py` after a change.
Every box comes from the survey. The few that the survey only implies, such as a gateway for
LoRaWAN meters or the platform itself, are marked "To confirm" and listed in `confirm`.
"""
import html
import io
import re
import unicodedata

import engineering as en
import survey_common as sc

SYSTEMS = {"electrical": "Electricity", "water": "Water", "hvac": "HVAC", "air_quality": "Air quality", "other": "Other"}
# status: (label, line and text colour, fill, dashed line)
LOOK = {"existing": ("Existing", "4F5963", "F0F2F4", False), "proposed": ("Proposed", "00609A", "E6F1F8", False),
        "replacement": ("Replacement", "6B3F94", "F2EBF8", False), "optional": ("Optional", "00695C", "E5F3F0", True),
        "conditional": ("Conditional", "00695C", "E5F3F0", True), "confirm": ("To confirm", "A34700", "FDF1E3", True)}
BANDS = ("Applications", "Platform", "Edge", "Network", "Controllers and gateways", "Protocol converters", "Field devices", "Equipment")
BAND_OF = {"application": "Applications", "cloud": "Platform", "server": "Platform", "edge": "Edge", "switch": "Network", "router": "Network",
           "firewall": "Network", "network": "Network", "gateway": "Controllers and gateways"}
NETWORKS = {"lan": "Site LAN", "wifi": "Site Wi-Fi", "cellular": "Cellular network"}
OPEN = "Link to confirm"
FILES = ("1-system-architecture", "2-network-and-platform", "3-field-devices")
WIDTH, PAD, GAP = 1200, 20, 16
SIZES = {"badge": (15, 20), "title": (20, 25), "body": (17, 22)}  # font size, line height
PAGE_H = 1380  # fits a portrait page at full text width
MANY = 24  # more kinds of device than this on one panel are grouped by system


# ---------------------------------------------------------------- the model

def status_of(row):
    if not sc.in_base(row):
        return row["scope"]
    if row.get("status") == "new":
        return "replacement" if row.get("replaces") else "proposed"
    return "existing" if row.get("status") == "existing" else "confirm"


def spelled(text):
    """Protocol names in the pack's spelling. 'Modbus' alone stays 'Modbus', because the survey did not say which kind."""
    names = ["Modbus" if n == "Modbus RTU" and not re.search(r"\brtu\b", str(text), re.I) else n for n in sc.protocols(text)]
    return ", ".join(names)


def link_of(device, points):
    """How a device is read, in words that the survey supports."""
    wired = [s for s in sc.HARDWIRED if any(p.get("signal") == s for p in points)]
    comm = any(p.get("signal") == "COMM" for p in points)
    parts = [spelled(device["protocol"]) or str(device["protocol"])] if device.get("protocol") else ["Data link, protocol to confirm"] if comm else []
    if wired:
        guess = all(p.get("assumed") for p in points if p.get("signal") in wired)
        parts.append(f"Hardwired {', '.join(wired)}" + (" (assumed)" if guess else ""))
    if not parts:
        parts = [spelled(device.get("spec")) or OPEN]
    return " + ".join(parts)


def uplink(panel, to_panel):
    """The protocol towards the network: the ones that run over a network cable. A bus counts only between two panels."""
    names = en.protocols_in(panel.get("protocol"))
    if not names:
        return str(panel.get("protocol") or OPEN)
    return ", ".join([n for n in names if en.kind_of(n) == "ip"] or (names if to_panel else [])) or OPEN


def build(data):
    """The architecture as nodes and links. The survey itself is not changed."""
    old, assets = sc.replaced(data), sc.index(data["assets"])
    zones, floors = sc.index(data["zones"], "id"), sc.index(data["floors"], "id")
    refused = {t for t, a in assets.items() if a.get("monitor") is False}
    nodes, links, confirm, left_out = {}, [], [], []

    def add(tag, band, name, status, text="", **more):
        nodes[tag] = {"tag": tag, "band": band, "name": name, "status": status, "text": text, **more}
        return tag

    def link(src, dst, how, status, control=False, cable=""):
        links.append({"from": src, "to": dst, "link": how, "status": status, "control": control, "cable": cable})

    skip = {"calculated or read from another meter": [d["tag"] for d in data["devices"] if sc.not_a_device(d)],
            "replaced by a new device": [t for t in old],
            "on equipment that the client does not want connected": [d["tag"] for d in data["devices"] if d.get("asset") in refused]}
    gone = {t for tags in skip.values() for t in tags}
    left_out += [f"{sc.short_tags(tags)}: {why}" for why, tags in skip.items() if tags]
    devices = [d for d in data["devices"] if d["tag"] not in gone]
    points = {}
    for p in data["points"]:
        points.setdefault(p.get("device"), []).append(p)

    panels = {p["tag"] for p in data["panels"]}
    for p in data["panels"]:
        add(p["tag"], "Protocol converters" if en.is_bridge_box(p) else "Controllers and gateways", p.get("name") or "", status_of(p), f"Protocol: {p['protocol']}" if p.get("protocol") else "")
    given = data.get("network_nodes") or []
    for n in given:
        add(n["tag"], BAND_OF[n["kind"]], n.get("name") or n["kind"].capitalize(), status_of(n), n.get("spec") or "")

    # Gateways and converters that the devices need and the survey does not list: the same rule and number as in the BOM
    kept = {**data, "devices": devices, "points": [p for p in data["points"] if p.get("device") not in gone]}
    base = sc.without_options(kept)
    key = lambda n: (n["item"], n["panel"], n["protocol"])
    rows = {key(n): (n, "confirm") for n in en.needed(base)}
    whole = {key(n): n for n in en.needed({**kept, "devices": [{**d, "scope": "base"} for d in devices]})}
    for k, n in whole.items():
        rows.setdefault(k, (n, "optional"))  # only an option needs it
    serves, lora = {}, None
    for k, (n, status) in rows.items():
        name = n["item"] + (f", {n['protocol']} to {n['to']}" if n["panel"] else "")
        tag = f"{name}, {n['panel']}" if n["panel"] else name
        add(tag, "Controllers and gateways" if n["item"].endswith("gateway") else "Protocol converters", f"{n['quantity']} x {name}" if n["quantity"] > 1 else name, status,
            f"Not in the survey. {n['panel']} does not list {n['protocol']}" if n["panel"] else "Not in the survey. Needed by the devices behind it", implied=True, converts=n["panel"], speaks=n["to"])
        users = whole.get(k, n)["devices"]
        serves.update({t: tag for t in users})
        lora = tag if n["item"] == "LoRaWAN gateway" else lora
        if status == "confirm":
            many = len(n["devices"])
            confirm.append(f"{tag}: does {n['panel']} also read {n['protocol']}? If not, {many} device{'s need' if many > 1 else ' needs'} this converter." if n["panel"] else
                           f"{name}: {many} device{'s need' if many > 1 else ' needs'} one, and the survey lists none. Confirm the number and place.")

    readers = {t: r for t, r in sc.read_by({"devices": devices}).items() if r["tag"] not in gone}
    unsafe, passes = [], {}
    for d in devices:
        mine = points.get(d["tag"], [])
        commands = [p for p in mine if p.get("signal") in ("AO", "DO")]
        if commands and sc.is_life_safety(d, assets.get(d.get("asset"))):
            unsafe += commands  # life-safety equipment is only read
            mine, commands = [p for p in mine if p not in commands], []
        band = "Protocol converters" if d.get("reads") or sc.carries_others(d) and not mine else "Field devices"
        more = {"replaces": d.get("replaces"), "system": d.get("system") or "other", "asset": d.get("asset")}
        add(d["tag"], band, d.get("description") or "Device", status_of(d), d.get("spec") or "", **more)
        reader = readers.get(d["tag"])
        target = reader["tag"] if reader else d.get("panel")
        if not target:
            target = "Panel to be chosen"
            if target not in nodes:
                add(target, "Controllers and gateways", "", "confirm", implied=True)
        cable = d.get("cable") if isinstance(d.get("cable"), dict) else {}
        if not reader and d["tag"] in serves:
            if target != "Panel to be chosen":
                passes.setdefault(serves[d["tag"]], []).append(target)
            target = serves[d["tag"]]
        link(d["tag"], target, link_of(d, mine), nodes[d["tag"]]["status"], bool(commands), cable.get("type") or "")
    if "Panel to be chosen" in nodes:
        if any(x["to"] == "Panel to be chosen" for x in links):
            lost = [x["from"] for x in links if x["to"] == "Panel to be chosen"]
            confirm.append(f"Panel or gateway for {sc.short_tags(lost)}.")
        else:
            del nodes["Panel to be chosen"]
    if unsafe:
        confirm.append(f"Commands on life-safety equipment are not drawn, because it is only monitored: {sc.short_tags(p['tag'] for p in unsafe)}. Remove them from the survey.")
    for name, wanted in (("Protocol or signal type", [x["from"] for x in links if x["link"] == OPEN or "to confirm" in x["link"]]),
                         ("New or existing", [d["tag"] for d in devices if status_of(d) == "confirm"] + [p["tag"] for p in data["panels"] + given if status_of(p) == "confirm"]),
                         ("Read the existing meter or replace it", [d["tag"] for d in devices if d.get("action") == "integrate_or_replace"])):
        if wanted:
            confirm.append(f"{name}: {sc.short_tags(wanted)}.")

    # From the panels upwards
    platforms = [n["tag"] for n in given if n["kind"] in ("cloud", "server")]
    apps = [n["tag"] for n in given if n["kind"] == "application"]
    nets = [NETWORKS.get(str(n).lower(), str(n)) for n in data["project"].get("network") or []]

    def platform():
        if len(platforms) == 1:
            return platforms[0]
        if "Digital twin platform" not in nodes:
            add("Digital twin platform", "Platform", "", "confirm", "Cloud or on-site hosting to be agreed", implied=True)
            confirm.append("Platform: cloud or on site, who hosts it, and the protocol that it accepts.")
        return "Digital twin platform"

    def network(zone):
        tag = f"Site network, {zone}" if zone else "Site network"
        if tag not in nodes:
            text = f"{' or '.join(nets)} named in the survey. Port, address and approval to confirm" if nets else "Type not recorded in the survey"
            add(tag, "Network", "", "confirm", text, implied=True)
            link(tag, platform(), OPEN, "confirm")
            confirm.append(f"{tag}: {'the port, address and approval from site IT' if nets else 'LAN, Wi-Fi or cellular'}.")
        return tag

    for tag, targets in passes.items():
        for t in dict.fromkeys(targets):
            link(tag, t, nodes[tag].get("speaks") or OPEN, "confirm")
    for p in data["panels"]:
        if p.get("connects_to"):
            link(p["tag"], p["connects_to"], uplink(p, p["connects_to"] in panels), nodes[p["tag"]]["status"])
        elif lora and en.is_bridge_box(p) and "lora" in f"{p.get('name')} {p.get('spec')} {p.get('protocol')}".lower():
            link(p["tag"], lora, "LoRaWAN", nodes[p["tag"]]["status"])
        else:
            link(p["tag"], network(p.get("network_zone")), OPEN, "confirm")
    for tag in [t for t, n in nodes.items() if n.get("implied") and n["band"] in BANDS[4:6]]:
        if not any(x["from"] == tag for x in links):
            link(tag, network(None), OPEN, "confirm")
    for n in given:
        for t in n.get("links") or []:
            link(n["tag"], t, str(n.get("protocol") or OPEN), nodes[n["tag"]]["status"])
        if not n.get("links") and n["kind"] not in ("application", "cloud", "server"):
            link(n["tag"], platform() if n["kind"] != "gateway" else network(None), OPEN, "confirm")
    ends = [t for t, n in nodes.items() if n["band"] == "Platform" and not any(x["from"] == t for x in links)]
    if ends:
        if not apps:
            add("Dashboards and alerts", "Applications", "", "confirm", "Users and access to be agreed", implied=True)
            confirm.append("Dashboards and alerts: who uses them, and who acts on an alert.")
        for t in ends:
            for app in apps or ["Dashboards and alerts"]:
                link(t, app, OPEN, "confirm")
    bare = [t for t, a in assets.items() if a.get("monitor") is True and not any(d.get("asset") == t for d in devices)]
    if bare:
        confirm.append(f"Equipment to connect that has no device yet: {sc.short_tags(bare)}.")
    empty = [p["tag"] for p in data["panels"] if not any(x["to"] == p["tag"] for x in links)]
    if empty:
        confirm.append(f"Panels with no device linked: {sc.short_tags(empty)}.")
    for x in links:  # a link to an option belongs to that option
        if nodes[x["to"]]["status"] in ("optional", "conditional"):
            x["status"] = nodes[x["to"]]["status"]
    lost = [t for t, n in nodes.items() if "system" in n and "system" in nodes[up(nodes, links, t)]]
    if lost:
        confirm.append(f"These devices read each other and never reach a panel, so they are not drawn with one. Correct 'reads': {sc.short_tags(lost)}.")
    # The same count as in the IO summary and solution document: the base scope, by the panel of each device
    drawn = {t for t in nodes if "system" in nodes[t]}
    signals = sc.panel_counts({**data, "devices": [d for d in devices if sc.in_base(d)],
                               "points": [p for p in data["points"] if p.get("device") in drawn and nodes[p["device"]]["status"] not in ("optional", "conditional") and p not in unsafe]})
    loads = {g["panel"] if g["panel"] != "UNASSIGNED" else "Panel to be chosen": g for g in en.gateways(base)}
    return {"nodes": nodes, "loads": loads, "spare": sc.spare_percent(data), "links": links, "confirm": confirm, "left_out": left_out, "signals": signals, "assets": assets,
            "example": bool(data["project"].get("example")), "site": data["project"].get("site") or data["project"].get("name") or ""}


def up(nodes, links, tag):
    """The controller or gateway that a device reaches in the end."""
    seen = set()
    while tag not in seen and nodes[tag]["band"] in BANDS[5:7]:
        seen.add(tag)
        tag = next((x["to"] for x in links if x["from"] == tag), tag)
    return tag


# ---------------------------------------------------------------- drawing

PLAIN = str.maketrans({"\u00d7": "x", "\u2013": "-", "\u2014": "-", "\u2192": "->", "\u2265": ">=", "\u2264": "<=", "\u03a9": "ohm", "\u2126": "ohm",
                       "\u00b5": "u", "\u03bc": "u", "\u2022": "-", "\u00d8": "dia. ", "\u00f8": "o", "\u0394": "delta "})


def plain(text):
    """The built-in font of Pillow lacks many signs, so a PNG shows m\u00b3 as m3. The SVG keeps the text as it is."""
    text = unicodedata.normalize("NFKD", str(text).translate(PLAIN))
    return "".join(c for c in text if not unicodedata.combining(c))


class Canvas:
    """Records boxes, lines and text once, and writes them as PNG or SVG."""

    def __init__(self, title, width=WIDTH):
        self.title, self.w, self.h, self.ops, self.fonts = title, width, 0, [], {}

    def font(self, size):
        if size not in self.fonts:
            from PIL import ImageFont
            try:
                self.fonts[size] = ImageFont.load_default(size)
            except TypeError:  # Pillow before 10.1 has one small font only
                self.fonts[size] = ImageFont.load_default()
        return self.fonts[size]

    def wrap(self, text, style, width, most=3):
        """Lines that fit, with a little room because the SVG may use another font."""
        font, out = self.font(SIZES[style][0]), [""]
        for word in str(text).split():
            while font.getlength(word) > width * 0.94:  # one word wider than the box
                cut = next(i for i in range(len(word), 0, -1) if i == 1 or font.getlength(word[:i]) <= width * 0.94)
                out, word = out + [word[:cut]], word[cut:]
            if font.getlength(f"{out[-1]} {word}") <= width * 0.94 or not out[-1]:
                out[-1] = f"{out[-1]} {word}".strip()
            else:
                out.append(word)
        out = [x for x in out if x]
        return out if len(out) <= most else [*out[:most - 1], out[most - 1].rstrip(" ,;")[:-2] + "..."]

    def content(self, node_lines, width, most=3):
        """[(line, style)] after wrapping, and the height that a box needs."""
        rows = [(t, s) for text, s in node_lines if text for t in self.wrap(text, s, width - 24, most)]
        return rows, sum(SIZES[s][1] for _, s in rows) + 16

    def text(self, x, y, text, style="body", colour="1D252C"):
        self.ops.append(("text", x, y, str(text), SIZES[style][0], colour))

    def rect(self, x, y, w, h, line, fill, dashed=False):
        self.ops.append(("rect", x, y, w, h, line, fill, dashed))
        self.h = max(self.h, y + h + PAD)

    def box(self, x, y, w, h, node_lines, status, most=3):
        label, colour, fill, dashed = LOOK[status]
        self.rect(x, y, w, h, colour, fill, dashed)
        rows, need = self.content([(label.upper(), "badge"), *node_lines], w, most)
        top = y + 8 + max(0, (h - need) // 2)
        for text, style in rows:
            self.text(x + 12, top, text, style, colour if style == "badge" else "1D252C")
            top += SIZES[style][1]

    def arrow(self, points, dashed=False, both=False, colour="4F5963"):
        self.ops.append(("arrow", points, dashed, both, colour))

    def legend(self, statuses, both):
        """Only what this drawing uses, so that the reader learns nothing in vain."""
        x, y = PAD, self.h
        self.h += 36
        for s in [k for k in LOOK if k in statuses]:
            label, colour, fill, dashed = LOOK[s]
            self.rect(x, y + 4, 26, 16, colour, fill, dashed)
            self.text(x + 34, y + 2, label)
            x += 34 + int(self.font(17).getlength(label) * 1.1) + 26
        if any(op[0] == "arrow" for op in self.ops):
            for label, two in (("Data", False), *((("Data and commands", True),) if both else ())):
                self.arrow([(x, y + 12), (x + 44, y + 12)], both=two)
                self.text(x + 54, y + 2, label)
                x += 54 + int(self.font(17).getlength(label) * 1.1) + 26
        self.h = y + 36

    def png(self, scale=2):
        """(PNG stream, (width, height) in drawing units)."""
        from PIL import Image, ImageDraw
        im = Image.new("RGB", (self.w * scale, int(self.h) * scale), "white")
        d = ImageDraw.Draw(im)

        def line(a, b, colour, wide, dashed):
            if not dashed:
                return d.line([a, b], fill=colour, width=wide)
            length = max(abs(b[0] - a[0]), abs(b[1] - a[1])) or 1  # every line is straight across or down
            step = 9 * scale
            for i in range(0, int(length), step * 2 - 4 * scale):
                e = min(i + step, length)
                d.line([(a[0] + (b[0] - a[0]) * i / length, a[1] + (b[1] - a[1]) * i / length),
                        (a[0] + (b[0] - a[0]) * e / length, a[1] + (b[1] - a[1]) * e / length)], fill=colour, width=wide)
        for op in self.ops:
            if op[0] == "rect":
                x, y, w, h = (int(v * scale) for v in op[1:5])
                line_, fill, dashed = f"#{op[5]}", f"#{op[6]}", op[7]
                d.rectangle([x, y, x + w, y + h], fill=fill, outline=None if dashed else line_, width=2 * scale)
                if dashed:
                    for a, b in (((x, y), (x + w, y)), ((x + w, y), (x + w, y + h)), ((x, y + h), (x + w, y + h)), ((x, y), (x, y + h))):
                        line(a, b, line_, 2 * scale, True)
            elif op[0] == "text":
                d.text((op[1] * scale, op[2] * scale), plain(op[3]), fill=f"#{op[5]}", font=self.font(op[4] * scale))
            else:
                pts, colour = [(x * scale, y * scale) for x, y in op[1]], f"#{op[4]}"
                for a, b in zip(pts, pts[1:]):
                    line(a, b, colour, 2 * scale, op[2])
                for head in self.heads(op):
                    d.polygon([(x * scale, y * scale) for x, y in head], fill=colour)
        out = io.BytesIO()
        im.quantize(128).save(out, "PNG", optimize=True)
        out.seek(0)
        return out, (self.w, int(self.h))

    @staticmethod
    def heads(op):
        """Arrow heads as triangles: at the end, and at the start too when commands go back."""
        out = []
        if op[3] is None:  # part of a longer line
            return out
        for a, b in [(op[1][-2], op[1][-1])] + ([(op[1][1], op[1][0])] if op[3] else []):
            dx, dy = (b[0] > a[0]) - (b[0] < a[0]), (b[1] > a[1]) - (b[1] < a[1])
            out.append([b, (b[0] - 11 * dx - 6 * dy, b[1] - 11 * dy - 6 * dx), (b[0] - 11 * dx + 6 * dy, b[1] - 11 * dy + 6 * dx)])
        return out

    def svg(self):
        e = html.escape
        out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {int(self.h)}" role="img" aria-label="{e(self.title)}" '
               'font-family="Segoe UI, Helvetica, Arial, sans-serif">', f"<title>{e(self.title)}</title>", '<rect width="100%" height="100%" fill="#fff"/>']
        for op in self.ops:
            if op[0] == "rect":
                dash = ' stroke-dasharray="9 5"' if op[7] else ""
                out.append(f'<rect x="{op[1]:g}" y="{op[2]:g}" width="{op[3]:g}" height="{op[4]:g}" fill="#{op[6]}" stroke="#{op[5]}" stroke-width="2"{dash}/>')
            elif op[0] == "text":
                out.append(f'<text x="{op[1]:g}" y="{op[2] + op[4] * 0.86:g}" font-size="{op[4]}" fill="#{op[5]}">{e(op[3])}</text>')
            else:
                dash = ' stroke-dasharray="9 5"' if op[2] else ""
                out.append(f'<polyline points="{" ".join(f"{x:g},{y:g}" for x, y in op[1])}" fill="none" stroke="#{op[4]}" stroke-width="2"{dash}/>')
                out += [f'<polygon points="{" ".join(f"{x:g},{y:g}" for x, y in h)}" fill="#{op[4]}"/>' for h in self.heads(op)]
        return "\n".join([*out, "</svg>"])


def label(node):
    return node["tag"] if not node["name"] or node["name"] == node["tag"] or node["tag"] in node["name"] and node.get("implied") else f"{node['tag']}  {node['name']}"


def title_of(node):
    return node["name"] if node.get("implied") and node["name"] else label(node)


def plural(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


def groups(model, tags, most=MANY, via=None):
    """Devices of one kind, status and link become one box: [(title, tags, link, status, control)]."""
    link = {x["from"]: x for x in model["links"] if x["from"] in tags}

    def collect(by_kind):
        out = {}
        for t in tags:
            n, x = model["nodes"][t], link[t]
            kind = n["name"] if by_kind else f"{SYSTEMS[n['system']]} device"
            how = x["link"] + (f", through {x['to']}" if via and x["to"] != via else "")
            out.setdefault((n["system"], kind, how, n["status"], x["control"]), []).append(t)
        return out
    found = collect(True)
    if len(found) > most:
        found = collect(False)
    order = list(sc.SYSTEMS)
    return [(kind, t, how, status, control) for (system, kind, how, status, control), t in sorted(found.items(), key=lambda kv: order.index(kv[0][0]))]


def group_lines(model, title, tags, how):
    swaps = [model["nodes"][t].get("replaces") for t in tags if model["nodes"][t].get("replaces")]
    optional = model["nodes"][tags[0]]["status"] in ("optional", "conditional")
    return [(f"{len(tags)} x {title}" if len(tags) > 1 else title, "title"), (sc.short_tags(tags, 4), "body"), (how, "body"),
            (f"{'Would replace' if optional else 'Replaces'} {sc.short_tags(swaps, 3)}" if swaps else "", "body")]


def summary(links, most=4):
    """'Modbus RTU (15), LoRaWAN (2)'"""
    count = {}
    for x in links:
        count[x["link"]] = count.get(x["link"], 0) + 1
    rows = sorted(count.items(), key=lambda kv: -kv[1])
    return ", ".join(f"{k} ({v})" if len(links) > 1 else k for k, v in rows[:most]) + (f" and {len(rows) - most} more" if len(rows) > most else "")


def draw_overview(model, colour):
    """All layers on one page, from the equipment up to the dashboards."""
    nodes, links = model["nodes"], model["links"]
    c = Canvas("System overview")
    bands = {b: [] for b in BANDS}
    for band in BANDS[:6]:
        here = [n for n in nodes.values() if n["band"] == band]
        if len(here) > 12:
            kinds = {}
            for n in here:
                kinds.setdefault((n["name"] or n["tag"], n["status"]), []).append(n["tag"])
            if len(kinds) > 12:
                kinds = {}
                for n in here:
                    kinds.setdefault((band, n["status"]), []).append(n["tag"])
            bands[band] = [([(f"{len(t)} x {name}", "title"), (sc.short_tags(t, 4), "body")], s) for (name, s), t in kinds.items()]
        else:
            bands[band] = [([(title_of(n), "title"), (n["text"], "body")], n["status"]) for n in here]
    field = {}
    for n in nodes.values():
        if n["band"] == "Field devices":
            field.setdefault((n["system"], n["status"]), []).append(n)
    order = list(sc.SYSTEMS)
    for (system, status), rows in sorted(field.items(), key=lambda kv: (order.index(kv[0][0]), list(LOOK).index(kv[0][1]))):
        kinds = {}
        for n in rows:
            kinds[n["name"]] = kinds.get(n["name"], 0) + 1
        top = sorted(kinds.items(), key=lambda kv: -kv[1])
        text = "; ".join(f"{v} {k}" for k, v in top[:3]) + (f"; {len(top) - 3} more kinds" if len(top) > 3 else "")
        bands["Field devices"].append(([(f"{SYSTEMS[system]}: {len(rows)}", "title"), (text, "body")], status))
    hosts = {}
    for t in dict.fromkeys(n.get("asset") for n in nodes.values() if n.get("asset") in model["assets"]):
        a = model["assets"][t]
        hosts.setdefault(a.get("system") or "other", []).append(t)
    for system in [s for s in order if s in hosts]:
        bands["Equipment"].append(([(f"{SYSTEMS[system]}: {len(hosts[system])}", "title"), (sc.short_tags(hosts[system], 4), "body")], None))
    shown = [b for b in BANDS if bands[b]]
    y, left, used = PAD, 190, set()
    for i, band in enumerate(shown):
        rows = [bands[band][k:k + 4] for k in range(0, len(bands[band]), 4)]
        top, boxes, wide = y, [], WIDTH - left - PAD * 2 - 12
        inner = y + 12
        for row in rows:
            w = min(460, (wide - GAP * (len(row) - 1)) // len(row))
            high = max(c.content([("X", "badge")] * bool(s) + text, w, 5)[1] for text, s in row)
            boxes += [(left + PAD + k * (w + GAP), inner, w, high, text, s) for k, (text, s) in enumerate(row)]
            inner += high + 12
        c.rect(PAD, top, WIDTH - PAD * 2, inner - top, "C9D1D8", "FAFBFC")
        c.rect(PAD, top, left - 30, inner - top, colour, colour)
        name = c.wrap(band, "title", left - 54)
        for k, t in enumerate(name):
            c.text(PAD + 12, top + (inner - top) // 2 - 13 * len(name) + 25 * k, t, "title", "FFFFFF")
        for x, by, w, h, text, s in boxes:
            if s:
                used.add(s)
                c.box(x, by, w, h, text, s, 5)
            else:  # equipment has no status of its own in the survey
                c.rect(x, by, w, h, "8A949D", "FFFFFF")
                ty = by + 8
                for t, st in c.content(text, w, 5)[0]:
                    c.text(x + 12, ty, t, st)
                    ty += SIZES[st][1]
        y = inner
        if i < len(shown) - 1:
            below = shown[i + 1]
            line = BANDS.index(below)  # every link that crosses this gap upwards
            crossing = [x for x in links if BANDS.index(nodes[x["from"]]["band"]) >= line > BANDS.index(nodes[x["to"]]["band"])]
            c.arrow([(left + 60, y + 46), (left + 60, y + 2)], both=any(x["control"] for x in crossing))
            words = "Measured or operated at the equipment" if below == "Equipment" else summary(crossing)
            said = c.wrap(words, "body", WIDTH - left - 130, 2)
            for k, t in enumerate(said):
                c.text(left + 84, y + (4 if len(said) > 1 else 14) + 20 * k, t)
            y += 48
    c.h = y + 14
    c.legend(used, any(x["control"] for x in links))
    return c


def draw_field(model, colour):
    """Every kind of device, its link and the panel that reads it. Long lists run over several pages."""
    nodes, links = model["nodes"], model["links"]
    into = {}
    for x in links:
        if nodes[x["from"]]["band"] in BANDS[5:7]:
            into.setdefault(x["to"], []).append(x)
    device = {t for t, n in nodes.items() if "system" in n}
    roots = [t for t, n in nodes.items() if t not in device and any(x["from"] in device for x in into.get(t, []))]
    middle = any(t in device for t in into)
    a_w, b_w, gap = (440, 280, 70) if middle else (620, 0, 0)
    c_x = PAD + a_w + gap + b_w + (80 if middle else 120)
    c_w = WIDTH - PAD - c_x
    probe = Canvas("")
    blocks = []  # (root, [(converter or None, [(lines, status, control, height)])])
    for r in roots:
        parts = []
        direct = [x["from"] for x in into[r] if x["from"] in device]
        for conv in [t for t in direct if t in into]:
            behind, todo = [], [conv]
            while todo:  # a converter behind a converter shows its meters here too
                for t in [x["from"] for x in into.get(todo.pop(), []) if x["from"] in device and x["from"] not in behind]:
                    behind.append(t)
                    todo.append(t)
            rows = groups(model, behind, via=conv)
            parts.append((conv, rows))
        rest = [t for t in direct if t not in into]
        if rest:
            parts.append((None, groups(model, rest)))
        rows = [(conv, group_lines(model, *g[:3]), g[3], g[4]) for conv, gs in parts for g in gs]
        blocks.append((r, [(*row, probe.content([("X", "badge"), *row[1]], a_w)[1]) for row in rows]))

    def load(r):
        g = model["loads"].get(r)
        if not g or not g["devices"]:
            return []
        ports = [(g["serial_ports"], "RS-485 port"), (g["ip_devices"], "IP device"), (g["radio_devices"], "radio device")]
        return [(f"Network load: {plural(g['devices'], 'device')}, " + (f"{plural(g['points_with_spare'], 'point')} with {model['spare']:g}% spare" if g["points"] else "points not listed yet"), "body"),
                ("Carries: " + ", ".join(plural(v, word) for v, word in ports if v) if any(v for v, _ in ports) else "", "body")]

    def root_lines(r, more):
        n, sig = nodes[r], model["signals"].get(r) or {}
        out = next((x for x in links if x["from"] == r), None)
        return [(title_of(n) + (" (continued)" if more else ""), "title"), (n["text"], "body"),
                ("Signals: " + ", ".join(f"{k} {v}" for k, v in sig.items() if v) if any(sig.values()) else "", "body"), *load(r),
                (f"Reports to {title_of(nodes[out['to']])}" + (" (to confirm)" if out["status"] == "confirm" else "") if out else "", "body")]

    def conv_lines(t):
        n, x = nodes[t], next(x for x in links if x["from"] == t)
        return [(label(n), "title"), (x["link"], "body")]

    pages, c, y = [], None, 0
    for r, rows in blocks:
        i = 0
        while i < len(rows):
            need = max(probe.content([("X", "badge"), *root_lines(r, i > 0)], c_w)[1], rows[i][4])
            if c is None or y + need > PAGE_H - 60:
                c, y = Canvas("Field devices and communication"), PAD
                pages.append([c, set(), False])
            top, first = y, i
            while i < len(rows) and (i == first or y + rows[i][4] <= PAGE_H - 60):
                conv, start = rows[i][0], y
                tall = 0
                while i < len(rows) and rows[i][0] == conv and (y == start or y + rows[i][4] <= PAGE_H - 60):
                    _, lines, status, control, h = rows[i]
                    c.box(PAD, y, a_w, h, lines, status)
                    pages[-1][1].add(status)
                    pages[-1][2] |= control
                    c.arrow([(PAD + a_w, y + h // 2), ((PAD + a_w + gap if conv else c_x) - 2, y + h // 2)], status not in ("existing", "proposed", "replacement"), control)
                    y += h + 12
                    tall += h + 12
                    i += 1
                if conv:
                    lines, status = conv_lines(conv), nodes[conv]["status"]
                    h = max(tall - 12, probe.content([("X", "badge"), *lines], b_w)[1])
                    c.box(PAD + a_w + gap, start, b_w, h, lines, status)
                    pages[-1][1].add(status)
                    x = next(x for x in links if x["from"] == conv)
                    c.arrow([(PAD + a_w + gap + b_w, start + h // 2), (c_x - 2, start + h // 2)], status not in ("existing", "proposed", "replacement"), x["control"])
                    y = max(y, start + h + 12)
            h = max(y - 12 - top, probe.content([("X", "badge"), *root_lines(r, first > 0)], c_w)[1])
            c.box(c_x, top, c_w, h, root_lines(r, first > 0), nodes[r]["status"])
            pages[-1][1].add(nodes[r]["status"])
            y = top + h + 30
    for k, (c, used, both) in enumerate(pages):
        c.legend(used, both)
        if len(pages) > 1:
            c.title += f", part {k + 1} of {len(pages)}"
    return [p[0] for p in pages]


def draw_network(model, colour):
    """From the panels to the dashboards, with each recorded switch, router, server and cloud service."""
    nodes = dict(model["nodes"])
    links = [x for x in model["links"] if "system" not in nodes[x["from"]]]
    alias = {}
    for by_name in (True, False):  # equal panels with the same links become one box on a large site
        merged = {}
        for t, n in nodes.items():
            if "system" not in n and n["band"] in BANDS[4:6] and alias.get(t, t) == t:
                ways = tuple(sorted({(x["from"] == t, x["to"] if x["from"] == t else x["from"], x["link"]) for x in links if t in (x["from"], x["to"])}))
                merged.setdefault((n["status"], ways, (n["name"], n["text"]) if by_name else None), []).append(t)
        if sum(len(v) for v in merged.values()) <= 8:
            break
        for (status, _, same), tags in merged.items():
            if len(tags) > 1:
                every = [t for t in nodes if alias.get(t, t) in tags]
                alias.update({t: tags[0] for t in every})
                nodes[tags[0]] = {**nodes[tags[0]], "title": f"{len(every)} x {same[0] or 'Panel'}" if same else f"{len(every)} panels",
                                  "text": "; ".join(filter(None, (sc.short_tags(every, 4), same[1] if same else "")))}
    seen, kept = set(), []
    for x in links:
        x = {**x, "from": alias.get(x["from"], x["from"]), "to": alias.get(x["to"], x["to"])}
        if (x["from"], x["to"], x["link"]) not in seen:
            seen.add((x["from"], x["to"], x["link"]))
            kept.append(x)
    links = kept
    here = [t for t in nodes if any(t in (x["from"], x["to"]) for x in links)]
    if not here:
        return None
    depth = dict.fromkeys(here, 0)
    for _ in here:  # longest way from the field; the survey check refuses loops
        for x in links:
            depth[x["to"]] = max(depth[x["to"]], depth[x["from"]] + 1)
    last = max(depth.values())
    if last > len(here):
        return None
    # A link that skips a column gets an empty slot there, so that no line runs behind a box
    cols, hops = [[] for _ in range(last + 1)], []
    for t in here:
        cols[depth[t]].append(t)
    for k, x in enumerate(links):
        way = [x["from"]]
        for d in range(depth[x["from"]] + 1, depth[x["to"]]):
            way.append((k, d))
            cols[d].append((k, d))
        way.append(x["to"])
        hops += [(a, b, x, i == len(way) - 2) for i, (a, b) in enumerate(zip(way, way[1:]))]
    place = {t: i for i, t in enumerate(cols[0])}
    for col in cols[1:]:
        def middle(t):
            src = [place[a] for a, b, *_ in hops if b == t]
            return sum(src) / len(src) if src else 0
        col.sort(key=middle)
        place.update({t: i for i, t in enumerate(col)})
    gap = 64
    width = max(WIDTH, PAD * 2 + (last + 1) * 190 + last * gap)
    w = min(330, (width - PAD * 2 - last * gap) // (last + 1))
    c = Canvas("Network and platform", PAD * 2 + (last + 1) * w + last * gap)

    def lines(t):
        n = nodes[t]
        ways = list(dict.fromkeys(x["link"] for x in links if x["from"] == t and x["link"] != OPEN))
        return [(n.get("title") or title_of(n), "title"), (n["text"], "body"), (f"Sends by {', '.join(ways)}" if ways and n["text"] != f"Protocol: {ways[0]}" else "", "body")]
    high = {t: 30 if isinstance(t, tuple) else c.content([("X", "badge"), *lines(t)], w, 5)[1] for col in cols for t in col}
    total = max(sum(high[t] + 22 for t in col) for col in cols)
    at = {}
    for i, col in enumerate(cols):
        y = PAD + (total - sum(high[t] + 22 for t in col)) // 2
        for t in col:
            at[t] = (PAD + i * (w + gap), y + 11)
            y += high[t] + 22
    for a, b, x, end in hops:
        (x1, y1), (x2, y2) = at[a], at[b]
        ya, yb = y1 + high[a] // 2, y2 + high[b] // 2
        if end and abs(ya - yb) < 12:
            yb = ya  # no small steps in a line
        col = cols[[b in k for k in cols].index(True)]
        turn = x2 - gap + 14 + (gap - 30) * (col.index(b) + 1) // (len(col) + 1)
        start = x1 if isinstance(a, tuple) else x1 + w  # an empty slot is crossed from edge to edge
        path = [(start, ya), (turn, ya), (turn, yb), (x2 - 2 if end else x2, yb)]
        path = [p for i, p in enumerate(path) if i == 0 or p != path[i - 1]]
        dashed = x["status"] not in ("existing", "proposed", "replacement")
        c.arrow(path, dashed, None if isinstance(b, tuple) else False)
    for t, (x, y) in at.items():
        if not isinstance(t, tuple):
            c.box(x, y, w, high[t], lines(t), nodes[t]["status"], 5)
    c.h = PAD + total + 14
    c.legend({nodes[t]["status"] for t in here}, False)
    return c


def drawings(model, colour="1F3A4D"):
    """[(file name, Canvas, what it shows)], or an empty list when there is nothing to connect."""
    if not any("system" in n or n["band"] in BANDS[4:6] for n in model["nodes"].values()):
        return []
    out = [(FILES[0], draw_overview(model, colour), "All layers, from the equipment at the bottom to the dashboards at the top.")]
    net = draw_network(model, colour)
    if net:
        out.append((FILES[1], net, "How the panels reach the platform and its users."))
    fields = draw_field(model, colour)
    for i, c in enumerate(fields):
        out.append((FILES[2] + (f"-{i + 1}" if len(fields) > 1 else ""), c, "Each kind of device, its link and the panel that reads it."))
    return out


def gateway_loads(model):
    """Rows for a table of what each panel has to carry, from the same calculation as the IO summary and the BOM."""
    return [[title_of(model["nodes"][t]) if t in model["nodes"] else t, g["devices"], g["points"] or "Not listed", g["points_with_spare"] or "Not listed", g["serial_ports"], g["ip_devices"], g["radio_devices"],
             "; ".join(f"{p}: {state.lower()}" for p, state in g["protocols"].items()) or "None"] for t, g in model["loads"].items() if g["devices"]]


def connections(model):
    """Rows for a connection table: from, to, link, cable, direction, status."""
    out, grouped = [], {}
    for x in model["links"]:
        n = model["nodes"][x["from"]]
        key = (n["name"] if "system" in n else label(n), x["to"], x["link"], x["cable"], x["control"], x["status"], "system" in n)
        grouped.setdefault(key, []).append(x["from"])
    for (name, to, how, cable, control, status, device), tags in grouped.items():
        target = model["nodes"][to]
        out.append([f"{sc.compress_tags(tags)}  {name}" if device else title_of(model["nodes"][tags[0]]), len(tags), title_of(target), how, cable or "Not recorded",
                    "Data and commands" if control else "Data", LOOK[status][0]])
    return out
