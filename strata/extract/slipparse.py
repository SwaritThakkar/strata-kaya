"""Rebuild packing-slip line items from the text boxes the model read.

Small vision models often transcribe every table cell into `texts` but leave the
structured `items` empty. This joins the cells back into rows using the header
columns (SHIPPED / QTY, ORDERED, DESCRIPTION) and y-position. Deterministic: it
only re-arranges text that was read; it never invents a value.
Also parses receiver annotations ("RECEIVED 5 - ONE SHORT", "rec'd 2 of 2").
"""

from __future__ import annotations

import re

from strata.extract.models import Extraction, Loc, XField, XItem, XText
from strata.extract.textparse import TAG_STRICT_RE, ratings

SHIP_HDR = re.compile(r"^(?:QTY\.?\s*)?(?:SHIPPED|SHIP(?:PED)?\s*QTY|QTY\s*SHIP(?:PED)?|DELIVERED|QTY|QUANTITY)$", re.I)
ORD_HDR = re.compile(r"^(?:QTY\.?\s*)?(?:ORDERED|ORD(?:ER)?\s*QTY|QTY\s*ORD(?:ERED)?)$", re.I)
DESC_HDR = re.compile(r"^(?:DESCRIPTION|ITEM DESCRIPTION|MATERIAL|ITEM)$", re.I)
LINE_HDR = re.compile(r"^(?:LN|LINE|LINE NO\.?|#|ITEM NO\.?)$", re.I)
UOM_HDR = re.compile(r"^(?:UOM|U/M|UNIT)$", re.I)
COUNT_HDR = re.compile(r"^(?:(?:QTY\.?\s*)?(?:COUNTED|RECEIVED)|(?:COUNTED|RECEIVED)\s+QTY\.?)$", re.I)
FOOTER = re.compile(r"TOTAL|SHIPPER CERTIF|RECEIVED BY|SIGNATURE|EXCEPTIONS|REMARKS", re.I)
NUM = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([A-Za-z]{1,4})?\s*$")
WORD_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}


def _cx(b):
    return (b[0] + b[2]) / 2


def _cy(b):
    return (b[1] + b[3]) / 2


def rebuild_lines(ex: Extraction) -> bool:
    """Recover missing slip fields from table text. Returns True if anything was recovered."""
    has_items = any(it.qty is not None and it.qty.value for it in ex.items)
    texts = [t for t in ex.texts if t.loc.bbox]
    hdr = {}
    for t in texts:
        s = t.text.strip()
        for key, pat in (("ship", SHIP_HDR), ("ord", ORD_HDR), ("desc", DESC_HDR), ("line", LINE_HDR), ("uom", UOM_HDR)):
            if pat.match(s) and key not in hdr:
                hdr[key] = t
    anchor = hdr.get("ship") or hdr.get("desc") or hdr.get("line")
    if anchor is not None:
        header_y = _cy(anchor.loc.bbox)
        count_header = next((t for t in texts if COUNT_HDR.match(t.text.strip())
                             and abs(_cy(t.loc.bbox) - header_y) <= 0.025), None)
        if count_header is not None:
            hdr["count"] = count_header
    if "count" in hdr and ex.document is not None:
        ex.document.counted_column = True
    if ("count" if has_items else "ship") not in hdr:
        return False
    top = max(h.loc.bbox[3] for h in hdr.values())
    below = sorted((t for t in texts if t.loc.bbox[1] >= top - 0.005), key=lambda t: _cy(t.loc.bbox))
    bottom = next((_cy(t.loc.bbox) for t in below if FOOTER.search(t.text)), 1.01)
    body = [t for t in below if _cy(t.loc.bbox) < bottom]
    cols = {k: _cx(h.loc.bbox) for k, h in hdr.items() if k in ("ship", "ord", "line", "uom", "count")}
    nums: dict[str, list[XText]] = {k: [] for k in cols}
    descs: list[XText] = []
    for t in body:
        m = NUM.match(t.text)
        if m and cols:
            k = min(cols, key=lambda c: abs(cols[c] - _cx(t.loc.bbox)))
            if abs(cols[k] - _cx(t.loc.bbox)) < 0.06:
                nums[k].append(t)
                continue
        if re.search(r"[A-Za-z]{3,}", t.text):
            descs.append(t)
    rows = sorted(nums.get("ship", []), key=lambda t: _cy(t.loc.bbox))
    gap = min((abs(_cy(a.loc.bbox) - _cy(b.loc.bbox)) for a, b in zip(rows, rows[1:])), default=0.08)
    tol = max(0.02, gap * 0.75)

    def nearest(pool: list[XText], y: float, tolerance: float = tol) -> XText | None:
        best = min(pool, key=lambda t: abs(_cy(t.loc.bbox) - y), default=None)
        return best if best is not None and abs(_cy(best.loc.bbox) - y) <= tolerance else None

    def received_field(y: float) -> XField | None:
        cell = nearest(nums.get("count", []), y, min(0.03, gap * 0.45))
        if cell is None:
            return None
        return XField(value=NUM.match(cell.text).group(1), confidence=cell.confidence, loc=cell.loc)

    if has_items:
        changed = False
        for item in ex.items:
            box = next((field.loc.bbox for field in (item.qty, item.line_ref, item.description)
                        if field and field.loc.bbox), item.loc.bbox)
            if item.received_qty is None and box:
                count = received_field(_cy(box))
                if count:
                    item.received_qty = count
                    changed = True
        return changed

    if not rows:
        return False
    items = []
    used_desc: set[int] = set()
    for i, r in enumerate(rows, start=1):
        y = _cy(r.loc.bbox)
        m = NUM.match(r.text)
        d = nearest([t for t in descs if id(t) not in used_desc], y)
        if d is not None:
            used_desc.add(id(d))
        ln = nearest(nums.get("line", []), y)
        u = nearest(nums.get("uom", []), y)
        old = next((it for it in ex.items if it.line_ref and it.line_ref.loc.bbox
                    and abs(_cy(it.line_ref.loc.bbox) - y) <= tol), None)
        line_val = ln.text.strip() if ln else str(i)
        conf = min([r.confidence] + ([d.confidence] if d else []))
        desc = d.text.strip() if d else None
        tag = TAG_STRICT_RE.search(desc.upper()) if desc else None
        boxes = [x.loc.bbox for x in (r, d, ln) if x is not None]
        row_box = [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]
        items.append(XItem(
            line_ref=XField(value=line_val, confidence=conf, loc=Loc(bbox=(ln or old.line_ref if (ln or old) else r).loc.bbox)),
            qty=XField(value=m.group(1), confidence=r.confidence, loc=Loc(bbox=r.loc.bbox)),
            received_qty=received_field(y),
            uom=XField(value=(u.text if u else m.group(2)) or None, confidence=r.confidence, loc=Loc(bbox=(u or r).loc.bbox))
            if (u or m.group(2)) else None,
            description=XField(value=desc, confidence=d.confidence, loc=Loc(bbox=d.loc.bbox)) if d else None,
            tag=XField(value=tag.group(1), confidence=d.confidence, loc=Loc(bbox=d.loc.bbox)) if tag else None,
            attributes=ratings(desc, d.confidence, d.loc.bbox) if d else [],
            loc=Loc(bbox=row_box), confidence=conf))
    ex.items = items
    ex.warnings = list(dict.fromkeys(ex.warnings + [f"rebuilt {len(items)} slip line(s) from table text"]))
    return True


def _num(tok: str) -> int | None:
    tok = tok.lower()
    if tok.isdigit():
        return int(tok)
    return WORD_NUM.get(tok)


def parse_receipt_note(note: str | None) -> dict:
    """'RECEIVED 5 - ONE SHORT' -> {'received': 5, 'short': 1}; "rec'd 2 of 2" -> {'received': 2, 'of': 2};
    'counted 26 straight lengths' -> {'received': 26}; '2 units ok' -> {'received': 2}."""
    if not note:
        return {}
    low = note.lower()
    out: dict = {}
    m = re.search(r"\b(?:rec(?:'|e)?i?v?e?'?d|received|rcvd|counted|count)\b\s*:?\s*(\d+|[a-z]+)(?:\s*(?:of|/)\s*(\d+))?", low)
    if m and _num(m.group(1)) is not None:
        out["received"] = _num(m.group(1))
        if m.group(2):
            out["of"] = int(m.group(2))
    m = re.search(r"\b(\d+|[a-z]+)\s+(?:units?|pcs|pieces|crates|ea)?\s*(?:ok|good|received)\b", low)
    if "received" not in out and m and _num(m.group(1)) is not None:
        out["received"] = _num(m.group(1))
    m = re.search(r"\b(\d+|[a-z]+)\s+(?:units?\s+|pcs\s+|crates?\s+)?(?:short|missing)\b", low)
    if m and _num(m.group(1)) is not None:
        out["short"] = _num(m.group(1))
    elif re.search(r"\bshort\b", low):
        out["short"] = out.get("short")
    if re.search(r"\b(?:damage[ds]?|dented|crushed|broken)\b", low) and not re.search(r"\bno\s+damage", low):
        out["damage"] = True
    m = re.search(r"\b(?:shipment|delivery)\s+(\d+)\s+of\s+(\d+)\b", low)
    if m:
        out["shipment_n"], out["shipment_of"] = int(m.group(1)), int(m.group(2))
    return out
