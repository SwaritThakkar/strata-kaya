"""Text normalisation for matching: tags, OCR confusables, spoken numbers, numeric ratings."""

from __future__ import annotations

import re

# OCR-confusable folding (CONTRACT §7: 0/O, 1/I, 8/B, 5/S). L is folded to 1 as well
# (very common on stencilled plates). Applied to BOTH sides before comparing.
CONFUSABLE = str.maketrans({"O": "0", "I": "1", "L": "1", "B": "8", "S": "5"})
CONFUSABLE_PAIRS = {"0": "O", "1": "I/L", "8": "B", "5": "S"}

NUM_WORDS = {
    "zero": "0", "oh": "0", "o": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
    "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10", "eleven": "11", "twelve": "12",
    "thirteen": "13", "fourteen": "14", "fifteen": "15", "sixteen": "16", "seventeen": "17",
    "eighteen": "18", "nineteen": "19",
}
TENS = {"twenty": 2, "thirty": 3, "forty": 4, "fifty": 5, "sixty": 6, "seventy": 7, "eighty": 8, "ninety": 9}
HUNDRED_WORDS = {"hundred"}


def alnum(s: str | None) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def fold(s: str | None) -> str:
    """Alnum + confusable folding, but keep a leading letter prefix readable (fold digits region too)."""
    return alnum(s).translate(CONFUSABLE)


def spoken_to_digits(text: str) -> str:
    """'three oh one' -> '301', 'four-oh-one' -> '401', 'five hundred ton' -> '500 ton', 'level three' -> 'level 3'."""
    text = re.sub(r"\s+dash\s+", "-", text, flags=re.I)
    toks = re.findall(r"[A-Za-z]+|\d+|[^A-Za-z\d]+", text)

    def is_num(i: int) -> bool:
        return 0 <= i < len(toks) and (toks[i].lower() in NUM_WORDS or toks[i].lower() in TENS
                                       or toks[i].lower() in HUNDRED_WORDS)

    def next_num(i: int) -> int | None:
        j = i + 1
        if j < len(toks) and re.fullmatch(r"[ \t-]+", toks[j]):
            j += 1
        return j if is_num(j) else None

    out: list[str] = []
    i, run = 0, ""
    while i < len(toks):
        low = toks[i].lower()
        nxt = next_num(i)
        starts = low in NUM_WORDS and (low not in ("o", "oh") or run or nxt is not None)
        if starts or (low in TENS) or (low in HUNDRED_WORDS and run):
            if low in NUM_WORDS:
                run += NUM_WORDS[low]
            elif low in TENS:
                nl = toks[nxt].lower() if nxt is not None else ""
                run += str(TENS[low]) if nl in NUM_WORDS and len(NUM_WORDS[nl]) == 1 and nl not in ("zero", "oh", "o") else str(TENS[low] * 10)
            else:  # hundred
                nl = toks[nxt].lower() if nxt is not None else ""
                run += "" if nl in TENS else "0" if nl in NUM_WORDS else "00"
            i = nxt if nxt is not None else i + 1
            if nxt is None:
                out.append(run)
                run = ""
            continue
        if run:
            out.append(run)
            run = ""
        out.append(toks[i])
        i += 1
    if run:
        out.append(run)
    return "".join(out)


def collapse_spelled(text: str) -> str:
    """'C H 4 B' -> 'CH4B' (single letters/digits spelled out one by one)."""
    return re.sub(r"\b(?:[A-Za-z0-9]\s){1,6}[A-Za-z0-9]\b", lambda m: m.group(0).replace(" ", "").upper(), text)


def to_float(v) -> float | None:
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"-?\d[\d,]*(?:\.\d+)?", str(v))
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return None


ATTR_SYNONYMS = {
    "kva": "kva", "kw": "kw", "tonnage": "tonnage", "tons": "tonnage", "ton": "tonnage", "tr": "tonnage",
    "capacity_tons": "tonnage", "voltage": "voltage", "volts": "voltage", "v": "voltage", "amps": "amps",
    "amperage": "amps", "a": "amps", "current": "amps", "hz": "hz", "frequency": "hz", "phase": "phase",
    "ph": "phase", "hp": "hp", "cfm": "cfm", "gpm": "gpm", "weight": "weight", "mbh": "mbh", "btu": "btu",
    "ekw": "kw", "standby_ekw": "kw", "standby_kw": "kw", "kw_standby": "kw", "prime_ekw": "prime_kw",
    "frequency_hz": "hz", "airflow_cfm": "cfm", "flow_gpm": "gpm", "motor_hp": "hp", "weight_lb": "weight",
    "weight_lbs": "weight", "main_bus_a": "amps", "rated_amps": "amps", "ampacity": "amps", "capacity": "tonnage",
    "kva_rating": "kva", "rating_kva": "kva", "power_kw": "kw", "total_kw": "kw", "rated_kw": "kw",
}
SIZE_ATTRS = ("tonnage", "kva", "kw", "hp", "amps", "cfm", "gpm", "mbh")


def canon_attr(name: str) -> str:
    n = re.sub(r"[^a-z_]", "", name.lower())
    return ATTR_SYNONYMS.get(n, n)


# keys that identify a product rather than rate it: never compared as numbers
IDENTITY_KEYS = {"manufacturer", "model", "serial", "tag", "make", "catalog", "catalogue", "part", "series",
                 "refrigerant", "fluid", "fuel", "chemistry", "topology", "emissions", "breaker", "conductor",
                 "compressor", "fan", "service", "review_comment", "airflow", "arc_resistant", "notes"}
_NUM_START = re.compile(r"^\s*[-+]?\d[\d,]*(?:\.\d+)?")
_UNIT_SCALE = {"kv": 1000.0, "mva": 1000.0, "mw": 1000.0, "ka": 1.0}


def canon_value(key: str, value, unit: str | None = None) -> tuple[str, float] | None:
    """One rating -> (canonical name, number in base units) or None when it is not a comparable number.
    The value must START with a number ("4160V/3ph/60Hz" -> 4160; "R-514A" -> None)."""
    if isinstance(value, bool) or value is None:
        return None
    k = key.lower().strip()
    if k in IDENTITY_KEYS:
        return None
    if isinstance(value, (int, float)):
        f, text = float(value), ""
    else:
        text = str(value)
        m = _NUM_START.match(text)
        if not m:
            return None
        f = float(m.group(0).replace(",", ""))
        text = text[m.end():]
    u = (unit or "").strip().lower() or (re.match(r"\s*([a-z]+)", text.lower()).group(1)
                                          if re.match(r"\s*([a-z]+)", text.lower()) else "")
    if k.endswith("_kv"):
        k, f = k.removesuffix("_kv") + ("" if k == "voltage_kv" else "_v"), f * 1000
        k = k or "voltage"
    elif u in ("kv", "mva", "mw") and canon_attr(k) in ("voltage", "kva", "kw") or u == "kv":
        f = f * _UNIT_SCALE[u]
        if u == "kv":
            k = "voltage" if canon_attr(k) in ("voltage", "hv", "primary_v", "lv", "secondary_v") or k == "voltage" else k
    elif u == "mva":
        f, k = f * 1000, "kva"
    return canon_attr(k), f


def canon_attrs(d: dict) -> dict[str, float]:
    out = {}
    for k, v in (d or {}).items():
        cv = canon_value(k, v)
        if cv is not None:
            out[cv[0]] = cv[1]
    return out


TYPE_SYNONYMS = {
    "chiller": ("chiller", "ch"), "generator": ("generator", "genset", "gen", "gen set", "diesel generator"),
    "transformer": ("transformer", "xfmr", "xfmer", "tx"), "switchgear": ("switchgear", "swgr", "switch gear"),
    "switchboard": ("switchboard", "swbd"), "panelboard": ("panelboard", "panel", "pnl", "lighting panel"),
    "ahu": ("ahu", "air handler", "air handling unit"), "pump": ("pump",), "ups": ("ups", "ups module"),
    "pdu": ("pdu", "power distribution unit"), "crah": ("crah", "crac", "computer room air handler"),
    "cooling tower": ("cooling tower", "ct"), "boiler": ("boiler",), "busway": ("busway", "bus duct"),
    "battery": ("battery", "battery cabinet", "batteries"), "fan": ("fan", "exhaust fan"),
    "ats": ("ats", "transfer switch", "automatic transfer switch"), "vfd": ("vfd", "drive", "variable frequency drive"),
}


def canon_type(t: str | None) -> str | None:
    if not t:
        return None
    low = re.sub(r"[_\-]+", " ", t.lower()).strip()
    for canon, syns in TYPE_SYNONYMS.items():
        if low == canon or low in syns:
            return canon
    for canon, syns in TYPE_SYNONYMS.items():
        if any(re.search(rf"\b{re.escape(s)}s?\b", low) for s in syns if len(s) > 2):
            return canon
    return low


def types_in_text(text: str) -> set[str]:
    low = text.lower()
    return {canon for canon, syns in TYPE_SYNONYMS.items()
            if any(re.search(rf"\b{re.escape(s)}s?\b", low) for s in syns if len(s) > 2)}


BIG_WORDS = ("big", "bigger", "biggest", "large", "larger", "largest", "huge", "main")
SMALL_WORDS = ("small", "smaller", "smallest", "little", "mini", "baby")


def size_descriptor(text: str) -> str | None:
    low = text.lower()
    if any(re.search(rf"\b{w}\b", low) for w in BIG_WORDS):
        return "big"
    if any(re.search(rf"\b{w}\b", low) for w in SMALL_WORDS):
        return "small"
    return None


GENERIC_NOUNS = ("unit", "units", "machine", "equipment", "one", "thing", "box", "crate", "skid")


def has_generic_noun(text: str) -> bool:
    low = text.lower()
    return any(re.search(rf"\b{w}\b", low) for w in GENERIC_NOUNS)


def spelled_tag_spans(text: str, tag_alnums) -> list[tuple[str, str]]:
    """Find tags spelled out in blocks across commas / spaces ('A B C, D one, oh two' -> 'ABCD102'). Returns
    (original span, alnum tag) for every window of short tokens whose joined form is exactly a known tag."""
    text = spoken_to_digits(text)
    toks = list(re.finditer(r"[A-Za-z]+|\d+", text))
    norm = [alnum(t.group(0)) for t in toks]
    out, seen = [], set()
    for i in range(len(toks)):
        joined = ""
        for j in range(i, min(len(toks), i + 10)):
            joined += norm[j]
            if len(joined) > 16:
                break
            if joined in tag_alnums and joined not in seen and j > i:
                seen.add(joined)
                out.append((text[toks[i].start():toks[j].end()], joined))
    return out
