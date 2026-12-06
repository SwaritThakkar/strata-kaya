"""Deterministic entity resolution (CONTRACT §7).

A `Mention` (what was read / heard) is scored against every planned `Equipment`
node. Signals: tag (exact or OCR-confusable), serial, manufacturer+model, ratings,
equipment type, size nicknames ("the big Acme unit"), and a location prior.
Output: ranked `Candidate`s with human-readable reasons + a decision:
  link       top >= LINK_THRESHOLD and margin >= LINK_MARGIN
  ambiguous  >= 2 candidates >= CANDIDATE_THRESHOLD within the margin
  tentative  one candidate in [CANDIDATE_THRESHOLD, LINK_THRESHOLD) with a clear margin (needs a human)
  unmatched  nothing >= CANDIDATE_THRESHOLD
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from rapidfuzz import fuzz

from strata import config
from strata.resolve.text import (
    TYPE_SYNONYMS,
    has_generic_noun, CONFUSABLE_PAIRS, SIZE_ATTRS, alnum, canon_attrs, canon_type, collapse_spelled, fold, size_descriptor,
    spoken_to_digits, to_float, types_in_text,
)
from strata.schema import Candidate, EntityRef, Node, NodeType


@dataclass
class Mention:
    text: str = ""  # free text / nickname / spoken phrase
    tag: str | None = None
    serial: str | None = None
    manufacturer: str | None = None
    model: str | None = None
    equipment_type: str | None = None
    description: str | None = None
    attributes: dict[str, float] = field(default_factory=dict)
    room_prior: str | None = None  # room id where the mention was observed / said
    confidence: float = 1.0  # extraction confidence of the mention itself

    def label(self) -> str:
        for v in (self.tag, self.text, self.serial, self.model, self.description, self.manufacturer):
            if v:
                return v
        return "(empty mention)"

    def is_empty(self) -> bool:
        return not any((self.text.strip(), self.tag, self.serial, self.manufacturer, self.model,
                        self.equipment_type, self.description))


@dataclass
class EquipProfile:
    node: Node
    tag: str
    tag_alnum: str
    tag_fold: str
    type: str | None
    manufacturer: str | None
    model: str | None
    attributes: dict[str, float]
    serials: list[str]
    rooms: set[str]  # expected room(s) + last observed room

    @classmethod
    def from_node(cls, n: Node, rooms: set[str] | None = None) -> "EquipProfile":
        p = n.props
        tag = p.get("tag") or n.label
        attrs = canon_attrs(p.get("attributes") or {})
        serials = [s for s in ([p.get("serial")] + list(p.get("observed_serials") or [])) if s]
        return cls(node=n, tag=tag, tag_alnum=alnum(tag), tag_fold=fold(tag), type=canon_type(p.get("type")),
                   manufacturer=p.get("manufacturer"), model=p.get("model"), attributes=attrs, serials=serials,
                   rooms=set(rooms or ({p["room_id"]} if p.get("room_id") else set())))

    def ref(self) -> EntityRef:
        return EntityRef(id=self.node.id, type=NodeType.equipment, label=self.node.label, tag=self.tag)


@dataclass
class Resolution:
    outcome: str  # link | tentative | ambiguous | unmatched
    candidates: list[Candidate]
    mention: Mention

    @property
    def top(self) -> Candidate | None:
        return self.candidates[0] if self.candidates else None

    @property
    def entity_id(self) -> str | None:
        return self.top.entity.id if self.outcome in ("link", "tentative") and self.top else None

    @property
    def confidence(self) -> float:
        if self.outcome in ("link", "tentative") and self.top:
            return round(min(self.top.score, max(self.mention.confidence, 0.0) or 1.0), 3)
        if self.outcome == "ambiguous" and self.top:
            return round(self.top.score - (self.candidates[1].score if len(self.candidates) > 1 else 0) , 3)
        return 0.0


def _windows(text: str, max_len: int = 4) -> list[str]:
    toks = re.findall(r"[A-Za-z0-9]+", text)
    out = []
    for i in range(len(toks)):
        for j in range(i + 1, min(len(toks), i + max_len) + 1):
            out.append("".join(toks[i:j]).upper())
    return out


def _spaced_windows(text: str, max_len: int = 4) -> list[str]:
    toks = re.findall(r"[A-Za-z0-9]+", text)
    return [" ".join(toks[i:j]) for i in range(len(toks)) for j in range(i + 1, min(len(toks), i + max_len) + 1)]


def _digit_runs(text: str) -> list[str]:
    """Maximal runs of tag-like tokens: tokens with digits plus single letters next to them.
    'Libby 202-02' -> ['20202']; 'seven C to 302' -> ['7C', '302']. A sub-window ('02') is never offered."""
    toks = re.findall(r"[A-Za-z0-9]+", text)
    runs, cur = [], []
    for i, t in enumerate(toks):
        has_d = any(c.isdigit() for c in t)
        near_d = any(any(c.isdigit() for c in toks[j]) for j in (i - 1, i + 1) if 0 <= j < len(toks))
        if has_d or (len(t) == 1 and t.isalpha() and near_d and cur):
            cur.append(t)
        else:
            if cur:
                runs.append("".join(cur).upper())
            cur = []
    if cur:
        runs.append("".join(cur).upper())
    return runs


def _mfr_match(a: str | None, b: str | None) -> bool:
    if not a or not b:
        return False
    a1, b1 = a.lower().strip(), b.lower().strip()
    if a1 == b1 or fuzz.token_set_ratio(a1, b1) >= 88:
        return True
    wa, wb = re.findall(r"[a-z0-9&]+", a1), re.findall(r"[a-z0-9&]+", b1)
    if not wa or not wb:
        return False
    if wa[0] == wb[0] or set(wa) & set(wb) - {"inc", "corp", "corporation", "co", "company", "the", "&", "and", "llc", "ltd"}:
        return True
    # abbreviation: "CAT" for "Caterpillar", initials "B&G" for "Bell & Gossett"
    sa, sb = "".join(wa), "".join(wb)
    if min(len(sa), len(sb)) >= 3 and (sb.startswith(sa) or sa.startswith(sb)):
        return True
    return "".join(w[0] for w in wb if w not in ("&", "and")) == sa.replace("&", "") or \
        "".join(w[0] for w in wa if w not in ("&", "and")) == sb.replace("&", "")


def _mfr_in_text(mfr: str | None, text: str) -> bool:
    if not mfr or not text:
        return False
    first = re.escape(mfr.split()[0].lower())
    return re.search(rf"\b{first}\b", text.lower()) is not None


def _model_match(a: str | None, b: str | None) -> float:
    if not a or not b:
        return 0.0
    x, y = alnum(a), alnum(b)
    if not x or not y:
        return 0.0
    if x == y:
        return 1.0
    if fold(a) == fold(b):
        return 0.95
    if len(x) >= 4 and len(y) >= 4 and (x.startswith(y) or y.startswith(x)):
        return 0.85
    short, long_ = sorted((x, y), key=len)
    if len(short) >= 4 and short in long_:
        return 0.85  # family vs full designation: "CVHF" in "CENTRAVACCVHF", "CW114" in "LIEBERTCWCW114"
    r = fuzz.ratio(x, y) / 100
    return r if r >= 0.88 else 0.0


def models_compatible(a: str | None, b: str | None) -> bool:
    """True unless the two model strings clearly name different products (used before raising SPEC_MISMATCH)."""
    if not a or not b or _model_match(a, b) >= 0.85:
        return True
    ta = {t for t in re.findall(r"[a-z0-9]+", a.lower()) if len(t) >= 3}
    tb = {t for t in re.findall(r"[a-z0-9]+", b.lower()) if len(t) >= 3}
    generic = {"series", "unit", "model", "type", "with", "the", "and"}
    return bool((ta & tb) - generic)


def numnorm(s: str | None) -> str:
    """Tag with digit groups as integers: 'PMP-01' -> 'PMP1', 'Pmp 1' -> 'PMP1', 'AHU-202-02' -> 'AHU2022'."""
    parts = re.findall(r"[A-Za-z]+|\d+", str(s or ""))
    return "".join(str(int(p)) if p.isdigit() else p.upper() for p in parts)


def tag_score(mention_tag: str, prof: EquipProfile) -> tuple[float, str | None]:
    m_al, m_fd = alnum(mention_tag), fold(mention_tag)
    if not m_al:
        return 0.0, None
    if m_al == prof.tag_alnum:
        return config.SCORE_TAG_EXACT, f"tag '{mention_tag}' matches {prof.tag} exactly"
    if numnorm(mention_tag) == numnorm(prof.tag) and any(c.isdigit() for c in m_al):
        return config.SCORE_TAG_CONFUSABLE, f"tag '{mention_tag}' matches {prof.tag} (leading zeros / separators differ)"
    if m_fd == prof.tag_fold:
        diffs = sorted({f"{a}/{b}" for a, b in zip(m_al, prof.tag_alnum) if a != b}) if len(m_al) == len(prof.tag_alnum) else []
        return config.SCORE_TAG_CONFUSABLE, (f"tag '{mention_tag}' matches {prof.tag} after OCR-confusable folding"
                                             + (f" ({', '.join(diffs)})" if diffs else ""))
    r = fuzz.ratio(m_fd, prof.tag_fold) / 100
    if r >= config.TAG_FUZZY_MIN and len(m_al) >= 3:
        return round(config.SCORE_TAG_FUZZY_MAX * r, 3), f"tag '{mention_tag}' is close to {prof.tag} ({int(r*100)}% similar)"
    return 0.0, None


def score(m: Mention, prof: EquipProfile) -> tuple[float, list[str], bool]:
    """Returns (score, reasons, identity_is_hard) for one candidate before group-level adjustments."""
    reasons: list[str] = []
    signals: list[tuple[float, str]] = []
    text = collapse_spelled(spoken_to_digits(" ".join(x for x in (m.text, m.description or "") if x)))

    # tag (explicit field, or a tag spoken / written inside the free text)
    if m.tag:
        s, why = tag_score(m.tag, prof)
        if s:
            signals.append((s, why))
    if text:
        wins = set(_windows(text))
        if prof.tag_alnum in wins:
            signals.append((config.SCORE_TAG_EXACT, f"'{m.text or m.description}' names tag {prof.tag}"))
        elif numnorm(prof.tag) in {numnorm(w) for w in _spaced_windows(text)} and any(c.isdigit() for c in prof.tag):
            signals.append((config.SCORE_TAG_CONFUSABLE, f"'{m.text or m.description}' names {prof.tag} (number written differently)"))
        elif prof.tag_fold in {w.translate(str.maketrans({"O": "0", "I": "1", "L": "1", "B": "8", "S": "5"})) for w in wins} and len(prof.tag_alnum) >= 3:
            signals.append((config.SCORE_TAG_CONFUSABLE, f"'{m.text}' contains {prof.tag} after OCR-confusable folding"))

    # tag spoken without its letter prefix ("seven C", "202-02"); group-level uniqueness is checked in resolve()
    suffix_src = [m.tag] if m.tag else []
    if text:
        suffix_src += _digit_runs(text)
    m_pre = re.match(r"^([A-Z]+)", prof.tag_alnum)
    if m_pre and not any(sg[0] >= config.SCORE_TAG_CONFUSABLE for sg in signals):
        rest = prof.tag_alnum[len(m_pre.group(1)):]
        for w in suffix_src:
            wa = alnum(w)
            if len(wa) >= 2 and any(c.isdigit() for c in wa) and wa == rest:
                signals.append((config.SCORE_TAG_SUFFIX, f"'{w}' matches {prof.tag} without its prefix {m_pre.group(1)}"))
                break

    # serial
    if m.serial:
        for s in prof.serials:
            if alnum(s) == alnum(m.serial):
                signals.append((config.SCORE_SERIAL_EXACT, f"serial {m.serial} matches the serial recorded for {prof.tag}"))
            elif fold(s) == fold(m.serial):
                signals.append((config.SCORE_SERIAL_CONFUSABLE, f"serial {m.serial} matches {s} after OCR-confusable folding"))

    # manufacturer / model / type
    mfr_hit = _mfr_match(m.manufacturer, prof.manufacturer) or _mfr_in_text(prof.manufacturer, text)
    fam = re.match(r"[A-Za-z][A-Za-z&-]{3,}", prof.model or "")
    family_hit = bool(fam and text and re.search(rf"\b{re.escape(fam.group(0).lower())}\b", text.lower())
                      and fam.group(0).lower() != (prof.manufacturer or "").lower())
    if family_hit:
        reasons.append(f"product family {fam.group(0)} matches")
        mfr_hit = True
    model_s = max(_model_match(m.model, prof.model),
                  1.0 if prof.model and len(alnum(prof.model)) >= 4 and alnum(prof.model) in set(_windows(text)) else 0.0)
    m_types = {canon_type(m.equipment_type)} if m.equipment_type else set()
    m_types |= types_in_text(text)
    m_types.discard(None)
    type_hit = bool(prof.type and prof.type in m_types)
    type_conflict = bool(m_types and prof.type and prof.type not in m_types)
    if mfr_hit:
        reasons.append(f"manufacturer {prof.manufacturer} matches")
    if model_s:
        reasons.append(f"model {m.model or prof.model} matches {prof.model}" + ("" if model_s == 1.0 else f" ({int(model_s*100)}%)"))
    if type_hit:
        reasons.append(f"type {prof.type} matches")
    if mfr_hit and model_s:
        signals.append((config.SCORE_MFR_MODEL * (0.9 + 0.1 * model_s) / 1.0, "manufacturer + model"))
    elif model_s:
        signals.append((config.SCORE_MODEL_ONLY * model_s, "model"))
    if mfr_hit and (type_hit or (has_generic_noun(text) and not type_conflict)):
        signals.append((config.SCORE_MFR_TYPE, "manufacturer + type"))
    elif type_hit:
        signals.append((config.SCORE_TYPE_ONLY, "type"))
    elif mfr_hit:
        signals.append((config.SCORE_MFR_ONLY, "manufacturer"))

    if not signals:
        return 0.0, [], False
    base, why = max(signals, key=lambda x: x[0])
    hard = base >= config.SCORE_SERIAL_CONFUSABLE
    if why and why not in ("manufacturer + model", "model", "manufacturer + type", "type", "manufacturer"):
        reasons.insert(0, why)
    s = base

    # ratings: support or contradict a soft identity. Hard identities keep their score
    # (a rating difference there is a SPEC_MISMATCH, not a different item).
    if m.attributes and prof.attributes:
        for k, v in m.attributes.items():
            pv = prof.attributes.get(k)
            if pv is None:
                continue
            ok = abs(pv - v) <= max(1e-6, config.ATTR_REL_TOLERANCE * max(abs(pv), abs(v)))
            if ok:
                reasons.append(f"{k} {v:g} matches")
                if not hard:
                    s += config.BONUS_ATTR_MATCH
            else:
                reasons.append(f"{k} {v:g} differs from planned {pv:g}")
                if not hard:
                    s -= config.PENALTY_ATTR_MISMATCH
    if type_hit and not hard and why not in ("manufacturer + type", "type"):
        s += config.BONUS_TYPE_AGREES
    if type_conflict and not hard:
        reasons.append(f"type {', '.join(sorted(m_types))} differs from {prof.type}")
        s -= config.PENALTY_ATTR_MISMATCH
    if m.room_prior and m.room_prior in prof.rooms:
        reasons.append(f"expected / last seen in {m.room_prior}")
        s += config.BONUS_LOCATION_PRIOR
    return max(0.0, min(1.0, round(s, 4))), reasons, hard


def _size(prof: EquipProfile) -> float | None:
    for k in SIZE_ATTRS:
        if k in prof.attributes:
            return prof.attributes[k]
    return None


def resolve(m: Mention, profiles: list[EquipProfile]) -> Resolution:
    if m.is_empty():
        return Resolution("unmatched", [], m)
    scored = []
    for p in profiles:
        s, reasons, hard = score(m, p)
        if s > 0:
            scored.append([s, reasons, p, hard])

    # room-type uniqueness: an unlabeled unit of type T seen in room R, where exactly one T is expected in R
    if m.room_prior:
        m_types = ({canon_type(m.equipment_type)} if m.equipment_type else set()) | types_in_text(
            " ".join(x for x in (m.text, m.description or "") if x))
        m_types.discard(None)
        if m_types:
            in_room = [p for p in profiles if p.type in m_types and m.room_prior in p.rooms]
            if len(in_room) == 1:
                for x in scored:
                    if x[2] is in_room[0] and not x[3] and x[0] < config.SCORE_ROOM_TYPE_UNIQUE:
                        x[0] = config.SCORE_ROOM_TYPE_UNIQUE
                        x[1].append(f"the only {in_room[0].type} expected in {m.room_prior}")

    # vague reference in a known room ("one of the units in hall 101"): every item expected / last seen there
    # becomes a candidate at the ambiguity level, so a human is asked which one rather than told a guess
    text_all = " ".join(x for x in (m.text, m.description or "") if x)
    if m.room_prior and not m.tag and not m.serial and has_generic_noun(text_all):
        have = {id(x[2]) for x in scored}
        for p in profiles:
            if m.room_prior in p.rooms and id(p) not in have:
                scored.append([config.SCORE_ROOM_GENERIC, [f"expected / last seen in {m.room_prior}, which was named"], p, False])
            elif m.room_prior in p.rooms:
                for x in scored:
                    if x[2] is p and x[0] < config.SCORE_ROOM_GENERIC:
                        x[0] = config.SCORE_ROOM_GENERIC

    # ordinal within a type ("the second generator", "gen number three"), ordered by tag
    ordn = ordinal_in(text_all)
    if ordn is None and types_in_text(text_all) and not any(x[3] or x[0] >= config.LINK_THRESHOLD for x in scored):
        # "air handler 3", "pump number 2": a small count after the type word, when nothing else identifies it
        mnum = re.search(r"\b(?:" + "|".join(sorted({re.escape(w) for syns in TYPE_SYNONYMS.values() for w in syns if len(w) > 2},
                                                     key=len, reverse=True)) + r")s?\s+(?:number\s+|no\.?\s*|#\s*)?(\d{1,2})\b",
                         spoken_to_digits(text_all.lower()))
        ordn = int(mnum.group(1)) if mnum else None
    if ordn is not None:
        o_types = types_in_text(text_all) | ({canon_type(m.equipment_type)} if m.equipment_type else set())
        o_types.discard(None)
        if not o_types and scored:  # "the third Skyline unit": the look-alikes tied at the top, if all one type
            top = max(x[0] for x in scored)
            tied = {x[2].type for x in scored if top - x[0] < config.LINK_MARGIN}
            if len(tied) == 1:
                o_types = tied
        group = sorted((p for p in profiles if p.type in o_types), key=lambda p: numnorm(p.tag))
        if o_types and 0 < ordn <= len(group):
            pick = group[ordn - 1]
            hit = next((x for x in scored if x[2] is pick), None)
            if hit is None:
                hit = [0.0, [], pick, False]
                scored.append(hit)
            if hit[0] < config.SCORE_ORDINAL:
                hit[0] = config.SCORE_ORDINAL
            hit[1].append(f"ordinal {ordn} of {len(group)} {pick.type} unit(s) ordered by tag")
            # look-alikes tied on every other signal: the ordinal is the only thing that tells them apart
            rivals = [x for x in scored if x[2] in group and x is not hit and not x[3]]
            if rivals and max(x[0] for x in rivals) >= hit[0] - config.LINK_MARGIN:
                top_other = max(x[0] for x in rivals)
                hit[0] = round(min(config.LINK_THRESHOLD - 0.01, max(hit[0], top_other) + 0.02), 4)
                for x in rivals:
                    x[0] = round(min(x[0], hit[0] - config.LINK_MARGIN - 0.01), 4)

    # nickname size descriptor ("the big Acme unit"): within the matched group of the same type,
    # boost the unique extreme.
    desc = size_descriptor(" ".join(x for x in (m.text, m.description or "") if x))
    if desc and scored:
        group = [x for x in scored if not x[3] and _size(x[2]) is not None]
        if len(group) >= 2:
            sizes = [_size(x[2]) for x in group]
            target = max(sizes) if desc == "big" else min(sizes)
            winners = [x for x in group if _size(x[2]) == target]
            if len(winners) == 1:
                w = winners[0]
                w[0] = min(1.0, round(w[0] + config.BONUS_SIZE_DESCRIPTOR, 4))
                w[1].append(f"'{desc}' picks the {'largest' if desc == 'big' else 'smallest'} of {len(group)} similar units "
                            f"({target:g})")

    # A unique hard identity signal (exact/confusable tag or serial) must retain
    # the configured margin over family, type, rating and room-prior similarities.
    # Otherwise several identical units can accumulate soft bonuses to 1.0 and
    # make a plainly read unique tag look ambiguous.
    hard_matches = [x for x in scored if x[3]]
    if len(hard_matches) == 1:
        hard_score = hard_matches[0][0]
        for candidate in scored:
            if not candidate[3]:
                candidate[0] = min(candidate[0], max(0.0, hard_score - config.LINK_MARGIN))

    scored.sort(key=lambda x: (-x[0], x[2].tag))
    cands = [Candidate(entity=x[2].ref(), score=round(x[0], 3), reasons=x[1] or ["weak similarity"])
             for x in scored[: config.MAX_CANDIDATES]]
    if not cands or cands[0].score < config.CANDIDATE_THRESHOLD:
        return Resolution("unmatched", cands, m)
    top = cands[0].score
    second = cands[1].score if len(cands) > 1 else 0.0
    margin = top - second
    if top >= config.LINK_THRESHOLD and margin >= config.LINK_MARGIN:
        return Resolution("link", cands, m)
    close = [c for c in cands if c.score >= config.CANDIDATE_THRESHOLD and top - c.score < config.LINK_MARGIN]
    if len(close) >= 2:
        return Resolution("ambiguous", close, m)
    return Resolution("tentative", cands, m)


ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
            "ninth": 9, "tenth": 10, "1st": 1, "2nd": 2, "3rd": 3, "4th": 4, "5th": 5, "6th": 6}


def ordinal_in(text: str) -> int | None:
    low = text.lower()
    for w, n in ORDINALS.items():
        if re.search(rf"\b{w}\b", low):
            return n
    m = re.search(r"\b(?:number|no\.?|#)\s*(\d{1,2})\b", spoken_to_digits(low))
    return int(m.group(1)) if m else None


def confusable_note() -> str:
    return ", ".join(f"{k}↔{v}" for k, v in CONFUSABLE_PAIRS.items())


def mention_from_item(item, room_prior: str | None = None) -> Mention:
    """Build a Mention from an extracted XItem, ignoring fields below the confidence floor."""
    def v(f):
        return f.value if f is not None and f.value and f.confidence >= config.MIN_FIELD_CONFIDENCE else None

    attrs = {}
    for a in item.attributes:
        if a.confidence >= config.MIN_FIELD_CONFIDENCE:
            f = to_float(a.value)
            if f is not None:
                from strata.resolve.text import canon_attr
                attrs[canon_attr(a.name)] = f
    confs = [f.confidence for f in (item.tag, item.serial, item.model, item.manufacturer) if f is not None and f.value]
    return Mention(text="", tag=v(item.tag), serial=v(item.serial), manufacturer=v(item.manufacturer),
                   model=v(item.model), equipment_type=v(item.equipment_type), description=v(item.description),
                   attributes=attrs, room_prior=room_prior, confidence=max(confs) if confs else (item.confidence or 0.6))
