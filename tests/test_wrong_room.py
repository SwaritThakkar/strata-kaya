"""B3 wrong-room install acceptance tests (internal/plans/03_wrong_room.md W1-W9). Alpha, cache provider, fresh DB."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from strata.schema import Claim, EntityRef
from strata.service import Strata
from strata.tickets import wrong_room_gate

ALPHA = Path(__file__).resolve().parents[1] / "data" / "projects" / "alpha"
TAG = "CRAH-101-03"
DEMO_CAP = "demo_fix_crah10103"


def _svc(tmp_path, until=None) -> Strata:
    s = Strata(ALPHA, db_path=tmp_path / "t.db", provider="cache")
    s.load_planned()
    s.replay(until=until)
    return s


def _fix(s: Strata, as_of=None) -> list[dict]:
    return [r for r in s.list_tickets(state="all", flat=True, as_of=as_of).timeline
            if r["kind"] == "fix" and (r.get("subject") or {}).get("tag") == TAG]


def _notes(s: Strata, role: str) -> list[dict]:
    return s.notifications(role, limit=500).timeline


def test_w1_fix_ticket(tmp_path):
    s = _svc(tmp_path, until="2027-03-08T23:59")
    rows = _fix(s)
    assert len(rows) == 1
    t = rows[0]
    assert t["room_id"] == "L1-DH-102" and t["proof"]["room_id"] == "L1-DH-101"
    assert t["proof"]["serial"] == "2412-CW-60409" and t["proof"]["kind"] == "photo_serial_room"
    assert t["doer"]["role"] == "rigging_crew" and t["accountable"] == "superintendent"
    assert datetime.fromisoformat(t["need_by"]) == datetime.fromisoformat("2027-03-10T07:00:00-05:00")
    assert f"st:{TAG}:connected" in t["blocks"]
    assert set(t["waiting_roles"]) == {"commissioning_agent", "mechanical_foreman"}
    assert [o["id"] for o in t["options"]] == ["move", "accept_as_built"]
    body = t["body"]
    assert "before Wed 10 Mar" in body and "did not match the approved record" in body
    assert "equipment list" in body and "drawing A-101" in body
    for bad in ("fault", "$", "hours"):
        assert bad not in body.lower()


def test_w2_holds_and_draft(tmp_path):
    s = _svc(tmp_path, until="2027-03-08T23:59")
    t = _fix(s)[0]
    _fix(s)  # a second fold must not duplicate the holds
    for role in ("mechanical_foreman", "electrical_foreman"):
        holds = [n for n in _notes(s, role) if n["title"].startswith(f"DO NOT CONNECT {TAG}")]
        assert len(holds) == 1 and holds[0]["interrupt"] is True and "Data Hall 102" in holds[0]["title"]
    mv = [d for d in t["drafts"] if d["to_role"] == "rigging_crew"]
    assert mv and mv[0]["status"] == "draft" and mv[0]["requires_approval"] is True


def test_w3_full_replay_open_and_escalated(tmp_path):
    s = _svc(tmp_path)
    t = _fix(s)[0]
    assert t["state"] in ("draft", "assigned", "acknowledged", "in_progress") and t["escalated"] is True
    assert any("still in L1-DH-102 (cap_030)" in (e["note"] or "") for e in t["events"])
    assert not any(e["status"] == "verified" for e in t["events"])


def test_w4_demo_proof_verify_fanout(tmp_path):
    s = _svc(tmp_path, until="2027-03-09T15:00")
    tid = _fix(s)[0]["id"]
    env = s.demo_ingest("fix_crah10103", ticket_id=tid)
    assert env.status.value == "ok", env.summary
    x = s.get_ticket(tid).timeline[0]
    assert x["state"] == "proof_submitted" and x["precheck"]["passed"] is True
    assert x["precheck"]["capture_id"] == DEMO_CAP
    v = s.ticket_action(tid, "verify", by_role="superintendent")
    assert v.status.value == "ok" and v.timeline[0]["state"] == "verified"
    ca = [n for n in _notes(s, "commissioning_agent") if n.get("ticket_id") == tid]
    assert any("unblocked" in n["title"] for n in ca)
    pm = [n for n in _notes(s, "project_manager") if n.get("ticket_id") == tid and n["title"].startswith("Fixed")]
    assert len(pm) == 1 and "open 1." in pm[0]["body"]
    for role in ("mechanical_foreman", "electrical_foreman"):
        assert any(n["title"].startswith(f"Hold lifted: {TAG}") for n in _notes(s, role))
    fs = s.store.findings(states=None)
    wl = [f for f in fs if f.code.value == "WRONG_LOCATION" and f.subject.tag == TAG]
    assert wl and all(f.id in s._fold_ctx(s.now)["ends"] for f in wl)
    assert any(f.code.value == "VERIFIED_MATCH" and f.subject and f.subject.tag == TAG
               and f.location.id == "room:L1-DH-101" for f in fs)


def test_w5_reopen_by_later_capture(tmp_path):
    s = _svc(tmp_path, until="2027-03-08T14:59")
    tid = _fix(s)[0]["id"]
    s.demo_ingest("fix_crah10103", ticket_id=tid, sim_time="2027-03-08T15:00:00-05:00")
    assert s.ticket_action(tid, "verify", by_role="superintendent").status.value == "ok"
    s.replay(until="2027-03-09T10:00")
    x = s.get_ticket(tid).timeline[0]
    assert x["reopened_count"] == 1
    assert any(e["status"] == "reopened" and "reopened by cap_030" in (e["note"] or "") for e in x["events"])
    assert any(n["kind"] == "ticket_reopened" and n.get("ticket_id") == tid for n in _notes(s, "superintendent"))


def test_w6_w7_precision(tmp_path):
    s = _svc(tmp_path, until="2027-03-07T23:59")
    rows = s.list_tickets(state="all", flat=True).timeline
    assert not [r for r in rows if r["kind"] == "fix" and (r.get("subject") or {}).get("tag") in ("P-CHW-1", "CH-4B")]
    # the install-stage gate itself
    assert wrong_room_gate("installed", "room") and wrong_room_gate("staged", "room")
    assert not wrong_room_gate("staged", "laydown") and not wrong_room_gate("staged", "warehouse")
    assert not wrong_room_gate("crated", "room") and not wrong_room_gate("in_transit", "room")


def test_w8_swap_fixture(tmp_path):
    s = _svc(tmp_path, until="2027-03-08T23:59")
    base = next(f for f in s.store.findings(states=None) if f.code.value == "WRONG_LOCATION")

    def fake(tag, seen, spec):
        return base.model_copy(update={
            "id": f"fd_swap_{tag}", "subject": EntityRef(id=f"eq:{tag}", type="Equipment", label=tag, tag=tag),
            "location": EntityRef(id=f"room:{seen}", type="Room", label=seen),
            "expected": Claim(summary=f"Specified in {spec}", values={"room": spec}, evidence_ids=[])})
    fa, fb = fake("PDU-2A", "L1-DH-101", "L1-DH-102"), fake("PDU-2B", "L1-DH-102", "L1-DH-101")
    assert s._detect_swaps([fa, fb, base]) == [(fa, fb)]
    tk = s._wrong_room_ticket(fa, partner=fb)
    sw = [o for o in tk.options if o.id == "swap"]
    assert sw and sw[0].owner_role == "project_engineer" and sw[0].proof_kind == "document_report"
    assert [o.id for o in s._wrong_room_ticket(base).options] == ["move", "accept_as_built"]


def test_w9_accept_as_built(tmp_path):
    s = _svc(tmp_path, until="2027-03-08T23:59")
    tid = _fix(s)[0]["id"]
    bad = s.ticket_action(tid, "choose_option", by_role="superintendent", option_id="accept_as_built")
    assert bad.status.value == "error"
    ok = s.ticket_action(tid, "choose_option", by_role="project_manager", option_id="accept_as_built")
    assert ok.status.value == "ok"
    x = s.get_ticket(tid).timeline[0]
    assert x["chosen_option"] == "accept_as_built" and x["state"] == "superseded"
    rec = [r for r in s.list_tickets(state="all", flat=True).timeline
           if r["kind"] == "records" and (r.get("subject") or {}).get("tag") == TAG]
    assert len(rec) == 1
    r = rec[0]
    assert r["doer"]["role"] == "project_engineer" and r["proof"]["kind"] == "record_change"
    assert "4 CRAH units" in r["body"] and "A-101" in r["body"]
