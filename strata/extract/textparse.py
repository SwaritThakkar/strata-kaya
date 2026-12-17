"""Deterministic parsing of raw OCR lines / transcript segments into an Extraction.

Used by the offline fallback (and to recover decisions from a transcript that came back
without them). Only generic construction vocabulary lives here: no project data.
"""

from __future__ import annotations

import re

from strata import config
from strata.extract.models import Extraction, Loc, XAttr, XDecision, XDoc, XField, XItem, XMention, XSegment, XText

TAG_RE = re.compile(r"\b([A-Z]{1,6}-?[0-9OIl]{1,4}[A-Z]{0,2})\b")
# tags with one or more blocks after the prefix: XX-12, XX-12B, XXX-A1-02, XXX-101-03 (at least one digit)
TAG_STRICT_RE = re.compile(r"\b(?=[A-Z0-9-]*\d)([A-Z]{1,6}(?:-[A-Z0-9]{1,4}){1,3})\b")
RATING_RE = re.compile(
    r"(\d[\d,]*(?:\.\d+)?)\s*(KVA|KW|TONS?|TR|VAC|VDC|V|AMPS?|A|HZ|PH|PHASE|LBS?|KG|BTU/?H?|MBH|CFM|GPM|HP)\b", re.I)
UNIT_TO_ATTR = {
    "kva": "kva", "kw": "kw", "ton": "tonnage", "tons": "tonnage", "tr": "tonnage", "v": "voltage", "vac": "voltage",
    "vdc": "voltage", "a": "amps", "amp": "amps", "amps": "amps", "hz": "hz", "ph": "phase", "phase": "phase",
    "lb": "weight", "lbs": "weight", "kg": "weight", "btu": "btu", "btuh": "btu", "btu/h": "btu", "mbh": "mbh",
    "cfm": "cfm", "gpm": "gpm", "hp": "hp",
}
KEYS = {
    "manufacturer": r"(?:MFR|MFG|MANUFACTURER|MANUFACTURED BY|MAKE)",
    "model": r"(?:MODEL(?: NO\.?| NUMBER)?|MOD\.?|M/N|CAT(?:ALOG)?\.? ?NO\.?)",
    "serial": r"(?:SERIAL(?: NO\.?| NUMBER)?|SER\.? ?NO\.?|S/N|SN)",
    "tag": r"(?:TAG|ASSET(?: TAG)?|EQUIP(?:MENT)?(?: NO\.?| TAG)?|MARK)",
}
PO_RE = re.compile(r"\bP\.?\s?O\.?\s*(?:#|NO\.?|NUMBER)?\s*[:#]?\s*([A-Z0-9][A-Z0-9-]{2,})", re.I)
DELIVERY_RE = re.compile(r"\b(?:BOL|B/L|TICKET|DELIVERY|PACKING SLIP|SLIP)\s*(?:#|NO\.?|ID)?\s*[:#]?\s*([A-Z0-9][A-Z0-9-]{2,})", re.I)
SLIP_LINE_RE = re.compile(r"^\s*(\d{1,3})[\s.)]+(\d+(?:\.\d+)?)\s+(EA|EACH|PC|PCS|SET|LOT|FT|LF|BOX|PLT|PALLET|UNIT)S?\b\s*(.*)$", re.I)
QTY_FIRST_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s+(EA|EACH|PC|PCS|SET|LOT|FT|LF|BOX|PLT|PALLET|UNIT)S?\b\s*(.+)$", re.I)
EQUIP_NOUNS = ("chiller", "generator", "genset", "transformer", "xfmr", "switchgear", "switchboard", "panel",
               "panelboard", "ahu", "air handler", "pump", "ups", "pdu", "crac", "crah", "cooling tower", "boiler",
               "unit", "rack", "busway", "breaker", "fan", "battery", "cabinet", "skid", "tank", "valve")
DEICTIC = ("this one", "that one", "this unit", "that unit", "this", "that", "it", "these", "those")


def _row_group(lines: list[dict]) -> list[dict]:
    """Merge OCR boxes on the same visual row (table cells) into one line, left to right."""
    if not lines:
        return []
    rows: list[list[dict]] = []
    for ln in sorted(lines, key=lambda l: ((l["bbox"][1] + l["bbox"][3]) / 2, l["bbox"][0])):
        cy, h = (ln["bbox"][1] + ln["bbox"][3]) / 2, ln["bbox"][3] - ln["bbox"][1]
        if rows:
            last = rows[-1][0]
            lcy = (last["bbox"][1] + last["bbox"][3]) / 2
            if abs(cy - lcy) < max(h, last["bbox"][3] - last["bbox"][1]) * 0.6:
                rows[-1].append(ln)
                continue
        rows.append([ln])
    out = []
    for r in rows:
        r.sort(key=lambda l: l["bbox"][0])
        out.append({"text": " ".join(l["text"] for l in r),
                    "bbox": [min(l["bbox"][0] for l in r), min(l["bbox"][1] for l in r),
                             max(l["bbox"][2] for l in r), max(l["bbox"][3] for l in r)],
                    "confidence": min(l["confidence"] for l in r)})
    return out


def _f(value: str, conf: float, bbox, frame_ts=None) -> XField:
    return XField(value=value.strip(), confidence=round(conf, 3), loc=Loc(bbox=bbox, frame_ts=frame_ts))


def ratings(text: str, conf: float, bbox, frame_ts=None) -> list[XAttr]:
    out = []
    for m in RATING_RE.finditer(text):
        unit = m.group(2).lower().replace("/", "/")
        name = UNIT_TO_ATTR.get(unit.rstrip("s") if unit not in UNIT_TO_ATTR else unit)
        if name:
            out.append(XAttr(name=name, value=m.group(1).replace(",", ""), unit=m.group(2), confidence=conf,
                             loc=Loc(bbox=bbox, frame_ts=frame_ts)))
    return out


def from_ocr_lines(kind: str, version: str, model: str, sha: str, lines: list[dict], frame_ts=None) -> Extraction:
    rows = _row_group(lines)
    ex = Extraction(kind=kind, prompt_version=version, model=model, source_sha256=sha)
    role = {"nameplate": "label", "slip": "label", "document": "label", "whiteboard": "handwriting"}.get(kind, "signage")
    ex.texts = [XText(text=l["text"], role=role, confidence=l["confidence"], loc=Loc(bbox=l["bbox"], frame_ts=frame_ts))
                for l in lines]
    if kind == "nameplate":
        it = XItem(confidence=0.0)
        for r in rows:
            t = r["text"]
            for fld, pat in KEYS.items():
                m = re.search(pat + r"\s*[:#.]?\s*([A-Za-z0-9][\w./-]*(?:\s[\w./-]+)?)", t, re.I)
                if m and getattr(it, fld) is None:
                    setattr(it, fld, _f(m.group(1), r["confidence"], r["bbox"], frame_ts))
            it.attributes += ratings(t, r["confidence"], r["bbox"], frame_ts)
        if it.manufacturer is None and rows:
            top = rows[0]
            if not re.search(r"\d", top["text"]) and len(top["text"]) > 2:
                it.manufacturer = _f(top["text"], top["confidence"] * 0.7, top["bbox"], frame_ts)
        if it.tag is None:
            for r in rows:
                m = TAG_STRICT_RE.search(r["text"])
                if m and not RATING_RE.fullmatch(m.group(1)):
                    it.tag = _f(m.group(1), r["confidence"] * 0.8, r["bbox"], frame_ts)
                    break
        if any(getattr(it, f) for f in ("manufacturer", "model", "serial", "tag")):
            it.confidence = max(x.confidence for x in (it.manufacturer, it.model, it.serial, it.tag) if x)
            ex.items.append(it)
    elif kind in ("slip", "document"):
        doc = XDoc()
        for r in rows:
            if doc.po_number is None and (m := PO_RE.search(r["text"])):
                doc.po_number = _f(m.group(1), r["confidence"], r["bbox"])
            if doc.delivery_id is None and (m := DELIVERY_RE.search(r["text"])):
                doc.delivery_id = _f(m.group(1), r["confidence"], r["bbox"])
            if re.search(r"(?:SHORT|DAMAGE|BACKORDER|MISSING)", r["text"], re.I):
                doc.notes = _f(r["text"], r["confidence"], r["bbox"])
            m = SLIP_LINE_RE.match(r["text"])
            ln = None
            if m:
                ln, qty, uom, desc = m.groups()
            elif (m2 := QTY_FIRST_RE.match(r["text"])):
                qty, uom, desc = m2.groups()
            else:
                continue
            tagm = TAG_STRICT_RE.search(desc)
            ex.items.append(XItem(
                line_ref=_f(ln, r["confidence"], r["bbox"]) if ln else None,
                qty=_f(qty, r["confidence"], r["bbox"]), uom=_f(uom.upper(), r["confidence"], r["bbox"]),
                description=_f(desc, r["confidence"], r["bbox"]) if desc else None,
                tag=_f(tagm.group(1), r["confidence"], r["bbox"]) if tagm else None,
                attributes=ratings(desc, r["confidence"], r["bbox"]), loc=Loc(bbox=r["bbox"]), confidence=r["confidence"]))
        sig = any(re.search(r"(?:RECEIVED BY|SIGNATURE|SIGNED)", r["text"], re.I) for r in rows)
        doc.signature_present = None if not sig else _f("unknown", 0.3, None)
        ex.document = doc
    else:  # photo / whiteboard / video frame: tags and signage
        for r in rows:
            for m in TAG_STRICT_RE.finditer(r["text"]):
                ex.items.append(XItem(tag=_f(m.group(1), r["confidence"] * 0.8, r["bbox"], frame_ts),
                                      loc=Loc(bbox=r["bbox"], frame_ts=frame_ts), confidence=r["confidence"] * 0.8))
        if kind == "whiteboard":
            segs = [XSegment(t_start=0, t_end=0, text=r["text"], confidence=r["confidence"]) for r in rows]
            for d in decisions_from_segments(segs):
                ex.decisions.append(d.model_copy(update={"loc": Loc(bbox=next(
                    (r["bbox"] for r in rows if r["text"] == d.quote), None))}))
    return ex


def _phrase_after(text: str, words: tuple[str, ...]) -> str | None:
    for w in words:
        m = re.search(rf"\b{w}\s+(?:the\s+)?([\w\- ]{{2,40}}?)(?=[,.;!?]|\s+(?:instead|and|because|so|for|until|tomorrow|today)\b|$)", text, re.I)
        if m:
            return m.group(1).strip()
    return None


_PROVISIONAL = re.compile(
    r"\b(?:no decision(?: yet| today)?|nothing (?:was |is )?decided|"
    r"(?:might|may|maybe|could|should|would)\s+(?:consider\s+)?(?:moving|move|set|relocat\w*|hold|approv\w*|cancel\w*)|"
    r"(?:move|moving|relocate|relocating|set|hold|approve|cancel)\b[^.!?]*\b(?:if|unless|subject to)\b)\b"
    r"|^\s*(?:if|unless)\b[^.!?]*\b(?:move|relocate|set|hold|approve|cancel)\b",
    re.I,
)


def decisions_from_segments(segs: list[XSegment], *, reported: bool = False) -> list[XDecision]:
    out = []
    for s in segs:
        if _PROVISIONAL.search(s.text):
            # A transcript segment may contain a proposal followed by a separate instruction.
            sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+", s.text) if part.strip()]
            if len(sentences) > 1:
                out.extend(decisions_from_segments([s.model_copy(update={"text": part}) for part in sentences],
                                                   reported=reported))
            continue
        low = s.text.lower()
        action = None
        for act, verbs in config.DECISION_VERBS.items():
            if any(re.search(rf"\b{re.escape(v)}\b", low) for v in verbs):
                action = act
                break
        if not action and reported and re.search(r"\b(?:we|i|they|crew)\s+(?:just\s+|have\s+)?(?:moved|relocated)\b", low):
            action = "move"
        if not action:
            continue
        subjects = [m.group(1) for m in TAG_STRICT_RE.finditer(s.text.upper())]
        to_location = _phrase_after(s.text, ("to", "into", "in", "at")) if action == "move" else None
        from_location = _phrase_after(s.text, ("from", "out of"))
        if reported:
            locations = {value.upper() for value in (to_location, from_location) if value}
            subjects = [subject for subject in subjects if subject not in locations]
        for noun in EQUIP_NOUNS:
            m = re.search(rf"\b((?:the|that|this)\s+(?:[\w-]+\s+){{0,3}}{noun}s?)\b", s.text, re.I)
            if m:
                subjects.append(m.group(1))
        if not subjects:
            for d in DEICTIC:
                if re.search(rf"\b{d}\b", low):
                    subjects.append(d)
                    break
        overrides = [w for w in config.OVERRIDE_WORDS if w in low]
        out.append(XDecision(
            action=action, quote=s.text, subject_mentions=list(dict.fromkeys(subjects)),
            to_location=to_location, from_location=from_location, override_words=overrides,
            speaker_role=s.speaker_role, confidence=round(min(0.7, s.confidence), 3),
            loc=Loc(t_start=s.t_start, t_end=s.t_end)))
    return out


def from_segments(kind: str, version: str, model: str, sha: str, segs: list[dict], *, reported: bool = False) -> Extraction:
    xs = [XSegment(**s) for s in segs]
    ex = Extraction(kind=kind, prompt_version=version, model=model, source_sha256=sha, segments=xs,
                    duration_s=max((s.t_end for s in xs), default=None))
    ex.decisions = decisions_from_segments(xs, reported=reported)
    for s in xs:
        for m in TAG_STRICT_RE.finditer(s.text.upper()):
            ex.mentions.append(XMention(text=m.group(1), kind="equipment", confidence=min(0.7, s.confidence),
                                        loc=Loc(t_start=s.t_start, t_end=s.t_end)))
    return ex


def classify_action(quote: str, given: str | None, has_target: bool) -> str:
    """Deterministic intent of a decision quote. The model's label is kept unless the words say otherwise:
    a target room makes it a placement; return / RMA words make it a cancel unless negated
    ("not shipping it back" = keep); keep / set-in words make it an approval to proceed."""
    low = " " + quote.lower() + " "
    if "?" in quote or _PROVISIONAL.search(quote) or re.search(
        r"\b(?:tbd|to be decided|ask (?:the )?(?:pm|pe|owner|engineer)|pending decision)\b", low
    ):
        return "other"  # an open question is not a decision

    def said(words) -> bool:
        for w in words:
            for m in re.finditer(rf"\b{re.escape(w)}\b", low):
                if not re.search(config.NEGATION_RE, low[: m.start()]):
                    return True
        return False

    def negated(words) -> bool:
        return any(re.search(config.NEGATION_RE, low[: m.start()])
                   for w in words for m in re.finditer(rf"\b{re.escape(w)}\b", low))

    if said(config.KEEP_AS_DRAWN_WORDS) and not has_target:
        return "keep_as_drawn"
    if negated(config.RETURN_WORDS) or said(config.KEEP_WORDS):
        return "move" if has_target else "approve"
    if said(config.RETURN_WORDS):
        return "cancel"
    if has_target and (given in (None, "other", "hold", "substitute", "approve", "release") or said(config.PLACE_WORDS)):
        return "move"
    if given and given != "other":
        return given
    for act, verbs in config.DECISION_VERBS.items():
        if said(verbs):
            return act
    return "other"


def role_in(text: str) -> str | None:
    """A role a speaker names for themselves ('Superintendent here', 'this is the MEP coordinator')."""
    low = text.lower()
    for r in sorted(config.ROLE_WORDS, key=len, reverse=True):
        if len(r) <= 2:
            continue
        if re.search(rf"(?:^|\b(?:this is|i'm|i am|it's)\s+(?:the\s+)?){re.escape(r)}\b|\b{re.escape(r)}\s+here\b", low):
            return r.replace(" ", "_")
    return None
