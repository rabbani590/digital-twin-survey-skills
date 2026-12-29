"""What the photo scripts share: the photo list, the confidence of a value and the checks on a rating plate."""
import csv
import json
import pathlib
import re

COLUMNS = ("file", "original", "id", "taken", "group", "quality", "same_as", "shows", "tag", "name", "type", "system", "floor", "zone", "make", "model", "serial",
           "rating", "reading", "display", "output", "confidence", "checked", "unclear", "finding", "priority", "private", "caption", "made_tag")
FIELDS = ("tag", "type", "make", "model", "serial", "rating", "reading")  # values that carry a confidence
PRINTED = FIELDS[2:]
LEVELS = ("low", "medium", "high")
TYPES = json.loads((pathlib.Path(__file__).resolve().parent.parent / "assets" / "equipment-types.json").read_text(encoding="utf-8"))


def read(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [{k: (v or "").strip() for k, v in r.items() if k} for r in csv.DictReader(f)]


def write(path, rows):
    extra = dict.fromkeys(k for r in rows for k in r if k not in COLUMNS)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, [*COLUMNS, *extra], restval="")
        w.writeheader()
        w.writerows(rows)


def yes(text):
    return str(text or "").lower() in ("yes", "y", "true", "1")


def words(text):
    return re.sub(r"[\W_]+", "", str(text or "")).lower()


def parts(text):
    """'model: last digit; serial' becomes {'model': 'last digit', 'serial': ''}. Text about no known field is under ''."""
    out = {}
    for piece in re.split(r"[;\n]", str(text or "")):
        m = re.match(r"\s*(\w+)\s*(?:[:=]\s*(.*))?$", piece.strip(), re.S)
        key = m[1].lower() if m and m[1].lower() in FIELDS else ""
        value = (m[2] or "") if key else piece.strip()
        if key or value:
            out[key] = "; ".join(x for x in (out.get(key), value.strip()) if x)
    return out


def join(found):
    return "; ".join((f"{k}: {v}" if v else k) if k else v for k, v in found.items())


def stated(row):
    """({field: level}, [mistakes]) from the confidence column: 'high', or 'high; model=low'."""
    out, bad = {}, []
    for piece in re.split(r"[;,\n]", row.get("confidence", "")):
        piece = piece.strip().lower()
        if not piece:
            continue
        field, _, level = piece.rpartition("=") if "=" in piece else piece.rpartition(":")
        field, level = field.strip(), level.strip()
        if level not in LEVELS or field and field not in FIELDS:
            bad.append(piece)
        else:
            out[field] = level
    return {f: out.get(f, out.get("")) for f in FIELDS}, bad


NUMBER = r"\d[\d.,]*"


def number(text):
    text = text.strip(".,")
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", text):
        return float(text.replace(",", ""))
    text = text.replace(",", ".")
    return float(text) if text.count(".") < 2 else None


def amounts(text, unit):
    """Every number written before a unit. '400/690 V' gives 400 and 690."""
    out = []
    for m in re.finditer(rf"({NUMBER}(?:\s*[/-]\s*{NUMBER})*)\s*(?:{unit})(?![A-Za-z])", text, re.I):
        out += [n for n in (number(x) for x in re.findall(NUMBER, m[1])) if n]
    return out


def rating_doubts(text):
    """Sentences on a rating whose own numbers do not fit together. An empty list means no contradiction was found, not that it is right."""
    text = str(text or "")
    out = []
    if not re.search(r"\d", text):
        return out
    kw, hp, kva = amounts(text, "kW"), amounts(text, "B?HP"), amounts(text, "kVA")
    volts = amounts(text, r"V(?:\s?AC)?") + [1000 * v for v in amounts(text, "kV")]
    amps = amounts(text, "A|Amps?")
    direct = re.search(r"\bdc\b|\d\s?vdc", text, re.I)
    m = re.search(r"(?:cos\s*[φϕ]|cos ?phi|\bp\.?f\.?)\s*[:=]?\s*([01]?[.,]\d+)", text, re.I)
    pf = number("0" + m[1] if m[1][0] in ".," else m[1]) if m else None
    single = re.search(r"\b1\s?(?:ph|phase|~|ø)|single[- ]phase", text, re.I)
    three = re.search(r"\b3\s?(?:ph|phase|~|ø)|three[- ]phase", text, re.I)
    pairs = [k * v * a / 1000 for v in volts for a in amps for k in ((1,) if single else (1.732,) if three or v > 300 else (1, 1.732))]
    if pairs and not direct:
        if len(set(kw)) == 1:
            low, high = (0.5 * pf, 1.05 * pf) if pf else (0.3, 1.05)
            if not any(low <= kw[0] / p <= high for p in pairs):
                out.append(f"{kw[0]:g} kW does not fit the volts and amps, which allow about {low * min(pairs):.3g} to {high * max(pairs):.3g} kW")
        if len(set(kva)) == 1 and not kw and not any(0.9 <= kva[0] / p <= 1.1 for p in pairs):
            out.append(f"{kva[0]:g} kVA does not fit the volts and amps, which give about {max(pairs):.3g} kVA")
    if len(set(kw)) == len(set(hp)) == 1 and not 0.7 <= kw[0] / hp[0] <= 0.8:
        out.append(f"{kw[0]:g} kW and {hp[0]:g} HP are not the same power")
    rpm, hz = amounts(text, r"rpm|r/min|min-1"), amounts(text, "Hz")
    if (kw or hp) and len(set(rpm)) == 1 and hz and not any(0.88 <= rpm[0] / (120 * f / p) <= 1.002 for f in hz for p in range(2, 13, 2)):
        out.append(f"{rpm[0]:g} rpm is not a usual motor speed at {'/'.join(f'{f:g}' for f in hz)} Hz")
    return out


def judge(row, field):
    """(level, [reasons]) for one value. Only a person's check or a clear statement gives 'high'; a doubt can only lower it."""
    value = row.get(field, "")
    if field in parts(row.get("checked")):
        return "high", ["checked by a person"]
    level = stated(row)[0][field]
    reasons = [] if level in (None, "high") else [f"read with {level} confidence"]
    rank = LEVELS.index(level or "medium")
    if not level:
        reasons.append("confidence not stated")

    def cap(at, why):
        nonlocal rank
        rank = min(rank, at)
        reasons.append(why)

    if re.search(r"[?*\u2026]|_{2,}", value):
        cap(0, "part of the value is not readable")
    if field in parts(row.get("unclear")):
        cap(1, f"partly unclear: {parts(row['unclear'])[field] or 'see photo'}")
    if field in PRINTED:
        poor = [w for w in ("dark", "washed out", "maybe blurred", "small") if w in row.get("quality", "")]
        if poor:
            cap(1, f"photo is {', '.join(poor)}")
    if field == "rating":
        for doubt in rating_doubts(value):
            cap(0, doubt)
    if field in ("rating", "reading") and re.fullmatch(r"[\d.,\s]+", value):
        cap(1, "no unit")
    return LEVELS[rank], reasons


def resolve(rows):
    """{row number: row number of the photo it repeats} from same_as, and [mistakes]. Row numbers count from 0."""
    names, out, bad = {}, {}, []
    for i, r in enumerate(rows):
        for n in (r.get("file"), pathlib.PurePosixPath(r.get("file", "")).name, r.get("original")):
            if n:
                names.setdefault(n, i)
    for i, r in enumerate(rows):
        want = r.get("same_as")
        if not want:
            continue
        j, steps = names.get(want), 0
        while j is not None and rows[j].get("same_as") and steps <= len(rows):
            j, steps = names.get(rows[j]["same_as"]), steps + 1
        if j is None:
            bad.append(f"row {i + 2}: same_as '{want}' is not a photo in the list")
        elif steps > len(rows) or rows[j].get("file") == r.get("file"):
            bad.append(f"row {i + 2}: same_as points back to the same photo")
        else:
            out[i] = j
    return out, bad
