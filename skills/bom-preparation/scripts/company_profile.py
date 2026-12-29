"""Company settings for the BOM: read, check and apply company-profile.json. Standard library only."""
import json
import pathlib
import re
import sys

import house_style
import survey_common as sc

KEYS = {"company", "currency", "spare_percent", "cable_wastage_percent", "module_channels", "cable_drum_m",
        "preferred_makes", "accessories", "columns", "labels_per_cable", "labour_norms", "coordination_percent", "hours_per_day", "controller_frames", "document", "models"}
NETWORK_KEYS = ("serial_ports", "max_devices", "max_comm_points", "protocols")
MODEL_KEYS = {"match", "make", "model", "source", "checked", "protocols", "dn", "power_w", "note"}
HOURS = ("mechanical", "instrument", "commissioning", "supervision")
ACCESSORY_KEYS = {"skip", "change", "add_per_device", "add_per_new_panel"}
ITEM_KEYS = ("category", "description", "spec", "qty", "unit", "note")
CHANGE_KEYS = {"category", "description", "spec", "note", "status"}
# field: (heading, width)
FIELDS = {"item": ("Item", 6), "category": ("Category", 20), "description": ("Description", 30), "spec": ("Specification", 32),
          "make": ("Make / model", 16), "qty": ("Qty", 8), "unit": ("Unit", 7), "unit_price": ("Unit price", 12),
          "amount": ("Amount", 13), "status": ("Status", 12), "basis": ("Quantity basis", 40), "note": ("Note", 40), "hold": ("Hold", 8), "blank": ("", 14)}
DEFAULT_COLUMNS = [f for f in FIELDS if f != "blank"]
NEEDED = ("description", "qty", "unit", "category", "unit_price", "amount", "status")  # the Summary sheet reads these


def load(path, categories, statuses, known):
    """Read and check the profile. 'known' holds the descriptions of all built-in accessories."""
    if path is None:
        return {}
    try:
        p = json.loads(pathlib.Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        sys.exit(f"Cannot read {path}: {e}")
    bad = []
    if not isinstance(p, dict):
        sys.exit(f"{path}: the top level must be an object")
    bad += [f"unknown setting '{k}' (use {', '.join(sorted(KEYS))})" for k in p if k not in KEYS]
    for k in ("spare_percent", "cable_wastage_percent", "cable_drum_m", "labels_per_cable", "coordination_percent", "hours_per_day"):
        if p.get(k) is not None and (not sc.is_num(p[k]) or p[k] < 0):
            bad.append(f"{k} must be zero or more")
    bad += house_style.problems(p.get("document") or {})
    mods = p.get("module_channels") or {}
    if not isinstance(mods, dict) or any(s not in sc.HARDWIRED or type(n) is not int or n < 1 for s, n in mods.items()):
        bad.append("module_channels must give whole numbers for AI, AO, DI or DO")
    for i, m in enumerate(listed(p, "preferred_makes", bad), 1):
        if not m.get("match") or not m.get("make"):
            bad.append(f"preferred_makes {i} needs match and make")
    for i, n in enumerate(listed(p, "labour_norms", bad), 1):
        hours = [n.get(k) for k in HOURS if n.get(k) is not None]
        if not n.get("match") or not hours or any(not sc.is_num(h) or h < 0 for h in hours) or set(n) - {"match", *HOURS}:
            bad.append(f"labour_norms {i} needs match and hours per point for one or more of {', '.join(HOURS)}")
        else:
            try:
                re.compile(str(n["match"]))
            except re.error as e:
                bad.append(f"labour_norms {i}: '{n['match']}' is not a valid pattern: {e}")
    for i, f in enumerate(listed(p, "controller_frames", bad), 1):
        parts = [f] + ([f["expansion"]] if isinstance(f.get("expansion"), dict) else [])
        if not f.get("name") or any(type(x.get(k, 0)) is not int or x.get(k, 0) < 0 for x in parts for k in (*sc.HARDWIRED, "universal", "max")):
            bad.append(f"controller_frames {i} needs a name, and whole numbers for AI, AO, DI, DO, universal and expansion")
        if any(f.get(k) is not None and (type(f[k]) is not int or f[k] < 0) for k in NETWORK_KEYS[:3]) or not isinstance(f.get("protocols", []), list):
            bad.append(f"controller_frames {i}: serial_ports, max_devices and max_comm_points must be whole numbers, and protocols a list")
        if type(f.get("universal_outputs", False)) is not bool:
            bad.append(f"controller_frames {i}: universal_outputs must be true or false")
    bad += model_problems(listed(p, "models", bad))
    acc = p.get("accessories") or {}
    if not isinstance(acc, dict):
        bad.append("accessories must be an object")
        acc = {}
    bad += [f"unknown accessories setting '{k}'" for k in acc if k not in ACCESSORY_KEYS]
    change = acc.get("change") or {}
    skip = acc.get("skip") or []
    if not isinstance(change, dict) or not all(isinstance(v, dict) for v in change.values()):
        bad.append("accessories.change must map a description to the new values")
        change = {}
    if not isinstance(skip, list):
        bad.append("accessories.skip must be a list")
        skip = []
    names = {n.lower() for n in known}
    for n in [*skip, *change]:
        if str(n).lower() not in names:
            bad.append(f"no accessory is called '{n}'. Names: {'; '.join(sorted(known))}")
    for n, v in change.items():
        bad += [f"change '{n}': cannot set '{k}' (use {', '.join(sorted(CHANGE_KEYS))})" for k in v if k not in CHANGE_KEYS]
        if v.get("category", categories[0]) not in categories or v.get("status", statuses[0]) not in statuses:
            bad.append(f"change '{n}': category must be one of {categories}, status one of {statuses}")
    items = list(listed(acc, "add_per_new_panel", bad))
    for r in listed(acc, "add_per_device", bad):
        if not isinstance(r.get("systems"), list) or not r.get("match") or not isinstance(r.get("items"), list):
            bad.append("each add_per_device rule needs systems, match and items")
            continue
        items += r["items"]
        for k in ("match", "unless"):
            try:
                re.compile(r.get(k) or "")
            except re.error as e:
                bad.append(f"add_per_device {k} '{r[k]}' is not a valid pattern: {e}")
    for it in items:
        if not isinstance(it, dict) or any(k not in it for k in ITEM_KEYS):
            bad.append(f"added accessory needs {', '.join(ITEM_KEYS)}")
        elif it["category"] not in categories or not (it["qty"] == "phases" or sc.is_num(it["qty"]) and it["qty"] > 0):
            bad.append(f"added accessory '{it['description']}': check category and qty")
    fields = [c.get("field") for c in listed(p, "columns", bad)]
    bad += [f"unknown column field '{f}' (use {', '.join(FIELDS)})" for f in fields if f not in FIELDS]
    bad += [f"column field '{f}' is used twice" for f in set(fields) if f != "blank" and fields.count(f) > 1]
    if bad:
        sys.exit("\n".join(f"{path}: {b}" for b in bad))
    return p


def model_problems(models):
    """A make and model is only as good as its source, so each one must name where it was read."""
    bad = []
    for i, m in enumerate(models, 1):
        gone = [k for k in ("match", "make", "model", "source") if not isinstance(m.get(k), str) or not m[k].strip()]
        if gone:
            bad.append(f"models {i} needs {', '.join(gone)}" + (" (the datasheet link or the document that gives this model)" if "source" in gone else ""))
        bad += [f"models {i}: unknown setting '{k}' (use {', '.join(sorted(MODEL_KEYS))})" for k in m if k not in MODEL_KEYS]
        try:
            re.compile(str(m.get("match")))
        except re.error as e:
            bad.append(f"models {i}: '{m['match']}' is not a valid pattern: {e}")
        dn = m.get("dn")
        if dn is not None and not (isinstance(dn, list) and len(dn) == 2 and all(sc.is_num(x) for x in dn) and dn[0] <= dn[1]):
            bad.append(f"models {i}: dn must be [smallest, largest]")
        if m.get("power_w") is not None and (not sc.is_num(m["power_w"]) or m["power_w"] < 0):
            bad.append(f"models {i}: power_w must be zero or more")
        if not isinstance(m.get("protocols", []), list):
            bad.append(f"models {i}: protocols must be a list")
    return bad


def read_models(path):
    """The list in a --models file, in the same form as 'models' in the company settings."""
    try:
        rows = json.loads(pathlib.Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        sys.exit(f"Cannot read {path}: {e}")
    if not isinstance(rows, list) or not all(isinstance(x, dict) for x in rows):
        sys.exit(f"{path}: must be a list of models")
    bad = model_problems(rows)
    if bad:
        sys.exit("\n".join(f"{path}: {b}" for b in bad))
    return rows


def listed(parent, key, bad):
    v = parent.get(key) or []
    if not isinstance(v, list) or not all(isinstance(x, dict) for x in v):
        bad.append(f"{key} must be a list of objects")
        return []
    return v


def apply_design(profile, data):
    """Company defaults fill only what the survey leaves open: a project value always wins."""
    d = data["design"]
    for k in ("spare_percent", "cable_wastage_percent"):
        if d.get(k) is None and profile.get(k) is not None:
            d[k] = profile[k]
    if profile.get("module_channels"):
        d["module_channels"] = {**profile["module_channels"], **(d.get("module_channels") or {})}


def merge_rules(profile, rules):
    acc = profile.get("accessories") or {}
    if profile.get("labels_per_cable") is not None:
        rules = {**rules, "labels_per_cable": profile["labels_per_cable"]}
    return {**rules, "per_device": rules["per_device"] + (acc.get("add_per_device") or []),
            "per_new_panel": rules["per_new_panel"] + (acc.get("add_per_new_panel") or [])}


def adjust(profile, lines):
    """Drop or reword accessory lines."""
    acc = profile.get("accessories") or {}
    skip = {n.lower() for n in acc.get("skip") or []}
    change = {n.lower(): v for n, v in (acc.get("change") or {}).items()}
    return [{**ln, **change.get(ln["description"].lower(), {})} for ln in lines if ln["description"].lower() not in skip]


def make_for(profile, ln):
    if ln.get("make"):
        return ln["make"]
    text = f"{ln['description']} {ln['spec']}".lower()
    for m in profile.get("preferred_makes") or []:
        if str(m["match"]).lower() in text:
            return m["make"] + ("" if m.get("or_equal") is False or re.search(r"\bor (equal|equivalent|similar)|approved equal", str(m["make"]), re.I) else " or equal")
    return ""


def columns(profile, currency):
    """[(field, heading, width)] in order. Columns the totals need are added at the end when left out."""
    chosen = [dict(c) for c in profile.get("columns") or [{"field": f} for f in DEFAULT_COLUMNS]]
    chosen += [{"field": f} for f in NEEDED if f not in [c["field"] for c in chosen]]
    out = []
    for c in chosen:
        head, width = FIELDS[c["field"]]
        head = str(c.get("heading") or head)
        if c["field"] in ("unit_price", "amount") and currency:
            head += f" ({currency})"
        out.append((c["field"], head, c.get("width") if sc.is_num(c.get("width")) else width))
    return out
