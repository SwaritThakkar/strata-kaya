"""B2 ordered dependencies acceptance tests (internal/plans/02_dependencies.md D1-D13). Alpha, cache provider."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from strata import deps
from strata.service import Strata

ALPHA = Path(__file__).resolve().parents[1] / "data" / "projects" / "alpha"


def _svc(tmp_path, until, name="t.db") -> Strata:
    s = Strata(ALPHA, db_path=tmp_path / name, provider="cache")
    s.load_planned()
    s.replay(until=until)
    return s


def _risk_keys(rs):
    return {(r.step, r.blocking) for r in rs}


def test_d1_gen03_topo_order(tmp_path):
    s = _svc(tmp_path, "2027-03-04T18:00")
    g = s._deps(s.now)
    mine = [i for i in g.order if i == "st:A-1010" or i.startswith("st:GEN-03:")]
    assert mine == ["st:A-1010", "st:GEN-03:submittal_ok", "st:GEN-03:delivered", "st:GEN-03:set", "st:GEN-03:anchored",
                    "st:GEN-03:inspected_L2", "st:GEN-03:connected", "st:GEN-03:tested", "st:GEN-03:energized"]
    st = g.steps
    assert st["st:GEN-03:delivered"].delivery_id == "DEL-0403" and st["st:GEN-03:delivered"].start == date(2027, 3, 6)
    assert st["st:GEN-03:set"].activity_id == "A-1030" and st["st:GEN-03:set"].start == date(2027, 3, 9)
    assert st["st:GEN-03:inspected_L2"].itp == "hold" and st["st:GEN-03:energized"].itp == "gate"
    assert st["st:GEN-03:tested"].cx == "L4" and g.cycles == []


def test_d2_cycle_fixture():
    order, cycles = deps.topo({"st:X": (None, 0, "", 0), "st:Y": (None, 0, "", 0), "st:Z": (None, 0, "", 0)},
                              [("st:X", "st:Y"), ("st:Y", "st:X")])
    assert cycles == [["st:X", "st:Y"]] and order == ["st:Z"]
    assert deps.frontier_ids(order + ["st:X", "st:Y"], {"st:X": ["st:Y"], "st:Y": ["st:X"], "st:Z": []},
                             {"st:X": "not_started", "st:Y": "not_started", "st:Z": "not_started"}, cycles) == ["st:Z"]


def test_d3_step_states(tmp_path):
    s = _svc(tmp_path, "2027-03-05T18:00")
    g = s._deps(s.now)
    st = lambda i: g.state(i).state  # noqa: E731
    assert st("st:A-1010") == "in_progress"
    assert st("st:UPS-2B:delivered") == "contradicted"
    assert st("st:TX-2:delivered") == "done"
    assert st("st:A-1100") == "done"
    assert st("st:CRAH-102-02:set") == "blocked"
    assert st("st:CH-4A:delivered") in ("not_started", "unknown")


def test_d4_lookahead_4mar(tmp_path):
    s = _svc(tmp_path, "2027-03-04T18:00")
    rs = s._deps(s.now).risks(3)
    r = next(r for r in rs if r.step == "st:GEN-03:delivered" and r.blocking == "st:A-1010")
    assert r.slack == -2 and r.owner == "superintendent" and r.days_ahead == 2
    assert any(r.step == "st:CRAH-102-02:set" for r in rs)
    bad = [r for r in rs if any(x in r.step for x in ("TX-2", "SWGR-MV-1", "P-CHW-1"))]
    assert not bad


def test_d5_lookahead_5mar(tmp_path):
    s = _svc(tmp_path, "2027-03-05T18:00")
    keys = _risk_keys(s._deps(s.now).risks(3))
    assert ("st:UPS-2B:set", "st:UPS-2B:delivered") in keys
    assert ("st:CH-4A:set", "st:CH-4A:delivered") in keys
    assert ("st:BUS-1A:set", "st:PDU-1A:set") in keys and ("st:BUS-1A:set", "st:PDU-1B:set") in keys
    assert not [k for k in keys if k[0] in ("st:PDU-2A:set", "st:PDU-2B:set")]


def test_d6_options(tmp_path):
    s = _svc(tmp_path, "2027-03-05T18:00")
    g = s._deps(s._t("2027-03-04T18:00"))
    r = next(r for r in g.risks(3) if r.step == "st:GEN-03:delivered")
    ops = r.options
    assert len(ops) == 3
    assert "SITE-LAYDOWN-A" in ops[0].label and ops[0].owner_role == "receiving_clerk"
    assert "DEL-0403" in ops[1].label and "2027-03-08" in ops[1].label and ops[1].owner_role == "project_manager"
    assert "queued for Amber" in ops[1].effect
    assert "cylinder break report" in ops[2].label and ops[2].owner_role == "superintendent"
    u = next(r for r in s._deps(s.now).risks(3) if r.step == "st:UPS-2B:set")
    labels = " | ".join(o.label for o in u.options)
    assert "2027-03-07" in labels and "A-1620" in labels and "LAYDOWN" not in labels.upper()


def test_d7_blocking_sentence(tmp_path):
    s = _svc(tmp_path, "2027-03-05T18:00")
    text, ev = s._deps(s.now).blocking_chain("st:UPS-2B:set")
    assert text == ("UPS-2B set (A-1620, Mon 8 Mar, rigging crew) ← UPS-2B on site (receiving clerk): DEL-0412 says "
                    "received 26 Feb, but the 4 Mar photo shows it in Warehouse Bay 03.")
    assert ev


def test_d8_ch4b_chain_and_approval(tmp_path):
    s = _svc(tmp_path, "2027-03-04T18:00")
    text, _ = s._deps(s.now).blocking_chain("st:CH-4B:set")
    assert "A-1801" in text and "RFI-0147" in text
    cid = next(r["id"] for r in s.pending_changes().timeline if (r.get("subject") or {}).get("tag") == "CH-4B")
    assert s.approve_change(cid, "project_manager").status.value == "ok"
    text2, _ = s._deps(s.now).blocking_chain("st:CH-4B:set")
    assert "A-1801" not in text2 and "L3-MECH-302" in text2


def _dep_ticket(s, step, blocking, as_of=None):
    rows = s.list_tickets(state="all", flat=True, source="dependency", as_of=as_of).timeline
    return next(r for r in rows if r["blocks"] == [step] and r["step_id"] == blocking)


def test_d9_gen03_escalates(tmp_path):
    s = _svc(tmp_path, "2027-03-06T11:00")
    t = _dep_ticket(s, "st:GEN-03:delivered", "st:A-1010")
    assert t["kind"] == "prerequisite" and t["doer"]["role"] == "superintendent"
    assert t["escalation_level"] == 2 and t["escalated"]
    f = s.store.get_finding(t["linked_findings"][0])
    assert f.code.value == "AREA_NOT_READY" and f.subject.tag == "GEN-03"
    early = _dep_ticket(s, "st:GEN-03:delivered", "st:A-1010", as_of=t["opened_at"])  # inside the ack window
    assert early["escalation_level"] == 0 and len(early["options"]) == 3
    n = s.store.conn.execute("SELECT COUNT(*) FROM notifications WHERE role='project_manager' AND json LIKE "
                             "'%\"ticket_escalated\"%' AND json LIKE ?", (f'%{t["id"]}%',)).fetchone()[0]
    assert n == 1


def test_d10_ups2b_release_and_hold(tmp_path):
    s = _svc(tmp_path, "2027-03-10T18:00")
    t = _dep_ticket(s, "st:UPS-2B:set", "st:UPS-2B:delivered")
    assert t["state"] == "proof_submitted" and t["precheck"]["capture_id"] == "cap_034"
    assert s.ticket_action(t["id"], "verify", "superintendent").status.value == "ok"
    rel = s.store.conn.execute("SELECT COUNT(*) FROM notifications WHERE role='rigging_crew' AND json LIKE "
                               "'%\"step_released\"%'").fetchone()[0]
    assert rel == 0
    rows = s.list_tickets(state="all", flat=True, source="dependency").timeline
    ins = next(r for r in rows if r["kind"] == "inspection" and r["blocks"] == ["st:UPS-2B:inspected_L2"])
    assert ins["doer"]["role"] == "commissioning_agent"
    assert ins["title"] == "L2 inspection for UPS-2B is a hold point Wed 10 Mar; not booked"


def test_d11_frontier(tmp_path):
    s = _svc(tmp_path, "2027-03-09T07:00")
    ids = {x.id for x in s._deps(s.now).frontier(role="rigging_crew")}
    assert {"st:PDU-2A:set", "st:PDU-2B:set"} <= ids
    assert not ids & {"st:GEN-03:set", "st:UPS-2B:set", "st:CRAH-102-02:set"}


def test_d12_tx2_gate_never_auto(tmp_path):
    s = _svc(tmp_path, "2027-03-08T18:00")
    ready, reasons = s._deps(s.now).gate_status("st:TX-2:energized")
    assert ready is False and any("SPEC_MISMATCH: nameplate 2500 kVA vs 3000 kVA (cap_024)" in r for r in reasons)
    rows = s.list_tickets(state="all", flat=True, source="dependency").timeline
    g = next(r for r in rows if r["kind"] == "gate" and r["step_id"] == "st:TX-2:energized")
    assert g["proof"]["kind"] == "signed_permit" and g["proof"]["safety"] is True
    assert s.ticket_action(g["id"], "authorize", "rigging_crew").status.value == "error"
    assert s.ticket_action(g["id"], "verify", "superintendent").status.value == "error"
    assert s.ticket_action(g["id"], "authorize", "superintendent").status.value == "error"  # not ready
    s.replay(until="2027-03-12T18:00")
    g2 = s.get_ticket(g["id"]).timeline[0]
    assert g2["state"] not in ("verified", "closed")


def test_tx2_no_alert(tmp_path):
    s = _svc(tmp_path, "2027-03-05T18:00")
    rows = s.list_tickets(state="all", flat=True, source="dependency").timeline
    assert not [r for r in rows if r["kind"] == "prerequisite" and "TX-2" in (r["blocks"] or [""])[0]]
    assert not [r for r in rows if r["interrupt"] and r["subject"] and r["subject"]["tag"] == "TX-2"]


def test_d13_replay_determinism(tmp_path):
    out = []
    for n in ("a.db", "b.db"):
        s = _svc(tmp_path, "2027-03-10T18:00", n)
        rs = sorted((r.step, r.blocking, r.why) for r in s._deps(s._t("2027-03-05T18:00")).risks(3))
        tk = sorted(r["id"] for r in s.list_tickets(state="all", flat=True).timeline)
        nt = sorted(r[0] for r in s.store.conn.execute("SELECT id FROM notifications"))
        out.append((rs, tk, nt))
        s.close()
    assert out[0] == out[1]


def test_dependencies_envelope(tmp_path):
    s = _svc(tmp_path, "2027-03-05T18:00")
    env = s.dependencies(tag="UPS-2B")
    assert env.status.value == "ok" and env.summary.startswith("UPS-2B set (A-1620")
    kinds = {r["kind"] for r in env.timeline}
    assert {"chain", "risk"} <= kinds
