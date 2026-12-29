"""Calculations from survey.json: tanks, pipes, pumps, electrical load, cooling, consumption, balances, savings and monitoring points.

Each calculation has one formula text. Python works it out, and the workbook holds the same formula, so both give the same number.
A missing input leaves the result open and is named. Nothing is filled in from experience except the values in ASSUMED, which are marked.
"""
import datetime
import math
import re
import statistics

import survey_common as sc

OPEN, DONE, ASSUMES, CHECK = "Open", "Calculated", "Uses an assumption", "Check the inputs"
ASSUMED = {"days": (365, "Assumption: runs every day. Set design.operating_days"),
           "low": (0, "Assumption: usable down to the floor. Measure the lowest usable level"),
           "fire": (0, "Assumption: no fire reserve recorded in this tank. Confirm")}
WATER = {"rho": (1000, "Water, rounded"), "cp": (4.186, "Water")}
TR_KW = 3.517
FAST = 3.0      # m/s. Only a screen that asks for a second look, not a design limit
DIFFERS = 10    # percent between two sources of one value before it is reported
SPIKE = 1.5     # times the middle value of the other bills
SOURCES = {
    "tank": ("Volume from inside dimensions", ""),
    "velocity": ("Flow divided by pipe area", ""),
    "friction": ("EPANET manual, table 3.1, Hazen-Williams, converted to metres and m³/s", "https://epanet-manual.readthedocs.io/en/latest/3_network_model.html"),
    "pump": ("Bureau of Energy Efficiency (India), Energy performance assessment of water pumps, 7.4", "https://beeindia.gov.in/sites/default/files/4Ch7.pdf"),
    "power": ("Three-phase power from line voltage and line current", ""),
    "capacitor": ("Bureau of Energy Efficiency (India), Electrical system, 1.4", "https://www.beeindia.gov.in/sites/default/files/3Ch1.pdf"),
    "cooling": ("Bureau of Energy Efficiency (India), Energy performance assessment of HVAC systems, 9.3 to 9.5", "https://beeindia.gov.in/sites/default/files/4Ch9.pdf"),
    "leak": ("US EPA, WaterSense at Work, section 2.3: read the meter twice while all water uses are off", "https://www.epa.gov/system/files/documents/2023-05/ws-commercial-watersense-at-work_Section_2.3_Leak_detection.pdf"),
    "sum": ("Sum, difference or average of the recorded figures", "")}
LABEL = {"flow_m3h": "Flow", "head_m": "Total head", "input_kw": "Electrical input power, measured", "hours_per_day": "Running hours", "needed_hours_per_day": "Hours needed",
         "required_head_m": "Head that the system needs", "rated_flow_m3h": "Rated flow", "rated_head_m": "Rated head", "motor_kw": "Motor rating", "pump_efficiency_percent": "Rated pump efficiency",
         "motor_efficiency_percent": "Rated motor efficiency", "inside_length_m": "Inside length", "inside_width_m": "Inside width", "inside_diameter_m": "Inside diameter", "water_depth_m": "Water depth to the overflow",
         "low_level_m": "Lowest usable level", "volume_m3": "Stated volume", "fire_reserve_m3": "Fire reserve", "daily_use_m3": "Daily use", "level_drop_m": "Level drop in the test", "level_drop_hours": "Length of the test",
         "inside_diameter_mm": "Inside diameter", "pipe_length_m": "Pipe length", "roughness_c": "Hazen-Williams C", "volts": "Voltage", "amps": "Current", "power_factor": "Power factor", "rated_kva": "Rated power",
         "supply_c": "Supply temperature", "return_c": "Return temperature", "rated_cooling_kw": "Rated cooling", "rated_cop": "Rated COP", "density_kg_m3": "Density", "specific_heat_kj_kgk": "Specific heat"}
FUNCTIONS = {"SQRT": math.sqrt, "PI": lambda: math.pi, "TAN": math.tan, "ACOS": math.acos, "__builtins__": {}}


class In:
    """One input: a number, or the result of another calculation."""

    def __init__(self, label, value, unit="", origin="Survey", assumed=False):
        self.label, self.unit, self.origin, self.assumed = label, unit, origin, assumed
        self.calc = value if isinstance(value, Calc) else None
        if self.calc:
            self.origin, self.unit = f"Result {value.ref}", value.unit
        self.given = value

    @property
    def value(self):
        return self.calc.result if self.calc else self.given


class Calc:
    def __init__(self, item, title, expr, unit, inputs, source, note="", valid=None, digits=2):
        self.item, self.title, self.expr, self.unit, self.inputs = item, title, expr, unit, inputs
        self.source, self.note, self.digits, self.ref = source, note, digits, ""
        self.missing, self.result, self.status = [], None, OPEN
        for i in inputs.values():
            if i.value is None:
                self.missing += i.calc.missing or [i.calc.title] if i.calc else [f"{i.label}{f' ({i.unit})' if i.unit else ''}"]
        self.missing = list(dict.fromkeys(self.missing))
        if self.missing:
            return
        try:
            self.result = float(eval(expr.replace("^", "**"), FUNCTIONS, {k: i.value for k, i in inputs.items()}))  # expr is always a constant of this file
        except (ZeroDivisionError, ValueError, OverflowError):
            self.status, self.note = CHECK, "An input is zero or outside the possible range"
            return
        weak = any(i.assumed or i.calc and i.calc.status == ASSUMES for i in inputs.values())
        self.status = ASSUMES if weak else DONE
        problem = valid(self.result) if valid else None
        if problem or any(i.calc and i.calc.status == CHECK for i in inputs.values()):
            self.status, self.note = CHECK, problem or "It rests on a result with an unlikely input"

    def dump(self):
        r = {"ref": self.ref, "item": self.item, "title": self.title, "formula": self.expr, "result": None if self.result is None else round(self.result, 4), "unit": self.unit, "status": self.status,
             "inputs": [{"symbol": k, "name": i.label, "value": i.value, "unit": i.unit, "from": i.origin, "assumed": i.assumed} for k, i in self.inputs.items()],
             "missing": self.missing, "note": self.note, "source": SOURCES[self.source][0], "url": SOURCES[self.source][1]}
        return r


NUMBER = r"\d[\d,]*(?:\.\d+)?"


def number(text):
    text = text.strip(",")
    return float(text.replace(",", "") if re.fullmatch(r"\d{1,3}(,\d{2,3})*,\d{3}(\.\d+)?", text) else text.replace(",", "."))


def in_text(text, units):
    """The one amount with one of these units, {unit pattern: factor}. None when there is none, or when the text names different ones."""
    found = set()
    for rx, factor in units.items():
        for m in re.finditer(rf"(?<![\w.])({NUMBER})\s*(?:{rx})(?![\w³/])", str(text or ""), re.I):
            try:
                found.add(round(number(m[1]) * factor, 4))
            except ValueError:
                pass
    return found.pop() if len(found) == 1 else None


PLATE = {"motor_kw": {"kW": 1, "HP": 0.7457}, "rated_kva": {"kVA": 1, "MVA": 1000}, "rated_cooling_kw": {r"TR|tons? of refrigeration": TR_KW, "kW": 1},
         "volume_m3": {r"m³|m3|cu\.?\s?m|kL": 1, r"L|lit(?:re|er)s?|ltrs?": 0.001},
         "rated_flow_m3h": {r"m³/hr?|m3/hr?|cmh": 1, r"lpm|l/min": 0.06, r"lps|l/s": 3.6}, "rated_head_m": {r"m\s*(?:head|wc|wg)|mwc": 1}}


def kind(a):
    text = f"{a.get('type') or ''} {a.get('name') or ''}".lower().replace("_", " ")
    if a.get("type") == "pipe":
        return "pipe"
    for name, rx in (("chiller", r"\bchillers?\b(?!.*\b(pump|panel)s?\b)"), ("tower", r"cooling tower(?!.*\b(pump|fan)s?\b)"), ("pump", r"(?<!heat )(?<!vacuum )\bpumps?\b(?!.*\b(panel|room|starter)\b)"), ("transformer", r"transformer"),
                     ("compressor", r"air compressor"), ("boiler", r"\bboiler\b"), ("air", r"\bahu\b|air handling|\bfans?\b|\bfcu\b"), ("tank", r"\b(tank|sump|reservoir|cistern)\b"),
                     ("board", r"main (lt|lv)? ?(panel|switchboard|distribution board|board)|\bmdb\b|\bpcc\b")):
        if re.search(rx, text) and not (name in ("tank", "air") and sc.is_line(a) and a.get("type") not in ("tank", "water_tank", "ahu")):
            return name
    return "pipe" if sc.is_line(a) else ""


def is_safety(a):
    shared = kind(a) == "tank" and re.search(r"domestic|potable|drinking|treated|raw|soft|\band\b|&|\+|combined", str(a.get("name")), re.I)  # a tank that also serves daily use
    return bool(re.search(sc.SAFETY, sc.around(a), re.I)) and not shared


def is_water(a):
    return not a.get("medium") or bool(re.search(r"water|sewage|effluent|permeate|condensate", str(a["medium"]), re.I)) and not re.search(r"glycol|brine", str(a["medium"]), re.I)


class Site:
    def __init__(self, data):
        self.data, self.design = data, data["design"]
        self.calcs, self.checks, self.savings = [], [], []
        self.zones = sc.index(data["zones"], "id")
        self.rate = None
        self.results = {}

    # inputs
    def eng(self, a, field, plate=False):
        """An input from 'engineering', or for a rated value from the text of the nameplate rating."""
        unit, label = sc.ENGINEERING[field], LABEL[field]
        v = (a.get("engineering") or {}).get(field)
        read = (a.get("value_sources") or {}).get(f"engineering.{field}") or {}
        if v is not None:
            where = f"{read['file']}, {read.get('place') or 'place not recorded'}" if read else "Survey"
            return In(label, v, unit, where + (" (not confirmed)" if read.get("confidence") == "medium" and not read.get("checked") else ""))
        if plate and field in PLATE:
            v = in_text(a.get("rating"), PLATE[field])
            if v is not None:
                return In(label, v, unit, f"Rating '{a['rating']}'")
        return In(label, None, unit, "Missing")

    def assumed(self, key, label, unit):
        v, why = ASSUMED[key]
        return In(label, v, unit, why, True)

    def days(self):
        v = self.design.get("operating_days")
        return In("Days per year", v, "days", "Survey, design") if v else self.assumed("days", "Days per year", "days")

    def liquid(self, a, field):
        key, label, unit = {"density_kg_m3": ("rho", "Density", "kg/m³"), "specific_heat_kj_kgk": ("cp", "Specific heat", "kJ/kg·K")}[field]
        if (a.get("engineering") or {}).get(field) is not None:
            return self.eng(a, field)
        return In(label, WATER[key][0], unit, WATER[key][1]) if is_water(a) else In(f"{label} of {a['medium']}", None, unit, "Missing")

    # results
    def add(self, *args, **kw):
        c = Calc(*args, **kw)
        c.ref = f"C{len(self.calcs) + 1:03}"
        self.calcs.append(c)
        if c.status == CHECK:
            self.check(c.item, f"{c.title}: {c.note}")
        return c

    def check(self, item, text):
        if (item, text) not in self.checks:
            self.checks.append((item, text))

    def compare(self, item, what, a, b, unit):
        """Report two values of one thing that do not agree. Neither is changed."""
        if a and b and abs(a - b) / max(a, b) * 100 > DIFFERS:
            self.check(item, f"{what}: {a:.4g} {unit} against {b:.4g} {unit}. Find out which one is right")

    def save(self, item, evidence, action, energy, confirm):
        cost = None
        if energy.result is not None and self.rate and energy.unit == "kWh/year":
            cost = self.add(item, f"Cost of: {energy.title[0].lower()}{energy.title[1:]}", "E*r", "per year, in the currency of the bills", {"E": In(energy.title, energy), "r": In("Average cost per kWh", self.rate)}, "sum", digits=0,
                            note="At the average cost, which includes fixed charges. The real amount is often lower")
        self.savings.append({"item": item, "evidence": evidence, "action": action, "saving": energy, "cost": cost, "confirm": confirm})

    # equipment
    def tank(self, a):
        tag, e = a["tag"], a.get("engineering") or {}
        stated = self.eng(a, "volume_m3", True)
        depth = self.eng(a, "water_depth_m")
        if e.get("inside_diameter_m") is not None:
            shape, sides = "PI()/4*d^2", {"d": self.eng(a, "inside_diameter_m")}
        else:
            shape, sides = "L*B", {"L": self.eng(a, "inside_length_m"), "B": self.eng(a, "inside_width_m")}
        sized = all(i.value is not None for i in (*sides.values(), depth))
        gross = None
        if sized or stated.value is None:
            gross = self.add(tag, "Volume from inside dimensions", f"{shape}*D", "m³", {**sides, "D": depth}, "tank", valid=lambda v: None if v > 0 else "The volume must be above zero")
            self.compare(tag, "Tank volume, calculated and stated", gross.result, stated.value, "m³")
        fire = self.eng(a, "fire_reserve_m3")
        if fire.value is None:
            named = re.search(r"\bfire\b", f"{a.get('name')} {a.get('notes')} {a.get('rating')}", re.I)
            fire = In("Fire reserve", None, "m³", "Missing") if named else self.assumed("fire", "Fire reserve", "m³")
        possible = lambda v: None if v > 0 else "Nothing is left after the lowest level and the fire reserve"
        if sized:
            low = self.eng(a, "low_level_m")
            low = low if low.value is not None else self.assumed("low", "Lowest usable level", "m")
            usable = self.add(tag, "Usable volume", f"{shape}*(D-m)-F", "m³", {**sides, "D": depth, "m": low, "F": fire}, "tank", valid=possible)
        elif gross:
            usable = gross  # open, for the same reasons
        else:
            usable = self.add(tag, "Usable volume", "V-F", "m³", {"V": stated, "F": fire}, "tank", note="From the stated volume. Measure the inside dimensions to confirm it", valid=possible)
        self.results[tag, "usable"] = usable
        use = self.eng(a, "daily_use_m3")
        if use.value is not None or not self.design.get("water_demand_m3_day") and is_water(a):
            self.add(tag, "Storage time", "V/U*24", "h", {"V": In("Usable volume", usable), "U": use}, "tank", digits=1)
        if e.get("level_drop_m") is not None or e.get("level_drop_hours") is not None:
            lost = self.add(tag, "Loss during the night test", f"{shape}*h/t", "m³/h", {**sides, "h": self.eng(a, "level_drop_m"), "t": self.eng(a, "level_drop_hours")}, "leak",
                            note="Valid only when every inlet and outlet was closed during the test", digits=3)
            if lost.result:
                self.save(tag, f"The level fell by {e['level_drop_m']:g} m in {e['level_drop_hours']:g} h", "Look for leaks, a passing valve or an open outlet", lost, "Repeat the test with all valves closed")

    def pipe(self, a):
        tag, e, dn = a["tag"], a.get("engineering") or {}, a.get("pipe_dn_mm")
        if not e:
            return
        flow = self.eng(a, "flow_m3h")
        if flow.value is None and e.get("rated_flow_m3h") is not None:
            flow = self.eng(a, "rated_flow_m3h")
        inside = self.eng(a, "inside_diameter_mm")
        if inside.value is None and dn:
            inside = In("Inside diameter", dn, "mm", f"Assumption: equal to DN{dn:g}. Take it from the pipe standard and class", True)
        if flow.value is None and inside.value is None:
            return
        v = self.add(tag, "Water speed in the pipe" if is_water(a) else "Speed in the pipe", "Q/3600/(PI()/4*(d/1000)^2)", "m/s", {"Q": flow, "d": inside}, "velocity")
        if v.result and v.result > FAST:
            self.check(tag, f"{v.result:.1f} m/s is high for a pipe. Check the flow and the pipe size")
        if is_water(a) and (e.get("pipe_length_m") is not None or e.get("roughness_c") is not None):
            self.add(tag, "Friction loss in straight pipe", "10.667*L*(Q/3600)^1.852/(C^1.852*(d/1000)^4.871)", "m", {"L": self.eng(a, "pipe_length_m"), "Q": flow, "C": self.eng(a, "roughness_c"), "d": inside}, "friction",
                     note="Straight pipe only. Bends, valves and meters add to it. Typical C values for new pipe are in references/method.md")

    def input_power(self, a):
        """Electrical input: measured, or from volts, amps and power factor."""
        kw, tag = self.eng(a, "input_kw"), a["tag"]
        e = a.get("engineering") or {}
        if e.get("amps") is None and not (e.get("volts") is not None and kind(a) == "transformer"):
            return kw
        volts, amps, pf = self.eng(a, "volts"), self.eng(a, "amps"), self.eng(a, "power_factor")
        one, guess = a.get("phases") == 1, not a.get("phases")
        if guess and volts.value is not None and volts.value < 300:
            self.check(tag, f"{volts.value:g} V without the number of phases, so the power is not calculated. Record 'phases'")
            return kw
        kva = self.add(tag, "Apparent power", "U*I/1000" if one else "SQRT(3)*U*I/1000", "kVA", {"U": volts, "I": amps}, "power", note="Taken as three phase, because of the voltage" if guess else "", digits=1)
        self.results[tag, "kva"] = kva
        p = self.add(tag, "Active power", "S*c", "kW", {"S": In("Apparent power", kva), "c": pf}, "power", digits=1)
        self.compare(tag, "Power, calculated from amps and measured", p.result, kw.value, "kW")
        return kw if kw.value is not None else In("Electrical input power, from amps", p)

    def electrical(self, a, power):
        tag, e = a["tag"], a.get("engineering") or {}
        if kind(a) == "transformer":
            rated = self.eng(a, "rated_kva", True)
            s = self.results.get((tag, "kva"))
            load = In("Apparent power", s) if s else In("Current at full site load", None, "A", "Missing")
            use = self.add(tag, "Load on the transformer", "S/R*100", "%", {"S": load, "R": rated}, "power", note="At the moment of the reading, not the yearly peak", digits=1)
            if use.result and use.result > 100:
                self.check(tag, f"The load is {use.result:.0f}% of the rating. Check the reading and the rating")
        pf, target = e.get("power_factor"), self.design.get("target_power_factor")
        if pf is not None and (kind(a) in ("transformer", "board") or not kind(a) and power.value is not None) and (target is None or pf < target):
            kvar = self.add(tag, "Capacitor power to reach the target power factor", "P*(TAN(ACOS(p1))-TAN(ACOS(p2)))", "kVAr",
                            {"P": power, "p1": self.eng(a, "power_factor"), "p2": In("Target power factor, from the tariff or the client", target, "", "Survey, design" if target else "Missing")}, "capacitor", digits=1,
                            note="Use the average power of a normal day. An engineer checks harmonics before capacitors are chosen")
            if kvar.result:
                self.save(tag, f"Power factor {pf:g}, target {target:g}", "Check the existing capacitors first, then add correction", kvar, "What the tariff charges for a low power factor. No energy saving is claimed")

    def pump(self, a, power):
        tag, e = a["tag"], a.get("engineering") or {}
        q, h, rho = self.eng(a, "flow_m3h"), self.eng(a, "head_m"), self.liquid(a, "density_kg_m3")
        qr, hr, motor = (self.eng(a, f, True) for f in ("rated_flow_m3h", "rated_head_m", "motor_kw"))
        formula = "r*9.81*Q/3600*H/1000"
        if qr.value is not None and hr.value is not None:
            rated = self.add(tag, "Hydraulic power at the rated duty", formula, "kW", {"r": rho, "Q": qr, "H": hr}, "pump")
            if rated.result and motor.value and rated.result > motor.value:
                self.check(tag, f"The rated duty needs {rated.result:.3g} kW of hydraulic power, more than the motor rating of {motor.value:.3g} kW. One nameplate value is wrong")
        water = self.add(tag, "Hydraulic power as measured", formula, "kW", {"r": rho, "Q": q, "H": h}, "pump")

        def possible(v):
            return "Above 100% is not possible. Flow, head or power is wrong" if v > 100 else None
        eff = self.add(tag, "Efficiency from electricity to water", "W/P*100", "%", {"W": In("Hydraulic power", water), "P": power}, "pump", valid=possible, digits=1)
        self.add(tag, "Energy for each m³", "P/Q", "kWh/m³", {"P": power, "Q": q}, "pump", digits=3)
        if is_safety(a):
            return
        hours, days = self.eng(a, "hours_per_day"), self.days()
        self.add(tag, "Energy per year", "P*t*n", "kWh/year", {"P": power, "t": hours, "n": days}, "sum", digits=0)
        ep, em = self.eng(a, "pump_efficiency_percent"), self.eng(a, "motor_efficiency_percent")
        if eff.status not in (OPEN, CHECK) and ep.value and em.value and eff.result < ep.value * em.value / 100:
            s = self.add(tag, "Saving if the pump works at its rated efficiency", "(P-W/(a/100*b/100))*t*n", "kWh/year", {"P": power, "W": In("Hydraulic power", water), "a": ep, "b": em, "t": hours, "n": days}, "pump", digits=0)
            self.save(tag, f"{eff.result:.0f}% measured, {ep.value * em.value / 100:.0f}% by the ratings", "Check wear, throttling and whether the pump suits the duty", s, "Flow, head and power measured at the same time")
        need = self.eng(a, "required_head_m")
        if need.value is not None and h.value and need.value < h.value and power.value is not None:
            s = self.add(tag, "Saving at the head that the system needs", "P*(1-N/H)*t*n", "kWh/year", {"P": power, "N": need, "H": h, "t": hours, "n": days}, "pump", digits=0, note="Assumes the same flow and the same efficiency")
            self.save(tag, f"It works at {h.value:g} m, and {need.value:g} m is needed", "Lower the pressure setpoint, or change speed or impeller", s, "The lowest pressure that the farthest user accepts")
        self.hours(a, power, hours, days)

    def hours(self, a, power, hours, days):
        need = self.eng(a, "needed_hours_per_day")
        if need.value is not None and hours.value is not None and need.value < hours.value:
            s = self.add(a["tag"], "Saving from shorter running hours", "P*(t-m)*n", "kWh/year", {"P": power, "t": hours, "m": need, "n": days}, "sum", digits=0)
            self.save(a["tag"], f"Runs {hours.value:g} h a day, needed {need.value:g} h", "Set a schedule", s, "The hours with the people who use the area")

    def cooling(self, a, power):
        tag = a["tag"]
        inputs = {"r": self.liquid(a, "density_kg_m3"), "c": self.liquid(a, "specific_heat_kj_kgk"), "Q": self.eng(a, "flow_m3h"), "T2": self.eng(a, "return_c"), "T1": self.eng(a, "supply_c")}
        cool = self.add(tag, "Cooling delivered", "r*c*Q/3600*(T2-T1)", "kW", inputs, "cooling", digits=1, note="Read flow and temperatures at the same time, in steady operation",
                        valid=lambda v: None if v > 0 else "The return water must be warmer than the supply water. The sensors may be swapped")
        self.add(tag, "Cooling in tons of refrigeration", f"K/{TR_KW}", "TR", {"K": In("Cooling delivered", cool)}, "cooling", digits=1)
        if kind(a) != "chiller":
            return
        rated = self.eng(a, "rated_cooling_kw", True)
        cop = self.add(tag, "COP", "K/P", "", {"K": In("Cooling delivered", cool), "P": power}, "cooling", note="Chiller only, when the power is that of the chiller alone",
                       valid=lambda v: "Above 12 is unlikely for a chiller. Check flow, temperatures and power" if v > 12 else None)
        self.add(tag, "Power for each TR", f"P/(K/{TR_KW})", "kW/TR", {"P": power, "K": In("Cooling delivered", cool)}, "cooling")
        self.add(tag, "Load on the chiller", "K/R*100", "%", {"K": In("Cooling delivered", cool), "R": rated}, "cooling", digits=0, valid=lambda v: "Far above the rating. Check flow and temperatures" if v > 120 else None)
        best, hours, days = self.eng(a, "rated_cop"), self.eng(a, "hours_per_day"), self.days()
        if cop.status in (DONE, ASSUMES) and best.value and cop.result < best.value:
            s = self.add(tag, "Saving at the rated COP", "(P-K/b)*t*n", "kWh/year", {"P": power, "K": In("Cooling delivered", cool), "b": best, "t": hours, "n": days}, "cooling", digits=0,
                         note="The rated COP holds at rated load and temperatures, so this is an upper limit")
            self.save(tag, f"COP {cop.result:.1f}, rated {best.value:g}", "Check water flow, tube cleaning, refrigerant charge and setpoint", s, "The rated COP at the measured load and temperatures")
        self.hours(a, power, hours, days)

    def fan(self, a, power):
        if a.get("airflow_m3h") and power.value is not None:
            self.add(a["tag"], "Fan power for each m³/s", "P/(Q/3600)", "kW per m³/s", {"P": power, "Q": In("Airflow", a["airflow_m3h"], "m³/h")}, "sum")
        self.hours(a, power, self.eng(a, "hours_per_day"), self.days())

    # bills
    def bills(self):
        groups = {}
        for c in self.data["consumption"]:
            c = {**c, "unit": str(c["unit"]).strip()}
            unit, f = {"kl": ("m³", 1), "m3": ("m³", 1), "m³": ("m³", 1), "cum": ("m³", 1), "l": ("m³", .001), "litre": ("m³", .001), "litres": ("m³", .001), "kwh": ("kWh", 1), "units": ("kWh", 1) if c["medium"] == "electricity" else ("units", 1),
                       "mwh": ("kWh", 1000)}.get(c["unit"].lower(), (c["unit"], 1))
            c.update(unit=unit, quantity=None if c.get("quantity") is None else c["quantity"] * f, start=datetime.date.fromisoformat(c["from"]), end=datetime.date.fromisoformat(c["to"]))
            c["days"] = (c["end"] - c["start"]).days + 1
            groups.setdefault((c["medium"], unit, c.get("meter") or c.get("name") or "Site", c.get("boundary"), c.get("side")), []).append(c)
        self.groups, totals = groups, {}
        for key, rows in groups.items():
            medium, unit, name, boundary, side = key
            rows.sort(key=lambda c: c["start"])
            label = f"{name}, {medium}" if medium not in name.lower() else name
            for a, b in zip(rows, rows[1:]):
                if b["start"] <= a["end"]:
                    self.check(label, f"{a['id']} and {b['id']} cover the same days, so the total counts them twice")
                elif (b["start"] - a["end"]).days > 1:
                    self.check(label, f"No figure between {a['end']} and {b['start']}")
            full = [c for c in rows if c["quantity"] is not None]
            for c in rows:
                if c["quantity"] is None:
                    self.check(label, f"{c['id']} has no quantity")
            if not full:
                continue
            n = len(full)
            total, days = In(f"Total of {n} figure(s)", sum(c["quantity"] for c in full), unit, "Consumption sheet"), In("Days covered", sum(c["days"] for c in full), "days", "Consumption sheet")
            daily = self.add(label, "Average use per day", "Q/n", f"{unit}/day", {"Q": total, "n": days}, "sum")
            if len(full) >= 4:
                for c in full:
                    others = statistics.median(x["quantity"] / x["days"] for x in full if x is not c)
                    if others and c["quantity"] / c["days"] > SPIKE * others:
                        self.check(label, f"{c['id']}: {c['quantity'] / c['days']:.4g} {unit}/day, against {others:.4g} in the other periods. Ask what happened")
            paid = [c for c in full if c.get("cost") is not None]
            if paid:
                rate = self.add(label, f"Average cost per {unit}", "K/Q", f"per {unit}", {"K": In("Cost", sum(c["cost"] for c in paid), "", "Consumption sheet"), "Q": In("Quantity with a cost", sum(c["quantity"] for c in paid), unit, "Consumption sheet")}, "sum",
                                note="Total cost divided by total quantity, so fixed charges are inside")
                if medium == "electricity" and side != "out" and (self.rate is None):
                    self.rate = rate
                totals[key, "rate"] = rate
            area = self.design.get("floor_area_m2")
            if area and 350 <= days.value <= 380 and side != "out":
                self.add(label, "Use per m² and year", "D*365/A", f"{unit}/m²", {"D": In("Average use per day", daily), "A": In("Floor area", area, "m²", "Survey, design")}, "sum", digits=1)
            totals[key] = total, min(c["start"] for c in full), max(c["end"] for c in full), days.value
        names = {b.get("id"): b.get("name") or b.get("id") for b in self.data["boundaries"]}
        for medium, unit, boundary in dict.fromkeys((k[0], k[1], k[3]) for k in groups if k[3]):
            side = {s: [k for k in groups if (k[0], k[1], k[3], k[4]) == (medium, unit, boundary, s)] for s in ("in", "out")}
            if not side["in"] or not side["out"]:
                continue
            label, every = f"{names.get(boundary, boundary)}, {medium}", side["in"] + side["out"]
            spans = {totals[k][1:] if k in totals else None for k in every}
            if len(spans) > 1 or None in spans:
                self.check(label, "The meters going in and out do not cover the same days, so no balance is made")
                continue
            inputs, expr = {}, {}
            for s, letter in (("in", "a"), ("out", "b")):
                for i, k in enumerate(side[s], 1):
                    inputs[f"{letter}{i}"] = In(f"{k[2]} ({s})", totals[k][0].value, unit, "Consumption sheet")
                expr[s] = "+".join(f"{letter}{i}" for i in range(1, len(side[s]) + 1))
            bad = lambda v: "More goes out than in. A meter is wrong, missing or listed on the wrong side" if v < 0 else None
            lost = self.add(label, "Not accounted for", f"({expr['in']})-({expr['out']})", unit, inputs, "sum", valid=bad)
            self.add(label, "Share not accounted for", f"X/({expr['in']})*100", "%", {"X": In("Not accounted for", lost), **{k: v for k, v in inputs.items() if k[0] == "a"}}, "sum", digits=1)
            if lost.status == DONE and lost.result:
                self.save(label, f"{lost.result:.4g} {unit} went in and was not measured going out, in {totals[every[0]][3]} days", "Check for users without a meter, then meter errors, then leaks or losses", lost, "That every user inside the boundary has a meter")

    def run(self):
        self.bills()
        for a in self.data["assets"]:
            k, e = kind(a), a.get("engineering") or {}
            if is_safety(a) and not e:
                continue  # a fire pump is not judged by its energy, and nothing on it is measured for that
            if k == "tank":
                self.tank(a)
            elif k == "pipe":
                self.pipe(a)
            if k in ("pump", "chiller", "air", "transformer", "board", "compressor") or e.get("amps") is not None:
                power = self.input_power(a)
                if k == "pump":
                    self.pump(a, power)
                    if a.get("pipe_dn_mm") and (e.get("flow_m3h") or e.get("rated_flow_m3h")):
                        self.pipe(a)
                elif k == "chiller" or k == "air" and e.get("supply_c") is not None:
                    self.cooling(a, power)
                if k == "air":
                    self.fan(a, power)
                self.electrical(a, power)
        self.storage()
        return self

    def storage(self):
        demand = self.design.get("water_demand_m3_day")
        tanks = [a for a in self.data["assets"] if (a["tag"], "usable") in self.results and is_water(a) and not is_safety(a) and not re.search(r"sew|effluent|waste|drain|\bstp\b|\betp\b|chilled|condenser|expansion|hot water|raw", sc.around(a), re.I)]
        if demand and tanks:
            inputs = {f"V{i}": In(f"Usable volume, {a['tag']}", self.results[a["tag"], "usable"]) for i, a in enumerate(tanks, 1)}
            self.add("Site", "Storage time of the clean water tanks together", f"({'+'.join(inputs)})/U*24", "h", {**inputs, "U": In("Water demand of the site", demand, "m³/day", "Survey, design")}, "tank", digits=1,
                     note="Waste, raw, hot and chilled water tanks are left out")


# What a figure needs, for the list of monitoring points: {kind: [(figure, [(measurement, words that show it is there, what to select it by)])]}
POWER = ("Electrical energy", r"energy meter|power meter|multi-?function meter|\bkwh\b|power analy|energy analy", "power")
FLOW = ("Water flow", r"(water|flow|btu|heat|energy|cooling).{0,12}meter.*|flow (sensor|transmitter)", "flow")
NEEDS = {
    "pump": [("Energy for each m³ pumped", [POWER, FLOW]), ("Pump efficiency", [POWER, FLOW, ("Pressure before and after the pump", r"pressure (transmitter|sensor|transducer)", "head")])],
    "tank": [("Storage time and night leak test", [("Level", r"level (transmitter|sensor|meter)|ultrasonic level|radar level", "level")])],
    "chiller": [("COP and kW/TR", [POWER, ("Cooling energy: flow, supply and return temperature", r"btu|thermal energy|heat meter|cooling energy", "flow")])],
    "transformer": [("Load, peak and power factor", [POWER])],
    "board": [("Site energy, peak and power factor", [POWER])],
    "compressor": [("Energy for each m³ of air", [POWER, ("Compressed air flow", r"air flow|compressed air.*meter|thermal mass", "flow")])],
    "tower": [("Make-up and bleed water", [("Make-up water flow", r"make-?up.*meter|water meter|water flow meter", "flow"), ("Bleed water flow", r"(bleed|blow-?down).*meter", "flow")])],
    "boiler": [("Energy for each unit of steam or heat", [("Fuel use", r"(gas|fuel|oil).*(meter|flow)", "flow"), ("Steam or heat output", r"steam.*(meter|flow)|heat meter", "flow")])],
    "air": [("Fan energy", [POWER])]}


def selection(a, by):
    e, out = a.get("engineering") or {}, []
    if by == "power":
        out = [f"breaker {a['breaker_a']:g} A" if a.get("breaker_a") else "", f"{e['amps']:g} A seen" if e.get("amps") is not None else "", f"rating {a['rating']}" if a.get("rating") else ""]
    elif by == "flow":
        q = e.get("flow_m3h") or e.get("rated_flow_m3h") or in_text(a.get("rating"), PLATE["rated_flow_m3h"])
        out = [f"DN{a['pipe_dn_mm']:g}" if a.get("pipe_dn_mm") else "pipe size not recorded", f"about {q:g} m³/h" if q else "flow not recorded"]
    elif by == "head":
        h = max((e[k] for k in ("head_m", "rated_head_m") if e.get(k) is not None), default=None)
        out = [f"{h:g} m of head, about {h / 10.2:.1f} bar, plus the static pressure" if h else "pressure not recorded"]
    elif by == "level":
        out = [f"range of at least {e['water_depth_m']:g} m" if e.get("water_depth_m") else "water depth not recorded"]
    return ", ".join(x for x in out if x)


def monitoring(data):
    """What must be measured to follow each figure, and what the survey already has for it. A proposal only: nothing is added to the survey."""
    near, rows, left = {}, {}, []
    for d in data["devices"]:
        if d.get("asset") and d["tag"] not in sc.replaced(data):
            near.setdefault(d["asset"], []).append(d)
    for a in data["assets"]:
        k = kind(a)
        if k not in NEEDS:
            continue
        if a.get("monitor") is False or is_safety(a):
            left.append((a["tag"], "The client does not want it monitored" if a.get("monitor") is False else "Life-safety equipment. Follow the rules of its own system"))
            continue
        for figure, needs in NEEDS[k]:
            for what, rx, by in needs:
                have = [d for d in near.get(a["tag"], []) if re.search(rx, sc.own_text(d), re.I)]
                if have:
                    status = "Have, existing" if any(d.get("status") == "existing" for d in have) else "In the survey, new" if any(d.get("status") == "new" for d in have) else "In the survey, status not confirmed"
                    status += "" if any(sc.in_base(d) for d in have) else ", option"
                else:
                    status = "Missing"
                key = (sc.around(a).split("  ")[0] and re.sub(r"[\s#-]*\d+$", "", str(a.get("name") or k)), what, status, selection(a, by))
                row = rows.setdefault(key, {"tags": [], "figures": [], "devices": []})
                if a["tag"] not in row["tags"]:
                    row["tags"].append(a["tag"])
                if figure not in row["figures"]:
                    row["figures"].append(figure)
                row["devices"] += [d["tag"] for d in have if d["tag"] not in row["devices"]]
    for b in data["boundaries"]:
        if not b.get("meters"):
            rows[(b.get("name") or b.get("id"), "Meters going in and out", "Missing", "")] = {"tags": [b.get("id") or ""], "figures": ["Balance of the boundary"], "devices": []}
    return [{"equipment": n, "tags": r["tags"], "measure": w, "figures": r["figures"], "status": s, "devices": r["devices"], "select": sel} for (n, w, s, sel), r in rows.items()], left
