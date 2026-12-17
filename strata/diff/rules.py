"""Diff rules: one pure function per FindingCode, each over the graph as of t (a DiffContext).

A rule never writes to the graph. It returns `Emitted` findings with stable ids. The key of a finding
is the *fact* it reports (subject + verdict + place / decision / PO line), never the latest capture, so
seeing the same thing again in a later capture re-confirms the same finding instead of adding a new one,
and replaying is idempotent. Location / state verdicts use the first sighting of the current run of
sightings in the same room (the capture that first proved it).

Sources: `item` (an image or video frame showed it), `slip_line` (a delivery document listed it),
`mention` (someone said it). Only images count as sightings for location and install-state rules;
voice mentions feed where_is history and identity questions only.
"""

from __future__ import annotations

import re
from collections import defaultdict

from strata import config
from strata.diff.context import APPROVED, DiffContext, Emitted, claim
from strata.extract.slipparse import parse_receipt_note
from strata.resolve.entity import _mfr_match, models_compatible, numnorm
from strata.resolve.text import alnum, canon_attrs, collapse_spelled, spoken_to_digits
from strata.schema import Candidate, EdgeType, FindingCode, Layer, Node, NodeType, Severity

F = FindingCode
SIGHTING_SOURCES = ("item",)


# ================================================================== shared helpers

def _obs_ev(o: Node) -> list[str]:
    return list(o.evidence_ids)


def _loc_ev(ctx: DiffContext, o: Node) -> list[str]:
    cap = ctx.nodes.get(f"cap:{o.props.get('capture_id')}")
    return list((cap.props.get("location_evidence") or []) if cap else []) or (cap.evidence_ids if cap else [])


def _eq_label(ctx: DiffContext, eq: str) -> str:
    n = ctx.nodes.get(eq)
    return n.props.get("tag") or n.label if n else eq


def is_staging(node: Node | None) -> bool:
    """Yards, laydown, warehouse, gate, and rooms named as docks / receiving / storage: transit space."""
    if node is None:
        return False
    if (node.props.get("kind") or "").lower() in config.STAGING_ROOM_KINDS:
        return True
    name = f"{node.props.get('room_id', '')} {node.props.get('name', '')}".lower()
    return any(w in name for w in config.STAGING_NAME_WORDS)


def _spec_claim(ctx: DiffContext, eq: str, edge) -> tuple[str | None, object]:
    rid = edge.dst.split(":", 1)[1] if edge else None
    approved = bool(edge) and edge.layer == Layer.decision and \
        ctx.verdict_of(edge.props.get("decision_id"), eq) == "approved"
    return rid, claim(
        f"Specified in {ctx.room_label(rid)}" + (" (planned records)" if edge and edge.layer == Layer.planned else
                                                 " (per an approved change)" if approved else " (per a site decision)"),
        {"room": rid}, edge.evidence_ids if edge else [])


def _sightings(ctx: DiffContext) -> dict[str, list[tuple[Node, object]]]:
    """eq -> [(observation, depicts edge)] for image sightings with a room, oldest first."""
    out: dict[str, list] = defaultdict(list)
    for o in ctx.by_type(NodeType.observation):
        if o.props.get("source") not in SIGHTING_SOURCES or not o.props.get("room_id"):
            continue
        for e in ctx.out(o.id, EdgeType.depicts):
            out[e.dst].append((o, e))
    for v in out.values():
        v.sort(key=lambda x: (x[0].recorded_at, x[0].id))
    return out


def _current_run(ctx: DiffContext) -> dict[str, tuple[Node, object, Node]]:
    """eq -> (first sighting of the current run in the latest room, its depicts edge, latest sighting)."""
    out = {}
    for eq, seq in _sightings(ctx).items():
        room = seq[-1][0].props["room_id"]
        i = len(seq) - 1
        while i > 0 and seq[i - 1][0].props["room_id"] == room:
            i -= 1
        out[eq] = (seq[i][0], seq[i][1], seq[-1][0])
    return out


def _link_note(o: Node) -> str:
    return "" if o.props.get("outcome") == "link" else " (identity is tentative)"


def _tentative(o: Node) -> bool:
    return o.props.get("outcome") == "tentative"


def _verdict(ctx: DiffContext, eq: str, o: Node):
    """match | decision_match | staging | wrong | unknown for a sighting, against the spec as of t."""
    room = ctx.room(o.props["room_id"])
    if room is None:
        return "unknown", None
    eff = ctx.effective_spec(eq)
    hit = [e for e in eff if e.dst == room.id]
    if hit:
        planned = ctx.planned_spec(eq)
        if hit[0].layer == Layer.decision and (planned is None or planned.dst != room.id):
            if ctx.verdict_of(hit[0].props.get("decision_id"), eq) == "approved":
                return "match", hit[0]  # a manager approved the change: it is the record now
            return "decision_match", hit[0]
        return "match", hit[0]
    if is_staging(room):
        return "staging", None
    return "wrong", (eff[0] if eff else None)


def _set_in_place(o: Node, verdict: str) -> bool:
    """Installed, or set down in the room it is specified for (not merely passing through)."""
    st = o.props.get("state")
    return st == "installed" or (st == "staged" and verdict in ("match", "decision_match"))


def _approval_problem(ctx: DiffContext, eq: str, o: Node, verdict: str):
    if not _set_in_place(o, verdict):
        return None
    sub = ctx.latest_submittal(eq, at=o.recorded_at)
    if sub is not None and sub.props.get("status") in APPROVED:
        return None
    return sub or "missing"


def _blocking_predecessors(ctx: DiffContext, eq: str, o: Node):
    act, _ = ctx.activity(eq)
    if act is None:
        return None, []
    at = o.recorded_at
    blocking = []
    # an approved change moved the item: work tied to the room it left no longer holds it up
    eff = ctx.effective_spec(eq) if ctx.answers else []
    moved_to = eff[0].dst.split(":", 1)[1] if eff and eff[0].layer == Layer.decision and \
        ctx.verdict_of(eff[0].props.get("decision_id"), eq) == "approved" else None
    for pe in ctx.inn(act.id, EdgeType.precedes):
        pred = ctx.nodes.get(pe.src)
        if pred is None or pred.props.get("status") == "complete":
            continue
        if moved_to and pred.props.get("room_id") and pred.props["room_id"] != moved_to:
            continue
        fin = ctx.date(pred.props.get("finish"))
        if fin is None or fin.date() >= at.date():
            blocking.append((pred, pe))
    return act, blocking


def _planned_values(ctx: DiffContext, eq: str) -> tuple[dict, list[str]]:
    n = ctx.nodes[eq]
    vals = {"manufacturer": n.props.get("manufacturer"), "model": n.props.get("model")}
    attrs = canon_attrs(n.props.get("attributes") or {})
    evs = list(n.evidence_ids[:1])
    sub = ctx.latest_submittal(eq)
    if sub is not None:
        for k, v in canon_attrs(sub.props.get("attributes") or {}).items():
            attrs.setdefault(k, v)
        evs += sub.evidence_ids
    return {**attrs, **{k: v for k, v in vals.items() if v}}, evs


def _brand_ok(observed_mfr: str, planned: dict) -> bool:
    """Observed maker matches the planned manufacturer, or is a brand named in the planned model."""
    pm, pmodel = planned.get("manufacturer") or "", planned.get("model") or ""
    if _mfr_match(observed_mfr, pm):
        return True
    words = [w for w in re.findall(r"[a-z]{3,}", observed_mfr.lower())]
    return any(re.search(rf"\b{w}\b", pmodel.lower()) for w in words)


def _spec_diffs(ctx: DiffContext, eq: str, o: Node) -> tuple[dict, list, list[str]]:
    p = o.props
    planned, pev = _planned_values(ctx, eq)
    diffs, fev = {}, []
    for k, v in (p.get("attributes") or {}).items():
        pv = planned.get(k)
        if isinstance(pv, (int, float)) and not isinstance(pv, bool) and \
                abs(pv - v) > config.ATTR_REL_TOLERANCE * max(abs(pv), abs(v), 1e-9):
            diffs[k] = (pv, v)
            fev.append((p.get("attr_ev") or {}).get(k))
    if p.get("model") and planned.get("model") and not models_compatible(p["model"], planned["model"]):
        diffs["model"] = (planned["model"], p["model"])
        fev.append((p.get("field_ev") or {}).get("model"))
    if p.get("manufacturer") and planned.get("manufacturer") and not _brand_ok(p["manufacturer"], planned):
        diffs["manufacturer"] = (planned["manufacturer"], p["manufacturer"])
        fev.append((p.get("field_ev") or {}).get("manufacturer"))
    return diffs, fev, pev


def _norm_mention(text: str) -> str:
    return alnum(collapse_spelled(spoken_to_digits(text or ""))) or (text or "").strip().lower()


def _tag_like(text: str) -> bool:
    from strata.extract.textparse import TAG_STRICT_RE
    return bool(TAG_STRICT_RE.search(collapse_spelled(spoken_to_digits(text or "")).upper()))


# ================================================================== VERIFIED_MATCH

def verified_match(ctx: DiffContext) -> list[Emitted]:
    out = []
    for eq, (o, dep, last) in _current_run(ctx).items():
        if eq not in ctx.nodes:
            continue
        v, spec = _verdict(ctx, eq, o)
        if v != "match":
            continue
        # everything must agree: spec, approval, area readiness
        if _spec_diffs(ctx, eq, o)[0] or _approval_problem(ctx, eq, o, v) or _blocking_predecessors(ctx, eq, o)[1]:
            continue
        tag, rid = _eq_label(ctx, eq), o.props["room_id"]
        conf = min(dep.confidence, o.props.get("loc_conf") or 0)
        out.append(ctx.finding(
            F.verified_match, (rid, spec.id), severity=Severity.info, subject=eq, location=rid,
            title=f"{tag} verified in {rid}",
            explanation=(f"{tag} was seen in {ctx.room_label(rid)}{_link_note(o)}, where it is specified; ratings, "
                         f"submittal approval and schedule readiness agree."),
            expected=_spec_claim(ctx, eq, spec)[1],
            observed=claim(f"Seen in {ctx.room_label(rid)}", {"room": rid, "state": o.props.get("state")},
                           _obs_ev(o) + _loc_ev(ctx, o)),
            confidence=conf, node_ids=[o.id, f"cap:{o.props['capture_id']}"], edge_ids=[dep.id, spec.id],
            human_question=f"Is the unit seen in {rid} really {tag}? Location/identity confidence is {conf:.2f}.",
            force_human=_tentative(o), capture_ids=[o.props["capture_id"]]))
    return out


# ================================================================== WRONG_LOCATION

def wrong_location(ctx: DiffContext) -> list[Emitted]:
    out = []
    for eq, (o, dep, last) in _current_run(ctx).items():
        v, spec = _verdict(ctx, eq, o)
        if v != "wrong" or spec is None:
            continue
        if _rejected_move(ctx, eq, o.props["room_id"]):
            continue  # DONE_AGAINST_REJECTED_CHANGE reports it
        tag, rid = _eq_label(ctx, eq), o.props["room_id"]
        exp_room, exp_claim = _spec_claim(ctx, eq, spec)
        dec_claim, dec_nodes = None, []
        if spec.layer == Layer.decision and spec.props.get("decision_id"):
            dn = ctx.nodes.get(spec.props["decision_id"])
            if dn:
                dec_claim = claim(f"Decided: \"{dn.props.get('quote')}\"", {"to_room": dn.props.get("to_room"),
                                  "role": dn.props.get("speaker_role")}, dn.evidence_ids)
                dec_nodes.append(dn.id)
        installed = o.props.get("state") in ("installed", "staged")
        conf = min(dep.confidence, o.props.get("loc_conf") or 0)
        out.append(ctx.finding(
            F.wrong_location, (rid, spec.id), severity=Severity.critical if installed else Severity.high, subject=eq,
            location=rid, title=f"{tag} is in {rid} but belongs in {exp_room}",
            explanation=(f"{tag}{_link_note(o)} was seen {o.props.get('state', 'unknown')} in {ctx.room_label(rid)}, "
                         f"but it is specified for {ctx.room_label(exp_room)}"
                         + (" by a site decision" if dec_claim else " and no decision on record moves it") + "."),
            expected=exp_claim, decision=dec_claim,
            observed=claim(f"Seen in {ctx.room_label(rid)} ({o.props.get('state')})", {"room": rid, "state": o.props.get("state")},
                           _obs_ev(o) + _loc_ev(ctx, o)),
            confidence=conf, node_ids=[o.id, f"cap:{o.props['capture_id']}", spec.dst] + dec_nodes,
            edge_ids=[dep.id, spec.id],
            human_question=f"Is {tag} really in {rid}? Location confidence is {o.props.get('loc_conf', 0):.2f}"
                           + (" and the identity is tentative." if _tentative(o) else "."),
            force_human=_tentative(o),
            actions=[("hold_install", f"Hold install of {tag} in {rid}", "superintendent",
                      f"{tag} is specified for {exp_room}. Do not set or connect it in {rid} until this is confirmed."),
                     ("verify_on_site", f"Confirm location of {tag}", "superintendent",
                      f"Confirm whether the unit in {rid} is {tag} and where it should go.")],
            capture_ids=[o.props["capture_id"]]))
    return out


# ================================================================== DECISION_NOT_IN_SYSTEM

def decision_not_in_system(ctx: DiffContext) -> list[Emitted]:
    """A decision moved equipment, the site shows it done, and the planned records still say otherwise."""
    out = []
    sightings = _sightings(ctx)
    for dn in ctx.by_type(NodeType.decision):
        p = dn.props
        for eid in p.get("new_edges") or []:
            e = next((x for x in ctx.out_edges.get(eid.split(":")[0], []) if x.id == eid), None) or \
                next((x for x in ctx.edges if x.id == eid), None)
            if e is None or e.type != EdgeType.specified_at:
                continue  # superseded since, or not a location change
            eq, tag = e.src, _eq_label(ctx, e.src)
            if eq in ctx.location_conflicts:
                continue
            if ctx.verdict_of(dn.id, eq):
                continue  # a manager answered it: approved = records updated; rejected = its own rule
            planned = ctx.planned_spec(eq)
            if planned is None or planned.dst == e.dst:
                continue  # restores / matches the records: nothing stale
            new_room = e.dst.split(":", 1)[1]
            seen = [(o, d) for o, d in sightings.get(eq, []) if o.props["room_id"] == new_room and o.recorded_at >= dn.recorded_at]
            if not seen:
                continue  # decided but not done on site yet: what_was_decided reports it, no finding
            o, d = seen[0]
            subj = next((s for s in p.get("subjects", []) if s.get("entity_id") == eq), {})
            conf = min(float(p.get("confidence") or 0), subj.get("confidence") or 0, d.confidence)
            old_room, exp = _spec_claim(ctx, eq, planned)
            eqn = ctx.nodes.get(eq)
            exp.evidence_ids = list(dict.fromkeys(exp.evidence_ids + (eqn.evidence_ids if eqn else [])))
            act, _ = ctx.activity(eq)
            if act is not None:
                exp.evidence_ids += act.evidence_ids
                exp.values["schedule_activity"] = act.props.get("activity_id")
            exp.summary = (f"Drawing / equipment list still place {tag} in {ctx.room_label(old_room)}"
                           + (f"; schedule activity {act.props.get('activity_id')} is still in {act.props.get('room_id')}"
                              if act is not None and act.props.get("room_id") else ""))
            dec_claim = claim(f"{(p.get('speaker_role') or 'site team').replace('_', ' ')} decided: \"{p.get('quote')}\"",
                              {"action": p.get("action"), "to_room": p.get("to_room"), "role": p.get("speaker_role"),
                               "t_start": p.get("t_start")}, dn.evidence_ids)
            obs_claim = claim(f"{tag} seen in {ctx.room_label(new_room)} ({o.props.get('state')})",
                              {"room": new_room, "state": o.props.get("state")}, _obs_ev(o) + _loc_ev(ctx, o))
            out.append(ctx.finding(
                F.decision_not_in_system, (dn.id, eid), severity=Severity.high, subject=eq, location=new_room,
                title=f"{tag} moved to {new_room} by decision; records still say {old_room}",
                explanation=(f"A site decision moved {tag} from {ctx.room_label(old_room)} to {ctx.room_label(new_room)}, "
                             f"and {tag} is now on site there. The drawing, submittal and schedule were never updated, "
                             "so they are stale. This is not a wrong-location error; it needs an RFI / change order."),
                expected=exp, observed=obs_claim, decision=dec_claim, confidence=conf,
                node_ids=[dn.id, f"cap:{p.get('capture_id')}", o.id, planned.dst],
                edge_ids=[eid, d.id, planned.id] + [x.id for x in ctx.out(dn.id, EdgeType.supersedes)],
                human_question=f"Confirm the decision \"{p.get('quote')}\" applies to {tag} and moves it to {new_room}.",
                force_human=subj.get("outcome") == "tentative" or _tentative(o),
                actions=[("rfi", f"RFI: relocate {tag} from {old_room} to {new_room}", "project_engineer",
                          f"On site it was decided: \"{p.get('quote')}\". Please confirm and reissue the drawing "
                          f"for {tag} at {new_room} (currently {old_room})."),
                         ("change_order_request", f"Change order for relocating {tag}", "project_engineer",
                          f"Price and approve relocation of {tag} to {new_room} (routing, pads, power/piping)."),
                         ("update_record", f"Update schedule / equipment list for {tag}", "project_engineer",
                          f"Update the equipment list and schedule activity for {tag} to {new_room}.")],
                capture_ids=[o.props["capture_id"]]))  # the sighting proves it; the decision is in node_ids
    return out


# ================================================================== CONFLICTING_DECISIONS

def conflicting_decisions(ctx: DiffContext) -> list[Emitted]:
    out = []
    for e in ctx.edges:
        if e.type != EdgeType.contradicts:
            continue
        later, earlier = ctx.nodes.get(e.src), ctx.nodes.get(e.dst)
        if not later or not earlier:
            continue
        eq = e.props.get("subject")
        tag = _eq_label(ctx, eq) if eq else "the item"
        a, b = earlier.props, later.props

        def desc(p):
            return (f"\"{p.get('quote')}\" ({(p.get('speaker_role') or 'role not stated').replace('_', ' ')}, "
                    f"{p.get('capture_id')})")
        out.append(ctx.finding(
            F.conflicting_decisions, tuple(sorted([earlier.id, later.id])), severity=Severity.high, subject=eq,
            title=f"Conflicting decisions about {tag}",
            explanation=(f"Two decisions disagree about {tag}: first {desc(a)} then {desc(b)}. The later one does not "
                         f"say it replaces the earlier one. Both stay on record until a person settles it."),
            expected=claim(f"Earlier: {a.get('action')} {a.get('to_room') or ''}".strip(),
                           {"to_room": a.get("to_room"), "role": a.get("speaker_role")}, earlier.evidence_ids),
            decision=claim(f"Later: {b.get('action')} {b.get('to_room') or ''}".strip(),
                           {"to_room": b.get("to_room"), "role": b.get("speaker_role")}, later.evidence_ids),
            confidence=min(float(a.get("confidence") or 0), float(b.get("confidence") or 0), 0.6),
            node_ids=[earlier.id, later.id] + ([eq] if eq else []), edge_ids=[e.id], force_human=True,
            human_question=f"Which decision is current for {tag}: {desc(a)} or {desc(b)}?",
            actions=[("notify", f"Resolve conflicting decisions on {tag}", "project_engineer",
                      f"Decisions {desc(a)} and {desc(b)} conflict. Confirm which one stands before work proceeds.")],
            capture_ids=[b.get("capture_id")]))
    return out


# ================================================================== SPEC_MISMATCH

def spec_mismatch(ctx: DiffContext) -> list[Emitted]:
    out = []
    seen_keys = set()
    obs = sorted((o for o in ctx.by_type(NodeType.observation) if o.props.get("source") in SIGHTING_SOURCES),
                 key=lambda o: (o.recorded_at, o.id))
    for o in obs:
        for dep in ctx.out(o.id, EdgeType.depicts):
            eq = dep.dst
            if eq not in ctx.nodes or o.props.get("outcome") != "link":
                continue  # a deviation is only claimed against a firmly identified item
            diffs, fev, pev = _spec_diffs(ctx, eq, o)
            if not diffs:
                continue
            key = (tuple(sorted((k, str(b)) for k, (a, b) in diffs.items())),)
            if (eq, key) in seen_keys:
                continue  # same discrepancy read again later: one finding, first capture
            seen_keys.add((eq, key))
            p = o.props
            tag = _eq_label(ctx, eq)
            txt = "; ".join(f"{k}: planned {a}, observed {b}" for k, (a, b) in diffs.items())
            numeric = any(k not in ("model", "manufacturer") for k in diffs)
            conf = dep.confidence * (0.95 if all(fev) else 0.8) * (1.0 if numeric else 0.85)
            out.append(ctx.finding(
                F.spec_mismatch, key, severity=Severity.high, subject=eq, location=p.get("room_id"),
                title=f"{tag} does not match its spec ({', '.join(diffs)})",
                explanation=f"What was read on site for {tag}{_link_note(o)} differs from the approved spec: {txt}.",
                expected=claim("Planned / approved spec", {k: a for k, (a, b) in diffs.items()}, pev),
                observed=claim("Read on site", {k: b for k, (a, b) in diffs.items()}, [x for x in fev if x] or _obs_ev(o)),
                confidence=conf, node_ids=[o.id, f"cap:{p['capture_id']}"], edge_ids=[dep.id],
                human_question=f"Is the unit read as {tag} the right equipment? {txt}.",
                force_human=_tentative(o),
                actions=[("hold_install", f"Hold install of {tag} pending spec check", "superintendent",
                          f"{tag} on site does not match spec ({txt}). Do not install until resolved."),
                         ("rfi", f"RFI: {tag} spec deviation", "project_engineer",
                          f"Equipment delivered as {tag} differs from the approved submittal: {txt}.")],
                capture_ids=[p["capture_id"]]))
    return out


# ================================================================== SHORT / OVER SHIPMENT

def _slip_captures(ctx: DiffContext) -> dict[str, list[Node]]:
    """normalised PO number -> slip capture nodes, oldest first."""
    out = defaultdict(list)
    for c in ctx.by_type(NodeType.capture):
        doc = c.props.get("document") or {}
        po = (doc.get("po_number") or {})
        if po.get("value") and (po.get("confidence") or 0) >= config.MIN_FIELD_CONFIDENCE:
            out[numnorm(po["value"]).replace("P0", "PO")].append(c)
    for v in out.values():
        v.sort(key=lambda c: (c.recorded_at, c.id))
    return out


def _received_by_line(ctx: DiffContext, cap: Node, lines: list[Node]) -> dict[str, tuple[float, float | None, list[str]]]:
    """PO line -> shipped, received (unknown for unreadable counts), and evidence for one slip."""
    document = cap.props.get("document") or {}
    note = (document.get("notes") or {}).get("value")
    rn = parse_receipt_note(note)
    by_line: dict[str, list[Node]] = defaultdict(list)
    for o in lines:
        if o.props.get("po_line_id") and o.props.get("qty") is not None:
            by_line[o.props["po_line_id"]].append(o)
    total_shipped = sum(o.props["qty"] for v in by_line.values() for o in v)
    out = {}
    for pl, obs in by_line.items():
        shipped = sum(o.props["qty"] for o in obs)
        recv_marks = [o.props.get("received_qty") for o in obs if o.props.get("received_qty") is not None]
        received = sum(recv_marks) if len(recv_marks) == len(obs) else (
            None if document.get("counted_column") or recv_marks else shipped)
        if not recv_marks and rn:
            one_line = len(by_line) == 1
            if rn.get("received") is not None and (one_line or rn["received"] == total_shipped):
                received = rn["received"] if one_line else shipped
            elif rn.get("short") and one_line:
                received = shipped - rn["short"]
        evs = [ev for o in obs for ev in o.evidence_ids[:2]]
        evs += [ev for o in obs if (ev := o.props.get("field_ev", {}).get("received_qty"))]
        evs += cap.evidence_ids if note else []
        out[pl] = (shipped, received, evs)
    return out


def _shipment_findings(ctx: DiffContext, want_short: bool) -> list[Emitted]:
    out = []
    slips = _slip_captures(ctx)
    lines_by_cap = defaultdict(list)
    for o in ctx.by_type(NodeType.observation):
        if o.props.get("source") == "slip_line":
            lines_by_cap[o.props["capture_id"]].append(o)
    deliveries = defaultdict(list)
    for d in ctx.by_type(NodeType.delivery):
        deliveries[numnorm(d.props.get("po_number"))].append(d)
    for pl in ctx.by_type(NodeType.po_line):
        ordered = pl.props.get("qty")
        if ordered is None:
            continue
        po = numnorm(pl.props.get("po_number"))
        caps = slips.get(po, [])
        if not caps:
            continue
        shipped = received = 0.0
        evs, seen_caps = [], []
        caps = [c for c in caps if any(o.props.get("qty") is not None for o in lines_by_cap.get(c.props["capture_id"], []))]
        if not caps:
            continue  # no quantity was read from any ticket for this PO: no shipment verdict either way
        complete_counts = True
        for c in caps:
            r = _received_by_line(ctx, c, lines_by_cap.get(c.props["capture_id"], []))
            if pl.id in r:
                listed, counted, evidence = r[pl.id]
                if counted is None:
                    complete_counts = False
                    break
                shipped += listed
                received += counted
                evs += evidence
                seen_caps.append(c.props["capture_id"])
        if not complete_counts:
            continue
        last = caps[-1]
        last_id = last.props["capture_id"]
        notes = parse_receipt_note((((last.props.get("document") or {}).get("notes") or {}).get("value")))
        tags = ", ".join(pl.props.get("tags") or []) or pl.props.get("description")
        label = f"{pl.props.get('po_number')} line {pl.props.get('line')}"
        uom = pl.props.get("uom") or ""
        conf = 0.85 if seen_caps else 0.65
        if want_short:
            planned = deliveries.get(po, [])
            prior = [d for d in planned if (d.props.get("status") or "").lower() in ("received", "delivered", "complete")]
            n_expected = max(1, len(planned))
            final = len(caps) + len(prior) >= n_expected or notes.get("shipment_n") == notes.get("shipment_of") != None
            if prior and not seen_caps:
                continue  # earlier deliveries already received before the records we have
            if prior:
                continue  # quantities of earlier deliveries are unknown: only a short written on a slip counts
            if not final:
                continue
            if not seen_caps and not (pl.props.get("tags") or pl.props.get("model")):
                continue  # service / lot lines (start-up, testing) never appear on a delivery ticket
            if received >= ordered:
                continue
            missing = ordered - received
            out.append(ctx.finding(
                F.short_shipment, (pl.id,), severity=Severity.high, subject=pl.id,
                location=last.props.get("room_id"),
                title=f"Short shipment on {label}: {received:g} of {ordered:g} {uom} received",
                explanation=(f"{label} ({tags}) ordered {ordered:g} {uom}; the delivery tickets for this PO show "
                             f"{received:g} received" + (f" ({shipped:g} listed as shipped)" if shipped != received else "")
                             + f". {missing:g} {uom} short." + ("" if seen_caps else " The line is not on the ticket.")),
                expected=claim(f"Ordered on {label}", {"qty": ordered, "uom": uom}, pl.evidence_ids),
                observed=claim(f"Received per {len(caps)} ticket(s)", {"qty": received, "shipped": shipped},
                               evs or last.evidence_ids),
                confidence=conf, node_ids=[pl.id] + [f"cap:{c}" for c in seen_caps or [last_id]],
                human_question=f"Confirm the count for {label}: tickets show {received:g}, PO says {ordered:g}.",
                actions=[("osd_claim", f"OS&D claim: {label} short {missing:g} {uom}", "project_engineer",
                          f"Delivery for {pl.props.get('po_number')} arrived {missing:g} {uom} short on line "
                          f"{pl.props.get('line')} ({tags}). Notify vendor {pl.props.get('vendor') or ''} and request the balance."),
                         ("notify", f"Notify superintendent: {tags} short", "superintendent",
                          f"{missing:g} {uom} of {tags} did not arrive; plan work accordingly.")],
                capture_ids=[last_id]))
        else:
            if received <= ordered:
                continue
            first_over = seen_caps[-1] if seen_caps else last_id
            out.append(ctx.finding(
                F.over_shipment, (pl.id,), severity=Severity.medium, subject=pl.id, location=last.props.get("room_id"),
                title=f"Over shipment on {label}: {received:g} received vs {ordered:g} ordered",
                explanation=f"{label} ({tags}) ordered {ordered:g} {uom}; tickets show {received:g} received.",
                expected=claim(f"Ordered on {label}", {"qty": ordered, "uom": uom}, pl.evidence_ids),
                observed=claim("Received per tickets", {"qty": received}, evs),
                confidence=conf, node_ids=[pl.id] + [f"cap:{c}" for c in seen_caps],
                human_question=f"Keep or return the extra {received - ordered:g} {uom} on {label}?",
                actions=[("osd_claim", f"OS&D: over shipment on {label}", "project_engineer",
                          f"{received - ordered:g} {uom} extra received against {label}.")],
                capture_ids=[first_over]))
    return out


def short_shipment(ctx: DiffContext) -> list[Emitted]:
    return _shipment_findings(ctx, True)


def over_shipment(ctx: DiffContext) -> list[Emitted]:
    return _shipment_findings(ctx, False)


# ================================================================== DAMAGED_ON_ARRIVAL

def damaged_on_arrival(ctx: DiffContext) -> list[Emitted]:
    out, seen = [], set()
    for o in sorted(ctx.by_type(NodeType.observation), key=lambda o: (o.recorded_at, o.id)):
        p = o.props
        if p.get("source") not in ("item", "slip_line") or not p.get("damage"):
            continue
        if (p.get("damage_conf") or 0) < config.DAMAGE_MIN_CONFIDENCE:
            continue
        room = ctx.room(p.get("room_id"))
        eq0 = p.get("entity_id")
        own_room = bool(eq0 and room and any(e.dst == room.id for e in ctx.effective_spec(eq0)))
        if p.get("state") == "installed" and (not is_staging(room) or own_room):
            continue  # damage after install (in its own specified place) is not an arrival / OS&D question
        eq = p.get("entity_id") if p.get("outcome") in ("link", "tentative") else None
        key = (eq,) if eq else (_norm_mention(p.get("mention") or ""), p.get("capture_id"))
        if key in seen:
            continue
        seen.add(key)
        what = _eq_label(ctx, eq) if eq else (p.get("mention") or p.get("description") or "item")
        dmg_ev = (p.get("field_ev") or {}).get("damage")
        out.append(ctx.finding(
            F.damaged_on_arrival, key, severity=Severity.high, subject=eq or p.get("po_line_id"),
            location=p.get("room_id"), title=f"Damage on arrival: {what}",
            explanation=f"{what} shows damage before install: {p['damage']}.",
            observed=claim(f"Damage: {p['damage']}", {"damage": p["damage"], "state": p.get("state")},
                           [dmg_ev] if dmg_ev else _obs_ev(o)),
            confidence=min(p.get("damage_conf") or 0, (p.get("link_conf") or 1.0) if eq else 1.0),
            candidates=[Candidate.model_validate(c) for c in p.get("candidates", [])[:3]] if not eq else [],
            node_ids=[o.id, f"cap:{p['capture_id']}"],
            human_question=f"Inspect {what}: is the damage ({p['damage']}) real and does it need an OS&D claim?",
            force_human=not eq,
            actions=[("osd_claim", f"OS&D claim: damaged {what}", "project_engineer",
                      f"{what} arrived damaged ({p['damage']}). Photograph, note on the delivery ticket, and claim with the carrier/vendor."),
                     ("hold_install", f"Hold install of {what} until inspected", "superintendent",
                      f"Do not install {what} until the damage is inspected.")],
            capture_ids=[p["capture_id"]]))
    return out


# ================================================================== UNMATCHED / AMBIGUOUS

def _mention_sources(ctx: DiffContext):
    """(key, capture_id, mention text, outcome, candidates, node, evidence, source) for every reference that could
    raise an identity question. Empty readings never do; only identifier-bearing ones can be UNMATCHED."""
    for o in sorted(ctx.by_type(NodeType.observation), key=lambda o: (o.recorded_at, o.id)):
        p = o.props
        text = p.get("mention") or ""
        if not text or text == "(empty mention)":
            continue
        src = p.get("source")
        outcome = p.get("outcome")
        if src == "slip_line":
            if p.get("po_line_id") or p.get("entity_id"):
                continue
            outcome = "unmatched" if (p.get("tag") or p.get("model") or p.get("description")) else "ok"
        elif src == "item":
            if outcome == "unmatched" and not (p.get("tag") or p.get("serial") or p.get("model")):
                continue  # a thing with nothing to identify it by is not an identity question
        elif src == "mention":
            if outcome == "unmatched" and not _tag_like(text):
                continue  # "the side panel" is not a missing asset
        yield o, p["capture_id"], text, outcome, p.get("candidates", []), o, _obs_ev(o), src
    for d in ctx.by_type(NodeType.decision):
        for s in d.props.get("subjects", []):
            m = s.get("mention") or ""
            if not m or (s.get("outcome") == "unmatched" and not s.get("tag_like")):
                continue
            yield d, d.props.get("capture_id"), m, s.get("outcome"), s.get("candidates", []), d, d.evidence_ids, "decision"


def unmatched_item(ctx: DiffContext) -> list[Emitted]:
    out, seen = [], set()
    for owner, cap, mention, outcome, cands, node, evs, src in _mention_sources(ctx):
        if outcome != "unmatched":
            continue
        key = (_norm_mention(mention),)
        if key in seen:
            continue  # the same unknown thing read again: one finding
        seen.add(key)
        where = "on the delivery slip" if src == "slip_line" else "in a decision" if src == "decision" else \
            "in a recording" if src == "mention" else "on site"
        detail = ""
        if src == "slip_line":
            p = node.props
            detail = f" (PO {p.get('po_number') or 'not read'}, qty {p.get('qty')})"
        top = cands[0]["score"] if cands else 0.0
        out.append(ctx.finding(
            F.unmatched_item, key, severity=Severity.medium, location=node.props.get("room_id") or node.props.get("said_in_room"),
            title=f"Unmatched: '{mention}' {where}",
            explanation=(f"'{mention}' {where}{detail} does not match any planned equipment or PO line with enough "
                         f"confidence. Strata will not guess."),
            observed=claim(f"'{mention}' {where}", {"mention": mention}, evs),
            candidates=[Candidate.model_validate(c) for c in cands[:3]],
            confidence=round(max(0.5, 1 - top), 3), node_ids=[node.id, f"cap:{cap}"],
            force_human=True,
            human_question=(f"What is '{mention}'{detail}? It matches nothing in the PO / equipment list"
                            + (f" (closest: {cands[0]['entity']['label']} at {top:.2f})" if cands else "") + "."),
            actions=[("verify_on_site", f"Identify '{mention}'", "superintendent",
                      f"Identify '{mention}' {where} and tell Strata which PO / tag it belongs to.")],
            capture_ids=[cap]))
    return out


def ambiguous_identity(ctx: DiffContext) -> list[Emitted]:
    out, seen = [], set()
    for owner, cap, mention, outcome, cands, node, evs, src in _mention_sources(ctx):
        if outcome != "ambiguous" or len(cands) < 2:
            continue
        top = cands[0]["score"]
        close = [c for c in cands if top - c["score"] < config.LINK_MARGIN]
        key = (tuple(sorted(c["entity"]["id"] for c in close)), node.props.get("room_id") or node.props.get("said_in_room"))
        if key in seen:
            continue  # same unresolved look-alike group in the same place: one question
        seen.add(key)
        names = " or ".join(c["entity"].get("tag") or c["entity"]["label"] for c in close[:4])
        out.append(ctx.finding(
            F.ambiguous_identity, key, severity=Severity.medium,
            location=node.props.get("room_id") or node.props.get("said_in_room"),
            title=f"'{mention}' could be {names}",
            explanation=(f"'{mention}' matches {len(close)} planned items within the ambiguity margin: "
                         + "; ".join(f"{c['entity'].get('tag') or c['entity']['label']} {c['score']:.2f} ({', '.join(c['reasons'][:2])})"
                                     for c in close[:4]) + ". Strata will not pick one."),
            observed=claim(f"'{mention}'", {"mention": mention}, evs),
            candidates=[Candidate.model_validate(c) for c in close[:5]],
            confidence=round(1 - top + (top - (close[1]["score"] if len(close) > 1 else 0)), 3),
            node_ids=[node.id, f"cap:{cap}"] + [c["entity"]["id"] for c in close[:5]], force_human=True,
            human_question=f"Which one is '{mention}': {names}? Check the tag or nameplate.",
            actions=[("verify_on_site", f"Identify '{mention}'", "superintendent",
                      f"Check the tag / nameplate: is it {names}?")],
            capture_ids=[cap]))
    return out


# ================================================================== INSTALL_BEFORE_APPROVAL

def install_before_approval(ctx: DiffContext) -> list[Emitted]:
    out = []
    firsts: dict[str, tuple] = {}
    for eq, seq in _sightings(ctx).items():
        for o, dep in seq:
            v, _ = _verdict(ctx, eq, o)
            if _set_in_place(o, v):
                firsts.setdefault(eq, (o, dep, v))
    for eq, (o, dep, v) in firsts.items():
        prob = _approval_problem(ctx, eq, o, v)
        if not prob:
            continue
        sub = prob if prob != "missing" else None
        tag = _eq_label(ctx, eq)
        st = sub.props.get("status") if sub else "missing"
        out.append(ctx.finding(
            F.install_before_approval, (sub.id if sub else "none",), severity=Severity.critical, subject=eq,
            location=o.props.get("room_id"), title=f"{tag} installed before submittal approval ({st})",
            explanation=(f"{tag} was seen {o.props.get('state')} in place{_link_note(o)} but its submittal "
                         + (f"{sub.props.get('submittal_id')} rev {sub.props.get('rev')} is {st}" if sub else "has no record")
                         + " at that time."),
            expected=claim("Submittal status at install time", {"status": st}, sub.evidence_ids if sub else []),
            observed=claim(f"Seen {o.props.get('state')} in {o.props.get('room_id')}", {"state": o.props.get("state")}, _obs_ev(o)),
            confidence=min(dep.confidence, o.props.get("item_conf") or dep.confidence),
            node_ids=[o.id] + ([sub.id] if sub else []), edge_ids=[dep.id],
            human_question=f"Is {tag} actually set / connected? Its submittal is {st}.",
            force_human=_tentative(o),
            actions=[("hold_install", f"Stop work on {tag} until submittal approved", "superintendent",
                      f"{tag} submittal is {st}. Stop further connection work."),
                     ("request_resubmittal", f"Expedite submittal for {tag}", "project_engineer",
                      f"{tag} is installed while its submittal is {st}. Expedite review.")],
            capture_ids=[o.props["capture_id"]]))
    return out


# ================================================================== AREA_NOT_READY

def area_not_ready(ctx: DiffContext) -> list[Emitted]:
    out = []
    for eq, (o, dep, last) in _current_run(ctx).items():
        v, spec = _verdict(ctx, eq, o)
        if v not in ("match", "decision_match") or o.props.get("state") not in ("installed", "staged"):
            continue
        act, blocking = _blocking_predecessors(ctx, eq, o)
        if not blocking:
            continue
        tag, rid = _eq_label(ctx, eq), o.props["room_id"]
        names = "; ".join(f"{p.props.get('activity_id')} '{p.label}' ({p.props.get('status')}, finish {p.props.get('finish')})"
                          for p, _ in blocking)
        out.append(ctx.finding(
            F.area_not_ready, (act.id, rid), severity=Severity.high, subject=eq, location=rid,
            title=f"{rid} not ready for {tag}",
            explanation=f"{tag} is set in {ctx.room_label(rid)}, but predecessor work is not complete: {names}.",
            expected=claim(f"Predecessors of {act.props.get('activity_id')} incomplete",
                           {"blocking": [p.props.get("activity_id") for p, _ in blocking]},
                           [ev for p, _ in blocking for ev in p.evidence_ids] + act.evidence_ids),
            observed=claim(f"{tag} in {rid} ({o.props.get('state')})", {"state": o.props.get("state")}, _obs_ev(o)),
            confidence=min(dep.confidence, o.props.get("loc_conf") or 0),
            node_ids=[o.id, act.id] + [p.id for p, _ in blocking],
            edge_ids=[dep.id] + [pe.id for _, pe in blocking],
            human_question=f"Is {rid} ready for {tag}? Schedule shows {names}.",
            force_human=_tentative(o),
            actions=[("hold_install", f"Hold setting {tag} until {rid} is ready", "superintendent",
                      f"Predecessor work in {rid} is not complete ({names}).")],
            capture_ids=[o.props["capture_id"]]))
    return out


# ================================================================== STALE_RECORD

def stale_record(ctx: DiffContext) -> list[Emitted]:
    """The systems say X, the site shows not-X."""
    out = []
    for eq, (o, dep, last) in _current_run(ctx).items():
        tag, state, rid = _eq_label(ctx, eq), o.props.get("state"), o.props["room_id"]
        room = ctx.room(rid)
        v, _ = _verdict(ctx, eq, o)
        # (a) schedule says the set/install activity is complete; the item is still crated or in transit space
        act, _e = ctx.activity(eq)
        if act is not None and act.props.get("status") == "complete" and v not in ("match", "decision_match") \
                and (is_staging(room) or state == "crated"):
            why = (f"schedule shows {act.props.get('activity_id')} '{act.label}' complete, but {tag} is "
                   f"{state if state != 'unknown' else 'sitting'} in {rid}")
            out.append(_stale(ctx, eq, o, dep, (act.id, rid), why, act.evidence_ids,
                              f"Schedule {act.props.get('activity_id')}: complete", {"status": "complete"}))
            continue
        # (b) delivery / PO line says received on site, the item is still in the off-site warehouse
        if room is not None and (room.props.get("kind") or "").lower() == "warehouse":
            pl = ctx.po_line(eq)
            if pl is None:
                continue
            got = [ctx.nodes.get(de.dst) for de in ctx.out(pl.id, EdgeType.delivered_on)]
            got = [d for d in got if d is not None and (d.props.get("status") or "").lower() in ("received", "delivered")
                   and not is_warehouse_gate(ctx, d)]
            line_done = (pl.props.get("status") or "").lower() in ("delivered", "received", "complete", "closed")
            if not got and not line_done:
                continue
            d0 = got[-1] if got else None
            why = (f"{('delivery ' + d0.props.get('delivery_id') + ' says received') if d0 else ''}"
                   f"{' and ' if d0 and line_done else ''}{('PO line ' + pl.label.split(':')[0] + ' says ' + pl.props.get('status')) if line_done else ''}"
                   f", but {tag} is still in {ctx.room_label(rid)}")
            evs = (d0.evidence_ids if d0 else []) + (pl.evidence_ids if line_done else [])
            out.append(_stale(ctx, eq, o, dep, ((d0.id if d0 else pl.id), rid), why, evs,
                              "Records: delivered to site", {"delivery": d0.props.get("delivery_id") if d0 else None,
                                                             "po_line_status": pl.props.get("status")}))
    return out


def is_warehouse_gate(ctx: DiffContext, delivery: Node) -> bool:
    gate = ctx.room(delivery.props.get("gate"))
    return gate is not None and (gate.props.get("kind") or "").lower() == "warehouse"


def _stale(ctx, eq, o, dep, key, why, evs, exp_summary, exp_values) -> Emitted:
    tag = _eq_label(ctx, eq)
    return ctx.finding(
        F.stale_record, key, severity=Severity.medium, subject=eq, location=o.props["room_id"],
        title=f"Record stale for {tag}", explanation=f"The {why}.",
        expected=claim(exp_summary, exp_values, evs),
        observed=claim(f"{tag} {o.props.get('state')} in {o.props['room_id']}",
                       {"state": o.props.get("state"), "room": o.props["room_id"]}, _obs_ev(o) + _loc_ev(ctx, o)),
        confidence=min(dep.confidence, o.props.get("loc_conf") or 0), node_ids=[o.id], edge_ids=[dep.id],
        human_question=f"Update the record? The {why}.", force_human=_tentative(o),
        actions=[("update_record", f"Correct the record for {tag}", "project_engineer", f"The {why}.")],
        capture_ids=[o.props["capture_id"]])


# ================================================================== DONE_AGAINST_REJECTED_CHANGE

def _rejected_move(ctx: DiffContext, eq: str, rid: str) -> tuple[dict, Node] | None:
    """The manager's rejection of a decision that moved eq to rid, if there is one (valid at t)."""
    for a in ctx.answers.values():
        if a["verdict"] != "rejected" or a["subject"] != eq:
            continue
        dn = ctx.nodes.get(a["decision_id"])
        if dn is not None and dn.props.get("action") == "move" and dn.props.get("to_room") == rid:
            return a, dn
    return None


def done_against_rejected_change(ctx: DiffContext) -> list[Emitted]:
    """A manager rejected a change, and a later capture shows it was done anyway."""
    if not ctx.answers:
        return []
    out = []
    sightings = _sightings(ctx)
    for eq, (o, dep, last) in _current_run(ctx).items():
        rid = o.props["room_id"]
        hit = _rejected_move(ctx, eq, rid)
        if not hit:
            continue
        a, dn = hit
        seen = [(x, d) for x, d in sightings.get(eq, []) if x.props["room_id"] == rid and x.recorded_at >= dn.recorded_at]
        if not seen:
            continue
        o, dep = seen[0]
        tag = _eq_label(ctx, eq)
        planned = ctx.planned_spec(eq)
        old_room, exp = _spec_claim(ctx, eq, planned)
        conf = min(dep.confidence, o.props.get("loc_conf") or 0)
        role = (a.get("by_role") or "project_manager").replace("_", " ")
        out.append(ctx.finding(
            F.done_against_rejected_change, (a["change_id"],), severity=Severity.critical, subject=eq, location=rid,
            title=f"{tag} was set in {rid} although the change was rejected",
            explanation=(f"The {role} rejected moving {tag} to {ctx.room_label(rid)}; the records keep it in "
                         f"{ctx.room_label(old_room)}. A capture now shows {tag} {o.props.get('state', 'unknown')} in {rid}."),
            expected=exp,
            decision=claim(f"Rejected by the {role}: \"{dn.props.get('quote')}\"",
                           {"verdict": "rejected", "to_room": rid, "role": a.get("by_role")}, dn.evidence_ids),
            observed=claim(f"{tag} seen in {ctx.room_label(rid)} ({o.props.get('state')})",
                           {"room": rid, "state": o.props.get("state")}, _obs_ev(o) + _loc_ev(ctx, o)),
            confidence=conf, node_ids=[dn.id, o.id, f"cap:{o.props['capture_id']}"] + ([planned.dst] if planned else []),
            edge_ids=[dep.id] + ([planned.id] if planned else []),
            human_question=f"Is the unit in {rid} really {tag}? Location confidence is {conf:.2f}.",
            force_human=_tentative(o),
            actions=[("hold_install", f"Stop work on {tag} in {rid}", "superintendent",
                      f"Moving {tag} to {rid} was rejected. Stop connecting it there until the project manager decides."),
                     ("notify", f"Decide on {tag}: move it back to {old_room} or approve the change", "project_manager",
                      f"{tag} was set in {rid} against your rejection. Decide whether it goes back to {old_room}.")],
            capture_ids=[o.props["capture_id"]]))
    return out


RULES = {
    F.verified_match: verified_match,
    F.wrong_location: wrong_location,
    F.decision_not_in_system: decision_not_in_system,
    F.conflicting_decisions: conflicting_decisions,
    F.spec_mismatch: spec_mismatch,
    F.short_shipment: short_shipment,
    F.over_shipment: over_shipment,
    F.damaged_on_arrival: damaged_on_arrival,
    F.unmatched_item: unmatched_item,
    F.ambiguous_identity: ambiguous_identity,
    F.install_before_approval: install_before_approval,
    F.area_not_ready: area_not_ready,
    F.stale_record: stale_record,
    F.done_against_rejected_change: done_against_rejected_change,
}
