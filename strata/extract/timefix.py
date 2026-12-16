"""Repair transcript timestamps against the real media duration.

Models sometimes mix plain seconds with minutes.seconds inside one transcript
("54.0" then "1.01" meaning 1:01 = 61 s), or swap a segment's start and end.
Segments are spoken in order, so any value that jumps backwards and reads as a
valid mm.ss (seconds part < 60) is converted. Some reads instead restart the
clock at each minute mark ("54.08", "1.01", "2.28" meaning 61.01, 62.28): that
reading adds whole minutes and is used only when it fits the media duration
strictly better than mm.ss. Mentions and decisions are then placed inside the
segment whose text contains them. Deterministic, no model call.
"""

from __future__ import annotations

import math

from rapidfuzz import fuzz

from strata.extract.models import Extraction, Loc


def _mmss(t: float) -> float | None:
    m = int(t)
    ss = round((t - m) * 100, 2)
    if ss >= 60 or t < 0:
        return None
    return round(m * 60 + ss, 2)


def _norm(text: str) -> str:
    return " ".join(text.lower().split())


def _restart(t: float, high: float) -> float:
    """The clock restarted at a minute mark: add the fewest whole minutes that keep the order."""
    return round(t + 60 * math.ceil((high - 1.0 - t) / 60), 2)


def _repair(segs: list[tuple[float | None, float | None]], duration: float | None,
            restart: bool) -> tuple[list[tuple[float | None, float | None]], int]:
    """One reading of the segment times. Returns the fixed times and how badly they fit (clamped or still
    backwards values)."""
    out, high, bad = [], 0.0, 0
    limit = (duration or 0) + 1.0
    for seg in segs:
        vals = []
        for v in seg:
            nv = v
            if v is not None and v < high - 1.0:
                c = _restart(v, high) if restart else _mmss(v)
                if c is not None and c >= high - 1.0 and (not duration or c <= limit):
                    nv = c
                else:
                    bad += 1
            if duration and nv is not None and nv > limit:
                c = _mmss(nv)
                nv = c if c is not None and c <= limit else min(nv, duration)
                bad += 1
            vals.append(nv)
        a, b = sorted(vals, key=lambda x: (x is None, x))
        out.append((a, b))
        high = max(high, *(x for x in (a, b) if x is not None))
    return out, bad


def repair_segments(ex: Extraction, duration: float | None) -> int:
    """Fix segment times in place. Returns how many values were changed."""
    segs = [(s.t_start, s.t_end) for s in ex.segments]
    fixed, bad = _repair(segs, duration, restart=False)
    if bad and duration:
        alt, bad2 = _repair(segs, duration, restart=True)
        if bad2 < bad:
            fixed = alt
    changed = 0
    for seg, (a, b), old in zip(ex.segments, fixed, segs):
        changed += sum(x != y for x, y in zip((a, b), old))
        seg.t_start, seg.t_end = a, b
    return changed


def _segments_for(ex: Extraction, text: str) -> list[tuple[float, float]]:
    """Segments whose text contains the mention / quote (best matches first)."""
    n = _norm(text)
    if not n:
        return []
    scored = []
    for seg in ex.segments:
        s = fuzz.partial_ratio(n, _norm(seg.text)) if len(n) <= len(seg.text) else fuzz.partial_ratio(_norm(seg.text), n)
        if s >= 80:
            scored.append((-s, seg.t_start, seg.t_end))
    return [(a, b) for _, a, b in sorted(scored)]


def _place(loc: Loc, text: str, ex: Extraction, duration: float | None) -> bool:
    if loc.t_start is None:
        return False
    spans = _segments_for(ex, text)
    if not spans:
        if duration and loc.t_start > duration + 1:
            c = _mmss(loc.t_start)
            loc.t_start = c if c is not None and c <= duration + 1 else duration
            return True
        return False
    a, b = _mmss(loc.t_start), _mmss(loc.t_end) if loc.t_end is not None else None
    for s0, s1 in spans:
        inside = lambda v: v is not None and s0 - 1.0 <= v <= s1 + 1.0
        if inside(loc.t_start) and (loc.t_end is None or inside(loc.t_end)):
            return False
    for s0, s1 in spans:
        inside = lambda v: v is not None and s0 - 1.0 <= v <= s1 + 1.0
        if inside(a) and (loc.t_end is None or inside(b)):
            loc.t_start, loc.t_end = a, b
            return True
    loc.t_start, loc.t_end = spans[0]  # cite the whole sentence rather than a wrong second
    return True


def normalize_times(ex: Extraction, duration: float | None) -> Extraction:
    if not ex.segments and not ex.mentions and not ex.decisions:
        return ex
    n = repair_segments(ex, duration)
    for m in ex.mentions:
        n += _place(m.loc, m.text, ex, duration)
    for d in ex.decisions:
        n += _place(d.loc, d.quote, ex, duration)
    if duration:
        ex.duration_s = round(duration, 3)
    if n:
        ex.warnings = list(dict.fromkeys(ex.warnings + [f"repaired {n} transcript timestamp(s) against the media duration"]))
    return ex
