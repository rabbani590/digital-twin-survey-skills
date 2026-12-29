"""What the document scripts share: the list of values, units, and the check of a value against its source."""
import csv
import json
import re

import survey_common as sc

COLUMNS = ("kind", "item", "field", "value", "unit", "file", "place", "method", "quote", "confidence", "checked", "unclear")
LEVELS = ("low", "medium", "high")
METHODS = ("text", "table", "cad", "drawing", "handwritten", "told")
BY_EYE = ("drawing", "handwritten")
PLACED = {"x": "m", "y": "m", "z": "m"}
# {kind: {field: unit, or None for text}}. "" is a number without a unit
FIELDS = {
    "project": dict.fromkeys(("name", "number", "client", "site", "site_type", "site_subtype", "survey_date", "surveyor", "scope", "summary", "revision")),
    "design": {"water_demand_m3_day": "m³/day", "operating_days": "", "target_power_factor": "", "floor_area_m2": "m²", "spare_percent": "%", "cable_wastage_percent": "%"},
    "floor": {"name": None, "building": None, "elevation_m": "m", "height_m": "m"},
    "zone": {"name": None, "floor": None, "x": "m", "y": "m", "length_m": "m", "width_m": "m", "polygon": None},
    "asset": {**dict.fromkeys(("name", "system", "type", "zone", "fed_by", "make", "model", "serial", "rating", "medium", "condition", "group", "pipe_material", "rating_conditions", "integration", "notes")),
              **PLACED, "pipe_dn_mm": "DN", "breaker_a": "A", "phases": "", "airflow_m3h": "m³/h", **sc.ENGINEERING},
    "panel": {**dict.fromkeys(("name", "zone", "status", "spec", "protocol", "notes")), **PLACED},
    "device": {**dict.fromkeys(("description", "spec", "system", "asset", "zone", "status", "panel", "protocol", "purpose", "make", "model", "serial", "address", "notes")), **PLACED, "power_w": "W"},
    "point": dict.fromkeys(("device", "description", "signal", "unit", "range", "reading", "register")),
    "finding": dict.fromkeys(("system", "location", "observation", "evidence", "priority", "recommendation")),
    "gap": dict.fromkeys(("item", "why_it_matters", "action", "owner")),
    "consumption": {**dict.fromkeys(("name", "medium", "unit", "from", "to", "meter", "boundary", "side")), "quantity": "", "cost": ""}}
LISTS = {"floor": ("floors", "id"), "zone": ("zones", "id"), "asset": ("assets", "tag"), "panel": ("panels", "tag"), "device": ("devices", "tag"), "point": ("points", "tag"),
         "finding": ("findings", None), "gap": ("gaps", None), "consumption": ("consumption", "id")}
LENGTH = {"mm": 0.001, "cm": 0.01, "m": 1, "ft": 0.3048, "feet": 0.3048, "inch": 0.0254, "in": 0.0254}
UNITS = {
    "m": LENGTH, "mm": {k: v * 1000 for k, v in LENGTH.items()}, "m²": {"m2": 1, "sqm": 1, "sqft": 0.09290304, "ft2": 0.09290304},
    "m³": {"m3": 1, "cum": 1, "kl": 1, "l": 0.001, "ltr": 0.001, "litre": 0.001, "litres": 0.001, "liter": 0.001, "liters": 0.001},
    "m³/h": {"m3/h": 1, "m3/hr": 1, "cum/hr": 1, "cmh": 1, "lpm": 0.06, "l/min": 0.06, "lps": 3.6, "l/s": 3.6, "lph": 0.001, "l/h": 0.001, "kl/h": 1, "m3/day": 1 / 24, "kld": 1 / 24, "cfm": 1.699011},
    "m³/day": {"m3/day": 1, "kld": 1, "kl/day": 1, "lpd": 0.001, "l/day": 0.001, "m3/h": 24, "mld": 1000},
    "kW": {"kw": 1, "w": 0.001, "mw": 1000, "hp": 0.7457, "bhp": 0.7457, "tr": 3.517}, "W": {"w": 1, "kw": 1000}, "kVA": {"kva": 1, "mva": 1000}, "V": {"v": 1, "kv": 1000}, "A": {"a": 1, "amp": 1, "amps": 1},
    "h/day": {"h/day": 1, "h": 1, "hr": 1, "hrs": 1, "hours": 1, "hr/day": 1, "hrs/day": 1, "hours/day": 1, "min/day": 1 / 60}, "h": {"h": 1, "hr": 1, "hrs": 1, "hours": 1, "min": 1 / 60}, "%": {"%": 1, "percent": 1},
    "kg/m³": {"kg/m3": 1, "g/cm3": 1000}, "kJ/kg·K": {"kj/kgk": 1, "kcal/kgc": 4.187}}
HEAD = {"bar": 10.197, "kg/cm2": 10, "psi": 0.70307, "kpa": 0.10197, "mwc": 1, "mwg": 1}


def read(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [{c: (r.get(c) or "").strip() for c in COLUMNS} for r in csv.DictReader(f)]


def write(path, rows):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, COLUMNS, restval="", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def yes(text):
    return str(text or "").strip().lower() in ("yes", "y", "true", "1")


def squash(text):
    text = re.sub(r"[³]", "3", str(text or "")).replace("²", "2")
    return re.sub(r"[\W_]+", "", text).lower()


def number(text):
    text = str(text or "").strip()
    if re.fullmatch(r"-?\d{1,3}(,\d{2,3})*,\d{3}(\.\d+)?", text):  # 12,000 and 1,25,000
        text = text.replace(",", "")
    elif re.fullmatch(r"-?\d+,\d{1,2}", text):
        text = text.replace(",", ".")
    return float(text) if re.fullmatch(r"-?\d+(\.\d+)?", text) else None


def unit_key(text):
    text = str(text or "").replace("³", "3").replace("²", "2").replace("\u201d", '"').strip().lower()
    return {'"': "inch", "nb": "dn", "mm nb": "dn", "°c": "c", "deg c": "c", "°f": "f", "deg f": "f"}.get(text, re.sub(r"[\s·.]+", "", text))


def convert(field, unit, text, given):
    """(number in the unit of the field, None) or (None, what is wrong)."""
    v, g = number(text), unit_key(given)
    if v is None:
        return None, f"'{text}' is not one plain number"
    if unit == "":
        return v, None
    if not g:
        return None, "no unit is written"
    if unit == "DN":
        if g in ("dn", "mm"):
            return v, None
        dn = sc.INCH.get(v) if g in ("inch", "in") else None
        return (dn, None) if dn else (None, f"{text} {given} is not a nominal pipe size")
    if unit == "°C":
        return (v, None) if g == "c" else ((v - 32) / 1.8, None) if g == "f" else (None, f"unit '{given}' does not fit")
    if unit == "kW" and g == "tr" and "cooling" not in field:
        return None, "TR is cooling, not electrical power"
    factor = {unit_key(k): f for k, f in {**UNITS.get(unit, {}), **(HEAD if field.endswith("head_m") else {})}.items()}.get(g)
    return (float(f"{v * factor:.6g}"), None) if factor else (None, f"unit '{given}' does not fit {field}")


class Documents:
    def __init__(self, path):
        with open(path, encoding="utf-8") as f:
            self.rows = json.load(f)
        self.by = {}
        for d in self.rows:
            self.by.setdefault(d["file"].lower(), []).append(d)
            self.by[d["key"].lower()] = [d]

    def find(self, name):
        found = self.by.get(str(name).strip().lower()) or []
        return found[0] if len(found) == 1 else None


def holds(text, value):
    """A number must stand there as a whole: '2' is not in '42 m3/h'."""
    if number(value) is None:
        return squash(value) in squash(text)
    return bool(re.search(rf"(?<![\d.])(?<!\d,){re.escape(value.strip())}(?![\d]|[.,]\d)", str(text)))


def judge(row, docs):
    """(level, [reasons]). The script can only lower the reader's level. A person's check settles it."""
    if yes(row["checked"]):
        return "high", ["checked by a person"]
    said = row["confidence"].lower()
    rank, why = LEVELS.index(said) if said in LEVELS else 1, [] if said in LEVELS else ["confidence not stated"]
    if re.search(r"[?*\u2026]|_{2,}", row["value"]):
        rank, why = 0, why + ["part of the value is not readable"]
    if row["unclear"]:
        rank, why = min(rank, 1), why + [f"partly unclear: {row['unclear']}"]
    if row["method"] == "told":
        return LEVELS[rank], why
    if row["method"] in BY_EYE:
        return LEVELS[min(rank, 1)], why + ["read by eye, so a person must confirm it"]
    doc = docs.find(row["file"])
    text = doc["places"].get(row["place"]) if doc else None
    if text is None:
        return "low", why + [f"the place '{row['place']}' is not in the text of this file"]
    if squash(row["quote"] or row["value"]) not in squash(text):
        return "low", why + ["the quoted words are not at that place"]
    if not holds(row["quote"] or text, row["value"]):
        return "low", why + ["the value is not in the quoted words"]
    if row["method"] == "text" and not row["quote"] and number(row["value"]) is not None:
        rank, why = min(rank, 1), why + ["a number without quoted words may come from another line"]
    return LEVELS[rank], why


def mistakes(rows, docs):
    bad = []
    for i, r in enumerate(rows, 2):
        if r["kind"] not in FIELDS:
            bad.append(f"row {i}: kind must be one of {', '.join(FIELDS)}")
            continue
        if r["field"] not in FIELDS[r["kind"]]:
            bad.append(f"row {i}: '{r['field']}' is not a field of {r['kind']}")
        if r["kind"] not in ("project", "design") and not r["item"]:
            bad.append(f"row {i}: item is empty. Give the tag, or a number for a finding")
        if not r["value"]:
            bad.append(f"row {i}: value is empty")
        if r["method"] not in METHODS:
            bad.append(f"row {i}: method must be one of {', '.join(METHODS)}")
        elif r["method"] != "told" and not docs.find(r["file"]):
            bad.append(f"row {i}: file '{r['file']}' is not in documents.json, or is there twice (then use its key)")
        if r["confidence"].lower() not in ("", *LEVELS):
            bad.append(f"row {i}: confidence must be high, medium or low")
        if re.search(r"pass\s?word|\bpwd\b|passcode|\bpin\b", f"{r['value']} {r['quote']}", re.I):
            bad.append(f"row {i}: it holds a password. Take the row out")
    return bad
