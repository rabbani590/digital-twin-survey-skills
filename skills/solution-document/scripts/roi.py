"""ROI arithmetic and input checks. Standard library only."""
import json
import math
import sys

BASES = {"client": "Client", "quote": "Quotation", "published": "Published study", "assumed": "Assumed", "example": "Made-up example"}
CASES = ("low", "base", "high")


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def load(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            d = json.load(f)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        sys.exit(f"Cannot read {path}: {e}")
    if not isinstance(d, dict):
        sys.exit(f"{path}: the top level must be an object")
    return d


def bom_total(path):
    """(total of priced lines, number of lines without a price)."""
    try:
        from openpyxl import load_workbook
    except ImportError:
        sys.exit("openpyxl is needed to read the BOM: pip install openpyxl")
    try:
        wb = load_workbook(path, read_only=True)
    except Exception as e:
        sys.exit(f"Cannot read {path}: {e}")
    if "BOM" not in wb.sheetnames:
        sys.exit(f"{path}: no sheet named BOM")
    qty = price = None
    total, missing, lines = 0, 0, 0
    for row in wb["BOM"].iter_rows(values_only=True):
        if qty is None:
            names = [str(v or "").strip().lower() for v in row]
            if "qty" in names and any(n.startswith("unit price") for n in names):
                qty = names.index("qty")
                price = next(i for i, n in enumerate(names) if n.startswith("unit price"))
            continue
        if len(row) <= max(qty, price) or row[qty] is None:
            continue
        lines += 1
        if is_num(row[qty]) and is_num(row[price]):
            total += row[qty] * row[price]
        else:
            missing += 1
    if not lines:
        sys.exit(f"{path}: no BOM lines with Qty and Unit price columns")
    return total, missing


def check(d, survey_is_example):
    """Return (errors, missing). Missing values stop the ROI but not the document."""
    errors, missing = [], []
    for key in ("capital", "running", "savings"):
        rows = d.get(key)
        if rows is None:
            rows = d[key] = []
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            sys.exit(f"ROI inputs: '{key}' must be a list of objects")
        for r in rows:
            name = r.get("name") or f"unnamed {key} line"
            field = "baseline" if key == "savings" else "amount"
            v = r.get(field)
            if v is None:
                missing.append(f"{name}: yearly cost today" if key == "savings" else f"{name}: cost")
            elif not is_num(v) or v < 0:
                errors.append(f"{name}: '{field}' must be a number, zero or more")
            bases = [("basis", r.get("basis"))]
            if key == "savings":
                bases.append(("percent_basis", r.get("percent_basis")))
                pc = r.get("percent")
                if not isinstance(pc, dict) or any(pc.get(c) is None for c in CASES):
                    missing.append(f"{name}: low, base and high saving percent")
                elif not all(is_num(pc[c]) and 0 <= pc[c] <= 100 for c in CASES) or not pc["low"] <= pc["base"] <= pc["high"]:
                    errors.append(f"{name}: percent must run low <= base <= high, between 0 and 100")
                if r.get("percent_basis") == "published" and not r.get("percent_source"):
                    errors.append(f"{name}: a published percent needs 'percent_source'")
            for field, b in bases:
                if b not in BASES:
                    errors.append(f"{name}: '{field}' must be one of {', '.join(BASES)}")
                elif b == "example" and not survey_is_example:
                    errors.append(f"{name}: made-up example values cannot be used for a real site")
    for key, what in (("capital", "project cost"), ("savings", "at least one yearly cost to reduce")):
        if not d[key]:
            missing.append(what)
    if not d["running"]:
        missing.append("yearly running cost (enter 0 if there is none)")
    years = d.setdefault("period_years", 5)
    if not isinstance(years, int) or isinstance(years, bool) or not 1 <= years <= 20:
        errors.append("period_years must be a whole number from 1 to 20")
    if d.get("discount_percent") is not None and not (is_num(d["discount_percent"]) and 0 <= d["discount_percent"] <= 100):
        errors.append("discount_percent must be from 0 to 100")
    ramp = d.setdefault("first_year_percent", 50)
    if not is_num(ramp) or not 0 <= ramp <= 100:
        errors.append("first_year_percent must be from 0 to 100")
    unit = d.get("display_unit")
    if unit is not None and not (isinstance(unit, dict) and unit.get("name") and is_num(unit.get("divide_by")) and unit["divide_by"] > 0):
        errors.append("display_unit needs 'name' and a positive 'divide_by'")
    if not errors and not missing and sum(r["amount"] for r in d["capital"]) <= 0:
        missing.append("project cost above zero")
    return errors, missing


def result(d, case):
    """Cash flow for one case. Payback is in years, or None within the period."""
    capital = sum(r["amount"] for r in d["capital"])
    running = sum(r["amount"] for r in d["running"])
    gross = sum(r["baseline"] * r["percent"][case] / 100 for r in d["savings"])
    flows = [-capital] + [gross * (d["first_year_percent"] / 100 if y == 1 else 1) - running for y in range(1, d["period_years"] + 1)]
    cumulative, total = [], 0
    for x in flows:
        total += x
        cumulative.append(total)
    payback = None
    for y in range(1, len(flows)):
        # the last crossing, so an early gain that is lost again does not count
        if cumulative[y - 1] < 0 <= cumulative[y]:
            payback = y - 1 + -cumulative[y - 1] / flows[y]
    if cumulative[-1] < 0:
        payback = None
    rate = d.get("discount_percent")
    npv = None if rate is None else sum(x / (1 + rate / 100) ** y for y, x in enumerate(flows))
    return dict(capital=capital, running=running, gross=gross, net=gross - running, cumulative=cumulative,
                payback=payback, roi=total / capital * 100, npv=npv)


def scaled(d, group, i, factor):
    """A copy of the inputs with one figure multiplied by factor."""
    rows = [dict(r) for r in d[group]]
    field = "baseline" if group == "savings" else "amount"
    rows[i][field] = rows[i][field] * factor
    return {**d, group: rows}


def sensitivity(d, step=0.2):
    """Every non-zero figure moved by the same share, largest effect on the net gain first.

    `limit` is the value at which the base case only just breaks even over the period.
    A saving's yearly cost and its percent have the same effect, so they share a row.
    """
    centre = result(d, "base")["cumulative"][-1]
    out = []
    for group in ("capital", "running", "savings"):
        for i, r in enumerate(d[group]):
            value = r["baseline"] if group == "savings" else r["amount"]
            if not value or (group == "savings" and not r["percent"]["base"]):
                continue
            up, down = result(scaled(d, group, i, 1 + step), "base"), result(scaled(d, group, i, 1 - step), "base")
            worse, better = (down, up) if group == "savings" else (up, down)
            slope = (up["cumulative"][-1] - down["cumulative"][-1]) / (2 * step)  # the total is linear in each figure
            factor = 1 - centre / slope if slope else None
            out.append(dict(name=r["name"], group=group, value=value, percent=r["percent"]["base"] if group == "savings" else None,
                            worse=worse, better=better, limit=factor if factor is not None and factor >= 0 else None))
    return sorted(out, key=lambda x: x["worse"]["cumulative"][-1])


def budget_ready(d):
    """True when savings and running cost are complete, so a budget limit can be worked out without a project cost."""
    return bool(d.get("savings") and d.get("running")) and all(r.get("amount") is not None for r in d["running"]) and all(
        r.get("baseline") is not None and isinstance(r.get("percent"), dict) and all(r["percent"].get(c) is not None for c in CASES) for r in d["savings"])


def budget(d, case, years):
    """Highest project cost that is repaid within `years`."""
    flows = result({**d, "capital": [{"amount": 1}]}, case)
    return max(0, flows["cumulative"][years] + 1)
