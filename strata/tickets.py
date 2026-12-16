"""The ticket engine (B1). One engine every feature uses: findings, changes, dependencies, conflicts and promises all
open tickets here.

A ticket has a doer and an accountable role, a typed proof, a need-by date, an ack window, two-person verification
(the doer can never verify their own work), one parent ticket per root cause, reopen on a contradicting capture, an
escalation ladder and the alert-fatigue rule.

Storage: the `loops` table (its json column carries the ticket's static fields and a "source" key, which is how the
legacy loop view tells them apart) and `loop_events`. A ticket's state is folded as of time t from its events plus the
graph, so replay and the time slider stay exact. Strata never sends anything: notifications are in-app only.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import datetime, time, timedelta, timezone

from strata import config
from strata.graph.util import from_iso, iso, short_hash
from strata.schema import (
    ROLES, TICKET_OPEN, DecisionSource, DraftAction, EdgeType, Envelope, Finding, FindingCode, LoopEvent, Node,
    OptionImpact, Party, Precheck, ProofSpec, Severity, Status, Ticket, TicketOption,
)

SEV_RANK = {"critical": 0, "high": 1, "medium": 2, "info": 3}
PHOTO_KINDS = ("photo_serial_room", "photo_room")
DOC_CAPTURE_KINDS = ("slip", "document", "whiteboard")

# finding code -> (ticket kind, doer, accountable, verifier, proof kind, report type). The doer is never the verifier.
FINDING_TICKETS: dict[FindingCode, tuple[str, str, str, str, str, str | None]] = {
    FindingCode.wrong_location: ("fix", "rigging_crew", "superintendent", "superintendent", "photo_serial_room", None),
    FindingCode.area_not_ready: ("prerequisite", "superintendent", "project_manager", "project_manager", "photo_room",
                                 None),
    FindingCode.stale_record: ("records", "project_engineer", "superintendent", "superintendent", "photo_room", None),
    FindingCode.spec_mismatch: ("fix", "project_engineer", "project_manager", "project_manager", "document_report",
                                "manufacturer spec confirmation"),
    FindingCode.install_before_approval: ("fix", "project_engineer", "project_manager", "project_manager",
                                          "document_report", "approved submittal"),
    FindingCode.damaged_on_arrival: ("fix", "receiving_clerk", "superintendent", "superintendent", "document_report",
                                     "damage inspection report"),
    FindingCode.short_shipment: ("records", "receiving_clerk", "project_engineer", "project_engineer",
                                 "document_report", "corrected packing slip"),
    FindingCode.over_shipment: ("records", "receiving_clerk", "project_engineer", "project_engineer",
                                "document_report", "corrected packing slip"),
    FindingCode.ambiguous_identity: ("proof_request", "superintendent", "project_engineer", "project_engineer",
                                     "photo_room", None),
}
LADDER = ("superintendent", "project_manager")  # level 1, level 2 (the doer is level 0)

# wrong-room install (B3)
STAGING_KINDS = ("warehouse", "laydown", "gate")
HOLD_ROLES = ("mechanical_foreman", "electrical_foreman")
UNDO_AFTER = {"mechanical_foreman": "drain, cut and re-pull pipe and power",
              "electrical_foreman": "de-terminate and re-pull the cables"}
STEP_WORD = {"connected": "connect", "inspected_L2": "L2 inspection", "tested": "test", "anchored": "anchor"}

# contradicting decisions (B6)
TEMPORARY = re.compile(r"\b(for now|temporar(y|ily))\b", re.I)
AUTHORITY_DEFAULT = {"cancel": "project_manager", "move": "project_manager", "restore": "project_manager",
                     "hold": "superintendent", "sequence": "superintendent", "default": "project_manager"}
AUTHORITY_ACTION = {"move": "move", "keep_as_drawn": "restore", "cancel": "cancel", "hold": "hold",
                    "approve": "restore", "release": "restore", "substitute": "move"}
VISUAL_KINDS = ("photo", "nameplate", "video")
PICKS = ("A", "B")
NEED_ENGINEER = "need_engineer"
SOURCE_WORD = {"meeting": "meeting", "voice": "voice note", "video": "site walk", "whiteboard": "whiteboard"}

# event status -> state it moves the ticket to (None = no state change)
EVENT_STATE = {"assigned": "assigned", "acknowledged": "acknowledged", "started": "in_progress",
               "submitted": "proof_submitted", "verified": "verified", "proof_rejected": "in_progress",
               "closed": "closed", "reopened": "in_progress", "option_chosen": None, "escalated": None,
               "authorized": "verified"}
ACTION_EVENT = {"assign": "assigned", "ack": "acknowledged", "start": "started", "submit_proof": "submitted",
                "verify": "verified", "reject_proof": "proof_rejected", "close_without_proof": "closed",
                "choose_option": "option_chosen", "escalate": "escalated", "reopen": "reopened", "authorize": "authorized"}
ACTION_FROM = {"assign": ("draft",), "ack": ("assigned",), "start": ("assigned", "acknowledged"),
               "submit_proof": ("assigned", "acknowledged", "in_progress"), "verify": ("proof_submitted",),
               "reject_proof": ("proof_submitted",), "close_without_proof": TICKET_OPEN, "choose_option": TICKET_OPEN,
               "escalate": TICKET_OPEN, "reopen": ("verified", "closed"), "authorize": TICKET_OPEN}


def _alnum(s: str | None) -> str:
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


def _who(role: str) -> str:
    return role.replace("_", " ")


def is_temporary(quote: str | None) -> bool:
    """Temporary staging ("for now", "temporary") is never settled as a contradiction."""
    return bool(TEMPORARY.search(quote or ""))


def wrong_room_gate(state: str | None, room_kind: str | None) -> bool:
    """A wrong-room sighting is fix work only once the unit looks installed; crated or in-transit never."""
    return state == "installed" or (state == "staged" and room_kind not in STAGING_KINDS)


def _day(t: datetime, tz) -> str:
    d = t.astimezone(tz)
    return f"{d:%a} {d.day} {d:%b}"


def _stamp(t: datetime, tz) -> str:
    d = t.astimezone(tz)
    return f"{d.day} {d:%b} {d:%H:%M}"


def _record_name(source: str) -> str:
    stem = source.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    if "/drawings/" in source:
        return f"drawing {stem}"
    return {"equipment": "equipment list", "schedule": "schedule"}.get(stem, stem.replace("_", " "))


def _claim_evidence(f: Finding) -> list[str]:
    return list(dict.fromkeys(e for c in (f.expected, f.observed, f.decision) if c for e in c.evidence_ids))


def _enc_note(note: str | None, capture_id: str | None, option_id: str | None) -> str | None:
    if capture_id is None and option_id is None:
        return note
    return json.dumps({"_t": 1, "note": note, "capture_id": capture_id, "option_id": option_id}, sort_keys=True)


def _dec_note(raw: str | None) -> tuple[str | None, str | None, str | None]:
    if raw and raw.startswith('{"_t"') or (raw or "").startswith("{") and '"_t": 1' in (raw or ""):
        try:
            d = json.loads(raw)
            return d.get("note"), d.get("capture_id"), d.get("option_id")
        except ValueError:
            pass
    return raw, None, None


class TicketMixin:
    """Mixed into `Strata`. Later blocks register extra ticket sources (deps, wrong room, court, promises) here."""

    _ticket_sources: tuple[Callable, ...] = ()  # each: (self, t) -> list[Ticket]

    # ================================================================ hooks later blocks override
    def _ticket_need_by(self, tk: Ticket, t: datetime) -> tuple[datetime | None, str | None]:
        """07:00 local on the planned date of the earliest blocked successor step (B2). None = digest only."""
        return None, None

    def _ticket_overlay(self, tk: Ticket, ctx: dict, state: str, write: bool) -> dict:
        """Derived updates from later blocks (B2: superseded, linked findings, min escalation level)."""
        return {}

    def _action_guard(self, tk: Ticket, action: str, by_role: str, t: datetime) -> str | None:
        """An extra refusal reason for an action (B2: gates), or None."""
        return None

    def _ticket_dependents(self, tk: Ticket, t: datetime) -> list[tuple[str, str]]:
        """(owner role, step title) of dependents whose prerequisites are now all verified (B2)."""
        return []

    # ================================================================ time helpers
    def _hm(self, s: str) -> time:
        h, m = s.split(":")
        return time(int(h), int(m))

    def _add_work_hours(self, start: datetime, hours: float) -> datetime:
        """start + `hours` counted only inside WORK_START..SHIFT_END local (every day; the site works weekends)."""
        tz = self._tz()
        ws, we = self._hm(config.WORK_START), self._hm(config.SHIFT_END)
        cur = start.astimezone(tz)
        left = timedelta(hours=hours)
        for _ in range(400):
            d = cur.date()
            day_s, day_e = datetime.combine(d, ws, tz), datetime.combine(d, we, tz)
            if cur < day_s:
                cur = day_s
            if cur >= day_e:
                cur = datetime.combine(d + timedelta(days=1), ws, tz)
                continue
            room = day_e - cur
            if left <= room:
                return (cur + left).astimezone(timezone.utc)
            left -= room
            cur = datetime.combine(d + timedelta(days=1), ws, tz)
        return (cur + left).astimezone(timezone.utc)

    def _next_shift_end(self, t: datetime) -> datetime:
        tz = self._tz()
        d = t.astimezone(tz).date() + timedelta(days=1)
        return datetime.combine(d, self._hm(config.SHIFT_END), tz).astimezone(timezone.utc)

    # ================================================================ ids, events, open
    @staticmethod
    def _ticket_id(source: str, source_id: str, step: str = "") -> str:
        return "tk_" + short_hash(source, source_id, step, n=14)

    def _ticket_event(self, tid: str, status: str, by_role: str | None, note: str | None, at: datetime,
                      capture_id: str | None = None, option_id: str | None = None) -> bool:
        raw = _enc_note(note, capture_id, option_id)
        eid = "le_" + short_hash(tid, status, by_role, raw or "", n=14)
        cur = self.store.conn.execute("INSERT OR IGNORE INTO loop_events VALUES(?,?,?,?,?,?)",
                                      (eid, tid, status, by_role, raw, iso(at)))
        return cur.rowcount > 0

    def _ticket_notify(self, role: str, kind: str, tk: Ticket, at: datetime, interrupt: bool, title: str | None = None,
                       body: str | None = None) -> None:
        self._notify(role, kind, title or tk.title, body or tk.body or tk.title, at, ticket_id=tk.id,
                     finding_id=tk.source_id if tk.source == "finding" else None, interrupt=interrupt,
                     evidence_ids=tk.evidence_ids[:2])

    def _open_ticket(self, tk: Ticket, at: datetime) -> str:
        meta = tk.model_dump(mode="json", exclude={"events", "state", "precheck", "escalated", "escalation_level",
                                                   "interrupt", "interrupt_reason", "verified_at", "closed_at",
                                                   "close_reason", "reopened_count", "children", "parent_id",
                                                   "chosen_option", "ack_by"})
        cur = self.store.conn.execute(
            "INSERT OR IGNORE INTO loops VALUES(?,?,?,?,?,?,?)",
            (tk.id, tk.id, tk.source_id if tk.source == "finding" else None,
             tk.source_id if tk.source == "change" else None, tk.doer.role, iso(at), json.dumps(meta)))
        if cur.rowcount and tk.kind in config.AUTO_ASSIGN_KINDS:
            self._ticket_event(tk.id, "assigned", None, "assigned automatically", at)
            if tk.kind == "pick":
                self._ticket_notify(tk.doer.role, "pick_needed", tk, at, self._interrupt(tk, at)[0],
                                    title=f"Pick one: {tk.title}")
            else:
                self._ticket_notify(tk.doer.role, "ticket_assigned", tk, at, self._interrupt(tk, at)[0])
        if cur.rowcount and self._is_wrong_room(tk):
            self._hold_notices(tk, at)
        return tk.id

    # ================================================================ sources
    def _planned_room(self, eq_id: str) -> str | None:
        for e in self.store.edges(type=EdgeType.specified_at, src=eq_id):
            return e.dst.removeprefix("room:")
        return None

    def _finding_caps(self, fid: str) -> list[str]:
        return [r[0] for r in self.store.conn.execute(
            "SELECT capture_id FROM finding_captures WHERE finding_id=?", (fid,))]

    def _first_serial(self, f: Finding) -> str | None:
        if not f.subject:
            return None
        caps = set(self._finding_caps(f.id))
        for e in self.store.edges(type=EdgeType.depicts, dst=f.subject.id):
            n = self.store.get_node(e.src)
            if n and n.props.get("capture_id") in caps and n.props.get("serial"):
                return n.props["serial"]
        return None

    def _finding_ticket(self, f: Finding) -> Ticket | None:
        spec = FINDING_TICKETS.get(f.code)
        if spec is None:
            return None
        kind, doer, acc, ver, pkind, report = spec
        tag = (f.subject.tag or f.subject.label) if f.subject else None
        loc = f.location.id.removeprefix("room:") if f.location and f.location.id.startswith("room:") else None
        room = None
        if pkind in PHOTO_KINDS:
            if f.code == FindingCode.area_not_ready or not f.subject:
                room = loc
            else:
                room = ((f.expected.values.get("room") if f.expected else None)
                        or self._planned_room(f.subject.id))
        serial = self._first_serial(f) if pkind == "photo_serial_room" else None
        what = tag or "it"
        if pkind == "photo_serial_room":
            text = f"Photo of {what} in {room}" + (f" showing serial {serial}" if serial else "") + "."
        elif pkind == "photo_room":
            text = f"Photo of {what} in {room}." if room else "Photo that identifies the item and the room."
        else:
            text = f"Upload the {report}" + (f" for {tag}" if tag else "") + "."
        proof = ProofSpec(kind=pkind, tag=tag, room_id=room, serial=serial, finding_id=f.id, report_type=report,
                          states=["installed"] if pkind in PHOTO_KINDS and f.subject else [], text=text)
        return Ticket(id=self._ticket_id("finding", f.id), kind=kind, source="finding", source_id=f.id, title=f.title,
                      body=f.explanation, subject=f.subject, room_id=room or loc, doer=Party(role=doer),
                      accountable=acc, verifier_role=ver, proof=proof, opened_at=f.detected_at,
                      updated_at=f.detected_at, severity=f.severity, evidence_ids=_claim_evidence(f),
                      drafts=self.store.actions_for(f.action_ids))

    # ================================================================ contradicting decisions (B6)
    def _authority(self) -> dict:
        path = self.project_dir / "planned" / "authority.json"
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            data = {}
        return {**AUTHORITY_DEFAULT, **{k: v for k, v in data.items() if v in ROLES}}

    def _authority_role(self, action: str | None) -> str:
        auth = self._authority()
        return auth.get(AUTHORITY_ACTION.get(action or "", action or ""), auth["default"])

    def _court_groups(self, findings: list[Finding]) -> list[tuple[str, str, list[Finding], list[str]]]:
        """(subject, earlier decision, conflict findings, later decisions): one pick per subject and earlier
        decision. Only CONTRADICTS pairs (no override words, so nobody knew); temporary staging never goes here."""
        groups: dict[tuple[str, str], tuple[list[Finding], list[str]]] = {}
        for f in sorted(findings, key=lambda f: (f.detected_at, f.id)):
            if f.code != FindingCode.conflicting_decisions or not f.subject:
                continue
            e = next((x for x in (self.store.get_edge(i) for i in f.edge_ids) if x and x.type == EdgeType.contradicts),
                     None)
            if e is None:
                continue
            later, earlier = self.store.get_node(e.src), self.store.get_node(e.dst)
            if later is None or earlier is None or any(is_temporary(n.props.get("quote")) for n in (later, earlier)):
                continue
            fs, ls = groups.setdefault((f.subject.id, earlier.id), ([], []))
            fs.append(f)
            if later.id not in ls:
                ls.append(later.id)
        return [(sid, eid, fs, ls) for (sid, eid), (fs, ls) in groups.items()]

    def _dec_nodes(self, ids: list[str]) -> list[Node]:
        ns = [n for n in (self.store.get_node(i) for i in ids) if n is not None]
        return sorted(ns, key=lambda n: (n.recorded_at, n.props.get("t_start") or 0, n.id))

    @staticmethod
    def _stance(nodes: list[Node]) -> tuple[str, bool, str | None, bool]:
        """(summary, cancels, room it sets the unit in, rma) for one side of a conflict."""
        bits, cancel, room = [], False, None
        rma = any("rma" in (n.props.get("quote") or "").lower() for n in nodes)
        for n in nodes:
            a, to = n.props.get("action"), n.props.get("to_room")
            if a == "cancel":
                cancel = True
                bits.append("send it back" + (" on RMA" if rma else "") + ", do not set it")
            elif a in ("approve", "release"):
                bits.append("keep it")
            elif a == "move" and to:
                room = room or to
                bits.append(f"set it in {to}")
            elif a == "hold":
                bits.append("hold it")
            elif a == "keep_as_drawn":
                bits.append("keep it where the drawing has it")
        text = ", ".join(dict.fromkeys(bits)) or "as said"
        return text[:1].upper() + text[1:], cancel, room, rma

    def _decision_side(self, ids: list[str]) -> DecisionSource:
        nodes = self._dec_nodes(ids)
        n0 = nodes[0]
        p = n0.props
        ev = self.store.get_evidence(n0.evidence_ids[0]) if n0.evidence_ids else None
        timed = ev is not None and ev.source_kind in ("audio", "video")
        return DecisionSource(
            decision_ids=[n.id for n in nodes], quotes=[n.props.get("quote") or "" for n in nodes],
            said_at=n0.recorded_at, capture_id=p.get("capture_id"), source_kind=p.get("capture_kind"),
            speaker_role=p.get("speaker_role"), evidence_id=ev.id if ev else None,
            t_start=ev.locator.t_start if timed else None, t_end=ev.locator.t_end if timed else None,
            summary=self._stance(nodes)[0])

    def _heard_by(self, decision_ids: list[str], subject_id: str | None = None,
                  exclude: tuple[str, ...] = ()) -> list[str]:
        """Listed roles (attendance isn't recorded): roles named in either recording, roles holding tickets or
        in-app messages that cite either decision, and the roles every change of that kind is told to."""
        from strata.extract.textparse import role_in
        from strata.diff.context import change_id
        from strata.workflow import NOTIFY_ROLES
        nodes = self._dec_nodes(decision_ids)
        roles: list[str] = []
        for cid in dict.fromkeys(n.props.get("capture_id") for n in nodes if n.props.get("capture_id")):
            cap = self.store.get_node(f"cap:{cid}")
            sha = cap.props.get("sha256") if cap else None
            if not sha:
                continue
            for (raw,) in self.store.conn.execute("SELECT json FROM evidence WHERE json LIKE ?", (f'%"{sha}"%',)):
                r = role_in(json.loads(raw).get("excerpt") or "")
                if r in ROLES:
                    roles.append(r)
        evs = {e for n in nodes for e in n.evidence_ids}
        chg = {change_id(n.id, subject_id) for n in nodes} if subject_id else set()
        for (raw,) in self.store.conn.execute("SELECT json FROM loops"):
            m = json.loads(raw)
            if "source" in m and m.get("source") != "conflict" and evs & set(m.get("evidence_ids") or []):
                roles += [(m.get("doer") or {}).get("role"), m.get("accountable")]
        for (raw,) in self.store.conn.execute("SELECT json FROM notifications"):
            n = json.loads(raw)
            if n.get("change_id") in chg or evs & set(n.get("evidence_ids") or []):
                roles.append(n.get("role"))
        for n in nodes:
            roles += NOTIFY_ROLES.get(AUTHORITY_ACTION.get(n.props.get("action") or "", ""), [])
        return [r for r in dict.fromkeys(roles) if r and r in ROLES and r not in exclude]

    def _work_done(self, subject_id: str, since: datetime, t: datetime) -> str:
        """Site work seen on the subject after a decision was said (photos, nameplates, the site walk)."""
        seen = []
        for e in self.store.edges(type=EdgeType.depicts, dst=subject_id):
            n = self.store.get_node(e.src)
            cid = n.props.get("capture_id") if n else None
            cap = self.store.get_node(f"cap:{cid}") if cid else None
            if not cap or cap.props.get("kind") not in VISUAL_KINDS or n.recorded_at > t:
                continue
            rooms = [x.dst.removeprefix("room:") for x in self.store.edges(type=EdgeType.observed_at, src=n.id)]
            seen.append((n.recorded_at, cid, rooms[0] if rooms else None, n.props))
        seen.sort(key=lambda x: (x[0], x[1]))
        after = [x for x in seen if x[0] > since]
        if after:
            _, cid, room, pr = after[-1]
            return (f"{len(after)} sighting(s) since it was said; latest {pr.get('state') or 'seen'}"
                    + (f" in {room}" if room else "") + f" ({cid}).")
        if not seen:
            return "None since it was said."
        _, cid, room, pr = seen[-1]
        how = "damaged " if pr.get("damage") else ""
        return f"None since it was said. Last seen {how}at {room or 'an unknown place'} ({cid})."

    def _cites(self, ids: set[str]) -> list[str]:
        """Ticket ids (other than conflict tickets) whose evidence cites one of these decisions."""
        nodes = self._dec_nodes(sorted(ids))
        evs = {e for n in nodes for e in n.evidence_ids}
        out = []
        for tid, raw in self.store.conn.execute("SELECT id, json FROM loops ORDER BY opened_at, id"):
            m = json.loads(raw)
            if "source" in m and m.get("source") != "conflict" and evs & set(m.get("evidence_ids") or []):
                out.append(tid)
        return out

    def _impact(self, win: DecisionSource, lose: DecisionSource, subject_id: str, t: datetime, told: list[str],
                schedule: str | None) -> OptionImpact:
        recs, seen = [], set()
        for c in self._changes(t):
            if c.decision_id in win.decision_ids and c.subject and c.subject.id == subject_id:
                for r in c.record_changes:
                    if r.text not in seen:
                        seen.add(r.text)
                        recs.append(r)
        return OptionImpact(records=recs, supersedes=self._cites(set(lose.decision_ids)), told=told,
                            schedule=schedule, work_done=self._work_done(subject_id, win.said_at, t))

    def _set_need_by(self, tag: str, t: datetime) -> tuple[str | None, datetime | None, str | None]:
        """(activity id, need-by, basis): decide before the planned set finishes (07:00 on its finish day)."""
        g = self._deps(t)
        st = g.steps.get(f"st:{tag}:set")
        if st is None:
            return None, None, None
        day = st.end or st.start
        if day is None:
            return st.activity_id, None, None
        return (st.activity_id, self._local(day, config.WORK_START),
                f"{st.activity_id or 'the set'} planned finish {_day(self._local(day, config.WORK_START), self._tz())}")

    def _court_ticket(self, sid: str, earlier: str, fs: list[Finding], later: list[str], t: datetime,
                      first: bool = True) -> Ticket:
        f0 = fs[0]
        tag = f0.subject.tag or f0.subject.label
        a, b = self._decision_side([earlier]), self._decision_side(later)
        en = self.store.get_node(earlier)
        role = self._authority_role(en.props.get("action") if en else None)
        told = self._heard_by([earlier, *later], sid, exclude=(role,))
        act, need_by, basis = self._set_need_by(tag, t)
        sev = min((f.severity for f in fs), key=lambda s: SEV_RANK[s.value])
        tz = self._tz()

        def label(x: DecisionSource) -> str:
            return f"{x.summary} ({SOURCE_WORD.get(x.source_kind or '', 'on site')}, {_day(x.said_at, tz)})"
        eng = (f"An RFI goes to the project engineer, needed by {_day(need_by, tz)}. " if need_by else
               "An RFI goes to the project engineer. ") + f"The hold on setting {tag} stays; this stays open."
        opts = [TicketOption(id="A", label=label(a), owner_role=role, cost_driver="decision", source=a,
                             effect=f"Keep the {SOURCE_WORD.get(a.source_kind or '', 'earlier')} decision; the "
                                    "later one is kept as superseded history.", proof_kind="pick",
                             impact=self._impact(a, b, sid, t, told, act)),
                TicketOption(id="B", label=label(b), owner_role=role, cost_driver="decision", source=b,
                             effect=f"Keep the {SOURCE_WORD.get(b.source_kind or '', 'later')} decision; the earlier "
                                    "one is kept as superseded history.", proof_kind="pick",
                             impact=self._impact(b, a, sid, t, told, act)),
                TicketOption(id=NEED_ENGINEER, label="Need the engineer", owner_role="project_engineer",
                             cost_driver="RFI", effect=eng, proof_kind="document_report",
                             impact=OptionImpact(told=["project_engineer"], schedule=act))]

        def said(x: DecisionSource) -> str:
            text = " ".join(f"\u201c{q}\u201d" for q in x.quotes)
            return (f"{_day(x.said_at, tz)} {SOURCE_WORD.get(x.source_kind or '', 'capture')}: {text}"
                    + ("" if x.quotes and x.quotes[-1].rstrip()[-1:] in ".!?" else "."))
        body = (f"{said(a)} Then {said(b)} The later one does not say it replaces the earlier one. Heard by "
                f"(listed roles; attendance isn't recorded): {', '.join(_who(r) for r in told)}.")
        return Ticket(
            id=self._ticket_id("conflict", sid, "" if first else earlier), kind="pick", source="conflict",
            source_id=sid, source_ids=[f.id for f in fs], title=f"Decide what happens to {tag}: the decisions conflict",
            body=body, subject=f0.subject, doer=Party(role=role), accountable=role, verifier_role=role,
            proof=ProofSpec(kind="pick", tag=tag, finding_id=f0.id,
                            text=f"One decision for {tag}, picked by the {_who(role)}."),
            need_by=need_by, need_by_basis=basis, blocks=[f"st:{tag}:set"] if act or need_by else [],
            waiting_roles=told, options=opts, opened_at=f0.detected_at, updated_at=f0.detected_at, severity=sev,
            evidence_ids=list(dict.fromkeys(e for f in fs for e in _claim_evidence(f))),
            drafts=self.store.actions_for([x for f in fs for x in f.action_ids]))

    def _court_source(self, t: datetime, findings: list[Finding] | None = None) -> list[Ticket]:
        """One pick ticket per subject and earlier decision, routed to whoever has authority."""
        if findings is None:
            findings = [f for f in self.store.findings(states=None) if f.detected_at <= t]
        out, firsts = [], set()
        for sid, earlier, fs, later in sorted(self._court_groups(findings), key=lambda g: (g[2][0].detected_at, g[0])):
            out.append(self._court_ticket(sid, earlier, fs, later, t, first=sid not in firsts))
            firsts.add(sid)
        return out

    def _pick_outcomes(self, t: datetime) -> dict[str, dict]:
        """decision id -> {ticket_id, option, won, at, by_role} for every final pick (A / B) made by t."""
        last: dict[str, tuple] = {}
        for raw, note, at, by in self.store.conn.execute(
                "SELECT l.json, e.note, e.at, e.by_role FROM loop_events e JOIN loops l ON l.id = e.loop_id "
                "WHERE e.status = 'option_chosen' AND e.at <= ? AND l.json LIKE '%\"kind\": \"pick\"%' "
                "ORDER BY e.at, e.rowid", (iso(t),)):
            m = json.loads(raw)
            oid = _dec_note(note)[2]
            if oid in PICKS:
                last[m.get("id")] = (m, oid, from_iso(at), by)
        out: dict[str, dict] = {}
        for tid, (m, oid, at, by) in last.items():
            for o in m.get("options") or []:
                src = o.get("source") or {}
                for d in src.get("decision_ids") or []:
                    out[d] = {"ticket_id": tid, "option": oid, "won": o.get("id") == oid, "at": at, "by_role": by}
        return out

    # ================================================================ wrong-room install (B3)
    def _room_name(self, rid: str | None) -> str:
        n = self.store.get_node(f"room:{rid}") if rid else None
        return (n.props.get("name") or rid) if n else (rid or "an unknown room")

    def _wrong_room_ok(self, f: Finding) -> bool:
        if f.code != FindingCode.wrong_location or not f.subject or not f.location:
            return False
        n = self.store.get_node(f.location.id)
        return wrong_room_gate((f.observed.values.get("state") if f.observed else None),
                               n.props.get("kind") if n else None)

    def _detect_swaps(self, findings: list[Finding]) -> list[tuple[Finding, Finding]]:
        """Two wrong-room units, each sitting in the other's room, same manufacturer and model."""
        def mm(f):
            n = self.store.get_node(f.subject.id)
            return (n.props.get("manufacturer"), n.props.get("model")) if n else (None, None)

        def rooms(f):
            return f.location.id.removeprefix("room:"), (f.expected.values.get("room") if f.expected else None)
        fs = [f for f in findings if f.code == FindingCode.wrong_location and f.subject and f.location]
        out = []
        for i, a in enumerate(fs):
            for b in fs[i + 1:]:
                (ra, sa), (rb, sb) = rooms(a), rooms(b)
                if ra != rb and sa == rb and sb == ra and mm(a) == mm(b) and mm(a)[1]:
                    out.append((a, b))
        return out

    def _wrong_room_source(self, t: datetime) -> list[Ticket]:
        fs = [f for f in self.store.findings(states=None) if f.detected_at <= t and self._wrong_room_ok(f)]
        partner: dict[str, Finding] = {}
        for a, b in self._detect_swaps(fs):
            partner[a.id], partner[b.id] = b, a
        return [self._wrong_room_ticket(f, partner.get(f.id), t) for f in fs]

    def _fault_line(self, f: Finding) -> str:
        """An as-of record line ("who pays" evidence), never a blame word."""
        tag, spec = f.subject.tag or f.subject.label, f.expected.values.get("room") if f.expected else None
        names = []
        for ev in self.store.evidence_many(f.expected.evidence_ids if f.expected else []):
            names.append(_record_name(ev.source))
        what = " and ".join(dict.fromkeys(names)) or "the records"
        tail = "a site decision on record places it there" if f.decision else "no decision on record moves it"
        d = f.detected_at.astimezone(self._tz())
        return (f"Install did not match the approved record of {d.day} {d:%b}: {what} "
                f"place{'s' if len(set(names)) == 1 else ''} {tag} in {spec}; {tail}.")

    def _wrong_room_ticket(self, f: Finding, partner: Finding | None = None, t: datetime | None = None) -> Ticket:
        tk = self._finding_ticket(f)
        tag, spec = tk.proof.tag, tk.proof.room_id
        seen = f.location.id.removeprefix("room:")
        g = self._deps(t or self.now)
        nxt = g.downstream_dated(f"st:{tag}:set") if f"st:{tag}:set" in g.steps else None
        conn = g.steps.get(f"st:{tag}:connected")
        undo = UNDO_AFTER.get(conn.owner_role if conn else "", "undo the work done on it")
        if nxt is not None:
            word = STEP_WORD.get(nxt.name, nxt.name.replace("_", " "))
            clock = (f"Fix before {_day(self._local(nxt.start, config.WORK_START), self._tz())} ({word}): re-set "
                     f"only. After it: {undo}.")
        else:
            clock = f"Fix before the connection starts: re-set only. After it: {undo}."
        clock += " Crane: ask the superintendent."
        opts = [TicketOption(id="move", label=f"Move {tag} to {spec}", cost_driver="re-set", owner_role="rigging_crew",
                             effect=f"Proof: a photo of {tag} in {spec} showing its serial; the superintendent "
                                    "accepts it.", proof_kind="photo_serial_room"),
                TicketOption(id="accept_as_built", label=f"Accept {tag} as built in {seen}",
                             cost_driver="record changes", owner_role="project_engineer",
                             effect="The records follow the site (equipment list, drawing, schedule); the engineer "
                                    "confirms the room still works.", proof_kind="record_change")]
        if partner is not None:
            ptag = partner.subject.tag or partner.subject.label
            opts.append(TicketOption(id="swap", label=f"Swap: re-tag {tag} and {ptag}", cost_driver="re-tag",
                                     owner_role="project_engineer",
                                     effect="Both units stay; swap the nameplate records and fix the asset register.",
                                     proof_kind="document_report"))
        move = DraftAction(id="da_" + short_hash("move_order", f.id, n=12), kind="move_order",
                           title=f"Move {tag} from {seen} to {spec}", to_role="rigging_crew",
                           body=f"Re-set {tag} in {self._room_name(spec)} and send a photo of it there showing serial "
                                f"{tk.proof.serial or 'on the nameplate'}. It reaches the rigging crew in-app only after the "
                                "project manager approves it.")
        waiting = list(dict.fromkeys(["commissioning_agent", conn.owner_role if conn else "electrical_foreman"]))
        return tk.model_copy(update={
            "room_id": seen, "options": opts, "drafts": [move], "waiting_roles": waiting,
            "blocks": [s for s in (f"st:{tag}:connected", f"st:{tag}:tested") if s in g.steps],
            "body": f"{clock} {self._fault_line(f)}"})

    @staticmethod
    def _is_wrong_room(tk: Ticket) -> bool:
        return tk.kind == "fix" and any(o.id == "move" for o in tk.options)

    def _hold_notices(self, tk: Ticket, at: datetime, lift: bool = False, again: bool = False) -> None:
        """In-app DO NOT CONNECT to the trades (idempotent); lifted on verify. Strata sends nothing outside."""
        tag, room = tk.proof.tag, self._room_name(tk.room_id)
        for role in HOLD_ROLES:
            if lift:
                self._ticket_notify(role, "hold_lifted", tk, at, False, title=f"Hold lifted: {tag}",
                                    body=f"{tag} is verified in {self._room_name(tk.proof.room_id)}.")
            else:
                self._ticket_notify(role, "hold_placed", tk, at, True,
                                    title=f"DO NOT CONNECT {tag} in {room}" + (" (reopened)" if again else ""),
                                    body=f"{tag} belongs in {self._room_name(tk.proof.room_id)}. Hold until the move "
                                         "is proven or the records change.")

    def _wr_sightings(self, tk: Ticket, ctx: dict) -> None:
        """Re-sightings in the wrong room become ticket events (no new finding, no verify)."""
        own = set(self._finding_caps(tk.source_id))
        for e in self.store.edges(type=EdgeType.depicts, dst=tk.subject.id):
            n = self.store.get_node(e.src)
            if e.props.get("outcome") != "link" or not n or n.props.get("state") != "installed":
                continue
            cid = n.props.get("capture_id")
            ct = self._cap_time(ctx, cid) if cid and cid not in own else None
            if ct is None or not (tk.opened_at < ct <= ctx["t"]):
                continue
            if any(x.dst == f"room:{tk.room_id}" for x in self.store.edges(type=EdgeType.observed_at, src=n.id)):
                with self.store:
                    self._ticket_event(tk.id, "seen", None, f"still in {tk.room_id} ({cid})", ct, capture_id=cid)

    def _accept_as_built(self, tk: Ticket, t: datetime) -> None:
        """The PM keeps the unit where it is: a records ticket for the engineer, with the impact stated."""
        f = self.store.get_finding(tk.source_id)
        tag, seen = tk.proof.tag, tk.room_id
        eq = self.store.get_node(tk.subject.id)
        typ = (eq.props.get("type") or "unit") if eq else "unit"
        peers = [e.src for e in self.store.edges(type=EdgeType.specified_at, dst=f"room:{seen}")
                 if (n := self.store.get_node(e.src)) and n.props.get("type") == typ and e.src != tk.subject.id]
        acts = [x for x in dict.fromkeys([eq.props.get("activity_id") if eq else None]
                                         + [self.store.get_node(p).props.get("activity_id") for p in sorted(peers)]) if x]
        recs = list(dict.fromkeys(_record_name(ev.source) for ev in
                                  self.store.evidence_many(f.expected.evidence_ids if f and f.expected else [])))
        rows = recs + (["schedule " + "/".join(acts)] if acts else [])
        impact = (f"{self._room_name(seen)} would list {len(peers) + 1} {typ.upper()} units; the engineer must "
                  "confirm.")
        rec = Ticket(
            id=self._ticket_id("finding", tk.source_id, "as_built"), kind="records", source="finding",
            source_id=tk.source_id, title=f"Records for {tag}: accepted as built in {seen}",
            body=f"Change {', '.join(rows)} to show {tag} in {seen}. {impact}", subject=tk.subject, room_id=seen,
            doer=Party(role="project_engineer"), accountable="project_manager", verifier_role="project_manager",
            proof=ProofSpec(kind="record_change", tag=tag, room_id=seen, finding_id=tk.source_id,
                            text=f"{', '.join(rows)} updated: {tag} in {seen}."),
            opened_at=t, updated_at=t, severity=Severity.high, evidence_ids=tk.evidence_ids)
        self._open_ticket(rec, t)
        if self._ticket_event(rec.id, "assigned", "project_manager", "accepted as built", t):
            self._ticket_notify("project_engineer", "ticket_assigned", rec, t, False)

    def _wr_verified(self, tk: Ticket, at: datetime) -> None:
        tz, tag = self._tz(), tk.proof.tag
        room = self._room_name(tk.proof.room_id)
        self._hold_notices(tk, at, lift=True)
        g = self._deps(at)
        nxt = next((s for s in g.order if g.steps[s].tag == tag and g.steps[s].itp == "hold"), None)
        what = f"{g.steps[nxt].cx} inspection" if nxt and g.steps[nxt].cx else "the next step"
        self._ticket_notify("commissioning_agent", "step_released", tk, at, False,
                            title=f"{tag} unblocked: {what} can be booked", body=f"{tag} is verified in {room}.")
        days = ((tk.verified_at or at) - tk.opened_at).total_seconds() / 86400
        st = g.steps.get(f"st:{tag}:set")
        plan = (f"; {st.activity_id} planned finish was {st.end.day} {st.end:%b}" if st and st.activity_id and st.end
                else "")
        self._ticket_notify("project_manager", "ticket_verified", tk, at, False, title=f"Fixed: {tag} verified in {room}",
                            body=f"{tag} verified in {room}; open {days:.1f} days ({_stamp(tk.opened_at, tz)} → "
                                 f"{_stamp(tk.verified_at or at, tz)}){plan}.")

    def _sync_tickets(self, t: datetime) -> None:
        """Open a ticket for every blocking finding and conflict known by t (idempotent), plus registered sources."""
        findings = [f for f in self.store.findings(states=None) if f.detected_at <= t]
        tks = [x for x in (self._finding_ticket(f) for f in findings if f.code != FindingCode.wrong_location)
               if x is not None]
        tks += self._court_source(t, findings)
        for src in self._ticket_sources:
            tks += src(self, t)
        if not tks:
            return
        with self.store:
            for tk in sorted(tks, key=lambda x: (x.opened_at, x.id)):
                self._open_ticket(tk, tk.opened_at)

    # ================================================================ fold context
    def _fold_ctx(self, t: datetime) -> dict:
        fs = {f.id: f for f in self.store.findings(states=None) if f.detected_at <= t}
        ends = {}
        for r in self.store.conn.execute("SELECT ref_id, MIN(sim_time) s FROM changes WHERE kind IN "
                                         "('finding_superseded','finding_resolved') AND sim_time <= ? GROUP BY ref_id",
                                         (iso(t),)):
            ends[r["ref_id"]] = from_iso(r["s"])
        return {"t": t, "findings": fs, "ends": ends, "cap_t": {}, "picks": None}

    def _cap_time(self, ctx: dict, cid: str) -> datetime | None:
        if cid not in ctx["cap_t"]:
            n = self.store.get_node(f"cap:{cid}")
            ctx["cap_t"][cid] = n.recorded_at if n else None
        return ctx["cap_t"][cid]

    # ================================================================ precheck / contradiction
    def _precheck(self, tk: Ticket, since: datetime, ctx: dict, submitted: str | None = None,
                  chosen: str | None = None) -> Precheck | None:
        t, p = ctx["t"], tk.proof
        if p.kind in PHOTO_KINDS:
            if not tk.subject or not p.room_id:
                return None
            hits = []
            for f in ctx["findings"].values():
                if (f.code != FindingCode.verified_match or f.needs_human or not f.subject or not f.location
                        or f.subject.id != tk.subject.id or f.location.id != f"room:{p.room_id}"):
                    continue
                for cid in self._finding_caps(f.id):
                    ct = self._cap_time(ctx, cid)
                    if ct is None or not (since < ct <= t):
                        continue
                    if p.kind == "photo_serial_room" and p.serial:
                        ok = any(n and n.props.get("capture_id") == cid
                                 and _alnum(n.props.get("serial")) == _alnum(p.serial)
                                 for n in (self.store.get_node(e.src) for e in
                                           self.store.edges(type=EdgeType.depicts, dst=tk.subject.id)))
                        if not ok:
                            continue
                    hits.append((ct, cid, f))
            if hits:
                ct, cid, f = min(hits, key=lambda h: (h[0], h[1]))
                why = f"{p.tag} seen in {p.room_id}" + (f" with serial {p.serial}" if p.kind == "photo_serial_room"
                                                        and p.serial else "") + f" ({cid})."
                return Precheck(passed=True, reasons=[why], capture_id=cid, evidence_ids=_claim_evidence(f))
            if submitted:
                return Precheck(passed=False, capture_id=submitted,
                                reasons=[f"The submitted capture does not show {p.tag} in {p.room_id}"
                                         + (f" with serial {p.serial}" if p.kind == "photo_serial_room" and p.serial
                                            else "") + "."])
            return None
        if p.kind == "record_change":
            if p.change_id and p.change_id in self.store.change_answers(t):
                return Precheck(passed=True, reasons=["The change was answered."])
            return None
        if p.kind == "pick":
            return Precheck(passed=True, reasons=[f"Option {chosen} chosen."]) if chosen else None
        if p.kind == "document_report" and tk.subject:
            for e in self.store.edges(type=EdgeType.depicts, dst=tk.subject.id):
                n = self.store.get_node(e.src)
                cid = n.props.get("capture_id") if n else None
                ct = self._cap_time(ctx, cid) if cid else None
                if ct is None or not (since < ct <= t):
                    continue
                cn = self.store.get_node(f"cap:{cid}")
                if cn and cn.props.get("kind") in DOC_CAPTURE_KINDS:
                    return Precheck(passed=None, capture_id=cid, evidence_ids=list(n.evidence_ids[:2]),
                                    reasons=[f"A {cn.props.get('kind')} mentioning {p.tag} arrived ({cid}); "
                                             f"a person reads it."])
        return None

    def _contradiction(self, tk: Ticket, since: datetime, ctx: dict) -> tuple[str, list[str], datetime] | None:
        """A capture after `since` that shows the subject installed in another room, or re-gives the same finding."""
        t = ctx["t"]
        if not tk.subject or tk.proof.kind not in PHOTO_KINDS:
            return None
        hits = []
        if tk.proof.room_id:
            for e in self.store.edges(type=EdgeType.depicts, dst=tk.subject.id):
                if e.props.get("outcome") != "link":
                    continue
                n = self.store.get_node(e.src)
                if not n or n.props.get("state") != "installed":
                    continue
                cid = n.props.get("capture_id")
                ct = self._cap_time(ctx, cid) if cid else None
                if ct is None or not (since < ct <= t):
                    continue
                rooms = [x.dst for x in self.store.edges(type=EdgeType.observed_at, src=n.id)]
                if rooms and all(r != f"room:{tk.proof.room_id}" for r in rooms):
                    hits.append((ct, cid, list(n.evidence_ids[:2])))
        src = ctx["findings"].get(tk.source_id) if tk.source == "finding" else None
        if src is not None:
            for f in ctx["findings"].values():
                if f.code == src.code and f.subject and f.subject.id == tk.subject.id:
                    for cid in self._finding_caps(f.id):
                        ct = self._cap_time(ctx, cid)
                        if ct is not None and since < ct <= t:
                            hits.append((ct, cid, _claim_evidence(f)[:2]))
        if not hits:
            return None
        ct, cid, ev = min(hits, key=lambda h: (h[0], h[1]))
        return cid, ev, ct

    # ================================================================ fold
    def _events(self, tid: str, t: datetime) -> list[LoopEvent]:
        out = []
        for r in self.store.conn.execute("SELECT * FROM loop_events WHERE loop_id=? AND at <= ? ORDER BY at, rowid",
                                         (tid, iso(t))):
            note, cap, opt = _dec_note(r["note"])
            out.append(LoopEvent(status=r["status"], by_role=r["by_role"], note=note, at=from_iso(r["at"]),
                                 capture_id=cap, option_id=opt))
        return out

    def _ladder(self, tk: Ticket, level: int) -> str:
        lad = [r for r in LADDER if r != tk.doer.role] or ["project_manager"]
        return lad[min(level, len(lad)) - 1]

    def _interrupt(self, tk: Ticket, t: datetime) -> tuple[bool, str | None]:
        """The alert-fatigue rule: interrupt only when it matters before the end of the next shift."""
        if tk.severity == Severity.critical:
            return True, "critical"
        if tk.quiet:
            return False, None
        if tk.proof.safety and tk.kind != "gate":
            return True, "safety hold"
        if tk.need_by is not None and tk.need_by <= self._next_shift_end(t) and (tk.blocks or tk.waiting_roles):
            return True, "needed before the end of the next shift and someone is waiting"
        return False, None

    def _fold(self, row, ctx: dict, write: bool = True) -> Ticket:
        t = ctx["t"]
        tk = Ticket.model_validate(json.loads(row["json"]))
        if tk.kind == "pick" and tk.source == "conflict":
            tk = self._court_refresh(tk, ctx)
        wrong_room = self._is_wrong_room(tk)
        if write and wrong_room:
            self._wr_sightings(tk, ctx)
        evs = self._events(tk.id, t)
        state, since, assigned_at, manual, submitted, chosen = "draft", tk.opened_at, None, 0, None, None
        chosen_at = None
        verified_at = closed_at = reason = None
        reopened, updated = 0, tk.opened_at

        def apply(e: LoopEvent):
            nonlocal state, since, assigned_at, manual, submitted, chosen, verified_at, closed_at, reason, reopened
            nonlocal updated, chosen_at
            updated = e.at
            if e.status == "assigned":
                assigned_at = e.at
            elif e.status == "escalated":
                manual += 1
            elif e.status == "option_chosen":
                chosen, chosen_at = e.option_id, e.at
                if tk.proof.kind == "pick" and e.option_id == NEED_ENGINEER:
                    state = "in_progress" if state in TICKET_OPEN else state  # waiting for the engineer
                elif tk.proof.kind == "pick":
                    state, verified_at = "verified", e.at
                return
            elif e.status == "submitted":
                submitted = e.capture_id
            elif e.status in ("proof_rejected", "reopened"):
                since, submitted = e.at, None
                if e.status == "reopened":
                    reopened += 1
                    verified_at = closed_at = reason = None
            elif e.status in ("verified", "authorized"):
                verified_at = e.at
            elif e.status == "closed":
                closed_at, reason = e.at, e.note or "closed without proof by the project manager"
            nxt = EVENT_STATE.get(e.status)
            if nxt:
                state = nxt

        for e in evs:
            apply(e)
        # reopen on a contradicting capture (photo proofs only)
        if state in ("verified", "closed") and (verified_at or closed_at):
            c = self._contradiction(tk, verified_at or closed_at, ctx)
            if c:
                cid, ev, ct = c
                e = LoopEvent(status="reopened", by_role=None, note=f"reopened by {cid}", at=ct, capture_id=cid)
                if write:
                    with self.store:
                        self._ticket_event(tk.id, "reopened", None, e.note, ct, capture_id=cid)
                        for role in dict.fromkeys((tk.accountable, tk.doer.role)):
                            self._ticket_notify(role, "ticket_reopened", tk, ct, True,
                                                title=f"Reopened: {tk.title}",
                                                body=f"A capture ({cid}) after the verify contradicts the proof.")
                        if wrong_room:
                            self._hold_notices(tk, ct, again=True)
                evs.append(e)
                apply(e)
        # rule pre-check: never verifies, only moves the ticket to proof_submitted for a person to accept
        pc = None
        if state in TICKET_OPEN:
            pc = self._precheck(tk, since, ctx, submitted, chosen)
            if pc and pc.passed is True and state != "proof_submitted":
                state = "proof_submitted"
                if write and pc.capture_id:
                    at = self._cap_time(ctx, pc.capture_id) or t
                    with self.store:
                        self._ticket_notify(tk.verifier_role, "proof_submitted", tk, at, False,
                                            title=f"Proof to check: {tk.title}", body=pc.reasons[0])
        # superseded: the source finding ended before anyone proved the fix
        if state in TICKET_OPEN and state != "proof_submitted":
            end = None
            if tk.source == "finding":
                end = ctx["ends"].get(tk.source_id)
            elif tk.source == "conflict":
                ids = [i for i in tk.source_ids if i in ctx["findings"]] or [
                    f.id for f in ctx["findings"].values() if f.code == FindingCode.conflicting_decisions
                    and f.subject and f.subject.id == tk.source_id]
                if ids and all(i in ctx["ends"] for i in ids):
                    end = max(ctx["ends"][i] for i in ids)
            if end is not None:
                state, closed_at, reason = "superseded", end, "The issue no longer shows: records and site agree now."
        if state in TICKET_OPEN and tk.source != "conflict":
            lost = self._lost_pick(tk, ctx)
            if lost:
                state, closed_at, reason = "superseded", lost["at"], (
                    f"Superseded: the {_who(lost['by_role'] or 'project_manager')} picked the other decision on "
                    f"{_day(lost['at'], self._tz())}.")
        if wrong_room and chosen == "accept_as_built" and state in TICKET_OPEN:
            state, closed_at = "superseded", chosen_at
            reason = "Move superseded: the project manager accepted it as built; the records ticket follows."
        ov = self._ticket_overlay(tk, ctx, state, write)
        if ov.get("state"):
            state, closed_at, reason = ov["state"], ov.get("closed_at"), ov.get("close_reason")
        need_by, basis = self._ticket_need_by(tk, t)
        tk = tk.model_copy(update={"need_by": need_by, "need_by_basis": basis})
        # escalation ladder (derived, never stored); promise tickets never climb by themselves
        level, ack_by = 0, None
        if assigned_at is not None:
            ack_by = self._add_work_hours(assigned_at, config.ACK_WORKING_HOURS)
        if state in TICKET_OPEN and tk.kind not in ("promise", "pick"):  # a pick never climbs to a lower role
            if state == "assigned" and ack_by is not None and t > ack_by:
                level = 1
                lvl2 = self._add_work_hours(ack_by, config.ACK_WORKING_HOURS)
                if t > lvl2:
                    level = 2
                if write:
                    with self.store:
                        self._ticket_notify(self._ladder(tk, 1), "ack_overdue", tk, ack_by, True,
                                            title=f"Not acknowledged: {tk.title}",
                                            body=f"The {_who(tk.doer.role)} has not acknowledged it within "
                                                 f"{config.ACK_WORKING_HOURS} working hours.")
                        if level == 2:
                            self._ticket_notify(self._ladder(tk, 2), "ticket_escalated", tk, lvl2, True,
                                                title=f"Escalated: {tk.title}")
            if need_by is not None and t > need_by:
                level = max(level, 1)
        if state in TICKET_OPEN:
            level = min(max(level, ov.get("min_level", 0)) + manual, len(LADDER))
        tk = tk.model_copy(update={
            "state": state, "precheck": pc, "events": evs, "updated_at": updated, "verified_at": verified_at,
            "closed_at": closed_at, "close_reason": reason, "reopened_count": reopened, "ack_by": ack_by,
            "escalated": level > 0, "escalation_level": level, "chosen_option": chosen,
            "linked_findings": ov.get("linked_findings", []),
            "proof_evidence_ids": pc.evidence_ids if pc else []})
        intr, why = self._interrupt(tk, t) if state in TICKET_OPEN else (False, None)
        return tk.model_copy(update={"interrupt": intr, "interrupt_reason": why})

    def _court_refresh(self, tk: Ticket, ctx: dict) -> Ticket:
        """A pick ticket's sides, impact and heard-by follow the graph (and old rows get the B6 fields)."""
        fs = [f for f in ctx["findings"].values() if f.code == FindingCode.conflicting_decisions and f.subject
              and f.subject.id == tk.source_id]
        fresh = next((x for x in self._court_source(ctx["t"], fs) if x.id == tk.id), None)
        if fresh is None:
            return tk
        return tk.model_copy(update={k: getattr(fresh, k) for k in (
            "title", "body", "doer", "accountable", "verifier_role", "proof", "options", "waiting_roles", "blocks",
            "need_by", "need_by_basis", "source_ids", "evidence_ids")})

    def _lost_pick(self, tk: Ticket, ctx: dict) -> dict | None:
        """The pick outcome that superseded the decision this ticket cites, if any."""
        if ctx["picks"] is None:
            ctx["picks"] = self._pick_outcomes(ctx["t"])
        if not ctx["picks"]:
            return None
        lost = {d: o for d, o in ctx["picks"].items() if not o["won"]}
        if not lost:
            return None
        ev = set(tk.evidence_ids)
        for d, o in lost.items():
            n = self.store.get_node(d)
            if n and ev & set(n.evidence_ids):
                return o
        return None

    @staticmethod
    def _assign_parents(tickets: list[Ticket]) -> list[Ticket]:
        """One parent per root cause (the subject): the first open finding ticket, else the first ticket."""
        by: dict[str, list[Ticket]] = {}
        for x in sorted(tickets, key=lambda x: (x.opened_at, x.id)):
            if x.subject and x.source in ("finding", "conflict"):
                by.setdefault(x.subject.id, []).append(x)
        upd: dict[str, dict] = {}
        for group in by.values():
            if len(group) < 2:
                continue
            parent = next((x for x in group if x.source == "finding" and x.state in TICKET_OPEN),
                          next((x for x in group if x.source == "finding"), group[0]))
            kids = [x.id for x in group if x.id != parent.id]
            upd[parent.id] = {"children": kids, "parent_id": None}
            for k in kids:
                upd[k] = {"parent_id": parent.id, "children": []}
        return [x.model_copy(update=upd[x.id]) if x.id in upd else x for x in tickets]

    def _tickets(self, t: datetime, write: bool = True) -> list[Ticket]:
        self._sync_tickets(self.now)
        ctx = self._fold_ctx(t)
        rows = self.store.conn.execute("SELECT * FROM loops WHERE opened_at <= ? ORDER BY opened_at, id", (iso(t),))
        out = [self._fold(r, ctx, write) for r in rows if '"source"' in r["json"]]
        return self._assign_parents(out)

    # ================================================================ public API
    def list_tickets(self, role: str | None = None, state: str | None = "open", source: str | None = None,
                     as_of: datetime | str | None = None, flat: bool = False) -> Envelope:
        t0 = self._start()
        t = self._t(as_of) or self.now
        if role and role not in ROLES:
            return self._error("list_tickets", t0, f"Unknown role '{role}'. Roles: {', '.join(ROLES)}.",
                               Status.no_match)
        with self._lock:
            rows = self._tickets(t)

        def hit(x: Ticket) -> bool:
            if role and role not in (x.doer.role, x.accountable, x.verifier_role, *x.waiting_roles):
                return False
            if source and x.source != source:
                return False
            if state == "open":
                return x.state in TICKET_OPEN
            return not state or state == "all" or x.state == state
        if flat:
            sel = [x for x in rows if hit(x)]
        else:
            by = {x.id: x for x in rows}
            sel = [x for x in rows if x.parent_id is None and (hit(x) or any(hit(by[c]) for c in x.children
                                                                               if c in by))]
        sel.sort(key=lambda x: (not x.interrupt, not x.escalated, SEV_RANK[x.severity.value], x.opened_at, x.id))
        n_int = sum(x.interrupt for x in sel)
        summary = (f"{len(sel)} ticket(s)" + (f" for the {_who(role)}" if role else "")
                   + (f", {n_int} need attention now" if n_int else "")
                   + (f", {sum(x.escalated for x in sel)} overdue" if any(x.escalated for x in sel) else "") + ".")
        return self._env("list_tickets", t0, summary=summary, as_of=t,
                         timeline=[x.model_dump(mode="json") for x in sel],
                         extra_evidence=[e for x in sel for e in x.evidence_ids], status=Status.ok,
                         needs_human=False, confidence=1.0)

    def get_ticket(self, ticket_id: str, as_of: datetime | str | None = None) -> Envelope:
        t0 = self._start()
        t = self._t(as_of) or self.now
        with self._lock:
            tk = next((x for x in self._tickets(t) if x.id == ticket_id), None)
        if tk is None:
            return self._error("get_ticket", t0, f"No ticket {ticket_id} as of {t.isoformat()}.", Status.no_match)
        return self._env("get_ticket", t0, summary=f"{tk.title}: {tk.state.replace('_', ' ')}.", as_of=t,
                         entities=[tk.subject] if tk.subject else [], timeline=[tk.model_dump(mode="json")],
                         extra_evidence=tk.evidence_ids + tk.proof_evidence_ids, status=Status.ok,
                         needs_human=False, confidence=1.0)

    def ticket_action(self, ticket_id: str, action: str, by_role: str, note: str | None = None,
                      capture_id: str | None = None, option_id: str | None = None,
                      at: datetime | str | None = None) -> Envelope:
        t0 = self._start()
        tool = "ticket_action"
        if action not in config.TICKET_ACTIONS:
            return self._error(tool, t0, f"Unknown action '{action}'. Use one of {', '.join(config.TICKET_ACTIONS)}.")
        if by_role not in ROLES:
            return self._error(tool, t0, f"Unknown role '{by_role}'. Roles: {', '.join(ROLES)}.")
        with self._lock:
            now = self.now
            t = min(self._t(at) or now, now)
            tk = next((x for x in self._tickets(t) if x.id == ticket_id), None)
            if tk is None:
                tk_now = next((x for x in self._tickets(now) if x.id == ticket_id), None)
                if tk_now is None:
                    return self._error(tool, t0, f"No ticket {ticket_id}.", Status.no_match)
                t = tk_now.opened_at
                tk = next(x for x in self._tickets(t) if x.id == ticket_id)
            if action == "choose_option" and tk.kind == "pick" and tk.source == "conflict":
                return self.pick_decision(tk.id, keep=option_id or "", by_role=by_role, note=note, at=t)
            doer, pm = tk.doer.role, "project_manager"
            # actor rules (checked before anything is written)
            if action in ("assign", "choose_option", "close_without_proof") and by_role != pm:
                return self._error(tool, t0, f"Only the project manager can {action.replace('_', ' ')}. Nothing changed.")
            if action in ("ack", "start", "submit_proof") and by_role not in (doer, pm):
                return self._error(tool, t0, f"This ticket belongs to the {_who(doer)}. Nothing changed.")
            if action in ("verify", "reject_proof"):
                if by_role == doer:
                    return self._error(tool, t0, "Two-person rule: the doer can't verify their own work; the "
                                       f"{_who(tk.verifier_role)} accepts it. Nothing changed.")
                if by_role != tk.verifier_role:
                    return self._error(tool, t0, f"Only the {_who(tk.verifier_role)} can {action.replace('_', ' ')} "
                                       "this proof. Nothing changed.")
            if action == "escalate" and by_role not in (*tk.waiting_roles, pm):
                return self._error(tool, t0, "Only a role waiting on this ticket, or the project manager, can "
                                   "escalate it. Nothing changed.")
            if action == "reopen" and by_role != tk.verifier_role:
                return self._error(tool, t0, f"Only the {_who(tk.verifier_role)} can reopen it. Nothing changed.")
            if action == "close_without_proof" and not (note or "").strip():
                return self._error(tool, t0, "Closing without proof needs a short note saying why.")
            if action == "choose_option" and not option_id:
                return self._error(tool, t0, "Choose an option: pass option_id.")
            if action == "choose_option" and tk.options and option_id not in {o.id for o in tk.options}:
                return self._error(tool, t0, f"No option '{option_id}'. Options: "
                                   f"{', '.join(o.id for o in tk.options)}. Nothing changed.")
            if tk.state not in ACTION_FROM[action]:
                return self._error(tool, t0, f"Can't {action.replace('_', ' ')}: the ticket is "
                                   f"{tk.state.replace('_', ' ')}. Nothing changed.")
            guard = self._action_guard(tk, action, by_role, t)
            if guard:
                return self._error(tool, t0, guard)
            if action == "verify" and tk.precheck is not None and tk.precheck.passed is False:
                return self._error(tool, t0, "The proof does not match: " + " ".join(tk.precheck.reasons)
                                   + " Reject it or ask for a new photo.")
            status = ACTION_EVENT[action]
            with self.store:
                new = self._ticket_event(tk.id, status, by_role, note, t, capture_id=capture_id, option_id=option_id)
                if new:
                    self._action_notify(tk, action, by_role, note, t)
                    if action == "choose_option" and option_id == "accept_as_built" and self._is_wrong_room(tk):
                        self._accept_as_built(tk, t)
            tk = next(x for x in self._tickets(t) if x.id == ticket_id)
            if new and tk.state == "verified":
                self._release(tk, t)
            return self._env(tool, t0, summary=("" if new else "Already recorded; nothing changed. ")
                             + f"{tk.title}: {tk.state.replace('_', ' ')}.", as_of=t,
                             entities=[tk.subject] if tk.subject else [], timeline=[tk.model_dump(mode="json")],
                             extra_evidence=tk.evidence_ids, status=Status.ok, needs_human=False, confidence=1.0)

    def _action_notify(self, tk: Ticket, action: str, by_role: str, note: str | None, t: datetime) -> None:
        who = _who(by_role)
        if action == "assign":
            self._ticket_notify(tk.doer.role, "ticket_assigned", tk, t, self._interrupt(tk, t)[0])
        elif action == "submit_proof":
            self._ticket_notify(tk.verifier_role, "proof_submitted", tk, t, False, title=f"Proof to check: {tk.title}",
                                body=note or f"The {who} submitted proof.")
        elif action == "verify":
            for role in dict.fromkeys((tk.doer.role, tk.accountable)):
                self._ticket_notify(role, "ticket_verified", tk, t, False, title=f"Verified: {tk.title}",
                                    body=f"Accepted by the {who}.")
        elif action == "reject_proof":
            self._ticket_notify(tk.doer.role, "proof_rejected", tk, t, True, title=f"Proof not accepted: {tk.title}",
                                body=note or f"The {who} did not accept the proof.")
        elif action == "escalate":
            role = self._ladder(tk, min(tk.escalation_level + 1, len(LADDER)))
            self._ticket_notify(role, "ticket_escalated", tk, t, True, title=f"Escalated: {tk.title}",
                                body=note or f"Escalated by the {who}.")
        elif action == "reopen":
            self._ticket_notify(tk.doer.role, "ticket_reopened", tk, t, True, title=f"Reopened: {tk.title}",
                                body=note or f"Reopened by the {who}.")

    def _release(self, tk: Ticket, at: datetime) -> None:
        if self._is_wrong_room(tk):
            with self.store:
                self._wr_verified(tk, at)
        elif tk.kind == "records" and tk.id == self._ticket_id("finding", tk.source_id, "as_built"):
            with self.store:
                self._hold_notices(tk, at, lift=True)
        deps = self._ticket_dependents(tk, at)
        if not deps:
            return
        with self.store:
            for role, title in deps:
                self._ticket_notify(role, "step_released", tk, at, False, title=f"Ready to start: {title}",
                                    body=f"{tk.title} is verified.")

    def interrupt_stats(self, date: str) -> dict:
        """Per role: how many things changed that day vs how many interrupted (the rest went to the digest)."""
        tz = self._tz()
        d = datetime.fromisoformat(str(date)[:10]).date()
        s = datetime.combine(d, time(0), tz).astimezone(timezone.utc)
        e = s + timedelta(days=1)
        n_find = sum(1 for f in self.store.findings(states=None) if s <= f.detected_at < e)
        n_ev = self.store.conn.execute("SELECT COUNT(*) FROM loop_events WHERE at >= ? AND at < ? AND loop_id LIKE "
                                       "'tk_%'", (iso(s), iso(e))).fetchone()[0]
        out: dict = {"date": d.isoformat(), "changes": n_find + n_ev, "roles": {}}
        for r in self.store.conn.execute("SELECT role, json FROM notifications WHERE created_at >= ? AND "
                                         "created_at < ?", (iso(s), iso(e))):
            x = out["roles"].setdefault(r["role"], {"interrupts": 0, "digest": 0})
            x["interrupts" if json.loads(r["json"]).get("interrupt") else "digest"] += 1
        return out
