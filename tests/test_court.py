"""B6 contradicting decisions (internal/plans/06_contradiction_court.md K1-K8) plus its MCP / REST slice.

Alpha, cache provider (no model calls), a fresh DB per test. The case: CRAH-102-02. A = the 4 Mar meeting
("We send it back on an RMA, do not set it.", dec:cap_016#d3); B = the 5 Mar voice note (cap_018 d1/d3/d4).
"""

from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mcp.client import Client

from strata import config
from strata.schema import Envelope, FindingCode, Status
from strata.service import Strata
from strata.tickets import is_temporary

ALPHA = Path(__file__).resolve().parents[1] / "data" / "projects" / "alpha"
TAG = "CRAH-102-02"
A_DEC = "dec:cap_016#d3"
B_DECS = {"dec:cap_018#d1", "dec:cap_018#d3", "dec:cap_018#d4"}
TOLD = {"superintendent", "receiving_clerk", "project_engineer"}


def _svc(tmp_path, until="2027-03-05T09:00") -> Strata:
    s = Strata(ALPHA, db_path=tmp_path / "c.db", provider="cache")
    s.load_planned()
    s.replay(until=until)
    return s


def _picks(s: Strata, as_of=None) -> list[dict]:
    return [r for r in s.list_tickets(state="all", flat=True, as_of=as_of).timeline if r["kind"] == "pick"]


def _court(s: Strata, as_of=None) -> dict:
    rows = [r for r in _picks(s, as_of) if (r.get("subject") or {}).get("tag") == TAG]
    assert len(rows) == 1, rows
    return rows[0]


def _conflicts(s: Strata) -> list:
    return sorted((f for f in s.store.findings(states=None) if f.code == FindingCode.conflicting_decisions
                   and f.subject and f.subject.tag == TAG), key=lambda f: f.id)


def _opt(t: dict, oid: str) -> dict:
    return next(o for o in t["options"] if o["id"] == oid)


def _notes(s: Strata, role: str, kind: str) -> list[dict]:
    return [n for n in s.notifications(role, limit=500).timeline if n["kind"] == kind]


def test_k1_one_pick_ticket(tmp_path):
    s = _svc(tmp_path, until="2027-03-05T08:00")
    t = _court(s)
    assert t["doer"]["role"] == t["accountable"] == "project_manager"
    assert t["verifier_role"] == "project_manager"
    assert [o["id"] for o in t["options"]] == ["A", "B", "need_engineer"]
    assert sorted(t["source_ids"]) == [f.id for f in _conflicts(s)] and len(t["source_ids"]) == 3
    assert f"st:{TAG}:set" in t["blocks"]
    assert set(t["waiting_roles"]) >= TOLD and "project_manager" not in t["waiting_roles"]
    parent = next(r for r in s.list_tickets(state="all").timeline if r["id"] == t["parent_id"])
    assert parent["kind"] == "fix" and parent["source"] == "finding" and t["id"] in parent["children"]
    # the authority role is told in-app that a pick waits; nobody else gets an assignment
    assert any(n["ticket_id"] == t["id"] for n in _notes(s, "project_manager", "pick_needed"))
    assert not any(n["ticket_id"] == t["id"] for n in _notes(s, "project_engineer", "ticket_assigned"))


def test_k2_clip_evidence(tmp_path):
    s = _svc(tmp_path, until="2027-03-05T08:00")
    t = _court(s)
    a, b = _opt(t, "A")["source"], _opt(t, "B")["source"]
    assert a["decision_ids"] == [A_DEC] and set(b["decision_ids"]) == B_DECS
    assert a["capture_id"] == "cap_016" and a["source_kind"] == "meeting" and 120 <= a["t_start"] <= 140
    assert b["capture_id"] == "cap_018" and b["source_kind"] == "voice" and 0 <= b["t_start"] <= 16
    for side in (a, b):
        ev = s.store.get_evidence(side["evidence_id"])
        assert ev is not None and ev.source_kind == "audio" and ev.locator.t_start == side["t_start"]
        assert side["speaker_role"] is None  # no diarization: the UI says "role not stated"
    assert a["quotes"] == ["We send it back on an RMA, do not set it."]
    assert datetime.fromisoformat(a["said_at"]) < datetime.fromisoformat(b["said_at"])


def test_k3_impact(tmp_path):
    s = _svc(tmp_path, until="2027-03-05T08:00")
    t = _court(s)
    ia, ib = _opt(t, "A")["impact"], _opt(t, "B")["impact"]
    recs = ia["records"]
    assert any(r["record"] == "schedule" and r["ref"] == "A-1510" and f"cancelled for {TAG}" in r["text"] for r in recs)
    assert any(r["record"] == "po_line" and r["ref"].startswith("PO-30119") and "return" in r["text"] for r in recs)
    assert ia["schedule"] == ib["schedule"] == "A-1510"
    for imp in (ia, ib):
        assert imp["work_done"].startswith("None") and "L1-DOCK-120" in imp["work_done"] and "cap_006" in imp["work_done"]
        assert set(imp["told"]) >= TOLD
    assert _opt(t, "need_engineer")["owner_role"] == "project_engineer"


def test_k4_precision(tmp_path):
    s = _svc(tmp_path, until=None)
    tags = [(r.get("subject") or {}).get("tag") for r in _picks(s)]
    assert "PDU-2B" not in tags and "CH-4B" not in tags
    assert tags.count(TAG) == 1
    assert is_temporary("we'll land it in data hall 101 for now, over by column C4, temporary")
    assert is_temporary("Put it there temporarily") and not is_temporary("We send it back on an RMA, do not set it.")


def test_k5_wrong_role_writes_nothing(tmp_path):
    s = _svc(tmp_path)
    fid = _court(s)["source_ids"][0]
    n0 = s.store.conn.execute("SELECT (SELECT COUNT(*) FROM change_answers) + (SELECT COUNT(*) FROM notifications)"
                              " + (SELECT COUNT(*) FROM loop_events)").fetchone()[0]
    env = s.pick_decision(fid, keep="A", by_role="superintendent", at="2027-03-05T09:00")
    assert env.status == Status.error and "project manager" in env.summary
    n1 = s.store.conn.execute("SELECT (SELECT COUNT(*) FROM change_answers) + (SELECT COUNT(*) FROM notifications)"
                              " + (SELECT COUNT(*) FROM loop_events)").fetchone()[0]
    assert n1 == n0 and not any(f.resolved for f in _conflicts(s))
    assert s.pick_decision(fid, keep="C", by_role="project_manager").status == Status.error


def test_k6_pick_a(tmp_path):
    s = _svc(tmp_path)
    t0 = _court(s)
    env = s.pick_decision(t0["source_ids"][1], keep="A", by_role="project_manager", at="2027-03-05T09:00")
    assert env.status == Status.ok, env.summary
    t = _court(s)
    assert t["state"] == "verified" and t["chosen_option"] == "A"
    assert all(f.resolved for f in _conflicts(s))
    for role in TOLD:
        fin = [n for n in _notes(s, role, "decision_final") if n["ticket_id"] == t["id"]]
        assert len(fin) == 1 and fin[0]["title"].startswith(f"Final: {TAG} goes back on RMA; do not set it")
        assert "sent" not in fin[0]["body"].lower()
    ans = {c["decision_id"]: c for c in s.pending_changes(include_answered=True).timeline}
    assert ans[A_DEC]["status"] == "approved"
    # history kept: the losing decisions are still on record, marked superseded
    dec = {d["decision_id"]: d for d in s.what_was_decided(topic=TAG).timeline}
    assert B_DECS <= set(dec) and all(dec[d]["status"] == "superseded" for d in B_DECS)
    # idempotent; a different final pick afterwards is refused
    again = s.pick_decision(t0["id"], keep="A", by_role="project_manager")
    assert again.status == Status.ok and "already" in again.summary.lower()
    assert len(_notes(s, "superintendent", "decision_final")) == 1
    assert s.pick_decision(t0["id"], keep="B", by_role="project_manager").status == Status.error
    # the pick is not re-asked: no backdated approval requests for the superseded voice note
    assert not any("as planned" in n["title"] for n in _notes(s, "project_manager", "approval_needed"))


def test_k7_pick_b(tmp_path):
    s = _svc(tmp_path)
    t0 = _court(s)
    env = s.pick_decision(t0["source_ids"][0], keep="dec:cap_018#d3", by_role="project_manager",
                          at="2027-03-05T09:00")
    assert env.status == Status.ok, env.summary
    assert _court(s)["chosen_option"] == "B"
    ans = {c["decision_id"]: c for c in s.pending_changes(include_answered=True).timeline}
    assert ans[A_DEC]["status"] == "rejected" and "superseded by PM pick" in (ans[A_DEC]["note"] or "")
    chain = next(r for r in s.dependencies(tag=TAG).timeline if r["kind"] == "chain")
    assert next(x for x in chain["steps"] if x["name"] == "set")["activity_id"] == "A-1510"
    dmg = next(r for r in s.list_tickets(state="all", flat=True).timeline
               if r["source"] == "finding" and (r.get("subject") or {}).get("tag") == TAG and r["kind"] == "fix")
    assert dmg["state"] not in ("verified", "closed", "superseded")
    fin = _notes(s, "superintendent", "decision_final")
    assert len(fin) == 1 and fin[0]["title"].startswith(f"Final: {TAG} stays")


def test_k8_need_engineer(tmp_path):
    s = _svc(tmp_path)
    t0 = _court(s)
    env = s.pick_decision(t0["id"], keep="need_engineer", by_role="project_manager", at="2027-03-05T09:00")
    assert env.status == Status.ok, env.summary
    rfi = [r for r in s.list_tickets(state="all", flat=True).timeline
           if r["kind"] == "records" and r["source"] == "conflict" and r["doer"]["role"] == "project_engineer"]
    assert len(rfi) == 1 and rfi[0]["state"] == "assigned"
    assert datetime.fromisoformat(rfi[0]["need_by"]) == datetime.fromisoformat("2027-03-09T07:00:00-05:00")
    t = _court(s)
    assert t["state"] not in ("verified", "closed", "superseded") and t["chosen_option"] == "need_engineer"
    assert not any(f.resolved for f in _conflicts(s))
    chain = next(r for r in s.dependencies(tag=TAG).timeline if r["kind"] == "chain")
    assert next(x for x in chain["steps"] if x["name"] == "set")["state"] == "blocked"
    # the engineer's answer still needs a final pick, which is allowed after need_engineer
    assert s.pick_decision(t0["id"], keep="A", by_role="project_manager").status == Status.ok
    assert _court(s)["state"] == "verified"


def test_choose_option_routes_to_pick(tmp_path):
    s = _svc(tmp_path)
    t0 = _court(s)
    env = s.ticket_action(t0["id"], "choose_option", by_role="project_manager", option_id="B")
    assert env.status == Status.ok, env.summary
    assert all(f.resolved for f in _conflicts(s)) and _court(s)["state"] == "verified"


# ---------------------------------------------------------------- MCP `changes` + REST, on the real engine

@pytest.fixture(scope="module")
def alpha_copy(tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("projects")
    shutil.copytree(ALPHA, root / "alpha", ignore=shutil.ignore_patterns("uploads"))
    return root


@pytest.fixture()
def engine(alpha_copy, tmp_path, monkeypatch):
    monkeypatch.setenv("STRATA_PROJECTS_DIR", str(alpha_copy))
    monkeypatch.setenv("STRATA_STUB", "0")
    monkeypatch.setenv("STRATA_PROVIDER", "cache")
    monkeypatch.setenv("STRATA_PROJECT", "alpha")
    monkeypatch.delenv("STRATA_AUTO_REPLAY", raising=False)
    monkeypatch.delenv("STRATA_WRITE_TOKEN", raising=False)
    monkeypatch.setattr(config, "DB_DIR", tmp_path / "db")
    from strata.mcp_server import reset_runtimes, run_tool

    reset_runtimes()
    run_tool("replay", "alpha", lambda svc, rt: svc.replay(until=svc._t("2027-03-05T09:00")))
    yield alpha_copy / "alpha"
    reset_runtimes()


@pytest.fixture()
def anyio_backend():
    return "asyncio"


def env_of(r) -> Envelope:
    return Envelope.model_validate(r.structured_content)


@pytest.mark.anyio
async def test_mcp_changes_list_and_pick(engine):
    from strata.mcp_server import mcp

    async with Client(mcp) as c:
        tools = {t.name: t for t in (await c.list_tools()).tools}
        assert tools["changes"].annotations.read_only_hint is False and len(tools["changes"].description) > 200
        env = env_of(await c.call_tool("changes", {"action": "list"}))
        assert env.status == Status.needs_human and env.needs_human and env.human_question
        court = next(r for r in env.timeline if r.get("kind") == "pick")
        assert court["subject"]["tag"] == TAG
        bad = await c.call_tool("changes", {"action": "pick", "finding_id": court["source_ids"][0], "keep": "A",
                                            "by_role": "superintendent"})
        assert bad.is_error and "project manager" in env_of(bad).summary
        ok = env_of(await c.call_tool("changes", {"action": "pick", "finding_id": court["source_ids"][0],
                                                  "keep": "A", "by_role": "project_manager"}))
        assert ok.status == Status.ok and "sent" not in ok.summary.lower()
        assert next(r for r in ok.timeline if r.get("kind") == "pick")["state"] == "verified"
        miss = env_of(await c.call_tool("changes", {"action": "approve", "by_role": "project_manager"}))
        assert miss.status == Status.error and "change_id" in miss.summary


def test_rest_changes_and_pick(engine):
    from strata.api import app

    c = TestClient(app)
    r = c.get("/api/projects/alpha/changes", params={"view": "approvals", "include_answered": True})
    assert r.status_code == 200
    rows = r.json()["timeline"]
    court = next(x for x in rows if x.get("kind") == "pick")
    chg = next(x for x in rows if x.get("decision_id") == "dec:cap_016#d1")  # CH-4B move, pending
    assert c.get("/api/projects/alpha/changes", params={"limit": 3}).json()["cursor"] is not None  # feed unchanged
    no = c.post(f"/api/projects/alpha/changes/{chg['id']}/approve", json={"by_role": "rigging_crew"})
    assert no.status_code == 200 and no.json()["status"] == "error"
    yes = c.post(f"/api/projects/alpha/changes/{chg['id']}/approve", json={"by_role": "project_manager"})
    assert yes.status_code == 200 and yes.json()["status"] == "ok"
    p = c.post(f"/api/projects/alpha/conflicts/{court['source_ids'][0]}/pick",
               json={"keep": "B", "by_role": "project_manager", "note": "keep it, swap the panel"})
    assert p.status_code == 200 and p.json()["status"] == "ok", p.json()["summary"]
    assert c.post("/api/projects/alpha/conflicts/fd_nope/pick",
                  json={"keep": "A", "by_role": "project_manager"}).json()["status"] == "no_match"
