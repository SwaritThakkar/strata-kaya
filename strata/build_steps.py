"""Build Steps: the whole site as an instruction book, every trade (internal/plans/10_build_steps.md, phase A).

The dependencies engine (strata/deps.py) generalised from equipment chains to every element of the building:
- an element (planned/elements.csv) has a type from the one template library (strata/templates.py), a place
  (room, level, grid, drawing sheet: the KG planned layer) and a start date; its steps come from the template
- planned/rules.csv links steps of different elements (supports, encloses, cure-wait, inspection hold...)
- equipment elements (GEN-03, CRAH-101-03) ARE the B2 chains: their steps, ids and states come from `Deps`, so
  there is one step graph, ordered by the same `topo`

Step state, as of t: proof accepted > a capture that proved it > the daily-report record > not done (ready,
curing, waiting). Captures (captures/steps/manifest.jsonl, plus live proofs from ingest_capture(step_id=...)) are
judged in time order against what was done at that moment. The catches:
wrong_piece | out_of_order | too_early | skipped, and look-ahead risks. Each becomes a ticket with an owner, a
proof and a need-by. A capture that names nothing we know is "unread": unknown never counts as wrong.
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from strata import config
from strata.deps import DONE, _d, fmt_day, topo
from strata.graph.util import from_iso, iso, short_hash
from strata.schema import Envelope, Party, ProofSpec, ROLES, Severity, Status, Ticket, TicketOption
from strata.templates import EQUIPMENT_RULES, RULES, TRADE_TEMPLATES, TRADES

CATCHES = ("wrong_piece", "out_of_order", "too_early", "skipped")
WORD = {"wrong_piece": "Wrong piece", "out_of_order": "Out of order", "too_early": "Too early", "skipped": "Skipped",
        "lookahead": "Look-ahead"}
AREAS = {"yard": "Generator yard and trench", "dh101": "Data Hall 101 roof bay", "elec111": "Main Electrical Room 111"}
PIECE_RE = re.compile(r"PIECE\s*MARK\s*[:#]?\s*([A-Z]{1,4}-[0-9A-Z]+(?:-[0-9A-Z]+)?)", re.I)
PCT_RE = re.compile(r"(\d{2,3})\s*%")
PM_ROLES = ("project_manager", "superintendent")


def _who(r: str) -> str:
    return r.replace("_", " ")


def _csv(p: Path) -> list[dict]:
    if not p.exists():
        return []
    with p.open(newline="") as fh:
        return list(csv.DictReader(fh))


def manifest(project_dir: Path) -> list[dict]:
    p = Path(project_dir) / "captures" / "steps" / "manifest.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.exists() else []


@dataclass
class BStep:
    id: str
    element: str
    name: str
    label: str
    owner_role: str
    trade: str
    date: date | None
    itp: str | None = None
    wait: int = 0
    rule: str | None = None
    words: tuple = ()
    proof: ProofSpec | None = None
    order_key: int = 0
    equipment: bool = False


@dataclass
class Catch:
    kind: str
    step: str
    blocking: str | None
    capture_id: str
    at: datetime
    sentence: str
    rule: str | None = None
    room_id: str | None = None
    extra: dict = field(default_factory=dict)

    def row(self, book: "Book") -> dict:
        s = book.steps[self.step]
        r = RULES.get(self.rule or "") or {}
        fixed = bool(self.blocking and book.done_at(self.blocking, book.t))
        return {"kind": "catch", "catch": self.kind, "word": WORD[self.kind], "step": self.step, "element": s.element,
                "blocking": self.blocking, "capture_id": self.capture_id, "at": iso(self.at), "sentence": self.sentence,
                "rule": r.get("plain"), "cite": r.get("cite"), "room_id": self.room_id, "fixed": fixed,
                "ticket_id": book.svc._ticket_id("dependency", f"steps:{self.capture_id}:{self.step}"), **self.extra}


class Book:
    """The instruction book as of t. Built from elements.csv, rules.csv, the template library, the B2 chains and
    the step captures. `captures` overrides the manifest (the eval's isolated near-miss cases)."""

    def __init__(self, svc, t: datetime, captures: list[dict] | None = None):
        self.svc, self.t = svc, t
        self.tz = svc._tz()
        self.today = t.astimezone(self.tz).date()
        pdir = Path(svc.project_dir)
        self.elements = {r["element_id"]: r for r in _csv(pdir / "planned" / "elements.csv")}
        self.rules = _csv(pdir / "planned" / "rules.csv")
        self.g = svc._deps(t)
        self.steps: dict[str, BStep] = {}
        self.preds: dict[str, list[str]] = {}
        self.rule_of: dict[tuple[str, str], str] = {}
        self.records: dict[str, date] = {}
        self._build()
        self.succ: dict[str, list[str]] = {k: [] for k in self.steps}
        edges = []
        for b, ps in self.preds.items():
            for a in ps:
                if a in self.steps:
                    edges.append((a, b))
                    self.succ[a].append(b)
        keys = {s.id: (s.date, 1, s.element, s.order_key) for s in self.steps.values()}
        self.order, self.cycles = topo(keys, edges)
        self.pos = {s: i for i, s in enumerate(self.order)}
        rows = manifest(pdir) if captures is None else captures
        self.proofs: dict[str, datetime] = {}
        live = []
        for r in svc.store.conn.execute("SELECT * FROM step_proofs WHERE at <= ? ORDER BY at, id", (iso(t),)):
            j = json.loads(r["json"] or "{}")
            if j.get("kind") == "step_capture":
                live.append({**j, "capture_id": j.get("capture_id") or r["id"], "sim_time": r["at"],
                             "step_id": r["step_id"], "by_role": r["by_role"]})
            elif r["step_id"] in self.steps and r["step_id"] not in self.proofs:
                self.proofs[r["step_id"]] = from_iso(r["at"])
        caps = [c for c in rows if from_iso(c["sim_time"]) <= t]
        ids = {c["capture_id"] for c in caps}
        caps += [c for c in live if c["capture_id"] not in ids]
        self.captures = sorted(caps, key=lambda c: (from_iso(c["sim_time"]), c["capture_id"]))
        self.observed: dict[str, tuple[datetime, str]] = {}
        self.caught: dict[str, Catch] = {}
        self.catches: list[Catch] = []
        self.reads: list[dict] = []
        for c in self.captures:
            self._judge(c)

    # ------------------------------------------------------------ build
    def _build(self) -> None:
        g = self.g
        for eid, e in self.elements.items():
            if e["type"] == "equipment":
                mine = sorted((s for s in g.steps.values() if s.tag == eid), key=lambda s: s.order_key)
                for s in mine:
                    self.steps[s.id] = BStep(id=s.id, element=eid, name=s.name, label=s.label, owner_role=s.owner_role,
                                             trade="equipment", date=s.start, itp=s.itp,
                                             rule=EQUIPMENT_RULES.get(s.name), proof=s.proof, order_key=s.order_key,
                                             equipment=True)
                    self.preds[s.id] = [p for p in g.preds.get(s.id, []) if g.steps.get(p) and g.steps[p].tag == eid]
                continue
            tpl = TRADE_TEMPLATES[e["type"]]
            start = _d(e.get("start"))
            done = (e.get("done") or "").strip()
            names = [x[0] for x in tpl["steps"]]
            if done.startswith("through:"):
                upto = done.split(":", 1)[1]
                rec = names[:names.index(upto) + 1] if upto in names else []
            else:
                rec = [x for x in done.split(";") if x]
            prev = None
            for i, (name, label, owner, pkind, report, itp, day, wait, words, rule) in enumerate(tpl["steps"]):
                sid = f"bs:{eid}:{name}"
                d = start + timedelta(days=day) if start else None
                text = (f"Upload the {report} for {eid}." if report else
                        f"Photo of {eid} ({e['name']}) after: {label}" + (f", piece mark {e['piece_mark']} visible."
                                                                          if e.get("piece_mark") else "."))
                proof = ProofSpec(kind=pkind, tag=eid, room_id=e.get("room_id") or None, report_type=report, text=text)
                self.steps[sid] = BStep(id=sid, element=eid, name=name, label=f"{eid} {label}",
                                        owner_role=owner, trade=tpl["trade"], date=d, itp=itp, wait=wait, rule=rule,
                                        words=words, proof=proof, order_key=i)
                self.preds[sid] = [prev] if prev else []
                if name in rec and d:
                    self.records[sid] = d
                prev = sid
        for r in self.rules:
            a, b = self._sid(r["from_element"], r["from_step"]), self._sid(r["to_element"], r["to_step"])
            if a in self.steps and b in self.steps:
                self.preds.setdefault(b, []).append(a)
                if r.get("rule"):
                    self.rule_of[(a, b)] = r["rule"]

    def _sid(self, el: str, step: str) -> str:
        e = self.elements.get(el) or {}
        return f"st:{el}:{step}" if e.get("type") == "equipment" else f"bs:{el}:{step}"

    # ------------------------------------------------------------ done / state
    def done_at(self, sid: str, t: datetime) -> bool:
        """Was sid done at moment t (records count from their planned day; captures and proofs from their time)."""
        s = self.steps[sid]
        if s.equipment:
            return self.g.state(sid).state == DONE  # B2 state (as of the book's t)
        if sid in self.proofs and self.proofs[sid] <= t:
            return True
        if sid in self.observed and self.observed[sid][0] <= t:
            return True
        d = self.records.get(sid)
        return d is not None and d <= t.astimezone(self.tz).date()

    def _done_date(self, sid: str, t: datetime) -> date | None:
        if sid in self.observed and self.observed[sid][0] <= t:
            return self.observed[sid][0].astimezone(self.tz).date()
        if sid in self.proofs and self.proofs[sid] <= t:
            return self.proofs[sid].astimezone(self.tz).date()
        return self.records.get(sid)

    def state(self, sid: str) -> dict:
        s = self.steps[sid]
        t = self.t
        if s.equipment:
            st = self.g.state(sid)
            return {"state": DONE if st.state == DONE else ("caught" if st.state in ("blocked", "contradicted")
                                                            else self._open_state(sid)), "reason": st.reason,
                    "source": st.source}
        c = self.caught.get(sid)
        if sid in self.proofs:
            return {"state": DONE, "source": "proof", "reason": "proof accepted"}
        if c is not None:
            if c.blocking and self.done_at(c.blocking, t):
                return {"state": DONE, "source": "observation",
                        "reason": f"caught {fmt_day(c.at.astimezone(self.tz).date())}; fixed since "
                                  f"({self.steps[c.blocking].label} proven)"}
            return {"state": "caught", "source": "observation", "reason": c.sentence, "catch": c.kind}
        if sid in self.observed:
            return {"state": DONE, "source": "observation", "reason": f"seen in {self.observed[sid][1]}"}
        if sid in self.records and self.records[sid] <= self.today:
            return {"state": DONE, "source": "record", "reason": "in the daily report"}
        return {"state": self._open_state(sid), "source": "none", "reason": self._open_reason(sid)}

    def _open_state(self, sid: str) -> str:
        if not all(self.done_at(p, self.t) for p in self.preds.get(sid, [])):
            return "waiting"
        s = self.steps[sid]
        prev = self._prev(sid)
        if s.wait and prev:
            d0 = self._done_date(prev, self.t)
            if d0 and (self.today - d0).days < s.wait:
                return "curing"
        return "ready"

    def _open_reason(self, sid: str) -> str:
        st = self._open_state(sid)
        if st == "waiting":
            miss = [p for p in self.preds.get(sid, []) if not self.done_at(p, self.t)]
            return "waits for " + ", ".join(self.steps[p].label for p in miss)
        if st == "curing":
            d0 = self._done_date(self._prev(sid), self.t)
            return f"day {(self.today - d0).days} of {self.steps[sid].wait}: not before {fmt_day(d0 + timedelta(days=self.steps[sid].wait))}"
        s = self.steps[sid]
        return f"ready: planned {fmt_day(s.date)}" if s.date else "ready"

    def _prev(self, sid: str) -> str | None:
        s = self.steps[sid]
        return next((p for p in self.preds.get(sid, []) if self.steps[p].element == s.element), None)

    # ------------------------------------------------------------ reading a capture
    def _parse(self, c: dict) -> tuple[list[str], str | None, str | None]:
        """(element ids named, step name, piece mark read). Only words from the template library."""
        text = " ".join(str(c.get(k) or "") for k in ("text", "read", "note"))
        up = text.upper()
        els = [e for e in self.elements if re.search(rf"(?<![A-Z0-9-]){re.escape(e)}(?![0-9-])", up)]
        pm = PIECE_RE.search(up)
        piece = pm.group(1) if pm else None
        if piece and piece in els:
            els.remove(piece)
        if c.get("location_hint"):  # a grid or element place from the photo's location
            hint = str(c["location_hint"]).upper()
            at = [e for e, r in self.elements.items() if e == hint or ((r.get("grid") or "").upper() == hint
                                                                     and (not piece or r.get("piece_mark")))]
            els = at[:1] + [e for e in els if e not in at[:1]]
        low = text.lower()
        step = c.get("step")
        if not step and els:
            tpl = TRADE_TEMPLATES.get(self.elements[els[0]]["type"])
            hits = [(low.find(w), x[0]) for x in (tpl["steps"] if tpl else []) for w in x[8] if w in low]
            step = max(hits)[1] if hits else None  # the last verb said wins ("piece mark ... set")
        if piece and not step:
            step = "set"
        return els, step, piece

    def _judge(self, c: dict) -> None:
        tc = from_iso(c["sim_time"])
        if c.get("step_id") and c["step_id"] in self.steps:
            s0 = self.steps[c["step_id"]]
            els, step, piece = [s0.element], s0.name, self._parse(c)[2]
        else:
            els, step, piece = self._parse(c)
        cid = c["capture_id"]
        claims = [f"bs:{e}:{step}" for e in els if step and f"bs:{e}:{step}" in self.steps]
        if not claims:
            self.reads.append({"kind": "read", "capture_id": cid, "at": iso(tc), "verdict": "unread",
                               "text": c.get("text") or c.get("read"),
                               "why": "names no element or step in the book: not judged"})
            return
        for sid in claims:
            s = self.steps[sid]
            e = self.elements[s.element]
            room = e.get("room_id") or None
            where = e.get("grid") or room or ""
            verdict = self._verdict(sid, tc, piece)
            if verdict is None:
                self.observed.setdefault(sid, (tc, where or s.element))
                self.reads.append({"kind": "read", "capture_id": cid, "at": iso(tc), "verdict": "proved", "step": sid,
                                   "text": c.get("text") or c.get("read")})
                continue
            kind, blocking, sentence, rule, extra = verdict
            k = Catch(kind, sid, blocking, cid, tc, sentence, rule, room, extra)
            self.caught.setdefault(sid, k)
            self.catches.append(k)
            self.reads.append({"kind": "read", "capture_id": cid, "at": iso(tc), "verdict": kind, "step": sid,
                               "text": c.get("text") or c.get("read")})

    def _verdict(self, sid: str, tc: datetime, piece: str | None):
        s = self.steps[sid]
        e = self.elements[s.element]
        day = tc.astimezone(self.tz).date()
        if piece and e.get("piece_mark") and piece != e["piece_mark"]:
            other = self.elements.get(piece)
            return ("wrong_piece", sid, f"Piece {piece} is set at {e.get('grid') or s.element}, where "
                    f"{e['piece_mark']} belongs" + (f" ({other['name']} goes at {other.get('grid')})" if other else "")
                    + ".", None, {"piece_read": piece, "piece_planned": e["piece_mark"]})
        missing = [p for p in self.preds.get(sid, []) if not self.done_at(p, tc)]
        if missing:
            p = min(missing, key=lambda x: self.pos.get(x, 1 << 30))
            rule = self.rule_of.get((p, sid)) or self.steps[p].rule or s.rule
            return ("out_of_order", p, f"{s.label} happened before {self.steps[p].label}"
                    f" ({_who(self.steps[p].owner_role)}).", rule, {})
        prev = self._prev(sid)
        if s.wait and prev:
            d0 = self._done_date(prev, tc)
            if d0 and (day - d0).days < s.wait:
                n = (day - d0).days
                return ("too_early", f"bs:{s.element}:cylinder_test" if f"bs:{s.element}:cylinder_test" in self.steps
                        else prev, f"{s.label} on day {n} of a {s.wait}-day wait after {self.steps[prev].label} "
                        f"({fmt_day(d0)}); not before {fmt_day(d0 + timedelta(days=s.wait))}.", s.rule,
                        {"day": n, "wait": s.wait})
        if prev:
            chain = [x for x in self.order if self.steps[x].element == s.element
                     and self.steps[x].order_key < self.steps[prev].order_key]
            gap = [x for x in chain if not self.done_at(x, tc)]
            if gap:
                g0 = gap[0]
                return ("skipped", g0, f"{s.label} was done, but {self.steps[g0].label} has no proof"
                        f" ({_who(self.steps[g0].owner_role)}).", self.steps[g0].rule or s.rule, {})
        return None

    # ------------------------------------------------------------ look-ahead
    def _caught_at(self, sid: str, at: datetime) -> bool:
        k = self.caught.get(sid)
        return k is not None and k.at <= at and not (k.blocking and self.done_at(k.blocking, at))

    def root(self, sid: str, at: datetime) -> str | None:
        """The first unproven step upstream of sid whose own prerequisites are all done at `at` (the real blocker)."""
        miss = sorted((p for p in self.preds.get(sid, []) if not self.done_at(p, at)),
                      key=lambda x: self.pos.get(x, 1 << 30))
        seen = set()
        while miss:
            p = miss[0]
            if p in seen:
                return p
            seen.add(p)
            up = sorted((q for q in self.preds.get(p, []) if not self.done_at(q, at)), key=lambda x: self.pos.get(x, 1 << 30))
            if not up:
                return p
            miss = up
        return None

    def risk_at(self, sid: str, at: datetime) -> str | None:
        """Look-ahead rule: sid is due within 3 days of `at` and its real blocker (a trade step) was due already,
        is caught, or is planned on/after sid. Returns the blocker."""
        s = self.steps[sid]
        day = at.astimezone(self.tz).date()
        if s.date is None or not (day <= s.date <= day + timedelta(days=config.LOOKAHEAD_DAYS)) or self.done_at(sid, at):
            return None
        if sid in self.caught and self.caught[sid].at <= at:
            return None
        r = self.root(sid, at)
        if r is None or self.steps[r].equipment:
            return None
        R = self.steps[r]
        return r if (R.date is None or R.date < day or R.date > s.date or self._caught_at(r, at)) else None

    def risks(self) -> list[dict]:
        out, roots = [], set()
        for sid in sorted(self.order, key=lambda x: (self.steps[x].date or date.max, self.pos[x])):
            p = self.risk_at(sid, self.t)
            if p is None or p in roots:  # one row per real blocker: its first dated successor
                continue
            roots.add(p)
            s, P = self.steps[sid], self.steps[p]
            why = (f"{P.label} is caught ({self.caught[p].sentence})" if self._caught_at(p, self.t) else
                   f"{P.label} was due {fmt_day(P.date)} and is not proven" if P.date and P.date < self.today else
                   f"{P.label} is not proven")
            out.append({"kind": "risk", "catch": "lookahead", "word": WORD["lookahead"], "step": sid,
                        "element": s.element, "blocking": p, "date": s.date.isoformat(),
                        "days_ahead": (s.date - self.today).days, "owner": P.owner_role,
                        "sentence": f"{s.label} on {fmt_day(s.date)} needs {P.label} first: {why}.",
                        "rule": (RULES.get(self.rule_of.get((p, sid)) or s.rule or "") or {}).get("plain"),
                        "ticket_id": None if self._caught_at(p, self.t) else
                        self.svc._ticket_id("dependency", f"steps:lookahead:{sid}<-{p}")})
        return out

    # ------------------------------------------------------------ rows
    def chain_sentence(self, sid: str) -> str:
        parts, seen, q = [self._head(sid)], {sid}, [sid]
        while q:
            cur = q.pop(0)
            for p in sorted(self.preds.get(cur, []), key=lambda x: self.pos.get(x, 1 << 30)):
                if p in seen or self.done_at(p, self.t):
                    continue
                seen.add(p)
                st = self.state(p)
                parts.append(f"{self.steps[p].label} ({_who(self.steps[p].owner_role)})"
                             + ("" if st["state"] == "waiting" else f": {st['reason']}"))
                q.append(p)
        return " ← ".join(parts) if len(parts) > 1 else f"{self._head(sid)}: nothing blocks it."

    def _head(self, sid: str) -> str:
        s = self.steps[sid]
        return f"{s.label} ({', '.join(b for b in (fmt_day(s.date) if s.date else None, _who(s.owner_role)) if b)})"

    def step_row(self, sid: str, n: int | None = None, m: int | None = None) -> dict:
        s = self.steps[sid]
        e = self.elements[s.element]
        st = self.state(sid)
        r = RULES.get(s.rule or "") or {}
        return {"kind": "step", "id": sid, "element": s.element, "element_name": e["name"], "name": s.name,
                "label": s.label, "trade": s.trade, "owner": s.owner_role, "date": s.date.isoformat() if s.date else None,
                "itp": s.itp, "wait_days": s.wait or None, "state": st["state"], "reason": st["reason"],
                "source": st.get("source"), "catch": st.get("catch"), "rule": r.get("plain"), "cite": r.get("cite"),
                "room_id": e.get("room_id") or None, "area": e.get("area"), "level_id": e.get("level_id"),
                "proof": s.proof.model_dump(mode="json") if s.proof else None,
                "preds": self.preds.get(sid, []), "n": n, "of": m}

    def element_row(self, eid: str) -> dict:
        e = self.elements[eid]
        mine = [x for x in self.order if self.steps[x].element == eid]
        states = [self.state(x)["state"] for x in mine]
        cur = next((x for x, st in zip(mine, states) if st != DONE), None)
        status = ("caught" if "caught" in states else "done" if mine and all(x == DONE for x in states)
                  else "started" if DONE in states else "not_started")
        return {"kind": "element", "id": eid, "name": e["name"], "type": e["type"],
                "trade": "equipment" if e["type"] == "equipment" else TRADE_TEMPLATES[e["type"]]["trade"],
                "area": e.get("area"), "level_id": e.get("level_id"), "room_id": e.get("room_id") or None,
                "grid": e.get("grid") or None, "sheet": e.get("drawing_sheet"), "piece_mark": e.get("piece_mark") or None,
                "box": [float(e[k]) for k in ("x", "y", "w", "h")] if e.get("x") else None, "status": status,
                "done": states.count(DONE), "steps": len(mine), "current": cur}

    def scope(self, element=None, crew=None, level=None, area=None) -> list[str]:
        ids = list(self.order)
        if element:
            ids = [x for x in ids if self.steps[x].element == element or x == element]
        if crew and crew not in PM_ROLES:
            ids = [x for x in ids if self.steps[x].owner_role == crew]
        if level:
            ids = [x for x in ids if self.elements[self.steps[x].element].get("level_id") == level]
        if area:
            ids = [x for x in ids if area in (self.elements[self.steps[x].element].get("area"),
                                              self.elements[self.steps[x].element].get("room_id"))]
        return ids


# ---------------------------------------------------------------- service mixin
class BuildStepsMixin:
    """Mixed into `Strata` first: the step-catch ticket source, the overlay that closes fixed catches, and the
    public `build_steps` / `prove_step` calls."""

    def _book(self, t: datetime, captures: list[dict] | None = None) -> Book:
        if captures is not None:
            return Book(self, t, captures)
        cache = self.__dict__.setdefault("_book_cache", {})
        c = self.store.conn
        key = (iso(t), self.store.get_meta("sim_now"), c.execute("SELECT COUNT(*) FROM step_proofs").fetchone()[0],
               c.execute("SELECT COUNT(*) FROM changes").fetchone()[0])
        if key not in cache:
            if len(cache) > 32:
                cache.clear()
            cache[key] = Book(self, t)
        return cache[key]

    def _has_book(self) -> bool:
        return (Path(self.project_dir) / "planned" / "elements.csv").exists()

    # ------------------------------------------------------------ ticket source
    def _steps_source(self, t: datetime) -> list[Ticket]:
        if not self._has_book():
            return []
        b = self._book(t)
        out = []
        for k in b.catches:
            out.append(self._catch_ticket(b, k))
        # look-ahead: opened at 18:00 on the first day the rule holds (a caught blocker already has its ticket)
        roots = set()
        for sid in sorted(b.order, key=lambda x: (b.steps[x].date or date.max, b.pos[x])):
            s = b.steps[sid]
            if s.date is None:
                continue
            for k in range(config.LOOKAHEAD_DAYS, -1, -1):
                at = self._local(s.date - timedelta(days=k), config.SHIFT_END)
                if at > t:
                    break
                p = b.risk_at(sid, at)
                if p is not None:
                    if not b._caught_at(p, at) and p not in roots:
                        out.append(self._lookahead_ticket(b, sid, p, at))
                    roots.add(p)
                    break
        return out

    def _need_by(self, b: Book, sid: str, at: datetime) -> tuple[datetime, str]:
        seen, q, best = {sid}, list(b.succ.get(sid, [])), None
        while q:
            n = q.pop(0)
            if n in seen:
                continue
            seen.add(n)
            s = b.steps[n]
            if s.date and (best is None or s.date < best.date):
                best = s
            q += b.succ.get(n, [])
        if best is None or self._local(best.date, config.WORK_START) <= at:
            d = (at + timedelta(days=1)).astimezone(b.tz).date()
            return self._local(d, config.WORK_START), "next work day"
        return self._local(best.date, config.WORK_START), f"{best.label} on {fmt_day(best.date)}"

    def _catch_ticket(self, b: Book, k: Catch) -> Ticket:
        s = b.steps[k.step]
        B = b.steps[k.blocking] if k.blocking else s
        r = RULES.get(k.rule or "") or {}
        if k.kind == "wrong_piece":
            doer, proof = s.owner_role, ProofSpec(kind="photo_serial_room", tag=s.element, room_id=k.room_id,
                                                  text=f"Photo of piece mark {k.extra.get('piece_planned')} set at "
                                                       f"{b.elements[s.element].get('grid')}.")
            fix_step, title = k.step, f"Wrong piece: {k.extra.get('piece_read')} set where {s.element} belongs"
        else:
            doer, proof, fix_step = B.owner_role, B.proof, B.id
            title = f"{WORD[k.kind]}: {s.label} before {B.label}" if k.kind != "too_early" else \
                f"Too early: {s.label} on day {k.extra.get('day')} of {k.extra.get('wait')}"
            if k.kind == "too_early":
                proof = ProofSpec(kind="document_report", tag=s.element, report_type=B.proof.report_type if B.proof else None,
                                  text=f"Engineer's OK and a {B.proof.report_type if B.proof else 'strength test'} for "
                                       f"{s.element} before anything loads it.")
        if doer == s.owner_role:
            acc = "superintendent"
        else:
            acc = "superintendent" if doer != "superintendent" else "project_manager"
        need, basis = self._need_by(b, fix_step, k.at)
        body = k.sentence + (f" Rule: {r['plain']} ({r['cite']})." if r else "")
        return Ticket(id=self._ticket_id("dependency", f"steps:{k.capture_id}:{k.step}"), kind="fix",
                      source="dependency", source_id=f"steps:{k.capture_id}:{k.step}", title=title, body=body,
                      room_id=k.room_id, doer=Party(role=doer), accountable=acc,
                      verifier_role="project_manager" if acc == doer else acc, proof=proof, step_id=fix_step,
                      need_by=need, need_by_basis=basis, blocks=[k.step], opened_at=k.at, updated_at=k.at,
                      waiting_roles=[s.owner_role] if s.owner_role != doer else [], severity=Severity.high,
                      options=[TicketOption(id="opt_" + short_hash(k.step, "stop", n=10),
                                            label=f"Stop work on {s.element} until {B.label} is proven",
                                            owner_role="superintendent", cost_driver="schedule",
                                            effect="The crew moves to its next ready step.")])

    def _lookahead_ticket(self, b: Book, sid: str, p: str, at: datetime) -> Ticket:
        S, P = b.steps[sid], b.steps[p]
        acc = "superintendent" if P.owner_role != "superintendent" else "project_manager"
        src = f"steps:lookahead:{sid}<-{p}"
        return Ticket(id=self._ticket_id("dependency", src), kind="prerequisite", source="dependency", source_id=src,
                      title=f"{P.label} before {S.label} on {fmt_day(S.date)}",
                      body=f"{S.label} is {fmt_day(S.date)}; {P.label} is not proven.",
                      room_id=b.elements[S.element].get("room_id") or None, doer=Party(role=P.owner_role),
                      accountable=acc, verifier_role=acc, proof=P.proof, step_id=p,
                      need_by=self._local(S.date, config.WORK_START), need_by_basis=f"{S.label} on {fmt_day(S.date)}",
                      blocks=[sid], waiting_roles=[S.owner_role] if S.owner_role != P.owner_role else [],
                      opened_at=at, updated_at=at, severity=Severity.medium)

    def _ticket_overlay(self, tk: Ticket, ctx: dict, state: str, write: bool) -> dict:
        if not tk.source_id.startswith("steps:"):
            return super()._ticket_overlay(tk, ctx, state, write)
        if state not in ("draft", "assigned", "acknowledged", "in_progress") or not tk.step_id:
            return {}
        b = self._book(ctx["t"])
        if tk.step_id in b.steps and b.done_at(tk.step_id, ctx["t"]) and tk.step_id not in b.proofs:
            return {"state": "superseded", "closed_at": ctx["t"],
                    "close_reason": f"{b.steps[tk.step_id].label} is proven now."}
        return {}

    # ------------------------------------------------------------ public
    def build_steps(self, action: str = "next", element: str | None = None, crew: str | None = None,
                    level: str | None = None, area: str | None = None, as_of: datetime | str | None = None,
                    step_id: str | None = None, captures: list[dict] | None = None) -> Envelope:
        t0 = self._start()
        tool = "build_steps"
        if not self._has_book():
            return self._error(tool, t0, "This project has no instruction book (planned/elements.csv).", Status.no_match)
        if crew and crew not in ROLES:
            return self._error(tool, t0, f"Unknown crew role '{crew}'. Roles: {', '.join(ROLES)}.")
        t = self._t(as_of) or self.now
        with self._lock:
            b = self._book(t, captures)
            sid = step_id or (element if element and element in b.steps else None)
            if element and element not in b.elements and element not in b.steps:
                return self._error(tool, t0, f"No element or step '{element}'. Elements: {', '.join(b.elements)}.",
                                   Status.no_match)
            el = b.steps[sid].element if sid else element
            return getattr(self, f"_bs_{action}")(b, t0, t, el, sid, crew, level, area)

    def _bs_list(self, b: Book, t0, t, el, sid, crew, level, area) -> Envelope:
        ids = b.scope(el, crew, level, area)
        rows = [b.step_row(x, i + 1, len(ids)) for i, x in enumerate(ids)]
        els = sorted({b.steps[x].element for x in ids}) if crew and crew not in PM_ROLES else \
            [e for e in b.elements if (not level or b.elements[e].get("level_id") == level)
             and (not area or area in (b.elements[e].get("area"), b.elements[e].get("room_id")))]
        rooms = {b.elements[e].get("room_id") for e in els}
        if crew and crew not in PM_ROLES:  # a trade sees its rooms: the other elements there, for context
            els = [e for e in b.elements if b.elements[e].get("room_id") in rooms and (not area or area in (
                b.elements[e].get("area"), b.elements[e].get("room_id")))]
        catches = [k.row(b) for k in b.catches if k.step in ids or b.steps[k.step].element in els]
        risks = [r for r in b.risks() if r["step"] in ids or (r["blocking"] in ids)]
        cur = next((r["n"] for r in rows if r["state"] != DONE), None)
        reads = [r for r in b.reads if not r.get("step") or r["step"] in ids]
        out = rows + [b.element_row(e) for e in els] + catches + risks + self._rules_rows(b, ids, crew) + reads
        out += [{"kind": "area", "id": k, "name": v, "sheet": next((e["drawing_sheet"] for e in b.elements.values()
                                                                       if e.get("area") == k), None)}
                for k, v in AREAS.items()]
        done = sum(1 for r in rows if r["state"] == DONE)
        by_trade: dict[str, list[int]] = {}
        for r in rows:
            v = by_trade.setdefault(r["trade"], [0, 0])
            v[0] += r["state"] == DONE
            v[1] += 1
        out.append({"kind": "progress", "done": done, "total": len(rows), "current": cur,
                    "by_trade": {TRADES[k]: {"done": v[0], "total": v[1]} for k, v in by_trade.items()}})
        open_c = [c for c in catches if not c["fixed"]]
        summary = (f"{done} of {len(rows)} steps done" + (f" for the {_who(crew)}" if crew else "") +
                   (f"; {len(open_c)} caught: " + "; ".join(c["sentence"].rstrip(".") for c in open_c[:2]) if open_c else
                    "; nothing caught") + (f"; {len(risks)} look-ahead risk(s)." if risks else "."))
        return self._env("build_steps", t0, summary=summary, as_of=t, timeline=out, status=Status.ok,
                         needs_human=False, confidence=1.0)

    def _rules_rows(self, b: Book, ids: list[str], crew: str | None) -> list[dict]:
        seen = []
        els = {b.steps[x].element for x in ids}
        for x in b.order:  # the rules on this crew's elements, and the holds other trades put on them
            rs = [b.steps[x].rule] if b.steps[x].element in els else []
            rs += [b.rule_of.get((p, x)) for p in b.preds.get(x, []) if x in ids or p in ids]
            for r in rs:
                if r and r in RULES and r not in seen:
                    seen.append(r)
        if crew and crew not in PM_ROLES:
            return [{"kind": "rule", "id": r, "plain": RULES[r]["plain"], "cite": RULES[r]["cite"]} for r in seen]
        return []

    def _bs_next(self, b: Book, t0, t, el, sid, crew, level, area) -> Envelope:
        ids = b.scope(el, crew, level, area)
        ready = [x for x in ids if b.state(x)["state"] == "ready"]
        ready.sort(key=lambda x: (b.steps[x].date or date.max, b.pos[x]))
        crews: dict[str, str] = {}
        for x in ready:
            crews.setdefault(b.steps[x].owner_role, x)
        rows = []
        for role, x in sorted(crews.items(), key=lambda kv: (b.steps[kv[1]].date or date.max, kv[0])):
            s = b.steps[x]
            rows.append({"kind": "crew", "role": role, "next": x, "label": s.label,
                         "sentence": f"Next up: {s.label}" + (f", {fmt_day(s.date)}" if s.date else "") + ".",
                         "proof": s.proof.text if s.proof else None, "action": "prove",
                         "later": len([y for y in ready if b.steps[y].owner_role == role]) - 1})
        caught = [k.row(b) for k in b.catches if (k.step in ids) and not k.row(b)["fixed"]]
        top = ready[0] if ready else None
        if top:
            card = {**b.step_row(top), "kind": "next"}
            summary = f"Next up for the {_who(crew)}: " if crew else "Next up: "
            summary += f"{b.steps[top].label}" + (f", {fmt_day(b.steps[top].date)}" if b.steps[top].date else "") + \
                f". Proof: {b.steps[top].proof.text if b.steps[top].proof else 'a photo'}"
            out = [card] + rows + caught
        else:
            summary = "Nothing is ready" + (f" for the {_who(crew)}" if crew else "") + ": every open step waits on " \
                "another." if ids else "No steps in this scope."
            out = rows + caught
        if caught:
            summary += f" Also {len(caught)} caught: {caught[0]['sentence']}"
        return self._env("build_steps", t0, summary=summary, as_of=t, timeline=out, status=Status.ok,
                         needs_human=False, confidence=1.0)

    def _bs_explain(self, b: Book, t0, t, el, sid, crew, level, area) -> Envelope:
        if not el:
            return self._error("build_steps", t0, "explain needs element (an element id or a step id).")
        mine = [x for x in b.order if b.steps[x].element == el]
        rows = [b.element_row(el)] + [b.step_row(x, i + 1, len(mine)) for i, x in enumerate(mine)]
        rules = [{"kind": "link", "from": a, "to": x, "rule": (RULES.get(b.rule_of.get((a, x)) or "") or {}).get("plain")}
                 for x in b.steps for a in b.preds.get(x, []) if (b.steps[x].element == el) != (b.steps[a].element == el)
                 and el in (b.steps[x].element, b.steps[a].element)]
        caps = [r for r in b.reads if r.get("step") in mine]
        catches = [k.row(b) for k in b.catches if k.step in mine]
        e = b.elements[el]
        room = self.store.get_node(f"room:{e.get('room_id')}") if e.get("room_id") else None
        kg = {"kind": "kg", "room_id": e.get("room_id"), "room_name": room.props.get("name") if room else None,
              "level_id": e.get("level_id"), "sheet": e.get("drawing_sheet"), "grid": e.get("grid") or None,
              "equipment_chain": e["type"] == "equipment"}
        focus = sid or next((x for x in mine if b.state(x)["state"] != DONE), None)
        sentence = b.chain_sentence(focus) if focus else f"{el}: every step is done."
        return self._env("build_steps", t0, summary=f"{e['name']}: " + sentence, as_of=t,
                         timeline=rows + rules + caps + catches + [kg], status=Status.ok, needs_human=False,
                         confidence=1.0)

    def _bs_why_blocked(self, b: Book, t0, t, el, sid, crew, level, area) -> Envelope:
        if not el:
            return self._error("build_steps", t0, "why_blocked needs element (an element id or a step id).")
        mine = [x for x in b.order if b.steps[x].element == el]
        focus = sid or next((x for x in mine if b.state(x)["state"] != DONE), None)
        if focus is None:
            return self._env("build_steps", t0, summary=f"{el}: every step is done; nothing blocks it.", as_of=t,
                             timeline=[], status=Status.ok, needs_human=False, confidence=1.0)
        sentence = b.chain_sentence(focus)
        miss = [p for p in b.preds.get(focus, []) if not b.done_at(p, t)]
        rows = [{"kind": "blocked", "step": focus, "sentence": sentence, "state": b.state(focus)["state"],
                 "blocking": [b.step_row(p) for p in miss]}]
        return self._env("build_steps", t0, summary=sentence, as_of=t, timeline=rows, status=Status.ok,
                         needs_human=False, confidence=1.0)

    def prove_step(self, step_id: str, by_role: str | None = None, text: str | None = None,
                   capture_id: str | None = None, at: datetime | str | None = None) -> Envelope:
        """A capture claims a step (ingest_capture with step_id). It is judged like any step capture: in order it
        proves the step; otherwise it is caught (and becomes a ticket)."""
        t0 = self._start()
        t = min(self._t(at) or self.now, self.now)
        if step_id.startswith("st:"):
            return self.record_step_proof(step_id, by_role or "project_manager", note=text, capture_id=capture_id, at=t)
        b = self._book(t)
        if step_id not in b.steps:
            return self._error("ingest_capture", t0, f"No step {step_id}.", Status.no_match)
        cid = capture_id or "stp_" + short_hash(step_id, by_role or "", text or "", iso(t), n=10)
        with self.store:
            self.store.conn.execute("INSERT OR IGNORE INTO step_proofs VALUES(?,?,?,?,?,?)",
                                    ("sp_" + short_hash(step_id, cid, n=14), step_id, None, by_role, iso(t),
                                     json.dumps({"kind": "step_capture", "capture_id": cid, "text": text})))
        b = self._book(t)
        read = next((r for r in reversed(b.reads) if r["capture_id"] == cid), None)
        verdict = read["verdict"] if read else "unread"
        row = {**b.step_row(step_id), "kind": "proof", "capture_id": cid, "verdict": verdict}
        k = next((c for c in b.catches if c.capture_id == cid), None)
        if k is not None:
            row["catch"] = k.row(b)
        summary = (f"{b.steps[step_id].label}: proved by {cid}." if verdict == "proved" else
                   f"Caught ({WORD.get(verdict, verdict)}): {k.sentence if k else ''} A ticket is open: "
                   f"{row['catch']['ticket_id']}." if k else f"{cid} recorded.")
        self._sync_tickets(self.now)
        return self._env("ingest_capture", t0, summary=summary, as_of=t, timeline=[row], status=Status.ok,
                         needs_human=False, confidence=1.0)
