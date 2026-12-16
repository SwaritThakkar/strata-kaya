"""Change approval, loops, in-app notifications and the morning brief (one flow: heard on site -> manager
approves -> records updated -> people notified -> tracked until the site matches).

Mixed into `Strata` (strata/service.py). Everything is deterministic and stored in the project DB:

  change_answers  a manager's approve / reject of one change (decision x item), valid from `at` (sim time)
  loops           one row per drafted action (finding actions are synced lazily; change actions at answer time)
  loop_events     sent / acknowledged / replied / done / closed, each at a sim time (idempotent ids)
  notifications   per-role in-app inbox with read state. Nothing ever leaves the app.

A "change" is a decision that changes the records (move, cancel, hold, restore) relative to the planned layer plus
earlier approved changes. It is pending until answered, unless the site already shows it done (then it stays a
DECISION_NOT_IN_SYSTEM finding, exactly as before) or a later decision replaced it.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from strata import config
from strata.diff import engine, rules
from strata.diff.context import DiffContext, change_id
from strata.graph.util import from_iso, iso, short_hash
from strata.schema import (
    ROLES, TICKET_OPEN, BriefLine, ChangeRequest, DraftAction, EdgeType, Envelope, Finding, FindingCode, Layer, Loop,
    LoopEvent, Node, NodeType, Notification, Party, ProofSpec, RecordChange, Severity, Status, Ticket,
)

SEV_RANK = {"critical": 0, "high": 1, "medium": 2, "info": 3}
NOTIFY_ROLES = {
    "move": ["superintendent", "rigging_crew", "project_engineer"],
    "restore": ["superintendent", "rigging_crew", "project_engineer"],
    "cancel": ["superintendent", "receiving_clerk", "project_engineer"],
    "hold": ["superintendent", "project_engineer"],
}
SITE_ROLES = ("superintendent", "rigging_crew", "receiving_clerk")
DELIVERY_CODES = {FindingCode.short_shipment, FindingCode.over_shipment, FindingCode.damaged_on_arrival}
LOOP_ACTIONS = ("send", "acknowledge", "reply", "done", "close")
OPEN = ("draft", "sent", "acknowledged")


def _room(rid: str | None) -> str:
    return rid or "an unknown place"


def plain_finding(f: Finding) -> str:
    """One plain sentence for a finding, no ids."""
    tag = (f.subject.tag or f.subject.label) if f.subject else None
    room = f.location.id.split(":", 1)[1] if f.location else None
    c = f.code
    if c == FindingCode.decision_not_in_system:
        old = (f.expected.values.get("room") if f.expected else None) or "the old place"
        return f"{tag} is in {room} as decided on site, but the drawings and schedule still say {old}."
    if c == FindingCode.stale_record:
        return f.explanation.rstrip(".") + "."
    if c == FindingCode.damaged_on_arrival:
        return f"{tag or 'A delivery'} arrived damaged" + (f" at {room}." if room else ".")
    if c == FindingCode.unmatched_item:
        return f"Something on site matches nothing in the records ({f.title.split(':', 1)[-1].strip()})."
    if c == FindingCode.ambiguous_identity:
        return f"{f.title}. Someone has to say which one."
    if c == FindingCode.conflicting_decisions:
        return f"Two decisions about {tag} disagree; someone has to settle it."
    if c == FindingCode.area_not_ready:
        return f"{tag} was set before {room} was ready."
    if c == FindingCode.verified_match:
        return f"{tag} checked out in {room}."
    return f.title.rstrip(".") + "."


def _claim_evidence(f: Finding) -> list[str]:
    return list(dict.fromkeys(e for c in (f.expected, f.observed, f.decision) if c for e in c.evidence_ids))


class WorkflowMixin:
    """Needs: self.store, self.info, self.now, self._t, self._start, self._env, self._error, self._lock,
    self._findings_as_of."""

    # ================================================================ changes
    def _tz(self) -> ZoneInfo:
        return ZoneInfo(self.info.timezone or "UTC")

    def _day(self, t: datetime) -> str:
        loc = t.astimezone(self._tz())
        return f"{loc.day} {loc.strftime('%b')}"

    def _changes(self, t: datetime) -> list[ChangeRequest]:
        """Every decision x item that changes the records, with its status as of t (no-op decisions left out)."""
        ctx = DiffContext(self.store, t, self.info.timezone)
        answers = self.store.change_answers(t)
        sightings = rules._sightings(ctx)
        approved_loc: dict[str, str] = {}
        approved_status: dict[str, str] = {}
        out: list[ChangeRequest] = []
        for dn in sorted(ctx.by_type(NodeType.decision), key=lambda n: (n.recorded_at, n.id)):
            p = dn.props
            for eid in p.get("new_edges") or []:
                e = self.store.get_edge(eid)
                if e is None or e.type not in (EdgeType.specified_at, EdgeType.scheduled_in) or e.recorded_at > t:
                    continue
                eq = e.src
                cid = change_id(dn.id, eq)
                ans = answers.get(cid)
                planned = ctx.planned_spec(eq)
                planned_room = planned.dst.split(":", 1)[1] if planned else None
                if e.type == EdgeType.specified_at:
                    to_room = e.dst.split(":", 1)[1]
                    base = approved_loc.get(eq) or planned_room
                    if to_room == base and not ans:
                        continue
                    action = "restore" if to_room == planned_room else "move"
                    from_room, eff = base, None
                else:
                    st = e.props.get("status")
                    eff = "planned" if st in ("proceed", "released") else st
                    if eff == approved_status.get(eq, "planned") and not ans:
                        continue
                    action = {"on_hold": "hold", "cancelled": "cancel"}.get(st, "restore")
                    to_room, from_room = None, approved_loc.get(eq) or planned_room
                active = any(x.id == e.id for x in ctx.out(eq, e.type))
                if ans:
                    status = ans["verdict"]
                elif not active:
                    status = "superseded"
                elif to_room and any(o.props["room_id"] == to_room and o.recorded_at >= dn.recorded_at
                                     for o, _ in sightings.get(eq, [])):
                    status = "done_without_approval"
                else:
                    status = "pending"
                if status == "approved":
                    if to_room:
                        approved_loc[eq] = to_room
                    else:
                        approved_status[eq] = eff
                out.append(self._change_request(ctx, dn, eq, cid, action, status, from_room, to_room, ans))
        return out

    def _change_request(self, ctx: DiffContext, dn: Node, eq: str, cid: str, action: str, status: str,
                        from_room: str | None, to_room: str | None, ans: dict | None) -> ChangeRequest:
        p = dn.props
        ref = ctx.ref(eq)
        tag = (ref.tag or ref.label) if ref else eq
        subj = next((s for s in p.get("subjects", []) if s.get("entity_id") == eq), {})
        ev = self.store.get_evidence(dn.evidence_ids[0]) if dn.evidence_ids else None
        rc: list[RecordChange] = []
        eqn = ctx.nodes.get(eq) or self.store.get_node(eq)
        act = next((self.store.get_node(x.dst) for x in self.store.edges(src=eq, type=EdgeType.scheduled_in,
                                                                         layer=Layer.planned)), None)
        if to_room:
            planned = ctx.planned_spec(eq)
            fr = ctx.room(from_room) or self.store.get_node(f"room:{from_room}")
            tr = ctx.room(to_room) or self.store.get_node(f"room:{to_room}")
            fs = fr.props.get("drawing_sheet") if fr else None
            ts = tr.props.get("drawing_sheet") if tr else None
            rc.append(RecordChange(
                record="drawing", ref=fs, before=from_room, after=to_room,
                text=f"Drawing {fs or 'sheet'} shows {tag} in {_room(from_room)}; it would move to {to_room}"
                     + (f" on {ts}." if ts and ts != fs else "."),
                evidence_ids=(planned.evidence_ids if planned else []) + (fr.evidence_ids[:1] if fr else [])))
            rc.append(RecordChange(
                record="equipment_list", ref=tag, before=from_room, after=to_room,
                text=f"The equipment list has {tag} in {_room(from_room)}; it would say {to_room}.",
                evidence_ids=eqn.evidence_ids[:1] if eqn else []))
            if act is not None:
                rc.append(RecordChange(
                    record="schedule", ref=act.props.get("activity_id"), before=act.props.get("room_id"), after=to_room,
                    text=f"Schedule activity {act.props.get('activity_id')} '{act.label}' is in {act.props.get('room_id')}; "
                         f"the work for {tag} would move to {to_room}.", evidence_ids=act.evidence_ids))
            sub = ctx.latest_submittal(eq)
            if sub is not None:
                rc.append(RecordChange(
                    record="submittal", ref=sub.props.get("submittal_id"), before=from_room, after=to_room,
                    text=f"Submittal {sub.props.get('submittal_id')} rev {sub.props.get('rev')} was approved for "
                         f"{_room(from_room)}; ask the vendor to confirm {to_room}.", evidence_ids=sub.evidence_ids))
            plain = (f"Move {tag} from {_room(from_room)} to {to_room}." if action == "move"
                     else f"Put {tag} back where the drawing has it, in {to_room}.")
        else:
            aid = act.props.get("activity_id") if act is not None else None
            verb = {"cancel": "cancelled", "hold": "put on hold", "restore": "back on its plan"}[action]
            if act is not None:
                rc.append(RecordChange(record="schedule", ref=aid, before=act.props.get("status"), after=verb,
                                       text=f"Schedule activity {aid} '{act.label}' would be {verb} for {tag}.",
                                       evidence_ids=act.evidence_ids))
            if action == "cancel":
                po = ctx.po_line(eq)
                if po is not None:
                    rc.append(RecordChange(record="po_line", ref=po.label.split(":")[0], after="return",
                                           text=f"{po.label.split(':')[0]} would need a return to the vendor for {tag}.",
                                           evidence_ids=po.evidence_ids))
            plain = {"cancel": f"Cancel {tag}: do not set it, send it back.", "hold": f"Put {tag} on hold.",
                     "restore": f"Go ahead with {tag} as planned."}[action]
        evs = list(dict.fromkeys(list(dn.evidence_ids) + [x for r in rc for x in r.evidence_ids]))
        acts = [r["id"] for r in self.store.conn.execute("SELECT id FROM actions WHERE finding_id=?", (cid,))]
        return ChangeRequest(
            id=cid, decision_id=dn.id, action=action, status=status, subject=ref,
            subject_tentative=subj.get("outcome") == "tentative", quote=p.get("quote") or "",
            speaker_role=p.get("speaker_role"), said_at=dn.recorded_at, capture_id=p.get("capture_id"),
            source_kind=p.get("capture_kind"),
            audio_evidence_id=ev.id if ev is not None and ev.source_kind in ("audio", "video") else None,
            t_start=p.get("t_start"), from_room=from_room, to_room=to_room, plain=plain, record_changes=rc,
            notify_roles=NOTIFY_ROLES[action], evidence_ids=evs,
            confidence=round(min(float(p.get("confidence") or 0.5), float(subj.get("confidence") or 1.0)), 3),
            answered_by=ans["by_role"] if ans else None, answered_at=from_iso(ans["at"]) if ans else None,
            note=ans.get("note") if ans else None, action_ids=acts)

    def _said(self, c: ChangeRequest) -> str:
        where = {"meeting": "in the coordination meeting", "voice": "in a voice note", "video": "on the site walk",
                 "whiteboard": "on the whiteboard"}.get(c.source_kind or "", "on site")
        who = f"The {c.speaker_role.replace('_', ' ')}" if c.speaker_role else "Someone"
        return f"{who} said it {where} on {self._day(c.said_at)}"

    def pending_changes(self, as_of: datetime | None = None, include_answered: bool = False) -> Envelope:
        t0 = self._start()
        t = self._t(as_of) or self.now
        rows = [c for c in self._changes(t) if include_answered or c.status == "pending"]
        pend = [c for c in rows if c.status == "pending"]
        summary = (f"{len(pend)} change(s) waiting for approval" + (": " + " ".join(c.plain for c in pend[:3]) if pend else ".")
                   + (f" {len(rows) - len(pend)} answered or overtaken." if len(rows) > len(pend) else ""))
        return self._env("pending_changes", t0, summary=summary, as_of=t,
                         entities=[c.subject for c in rows if c.subject],
                         timeline=[c.model_dump(mode="json") for c in rows],
                         extra_evidence=[e for c in rows for e in c.evidence_ids],
                         status=Status.needs_human if pend else Status.ok, needs_human=bool(pend),
                         human_question=(f"Approve or reject: {pend[0].plain}" if pend else None),
                         confidence=round(min([c.confidence for c in pend] or [1.0]), 3))

    def _find_change(self, ref: str, t: datetime) -> tuple[ChangeRequest | None, str | None]:
        rows = self._changes(t)
        hit = [c for c in rows if c.id == ref.strip()]
        if not hit:
            from strata.resolve.text import alnum
            k = alnum(ref)
            hit = [c for c in rows if c.subject and k and alnum(c.subject.tag or c.subject.label) == k
                   and c.status != "superseded"]
            if len(hit) > 1:
                live = [c for c in hit if c.status in ("pending", "done_without_approval")]
                hit = live or hit[-1:]
        if not hit:
            return None, f"No change '{ref}' to answer."
        if len(hit) > 1:
            return None, f"'{ref}' matches {len(hit)} changes; pass the change id."
        return hit[0], None

    def approve_change(self, change_id: str, by_role: str, note: str | None = None,
                       at: datetime | None = None) -> Envelope:
        return self._answer("approve_change", "approved", change_id, by_role, note, at)

    def reject_change(self, change_id: str, by_role: str, note: str | None = None,
                      at: datetime | None = None) -> Envelope:
        return self._answer("reject_change", "rejected", change_id, by_role, note, at)

    def _answer(self, tool: str, verdict: str, ref: str, by_role: str, note: str | None, at) -> Envelope:
        t0 = self._start()
        if by_role != "project_manager":
            return self._error(tool, t0, "Only the project_manager can approve or reject a change "
                                         f"(got '{by_role}'). Nothing was changed.")
        with self._lock:
            now = self.now
            t = min(self._t(at) or now, now)
            c, err = self._find_change(ref, now)
            if c is None:
                return self._error(tool, t0, err, Status.no_match)
            prev = self.store.change_answers().get(c.id)
            if prev:
                if prev["verdict"] != verdict:
                    return self._error(tool, t0, f"This change was already {prev['verdict']} by the "
                                                 f"{prev['by_role']}; it cannot also be {verdict}.")
                return self._answer_env(tool, t0, c, already=True)
            if c.status == "superseded":
                return self._error(tool, t0, "A later decision replaced this one; there is nothing to answer.")
            t = max(t, c.said_at)
            acts = self._drafts(c, verdict)
            with self.store:
                self.store.conn.execute(
                    "INSERT INTO change_answers VALUES(?,?,?,?,?,?,?,?,?)",
                    (c.id, c.decision_id, c.subject.id if c.subject else "", verdict, by_role, note, iso(t),
                     datetime.now(timezone.utc).isoformat(), json.dumps({"action_ids": [a.id for a in acts]})))
                for a in acts:
                    self.store.upsert_action(a, c.id)
                    lid = self._new_loop(a, opened_at=t, change_id=c.id, severity="high",
                                         subject=c.subject, evidence_ids=c.evidence_ids)
                    self._event(lid, "sent", by_role, f"{verdict} change", t)
                tag = (c.subject.tag or c.subject.label) if c.subject else "the item"
                title = (f"{tag} now goes to {c.to_room}" if verdict == "approved" and c.to_room else
                         f"Approved: {c.plain.rstrip('.')}" if verdict == "approved" else
                         f"Do not move {tag} to {c.to_room}" if c.to_room else f"Rejected: {c.plain.rstrip('.')}")
                body = (f"The project manager {verdict} this change. {c.plain} {self._said(c)}: \"{c.quote}\"."
                        + (f" Note: {note}" if note else ""))
                for role in dict.fromkeys(c.notify_roles):
                    lid = next((self._loop_id(a) for a in acts if a.to_role == role and a.kind == "notify"), None)
                    self._notify(role, "change_approved" if verdict == "approved" else "change_rejected", title, body,
                                 t, change_id=c.id, loop_id=lid, evidence_ids=c.evidence_ids[:2])
                self.store.log_change(t, f"change_{verdict}", c.id, {"by_role": by_role, "decision_id": c.decision_id})
            engine.run(self.store, now, self.info.timezone)
            c2, _ = self._find_change(c.id, now)
            return self._answer_env(tool, t0, c2 or c, already=False)

    def _answer_env(self, tool: str, t0: float, c: ChangeRequest, already: bool) -> Envelope:
        acts = self.store.actions_for(c.action_ids)
        verb = c.status
        summary = (f"Already {verb} by the {c.answered_by}; nothing changed. " if already else f"{verb.capitalize()}: ") + c.plain \
            + ("" if already else f" {len(acts)} follow-up(s) sent to " + ", ".join(sorted({a.to_role for a in acts})) + ".")
        return self._env(tool, t0, summary=summary, entities=[c.subject] if c.subject else [], actions=acts,
                         timeline=[c.model_dump(mode="json")], extra_evidence=c.evidence_ids, status=Status.ok,
                         needs_human=False, confidence=1.0)

    def _drafts(self, c: ChangeRequest, verdict: str) -> list[DraftAction]:
        tag = (c.subject.tag or c.subject.label) if c.subject else "the item"
        out: list[tuple[str, str, str, str]] = []
        if verdict == "approved":
            for r in c.record_changes:
                kind = "request_resubmittal" if r.record == "submittal" else "update_record"
                out.append((kind, f"Update the {r.record.replace('_', ' ')} for {tag}", "project_engineer", r.text))
            for role in c.notify_roles:
                if role in SITE_ROLES:
                    out.append(("notify", f"{tag}: {c.plain.rstrip('.')}" if not c.to_room else f"{tag} now goes to {c.to_room}",
                                role, f"Approved by the project manager. {c.plain} {self._said(c)}."))
        else:
            for role in c.notify_roles:
                if role in SITE_ROLES:
                    stay = c.from_room or "where the drawing has it"
                    out.append(("notify", f"Do not move {tag}; it stays in {stay}" if c.to_room else f"Do not do it: {c.plain.rstrip('.')}",
                                role, f"The project manager rejected this change: {c.plain} Keep {tag} as the records say."))
        return [DraftAction(id="da_" + short_hash(c.id, verdict, k, ti, ro, n=12), kind=k, title=ti, to_role=ro, body=b)
                for k, ti, ro, b in out]

    # ================================================================ contradicting decisions (B6)
    def _court_for(self, ref: str, t: datetime) -> Ticket | None:
        """The pick ticket for a conflict finding id ('fd_...') or the ticket id itself ('tk_...')."""
        ref = (ref or "").strip()
        for x in self._tickets(t):
            if x.kind == "pick" and x.source == "conflict" and (x.id == ref or ref in x.source_ids):
                return x
        return None

    @staticmethod
    def _pick_option(tk: Ticket, keep: str) -> str | None:
        k = (keep or "").strip()
        for o in tk.options:
            if k == o.id or k.lower() == o.id.lower() or (o.source and k in o.source.decision_ids):
                return o.id
        return None

    def pick_decision(self, finding_id: str, keep: str, by_role: str, note: str | None = None,
                      at: datetime | str | None = None) -> Envelope:
        """The authorised role keeps one of two conflicting decisions (or asks the engineer). The loser stays on
        record as superseded history; everyone who heard either decision gets the final answer in-app."""
        from strata.tickets import NEED_ENGINEER, PICKS, _day as day_of, _who as who
        t0 = self._start()
        tool = "pick_decision"
        if by_role not in ROLES:
            return self._error(tool, t0, f"Unknown role '{by_role}'. Roles: {', '.join(ROLES)}.")
        with self._lock:
            now = self.now
            tk = self._court_for(finding_id, now)
            if tk is None:
                return self._error(tool, t0, f"No conflicting decisions to pick for '{finding_id}'. Pass a "
                                   "CONFLICTING_DECISIONS finding id or its pick ticket id.", Status.no_match)
            t = max(min(self._t(at) or now, now), tk.opened_at)
            role = tk.accountable
            if by_role != role:
                return self._error(tool, t0, f"Only the {who(role)} can pick between these decisions (authority "
                                   f"for this kind of change). Nothing changed.")
            oid = self._pick_option(tk, keep)
            if oid is None:
                ids = ", ".join(o.id for o in tk.options)
                return self._error(tool, t0, f"keep must be one of {ids}, or a decision id from either side. "
                                   "Nothing changed.")
            prev = tk.chosen_option
            if prev in PICKS or prev == oid:
                if prev == oid:
                    return self._pick_env(tool, t0, tk, already=True)
                return self._error(tool, t0, f"Already picked: option {prev} by the {who(role)}. A different "
                                   "pick needs the pick reopened first. Nothing changed.")
            tz = self._tz()
            if oid == NEED_ENGINEER:
                with self.store:
                    self._ticket_event(tk.id, "option_chosen", by_role, note, t, option_id=oid)
                    self._engineer_rfi(tk, t)
            else:
                win = next(o for o in tk.options if o.id == oid)
                lose = next(o for o in tk.options if o.id in PICKS and o.id != oid)
                eq = tk.subject.id if tk.subject else ""
                tag = tk.proof.tag or "the item"
                who_r = "PM" if role == "project_manager" else who(role)
                summary, cancel, room, rma = self._stance(self._dec_nodes(win.source.decision_ids))
                phrase = ("goes back" + (" on RMA" if rma else "") + "; do not set it") if cancel else \
                    ("stays" + (f"; set it in {room}" if room else ""))
                title = f"Final: {tag} {phrase} ({who(by_role)}, {day_of(t, tz)})."
                quote = lambda qs: " ".join(f"\u201c{q}\u201d" for q in qs)  # noqa: E731
                body = (f"The {who(by_role)} kept {quote(win.source.quotes)} ({day_of(win.source.said_at, tz)}). "
                        f"Superseded: {quote(lose.source.quotes)} ({day_of(lose.source.said_at, tz)}), kept on record "
                        "as history. In-app only." + (f" Note: {note}" if note else ""))
                wall = datetime.now(timezone.utc).isoformat()
                with self.store:
                    self._ticket_event(tk.id, "option_chosen", by_role, note, t, option_id=oid)
                    for side, verdict, why in ((win, "approved", note or f"picked by the {who(by_role)}"),
                                               (lose, "rejected", f"superseded by {who_r} pick"
                                                + (f": {note}" if note else ""))):
                        for d in side.source.decision_ids:
                            self.store.conn.execute(
                                "INSERT OR IGNORE INTO change_answers VALUES(?,?,?,?,?,?,?,?,?)",
                                (change_id(d, eq), d, eq, verdict, by_role, why, iso(t), wall,
                                 json.dumps({"action_ids": [], "pick": tk.id})))
                    for r in tk.waiting_roles:
                        self._ticket_notify(r, "decision_final", tk, t, False, title=title, body=body)
                    self.store.log_change(t, "decision_picked", tk.id, {"by_role": by_role, "option": oid,
                                                                       "decisions": win.source.decision_ids})
                for fid in tk.source_ids:
                    self.store.resolve_finding(fid, f"picked {oid} by {who(by_role)}", by_role, t)
                engine.run(self.store, now, self.info.timezone)
            tk2 = self._court_for(tk.id, now) or tk
            return self._pick_env(tool, t0, tk2, already=False)

    def _engineer_rfi(self, tk: Ticket, t: datetime) -> None:
        tag = tk.proof.tag or "the item"
        a, b = (o.source for o in tk.options[:2])
        rfi = Ticket(
            id=self._ticket_id("conflict", tk.id, "need_engineer"), kind="records", source="conflict",
            source_id=tk.source_id, source_ids=tk.source_ids, title=f"Engineer's answer: which decision stands for {tag}",
            body=(f"\u201c{' '.join(a.quotes)}\u201d or \u201c{' '.join(b.quotes)}\u201d? Answer the RFI; the "
                  f"{tk.accountable.replace('_', ' ')} then picks. The hold on setting {tag} stays."),
            subject=tk.subject, doer=Party(role="project_engineer"), accountable=tk.accountable,
            verifier_role=tk.accountable,
            proof=ProofSpec(kind="document_report", tag=tag, finding_id=tk.proof.finding_id, report_type="RFI answer",
                            text=f"Upload the RFI answer for {tag}."),
            need_by=tk.need_by, need_by_basis=tk.need_by_basis, blocks=tk.blocks, opened_at=t, updated_at=t,
            severity=Severity.high, evidence_ids=tk.evidence_ids)
        self._open_ticket(rfi, t)
        if self._ticket_event(rfi.id, "assigned", tk.accountable, "the project manager needs the engineer", t):
            self._ticket_notify("project_engineer", "ticket_assigned", rfi, t, False)

    def _pick_env(self, tool: str, t0: float, tk: Ticket, already: bool) -> Envelope:
        from strata.tickets import NEED_ENGINEER
        o = next((x for x in tk.options if x.id == tk.chosen_option), None)
        if tk.chosen_option == NEED_ENGINEER:
            s = f"Waiting for the engineer: an RFI for {tk.proof.tag} is with the project engineer; the pick stays open."
        elif o is not None:
            told = ", ".join(r.replace("_", " ") for r in tk.waiting_roles)
            what = o.source.summary if o.source else o.label
            s = f"Decided: {what[:1].lower()}{what[1:]}. The other decision is superseded history." \
                + (f" Final answer queued in-app for: {told}." if told else "")
        else:
            s = f"{tk.title}: {tk.state.replace('_', ' ')}."
        return self._env(tool, t0, summary=("Already picked; nothing changed. " if already else "") + s,
                         entities=[tk.subject] if tk.subject else [], timeline=[tk.model_dump(mode="json")],
                         extra_evidence=tk.evidence_ids, status=Status.ok, needs_human=False, confidence=1.0)

    def open_picks(self, t: datetime) -> list[Ticket]:
        return [x for x in self._tickets(t) if x.kind == "pick" and x.source == "conflict" and x.state in TICKET_OPEN]

    # ================================================================ loops
    @staticmethod
    def _loop_id(a: DraftAction | str) -> str:
        aid = a if isinstance(a, str) else a.id
        return "lp_" + aid.removeprefix("da_")

    def _new_loop(self, a: DraftAction, *, opened_at: datetime, finding_id: str | None = None,
                  change_id: str | None = None, severity: str = "medium", subject=None,
                  evidence_ids: list[str] | None = None) -> str:
        lid = self._loop_id(a)
        meta = {"kind": a.kind, "title": a.title, "body": a.body, "severity": severity,
                "subject": subject.model_dump(mode="json") if subject else None, "evidence_ids": evidence_ids or []}
        self.store.conn.execute("INSERT OR IGNORE INTO loops VALUES(?,?,?,?,?,?,?)",
                                (lid, a.id, finding_id, change_id, a.to_role, iso(opened_at), json.dumps(meta)))
        return lid

    def _event(self, lid: str, status: str, by_role: str | None, note: str | None, at: datetime) -> bool:
        eid = "le_" + short_hash(lid, status, by_role, note or "", n=14)
        cur = self.store.conn.execute("INSERT OR IGNORE INTO loop_events VALUES(?,?,?,?,?,?)",
                                      (eid, lid, status, by_role, note, iso(at)))
        return cur.rowcount > 0

    def _sync_loops(self) -> None:
        """Every drafted action on a finding becomes a loop (status draft), opened when the finding was detected."""
        rows = self.store.conn.execute(
            "SELECT a.id, a.finding_id, a.json FROM actions a LEFT JOIN loops l ON l.action_id=a.id "
            "WHERE l.id IS NULL AND a.finding_id LIKE 'fd_%'").fetchall()
        if not rows:
            return
        with self.store:
            for r in rows:
                f = self.store.get_finding(r["finding_id"])
                if f is None:
                    continue
                self._new_loop(DraftAction.model_validate_json(r["json"]), opened_at=f.detected_at, finding_id=f.id,
                               severity=f.severity.value, subject=f.subject, evidence_ids=_claim_evidence(f))

    def _loops(self, t: datetime) -> list[Loop]:
        self._sync_loops()
        live = {f.id: f for f in self._findings_as_of(t)}
        active = {i for i, f in live.items() if not f.resolved}
        verified = [f for f in live.values() if f.code == FindingCode.verified_match]
        answers = self.store.change_answers(t)
        ends = {}
        for r in self.store.conn.execute("SELECT ref_id, MIN(sim_time) s FROM changes WHERE kind IN "
                                         "('finding_superseded','finding_resolved') AND sim_time <= ? GROUP BY ref_id", (iso(t),)):
            ends[r["ref_id"]] = from_iso(r["s"])
        evs: dict[str, list[LoopEvent]] = {}
        for r in self.store.conn.execute("SELECT * FROM loop_events WHERE at <= ? ORDER BY at, rowid", (iso(t),)):
            evs.setdefault(r["loop_id"], []).append(LoopEvent(status=r["status"], by_role=r["by_role"], note=r["note"],
                                                              at=from_iso(r["at"])))
        changes = None
        out = []
        for r in self.store.conn.execute("SELECT * FROM loops WHERE opened_at <= ? ORDER BY opened_at, id", (iso(t),)):
            m = json.loads(r["json"])
            if "source" in m:
                continue  # a ticket (strata/tickets.py) shares this table; tickets have their own view
            if r["change_id"] and r["change_id"] not in answers:
                continue  # answered later than t
            status, note, updated, closed_at, reason = "draft", None, from_iso(r["opened_at"]), None, None
            for e in evs.get(r["id"], []):
                updated = e.at
                if e.status == "replied":
                    note = e.note
                    continue
                status = e.status
                if e.status in ("done", "closed"):
                    closed_at, reason = e.at, (e.note or f"marked {e.status} by the {(e.by_role or '').replace('_', ' ')}")
            if status in OPEN:
                if r["finding_id"] and r["finding_id"] not in active:
                    status, closed_at = "closed", ends.get(r["finding_id"], t)
                    reason = "The issue no longer shows: the records and the site agree now."
                elif r["change_id"] and m["kind"] in ("notify", "hold_install"):
                    if changes is None:
                        changes = {c.id: c for c in self._changes(t)}
                    c = changes.get(r["change_id"])
                    want = (c.to_room if c and c.status == "approved" else c.from_room if c else None)
                    eq = c.subject.id if c and c.subject else None
                    hit = [f for f in verified if want and f.subject and f.subject.id == eq and f.location
                           and f.location.id == f"room:{want}"]
                    if hit:
                        status, closed_at = "closed", max(min(f.detected_at for f in hit), from_iso(r["opened_at"]))
                        reason = f"A capture verified it in {want}."
            opened = from_iso(r["opened_at"])
            end = closed_at or t
            age = round(max(0.0, (end - opened).total_seconds() / 86400), 1)
            sev = m.get("severity") or "medium"
            thr = config.ESCALATE_CRITICAL_DAYS if sev == "critical" else config.ESCALATE_OTHER_DAYS
            from strata.schema import EntityRef
            out.append(Loop(id=r["id"], action_id=r["action_id"], kind=m["kind"], title=m["title"], body=m["body"],
                            owner_role=r["owner_role"], status=status, opened_at=opened, updated_at=updated,
                            closed_at=closed_at, close_reason=reason, age_days=age,
                            escalated=status in OPEN and age > thr, severity=Severity(sev),
                            finding_id=r["finding_id"], change_id=r["change_id"],
                            subject=EntityRef.model_validate(m["subject"]) if m.get("subject") else None,
                            last_note=note, events=evs.get(r["id"], []), evidence_ids=m.get("evidence_ids") or []))
        return out

    def list_loops(self, role: str | None = None, status: str | None = "open", as_of: datetime | None = None) -> Envelope:
        t0 = self._start()
        t = self._t(as_of) or self.now
        if role and role not in ROLES:
            return self._error("list_loops", t0, f"Unknown role '{role}'. Roles: {', '.join(ROLES)}.", Status.no_match)
        with self._lock:
            rows = self._loops(t)
        if role:
            rows = [x for x in rows if x.owner_role == role]
        if status == "open":
            rows = [x for x in rows if x.status in OPEN]
        elif status and status != "all":
            rows = [x for x in rows if x.status == status]
        rows.sort(key=lambda x: (not x.escalated, SEV_RANK[x.severity.value], -x.age_days))
        esc = sum(1 for x in rows if x.escalated)
        oldest = max((x.age_days for x in rows if x.status in OPEN), default=0)
        summary = (f"{len(rows)} loop(s)" + (f" for the {role.replace('_', ' ')}" if role else "")
                   + (f", oldest open {oldest:g} day(s)" if rows else "") + (f", {esc} overdue" if esc else "") + ".")
        return self._env("list_loops", t0, summary=summary, as_of=t, timeline=[x.model_dump(mode="json") for x in rows],
                         extra_evidence=[e for x in rows for e in x.evidence_ids], status=Status.ok,
                         needs_human=False, confidence=1.0)

    def update_loop(self, loop_id: str, action: str, by_role: str, note: str | None = None,
                    at: datetime | None = None) -> Envelope:
        t0 = self._start()
        if action not in LOOP_ACTIONS:
            return self._error("update_loop", t0, f"Unknown action '{action}'. Use one of {', '.join(LOOP_ACTIONS)}.")
        if by_role not in ROLES:
            return self._error("update_loop", t0, f"Unknown role '{by_role}'. Roles: {', '.join(ROLES)}.")
        with self._lock:
            now = self.now
            t = min(self._t(at) or now, now)
            self._sync_loops()
            lid = loop_id if loop_id.startswith("lp_") else self._loop_id(loop_id)
            loop = next((x for x in self._loops(now) if x.id == lid), None)
            if loop is None:
                return self._error("update_loop", t0, f"No loop {loop_id}.", Status.no_match)
            t = max(t, loop.opened_at)
            if action in ("send", "close") and by_role != "project_manager":
                return self._error("update_loop", t0, f"Only the project_manager can {action} a loop. Nothing changed.")
            if action in ("acknowledge", "reply", "done") and by_role not in (loop.owner_role, "project_manager"):
                return self._error("update_loop", t0, f"This loop belongs to the {loop.owner_role}. Nothing changed.")
            if action == "reply" and not (note or "").strip():
                return self._error("update_loop", t0, "A reply needs a short note.")
            status = {"send": "sent", "acknowledge": "acknowledged", "reply": "replied", "done": "done",
                      "close": "closed"}[action]
            already = any(e.status == status and e.by_role == by_role and (e.note or None) == (note or None)
                          for e in loop.events) or (action == "send" and loop.status != "draft"
                                                    and any(e.status == "sent" for e in loop.events))
            if not already:
                if loop.status in ("done", "closed"):
                    return self._error("update_loop", t0, f"This loop is already {loop.status}"
                                       + (f" ({loop.close_reason})" if loop.close_reason else "") + ".")
                if action in ("acknowledge", "reply", "done") and loop.status == "draft":
                    return self._error("update_loop", t0, "This draft has not been sent yet; the project manager sends it first.")
                with self.store:
                    self._event(lid, status, by_role, note, t)
                    if action == "send":
                        self._notify(loop.owner_role, "loop_sent", loop.title, loop.body, t, loop_id=lid,
                                     finding_id=loop.finding_id, change_id=loop.change_id,
                                     evidence_ids=loop.evidence_ids[:2])
                    else:
                        who = by_role.replace("_", " ")
                        self._notify("project_manager", "loop_update", f"{loop.title}: {status} by the {who}",
                                     note or f"The {who} marked it {status}.", t, loop_id=lid,
                                     finding_id=loop.finding_id, change_id=loop.change_id)
            loop = next(x for x in self._loops(now) if x.id == lid)
            return self._env("update_loop", t0, summary=("Already recorded; nothing changed. " if already else "")
                             + f"{loop.title}: {loop.status}.", timeline=[loop.model_dump(mode="json")],
                             extra_evidence=loop.evidence_ids, status=Status.ok, needs_human=False, confidence=1.0)

    # ================================================================ notifications
    def _notify(self, role: str, kind: str, title: str, body: str, at: datetime, **refs) -> None:
        parts = (role, kind, title, refs.get("change_id"), refs.get("loop_id"), refs.get("finding_id"))
        nid = "nt_" + short_hash(*parts, *((refs["ticket_id"],) if refs.get("ticket_id") else ()), n=14)
        n = Notification(id=nid, role=role, kind=kind, title=title, body=body, created_at=at, **refs)
        self.store.conn.execute("INSERT OR IGNORE INTO notifications VALUES(?,?,?,?,NULL)",
                                (nid, role, iso(at), n.model_dump_json()))

    def _sync_notifications(self) -> None:
        """Changes that needed approval and critical findings, as inbox items at the time they happened."""
        with self.store:
            answers = self.store.change_answers()
            for c in self._changes(self.now):  # every change was pending when it was said
                if c.action == "restore" and (answers.get(c.id) or {}).get("payload", {}).get("pick"):
                    continue  # only listed because a pick settled it; nobody is asked again
                self._notify("project_manager", "approval_needed", f"Approve or reject: {c.plain.rstrip('.')}",
                             f"{self._said(c)}: \"{c.quote}\".", c.said_at, change_id=c.id,
                             evidence_ids=c.evidence_ids[:2])
            for f in self.store.findings(states=None):
                if f.severity != Severity.critical:
                    continue
                roles = ["project_manager"] + (["superintendent"] if f.code == FindingCode.done_against_rejected_change else [])
                for role in roles:
                    self._notify(role, "critical_finding", f"Critical: {plain_finding(f)}", f.explanation, f.detected_at,
                                 finding_id=f.id, evidence_ids=_claim_evidence(f)[:2])

    def notifications(self, role: str, as_of: datetime | None = None, unread_only: bool = False,
                      limit: int = 50) -> Envelope:
        t0 = self._start()
        if role not in ROLES:
            return self._error("notifications", t0, f"Unknown role '{role}'. Roles: {', '.join(ROLES)}.", Status.no_match)
        t = self._t(as_of) or self.now
        with self._lock:
            self._sync_notifications()
            rows = self.store.conn.execute("SELECT json, read_at FROM notifications WHERE role=? AND created_at <= ? "
                                           "ORDER BY created_at DESC, id", (role, iso(t))).fetchall()
        items = [Notification.model_validate_json(r["json"]).model_copy(update={"read": r["read_at"] is not None})
                 for r in rows]
        if unread_only:
            items = [n for n in items if not n.read]
        unread = sum(1 for n in items if not n.read)
        items = items[:limit]
        return self._env("notifications", t0, summary=f"{unread} unread of {len(items)} for the {role.replace('_', ' ')}.",
                         as_of=t, timeline=[n.model_dump(mode="json") for n in items],
                         extra_evidence=[e for n in items for e in n.evidence_ids], status=Status.ok,
                         needs_human=False, confidence=1.0)

    def mark_notifications_read(self, role: str, ids: list[str] | None = None) -> Envelope:
        t0 = self._start()
        if role not in ROLES:
            return self._error("mark_notifications_read", t0, f"Unknown role '{role}'.", Status.no_match)
        with self._lock:
            q, args = "UPDATE notifications SET read_at=? WHERE role=? AND read_at IS NULL", [iso(self.now), role]
            if ids:
                q += f" AND id IN ({','.join('?' * len(ids))})"
                args += list(ids)
            with self.store:
                n = self.store.conn.execute(q, args).rowcount
        return self._env("mark_notifications_read", t0, summary=f"{n} notification(s) marked read.",
                         timeline=[{"marked": n}], status=Status.ok, needs_human=False, confidence=1.0)

    # ================================================================ morning brief
    def morning_brief(self, date: str | None = None, as_of: datetime | None = None) -> Envelope:
        t0 = self._start()
        tz = self._tz()
        now = self.now
        cut = self._t(as_of)
        if date:
            try:
                d = datetime.fromisoformat(str(date)[:10]).date()
            except ValueError:
                return self._error("morning_brief", t0, f"ValueError: '{date}' is not a date (YYYY-MM-DD).")
        else:
            d = (cut or now).astimezone(tz).date()
        start = datetime(d.year, d.month, d.day, tzinfo=tz).astimezone(timezone.utc)
        end = min(start + timedelta(days=1), cut or now, now)
        if start > now:
            return self._error("morning_brief", t0, f"Nothing is known for {d.isoformat()} yet.", Status.no_match)
        with self._lock:
            found = []
            for em in engine.evaluate(self.store, end, self.info.timezone):
                f = em.finding
                stored = self.store.get_finding(f.id)
                caps = [self.store.get_node(f"cap:{c}") for c in em.capture_ids]
                det = stored.detected_at if stored else min((c.recorded_at for c in caps if c), default=end)
                meta = self.store.finding_meta(f.id) or {}
                res = meta.get("resolution") or {}
                resolved = bool(stored and stored.resolved and (res.get("at") is None or res["at"] <= iso(end)))
                found.append(f.model_copy(update={"detected_at": det, "resolved": resolved}))
            changes = [c for c in self._changes(end) if c.status == "pending"]
            loops = [x for x in self._loops(end) if x.status in OPEN]
        window = [f for f in found if start <= f.detected_at < end and not f.resolved]
        rank = lambda f: (SEV_RANK[f.severity.value], -f.confidence, f.title)  # noqa: E731
        new = sorted((f for f in window if f.code not in DELIVERY_CODES
                      and f.code not in (FindingCode.verified_match, FindingCode.located)), key=rank)
        deliveries = sorted((f for f in window if f.code in DELIVERY_CODES), key=rank)
        verified = sorted((f for f in window if f.code == FindingCode.verified_match), key=lambda f: f.title)
        lines: list[BriefLine] = []
        seen: set[str] = set()

        def add(section, f: Finding, prefix=""):
            text = prefix + plain_finding(f)
            if (section, text) in seen:
                return
            seen.add((section, text))
            lines.append(BriefLine(section=section, text=("Critical: " if f.severity == Severity.critical else "") + text,
                                   severity=f.severity, finding_id=f.id,
                                   entity_ids=[x.id for x in (f.subject, f.location) if x], evidence_ids=_claim_evidence(f)))
        for f in new:
            add("new", f)
        for c in changes:
            lines.append(BriefLine(section="approvals", text=f"{c.plain} {self._said(c)}.", change_id=c.id,
                                   entity_ids=[c.subject.id] if c.subject else [], evidence_ids=c.evidence_ids))
        for f in deliveries:
            add("deliveries", f)
        for f in verified:
            add("verified", f)
        esc = [x for x in loops if x.escalated]
        drafts = [x for x in loops if x.status == "draft"]
        if loops:
            oldest = max(loops, key=lambda x: x.age_days)
            lines.append(BriefLine(section="loops", text=f"{len(loops)} follow-up(s) are open; the oldest has waited "
                                   f"{oldest.age_days:g} day(s)." + (f" {len(drafts)} are drafts waiting for you to send."
                                                                     if drafts else ""),
                                   loop_id=oldest.id, finding_id=oldest.finding_id, change_id=oldest.change_id,
                                   evidence_ids=oldest.evidence_ids))
            for x in sorted(esc, key=lambda x: (SEV_RANK[x.severity.value], -x.age_days))[:3]:
                lines.append(BriefLine(section="loops", severity=x.severity, loop_id=x.id, finding_id=x.finding_id,
                                       change_id=x.change_id, evidence_ids=x.evidence_ids,
                                       text=f"Overdue: {x.title} ({x.owner_role.replace('_', ' ')}, {x.age_days:g} days, {x.status})."))
        loc = start.astimezone(tz)
        head = (f"{loc.strftime('%a')} {self._day(start)}: {len(new)} new issue(s), {len(changes)} change(s) waiting "
                f"for your approval, {len(loops)} open follow-up(s)" + (f" ({len(esc)} overdue)" if esc else "")
                + (f", {len(deliveries)} delivery problem(s)" if deliveries else "") + (f", {len(verified)} verified" if verified else "") + ".")
        return self._env("morning_brief", t0, summary=head, as_of=end, findings=new + deliveries + verified,
                         actions=[], timeline=[x.model_dump(mode="json") for x in lines],
                         extra_evidence=[e for x in lines for e in x.evidence_ids], status=Status.ok,
                         needs_human=False, confidence=1.0)

    # ================================================================ demo reset
    def reset_workflow(self) -> Envelope:
        t0 = self._start()
        with self._lock:
            with self.store:
                for tbl in ("change_answers", "loops", "loop_events", "notifications", "step_proofs",
                            "promise_confirms"):
                    self.store.conn.execute(f"DELETE FROM {tbl}")
                self.store.conn.execute("DELETE FROM actions WHERE finding_id LIKE 'chg_%'")
                self.store.set_meta("deps_lookahead_through", "")
            engine.run(self.store, self.now, self.info.timezone)
            self._sync_tickets(self.now)  # tickets come back as fresh drafts (auto-assigned kinds re-assigned)
        return self._env("reset_workflow", t0, summary="Approvals, tickets, loops and notifications cleared.", status=Status.ok,
                         needs_human=False, confidence=1.0)
