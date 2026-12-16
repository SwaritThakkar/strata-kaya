"""Ordered dependencies (B2): each item's chain of steps from a per-type template plus the schedule, sorted
topologically (cycles reported, never a crash). Step state comes from what was observed, which beats the records.

A 3-day look-ahead catches steps whose prerequisites are not proven (with the slack-vs-fix-time rule against alert
fatigue), offers options, releases the next crew on accepted proof and writes the "who's blocking whom" sentence.
Steps carry commissioning levels and ITP hold / witness points. An energization gate is never released by Strata:
only a signature recorded by an authorized role marks it done.

The templates are hand-written and generic (no project strings). planned/steps.csv adds dates for steps the
schedule doesn't have; the findings engine never reads it.
"""

from __future__ import annotations

import csv
import heapq
import json
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from strata import config
from strata.diff.context import DiffContext
from strata.graph.util import iso, short_hash
from strata.schema import (
    EdgeType, Envelope, FindingCode, Layer, NodeType, Party, ProofSpec, Severity, Status, Ticket, TicketOption,
)

# (step, Cx level, ITP point, default owner, proof kind, report type)
_SITE = "site"
TEMPLATES: dict[str, dict] = {
    "pad_mounted": {"outdoor_storage_ok": True, "site": "pad_cured", "steps": [
        ("pad_cured", None, None, "superintendent", "document_report", "cylinder break report at or above design strength"),
        ("submittal_ok", None, None, "project_engineer", "record_change", None),
        ("delivered", "L2", None, "receiving_clerk", "photo_room", None),
        ("set", None, None, "rigging_crew", "photo_serial_room", None),
        ("anchored", None, None, "rigging_crew", "document_report", "anchor inspection / torque log"),
        ("inspected_L2", "L2", "hold", "commissioning_agent", "document_report", "L2 inspection report"),
        ("connected", "L3", "witness", "electrical_foreman", "document_report", "termination report"),
        ("tested", "L4", "hold", "commissioning_agent", "document_report", "load-bank / functional test report"),
        ("energized", None, "gate", "superintendent", "signed_permit", "energization permit + LOTO removal")]},
    "indoor_electrical": {"outdoor_storage_ok": False, "site": "room_ready", "steps": [
        ("room_ready", None, None, "superintendent", "photo_room", None),
        ("submittal_ok", None, None, "project_engineer", "record_change", None),
        ("delivered", "L2", None, "receiving_clerk", "photo_room", None),
        ("set", None, None, "rigging_crew", "photo_serial_room", None),
        ("anchored", None, None, "rigging_crew", "document_report", "anchor inspection / torque log"),
        ("inspected_L2", "L2", "hold", "commissioning_agent", "document_report", "L2 inspection report"),
        ("connected", "L3", "witness", "electrical_foreman", "document_report", "termination report"),
        ("tested", "L4", "hold", "commissioning_agent", "document_report", "megger / IR report"),
        ("energized", None, "gate", "superintendent", "signed_permit", "energization permit + LOTO removal")]},
    "battery_cabinet": {"outdoor_storage_ok": False, "site": "room_ready", "steps": [
        ("room_ready", None, None, "superintendent", "photo_room", None),
        ("submittal_ok", None, None, "project_engineer", "record_change", None),
        ("delivered", "L2", None, "receiving_clerk", "photo_room", None),
        ("set", None, None, "rigging_crew", "photo_serial_room", None),
        ("anchored", None, None, "rigging_crew", "document_report", "anchor inspection / torque log"),
        ("inspected_L2", "L2", "hold", "commissioning_agent", "document_report", "L2 inspection report"),
        ("connected", None, None, "electrical_foreman", "document_report", "termination report"),
        ("tested", "L4", "hold", "commissioning_agent", "document_report", "battery acceptance test report")]},
    "mechanical": {"outdoor_storage_ok": False, "site": "room_ready", "steps": [
        ("room_ready", None, None, "superintendent", "photo_room", None),
        ("submittal_ok", None, None, "project_engineer", "record_change", None),
        ("delivered", "L2", None, "receiving_clerk", "photo_room", None),
        ("set", None, None, "rigging_crew", "photo_serial_room", None),
        ("anchored", None, None, "rigging_crew", "document_report", "anchor inspection / torque log"),
        ("inspected_L2", "L2", "hold", "commissioning_agent", "document_report", "L2 inspection report"),
        ("connected", "L3", "witness", "mechanical_foreman", "document_report", "pipe + power report"),
        ("tested", "L4", "hold", "commissioning_agent", "document_report", "functional test report"),
        ("first_start", None, "gate", "superintendent", "signed_permit", "first start permit + LOTO removal")]},
}
TYPE_TEMPLATE = {"generator": "pad_mounted", "transformer": "pad_mounted", "mv_switchgear": "indoor_electrical",
                 "lv_switchboard": "indoor_electrical", "ats": "indoor_electrical", "ups": "indoor_electrical",
                 "pdu": "indoor_electrical", "busway": "indoor_electrical", "battery_cabinet": "battery_cabinet",
                 "chiller": "mechanical", "crah": "mechanical", "pump": "mechanical"}
CX_LEGEND = {"L1": "factory witness: not tracked in this data", "L2": "delivered and inspected",
             "L3": "connected (witness)", "L4": "tested (hold)", "L5": "integrated systems test: not tracked in this data"}
SITE_STEPS = ("pad_cured", "room_ready")
GATE_STEPS = ("energized", "first_start")
SET_BLOCKERS = {FindingCode.wrong_location, FindingCode.damaged_on_arrival, FindingCode.conflicting_decisions,
                FindingCode.install_before_approval, FindingCode.spec_mismatch, FindingCode.area_not_ready}
DONE = "done"
UNIT = {"kva": "kVA", "kw": "kW", "tons": "tons", "capacity_tons": "tons", "voltage": ""}


def fmt_day(d: date) -> str:
    return f"{d:%a} {d.day} {d:%b}"


def fmt_short(d: date) -> str:
    return f"{d.day} {d:%b}"


def _who(r: str) -> str:
    return r.replace("_", " ")


def _d(s) -> date | None:
    try:
        return date.fromisoformat(str(s)[:10]) if s else None
    except ValueError:
        return None


@dataclass
class Step:
    id: str
    tag: str | None
    name: str
    cx: str | None
    itp: str | None
    owner_role: str
    start: date | None
    end: date | None
    proof: ProofSpec
    activity_id: str | None = None
    delivery_id: str | None = None
    template: str = "default"
    label: str = ""
    eq_id: str | None = None
    order_key: int = 0


@dataclass
class StepState:
    state: str  # done | in_progress | not_started | contradicted | blocked | unknown | ready_for_signoff | not_ready
    source: str  # proof | finding | observation | record | schedule | none
    evidence_ids: list[str] = field(default_factory=list)
    reason: str = ""
    at: datetime | None = None
    finding_id: str | None = None


@dataclass
class Risk:
    step: str
    date: str
    days_ahead: int
    blocking: str
    owner: str
    why: str
    evidence_ids: list[str]
    options: list[TicketOption]
    slack: int | None
    tag: str | None
    state: str

    def row(self) -> dict:
        d = asdict(self)
        d["options"] = [o.model_dump(mode="json") for o in self.options]
        return {"kind": "risk", **d}


def load_steps_csv(project_dir: Path) -> dict[tuple[str, str], dict]:
    p = Path(project_dir) / "planned" / "steps.csv"
    if not p.exists():
        return {}
    with p.open(newline="") as fh:
        return {(r["tag"], r["step"]): r for r in csv.DictReader(fh)}


def topo(keys: dict[str, tuple], edges: list[tuple[str, str]]) -> tuple[list[str], list[list[str]]]:
    """Kahn with a deterministic key, then Tarjan on what is left: (order, cycles). Cycle members are not ordered."""
    succ: dict[str, list[str]] = {k: [] for k in keys}
    indeg = {k: 0 for k in keys}
    for a, b in edges:
        if a in keys and b in keys:
            succ[a].append(b)
            indeg[b] += 1

    def k(n):
        d, lvl, tag, idx = keys[n]
        return (d or date.max, lvl, tag or "", idx, n)
    heap = [(k(n), n) for n, v in indeg.items() if v == 0]
    heapq.heapify(heap)
    order = []
    while heap:
        _, n = heapq.heappop(heap)
        order.append(n)
        for m in succ[n]:
            indeg[m] -= 1
            if indeg[m] == 0:
                heapq.heappush(heap, (k(m), m))
    left = [n for n in keys if n not in set(order)]
    cycles: list[list[str]] = []
    if left:
        idx, low, stack, on, i = {}, {}, [], set(), [0]

        def strong(v):
            idx[v] = low[v] = i[0]
            i[0] += 1
            stack.append(v)
            on.add(v)
            for w in succ[v]:
                if w not in left:
                    continue
                if w not in idx:
                    strong(w)
                    low[v] = min(low[v], low[w])
                elif w in on:
                    low[v] = min(low[v], idx[w])
            if low[v] == idx[v]:
                comp = []
                while True:
                    w = stack.pop()
                    on.discard(w)
                    comp.append(w)
                    if w == v:
                        break
                if len(comp) > 1 or v in succ[v]:
                    cycles.append(sorted(comp))
        for v in sorted(left):
            if v not in idx:
                strong(v)
        cycles.sort()
    return order, cycles


def frontier_ids(order: list[str], preds: dict[str, list[str]], states: dict[str, str],
                 cycles: list[list[str]]) -> list[str]:
    """Steps not done (and not blocked) whose every prerequisite is done. Cycle members never qualify."""
    cyc = {s for c in cycles for s in c}
    return [s for s in order if s not in cyc and states.get(s) not in (DONE, "blocked")
            and all(states.get(p) == DONE for p in preds.get(s, []))]


class Deps:
    """The step DAG as of t. Built from the graph (bi-temporal), steps.csv and accepted step proofs."""

    def __init__(self, svc, t: datetime, exclude_proofs: tuple[str, ...] = ()):
        self.svc, self.t = svc, t
        self.tz = svc._tz()
        self.today = t.astimezone(self.tz).date()
        self.ctx = DiffContext(svc.store, t, svc.info.timezone)
        fc = svc._fold_ctx(t)
        self.findings = sorted((f for f in fc["findings"].values() if f.id not in fc["ends"]),
                               key=lambda f: (f.detected_at, f.id))
        self.csv = load_steps_csv(svc.project_dir)
        self.accepted = {r["step_id"]: dict(r) for r in svc.store.conn.execute(
            "SELECT * FROM step_proofs WHERE at <= ? ORDER BY at, id", (iso(t),)) if r["step_id"] not in exclude_proofs}
        self.pending = {}
        for c in svc._changes(t):
            if c.status == "pending" and c.subject and c.action in ("move", "cancel", "hold"):
                self.pending.setdefault(c.subject.id, c)
        self.steps: dict[str, Step] = {}
        self.preds: dict[str, list[str]] = {}
        self.set_room: dict[str, str | None] = {}
        self.moved: dict[str, bool] = {}
        self._build()
        self.succ: dict[str, list[str]] = {k: [] for k in self.steps}
        edges = []
        for b, ps in self.preds.items():
            for a in ps:
                if a in self.steps:
                    edges.append((a, b))
                    self.succ[a].append(b)
        keys = {s.id: (s.start, 0 if s.tag is None else 1, s.tag, s.order_key) for s in self.steps.values()}
        self.order, self.cycles = topo(keys, edges)
        self._st: dict[str, StepState] = {}
        self._blocked = self._blockers()

    # ------------------------------------------------------------ build
    def _deliveries_of(self, eq: str) -> list[str]:
        po = self.ctx.po_line(eq)
        if po is None:
            return []
        return sorted({e.dst.removeprefix("del:") for e in self.ctx.out(po.id, EdgeType.delivered_on)})

    def _slip_claims(self) -> dict[str, set[str]]:
        """delivery id -> item ids named on a slip for it (observed by t)."""
        out: dict[str, set[str]] = {}
        caps = {c.props.get("capture_id"): c for c in self.ctx.by_type(NodeType.capture) if c.props.get("kind") == "slip"}
        for c in caps.values():
            doc = c.props.get("document") or {}
            if isinstance(doc, str):
                try:
                    doc = json.loads(doc)
                except ValueError:
                    doc = {}
            v = doc.get("delivery_id")
            did = v.get("value") if isinstance(v, dict) else v
            items = {o.props["entity_id"] for o in self.ctx.by_type(NodeType.observation)
                     if o.props.get("capture_id") == c.props.get("capture_id") and o.props.get("entity_id")}
            if not items:
                continue
            day = c.recorded_at.astimezone(self.tz).date()
            cands = sorted({d for eq in items for d in self._deliveries_of(eq)})
            # a slip carries the vendor's packing-list number; match it to our delivery by id, else by its date
            hit = [d for d in cands if d == did] or [d for d in cands if (n := self.ctx.nodes.get(f"del:{d}"))
                                                     and _d(n.props.get("expected_date")) == day]
            if len(hit) == 1:
                out.setdefault(hit[0], set()).update(items)
        return out

    def _bind_delivery(self, eq: str, tag: str, claims: dict[str, set[str]]) -> str | None:
        row = self.csv.get((tag, "delivered"))
        if row and row.get("delivery_id"):
            return row["delivery_id"]
        dels = self._deliveries_of(eq)
        if len(dels) == 1:
            return dels[0]
        if not dels:
            return None
        for d in dels:
            if eq in claims.get(d, set()):
                return d
        claimed = {d for d in dels if claims.get(d)}
        claimed |= {r["delivery_id"] for (tg, st), r in self.csv.items() if st == "delivered" and tg != tag
                    and r.get("delivery_id") in dels}
        rest = [d for d in dels if d not in claimed]
        if len(rest) == 1:
            return rest[0]
        for f in self.findings:
            v = (f.expected.values.get("delivery") if f.expected else None)
            if f.subject and f.subject.id == eq and v in dels:
                return v
        return None

    def _site_step(self, act, tpl_name: str) -> str:
        sid = f"st:{act.props['activity_id']}"
        if sid not in self.steps:
            tpl = TEMPLATES[tpl_name]
            name = tpl["site"]
            spec = next(x for x in tpl["steps"] if x[0] == name)
            proof = ProofSpec(kind=spec[4], report_type=spec[5], room_id=act.props.get("room_id"),
                              text=(f"Upload the {spec[5]} for {act.props['activity_id']}." if spec[5]
                                    else f"Photo of {act.props.get('room_id')} ready for the work."))
            self.steps[sid] = Step(id=sid, tag=None, name=name, cx=None, itp=None, owner_role=spec[3],
                                   start=_d(act.props.get("start")), end=_d(act.props.get("finish")), proof=proof,
                                   activity_id=act.props["activity_id"], template=tpl_name,
                                   label=f"{act.props.get('name')} ({act.props['activity_id']})")
            self.preds[sid] = []
        return sid

    def _build(self) -> None:
        ctx = self.ctx
        eqs = sorted(ctx.by_type(NodeType.equipment), key=lambda n: n.id)
        act_items: dict[str, list[str]] = {}
        acts = {}
        for n in eqs:
            act, _ = ctx.activity(n.id)
            acts[n.id] = act
            if act is not None:
                act_items.setdefault(act.id, []).append(n.id)
        claims = self._slip_claims()
        tags = {n.id: n.props.get("tag") or n.label for n in eqs}
        for n in eqs:
            eq, tag = n.id, tags[n.id]
            tname = TYPE_TEMPLATE.get(n.props.get("type") or "", "indoor_electrical")
            tpl = TEMPLATES[tname]
            act = acts[eq]
            eff = ctx.effective_spec(eq) if ctx.answers else []
            moved_to = eff[0].dst.split(":", 1)[1] if eff and eff[0].layer == Layer.decision and \
                ctx.verdict_of(eff[0].props.get("decision_id"), eq) == "approved" else None
            planned = ctx.planned_spec(eq)
            room = moved_to or (planned.dst.removeprefix("room:") if planned else n.props.get("room_id"))
            self.set_room[tag] = room
            self.moved[tag] = bool(moved_to)
            site, set_preds = [], []
            if act is not None:
                for pe in ctx.inn(act.id, EdgeType.precedes):
                    pred = ctx.nodes.get(pe.src)
                    if pred is None:
                        continue
                    if moved_to and pred.props.get("room_id") and pred.props["room_id"] != moved_to:
                        continue
                    if pred.id in act_items:
                        set_preds += [f"st:{tags[x]}:set" for x in act_items[pred.id] if x != eq]
                    else:
                        site.append(self._site_step(pred, tname))
            did = self._bind_delivery(eq, tag, claims)
            prev = None
            for i, (name, cx, itp, owner, pkind, report) in enumerate(tpl["steps"]):
                if name in SITE_STEPS:
                    continue
                sid = f"st:{tag}:{name}"
                row = self.csv.get((tag, name)) or {}
                start = end = _d(row.get("planned_date"))
                aid = None
                if name == "set" and act is not None:
                    aid = act.props["activity_id"]
                    start, end = _d(act.props.get("start")), _d(act.props.get("finish"))
                if name == "delivered" and start is None and did:
                    dn = ctx.nodes.get(f"del:{did}")
                    start = end = _d(dn.props.get("expected_date")) if dn else None
                if pkind in ("photo_room", "photo_serial_room"):
                    text = f"Photo of {tag} " + ("on site (out of the warehouse)" if name == "delivered" else f"in {room}") + "."
                elif pkind == "record_change":
                    text = f"The approved submittal for {tag}."
                else:
                    text = f"Upload the {report} for {tag}."
                proof = ProofSpec(kind=pkind, tag=tag, room_id=room if pkind.startswith("photo") else None,
                                  report_type=report, safety=itp == "gate", text=text,
                                  states=["installed"] if name == "set" else [])
                self.steps[sid] = Step(id=sid, tag=tag, name=name, cx=cx, itp=itp,
                                       owner_role=row.get("owner_role") or owner, start=start, end=end, proof=proof,
                                       activity_id=aid, delivery_id=did if name == "delivered" else None,
                                       template=tname, eq_id=eq, order_key=i)
                if name == "submittal_ok":
                    ps = []
                elif name == "delivered":
                    ps = [f"st:{tag}:submittal_ok"] + (site if tpl["outdoor_storage_ok"] else [])
                elif name == "set":
                    ps = [f"st:{tag}:delivered"] + site + set_preds
                    c = self.pending.get(eq)
                    if c is not None:
                        pid = f"st:{tag}:decision_pending"
                        self.steps[pid] = Step(id=pid, tag=tag, name="decision_pending", cx=None, itp=None,
                                               owner_role="project_manager", start=None, end=None, eq_id=eq,
                                               proof=ProofSpec(kind="record_change", tag=tag, change_id=c.id,
                                                               text=f"Approve or reject: {c.plain}"),
                                               template=tname, order_key=i)
                        self.preds[pid] = []
                        ps.append(pid)
                else:
                    ps = [prev] if prev else []
                self.preds[sid] = ps
                prev = sid
        for s in self.steps.values():  # labels
            if not s.label:
                s.label = self._label(s)

    def _label(self, s: Step) -> str:
        if s.name == "delivered":
            return f"{s.tag} on site"
        if s.name == "set":
            return f"{s.tag} set" + (f" in {self.set_room.get(s.tag)}" if self.moved.get(s.tag) else "")
        if s.name == "submittal_ok":
            return f"{s.tag} submittal approved"
        if s.name == "decision_pending":
            return f"{s.tag}: a change waits for approval"
        return f"{s.tag} {s.name.replace('_', ' ')}"

    # ------------------------------------------------------------ state
    def _blockers(self) -> dict[str, object]:
        out: dict[str, object] = {}
        for f in self.findings:
            if f.code not in SET_BLOCKERS or not f.subject:
                continue
            tag = f.subject.tag or f.subject.label
            out.setdefault(f"st:{tag}:set", f)
            if f.code == FindingCode.area_not_ready:
                for p in self.preds.get(f"st:{tag}:set", []):
                    if self.steps.get(p) and self.steps[p].name in SITE_STEPS:
                        out.setdefault(p, f)
        return out

    def _obs(self, eq: str):
        return [(o, e) for o, e in self.ctx.observations_of(eq) if e.props.get("outcome") == "link"]

    def _room_kind(self, rid: str | None) -> str | None:
        n = self.ctx.room(rid) if rid else None
        return n.props.get("kind") if n else None

    def _room_name(self, rid: str | None) -> str:
        n = self.ctx.room(rid) if rid else None
        return n.props.get("name") or rid if n else (rid or "an unknown place")

    def state(self, sid: str) -> StepState:
        if sid not in self._st:
            self._st[sid] = self._state(sid)
        return self._st[sid]

    def _state(self, sid: str) -> StepState:
        s = self.steps[sid]
        if sid in self.accepted:
            a = self.accepted[sid]
            return StepState(DONE, "proof", [], f"proof accepted by the {_who(a['by_role'] or 'project manager')}")
        f = self._blocked.get(sid)
        if f is not None:
            cap = next(iter(self.svc._finding_caps(f.id)), None)
            return StepState("blocked", "finding", self._fev(f),
                             f"{f.code.value}: {f.title}" + (f" ({cap})" if cap else "") + ".", f.detected_at, f.id)
        if s.name in GATE_STEPS:
            ready, reasons = self.gate_status(sid)
            return StepState("ready_for_signoff" if ready else "not_ready", "rule", [], "; ".join(reasons))
        ctx = self.ctx
        if s.name in SITE_STEPS:
            act = ctx.nodes.get(f"act:{s.activity_id}")
            st = (act.props.get("status") if act else None) or "unknown"
            ev = list(act.evidence_ids[:1]) if act else []
            if st == "complete":
                return StepState(DONE, "record", ev, "complete in the schedule")
            if st == "in_progress":
                return StepState("in_progress", "record", ev, f"in progress, finishes {fmt_day(s.end)}" if s.end else "in progress")
            return StepState("not_started", "schedule", ev, "not started")
        if s.name == "submittal_ok":
            sub = ctx.latest_submittal(s.eq_id)
            if sub is None:
                return StepState("unknown", "none", [], "no submittal on record")
            if sub.props.get("status") == "approved":
                return StepState(DONE, "record", list(sub.evidence_ids[:1]), "approved")
            return StepState("not_started", "record", list(sub.evidence_ids[:1]),
                             f"submittal {sub.props.get('submittal_id')} is {str(sub.props.get('status')).replace('_', ' ')}")
        if s.name == "decision_pending":
            c = self.pending.get(s.eq_id)
            return StepState("not_started", "record", list(c.evidence_ids[:2]) if c else [],
                             f"{c.plain} {self.svc._said(c)}." if c else "waiting for approval")
        obs = self._obs(s.eq_id)
        if s.name == "delivered":
            inst = [o for o, _ in obs if o.props.get("state") == "installed"]
            if inst:
                return StepState(DONE, "observation", list(inst[0].evidence_ids[:2]), "seen installed",
                                 inst[0].recorded_at)
            seen = [o for o, _ in obs if o.props.get("room_id") or o.props.get("capture_kind") == "slip"]
            dn = ctx.nodes.get(f"del:{s.delivery_id}") if s.delivery_id else None
            onsite = bool(dn and dn.props.get("status") == "received" and self._room_kind(dn.props.get("gate")) != "warehouse")
            if seen:
                last = seen[-1]
                ev = list(last.evidence_ids[:1]) + (list(dn.evidence_ids[:1]) if dn else [])
                if self._room_kind(last.props.get("room_id")) == "warehouse":
                    d0 = last.recorded_at.astimezone(self.tz).date()
                    word = "photo" if last.props.get("capture_kind") in ("photo", "nameplate", "video") else \
                        (last.props.get("capture_kind") or "capture")
                    where = self._room_name(last.props.get("room_id"))
                    if onsite:
                        return StepState("contradicted", "observation", ev,
                                         f"{s.delivery_id} says received {fmt_short(_d(dn.props.get('expected_date')))}, "
                                         f"but the {fmt_short(d0)} {word} shows it in {where}.", last.recorded_at)
                    return StepState("unknown", "observation", ev,
                                     f"last seen in {where} ({fmt_short(d0)}); nothing shows it on site.",
                                     last.recorded_at)
                return StepState(DONE, "observation", ev, "seen on site", last.recorded_at)
            if dn is None:
                return StepState("unknown", "none", [], "no delivery on record for it, and no sighting")
            ev = list(dn.evidence_ids[:1])
            if dn.props.get("status") == "received":
                if onsite:
                    return StepState(DONE, "record", ev, f"{s.delivery_id} received")
                return StepState("unknown", "record", ev,
                                 f"{s.delivery_id} was received at {dn.props.get('gate')}, a warehouse, not site")
            due = _d(dn.props.get("expected_date"))
            if due and due >= self.today:
                return StepState("not_started", "record", ev, f"{s.delivery_id} is due {fmt_day(due)}")
            return StepState("unknown", "record", ev, f"{s.delivery_id} was due {fmt_day(due)}; nothing shows it arrived"
                             if due else "no sighting")
        if s.name == "set":
            inst = [o for o, _ in obs if o.props.get("state") == "installed"]
            here = [o for o in inst if o.props.get("room_id") == self.set_room.get(s.tag)]
            if here:
                return StepState(DONE, "observation", list(here[0].evidence_ids[:2]), "seen installed in its room",
                                 here[0].recorded_at)
            if inst:
                return StepState("contradicted", "observation", list(inst[-1].evidence_ids[:2]),
                                 f"seen installed in {inst[-1].props.get('room_id')}", inst[-1].recorded_at)
            act = ctx.nodes.get(f"act:{s.activity_id}") if s.activity_id else None
            st = act.props.get("status") if act else None
            ev = list(act.evidence_ids[:1]) if act else []
            if st == "complete":
                return StepState(DONE, "record", ev, "complete in the schedule")
            if st == "in_progress":
                if s.end and self.today >= s.end:
                    return StepState("unknown", "schedule", ev, f"{s.activity_id} should be finished by "
                                     f"{fmt_day(s.end)}; no capture shows {s.tag} set")
                return StepState("in_progress", "schedule", ev, "in progress")
            if st == "not_started":
                return StepState("not_started", "schedule", ev, "not started")
            return StepState("unknown", "none", [], "not scheduled")
        return StepState("unknown", "none", [], "not observed in this data")

    @staticmethod
    def _fev(f) -> list[str]:
        return list(dict.fromkeys(e for c in (f.expected, f.observed, f.decision) if c for e in c.evidence_ids))[:3]

    # ------------------------------------------------------------ look-ahead
    def risks(self, days: int = config.LOOKAHEAD_DAYS) -> list[Risk]:
        lo, hi = self.today + timedelta(days=1), self.today + timedelta(days=days)
        out: list[Risk] = []
        for sid in self.order:
            s = self.steps[sid]
            if s.start is None or s.itp == "gate" or (s.end or s.start) < lo or s.start > hi:
                continue
            ss = self.state(sid)
            if ss.state == DONE:
                continue
            ahead = max(0, (s.start - self.today).days)
            if ss.state == "blocked":
                out.append(Risk(sid, s.start.isoformat(), ahead, sid, s.owner_role, ss.reason, ss.evidence_ids, [],
                                None, s.tag, ss.state))
            for p in self.preds.get(sid, []):
                ps = self.state(p)
                if ps.state == DONE:
                    continue
                P = self.steps[p]
                slack = None
                if ps.state in ("contradicted", "unknown", "blocked"):
                    why = ps.reason
                elif P.start is None and P.end is None:
                    why = ps.reason or "not proven"
                else:
                    if P.name == "delivered":
                        slack = (s.start - P.start).days
                        timing = P.start > s.start
                    else:
                        fin = P.end or P.start
                        slack = (s.start - fin).days
                        timing = fin >= s.start
                    if not timing or slack >= config.FIX_LEAD_DAYS.get(P.name, 1):
                        continue
                    when = fmt_day(P.end or P.start)
                    why = (f"{P.label} " + ("is due " if P.name == "delivered" else "finishes ") + when
                           + f", but {s.label} is {fmt_day(s.start)}.")
                r = Risk(sid, s.start.isoformat(), ahead, p, P.owner_role, why, ps.evidence_ids, [], slack,
                         s.tag or P.tag, ps.state)
                r.options = self.options_for(r)
                out.append(r)
        return out

    def options_for(self, r: Risk) -> list[TicketOption]:
        S, P = self.steps[r.step], self.steps[r.blocking]
        tag = S.tag or P.tag
        ops: list[tuple[str, str, str, str]] = []  # label, owner, cost driver, effect
        if r.step == r.blocking:
            return []
        if P.name in SITE_STEPS and S.name == "delivered":
            if TEMPLATES[S.template]["outdoor_storage_ok"]:
                lay = sorted(n.props.get("room_id") for n in self.ctx.by_type(NodeType.room)
                             if n.props.get("kind") == "laydown")
                if lay:
                    ops.append((f"Stage {tag} at {lay[0]} until the {P.name.replace('_', ' ')} is proven",
                                "receiving_clerk", "double handling", f"{tag} waits at {lay[0]}; set it once proven."))
            else:
                wh = sorted(n.props.get("room_id") for n in self.ctx.by_type(NodeType.room)
                            if n.props.get("kind") == "warehouse")
                ops.append((f"Keep {tag} in a dry, heated space (check the submittal's storage requirements): "
                            f"{wh[0] if wh else 'the warehouse'}", "receiving_clerk", "storage", "Hold it off site."))
            fin = (P.end or P.start)
            if S.delivery_id and fin:
                ops.append((f"Move {S.delivery_id} to on/after {fin.isoformat()}", "project_manager", "vendor rebooking",
                            "A delivery date change is drafted for the vendor; queued for Amber, nothing is sent."))
            rep = P.proof.report_type
            what = "cure" if P.name == "pad_cured" else "room"
            ops.append((f"Prove the {what} early with a {rep or 'photo of the room'}", P.owner_role, "testing",
                        f"If it passes, {S.label} goes ahead on {fmt_day(S.start)}."))
        elif P.name == "delivered":
            by = S.start - timedelta(days=1)
            ops.append((f"Transfer {tag} to site by {by.isoformat()}", "receiving_clerk", "transport",
                        f"{S.label} goes ahead on {fmt_day(S.start)}."))
            if S.activity_id:
                ops.append((f"Slip {S.activity_id} until {tag} is on site", "project_manager", "schedule",
                            "The crew is re-planned; successors move with it."))
        else:
            ops.append((f"Chase the {_who(P.owner_role)}: {P.label}", P.owner_role, "follow-up",
                        f"Proof of {P.label} releases {S.label}."))
            ops.append((f"Slip {S.activity_id or S.label}", "project_manager", "schedule",
                        "The crew is re-planned; successors move with it."))
        return [TicketOption(id="opt_" + short_hash(r.step, r.blocking, lab, n=10), label=lab, cost_driver=cd,
                             owner_role=ow, effect=ef) for lab, ow, cd, ef in ops]

    # ------------------------------------------------------------ sentences, frontier, gates
    def head(self, sid: str) -> str:
        s = self.steps[sid]
        bits = [b for b in (s.activity_id, fmt_day(s.start) if s.start else None, _who(s.owner_role)) if b]
        return f"{s.label} ({', '.join(bits)})"

    def blocking_chain(self, sid: str) -> tuple[str, list[str]]:
        """'X (activity, date, owner) ← Y (owner): why ← ...' walking upstream through what is not done."""
        parts, ev, seen, queue = [self.head(sid)], [], {sid}, [(sid, 0)]
        pos = {s: i for i, s in enumerate(self.order)}
        while queue:
            cur, depth = queue.pop(0)
            if depth >= 6:
                continue
            for p in sorted(self.preds.get(cur, []), key=lambda x: pos.get(x, 1 << 30)):
                if p in seen or p not in self.steps:
                    continue
                seen.add(p)
                ps = self.state(p)
                if ps.state == DONE:
                    continue
                parts.append(f"{self.steps[p].label} ({_who(self.steps[p].owner_role)})" + (f": {ps.reason}" if ps.reason else ""))
                ev += ps.evidence_ids
                queue.append((p, depth + 1))
        return " ← ".join(parts), list(dict.fromkeys(ev))

    def states(self) -> dict[str, str]:
        return {s: self.state(s).state for s in self.steps}

    def frontier(self, role: str | None = None, days: int = config.LOOKAHEAD_DAYS) -> list[Step]:
        hi = self.today + timedelta(days=days)
        ids = frontier_ids(self.order, self.preds, self.states(), self.cycles)
        out = [self.steps[i] for i in ids]
        return [s for s in out if s.itp != "gate" and s.start is not None and s.start <= hi
                and (role is None or s.owner_role == role)]

    def gate_status(self, sid: str) -> tuple[bool, list[str]]:
        s = self.steps[sid]
        reasons = []
        for f in self.findings:
            if f.subject and f.subject.id == s.eq_id and f.code not in (FindingCode.verified_match, FindingCode.located):
                cap = next(iter(self.svc._finding_caps(f.id)), None)
                txt = f.title
                if f.expected and f.observed:
                    for k, ev in f.expected.values.items():
                        ov = f.observed.values.get(k)
                        if ov is not None and ov != ev and isinstance(ev, (int, float)) and isinstance(ov, (int, float)):
                            u = UNIT.get(k, k)
                            txt = f"nameplate {ov:g} {u} vs {ev:g} {u}".replace("  ", " ")
                            break
                reasons.append(f"{f.code.value}: {txt}" + (f" ({cap})" if cap else ""))
        for p in self.preds.get(sid, []):
            ps = self.state(p)
            if ps.state != DONE:
                reasons.append(f"{self.steps[p].label} not proven ({ps.state.replace('_', ' ')})")
        return not reasons, reasons

    def downstream_dated(self, sid: str) -> Step | None:
        """The earliest dated step downstream of sid (BFS)."""
        seen, queue, best = {sid}, list(self.succ.get(sid, [])), None
        while queue:
            n = queue.pop(0)
            if n in seen:
                continue
            seen.add(n)
            s = self.steps[n]
            if s.start is not None:
                if best is None or s.start < best.start:
                    best = s
                continue
            queue += self.succ.get(n, [])
        return best


class DepsMixin:
    """Mixed into `Strata` before TicketMixin: the dependency source and hooks for the ticket engine."""

    def _deps(self, t: datetime, exclude_proofs: tuple[str, ...] = ()) -> Deps:
        cache = self.__dict__.setdefault("_deps_cache", {})
        c = self.store.conn
        key = (iso(t), exclude_proofs, self.store.get_meta("sim_now"),
               c.execute("SELECT COUNT(*) FROM changes").fetchone()[0],
               c.execute("SELECT COUNT(*) FROM step_proofs").fetchone()[0],
               c.execute("SELECT COUNT(*) FROM change_answers").fetchone()[0])
        if key not in cache:
            if len(cache) > 64:
                cache.clear()
            cache[key] = Deps(self, t, exclude_proofs)
        return cache[key]

    def _local(self, d: date, hm: str) -> datetime:
        h, m = hm.split(":")
        return datetime.combine(d, time(int(h), int(m)), self._tz()).astimezone(timezone.utc)

    # ------------------------------------------------------------ ticket source
    def _deps_source(self, t: datetime) -> list[Ticket]:
        out: list[Ticket] = []
        tz = self._tz()
        start = self.info.sim_start.astimezone(tz).date()
        last = self.store.get_meta("deps_lookahead_through")
        d = (date.fromisoformat(last) + timedelta(days=1)) if last else start
        done_through = None
        while self._local(d, config.SHIFT_END) <= t:  # the daily 18:00 look-ahead, as it would have run
            at = self._local(d, config.SHIFT_END)
            g = self._deps(at)
            for r in g.risks(config.LOOKAHEAD_DAYS):
                # the item's own blocking finding is the root cause and already has its ticket; a pending change
                # is answered through the approval flow
                if r.blocking == r.step or g.state(r.step).state == "blocked" \
                        or g.steps[r.blocking].name == "decision_pending":
                    continue
                out.append(self._risk_ticket(g, r, at))
            for cyc in g.cycles:
                out.append(self._cycle_ticket(cyc, at))
            done_through = d
            d += timedelta(days=1)
        if done_through is not None:
            self.store.set_meta("deps_lookahead_through", done_through.isoformat())
        g = self._deps(t)
        for s in g.steps.values():
            if s.start is None:
                continue
            if s.itp == "hold":
                at = self._local(s.start - timedelta(days=config.INSPECTION_LEAD_DAYS), config.WORK_START)
                if at <= t:
                    out.append(self._inspection_ticket(s, at))
            elif s.itp == "gate":
                at = self._local(s.start - timedelta(days=config.LOOKAHEAD_DAYS), config.SHIFT_END)
                if at <= t:
                    out.append(self._gate_ticket(g, s, at))
        return out

    def _subject(self, g: Deps, s: Step):
        return g.ctx.ref(s.eq_id) if s.eq_id else None

    def _risk_ticket(self, g: Deps, r: Risk, at: datetime) -> Ticket:
        S, P = g.steps[r.step], g.steps[r.blocking]
        doer = P.owner_role
        acc = "project_manager" if doer == "superintendent" else "superintendent"
        src = f"{r.step}<-{r.blocking}"
        sev = Severity.high if r.state in ("contradicted", "blocked") or (r.slack is not None and r.slack < 0) \
            else Severity.medium
        return Ticket(
            id=self._ticket_id("dependency", src), kind="prerequisite", source="dependency", source_id=src,
            title=f"{P.label} before {S.label} on {fmt_day(S.start)}", body=r.why,
            subject=self._subject(g, S if S.eq_id else P), room_id=P.proof.room_id,
            doer=Party(role=doer), accountable=acc, verifier_role=acc, proof=P.proof, step_id=P.id,
            need_by=self._local(S.start, config.WORK_START), need_by_basis=f"{S.label} on {fmt_day(S.start)}",
            blocks=[S.id], waiting_roles=[S.owner_role] if S.owner_role != doer else [], options=r.options,
            opened_at=at, updated_at=at, severity=sev, evidence_ids=list(r.evidence_ids),
            quiet=r.state == "unknown")

    def _inspection_ticket(self, s: Step, at: datetime) -> Ticket:
        lvl = s.cx or ""
        what = f"{lvl} inspection" if s.name == "inspected_L2" else f"{lvl} test".strip()
        return Ticket(
            id=self._ticket_id("dependency", s.id, "inspection"), kind="inspection", source="dependency",
            source_id=s.id, title=f"{what} for {s.tag} is a hold point {fmt_day(s.start)}; not booked",
            body=f"Book the {what} for {s.tag} before {fmt_day(s.start)}; work after it waits for the inspector.",
            subject=None, doer=Party(role="commissioning_agent"), accountable="superintendent",
            verifier_role="superintendent",
            proof=ProofSpec(kind="confirm", tag=s.tag, text=f"Booked for {fmt_day(s.start)}."),
            need_by=self._local(s.start, config.WORK_START), need_by_basis=f"hold point on {fmt_day(s.start)}",
            blocks=[s.id], opened_at=at, updated_at=at, severity=Severity.medium, quiet=True)

    def _gate_ticket(self, g: Deps, s: Step, at: datetime) -> Ticket:
        return Ticket(
            id=self._ticket_id("dependency", s.id, "gate"), kind="gate", source="dependency", source_id=s.id,
            title=f"{s.tag} {s.name.replace('_', ' ')}: sign-off gate {fmt_day(s.start)}",
            body="Strata advises; it never energizes. Only an authorized person's signature marks this done.",
            subject=self._subject(g, s), doer=Party(role="commissioning_agent"), accountable="superintendent",
            verifier_role="superintendent", proof=s.proof, step_id=s.id,
            need_by=self._local(s.start, config.WORK_START), need_by_basis=f"{s.label} on {fmt_day(s.start)}",
            opened_at=at, updated_at=at, severity=Severity.high, quiet=True)

    def _cycle_ticket(self, cyc: list[str], at: datetime) -> Ticket:
        return Ticket(
            id=self._ticket_id("dependency", "|".join(cyc), "cycle"), kind="fix", source="dependency",
            source_id="|".join(cyc), title="DEPENDENCY_CYCLE: " + " → ".join(cyc),
            body="These steps wait on each other; none can be released until the schedule is fixed.",
            doer=Party(role="project_engineer"), accountable="project_manager", verifier_role="project_manager",
            proof=ProofSpec(kind="record_change", text="Fix the predecessors in the schedule."), opened_at=at,
            updated_at=at, severity=Severity.high, blocks=list(cyc))

    # ------------------------------------------------------------ hooks for the ticket engine
    def _ticket_need_by(self, tk: Ticket, t: datetime):
        if tk.source == "dependency" or (tk.source == "conflict" and tk.need_by is not None):
            return tk.need_by, tk.need_by_basis
        if tk.source in ("finding", "conflict") and tk.subject and tk.subject.tag:
            g = self._deps(t)
            sid = f"st:{tk.subject.tag}:set"
            code = None
            if tk.source == "finding":
                f = self.store.get_finding(tk.source_id)
                code = f.code if f else None
            if sid in g.steps and (tk.source == "conflict" or code in SET_BLOCKERS):
                nxt = g.downstream_dated(sid)
                if nxt is not None:
                    return self._local(nxt.start, config.WORK_START), f"{nxt.label} on {fmt_day(nxt.start)}"
        return None, None

    def _ticket_overlay(self, tk: Ticket, ctx: dict, state: str, write: bool) -> dict:
        if tk.source != "dependency" or tk.kind != "prerequisite" or not tk.blocks or not tk.step_id:
            return {}
        t = ctx["t"]
        g = self._deps(t)
        if tk.step_id not in g.steps or tk.blocks[0] not in g.steps:
            return {}
        out: dict = {}
        P, S = g.state(tk.step_id), g.state(tk.blocks[0])
        linked = [f.id for f in g.findings if f.subject and tk.subject and f.subject.id == tk.subject.id
                  and f.code in SET_BLOCKERS and f.detected_at >= tk.opened_at]
        if linked:
            out["linked_findings"] = linked
        if state in ("draft", "assigned", "acknowledged", "in_progress"):
            if P.state == DONE and P.source != "proof":
                out.update(state="superseded", closed_at=P.at or t,
                           close_reason=f"{g.steps[tk.step_id].label} is done now ({P.reason}).")
                return out
            materialized = S.state == DONE and S.source == "observation"
            if materialized or linked:
                out["min_level"] = 2
                when = min([x for x in ([S.at] if materialized and S.at else [])
                            + [f.detected_at for f in g.findings if f.id in linked]], default=t)
                if write:
                    with self.store:
                        self._ticket_notify("project_manager", "ticket_escalated", tk, when, True,
                                            title=f"Escalated: {tk.title}")
        return out

    def _action_guard(self, tk: Ticket, action: str, by_role: str, t: datetime) -> str | None:
        if tk.kind == "gate":
            if action == "verify":
                return "A sign-off gate is authorized by a signature, not verified. Nothing changed."
            if action == "authorize":
                name = tk.step_id.rsplit(":", 1)[-1] if tk.step_id else ""
                who = config.AUTHORIZED_SIGNOFF.get(name, [])
                if by_role not in who:
                    return (f"Only the {', '.join(_who(w) for w in who) or 'authorized person'} can sign off this "
                            "gate. Strata records the signature; it never issues one. Nothing changed.")
                ready, reasons = self._deps(t).gate_status(tk.step_id)
                if not ready:
                    return "Not ready for sign-off: " + "; ".join(reasons) + ". Nothing changed."
        elif action == "authorize":
            return "Only a sign-off gate is authorized. Nothing changed."
        return None

    def _ticket_dependents(self, tk: Ticket, t: datetime) -> list[tuple[str, str]]:
        if not tk.step_id:
            return []
        before = {s.id for s in self._deps(t, exclude_proofs=(tk.step_id,)).frontier()}
        with self.store:
            self.store.conn.execute("INSERT OR IGNORE INTO step_proofs VALUES(?,?,?,?,?,?)",
                                    ("sp_" + short_hash(tk.step_id, tk.id, n=14), tk.step_id, tk.id,
                                     tk.verifier_role, iso(t), json.dumps({"ticket": tk.id})))
        g = self._deps(t)
        return [(s.owner_role, f"{g.head(s.id)}. Proof: {tk.proof.text}") for s in g.frontier() if s.id not in before]

    # ------------------------------------------------------------ public
    def record_step_proof(self, step_id: str, by_role: str, note: str | None = None, capture_id: str | None = None,
                          at: datetime | str | None = None) -> Envelope:
        t0 = self._start()
        t = min(self._t(at) or self.now, self.now)
        if step_id not in self._deps(t).steps:
            return self._error("record_step_proof", t0, f"No step {step_id}.", Status.no_match)
        if step_id.rsplit(":", 1)[-1] in GATE_STEPS:
            return self._error("record_step_proof", t0, "A gate is signed off through its ticket (authorize).")
        with self.store:
            self.store.conn.execute("INSERT OR IGNORE INTO step_proofs VALUES(?,?,?,?,?,?)",
                                    ("sp_" + short_hash(step_id, by_role, note or "", capture_id, n=14), step_id, None,
                                     by_role, iso(t), json.dumps({"note": note, "capture_id": capture_id})))
        return self._env("record_step_proof", t0, summary=f"Proof recorded for {step_id} by the {_who(by_role)}.",
                         status=Status.ok, needs_human=False, confidence=1.0)

    def dependencies(self, tag: str | None = None, activity_id: str | None = None,
                     lookahead_days: int = config.LOOKAHEAD_DAYS, as_of: datetime | str | None = None) -> Envelope:
        t0 = self._start()
        t = self._t(as_of) or self.now
        with self._lock:
            g = self._deps(t)
            risks = g.risks(lookahead_days)
        if tag:
            tag = tag.upper()
            if not any(s.tag == tag for s in g.steps.values()):
                return self._error("dependencies", t0, f"No item {tag} with steps.", Status.no_match)
        if activity_id:
            risks = [r for r in risks if g.steps[r.step].activity_id == activity_id
                     or g.steps[r.blocking].activity_id == activity_id]
        rows: list[dict] = []
        sentence = None
        if tag:
            mine = [s for s in g.order if g.steps[s].tag == tag]
            trisks = [r for r in risks if g.steps[r.step].tag == tag]
            first = trisks[0].step if trisks else next((s for s in mine if g.state(s).state != DONE), None)
            sentence, ev = g.blocking_chain(first) if first else (f"{tag}: every step is done.", [])
            rows.append({"kind": "chain", "tag": tag, "sentence": sentence, "risks": len(trisks), "evidence_ids": ev,
                         "legend": CX_LEGEND, "steps": [
                             {"id": s, "name": g.steps[s].name, "label": g.steps[s].label, "state": g.state(s).state,
                              "reason": g.state(s).reason, "start": g.steps[s].start.isoformat() if g.steps[s].start else None,
                              "end": g.steps[s].end.isoformat() if g.steps[s].end else None,
                              "owner": g.steps[s].owner_role, "cx": g.steps[s].cx, "itp": g.steps[s].itp,
                              "activity_id": g.steps[s].activity_id}
                             for s in mine]})
            risks = [r for r in risks if r.tag == tag or g.steps[r.step].tag == tag]
        rows += [r.row() for r in risks]
        rows += [{"kind": "cycle", "steps": c} for c in g.cycles]
        if not tag:
            rows += [{"kind": "frontier", "step": s.id, "label": g.head(s.id), "owner": s.owner_role}
                     for s in g.frontier(days=lookahead_days)]
        if sentence is None:
            sentence = (g.blocking_chain(risks[0].step)[0] if risks else
                        f"Nothing is blocked in the next {lookahead_days} days.")
        summary = sentence if tag else f"{len(risks)} risk(s) in the next {lookahead_days} days. {sentence}"
        return self._env("dependencies", t0, summary=summary, as_of=t, timeline=rows,
                         extra_evidence=[e for r in risks for e in r.evidence_ids], status=Status.ok,
                         needs_human=False, confidence=1.0)
