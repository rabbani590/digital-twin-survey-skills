"""The second method for every figure. Standard library only.

Nothing here comes from the scripts that made the figures: no import, no shared constant, no shared survey reader.
Where a published formula exists in another form, that form is used, such as gallons and feet for a pump.
"""
import datetime
import math
from fractions import Fraction

GPM = 0.003785411784 * 60      # m³/h in one US gallon per minute
FOOT = 0.3048
HP = 0.745699872               # kW
KCAL_TR = 3024                 # kcal/h in one ton of refrigeration
KJ_KCAL = 4.1868


# ---------------------------------------------------------------- water

def round_area(diameter, strips=20000):
    """Area of a circle from thin strips, without pi."""
    r, w = diameter / 2, diameter / strips
    return sum(2 * math.sqrt(r * r - (-r + (i + 0.5) * w) ** 2) * w for i in range(strips))


def litres(length=None, width=None, diameter=None, depth=0):
    """Volume in litres, from decimetres."""
    if diameter is not None:
        return round_area(diameter * 10) * depth * 10
    return (length * 10) * (width * 10) * (depth * 10)


def hours_of_water(volume_m3, use_m3_day):
    """Minutes until the tank is empty, as hours."""
    return volume_m3 / (use_m3_day / 1440) / 60


def speed(flow_m3h, inside_mm):
    """Litres per second, divided by the litres in one metre of pipe."""
    return (flow_m3h / 3.6) / (round_area(inside_mm / 100) * 10)


def friction(flow_m3h, inside_mm, length_m, c):
    """Hazen-Williams in gallons, inches and psi: 4.52 Q^1.85 / (C^1.85 d^4.87) psi per foot. 1 psi = 2.31 ft of water."""
    psi = 4.52 * (flow_m3h / GPM) ** 1.85 / (c ** 1.85 * (inside_mm / 25.4) ** 4.87) * length_m / FOOT
    return psi * 2.31 * FOOT


def darcy_factor(loss_m, flow_m3h, inside_mm, length_m):
    """The Darcy friction factor that this loss would mean. Water in ordinary pipe lies between about 0.008 and 0.1."""
    v = speed(flow_m3h, inside_mm)
    return loss_m * (inside_mm / 1000) * 2 * 9.80665 / (length_m * v * v)


def water_power(flow_m3h, head_m, density=1000):
    """Gallons per minute x feet x specific gravity / 3960, in horsepower, then kW."""
    return (flow_m3h / GPM) * (head_m / FOOT) * (density / 999) / 3960 * HP


def least_energy(head_m, density=1000):
    """kWh that lifting one m³ takes when nothing is lost."""
    return density * 9.80665 * head_m / 3.6e6


# ---------------------------------------------------------------- electricity

def wave_power(volts, amps, power_factor=1.0, phases=3, steps=720):
    """kW from the voltage and current waves of each phase, added over one cycle."""
    u = volts * math.sqrt(2) / (math.sqrt(3) if phases == 3 else 1)
    i, lag, total = amps * math.sqrt(2), math.acos(power_factor), 0.0
    for k in range(steps):
        t = 2 * math.pi * k / steps
        for p in range(phases):
            a = t - 2 * math.pi * p / phases
            total += u * math.sin(a) * i * math.sin(a - lag)
    return total / steps / 1000


def capacitor(kw, now, target):
    """Reactive power before, less after, each from the power triangle S² = P² + Q²."""
    q = lambda pf: math.sqrt(max(0.0, (kw / pf) ** 2 - kw ** 2))
    return q(now) - q(target)


def day_by_day(kw, hours, days):
    """kWh added one day at a time. A part of a day at the end counts as a part."""
    total, left = 0.0, days
    while left > 0:
        total += kw * hours * min(1, left)
        left -= 1
    return total


def end_voltage(watts, ohms, supply=24.0):
    """Voltage at a load that always takes the same watts. The current rises as the voltage falls. None when it cannot run."""
    inside = supply ** 2 - 4 * watts * ohms
    return (supply + math.sqrt(inside)) / 2 if inside >= 0 else None


# ---------------------------------------------------------------- cooling

def tons(flow_m3h, warm_c, cold_c, density=1000, kj_kgk=4.186):
    """kg/h x kcal/kg°C x temperature difference / 3024."""
    return flow_m3h * density * (kj_kgk / KJ_KCAL) * (warm_c - cold_c) / KCAL_TR


def ton_kw(tr):
    return tr * KCAL_TR * KJ_KCAL / 3600


# ---------------------------------------------------------------- bills

def ledger(bills):
    """{day: quantity}. Each bill is spread over its days, and a day that two bills cover is listed apart."""
    days, twice = {}, set()
    for b in bills:
        first, last = datetime.date.fromisoformat(b["from"]), datetime.date.fromisoformat(b["to"])
        n = last.toordinal() - first.toordinal() + 1
        for k in range(n):
            d = first.toordinal() + k
            if d in days:
                twice.add(d)
            days[d] = days.get(d, 0.0) + b["quantity"] / n
    return days, twice


# ---------------------------------------------------------------- channels, trunks, cable

def with_spare(count, spare):
    """Whole channels to provide, in exact fractions."""
    need = Fraction(count) * (100 + Fraction(str(spare))) / 100
    return int(need) + (need.denominator != 1)


def fill(items, size):
    """Boxes used when items go in one at a time and a new box opens when the last is full."""
    boxes, room = 0, 0
    for _ in range(items):
        if not room:
            boxes, room = boxes + 1, size
        room -= 1
    return boxes


def metres_to_buy(lengths, waste, pack=0):
    """Whole metres, or whole packs, in exact fractions."""
    need = sum((Fraction(str(x)) for x in lengths), Fraction(0)) * (100 + Fraction(str(waste))) / 100
    pack = Fraction(str(pack or 1))
    n = need / pack
    return float((int(n) + (n.denominator != 1)) * pack)


def modbus_seconds(values, baud, answer_ms, ascii_mode=False):
    """Time line of one request and one answer for each value of two registers. RTU: 8 and 9 characters, each followed by 3.5 of silence. ASCII: 17 and 19 characters of 10 bits."""
    at = 0.0
    for _ in range(values):
        for chars in ((17, 19) if ascii_mode else (8 + 3.5, 9 + 3.5)):
            at += chars * (10 if ascii_mode else 11) / baud
        at += answer_ms / 1000
    return at


# ---------------------------------------------------------------- return on investment

def money(inputs, case, steps=365):
    """Cash day by day for the running total, and year by year from the last to the first for the present value."""
    cost = sum(Fraction(str(r["amount"])) for r in inputs["capital"])
    run = sum(Fraction(str(r["amount"])) for r in inputs["running"])
    gain = sum(Fraction(str(r["baseline"])) * Fraction(str(r["percent"][case])) / 100 for r in inputs["savings"])
    years = inputs.get("period_years") or 5
    ramp = inputs.get("first_year_percent")
    ramp = Fraction(50 if ramp is None else str(ramp)) / 100
    yearly = [gain * (ramp if y == 0 else 1) - run for y in range(years)]
    balance, below = -cost, 0
    for y, cash in enumerate(yearly):
        for d in range(steps):
            balance += cash / steps
            if balance < 0:
                below = y * steps + d + 1
    out = {"net": float(gain - run), "gain": float(balance), "roi": float(balance / cost * 100) if cost else None, "payback": None if balance < 0 else (below + 0.5) / steps if below else 0.0, "npv": None}
    rate = inputs.get("discount_percent")
    if rate is not None:
        value = 0.0
        for cash in reversed(yearly):
            value = (value + float(cash)) / (1 + rate / 100)
        out["npv"] = value - float(cost)
    return out


# ---------------------------------------------------------------- published worked examples

BEE = "Bureau of Energy Efficiency (India)"
F = lambda f: (f - 32) / 1.8


def _payback(capital, saving, running, years):
    return money({"capital": [{"amount": capital}], "running": [{"amount": running}], "savings": [{"baseline": saving, "percent": {"base": 100}}], "period_years": years, "first_year_percent": 100}, "base")["payback"]


def _npv(capital, flows, rate):
    value = 0.0
    for x in reversed(flows):
        value = (value + x) / (1 + rate / 100)
    return value - capital


# (what, given, unit, printed result, half of the last printed digit or the rounding of the source, function, source, link)
PUBLISHED = [
    ("Hydraulic power of a cooling water pump", "0.40 m³/s, 54 m, 996 kg/m³", "kW", 211, 0.5, lambda: water_power(0.40 * 3600, 54, 996),
     f"{BEE}, Energy performance assessment of water pumps, worked example", "https://beeindia.gov.in/sites/default/files/4Ch7.pdf"),
    ("Efficiency from electricity to water, the same pump", "325 kW of input power", "%", 65, 0.5, lambda: least_energy(54, 996) / (325 / 1440) * 100,
     f"{BEE}, Energy performance assessment of water pumps, worked example", "https://beeindia.gov.in/sites/default/files/4Ch7.pdf"),
    ("Capacitor power", "627 kW, power factor 0.72 to 0.95", "kVAr", 398, 0.5, lambda: capacitor(627, 0.72, 0.95),
     f"{BEE}, Electrical system, 1.4", "https://www.beeindia.gov.in/sites/default/files/3Ch1.pdf"),
    ("Cooling load of a chiller", "2,310 gpm, 54.4 °F to 44.0 °F", "TR", 1000, 5, lambda: tons(2310 * GPM, F(54.4), F(44.0)),
     "Oak Ridge National Laboratory, Process cooling training, session 3 (2022)", "https://bptraining.ornl.gov/wp-content/uploads/2022/06/ProcessCooling_VINPLT_Session-3_2022.pdf"),
    ("Power of the compressor", "4,160 V, 100 A, power factor 0.90", "kW", 648.5, 0.2, lambda: wave_power(4160, 100, 0.9),
     "Oak Ridge National Laboratory, Process cooling training, session 3 (2022)", "https://bptraining.ornl.gov/wp-content/uploads/2022/06/ProcessCooling_VINPLT_Session-3_2022.pdf"),
    ("Friction loss by Hazen-Williams", "40 gpm, 2 inch, 8 ft, C 150", "ft", 0.248, 0.0025, lambda: friction(40 * GPM, 50.8, 8 * FOOT, 150) / FOOT,
     "Miami County (Indiana) health department, force main example", "https://www.in.gov/localhealth/miamicounty/files/Hazen-Williams-Equationad.pdf"),
    ("Simple payback", "2,220,000 cost, 486,000 saved and 42,000 running cost a year", "years", 5.0, 0.05, lambda: _payback(2220000, 486000, 42000, 6),
     f"{BEE}, Financial analysis, chapter 11", "https://beeindia.gov.in/sites/default/files/4Ch11.pdf"),
    ("Net present value, equal savings", "30,000 cost, 6,000 a year, 10 years, 8%", "", 10254, 10, lambda: _npv(30000, [6000] * 10, 8),
     f"{BEE}, Financial analysis, chapter 11. The source uses rounded factors", "https://beeindia.gov.in/sites/default/files/4Ch11.pdf"),
    ("Net present value, falling savings", "30,000 cost, 6,600 falling to 5,400, 10 years, 8%", "", 10867.80, 10, lambda: _npv(30000, [6600] * 2 + [6300] * 2 + [6000] * 2 + [5700] * 2 + [5400] * 2, 8),
     f"{BEE}, Financial analysis, chapter 11. The source uses rounded factors", "https://beeindia.gov.in/sites/default/files/4Ch11.pdf"),
]


def published():
    """[(what, given, unit, printed, own result, agrees, source, link)]"""
    return [(w, g, u, want, got, abs(got - want) <= room, s, link) for w, g, u, want, room, f, s, link in PUBLISHED for got in [f()]]
