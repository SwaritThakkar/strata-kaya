"""Apply a spoken / written decision to the graph by bi-temporal supersession. Nothing is deleted.

Effects per action (on each resolved subject):
  move           to a room: invalidate the active SPECIFIED_AT edge(s) (valid_to + invalidated_by), add a
                 decision-layer SPECIFIED_AT and a SUPERSEDES edge decision -> old edge. A move to a yard /
                 laydown / warehouse is storage: a decision-layer STORED_AT, the spec is unchanged.
  keep_as_drawn  ("stays where it is on the drawing"): restore the planned SPECIFIED_AT if a decision moved it.
  cancel         (return / RMA / do not set): invalidate SCHEDULED_IN, add one with status=cancelled.
                 With override words ("scratch that") and a decided location, it retracts that decision.
  hold / approve / release: status on SCHEDULED_IN (on_hold / proceed / released).

Conflicts: each decision takes a *stance* per subject (a room, cancel, proceed, hold). When an earlier
decision from another recording took an incompatible stance, the later one supersedes it if it is an
explicit reversal (override words, or the same speaker role changing its mind); otherwise both stay and a
CONTRADICTS edge is recorded, which the CONFLICTING_DECISIONS rule reports for a human to settle.
"""

from __future__ import annotations

from datetime import datetime

from strata import config
from strata.diff.context import change_id
from strata.graph.store import GraphStore
from strata.ingest.planned import edge_id
from strata.schema import Edge, EdgeType, GraphDelta, Layer, Node, NodeType


def _active(store: GraphStore, t: datetime, src: str, etype: EdgeType) -> list[Edge]:
    return store.edges(as_of=t, src=src, type=etype)


def _is_staging(node: Node | None) -> bool:
    if node is None:
        return False
    if (node.props.get("kind") or "").lower() in config.STAGING_ROOM_KINDS:
        return True
    name = f"{node.props.get('room_id', '')} {node.props.get('name', '')}".lower()
    return any(w in name for w in config.STAGING_NAME_WORDS)


def stance(store: GraphStore, dec: Node, eq: str) -> tuple | None:
    p = dec.props
    a = p.get("action")
    if a == "move" and p.get("to_room"):
        room = store.get_node(f"room:{p['to_room']}")
        planned_here = bool(room and (store.edges(dst=room.id, type=EdgeType.specified_at, layer=Layer.planned) or any(
            (store.get_node(e.dst) or room).props.get("kind") == room.props.get("kind")
            for e in store.edges(src=eq, type=EdgeType.specified_at, layer=Layer.planned))))
        return None if _is_staging(room) and not planned_here else ("loc", p["to_room"])
    if a == "keep_as_drawn":
        planned = [e for e in store.edges(src=eq, type=EdgeType.specified_at, layer=Layer.planned)]
        return ("loc", planned[0].dst.split(":", 1)[1]) if planned else ("proceed",)
    if a == "cancel":
        return ("cancel",)
    if a in ("approve", "release"):
        return ("proceed",)
    if a == "hold":
        return ("hold",)
    return None


def incompatible(a: tuple | None, b: tuple | None) -> bool:
    if a is None or b is None:
        return False
    if a[0] == "loc" and b[0] == "loc":
        return a[1] != b[1]
    kinds = {a[0], b[0]}
    return "cancel" in kinds and bool(kinds & {"loc", "proceed"})


def _earlier_decisions(store: GraphStore, t: datetime, eq: str, dec: Node) -> list[Node]:
    out = []
    answers = store.change_answers(t)
    for e in store.edges(as_of=t, dst=eq, type=EdgeType.decided):
        n = store.get_node(e.src)
        if n is None or n.id == dec.id or n.type != NodeType.decision:
            continue
        if (answers.get(change_id(n.id, eq)) or {}).get("verdict") == "rejected":
            continue
        if n.props.get("capture_id") == dec.props.get("capture_id") and n.id > dec.id:
            continue
        out.append(n)
    return sorted(out, key=lambda n: (n.recorded_at, n.id))


def apply_decision(store: GraphStore, dec: Node, t: datetime, delta: GraphDelta) -> None:
    p = dec.props
    action = p.get("action")
    subjects = [s["entity_id"] for s in p.get("subjects", []) if s.get("outcome") in ("link", "tentative") and s.get("entity_id")]
    override = bool(p.get("override_words"))
    conf = float(p.get("confidence") or 0.5)
    evs = dec.evidence_ids
    superseded, new_edges, conflicts, notes = [], [], [], list(p.get("notes", []))

    def add(e: Edge):
        if store.add_edge(e, sim_time=t):
            delta.edges_added.append(e)
        new_edges.append(e.id)

    def supersede(old: Edge):
        if store.invalidate_edge(old.id, t, dec.id, t):
            delta.edges_invalidated.append(old.id)
        se = Edge(id=edge_id(EdgeType.supersedes, dec.id, old.id), type=EdgeType.supersedes, src=dec.id, dst=old.id,
                  layer=Layer.decision, confidence=conf, valid_from=t, recorded_at=t, evidence_ids=evs,
                  props={"old_type": old.type.value, "old_dst": old.dst, "old_layer": old.layer.value})
        if store.add_edge(se, sim_time=t):
            delta.edges_added.append(se)
        superseded.append(old.id)

    def decision_edge(etype: EdgeType, eq: str, dst: str, **props) -> Edge:
        return Edge(id=edge_id(etype, eq, dst, dec.id), type=etype, src=eq, dst=dst, layer=Layer.decision,
                    confidence=conf, valid_from=t, recorded_at=t, evidence_ids=evs,
                    props={"decision_id": dec.id, "capture_id": p.get("capture_id"), **props})

    for eq in subjects:
        # ------------------------------------------------ conflict / reversal against earlier decisions
        mine = stance(store, dec, eq)
        reversal_of: set[str] = set()
        disputed = False
        for other in _earlier_decisions(store, t, eq, dec):
            theirs = stance(store, other, eq)
            if not incompatible(mine, theirs):
                continue
            same_role = bool(p.get("speaker_role")) and p.get("speaker_role") == other.props.get("speaker_role")
            same_capture = other.props.get("capture_id") == p.get("capture_id")
            if override or same_role or same_capture:
                reversal_of.add(other.id)
                notes.append(f"reverses {other.id} on {eq}")
            else:
                ce = Edge(id=edge_id(EdgeType.contradicts, dec.id, other.id), type=EdgeType.contradicts, src=dec.id,
                          dst=other.id, layer=Layer.decision, confidence=conf, valid_from=t, recorded_at=t,
                          evidence_ids=evs, props={"subject": eq, "earlier_stance": list(theirs), "stance": list(mine)})
                if store.add_edge(ce, sim_time=t):
                    delta.edges_added.append(ce)
                conflicts.append(other.id)
                disputed = True

        # ------------------------------------------------ effects
        target = None
        if action == "move" and p.get("to_room"):
            target = f"room:{p['to_room']}"
        elif action == "keep_as_drawn" or (action == "cancel" and override):
            planned = store.edges(src=eq, type=EdgeType.specified_at, layer=Layer.planned)
            moved = [e for e in _active(store, t, eq, EdgeType.specified_at) if e.layer == Layer.decision]
            if planned and moved:
                target = planned[0].dst
            elif action == "keep_as_drawn":
                notes.append(f"{eq} already as drawn; decision confirms it")
        if target:
            tnode = store.get_node(target)
            if tnode is None:
                continue
            planned_rooms = [store.get_node(e.dst) for e in store.edges(src=eq, type=EdgeType.specified_at, layer=Layer.planned)]
            install_place = bool(store.edges(dst=tnode.id, type=EdgeType.specified_at, layer=Layer.planned)) or any(
                r is not None and r.props.get("kind") == tnode.props.get("kind") for r in planned_rooms)
            if _is_staging(tnode) and not install_place and action == "move":
                add(decision_edge(EdgeType.stored_at, eq, target, action="store"))
                notes.append(f"{eq} to be stored at {p['to_room']} (temporary, spec unchanged)")
                continue
            current = _active(store, t, eq, EdgeType.specified_at)
            if len(reversal_of) >= 2:
                for edge in store.edges(as_of=t, type=EdgeType.contradicts):
                    if edge.props.get("subject") == eq and {edge.src, edge.dst} <= reversal_of:
                        if store.invalidate_edge(edge.id, t, dec.id, t):
                            delta.edges_invalidated.append(edge.id)
            if current and all(e.dst == target for e in current):
                notes.append(f"{eq} already specified at {target.split(':', 1)[1]}; decision confirms it")
                continue
            if not disputed:
                for old in current:
                    supersede(old)
            add(decision_edge(EdgeType.specified_at, eq, target, action=action))
            continue
        if action in ("hold", "cancel", "approve", "release"):
            status = {"hold": "on_hold", "cancel": "cancelled", "approve": "proceed", "release": "released"}[action]
            current = _active(store, t, eq, EdgeType.scheduled_in)
            if action in ("approve", "release") and not any(e.layer == Layer.decision for e in current):
                continue  # proceeding as planned changes nothing in the records
            for old in current:
                supersede(old)
                add(decision_edge(EdgeType.scheduled_in, eq, old.dst, status=status, action=action))
    store.update_node_props(dec.id, {"superseded_edges": superseded, "new_edges": new_edges,
                                     "conflicts_with": sorted(set(conflicts)), "notes": notes})
