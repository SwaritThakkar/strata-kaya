"""Checklist (change cascade + notification roll-up) and Crew (points from ticket events): internal/plans/11_four_tabs.md
sections 1 and 2. Alpha, cache provider, fresh DB."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from strata.crew import score_tickets
from strata.schema import LoopEvent, Party, ProofSpec, Ticket
from strata.service import Strata

ALPHA = Path(__file__).resolve().parents[1] / "data" / "projects" / "alpha"
CASCADE = {"superintendent", "rigging_crew", "mechanical_foreman", "commissioning_agent"}


def _approved(tmp_path) -> tuple[Strata, str]:
    s = Strata(ALPHA, db_path=tmp_path / "t.db", provider="cache")
    s.load_planned()
    s.replay(until="2027-03-04T18:00")
    cid = next(r["id"] for r in s.pending_changes().timeline if (r.get("subject") or {}).get("tag") == "CH-4B")
    assert s.approve_change(cid, "project_manager").status.value == "ok"
    return s, cid


def _pm_notes(s: Strata, kind: str) -> list[dict]:
    return [json.loads(r[0]) for r in s.store.conn.execute(
        "SELECT json FROM notifications WHERE role='project_manager' AND json LIKE ?", (f'%"{kind}"%',))]


def test_c1_ch4b_move_cascades(tmp_path):
    s, cid = _approved(tmp_path)
    env = s.change_cascade(cid)
    assert env.status.value == "ok"
    row = env.timeline[0]
    roles = {c["role"] for c in row["children"]}
    assert {"rigging_crew", "mechanical_foreman", "commissioning_agent"} <= roles and roles == CASCADE
    assert row["done"] == 0 and row["total"] == 4 and not row["closed"]
    rig = next(c for c in row["children"] if c["role"] == "rigging_crew")
    assert "L3-MECH-302" in rig["title"] and rig["need_by"]
    mine = s.checklist("rigging_crew").timeline
    assert any(r["ticket_id"] == rig["ticket_id"] for r in mine)


def test_c2_ack_rolls_up_and_late_notifies_pm(tmp_path):
    s, cid = _approved(tmp_path)
    kids = {c["role"]: c for c in s.change_cascade(cid).timeline[0]["children"]}
    assert s.ticket_action(kids["rigging_crew"]["ticket_id"], "ack", "rigging_crew").status.value == "ok"
    assert any("Rigging crew acknowledged" in n["title"] for n in _pm_notes(s, "checklist_acked"))
    late_at = datetime.fromisoformat(kids["rigging_crew"]["need_by"]) + timedelta(hours=6)
    row = s.change_cascade(cid, as_of=late_at).timeline[0]
    assert "rigging_crew" in row["late"]
    assert any("late" in n["title"] for n in _pm_notes(s, "checklist_late"))


def test_c3_cant_do_back_to_pm_with_reason(tmp_path):
    s, cid = _approved(tmp_path)
    kids = {c["role"]: c for c in s.change_cascade(cid).timeline[0]["children"]}
    tid = kids["mechanical_foreman"]["ticket_id"]
    assert s.ticket_action(tid, "cant_do", "mechanical_foreman").status.value == "error"  # reason required
    assert s.ticket_action(tid, "cant_do", "rigging_crew", note="x").status.value == "error"  # not the doer
    assert s.ticket_action(tid, "cant_do", "mechanical_foreman", note="no crane until Friday").status.value == "ok"
    n = _pm_notes(s, "checklist_cant_do")
    assert n and "no crane until Friday" in n[0]["body"]
    row = s.change_cascade(cid).timeline[0]
    assert row["cant_do"] == [{"role": "mechanical_foreman", "note": "no crane until Friday"}]


def test_c4_all_done_closes_parent(tmp_path):
    s, cid = _approved(tmp_path)
    for c in s.change_cascade(cid).timeline[0]["children"]:
        assert s.ticket_action(c["ticket_id"], "submit_proof", c["role"], note="done").status.value == "ok"
        v = s.get_ticket(c["ticket_id"]).timeline[0]["verifier_role"]
        assert s.ticket_action(c["ticket_id"], "verify", v).status.value == "ok"
    row = s.change_cascade(cid).timeline[0]
    assert row["closed"] and row["done"] == row["total"] == 4
    assert any(n["title"].startswith("All 4 done, change closed") for n in _pm_notes(s, "checklist_closed"))


# ---------------------------------------------------------------- crew
T0 = datetime(2027, 3, 1, 12, tzinfo=timezone.utc)


def _tk(i: int, role: str, evs: list[tuple[str, float]], need_h: float | None = 48, state: str = "verified") -> Ticket:
    at = lambda h: T0 + timedelta(hours=h)  # noqa: E731
    return Ticket(id=f"tk_{i}", kind="fix", source="finding", source_id=f"fd_{i}", title=f"job {i}",
                  doer=Party(role=role), accountable="superintendent", verifier_role="superintendent",
                  proof=ProofSpec(kind="confirm"), opened_at=T0, updated_at=T0, state=state,
                  need_by=at(need_h) if need_h is not None else None, ack_by=at(4),
                  events=[LoopEvent(status=s, at=at(h)) for s, h in evs])


def test_c5_crew_fixed_log_fixed_scores():
    tks = [
        _tk(1, "rigging_crew", [("assigned", 0), ("acknowledged", 1), ("submitted", 5), ("verified", 6)]),
        _tk(2, "rigging_crew", [("assigned", 0), ("acknowledged", 10), ("submitted", 50),
                                ("proof_rejected", 51), ("submitted", 60), ("verified", 61)]),
        _tk(3, "rigging_crew", [("assigned", 0), ("acknowledged", 2), ("submitted", 5), ("verified", 6),
                                ("reopened", 20)], state="in_progress"),
        _tk(4, "receiving_clerk", [("assigned", 0)], state="assigned"),
    ]
    rows = {r["role"]: r for r in score_tickets(tks, T0 + timedelta(hours=100))}
    r = rows["rigging_crew"]
    assert (r["assigned"], r["done_on_time"], r["done_late"], r["reopened"], r["open_now"]) == (3, 1, 1, 1, 1)
    assert r["first_pass"] == 1  # tk_1 (tk_3 was reopened, tk_2 rejected once)
    # +10 on time, +5 late, +3+3 acked in window, -3 missed ack, +5 first pass, -5 reopened (tk_3 verify then reopen)
    assert r["points"] == 10 + 5 + 3 + 3 - 3 + 5 - 5
    assert r["median_ack_h"] == 2.0 and r["enough"] and r["rank"] == 1
    assert {e["ticket_id"] for e in r["events"]["reopened"]} == {"tk_3"}
    c = rows["receiving_clerk"]
    assert not c["enough"] and c["rank"] is None and c["note"] == "not enough work yet"
    assert c["points"] == -3  # missed ack


def test_c6_crew_no_events(tmp_path):
    assert score_tickets([], T0) == []
    s = Strata(ALPHA, db_path=tmp_path / "t.db", provider="cache")
    s.load_planned()
    s.replay(until="2027-03-04T18:00")
    env = s.crew_scores()
    assert env.status.value == "ok"
    assert all(r["note"] == "not enough work yet" for r in env.timeline if r["kind"] == "crew" and not r["enough"])
