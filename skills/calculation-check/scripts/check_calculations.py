#!/usr/bin/env python3
"""Work out the figures of finished files a second way and list every difference.

Usage: python3 check_calculations.py survey.json calculation-check.xlsx
           [--calculations calculations.xlsx|.json] [--io io-summary.xlsx] [--bom bom-full.xlsx]
           [--roi roi-inputs.json --solution solution-document.docx] [--json calculation-check.json] [--strict]

It reads the survey itself and never runs or imports the scripts that made the files. It changes no file.
--strict ends with an error when a figure differs.
"""
import argparse
import json
import math
import pathlib
import re
import sys

import second_method as m
import xlsx_common as x

AGREES, DIFFERS, SKIPPED, BOTH_OPEN = "Agrees", "Differs", "Not compared", "Open in both"
NOTICE = "A second calculation by software. It is not a check by an engineer. Both calculations read the same survey, so a wrong reading gives the same wrong result twice."
SIGNALS = ("AI", "AO", "DI", "DO", "COMM")
CELL_NOTE = "The file holds no stored result. Open it in Excel or LibreOffice, save it, and run this again"
TERMS = {"tank": "Volume in litres, from strips", "speed": "Litres per second divided by litres per metre of pipe", "friction": "Hazen-Williams in gallons, inches and psi",
         "power": "Gallons per minute x feet / 3960, in horsepower", "wave": "Voltage and current waves added over one cycle", "days": "Added day by day", "ledger": "Each bill spread over its days",
         "kcal": "kcal per hour / 3024", "triangle": "Power triangle before and after", "count": "Counted again from the survey", "fill": "Boxes filled one item at a time", "exact": "Exact fractions"}


def num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


class Report:
    def __init__(self):
        self.rows = []

    def add(self, file, item, what, first, second, unit="", allowed=1.0, method="", note="", room=0.0):
        """Compare two values. 'allowed' is in percent, 'room' in the unit of the value, for figures printed with few digits."""
        gap = None
        if isinstance(first, str) and first.startswith("="):
            return self.skip(file, item, what, CELL_NOTE, unit=unit)
        if num(first) and num(second):
            size = max(abs(first), abs(second))
            gap = 0.0 if first == second else abs(first - second) / size * 100
            good = abs(first - second) <= max(size * allowed / 100, room) + 1e-9
        else:
            good = first == second
        self.rows.append({"file": file, "item": str(item), "what": what, "first": first, "second": second, "unit": unit, "difference_percent": None if gap is None else round(gap, 3),
                          "allowed_percent": allowed, "status": AGREES if good else DIFFERS, "method": method, "note": note})

    def skip(self, file, item, what, why, first=None, unit="", status=SKIPPED):
        self.rows.append({"file": file, "item": str(item), "what": what, "first": first, "second": None, "unit": unit, "difference_percent": None, "allowed_percent": None, "status": status, "method": "", "note": why})

    def count(self, status):
        return sum(r["status"] == status for r in self.rows)


def expand(text):
    """Every tag in 'FM-01 to FM-03, X-9'."""
    out = []
    for part in re.split(r"[,;]\s*", str(text or "")):
        ends = re.fullmatch(r"(\S+) to (\S+)", part.strip())
        a, b = (re.fullmatch(r"(.*?)(\d+)([-.][A-Za-z][\w.-]*)?", t) for t in ends.groups()) if ends else (None, None)
        if a and b and a[1] == b[1] and a[3] == b[3]:
            out += [f"{a[1]}{n:0{len(a[2])}}{a[3] or ''}" for n in range(int(a[2]), int(b[2]) + 1)]
        elif part.strip():
            out.append(part.strip())
    return out


class Survey:
    """The survey file as written, with only the choices that this check needs."""

    def __init__(self, path):
        self.raw = json.loads(pathlib.Path(path).read_text(encoding="utf-8-sig"))
        get = lambda k: self.raw.get(k) or []
        self.design = self.raw.get("design") or {}
        self.assets = {a["tag"]: a for a in get("assets")}
        self.boundaries, self.bills, self.panels = get("boundaries"), get("consumption"), get("panels")
        self.all_devices = {d["tag"]: d for d in get("devices")}
        base = lambda d: d.get("scope") in (None, "", "base")
        self.retired = {d["replaces"] for d in get("devices") if base(d) and d.get("replaces")}
        self.devices = {t: d for t, d in self.all_devices.items() if base(d) and t not in self.retired}
        self.points = [p for p in get("points") if p["device"] in self.devices]
        self.virtual = {t for t, d in self.all_devices.items() if d.get("source") == "calculated" or d.get("covered_by")}  # nothing to buy, wire or read

    def panel(self, tag):
        return self.devices[tag].get("panel") or "UNASSIGNED"


# ---------------------------------------------------------------- engineering calculations

PLATE = {"motor_kw": [("kw", 1), ("hp", 0.7457)], "rated_kva": [("kva", 1), ("mva", 1000)], "rated_cooling_kw": [("tr", m.ton_kw(1)), ("tons of refrigeration", m.ton_kw(1)), ("ton of refrigeration", m.ton_kw(1)), ("kw", 1)],
         "volume_m3": [("m³", 1), ("m3", 1), ("cu.m", 1), ("cu m", 1), ("kl", 1), ("litres", .001), ("liters", .001), ("litre", .001), ("liter", .001), ("ltrs", .001), ("ltr", .001), ("l", .001)],
         "rated_flow_m3h": [("m³/hr", 1), ("m³/h", 1), ("m3/hr", 1), ("m3/h", 1), ("cmh", 1), ("lpm", .06), ("l/min", .06), ("lps", 3.6), ("l/s", 3.6)], "rated_head_m": [("m head", 1), ("m wc", 1), ("mwc", 1), ("m wg", 1)]}


def plate(text, field):
    """One amount with one of these units, read word by word. None when there is none or when two differ."""
    text, found = re.sub(r"\s+", " ", str(text or "").lower()), set()
    for hit in re.finditer(r"(?<![\w.])\d[\d,]*(?:\.\d+)?", text):
        rest = text[hit.end():].lstrip()
        for unit, factor in sorted(PLATE[field], key=lambda u: -len(u[0])):
            if rest.startswith(unit) and not re.match(r"[\w³/]", rest[len(unit):]):
                raw = hit[0].strip(",")
                parts = raw.split(",")
                value = float(raw.replace(",", "")) if len(parts) == 1 or len(parts[-1].split(".")[0]) == 3 else float(raw.replace(",", "."))
                found.add(round(value * factor, 4))
                break
    return found.pop() if len(found) == 1 else None


class Asset:
    """One item of equipment. Every method returns a value, or None when an input is missing."""

    def __init__(self, survey, a):
        self.s, self.a, self.e = survey, a, a.get("engineering") or {}
        self.days = survey.design.get("operating_days") or 365

    def g(self, field):
        v = self.e.get(field)
        return plate(self.a.get("rating"), field) if v is None and field in PLATE else v

    def liquid(self, field, water):
        v, medium = self.e.get(field), str(self.a.get("medium") or "water").lower()
        if v is not None:
            return v
        return water if any(w in medium for w in ("water", "sewage", "effluent", "permeate", "condensate")) and "glycol" not in medium and "brine" not in medium else None

    def need(self, f, *values):
        return None if any(v is None for v in values) else f(*values)

    def shape(self, depth):
        d, le, w = (self.g(f"inside_{k}_m") for k in ("diameter", "length", "width"))
        if depth is None or d is None and None in (le, w):
            return None
        return m.litres(diameter=d, depth=depth) / 1000 if d is not None else m.litres(le, w, depth=depth) / 1000

    def volume(self):
        return self.shape(self.g("water_depth_m"))

    def usable(self):
        full = self.volume()
        full = self.g("volume_m3") if full is None else full - self.shape(self.g("low_level_m") or 0)
        fire = self.g("fire_reserve_m3")
        if fire is None and re.search(r"\bfire\b", " ".join(str(self.a.get(k)) for k in ("name", "notes", "rating")), re.I):
            return None
        return self.need(lambda v: v - (fire or 0), full)

    def storage(self):
        return self.need(m.hours_of_water, self.usable(), self.g("daily_use_m3"))

    def loss(self):
        return self.need(lambda v, h: v * 1000 / (h * 60) * 60 / 1000, self.shape(self.g("level_drop_m")), self.g("level_drop_hours"))

    def pipe(self):
        q = self.g("flow_m3h")
        return (self.e.get("rated_flow_m3h") if q is None else q), self.g("inside_diameter_mm") or self.a.get("pipe_dn_mm")

    def speed(self):
        return self.need(m.speed, *self.pipe())

    def friction(self):
        return self.need(m.friction, *self.pipe(), self.g("pipe_length_m"), self.g("roughness_c"))

    def phases(self):
        """1 or 3. None below 300 V when nobody recorded it, because both are possible there."""
        known = self.a.get("phases")
        return known if known in (1, 3) else 3 if (self.g("volts") or 0) >= 300 else None

    def kva(self):
        return self.need(lambda u, i, n: m.wave_power(u, i, 1, n), self.g("volts"), self.g("amps"), self.phases())

    def from_amps(self):
        return self.need(m.wave_power, self.g("volts"), self.g("amps"), self.g("power_factor"), self.phases())

    def kw(self):
        v = self.g("input_kw")
        return self.from_amps() if v is None else v

    def load(self):
        full_amps = self.need(lambda s, u, n: s * 1000 / (u * (1 if n == 1 else math.sqrt(3))), self.g("rated_kva"), self.g("volts"), self.phases())
        return self.need(lambda i, f: i / f * 100, self.g("amps"), full_amps)

    def capacitor(self):
        return self.need(m.capacitor, self.kw(), self.g("power_factor"), self.s.design.get("target_power_factor"))

    def water(self, q="flow_m3h", h="head_m"):
        return self.need(m.water_power, self.g(q), self.g(h), self.liquid("density_kg_m3", 1000))

    def efficiency(self):
        return self.need(lambda h, r, kw, q: m.least_energy(h, r) / (kw / q) * 100, self.g("head_m"), self.liquid("density_kg_m3", 1000), self.kw(), self.g("flow_m3h") or None)

    def each_m3(self):
        return self.need(lambda kw, q: kw * 24 / (q * 24), self.kw(), self.g("flow_m3h") or None)

    def year(self):
        return self.need(m.day_by_day, self.kw(), self.g("hours_per_day"), self.days)

    def save_rated(self):
        a, b = self.g("pump_efficiency_percent"), self.g("motor_efficiency_percent")
        return self.need(lambda y, now, p, q: y * (1 - now / (p * q / 100)), self.year(), self.efficiency(), a, b)

    def save_head(self):
        return self.need(lambda y, need, h: y - y * need / h, self.year(), self.g("required_head_m"), self.g("head_m"))

    def save_hours(self):
        return self.need(lambda y, kw, h: y - m.day_by_day(kw, h, self.days), self.year(), self.kw(), self.g("needed_hours_per_day"))

    def tr(self):
        return self.need(m.tons, self.g("flow_m3h"), self.g("return_c"), self.g("supply_c"), self.liquid("density_kg_m3", 1000), self.liquid("specific_heat_kj_kgk", 4.186))

    def cool(self):
        return self.need(m.ton_kw, self.tr())

    def kw_tr(self):
        return self.need(lambda p, t: p / t, self.kw(), self.tr())

    def cop(self):
        return self.need(lambda r: m.ton_kw(1) / r, self.kw_tr())

    def chiller_load(self):
        return self.need(lambda t, r: t / (r / m.ton_kw(1)) * 100, self.tr(), self.g("rated_cooling_kw"))

    def save_cop(self):
        return self.need(lambda y, c, best: y * (1 - c / best), self.year(), self.cop(), self.g("rated_cop"))

    def fan(self):
        return self.need(lambda p, q: p / (q * 1000 / 3600) * 1000, self.kw(), self.a.get("airflow_m3h"))


ASSET = {"Volume from inside dimensions": (Asset.volume, "tank"), "Usable volume": (Asset.usable, "tank"), "Storage time": (Asset.storage, "tank"), "Loss during the night test": (Asset.loss, "tank"),
         "Water speed in the pipe": (Asset.speed, "speed"), "Speed in the pipe": (Asset.speed, "speed"), "Friction loss in straight pipe": (Asset.friction, "friction"),
         "Apparent power": (Asset.kva, "wave"), "Active power": (Asset.from_amps, "wave"), "Load on the transformer": (Asset.load, "Amps against the full-load amps"),
         "Capacitor power to reach the target power factor": (Asset.capacitor, "triangle"), "Hydraulic power at the rated duty": (lambda a: a.water("rated_flow_m3h", "rated_head_m"), "power"),
         "Hydraulic power as measured": (Asset.water, "power"), "Efficiency from electricity to water": (Asset.efficiency, "Least energy for one m³ against the energy used"),
         "Energy for each m³": (Asset.each_m3, "Energy and water of one day"), "Energy per year": (Asset.year, "days"), "Saving if the pump works at its rated efficiency": (Asset.save_rated, "Energy of the year x lost share of efficiency"),
         "Saving at the head that the system needs": (Asset.save_head, "Energy of the year now, less at the lower head"), "Saving from shorter running hours": (Asset.save_hours, "Energy of the year now, less with fewer hours"),
         "Cooling delivered": (Asset.cool, "kcal"), "Cooling in tons of refrigeration": (Asset.tr, "kcal"), "COP": (Asset.cop, "kcal"), "Power for each TR": (Asset.kw_tr, "kcal"),
         "Load on the chiller": (Asset.chiller_load, "kcal"), "Saving at the rated COP": (Asset.save_cop, "kcal"), "Fan power for each m³/s": (Asset.fan, "Watts for each litre per second")}

UNITS = {"kl": ("m³", 1), "m3": ("m³", 1), "m³": ("m³", 1), "cum": ("m³", 1), "l": ("m³", .001), "litre": ("m³", .001), "litres": ("m³", .001), "kwh": ("kWh", 1), "mwh": ("kWh", 1000)}


def bill_groups(survey):
    """{label: rows} with the quantity in m³ or kWh."""
    out = {}
    for b in survey.bills:
        word = str(b["unit"]).strip()
        unit, factor = ("kWh", 1) if word.lower() == "units" and b["medium"] == "electricity" else UNITS.get(word.lower(), (word, 1))
        name = b.get("meter") or b.get("name") or "Site"
        row = {**b, "unit": unit, "quantity": None if b.get("quantity") is None else b["quantity"] * factor}
        out.setdefault((name if b["medium"] in name.lower() else f"{name}, {b['medium']}", unit, b.get("boundary"), b.get("side"), b["medium"]), []).append(row)
    return out


def bill_values(survey):
    """{(item, title): [values]} for bills and balances. Two groups can share a name, so each key holds a list."""
    out, groups, rate = {}, bill_groups(survey), None
    put = lambda item, title, v: out.setdefault((item, title), []).append(v)
    for (label, unit, _, side, medium), rows in groups.items():
        full = [r for r in rows if r["quantity"] is not None]
        if not full:
            continue
        days, twice = m.ledger(full)
        # A day that two bills cover counts twice in the plain formula. Here it counts once, so that the overlap shows as a difference
        daily = sum(days.values()) / len(days)
        put(label, "Average use per day", daily)
        paid = [r for r in full if r.get("cost") is not None]
        if paid and sum(r["quantity"] for r in paid):
            whole = sum(r["quantity"] for r in paid)
            each = sum(r["cost"] / r["quantity"] * (r["quantity"] / whole) for r in paid if r["quantity"])
            put(label, f"Average cost per {unit}", each)
            if medium == "electricity" and side != "out" and rate is None:
                rate = each
        if survey.design.get("floor_area_m2"):
            put(label, "Use per m² and year", daily / survey.design["floor_area_m2"] * 365)
    for b in survey.boundaries:
        for medium, unit in {(k[4], k[1]) for k in groups if k[2] == b["id"]}:
            total = {s: sum(sum(m.ledger([r for r in rows if r["quantity"] is not None])[0].values()) for k, rows in groups.items() if (k[4], k[1], k[2], k[3]) == (medium, unit, b["id"], s)) for s in ("in", "out")}
            label = f"{b.get('name') or b['id']}, {medium}"
            put(label, "Not accounted for", total["in"] - total["out"])
            put(label, "Share not accounted for", (1 - total["out"] / total["in"]) * 100 if total["in"] else None)
    return out, rate


def sheet_rows(ws, *heads):
    """The rows below the first line that holds all these headings, as {heading: value}."""
    it = ws.iter_rows(values_only=True)
    for r in it:
        names = [str(v or "").strip() for v in r]
        if all(h in names for h in heads):
            return [dict(zip(names, row)) for row in it if any(v not in (None, "") for v in row)]
    return []


def open_book(path):
    """The workbook with its stored results. A formula without one is shown as the formula text, so that it is reported and not taken as empty."""
    from openpyxl import load_workbook
    try:
        values, formulas = load_workbook(path, data_only=True), load_workbook(path)
    except Exception as e:
        sys.exit(f"Cannot read {path}: {e}")
    for ws in values:
        for row in formulas[ws.title].iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.data_type == "f" and ws[c.coordinate].value is None:
                    ws[c.coordinate].value = c.value
                    ws[c.coordinate].data_type = "s"
    return values


def read_calculations(path):
    """[{ref, item, title, result, unit, inputs: [names]}] from the workbook or its JSON."""
    if str(path).lower().endswith(".json"):
        return [{**c, "inputs": [i["name"] for i in c["inputs"]]} for c in json.loads(pathlib.Path(path).read_text(encoding="utf-8"))["calculations"]]
    wb, names = open_book(path), {}
    if "Results" not in wb.sheetnames or "Calculations" not in wb.sheetnames:
        sys.exit(f"{path}: needs the sheets Results and Calculations of the engineering-calculations skill")
    for r in sheet_rows(wb["Calculations"], "Ref", "Calculation or input"):
        names.setdefault(r["Ref"], []).append(str(r["Calculation or input"] or "").strip())
    return [{"ref": r["Ref"], "item": r["Item"], "title": r["Result of"], "result": None if r["Value"] == "Open" else r["Value"], "unit": r["Unit"] or "", "inputs": names.get(r["Ref"], [])}
            for r in sheet_rows(wb["Results"], "Ref", "Result of", "Value")]


def check_calculations(rep, survey, path):
    file = pathlib.Path(path).name
    assets, (bills, rate) = {t: Asset(survey, a) for t, a in survey.assets.items()}, bill_values(survey)
    calcs, before = read_calculations(path), None
    for c in calcs:
        item, title, note, allowed = c["item"], c["title"], "", 1.0
        if title in ASSET and item in assets:
            f, how = ASSET[title]
            second = f(assets[item])
            if title.startswith("Friction") and second:
                factor = m.darcy_factor(second, *assets[item].pipe(), assets[item].g("pipe_length_m"))
                note = f"It means a Darcy friction factor of {factor:.3f}" + ("" if 0.008 <= factor <= 0.1 else ". That is unusual for water in a pipe, so check flow, size and C")
        elif title.startswith("Cost of: "):
            second, how = (None if before is None or rate is None else before * rate), "Second result of the saving x cost of each bill, weighted"
        elif title == "Storage time of the clean water tanks together":
            tags = [n.split(", ", 1)[1] for n in c["inputs"] if n.startswith("Usable volume, ")]
            parts = [assets[t].usable() for t in tags if t in assets]
            second = m.hours_of_water(sum(parts), survey.design["water_demand_m3_day"]) if parts and None not in parts else None
            how, note = "tank", f"Tanks as chosen in the file: {', '.join(tags)}. Check that the choice is right"
        else:
            found = bills.get((item, title), [])
            second, how = next((v for v in found if num(c["result"]) and v is not None and abs(v - c["result"]) <= 0.01 * abs(c["result"])), found[0] if found else None), "ledger"
            if (item, title) not in bills:
                rep.skip(file, item, title, "This check has no second method for it", c["result"], c["unit"])
                continue
        if not title.startswith("Cost of: "):
            before = second
        how = TERMS.get(how, how)
        if c["result"] is None and second is None:
            rep.skip(file, item, title, "An input is missing in the survey, so neither calculation gives a result", unit=c["unit"], status=BOTH_OPEN)
        elif c["result"] is None or second is None:
            rep.add(file, item, title, "Open" if c["result"] is None else c["result"], "Open" if second is None else second, c["unit"], allowed, how, "One calculation has a result and the other lacks an input")
        else:
            rep.add(file, item, title, c["result"], second, c["unit"], allowed, how, note, room=0.0001)


# ---------------------------------------------------------------- IO summary

def check_io(rep, survey, path):
    file, wb = pathlib.Path(path).name, open_book(path)
    for s in ("Summary", "IO List", "Modules"):
        if s not in wb.sheetnames:
            sys.exit(f"{path}: no sheet named {s}, so this is not an IO summary of the pack")
    counts = {p["tag"]: dict.fromkeys(SIGNALS, 0) for p in survey.panels}
    for p in survey.points:
        counts.setdefault(survey.panel(p["device"]), dict.fromkeys(SIGNALS, 0))[p["signal"]] += 1
    listed = sheet_rows(wb["IO List"], "Point tag", "Panel", "Signal")
    tags = [str(r["Point tag"]) for r in listed]
    rep.add(file, "All panels", "Points in the IO List", len(tags), len(survey.points), "points", 0, TERMS["count"])
    want = {p["tag"] for p in survey.points}
    if set(tags) != want or len(set(tags)) != len(tags):
        odd = sorted(set(tags) ^ want) + sorted({t for t in tags if tags.count(t) > 1})
        rep.add(file, "All panels", "Point tags that match the survey", "Not the same", "The same", "", 0, TERMS["count"], f"Look at {', '.join(odd[:8])}")
    seen = {}
    for r in sheet_rows(wb["Summary"], "Panel", *SIGNALS):
        if r["Panel"] == "Total":
            break
        seen[r["Panel"]] = r
    for panel, c in counts.items():
        for s in SIGNALS:
            rep.add(file, panel, f"{s} points", seen.get(panel, {}).get(s, "Not in the file"), c[s], "points", 0, TERMS["count"])
    spare, wanted = wb["Modules"]["B1"].value, survey.design.get("spare_percent")
    if wanted is not None:
        rep.add(file, "Design", "Spare allowance", spare, wanted, "%", 0, "Read from the survey")
    if not num(spare):
        return rep.skip(file, "Modules", "Modules and gateways", "No spare allowance in the file")
    done = set()
    for r in sheet_rows(wb["Modules"], "Panel", "Signal", "Modules needed"):
        panel, s, size = r["Panel"], r["Signal"], r["Channels per module"]
        if s not in SIGNALS or not num(size) or size < 1:
            continue
        done.add((panel, s))
        n = counts.get(panel, {}).get(s, 0)
        boxes = m.fill(m.with_spare(n, spare), int(size))
        rep.add(file, panel, f"{s} modules", r["Modules needed"], boxes, "No.", 0, TERMS["fill"], f"{n} points, {spare:g}% spare, {size:g} channels")
        rep.add(file, panel, f"{s} channels left free", r["Free channels"], boxes * int(size) - n, "channels", 0, TERMS["fill"])
    for panel, c in counts.items():
        for s in SIGNALS[:4]:
            if c[s] and (panel, s) not in done:
                rep.add(file, panel, f"{s} modules", "Not in the file", m.with_spare(c[s], spare), "channels", 0, TERMS["count"])
    check_network(rep, survey, wb, file, spare)


def check_network(rep, survey, wb, file, spare):
    comm = {}
    for p in survey.points:
        if p["signal"] == "COMM":
            comm[p["device"]] = comm.get(p["device"], 0) + 1
    if "Network" not in wb.sheetnames:
        if comm:
            rep.add(file, "Network", "Devices read over a network", "Not in the file", len(comm), "devices", 0, TERMS["count"])
        return
    covered, by_panel = set(), {}
    for r in sheet_rows(wb["Network"], "Panel", "Protocol", "Device tags"):
        tags, name = expand(r["Device tags"]), f"{r['Panel']}, {r['Protocol']}"
        covered |= set(tags)
        rep.add(file, name, "Devices on the network", r["Devices"], sum(t in survey.devices for t in tags), "devices", 0, TERMS["count"])
        points = sum(comm.get(t, 0) for t in tags)
        rep.add(file, name, "Points on the network", r["Points"], points, "points", 0, TERMS["count"])
        if r["RS-485 trunks"] not in (None, ""):
            rep.add(file, name, "RS-485 trunks", r["RS-485 trunks"], m.fill(m.with_spare(len(tags), spare), 31), "No.", 0, TERMS["fill"], "31 devices and the controller on one trunk")
        by_panel[r["Panel"]] = by_panel.get(r["Panel"], 0) + points
    lost = sorted(set(comm) - covered - survey.virtual)
    rep.add(file, "Network", "Devices with network points that no row names", len(lost), 0, "devices", 0, TERMS["count"], ", ".join(lost[:8]))
    if "Gateway Sizing" not in wb.sheetnames:
        return
    ws = wb["Gateway Sizing"]
    every, size, baud, wait = (ws.cell(r, 2).value for r in (4, 5, 6, 7))
    if not all(num(v) and v > 0 for v in (every, size, baud)) or not num(wait):
        return rep.skip(file, "Gateway Sizing", "Data volume and reading time", "A setting at the top of the sheet is empty")
    for r in sheet_rows(ws, "Panel or gateway", "Network points"):
        if r["Panel or gateway"] not in by_panel:
            break
        panel, n = r["Panel or gateway"], by_panel[r["Panel or gateway"]]
        rep.add(file, panel, "Network points with spare", r["Points with spare"], m.with_spare(n, spare), "points", 0, TERMS["exact"])
        sends = 86400 / every
        rep.add(file, panel, "Data in 30 days", r["Data per 30 days, MB"], sum(sends * n * size for _ in range(30)) / 1e6, "MB", 0.5, TERMS["days"])
        for word, kb in (("AWS IoT Core", 5), ("Azure IoT Hub", 4)):
            rep.add(file, panel, f"{word} message units per day", r[f"{word} message units per day"], m.fill(int(n * size), kb * 1024) * sends, "units", 0.5, TERMS["fill"])
    for r in sheet_rows(ws, "Trunk", "Points on the fullest trunk", "Seconds"):
        if not num(r["Points on the fullest trunk"]):
            break
        least = m.fill(int(r["Points"]), int(r["Trunks"] or 1)) if r["Points"] else 0
        if r["Points on the fullest trunk"] < least:
            rep.add(file, r["Trunk"], "Points on the fullest trunk, at least", r["Points on the fullest trunk"], least, "points", 0, TERMS["count"])
        rep.add(file, r["Trunk"], "Time to read one trunk", r["Seconds"], m.modbus_seconds(int(r["Points on the fullest trunk"]), baud, wait, "ASCII" in r["Trunk"]), "s", 0.5, "Characters on the line, one request after the other")


# ---------------------------------------------------------------- BOM

def check_bom(rep, survey, path):
    file, wb = pathlib.Path(path).name, open_book(path)
    if "BOM" not in wb.sheetnames:
        sys.exit(f"{path}: no sheet named BOM")
    lines = sheet_rows(wb["BOM"], "Description", "Qty")
    if not lines or "Category" not in lines[0] or "Quantity basis" not in lines[0]:
        return rep.skip(file, "BOM", "All quantities", "Needs the columns Category, Description, Qty and Quantity basis. Use the full BOM, not the copy for the client")
    unwanted = {t for t, a in survey.assets.items() if a.get("monitor") is False}
    buy = {t for t, d in survey.devices.items() if (d.get("status") == "new" or d.get("status", "unknown") == "unknown" and d.get("action") == "integrate_or_replace")
           and d.get("asset") not in unwanted and t not in survey.virtual}
    named = []
    for r in lines:
        name = f"{r.get('Item') or ''} {r['Description']}".strip()
        if r["Category"] == "Field devices" and all(t in survey.all_devices for t in expand(r["Quantity basis"])):
            tags = expand(r["Quantity basis"])
            named += tags
            rep.add(file, name, "Quantity against the tags of the line", r["Qty"], len(set(tags)), r.get("Unit") or "", 0, TERMS["count"])
        price = next((k for k in r if k.startswith("Unit price")), None)
        amount = next((k for k in r if k.startswith("Amount")), None)
        if price and amount and num(r[price]) and num(r["Qty"]):
            rep.add(file, name, "Amount", r[amount], float(m.Fraction(str(r["Qty"])) * m.Fraction(str(r[price]))), "", 0.001, TERMS["exact"], room=0.005)
    odd = sorted((set(named) ^ buy) | {t for t in named if named.count(t) > 1})
    rep.add(file, "Field devices", "Devices to buy, each on one line", len(named), len(buy), "devices", 0, TERMS["count"], f"Look at {', '.join(odd[:8])}" if odd else "")
    if odd and len(named) == len(buy):
        rep.add(file, "Field devices", "The same devices as in the survey", "Not the same", "The same", "", 0, TERMS["count"], f"Look at {', '.join(odd[:8])}")
    priced = [(next((r[k] for k in r if k.startswith("Unit price")), None), r["Qty"]) for r in lines]
    total = float(sum(m.Fraction(str(p)) * m.Fraction(str(q)) for p, q in priced if num(p) and num(q)))
    for r in sheet_rows(wb["Summary"], "Category", "Lines") if "Summary" in wb.sheetnames else []:
        if r["Category"] == "Total of priced lines":
            rep.add(file, "Summary", "Total of priced lines", next((v for k, v in r.items() if k.startswith("Amount")), None), total, "", 0.001, TERMS["exact"], room=0.01)
            rep.add(file, "Summary", "Number of lines", r["Lines"], len(lines), "lines", 0, TERMS["count"])
            break
    waste = survey.design.get("cable_wastage_percent")
    runs = {}
    for t, d in survey.devices.items():
        c = d.get("cable")
        if c and not c.get("existing") and d.get("status") in ("new", "existing") and d.get("asset") not in unwanted and t not in survey.virtual and num(c.get("length_m")):
            runs.setdefault(c.get("type") or "Cable, type not recorded", []).append(c["length_m"])
    for r in lines:
        if r["Description"] in runs and "route" in str(r["Quantity basis"]):
            said = re.search(r"\+ ([\d.]+)% wastage(?:, in ([\d.]+) m packs)?", r["Quantity basis"])
            if not said:
                continue
            used = float(said[1])
            if waste is not None:
                rep.add(file, r["Description"], "Cable wastage", used, waste, "%", 0, "Read from the survey")
            rep.add(file, r["Description"], "Cable to buy", r["Qty"], m.metres_to_buy(runs.pop(r["Description"]), used, float(said[2] or 0)), "m", 0, TERMS["exact"])
    for kind in runs:
        rep.add(file, kind, "Cable to buy", "Not in the file", m.metres_to_buy(runs[kind], waste or 0), "m", 0, TERMS["exact"])
    counts = {}
    for p in survey.points:
        if p["signal"] != "COMM" and survey.devices[p["device"]].get("asset") not in unwanted:
            c = counts.setdefault(survey.panel(p["device"]), dict.fromkeys(SIGNALS[:4], 0))
            c[p["signal"]] += 1
    if "Controllers" in wb.sheetnames:
        for r in sheet_rows(wb["Controllers"], "Controller or panel", "Points"):
            if r["Controller or panel"] == "Total":
                break
            c = counts.pop(r["Controller or panel"], dict.fromkeys(SIGNALS[:4], 0))
            for s in SIGNALS[:4]:
                rep.add(file, r["Controller or panel"], f"{s} points on the controller", r[s], c[s], "points", 0, TERMS["count"])
        for panel, c in counts.items():
            rep.add(file, panel, "Wired points on the controller", "Not in the file", sum(c.values()), "points", 0, TERMS["count"])
    check_power(rep, wb, file)


def check_power(rep, wb, file):
    if "Power" not in wb.sheetnames:
        return
    ws = wb["Power"]
    margin, loads = ws["B2"].value, sheet_rows(ws, "Load of one, W", "Voltage drop, V")
    for r in sheet_rows(ws, "Known load, W", "Supply needed, W"):
        panel = r["Panel"]
        if not any(q["Panel"] == panel for q in loads) or not num(r["Known load, W"]):
            break
        known = float(sum(m.Fraction(str(q["Load of one, W"])) * q["Qty"] for q in loads if q["Panel"] == panel and num(q["Load of one, W"])))
        rep.add(file, panel, "Known load on the 24 V supply", r["Known load, W"], known, "W", 0.1, TERMS["exact"])
        if num(margin):
            rep.add(file, panel, "Supply needed", r["Supply needed, W"], m.metres_to_buy([known], margin), "W", 0, TERMS["exact"])
    for r in loads:
        if num(r["Load of one, W"]) and r["Load of one, W"] and num(r["Longest cable, m"]) and num(r["Resistance, ohm per km"]):
            v = m.end_voltage(r["Load of one, W"], 2 * r["Longest cable, m"] * r["Resistance, ohm per km"] / 1000)
            rep.add(file, f"{r['Panel']}, {r['Load']}", "Voltage drop on the longest cable", r["Voltage drop, V"], "The device cannot run" if v is None else 24 - v, "V", 10,
                    "Load that takes the same watts at a lower voltage", "The real current rises when the voltage falls, so a large drop is larger than the simple formula says", room=0.05)


# ---------------------------------------------------------------- ROI

def printed(text):
    """(value, half of the last printed digit) of '-INR 1.50 lakh' or '4.8 years'. (None, 0) for words."""
    hit = re.search(r"\d[\d,]*(?:\.(\d+))?", str(text))
    if not hit or str(text).startswith("Not within"):
        return None, 0
    value = float(hit[0].replace(",", ""))
    return (-value if str(text).strip().startswith("-") else value), 0.5 * 10 ** -len(hit[1] or "")


def check_roi(rep, inputs_path, doc_path):
    file, inputs = pathlib.Path(doc_path).name, json.loads(pathlib.Path(inputs_path).read_text(encoding="utf-8-sig"))
    whole = all(inputs.get(k) for k in ("capital", "savings")) and all(num(r.get("amount")) for k in ("capital", "running") for r in inputs.get(k) or []) \
        and all(num(r.get("baseline")) and all(num((r.get("percent") or {}).get(c)) for c in ("low", "base", "high")) for r in inputs["savings"])
    if not whole:
        return rep.skip(file, "ROI", "Payback, ROI and present value", "A cost or a saving is empty in the ROI inputs, so there is no return to check")
    try:
        from docx import Document
    except ImportError:
        return rep.skip(file, "ROI", "Payback, ROI and present value", "python-docx is needed to read the solution document")
    rows = next(([[c.text.strip() for c in r.cells] for r in t.rows] for t in Document(str(doc_path)).tables if t.rows and [c.text.strip().lower() for c in t.rows[0].cells][1:] == ["low case", "base case", "high case"]), None)
    if not rows:
        return rep.skip(file, "ROI", "Payback, ROI and present value", "The document has no table with a low, a base and a high case")
    unit = float((inputs.get("display_unit") or {}).get("divide_by") or 1)
    keys = (("net", r"net saving", unit), ("payback", r"payback", 1), ("gain", r"net gain", unit), ("roi", r".*roi", 1), ("npv", r"net present value", unit))
    for i, case in enumerate(("low", "base", "high"), 1):
        own, seen = m.money(inputs, case), set()
        for r in rows[1:]:
            key = next(((k, by) for k, rx, by in keys if re.match(rx, r[0], re.I)), None)
            if not key:
                continue
            seen.add(key[0])
            value, room = printed(r[i])
            second = own[key[0]]
            rep.add(file, f"{case.capitalize()} case", r[0], "Not within the period" if value is None else value, "Not within the period" if second is None else second / key[1],
                    "years" if key[0] == "payback" else "%" if key[0] == "roi" else (inputs.get("display_unit") or {}).get("name", ""), 0, "Cash added day by day" if key[0] != "npv" else "Discounted from the last year back to the first",
                    "Compared to the printed digits", room=room + (0.003 if key[0] == "payback" else 1e-6))
        for k, rx, _ in keys:
            if k not in seen and (k != "npv" or own["npv"] is not None):
                rep.add(file, f"{case.capitalize()} case", k, "Not in the file", "Expected", "", 0)


# ---------------------------------------------------------------- output

def show(v):
    return float(f"{v:.6g}") if num(v) else v


def workbook(rep, path, name, files):
    wb = x.Workbook()
    ws = wb.active
    ws.title = "Read First"
    wrong = rep.count(DIFFERS)
    lines = [f"Second calculation: {name}", "", NOTICE, "",
             f"{rep.count(AGREES)} figures agree, {wrong} differ, {rep.count(BOTH_OPEN)} are open because the survey lacks an input, and {rep.count(SKIPPED)} could not be compared.",
             "Settle every line of the Differences sheet before the files are used." if wrong else "No difference was found between the two calculations.",
             "This check changes no file. Correct the survey or the inputs, make the files again, and run the check again.",
             f"Files compared: {', '.join(files)}", "",
             "What it cannot see: a wrong reading, a wrong choice of method, a device that nobody listed, or a rule that both calculations share. The sheet Method says what is shared."]
    for r, t in enumerate(lines, 1):
        x.put(ws, r, 1, t, bold=r in (1, 5))
    ws.column_dimensions["A"].width = 120
    heads, wide = ["File", "Item", "Figure", "In the file", "Second calculation", "Unit", "Difference, %", "Allowed, %", "Result", "Second method", "Note"], [30, 30, 42, 18, 18, 12, 12, 11, 14, 48, 60]
    row = lambda r: [r["file"], r["item"], r["what"], show(r["first"]), show(r["second"]), r["unit"], r["difference_percent"], r["allowed_percent"], r["status"], r["method"], r["note"]]
    red = x.PatternFill("solid", fgColor="F6C9BE")
    for title, keep in (("Differences", [r for r in rep.rows if r["status"] == DIFFERS]), ("All Figures", [r for r in rep.rows if r["status"] in (AGREES, DIFFERS)])):
        ws = wb.create_sheet(title)
        end = x.table(ws, 1, heads, [row(r) for r in keep] or [["None found"]], wide)
        for r in range(2, end):
            if ws.cell(r, 9).value == DIFFERS:
                ws.cell(r, 9).fill = red
        ws.freeze_panes = "D2"
        if keep:
            ws.auto_filter.ref = f"A1:K{end - 1}"
    ws = wb.create_sheet("Not Compared")
    x.table(ws, 1, ["File", "Item", "Figure", "In the file", "Unit", "State", "Why"], [[r["file"], r["item"], r["what"], show(r["first"]), r["unit"], r["status"], r["note"]] for r in sorted(rep.rows, key=lambda r: r["status"]) if r["status"] in (SKIPPED, BOTH_OPEN)] or [["None"]], [30, 30, 44, 16, 12, 14, 80])
    ws = wb.create_sheet("Published Examples")
    x.put(ws, 1, 1, "The second method on worked examples that others published. It shows that the method is right, not that this site's readings are.", wrap=False)
    x.table(ws, 3, ["Example", "Given", "Printed result", "Second method", "Unit", "Result", "Source", "Link"],
            [[w, g, want, show(got), u, AGREES if ok else DIFFERS, s, link] for w, g, u, want, got, ok, s, link in m.published()], [44, 44, 14, 14, 9, 11, 60, 80])
    ws = wb.create_sheet("Method")
    x.table(ws, 1, ["Subject", "What is separate, and what is shared"], SHARED, [28, 130])
    ws = wb.create_sheet("Engineer")
    x.put(ws, 1, 1, "To be filled in by the engineer who checks the calculations. The software leaves it empty.", bold=True, wrap=False)
    end = x.table(ws, 3, ["What was checked", "Result", "Name", "Qualification", "Date", "Signature"],
                  [[t, "", "", "", "", ""] for t in ("Readings compared with the site records", "Method suits the equipment", "Assumptions accepted", "Every difference settled", "Figures released for use")], [46, 30, 26, 26, 14, 26])
    for r in range(4, end):
        for c in range(2, 7):
            ws.cell(r, c).fill = x.INPUT
    for ws in wb:
        x.page(ws)
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


SHARED = [
    ["Survey", "Shared. Both read the same survey.json. Only a person can compare the readings with the site."],
    ["Code", "Separate. This skill has its own reader and formulas, and uses nothing from the scripts that made the files."],
    ["Water", "Separate form of the formula: litres, gallons and feet, or strips instead of pi. Hazen-Williams itself is shared, and its result is also shown as a Darcy friction factor."],
    ["Electricity", "Separate: waves added over a cycle, and the power triangle. The power factor and the phases of the survey are shared."],
    ["Cooling", "Separate form: kcal per hour and 3024 for each TR. Heat = flow x temperature difference is shared."],
    ["Bills", "Separate: each bill is spread over its days. A day covered twice counts once here, so overlapping bills show as a difference."],
    ["Counts", "Separate count of points, devices and cable from the survey. The rules are shared: which devices belong to the base scope, 31 devices on a trunk, the spare and the wastage."],
    ["ROI", "Separate: cash added day by day, and the present value worked from the last year back. The inputs and the rule of equal yearly amounts are shared."],
    ["Not covered", "Accessory allowances, man-hours, the choice of a controller frame, the ranking of ROI inputs, the budget limits and the text of the documents."],
    ["Allowed difference", "1% for engineering figures, because constants are rounded differently. 10% for the voltage drop, where the second model is stricter. Counts must be equal. These limits are working values."]]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("survey")
    ap.add_argument("output", help="workbook to write")
    for f in ("calculations", "io", "bom", "roi", "solution", "json"):
        ap.add_argument(f"--{f}")
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args()
    files = [f for f in (a.calculations, a.io, a.bom, a.solution) if f]
    if bool(a.roi) != bool(a.solution):
        ap.error("--roi and --solution belong together")
    if not files:
        ap.error("name at least one file to check")
    for f in [a.survey, a.roi, *files]:
        if f and not pathlib.Path(f).is_file():
            ap.error(f"{f} does not exist")
        if f and pathlib.Path(f).resolve() == pathlib.Path(a.output).resolve():
            ap.error("the output must be a new file")
    survey, rep = Survey(a.survey), Report()
    if a.calculations:
        check_calculations(rep, survey, a.calculations)
    if a.io:
        check_io(rep, survey, a.io)
    if a.bom:
        check_bom(rep, survey, a.bom)
    if a.solution:
        check_roi(rep, a.roi, a.solution)
    name = (survey.raw.get("project") or {}).get("name") or "site"
    workbook(rep, a.output, name, [pathlib.Path(f).name for f in files])
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps({"notice": NOTICE, "agree": rep.count(AGREES), "differ": rep.count(DIFFERS), "not_compared": rep.count(SKIPPED), "open_in_both": rep.count(BOTH_OPEN), "results": rep.rows}, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {a.output}: {rep.count(AGREES)} agree, {rep.count(DIFFERS)} differ, {rep.count(BOTH_OPEN)} open in both, {rep.count(SKIPPED)} not compared")
    wrong = [r for r in rep.rows if r["status"] == DIFFERS]
    for r in wrong[:20]:
        print(f"CHECK   {r['file']}, {r['item']}, {r['what']}: {show(r['first'])} in the file, {show(r['second'])} by the second calculation {r['unit']}. {r['note']}".rstrip(" ."))
    if len(wrong) > 20:
        print(f"CHECK   {len(wrong) - 20} more in the workbook")
    print(f"NOTE    {NOTICE}")
    if wrong and a.strict:
        sys.exit(1)


if __name__ == "__main__":
    main()
