"""B1 ticket engine acceptance tests (internal/plans/01_ticket_engine.md E1-E11). Alpha, cache provider, fresh DB."""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from strata.service import Strata

ALPHA = Path(__file__).resolve().parents[1] / "data" / "projects" / "alpha"


def _svc(tmp_path, name="t.db", until=None) -> Strata:
    s = Strata(ALPHA, db_path=tmp_path / name, provider="cache")
    s.load_planned()
    s.replay(until=until)
    return s


def _find(s: Strata, tag: str, code: str | None = None, source: str = "finding", as_of=None, **kw) -> dict:
    rows = s.list_tickets(state="all", flat=True, as_of=as_of, **kw).timeline
    for r in rows:
        if (r.get("subject") or {}).get("tag") == tag and r["source"] == source and (
                code is None or code in r["title"] or code == r.get("code")):
            return r
    raise AssertionError(f"no {source} ticket for {tag} {code}: {[(r['id'], r['title']) for r in rows]}")


def test_e1_wrong_location_fix_ticket(tmp_path):
    s = _svc(tmp_path, until="2027-03-08T23:59")
    rows = s.list_tickets(role="superintendent", flat=True).timeline
    t = next(r for r in rows if (r.get("subject") or {}).get("tag") == "CRAH-101-03" and r["kind"] == "fix")
    f = s.store.get_finding(t["source_id"])
    assert t["source"] == "finding" and f.code.value == "WRONG_LOCATION"
    assert t["severity"] == "critical" and t["proof"]["kind"] == "photo_serial_room"
    # move fields (B3 owns them; B1 already fills them from the data)
    assert t["doer"]["role"] == "rigging_crew" and t["accountable"] == "superintendent"
    assert t["verifier_role"] == "superintendent"
    assert t["proof"]["serial"] == "2412-CW-60409" and t["proof"]["room_id"] == "L1-DH-101"
    assert t["interrupt"] is True  # critical always interrupts


def test_e2_idempotent_ids(tmp_path):
    ids = []
    for n in ("a.db", "b.db"):
        s = _svc(tmp_path, n, until="2027-03-10T18:00")
        tk = sorted(r["id"] for r in s.list_tickets(state="all", flat=True).timeline)
        ev = sorted(r[0] for r in s.store.conn.execute("SELECT id FROM loop_events"))
        ids.append((tk, ev))
        s.close()
    assert ids[0] == ids[1] and ids[0][0]


def test_e3_doer_cannot_verify(tmp_path):
    s = _svc(tmp_path, until="2027-03-08T23:59")
    t = _find(s, "CRAH-101-03")
    n0 = s.store.conn.execute("SELECT COUNT(*) FROM loop_events").fetchone()[0]
    env = s.ticket_action(t["id"], "verify", by_role="rigging_crew")
    assert env.status.value == "error" and "doer can't verify their own work" in env.summary
    assert s.store.conn.execute("SELECT COUNT(*) FROM loop_events").fetchone()[0] == n0


def test_e4_assign_pm_only(tmp_path):
    s = _svc(tmp_path, until="2027-03-08T23:59")
    t = _find(s, "CRAH-101-03")
    assert s.ticket_action(t["id"], "assign", by_role="superintendent").status.value == "error"
    assert s.ticket_action(t["id"], "assign", by_role="project_manager").status.value == "ok"


def test_e5_as_of_fold_ups2b(tmp_path):
    s = _svc(tmp_path, until="2027-03-10T18:00")
    t = _find(s, "UPS-2B")
    assert s.ticket_action(t["id"], "assign", by_role="project_manager", at="2027-03-04T07:35").status.value == "ok"
    early = s.get_ticket(t["id"], as_of="2027-03-05T12:00").timeline[0]
    assert early["state"] == "assigned"
    late = s.get_ticket(t["id"], as_of="2027-03-10T18:00").timeline[0]
    assert late["state"] == "proof_submitted"
    assert late["precheck"]["passed"] is True and late["precheck"]["capture_id"] == "cap_034"
    assert late["verified_at"] is None  # a person accepts; never auto-verified
    env = s.ticket_action(t["id"], "verify", by_role="superintendent", at="2027-03-10T18:00")
    assert env.status.value == "ok" and env.timeline[0]["state"] == "verified"


def test_e6_ack_overdue(tmp_path):
    s = _svc(tmp_path, until="2027-03-04T23:59")
    t = _find(s, "UPS-2B")
    s.ticket_action(t["id"], "assign", by_role="project_manager", at="2027-03-04T07:35")
    before = s.get_ticket(t["id"], as_of="2027-03-04T11:30").timeline[0]
    assert before["escalated"] is False
    for _ in range(2):
        x = s.get_ticket(t["id"], as_of="2027-03-04T11:36").timeline[0]
    assert x["escalated"] is True and x["escalation_level"] == 1
    n = s.store.conn.execute("SELECT COUNT(*) FROM notifications WHERE role='superintendent' AND "
                             "json LIKE '%\"ack_overdue\"%' AND json LIKE ?", (f'%{t["id"]}%',)).fetchone()[0]
    assert n == 1


def test_e7_parent_per_root_cause(tmp_path):
    s = _svc(tmp_path, until="2027-03-05T18:00")
    rows = s.list_tickets(state="all").timeline
    mine = [r for r in rows if (r.get("subject") or {}).get("tag") == "CRAH-102-02"]
    assert len(mine) == 1
    p = mine[0]
    f = s.store.get_finding(p["source_id"])
    assert f.code.value == "DAMAGED_ON_ARRIVAL" and p["parent_id"] is None
    flat = s.list_tickets(state="all", flat=True).timeline
    kids = [r for r in flat if r["id"] in p["children"]]
    assert kids and all(k["source"] == "conflict" and k["parent_id"] == p["id"] for k in kids)


def test_e8_reopen_on_contradiction(tmp_path):
    s = _svc(tmp_path, until="2027-03-08T23:59")
    t = _find(s, "CRAH-101-03")
    lid = t["id"]
    at1 = s._t("2027-03-08T15:00")
    at2 = s._t("2027-03-08T15:05")
    with s.store:  # fixture: the demo proof (B3) accepted by the superintendent
        s._ticket_event(lid, "submitted", "rigging_crew", None, at1, capture_id="cap_demo_fixture")
        s._ticket_event(lid, "verified", "superintendent", None, at2)
    assert s.get_ticket(lid).timeline[0]["state"] == "verified"
    s.replay(until="2027-03-09T10:00")  # cap_030 re-sees CRAH-101-03 installed in L1-DH-102
    x = s.get_ticket(lid).timeline[0]
    assert x["state"] == "in_progress" and x["reopened_count"] == 1
    assert any(e["status"] == "reopened" and "cap_030" in (e["note"] or "") for e in x["events"])
    n = s.store.conn.execute("SELECT COUNT(*) FROM notifications WHERE role='superintendent' AND "
                             "json LIKE '%\"ticket_reopened\"%'").fetchone()[0]
    assert n == 1
    assert s.get_ticket(lid, as_of="2027-03-09T08:00").timeline[0]["state"] == "verified"  # as-of exact


def test_e9_interrupt_rule(tmp_path):
    from strata.schema import Party, ProofSpec, Severity, Ticket
    s = _svc(tmp_path, until="2027-03-02T00:00")
    now = s._t("2027-03-04T09:00")
    base = dict(id="tk_x", kind="fix", source="finding", source_id="fd_x", title="x", doer=Party(role="rigging_crew"),
                accountable="superintendent", verifier_role="superintendent", proof=ProofSpec(kind="photo_room"),
                opened_at=now, updated_at=now, severity=Severity.high, waiting_roles=["electrical_foreman"])
    far = Ticket(**base, need_by=now + timedelta(days=5))
    assert s._interrupt(far, now) == (False, None)
    near = Ticket(**base, need_by=now + timedelta(hours=20))
    assert s._interrupt(near, now)[0] is True
    assert s._interrupt(Ticket(**{**base, "waiting_roles": []}), now) == (False, None)
    assert s._interrupt(Ticket(**{**base, "severity": Severity.critical}), now)[0] is True


def test_e10_e11_legacy_loops_unchanged(tmp_path, monkeypatch):
    a = _svc(tmp_path, "a.db", until="2027-03-08T23:59")
    monkeypatch.setattr(Strata, "_sync_tickets", lambda self, t: None)
    b = _svc(tmp_path, "b.db", until="2027-03-08T23:59")
    la = a.list_loops(status="all").timeline
    lb = b.list_loops(status="all").timeline
    assert la == lb and la and all(x["id"].startswith("lp_") for x in la)
    na = [x for x in a.notifications("project_manager", limit=500).timeline if not x.get("ticket_id")]
    nb = b.notifications("project_manager", limit=500).timeline
    assert [x["id"] for x in na] == [x["id"] for x in nb]


def test_reset_restores_start(tmp_path):
    s = _svc(tmp_path, until="2027-03-08T23:59")
    t = _find(s, "CRAH-101-03")
    s.ticket_action(t["id"], "assign", by_role="project_manager")
    s.reset_workflow()
    x = s.get_ticket(t["id"]).timeline[0]
    assert x["state"] == "draft" and not x["events"]


def test_old_db_opens(tmp_path):
    p = tmp_path / "old.db"
    s = _svc(tmp_path, "old.db", until="2027-03-02T00:00")
    s.close()
    con = sqlite3.connect(p)
    con.execute("DROP TABLE step_proofs")
    con.execute("DROP TABLE promise_confirms")
    con.commit()
    con.close()
    s2 = Strata(ALPHA, db_path=p, provider="cache")
    names = {r[0] for r in s2.store.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"step_proofs", "promise_confirms"} <= names
    assert s2.list_tickets().status.value == "ok"


def test_no_outbound():
    src = (Path(__file__).resolve().parents[1] / "strata" / "tickets.py").read_text()
    assert not re.search(r"\b(smtplib|requests|httpx|twilio|urllib\.request)\b", src)
