"""Turn a line of the point map into a question, and raw bytes into a value. Nothing is guessed: what the map leaves open stays open."""
import json
import math
import re
import struct

TYPES = {"INT16": (1, "h"), "UINT16": (1, "H"), "INT32": (2, "i"), "UINT32": (2, "I"), "FLOAT32": (2, "f"), "INT64": (4, "q"), "UINT64": (4, "Q"), "FLOAT64": (4, "d")}
SAME = {"SHORT": "INT16", "WORD": "UINT16", "USHORT": "UINT16", "DINT": "INT32", "DWORD": "UINT32", "UDINT": "UINT32", "LONG": "INT32", "ULONG": "UINT32", "FLOAT": "FLOAT32", "REAL": "FLOAT32", "DOUBLE": "FLOAT64",
        "S16": "INT16", "U16": "UINT16", "S32": "INT32", "U32": "UINT32", "F32": "FLOAT32", "S64": "INT64", "U64": "UINT64", "F64": "FLOAT64"}
# (low word first, low byte first)
ORDERS = {"high word first": (False, False), "low word first": (True, False), "high word first, low byte first": (False, True), "low word first, low byte first": (True, True)}
LETTERS = {"ABCD": "high word first", "CDAB": "low word first", "BADC": "high word first, low byte first", "DCBA": "low word first, low byte first"}
OBJECTS = {"AI": 0, "AO": 1, "AV": 2, "BI": 3, "BO": 4, "BV": 5, "MSI": 13, "MSO": 14, "MSV": 19}
# BACnet engineering units that building points use, from the enumeration of the standard
UNITS = {2: "mA", 3: "A", 5: "V", 6: "kV", 8: "VA", 9: "kVA", 11: "var", 12: "kvar", 15: "cos φ", 18: "Wh", 19: "kWh", 27: "Hz", 47: "W", 48: "kW", 49: "MW", 53: "Pa", 54: "kPa", 55: "bar", 56: "psi", 62: "°C", 63: "K", 64: "°F",
         72: "min", 71: "h", 73: "s", 74: "m/s", 80: "m³", 82: "L", 85: "m³/s", 87: "L/s", 88: "L/min", 95: "", 96: "ppm", 98: "%", 29: "%RH", 135: "m³/h", 136: "L/h", 146: "MWh"}


class Open(Exception):
    """The map does not say enough. The message tells what is missing."""


def text(v):
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v if v is not None else "").strip()


def number(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else None
    m = re.fullmatch(r"\s*([-+]?\d+(?:[.,]\d+)?(?:[eE][-+]?\d+)?)\s*", str(v if v is not None else ""))
    return float(m[1].replace(",", ".")) if m else None


def whole(v, low, high, what):
    n = number(v)
    if n is None or n != int(n) or not low <= n <= high:
        raise Open(f"{what} must be a whole number from {low} to {high}" if text(v) else f"{what} is missing")
    return int(n)


def register(said, function, base):
    """(function code, address in the message) of a Modbus register.

    With 'list starts at' the number is taken as printed. Without it only the classic notation is clear:
    40071 or 400071 is holding register 71, sent as address 70. 3xxxx are input registers, 1xxxx discrete inputs."""
    m = re.fullmatch(r"(0x[0-9a-f]+|\d+)(?:\s*(?:-|–|to|,|/)\s*(?:0x[0-9a-f]+|\d+))?", text(said), re.I)
    if not m:
        raise Open("register is missing" if not text(said) else f"register '{text(said)}' is not a number")
    n, f = int(m[1], 16 if m[1].lower().startswith("0x") else 10), None
    if text(function):
        f = whole(function, 1, 4, "function code")
    if text(base):
        if f is None:
            raise Open("function code is missing. 3 reads holding registers and 4 reads input registers")
        n -= whole(base, 0, 1, "'List starts at'")
    else:
        digits = m[1]
        kind = {"4": 3, "3": 4, "1": 2}.get(digits[0]) if len(digits) in (5, 6) and digits.isdigit() else None
        rest = int(digits[1:]) if kind else 0
        if not kind or not 1 <= rest <= 65536:
            raise Open("say if the maker's list starts at 0 or 1")
        if f not in (None, kind):
            raise Open(f"register {digits} and function code {f} do not fit together. Fill 'List starts at' when the number is meant as printed")
        n, f = rest - 1, kind
    if not 0 <= n <= 65535:
        raise Open("register is outside 0 to 65535")
    return f, n


def data_type(said):
    t = re.sub(r"[\s_-]", "", text(said)).upper()
    t = SAME.get(t, t)
    if t not in TYPES:
        raise Open("data type is missing" if not t else f"data type '{text(said)}' is not known. Use {', '.join(TYPES)}")
    return t


def order(said):
    """A key of ORDERS, or None when the text is empty."""
    t = text(said)
    if not t:
        return None
    if t.upper() in LETTERS:
        return LETTERS[t.upper()]
    low = t.lower()
    word = re.search(r"\b(high|low|big|little|most|least)\b[a-z -]*?\bword", low)
    byte = re.search(r"\b(high|low|big|little|most|least)\b[a-z -]*?\bbyte", low)
    plain = re.fullmatch(r"(big|little)[ -]?endian", low)
    if plain:
        return LETTERS["ABCD" if plain[1] == "big" else "DCBA"]
    small = ("low", "little", "least")
    if not word and not byte or re.search(r"swap", low):
        raise Open(f"byte order '{t}' is not clear. Write ABCD, CDAB, BADC or DCBA")
    if not word:
        raise Open("the word order is missing. Write ABCD, CDAB, BADC or DCBA")
    return next(k for k, v in ORDERS.items() if v == (word[1] in small, bool(byte) and byte[1] in small))


def scale(said):
    """The factor, or None when nobody gave one."""
    t = text(said)
    if not t:
        return None
    m = re.fullmatch(r"(?:([x×*÷/])\s*)?([\d.,]+(?:[eE][-+]?\d+)?)", t)
    n = number(m[2]) if m else None
    if not n:
        raise Open(f"scale '{t}' is not a number")
    return 1 / n if m[1] in ("÷", "/") else n


def value(raw, kind, how):
    words = [raw[i:i + 2] for i in range(0, len(raw), 2)]
    low_word, low_byte = ORDERS[how]
    if low_word:
        words.reverse()
    if low_byte:
        words = [w[::-1] for w in words]
    return struct.unpack(">" + TYPES[kind][1], b"".join(words))[0]


def readings(raw, kind):
    """{order: value} for every order that a maker may use."""
    return {k: value(raw, kind, k) for k in (ORDERS if len(raw) > 2 else ("high word first", "high word first, low byte first"))}


def close(a, b, allowed):
    return isinstance(a, (int, float)) and math.isfinite(a) and abs(a - b) <= allowed


def reasons(raw, kind, how, factor, seen, allowed=None):
    """Settings of the map that would give the value on the display. One change is looked for first, then two. It is a hint and needs a second reading."""
    if not seen:
        return []
    allowed, found = max(allowed or 0, abs(seen) * .005), []
    factors = list(dict.fromkeys([factor or 1, *(10.0 ** k for k in range(-4, 5))]))
    for k in (t for t in TYPES if TYPES[t][0] == TYPES[kind][0]):
        for o, v in readings(raw, k).items():
            for f in factors:
                if close(v * f, seen, allowed):
                    change = [x for x, new in ((f"data type {k}", k != kind), (f"order '{o}'", o != how), (f"scale {f:g}", f != (factor or 1))) if new]
                    if change and len(change) < 3:
                        found.append((len(change), " and ".join(change)))
    least = min((n for n, _ in found), default=0)
    return list(dict.fromkeys(t for n, t in found if n == least))[:3]


def bacnet_object(said):
    t = text(said)
    m = re.fullmatch(r"(AI|AO|AV|BI|BO|BV|MSI|MSO|MSV|MI|MO|MV)[\s:,_-]*(\d+)", t, re.I)
    if m:
        k = m[1].upper()
        return OBJECTS[{"MI": "MSI", "MO": "MSO", "MV": "MSV"}.get(k, k)], int(m[2])
    m = re.fullmatch(r"(analog|binary|multi-?state)[\s-]*(input|output|value)[\s:,_-]*(\d+)", t, re.I)
    if m:
        first = {"a": "A", "b": "B", "m": "MS"}[m[1][0].lower()]
        return OBJECTS[first + m[2][0].upper()], int(m[3])
    raise Open(f"object '{t}' is not clear. Write it like AI:12" if t else "object is missing")


def unit_name(u):
    """One spelling for comparing units."""
    t = text(u).replace("³", "3").replace("²", "2").lower().replace(" ", "")
    return {"c": "°c", "degc": "°c", "deg.c": "°c", "f": "°f", "rh": "%", "%rh": "%", "lps": "l/s", "lpm": "l/min", "cmh": "m3/h", "pf": "cosφ", "powerfactor": "cosφ", "kvah": "kvah"}.get(t, t)


def limits(said):
    """(low, high) of a range such as '0-10', '-20 to 60' or '0…100 °C'."""
    m = re.match(r"\s*(-?\d+(?:\.\d+)?)\s*(?:-|–|to|\.\.\.?|…)\s*(-?\d+(?:\.\d+)?)", text(said), re.I)
    return (float(m[1]), float(m[2])) if m and float(m[1]) < float(m[2]) else None


def message(raw, field):
    """The value inside an MQTT message: the whole text, or a field of JSON such as data.kwh or values.0"""
    t = raw.decode("utf-8", "replace").strip()
    if not text(field):
        try:
            v = json.loads(t)
        except ValueError:
            v = t
        if isinstance(v, (dict, list)):
            raise Open(f"the message has fields. Name the one to read: {', '.join(map(str, v)) if isinstance(v, dict) else 'a list'}"[:200])
        return v
    try:
        v = json.loads(t)
    except ValueError:
        raise Open("the message is not JSON, so it has no fields") from None
    for part in text(field).split("."):
        try:
            v = v[int(part)] if isinstance(v, list) else v[part]
        except (KeyError, IndexError, ValueError, TypeError):
            raise Open(f"the message has no field '{text(field)}'") from None
    if isinstance(v, (dict, list)):
        raise Open(f"field '{text(field)}' holds more fields. Name the inner one")
    return v
