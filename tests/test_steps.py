"""Build Steps (internal/plans/10_build_steps.md phase A): the instruction book, its 4 planted catches with their
near-misses, look-ahead, tickets, MCP `build_steps` + ingest_capture(step_id) and REST /steps, /elements."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mcp.client import Client

from strata.service import Strata
from strata.templates import RULES, TEMPLATES, TRADE_TEMPLATES, library
from tests.test_mcp_tickets import alpha_copy, anyio_backend, engine, env_of  # noqa: F401

ALPHA = Path(__file__).resolve().parents[1] / "data" / "projects" / "alpha"
NOW = "2027-03-10T18:00"


@pytest.fixture(scope="module")
def svc(tmp_path_factory):
    s = Strata(ALPHA, db_path=tmp_path_factory.mktemp("steps") / "s.db", provider="cache")
    s.load_planned()
    s.replay()
    yield s
    s.close()


def _rows(env, kind):
    return [r for r in env.timeline if r["kind"] == kind]


def test_library_one_graph_and_cited_rules(svc):
    types = {x["type"] for x in library()}
    assert set(TEMPLATES) <= types and {"footing", "column", "beam", "wall", "trench", "conduit"} <= types
    trades = {v["trade"] for v in TRADE_TEMPLATES.values()} | {"equipment"}
    assert trades == {"earthworks", "concrete", "steel", "mep", "drywall", "equipment"}
    assert "1926.752(a)(1)" in RULES["osha_752a1"]["cite"] and "2 bolts" in RULES["osha_756a1"]["plain"]
    b = svc._book(svc._t(NOW))
    assert len(b.elements) >= 30 and not b.cycles
    # the equipment chain is the B2 chain itself (same ids), linked to a trade step
    assert "st:CRAH-101-03:connected" in b.steps and "bs:CHW-101-03:inspected" in b.preds["st:CRAH-101-03:connected"]


def test_four_planted_catches(svc):
    env = svc.build_steps("list", as_of=NOW)
    got = {r["step"]: r["catch"] for r in _rows(env, "catch")}
    assert got == {"bs:F-C4:strip": "too_early", "bs:W-111-N:board": "out_of_order",
                   "bs:B-2-14:set": "wrong_piece", "bs:T-07:backfill": "skipped"}


def test_near_misses_do_not_fire(svc):
    cases = [
        ("2027-03-09T12:00", [("a", "2027-03-08T16:00:00-05:00", "Rough-in inspection passed CND-111-N and FA-111-N.", None),
                              ("b", "2027-03-09T08:00:00-05:00", "W-111-N board hung.", None)], "bs:W-111-N:board"),
        ("2027-03-10T12:00", [("c", "2027-03-10T08:00:00-05:00", "Stripped the forms on F-C4, day 8.", None)], "bs:F-C4:strip"),
        ("2027-03-08T12:00", [("d", "2027-03-08T10:20:00-05:00", "PIECE MARK B-2-14", "D/3-4")], "bs:B-2-14:set"),
        ("2027-03-09T18:00", [("e", "2027-03-04T15:00:00-05:00", "Compaction test T-07 passed.", None),
                              ("f", "2027-03-09T14:00:00-05:00", "Backfill T-07 complete.", None)], "bs:T-07:backfill"),
    ]
    for as_of, caps, sid in cases:
        rows = [{"capture_id": c, "sim_time": t, "text": x, **({"location_hint": h} if h else {})} for c, t, x, h in caps]
        env = svc.build_steps("list", as_of=as_of, captures=rows)
        assert not _rows(env, "catch"), (sid, _rows(env, "catch"))
        assert next(r for r in _rows(env, "step") if r["id"] == sid)["state"] == "done"


def test_catch_tickets_owner_proof_need_by(svc):
    rows = svc.list_tickets(state="all", flat=True, as_of=NOW).timeline
    mine = {r["source_id"]: r for r in rows if r["source_id"].startswith("steps:stc_")}
    assert len(mine) == 4
    for r in mine.values():
        assert r["doer"]["role"] and r["proof"]["kind"] and r["need_by"] and r["verifier_role"] != r["doer"]["role"]


def test_next_and_role_view(svc):
    nxt = svc.build_steps("next", crew="steel_foreman", as_of=NOW)
    assert nxt.timeline[0]["kind"] == "next" and nxt.timeline[0]["id"] == "bs:C-C3:set"
    lst = svc.build_steps("list", crew="electrical_foreman", as_of=NOW)
    assert {r["owner"] for r in _rows(lst, "step")} == {"electrical_foreman"}
    assert _rows(lst, "rule")  # rules for my trade, in plain words
    pm = svc.build_steps("list", crew="project_manager", as_of=NOW)
    assert len(_rows(pm, "step")) > len(_rows(lst, "step"))
    why = svc.build_steps("why_blocked", element="C-C4", as_of=NOW)
    assert "F-C4" in why.summary


def test_prove_step_in_order_and_out_of_order(tmp_path):
    s = Strata(ALPHA, db_path=tmp_path / "p.db", provider="cache")
    try:
        s.load_planned()
        s.replay(until=s._t("2027-03-09T12:00"))
        bad = s.ingest_capture(None, note="W-111-N tape done", by_role="drywall_foreman", step_id="bs:W-111-N:tape")
        assert bad.timeline[0]["verdict"] == "out_of_order" and bad.timeline[0]["catch"]["ticket_id"]
        ok = s.ingest_capture(None, note="pressure test held 2 h", by_role="mechanical_foreman",
                              step_id="bs:CHW-101-03:pressure_test")
        assert ok.timeline[0]["verdict"] == "proved"
        assert s.build_steps("explain", element="CHW-101-03").timeline[2]["state"] == "done"
    finally:
        s.close()




@pytest.mark.anyio
async def test_mcp_build_steps_and_prove(engine):
    from strata.mcp_server import mcp

    async with Client(mcp) as c:
        tools = {t.name: t for t in (await c.list_tools()).tools}
        assert tools["build_steps"].annotations.read_only_hint is True
        for action in ("next", "list", "explain", "why_blocked"):
            env = env_of(await c.call_tool("build_steps", {"action": action, "element": "W-111-N"}))
            assert env.status.value == "ok", (action, env.summary)
        env = env_of(await c.call_tool("ingest_capture", {"note": "CHW-101-03 pressure test held", "by_role":
                                                          "mechanical_foreman", "step_id": "bs:CHW-101-03:pressure_test"}))
        assert env.timeline[0]["verdict"] == "proved"


def test_rest_steps_elements(engine):
    from strata.api import app

    c = TestClient(app)
    lst = c.get("/api/projects/alpha/steps", params={"area": "elec111"}).json()
    assert any(r["kind"] == "element" and r["id"] == "W-111-N" for r in lst["timeline"])
    one = c.get("/api/projects/alpha/steps/bs:W-111-N:board", params={"view": "why_blocked"}).json()
    assert one["status"] == "ok" and one["timeline"][0]["kind"] == "blocked"
    el = c.get("/api/projects/alpha/elements/F-C4").json()
    assert el["timeline"][0]["kind"] == "element"
    pr = c.post("/api/projects/alpha/steps/bs:CHW-101-03:rough_in/proof", json={"by_role": "mechanical_foreman",
                                                                               "note": "piped"}).json()
    assert pr["status"] == "ok"
