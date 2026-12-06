"""Location inference: which room is a capture in, and how sure are we?

Signals (weights in config.LOC_WEIGHTS): signage / door tags read in the image,
narration ("we're in four-oh-one"), the manifest location_hint (by its source: QR door
tag, user, BLE beacon), the capture note, and the device's previous known room.
Rooms are scored by noisy-OR of their signals; disagreement lowers confidence and is
explained. Signage and narration outweigh a beacon.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from rapidfuzz import fuzz

from strata import config
from strata.resolve.text import alnum, fold, spoken_to_digits
from strata.schema import Node

KIND_WORDS = {
    "yard": ("yard",), "laydown": ("laydown", "lay down", "lay-down", "staging"), "warehouse": ("warehouse", "bay", "storage"),
    "gate": ("gate", "entrance", "receiving"),
}
ROOM_WORDS = {"mech": ("mech", "mechanical"), "elec": ("elec", "electrical"), "plant": ("plant",)}


@dataclass
class RoomProfile:
    room_id: str
    name: str
    kind: str
    level_id: str | None
    svg_element_id: str | None
    numbers: set[str]
    id_alnum: str
    id_fold: str

    @classmethod
    def from_node(cls, n: Node) -> "RoomProfile":
        p = n.props
        rid = p.get("room_id") or n.id.split(":", 1)[1]
        name = p.get("name") or n.label
        # standalone numeric tokens only ("L1-DH-101" -> {101}, "Warehouse Bay 02" -> {2}); level prefixes excluded
        nums = {str(int(t)) for t in re.split(r"[^A-Za-z0-9]+", f"{rid} {name or ''}") if t.isdigit()}
        return cls(room_id=rid, name=name or rid, kind=(p.get("kind") or "room").lower(), level_id=p.get("level_id"),
                   svg_element_id=p.get("svg_element_id"), numbers=nums, id_alnum=alnum(rid), id_fold=fold(rid))


def match_room_text(text: str, rooms: list[RoomProfile], strict: bool = False) -> list[tuple[str, float, str]]:
    """Score a location phrase / sign against rooms. Returns [(room_id, score 0..1, reason)] best first.
    strict=True (for signage) only accepts id / name / number matches, not loose fuzzy ones."""
    if not text or not text.strip():
        return []
    t = spoken_to_digits(text)
    low = t.lower()
    t_al, t_fd = alnum(t), fold(t)
    toks = set(re.findall(r"[a-z0-9]+", low))
    out: dict[str, tuple[float, str]] = {}

    def put(rid, s, why):
        if s > out.get(rid, (0, ""))[0]:
            out[rid] = (s, why)

    lvl = re.search(r"\b(?:level|lvl|floor|l)\s*-?\s*(\d{1,2})\b", low)
    lvl_span = lvl.span() if lvl else (-1, -1)
    nums = {str(int(m.group(0))) for m in re.finditer(r"(?<![A-Za-z0-9])\d+(?![A-Za-z0-9])", t)
            if not (lvl_span[0] <= m.start() < lvl_span[1])}
    words = set(re.findall(r"[a-z]{3,}", low)) - {"the", "room", "and", "for", "now", "with", "are", "level"}

    def word_overlap(r: "RoomProfile") -> bool:
        return bool(words & set(re.findall(r"[a-z]{3,}", f"{r.room_id} {r.name}".lower())))

    num_hits = {n: [r for r in rooms if n in r.numbers and (len(n) >= 3 or word_overlap(r))] for n in nums}
    for r in rooms:
        if r.id_alnum and (r.id_alnum == t_al or (len(r.id_alnum) >= 4 and r.id_alnum in t_al)):
            put(r.room_id, 0.97, f"'{text}' names room {r.room_id}")
        elif len(t_al) >= 4 and t_al in r.id_alnum and (any(c.isdigit() for c in t_al) or len(t_al) >= 6):
            put(r.room_id, 0.93, f"'{text}' is part of room id {r.room_id}")
        elif r.id_fold and len(r.id_fold) >= 4 and r.id_fold in t_fd:
            put(r.room_id, 0.9, f"'{text}' matches {r.room_id} after OCR-confusable folding")
        if r.svg_element_id and alnum(r.svg_element_id) and alnum(r.svg_element_id) == t_al:
            put(r.room_id, 0.9, f"'{text}' is the drawing id of {r.room_id}")
        nm = (r.name or "").lower()
        if nm and (nm == low.strip() or (len(nm) > 5 and nm in low)):
            put(r.room_id, 0.92 + min(len(nm), 40) / 1000, f"'{text}' names {r.name}")  # longer = more specific
        for n, hits in num_hits.items():
            if r in hits:
                s = 0.85 if len(hits) == 1 else 0.6
                if lvl and r.level_id and alnum(lvl.group(1)) in alnum(r.level_id):
                    s += 0.05
                put(r.room_id, s, f"number {n} in '{text}' matches {r.room_id}" + ("" if len(hits) == 1 else f" (one of {len(hits)})"))
        if strict:
            continue
        # kind words + qualifiers ("the north yard", "level 3 mech room")
        kind_hit = any(re.search(rf"\b{w}\b", low) for w in KIND_WORDS.get(r.kind, ()))
        rw_hit = [k for k, ws in ROOM_WORDS.items() if any(re.search(rf"\b{w}\b", low) for w in ws)]
        name_toks = set(re.findall(r"[a-z0-9]+", nm)) | set(re.findall(r"[a-z0-9]+", r.room_id.lower()))
        name_has = [k for k in rw_hit if any(any(w in nt for w in ROOM_WORDS[k]) for nt in name_toks)]
        level_ok = bool(lvl and r.level_id and lvl.group(1) in re.findall(r"\d+", r.level_id))
        if kind_hit or name_has:
            overlap = len((toks - {"the", "room", "in", "to", "at", "on", "level"}) & name_toks)
            s = 0.55 + 0.1 * min(overlap, 2) + (0.15 if level_ok else 0) - (0.2 if lvl and not level_ok else 0)
            put(r.room_id, min(0.85, s), f"'{text}' describes {r.name}")
        fz = fuzz.token_set_ratio(low, nm) / 100 if nm else 0
        if fz >= 0.85:
            put(r.room_id, 0.8 * fz, f"'{text}' ≈ {r.name}")
    ranked = sorted(((rid, round(s, 3), why) for rid, (s, why) in out.items()), key=lambda x: -x[1])
    # ambiguity: when several rooms tie on a loose match, lower all of them
    if len(ranked) >= 2 and ranked[0][1] - ranked[1][1] < 0.05:
        ranked = [(rid, round(s * 0.8, 3), why + " (ambiguous between rooms)") for rid, s, why in ranked]
    return ranked


@dataclass
class LocSignal:
    room_id: str
    source: str  # signage | narration | qr_door_tag | ble_beacon | user | note | previous | drawing_ref
    weight: float
    detail: str
    evidence_ids: list[str] = field(default_factory=list)


@dataclass
class LocationResult:
    room_id: str | None
    confidence: float
    reasons: list[str]
    signals: list[LocSignal]
    disagreement: bool = False

    @property
    def evidence_ids(self) -> list[str]:
        out = []
        for s in self.signals:
            if s.room_id == self.room_id:
                out += s.evidence_ids
        return list(dict.fromkeys(out))


def infer(signals: list[LocSignal]) -> LocationResult:
    if not signals:
        return LocationResult(None, 0.0, ["no location signal (no sign, narration, hint or prior)"], [])
    by_room: dict[str, list[LocSignal]] = {}
    for s in signals:
        by_room.setdefault(s.room_id, []).append(s)
    scores = {}
    for rid, ss in by_room.items():
        # noisy-OR over independent sources (strongest per source)
        best_per_src: dict[str, float] = {}
        for s in ss:
            best_per_src[s.source] = max(best_per_src.get(s.source, 0), s.weight)
        miss = 1.0
        for w in best_per_src.values():
            miss *= 1 - w
        scores[rid] = 1 - miss
    ranked = sorted(scores.items(), key=lambda x: (-x[1], x[0]))
    best, bs = ranked[0]
    second = ranked[1][1] if len(ranked) > 1 else 0.0
    conf = bs * (1 - config.LOC_CONFLICT_PENALTY * second)
    reasons = [f"{s.source}: {s.detail}" for s in by_room[best]]
    disagree = len(ranked) > 1
    if disagree:
        for rid, sc in ranked[1:]:
            srcs = ", ".join(sorted({s.source for s in by_room[rid]}))
            win = ", ".join(sorted({s.source for s in by_room[best]}))
            reasons.append(f"{srcs} pointed to {rid} instead; trusting {win} ({bs:.2f} vs {sc:.2f})")
    return LocationResult(best, round(conf, 3), reasons, signals, disagree)


def hint_weight(hint_source: str | None) -> tuple[str, float]:
    src = hint_source or "unknown_hint"
    return src, config.LOC_WEIGHTS.get(src, config.LOC_WEIGHTS["unknown_hint"])
