"""Extraction data model: what a model *read* from a capture. No matching, no verdicts.

Every field carries a locator (normalised bbox or t_start/t_end/frame_ts) and a confidence.
Two shapes:
  * `Extraction` (internal, normalised; what is cached and what the engine consumes)
  * `W*` wire models used as Gemini `response_schema` (box_2d in Gemini's 0..1000 [ymin,xmin,ymax,xmax])
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Loc(BaseModel):
    bbox: list[float] | None = None  # [x0,y0,x1,y1] normalised 0..1
    t_start: float | None = None
    t_end: float | None = None
    frame_ts: float | None = None
    page: int | None = None


class XField(BaseModel):
    value: str | None = None
    confidence: float = 0.0
    loc: Loc = Field(default_factory=Loc)


class XAttr(BaseModel):
    name: str  # e.g. "kva", "tonnage", "voltage", "amps", "phase", "hz", "weight"
    value: str
    unit: str | None = None
    confidence: float = 0.0
    loc: Loc = Field(default_factory=Loc)


class XItem(BaseModel):
    """One physical thing (photo / frame / nameplate) or one slip line."""

    description: XField | None = None
    equipment_type: XField | None = None
    tag: XField | None = None
    manufacturer: XField | None = None
    model: XField | None = None
    serial: XField | None = None
    attributes: list[XAttr] = Field(default_factory=list)
    state: XField | None = None  # installed | crated | staged | unknown
    damage: XField | None = None  # free-text damage description, None/"none" when undamaged
    qty: XField | None = None  # quantity shipped / listed on the document
    received_qty: XField | None = None  # receiver's handwritten count, when written
    uom: XField | None = None
    line_ref: XField | None = None  # slip line number / PO line reference
    loc: Loc = Field(default_factory=Loc)
    confidence: float = 0.0


class XText(BaseModel):
    text: str
    role: Literal["signage", "door_tag", "label", "handwriting", "drawing_ref", "other"] = "other"
    confidence: float = 0.0
    loc: Loc = Field(default_factory=Loc)


class XDoc(BaseModel):
    po_number: XField | None = None
    delivery_id: XField | None = None
    vendor: XField | None = None
    date: XField | None = None
    signature_present: XField | None = None  # "yes" | "no"
    notes: XField | None = None  # e.g. "2 crates short", exceptions written on the slip
    counted_column: bool = False


class XSegment(BaseModel):
    t_start: float
    t_end: float
    text: str
    speaker_role: str | None = None
    confidence: float = 0.0


class XDecision(BaseModel):
    action: Literal["move", "hold", "cancel", "substitute", "approve", "release", "other"] = "other"
    quote: str  # verbatim words
    subject_mentions: list[str] = Field(default_factory=list)  # "AB-7C", "the big Acme unit", "this one"
    to_location: str | None = None
    from_location: str | None = None
    override_words: list[str] = Field(default_factory=list)  # "instead", "scratch that", ...
    speaker_role: str | None = None
    confidence: float = 0.0
    loc: Loc = Field(default_factory=Loc)


class XMention(BaseModel):
    text: str
    kind: Literal["equipment", "location", "other"] = "other"
    confidence: float = 0.0
    loc: Loc = Field(default_factory=Loc)


class XFrame(BaseModel):
    frame_ts: float
    file: str  # path of the keyframe image in the frames cache
    sha256: str | None = None


class Extraction(BaseModel):
    kind: str
    prompt_version: str
    model: str
    source_sha256: str
    items: list[XItem] = Field(default_factory=list)
    texts: list[XText] = Field(default_factory=list)
    document: XDoc | None = None
    segments: list[XSegment] = Field(default_factory=list)
    decisions: list[XDecision] = Field(default_factory=list)
    mentions: list[XMention] = Field(default_factory=list)
    frames: list[XFrame] = Field(default_factory=list)
    duration_s: float | None = None
    warnings: list[str] = Field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    test_fixture: bool = False  # true only for hand-written test fixtures


# ------------------------------------------------------------------ wire models (Gemini response_schema)


class WField(BaseModel):
    value: str | None = None
    confidence: float = 0.0
    box_2d: list[int] | None = None  # [ymin, xmin, ymax, xmax] 0..1000
    t_start: float | None = None
    t_end: float | None = None


class WAttr(BaseModel):
    name: str
    value: str
    unit: str | None = None
    confidence: float = 0.0
    box_2d: list[int] | None = None


class WItem(BaseModel):
    description: WField | None = None
    equipment_type: WField | None = None
    tag: WField | None = None
    manufacturer: WField | None = None
    model: WField | None = None
    serial: WField | None = None
    attributes: list[WAttr] = Field(default_factory=list)
    state: WField | None = None
    damage: WField | None = None
    qty: WField | None = None
    received_qty: WField | None = None
    uom: WField | None = None
    line_ref: WField | None = None
    box_2d: list[int] | None = None
    confidence: float = 0.0


class WText(BaseModel):
    text: str
    role: str = "other"
    confidence: float = 0.0
    box_2d: list[int] | None = None


class WDoc(BaseModel):
    po_number: WField | None = None
    delivery_id: WField | None = None
    vendor: WField | None = None
    date: WField | None = None
    signature_present: WField | None = None
    notes: WField | None = None


class WSegment(BaseModel):
    t_start: float
    t_end: float
    text: str
    speaker_role: str | None = None
    confidence: float = 0.0


class WDecision(BaseModel):
    action: str = "other"
    quote: str
    subject_mentions: list[str] = Field(default_factory=list)
    to_location: str | None = None
    from_location: str | None = None
    override_words: list[str] = Field(default_factory=list)
    speaker_role: str | None = None
    confidence: float = 0.0
    t_start: float | None = None
    t_end: float | None = None
    box_2d: list[int] | None = None


class WMention(BaseModel):
    text: str
    kind: str = "other"
    confidence: float = 0.0
    t_start: float | None = None
    t_end: float | None = None
    box_2d: list[int] | None = None


class WImage(BaseModel):
    """Response schema for nameplate / slip / photo / whiteboard / document."""

    items: list[WItem] = Field(default_factory=list)
    texts: list[WText] = Field(default_factory=list)
    document: WDoc | None = None
    decisions: list[WDecision] = Field(default_factory=list)
    mentions: list[WMention] = Field(default_factory=list)


class WAudio(BaseModel):
    segments: list[WSegment] = Field(default_factory=list)
    decisions: list[WDecision] = Field(default_factory=list)
    mentions: list[WMention] = Field(default_factory=list)
    duration_s: float | None = None


# ------------------------------------------------------------------ wire -> internal


def _bbox(b: list[int] | None) -> list[float] | None:
    if not b or len(b) != 4:
        return None
    y0, x0, y1, x1 = (max(0.0, min(1000.0, float(v))) / 1000.0 for v in b)
    x0, x1 = sorted((x0, x1))
    y0, y1 = sorted((y0, y1))
    if x1 <= x0 or y1 <= y0:
        return None
    return [round(x0, 4), round(y0, 4), round(x1, 4), round(y1, 4)]


def _loc(box=None, t0=None, t1=None, frame_ts=None) -> Loc:
    if t0 is not None and t1 is not None and t1 < t0:
        t0, t1 = t1, t0
    return Loc(bbox=_bbox(box), t_start=t0, t_end=t1, frame_ts=frame_ts)


def _clamp(c) -> float:
    try:
        return max(0.0, min(1.0, float(c)))
    except (TypeError, ValueError):
        return 0.0


def _field(w: WField | None, frame_ts=None) -> XField | None:
    if w is None or w.value in (None, "", "null", "none", "None", "N/A"):
        return None
    return XField(value=str(w.value).strip(), confidence=_clamp(w.confidence),
                  loc=_loc(w.box_2d, w.t_start, w.t_end, frame_ts))


def wire_image_to_extraction(w: WImage, frame_ts: float | None = None) -> dict:
    items = []
    for it in w.items:
        items.append(XItem(
            description=_field(it.description, frame_ts), equipment_type=_field(it.equipment_type, frame_ts),
            tag=_field(it.tag, frame_ts), manufacturer=_field(it.manufacturer, frame_ts),
            model=_field(it.model, frame_ts), serial=_field(it.serial, frame_ts),
            attributes=[XAttr(name=a.name.lower().strip(), value=a.value, unit=a.unit, confidence=_clamp(a.confidence),
                              loc=_loc(a.box_2d, frame_ts=frame_ts)) for a in it.attributes if a.value],
            state=_field(it.state, frame_ts), damage=_field(it.damage, frame_ts), qty=_field(it.qty, frame_ts), received_qty=_field(it.received_qty, frame_ts),
            uom=_field(it.uom, frame_ts), line_ref=_field(it.line_ref, frame_ts),
            loc=_loc(it.box_2d, frame_ts=frame_ts), confidence=_clamp(it.confidence),
        ))
    roles = {"signage", "door_tag", "label", "handwriting", "drawing_ref", "other"}
    texts = [XText(text=t.text, role=t.role if t.role in roles else "other", confidence=_clamp(t.confidence),
                   loc=_loc(t.box_2d, frame_ts=frame_ts)) for t in w.texts if t.text and t.text.strip()]
    doc = None
    if w.document:
        d = w.document
        doc = XDoc(po_number=_field(d.po_number), delivery_id=_field(d.delivery_id), vendor=_field(d.vendor),
                   date=_field(d.date), signature_present=_field(d.signature_present), notes=_field(d.notes))
    return {"items": items, "texts": texts, "document": doc,
            "decisions": [_decision(d, frame_ts) for d in w.decisions if d.quote],
            "mentions": [_mention(m, frame_ts) for m in w.mentions if m.text]}


_ACTIONS = {"move", "hold", "cancel", "substitute", "approve", "release", "other"}


def _decision(d: WDecision, frame_ts=None) -> XDecision:
    return XDecision(action=d.action if d.action in _ACTIONS else "other", quote=d.quote,
                     subject_mentions=[s for s in d.subject_mentions if s], to_location=d.to_location or None,
                     from_location=d.from_location or None, override_words=d.override_words,
                     speaker_role=d.speaker_role, confidence=_clamp(d.confidence),
                     loc=_loc(d.box_2d, d.t_start, d.t_end, frame_ts))


def _mention(m: WMention, frame_ts=None) -> XMention:
    kind = m.kind if m.kind in ("equipment", "location") else "other"
    return XMention(text=m.text, kind=kind, confidence=_clamp(m.confidence), loc=_loc(m.box_2d, m.t_start, m.t_end, frame_ts))


def wire_audio_to_extraction(w: WAudio) -> dict:
    segs = [XSegment(t_start=min(s.t_start, s.t_end), t_end=max(s.t_start, s.t_end), text=s.text,
                     speaker_role=s.speaker_role, confidence=_clamp(s.confidence)) for s in w.segments if s.text]
    return {"segments": segs, "decisions": [_decision(d) for d in w.decisions if d.quote],
            "mentions": [_mention(m) for m in w.mentions if m.text], "duration_s": w.duration_s}
