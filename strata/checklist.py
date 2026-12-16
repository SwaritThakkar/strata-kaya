"""Checklist: an approved change cascades into one child ticket per affected role, and every child's state rolls
up to the project manager in-app (internal/plans/11_four_tabs.md §1).

The parent is the change itself (ChangeRequest id); children are ordinary tickets (kind "checklist", source "change",
source_id = the change id) so the existing engine handles ack windows, the ladder, proof and the two-person rule.
Mixed into `Strata` before WorkflowMixin / DepsMixin / TicketMixin.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from strata import config
from strata.graph.util import from_iso, iso
from strata.schema import ROLES, TICKET_OPEN, Envelope, Party, ProofSpec, Severity, Status, Ticket

KIND = "checklist"
SKIP_ROLES = ("project_manager", "project_engineer")  # the PM approves; the PE already has the record loops
DONE = ("verified", "closed")


def _who(role: str) -> str:
    return role.replace("_", " ")


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


class ChecklistMixin:
    # ------------------------------------------------------------ the cascade source
    def _approved_changes(self, t: datetime) -> list:
        n = self.store.conn.execute("SELECT COUNT(*) FROM change_answers WHERE verdict='approved' AND at <= ?",
                                    (iso(t),)).fetchone()[0]
        if not n:
            return []
        cache = self.__dict__.setdefault("_cl_cache", {})
        key = (iso(t), n, self.store.conn.execute("SELECT COUNT(*) FROM changes").fetchone()[0])
        if key not in cache:
            cache.clear()
            cache[key] = [c for c in self._changes(t) if c.status == "approved" and c.subject and c.answered_at
                          and c.answered_at <= t]
        return cache[key]

    def _cascade_items(self, c) -> list[tuple[str, str, ProofSpec, datetime | None, str | None]]:
        """(role, what to do, proof, need_by, basis) per affected role: whoever owned X, whoever does Y, and
        whoever is downstream in the dependency chain (gate sign-offs excluded: a person signs those)."""
        tag = c.subject.tag or c.subject.label
        g = self._deps(c.answered_at)
        steps = sorted((s for s in g.steps.values() if s.eq_id == c.subject.id), key=lambda s: s.order_key)
        set_step = next((s for s in steps if s.name == "set"), None)
        set_by = self._local(set_step.start, config.WORK_START) if set_step and set_step.start else None
        basis = f"{set_step.label} on {set_step.start:%a} {set_step.start.day} {set_step.start:%b}" \
            if set_by else None
        moving = c.action in ("move", "restore") and c.to_room
        out: list = []
        if c.from_room or not moving:
            what = (f"Clear {tag} out of the plan for {c.from_room}; it now goes to {c.to_room}" if moving else
                    f"Stop work on {tag}: {c.plain.rstrip('.').lower()}")
            out.append(("superintendent", what, ProofSpec(kind="confirm", tag=tag, text=f"Confirm: {what}."),
                        set_by, basis))
        if c.action == "cancel":
            what = f"Send {tag} back to the vendor; do not set it"
            out.append(("receiving_clerk", what, ProofSpec(kind="confirm", tag=tag, text=f"Confirm: {what}."),
                        None, None))
        started = set_step is None
        for s in steps:
            started = started or s.name == "set"
            if not started or s.itp == "gate" or s.owner_role in SKIP_ROLES or any(o[0] == s.owner_role for o in out):
                continue
            if g.state(s.id).state == "done":
                continue
            need = self._local(s.start, config.WORK_START) if s.start else set_by
            why = f"{s.label} on {s.start:%a} {s.start.day} {s.start:%b}" if s.start else basis
            if moving and s.name == "set":
                what, proof = f"Set {tag} in {c.to_room}", s.proof
            elif moving:
                word = {"anchored": "anchoring", "inspected_L2": "L2 inspection", "connected": "connection",
                        "tested": "testing"}.get(s.name, s.name.replace("_", " "))
                what = f"Re-plan your {word} of {tag} for {c.to_room}"
                proof = ProofSpec(kind="confirm", tag=tag, text=f"Confirm: {what}.")
            else:
                what = f"Drop your {s.name.replace('_', ' ')} of {tag}: {c.plain.rstrip('.').lower()}"
                proof = ProofSpec(kind="confirm", tag=tag, text=f"Confirm: {what}.")
            out.append((s.owner_role, what, proof, need, why))
        return out

    def _cascade_source(self, t: datetime) -> list[Ticket]:
        out = []
        for c in self._approved_changes(t):
            for role, what, proof, need_by, basis in self._cascade_items(c):
                ver = "project_manager" if role == "superintendent" else "superintendent"
                out.append(Ticket(
                    id=self._ticket_id("change", c.id, role), kind=KIND, source="change", source_id=c.id,
                    title=what, body=f"Approved by the project manager: {c.plain} {self._said(c)}.",
                    subject=c.subject, room_id=c.to_room, doer=Party(role=role), accountable="project_manager",
                    verifier_role=ver, proof=proof, need_by=need_by, need_by_basis=basis, opened_at=c.answered_at,
                    updated_at=c.answered_at, severity=Severity.high, evidence_ids=c.evidence_ids[:4]))
        return out

    # ------------------------------------------------------------ engine hooks
    def _ticket_need_by(self, tk: Ticket, t: datetime):
        if tk.kind == KIND:
            return tk.need_by, tk.need_by_basis
        return super()._ticket_need_by(tk, t)

    def _action_notify(self, tk: Ticket, action: str, by_role: str, note: str | None, t: datetime) -> None:
        if tk.kind != KIND:
            return super()._action_notify(tk, action, by_role, note, t)
        if action == "verify":  # the doer hears it; the PM gets the roll-up instead of a second "Verified"
            self._ticket_notify(tk.doer.role, "ticket_verified", tk, t, False, title=f"Verified: {tk.title}",
                                body=f"Accepted by the {_who(by_role)}.")
            return
        super()._action_notify(tk, action, by_role, note, t)
        if action in ("ack", "start", "submit_proof") and by_role == tk.doer.role:
            verb = {"ack": "acknowledged", "start": "started", "submit_proof": "marked done"}[action]
            self._ticket_notify(tk.accountable, f"checklist_{'acked' if action == 'ack' else 'progress'}", tk, t,
                                False, title=f"{_cap(_who(by_role))} {verb}: {tk.title}",
                                body=note or f"{_cap(_who(by_role))} {verb} it.")

    def _tickets(self, t: datetime, write: bool = True) -> list[Ticket]:
        rows = super()._tickets(t, write)
        if write:
            self._rollup_notify(rows, t)
        return rows

    def _rollup_notify(self, rows: list[Ticket], t: datetime) -> None:
        kids: dict[str, list[Ticket]] = {}
        for x in rows:
            if x.kind == KIND:
                kids.setdefault(x.source_id, []).append(x)
        if not kids:
            return
        tz = self._tz()
        with self.store:
            for cid, ks in kids.items():
                for k in ks:
                    if k.state in TICKET_OPEN and k.state != "proof_submitted" and k.need_by and t > k.need_by:
                        d = k.need_by.astimezone(tz)
                        self._ticket_notify(k.accountable, "checklist_late", k, k.need_by, True,
                                            title=f"{_cap(_who(k.doer.role))} late on: {k.title}",
                                            body=f"Needed by {d:%a} {d.day} {d:%b} {d:%H:%M}"
                                                 + (f" because {k.need_by_basis}" if k.need_by_basis else "") + ".")
                if all(k.state in DONE for k in ks):
                    at = max((k.verified_at or k.closed_at or k.updated_at) for k in ks)
                    k0 = ks[0]
                    self._notify(k0.accountable, "checklist_closed",
                                 f"All {len(ks)} done, change closed: {k0.body.split(': ', 1)[-1].split('.')[0]}",
                                 "Every role on the checklist is done and checked.", at, change_id=cid)

    # ------------------------------------------------------------ can't do
    def ticket_action(self, ticket_id: str, action: str, by_role: str, note: str | None = None,
                      capture_id: str | None = None, option_id: str | None = None,
                      at: datetime | str | None = None) -> Envelope:
        if action != "cant_do":
            return super().ticket_action(ticket_id, action, by_role, note=note, capture_id=capture_id,
                                         option_id=option_id, at=at)
        t0 = self._start()
        tool = "ticket_action"
        if by_role not in ROLES:
            return self._error(tool, t0, f"Unknown role '{by_role}'. Roles: {', '.join(ROLES)}.")
        with self._lock:
            now = self.now
            t = min(self._t(at) or now, now)
            tk = next((x for x in self._tickets(now) if x.id == ticket_id), None)
            if tk is None:
                return self._error(tool, t0, f"No ticket {ticket_id}.", Status.no_match)
            if by_role != tk.doer.role:
                return self._error(tool, t0, f"Only the {_who(tk.doer.role)} can say they can't do it. Nothing changed.")
            if not (note or "").strip():
                return self._error(tool, t0, "Say why it can't be done: a short reason goes back to the "
                                   f"{_who(tk.accountable)}. Nothing changed.")
            if tk.state not in TICKET_OPEN or tk.state == "proof_submitted":
                return self._error(tool, t0, f"Can't do that: the ticket is {tk.state.replace('_', ' ')}. Nothing changed.")
            t = max(t, tk.opened_at)
            with self.store:
                new = self._ticket_event(tk.id, "cant_do", by_role, note.strip(), t)
                if new:
                    self._ticket_notify(tk.accountable, "checklist_cant_do", tk, t, True,
                                        title=f"{_cap(_who(by_role))} can't do: {tk.title}",
                                        body=f"The {_who(by_role)} says: {note.strip()}")
            tk = next(x for x in self._tickets(t) if x.id == ticket_id)
        return self._env(tool, t0, summary=("" if new else "Already recorded; nothing changed. ")
                         + f"Back to the {_who(tk.accountable)} with the reason: {note.strip()}", as_of=t,
                         entities=[tk.subject] if tk.subject else [], timeline=[tk.model_dump(mode="json")],
                         extra_evidence=tk.evidence_ids, status=Status.ok, needs_human=False, confidence=1.0)

    # ------------------------------------------------------------ views
    @staticmethod
    def _child_status(k: Ticket, t: datetime) -> tuple[str, str | None]:
        """One word for the roll-up, plus the can't-do reason if that is the latest word from the doer."""
        last = next((e for e in reversed(k.events) if e.by_role == k.doer.role or e.status == "verified"), None)
        if k.state in DONE:
            return "done", None
        if k.state == "superseded":
            return "superseded", None
        if last is not None and last.status == "cant_do":
            return "cant_do", last.note
        if k.state == "proof_submitted":
            return "to_check", None
        if k.need_by and t > k.need_by:
            return "late", None
        if k.state == "assigned" and k.ack_by and t > k.ack_by:
            return "never_acked", None
        if k.state == "assigned":
            return "told", None
        return "acked", None

    def _item(self, k: Ticket, t: datetime) -> dict:
        st, why = self._child_status(k, t)
        late_h = round((t - k.need_by).total_seconds() / 3600) if st == "late" and k.need_by else None
        return {"kind": "item", "ticket_id": k.id, "role": k.doer.role, "title": k.title, "status": st,
                "state": k.state, "note": why, "late_hours": late_h, "need_by": k.need_by.isoformat() if k.need_by
                else None, "need_by_basis": k.need_by_basis, "proof": k.proof.model_dump(mode="json"),
                "verifier_role": k.verifier_role, "source": k.source, "source_id": k.source_id,
                "tag": k.subject.tag if k.subject else None, "interrupt": k.interrupt}

    def _change_row(self, cid: str, ks: list[Ticket], t: datetime, plain: str | None) -> dict:
        items = [self._item(k, t) for k in sorted(ks, key=lambda k: (k.need_by or t + timedelta(days=999), k.id))]
        by = lambda s: [i["role"] for i in items if i["status"] == s]  # noqa: E731
        return {"kind": "change", "change_id": cid, "title": plain or ks[0].body, "subject": ks[0].subject.model_dump(
                mode="json") if ks[0].subject else None, "answered_at": ks[0].opened_at.isoformat(),
                "total": len(items), "done": len(by("done")), "late": by("late"), "never_acked": by("never_acked"),
                "cant_do": [{"role": i["role"], "note": i["note"]} for i in items if i["status"] == "cant_do"],
                "closed": all(i["status"] == "done" for i in items), "children": items}

    def _cascades(self, t: datetime) -> list[dict]:
        rows = self._tickets(t)
        plain = {c.id: c.plain for c in self._approved_changes(t)}
        kids: dict[str, list[Ticket]] = {}
        for x in rows:
            if x.kind == KIND:
                kids.setdefault(x.source_id, []).append(x)
        out = [self._change_row(cid, ks, t, plain.get(cid)) for cid, ks in kids.items()]
        out.sort(key=lambda r: (r["closed"], r["answered_at"]), reverse=False)
        return out

    def change_cascade(self, change_id: str, as_of: datetime | str | None = None) -> Envelope:
        t0 = self._start()
        t = self._t(as_of) or self.now
        with self._lock:
            row = next((r for r in self._cascades(t) if r["change_id"] == change_id), None)
        if row is None:
            return self._error("change_cascade", t0, f"No approved change {change_id} with a checklist as of "
                               f"{t.isoformat()}.", Status.no_match)
        return self._env("change_cascade", t0, summary=self._row_line(row), as_of=t, timeline=[row],
                         entities=[], status=Status.ok, needs_human=False, confidence=1.0)

    @staticmethod
    def _row_line(r: dict) -> str:
        if r["closed"]:
            return f"{r['title']} All {r['total']} done, change closed."
        bits = [f"{r['done']} of {r['total']} done"]
        if r["late"]:
            bits.append("late: " + ", ".join(_who(x) for x in r["late"]))
        if r["never_acked"]:
            bits.append("never acknowledged: " + ", ".join(_who(x) for x in r["never_acked"]))
        if r["cant_do"]:
            bits.append("can't do: " + "; ".join(f"{_who(x['role'])} ({x['note']})" for x in r["cant_do"]))
        return f"{r['title']} " + ", ".join(bits) + "."

    def checklist(self, role: str, date: str | None = None, as_of: datetime | str | None = None) -> Envelope:
        """Role view: open items where the role is the doer, by need-by. The project manager also gets the
        changes in flight (one `change` row per approved change, with its children)."""
        t0 = self._start()
        if role not in ROLES:
            return self._error("checklist", t0, f"Unknown role '{role}'. Roles: {', '.join(ROLES)}.", Status.no_match)
        t = self._t(as_of) or self.now
        end = None
        if date:
            try:
                d = datetime.fromisoformat(str(date)[:10]).date()
            except ValueError:
                return self._error("checklist", t0, f"date must be YYYY-MM-DD, got '{date}'.")
            end = self._local(d + timedelta(days=1), "00:00")
        with self._lock:
            rows = self._tickets(t)
            mine = [x for x in rows if x.doer.role == role and x.state in TICKET_OPEN and x.state != "draft"
                    and (end is None or x.need_by is None or x.need_by < end)]
            mine.sort(key=lambda x: (x.need_by is None, x.need_by or t, not x.interrupt, x.id))
            items = [self._item(x, t) for x in mine]
            changes = self._cascades(t) if role == "project_manager" else []
        late = sum(i["status"] == "late" for i in items)
        summary = (f"{len(items)} item(s) on the {_who(role)}'s checklist" + (f", {late} late" if late else "") + "."
                   + (f" {sum(not r['closed'] for r in changes)} change(s) in flight." if changes else ""))
        return self._env("checklist", t0, summary=summary, as_of=t, timeline=changes + items,
                         status=Status.ok, needs_human=False, confidence=1.0)
