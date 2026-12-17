"""Read-only view of the graph as of t, with the helpers the diff rules share."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from functools import cached_property

from strata import config
from strata.graph.store import GraphStore
from strata.graph.util import short_hash, to_utc
from strata.schema import (
    Candidate, Claim, DraftAction, Edge, EdgeType, EntityRef, Finding, FindingCode, Layer, Node, NodeType, Severity,
)

APPROVED = {"approved", "approved_as_noted"}


def change_id(decision_id: str, eq: str) -> str:
    """Stable id of the change one decision makes to one item (the unit a manager approves or rejects)."""
    return "chg_" + short_hash(decision_id, eq, n=12)


@dataclass
class Emitted:
    finding: Finding
    capture_ids: list[str]
    actions: list[DraftAction] = field(default_factory=list)


class DiffContext:
    def __init__(self, store: GraphStore, t: datetime, tz: str = "UTC"):
        self.store = store
        self.t = t
        self.tz = tz

    # ------------------------------------------------------------ cached views
    @cached_property
    def nodes(self) -> dict[str, Node]:
        return {n.id: n for n in self.store.nodes(as_of=self.t)}

    @cached_property
    def edges(self) -> list[Edge]:
        return self.store.edges(as_of=self.t)

    def by_type(self, t: NodeType) -> list[Node]:
        return [n for n in self.nodes.values() if n.type == t]

    @cached_property
    def out_edges(self) -> dict[str, list[Edge]]:
        d: dict[str, list[Edge]] = {}
        for e in self.edges:
            d.setdefault(e.src, []).append(e)
        return d

    @cached_property
    def in_edges(self) -> dict[str, list[Edge]]:
        d: dict[str, list[Edge]] = {}
        for e in self.edges:
            d.setdefault(e.dst, []).append(e)
        return d

    def out(self, nid: str, et: EdgeType) -> list[Edge]:
        return [e for e in self.out_edges.get(nid, []) if e.type == et]

    def inn(self, nid: str, et: EdgeType) -> list[Edge]:
        return [e for e in self.in_edges.get(nid, []) if e.type == et]

    # ------------------------------------------------------------ manager answers to changes (workflow)
    @cached_property
    def answers(self) -> dict[str, dict]:
        """change_id -> the manager's answer (approved / rejected) valid at t. Empty unless someone answered."""
        return self.store.change_answers(self.t)

    def verdict_of(self, decision_id: str | None, eq: str) -> str | None:
        if not self.answers or not decision_id:
            return None
        return (self.answers.get(change_id(decision_id, eq)) or {}).get("verdict")

    def _drop_rejected(self, eq: str, es: list[Edge], etype: EdgeType) -> list[Edge]:
        """Without a rejected decision's edges; back to the planned edge when nothing else is left."""
        if not self.answers:
            return es
        kept = [e for e in es if not (e.layer == Layer.decision and self.verdict_of(e.props.get("decision_id"), eq) == "rejected")]
        if kept or not es:
            return kept
        return [e for e in self.store.edges(src=eq, type=etype, layer=Layer.planned) if e.recorded_at <= self.t][:1]

    # ------------------------------------------------------------ equipment facts
    def planned_spec(self, eq: str) -> Edge | None:
        """What the planned records say, regardless of any decision (planned layer never changes)."""
        es = [e for e in self.store.edges(src=eq, type=EdgeType.specified_at, layer=Layer.planned) if e.recorded_at <= self.t]
        return es[0] if es else None

    @cached_property
    def location_conflicts(self) -> dict[str, list[Edge]]:
        conflicts: dict[str, list[Edge]] = {}
        for edge in self.edges:
            if edge.type != EdgeType.contradicts:
                continue
            subject = edge.props.get("subject")
            if not subject or not any(
                stance and stance[0] == "loc"
                for stance in (edge.props.get("stance"), edge.props.get("earlier_stance"))
            ):
                continue
            if any(self.verdict_of(decision, subject) == "rejected" for decision in (edge.src, edge.dst)):
                continue
            conflicts.setdefault(subject, []).append(edge)
        return conflicts

    def effective_spec(self, eq: str) -> list[Edge]:
        if eq in self.location_conflicts:
            return []
        edges = self._drop_rejected(eq, self.out(eq, EdgeType.specified_at), EdgeType.specified_at)
        decided = [edge for edge in edges if edge.layer == Layer.decision]
        if not decided and self.answers:
            # Older databases may already have invalidated the winning location during the conflict.
            decided = [edge for edge in self.store.edges(src=eq, type=EdgeType.specified_at, layer=Layer.decision)
                       if edge.recorded_at <= self.t and self.verdict_of(edge.props.get("decision_id"), eq) == "approved"
                       and self.verdict_of(edge.invalidated_by, eq) == "rejected"]
        return decided or edges

    def latest_submittal(self, eq: str, at: datetime | None = None) -> Node | None:
        at = at or self.t
        es = self.store.edges(as_of=at, src=eq, type=EdgeType.approved_by)
        nodes = [self.store.get_node(e.dst) for e in es]
        nodes = [n for n in nodes if n]
        if not nodes:
            return None
        return max(nodes, key=lambda n: (n.valid_from or n.recorded_at, n.props.get("rev") or ""))

    def activity(self, eq: str) -> tuple[Node | None, Edge | None]:
        es = self._drop_rejected(eq, self.out(eq, EdgeType.scheduled_in), EdgeType.scheduled_in)
        if not es:
            return None, None
        e = sorted(es, key=lambda x: x.layer != Layer.decision)[0]
        return self.nodes.get(e.dst) or self.store.get_node(e.dst), e

    def po_line(self, eq: str) -> Node | None:
        es = self.out(eq, EdgeType.ordered_on)
        return self.nodes.get(es[0].dst) if es else None

    def observations_of(self, eq: str) -> list[tuple[Node, Edge]]:
        """(observation, depicts edge) oldest first."""
        out = []
        for e in self.inn(eq, EdgeType.depicts):
            o = self.nodes.get(e.src)
            if o is not None:
                out.append((o, e))
        return sorted(out, key=lambda x: (x[0].recorded_at, x[0].id))

    def room(self, rid: str | None) -> Node | None:
        if not rid:
            return None
        return self.nodes.get(rid if rid.startswith("room:") else f"room:{rid}")

    def date(self, s: str | None) -> datetime | None:
        try:
            return to_utc(s, self.tz) if s else None
        except (ValueError, OverflowError):
            return None

    # ------------------------------------------------------------ builders
    def ref(self, nid: str | None) -> EntityRef | None:
        if not nid:
            return None
        n = self.nodes.get(nid) or self.store.get_node(nid)
        if n is None:
            return None
        return EntityRef(id=n.id, type=n.type, label=n.label, tag=n.props.get("tag") if n.type == NodeType.equipment else None)

    def room_label(self, rid: str | None) -> str:
        r = self.room(rid)
        if not r:
            return rid or "unknown location"
        rid_s = r.props.get("room_id")
        return f"{rid_s} ({r.label})" if r.label and r.label != rid_s else rid_s

    def finding(self, code: FindingCode, key: tuple, *, severity: Severity, title: str, explanation: str,
                subject: str | None = None, location: str | None = None, expected: Claim | None = None,
                observed: Claim | None = None, decision: Claim | None = None, confidence: float,
                candidates: list[Candidate] | None = None, node_ids: list[str] | None = None,
                edge_ids: list[str] | None = None, human_question: str | None = None, force_human: bool = False,
                actions: list[tuple[str, str, str, str]] | None = None, capture_ids: list[str] | None = None) -> Emitted:
        fid = "fd_" + short_hash(code.value, subject or "", *key, n=16)
        loc_id = None
        if location:
            loc_id = location if location.startswith("room:") else f"room:{location}"
        confidence = round(max(0.0, min(1.0, confidence)), 3)
        needs = force_human or confidence < config.NEEDS_HUMAN_BELOW
        acts = []
        for kind, a_title, role, body in actions or []:
            acts.append(DraftAction(id="da_" + short_hash(fid, kind, a_title, n=12), kind=kind, title=a_title,
                                    to_role=role, body=body))
        nids = [n for n in dict.fromkeys([x for x in (node_ids or []) + [subject, loc_id] if x])
                if n in self.nodes or self.store.has_node(n)]
        eids = [e for e in dict.fromkeys(edge_ids or []) if self.store.get_edge(e)]
        f = Finding(
            id=fid, code=code, severity=severity, title=title, explanation=explanation, subject=self.ref(subject),
            location=self.ref(loc_id), expected=expected, observed=observed, decision=decision, confidence=confidence,
            needs_human=needs, human_question=(human_question if needs else None) or (
                None if not needs else f"Please confirm: {title}?"),
            candidates=candidates or [], action_ids=[a.id for a in acts], node_ids=nids, edge_ids=eids,
            detected_at=self.t,
        )
        return Emitted(f, sorted(set(capture_ids or [])), acts)


def claim(summary: str, values: dict | None = None, evidence_ids: list[str] | None = None) -> Claim:
    return Claim(summary=summary, values={k: v for k, v in (values or {}).items() if v is not None},
                 evidence_ids=[e for e in dict.fromkeys(evidence_ids or []) if e])
