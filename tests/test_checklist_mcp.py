"""Checklist + Crew over MCP and REST: one test per action (list, cascade, ack, done, cant_do, inbox read/mark,
crew_scores). Reuses the slice-1 fixtures (alpha copy, scratch DB, cache provider)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from mcp.client import Client

from tests.test_mcp_tickets import alpha_copy, anyio_backend, engine, env_of  # noqa: F401

pytestmark = pytest.mark.anyio


async def _approved(c) -> tuple[str, dict]:
    rows = env_of(await c.call_tool("changes", {"action": "list", "include_answered": True})).timeline
    cid = next(r["id"] for r in rows if r.get("decision_id") == "dec:cap_016#d1")  # CH-4B move
    assert env_of(await c.call_tool("changes", {"action": "approve", "change_id": cid,
                                                "by_role": "project_manager"})).status.value == "ok"
    row = env_of(await c.call_tool("checklist", {"action": "cascade", "change_id": cid})).timeline[0]
    return cid, {k["role"]: k for k in row["children"]}


async def test_mcp_checklist_list_and_cascade(engine):
    from strata.mcp_server import mcp

    async with Client(mcp) as c:
        cid, kids = await _approved(c)
        assert {"rigging_crew", "mechanical_foreman", "commissioning_agent"} <= set(kids)
        pm = env_of(await c.call_tool("checklist", {"action": "list", "role": "project_manager"}))
        assert any(r["kind"] == "change" and r["change_id"] == cid for r in pm.timeline)
        mine = env_of(await c.call_tool("checklist", {"action": "list", "role": "rigging_crew"}))
        assert any(r["ticket_id"] == kids["rigging_crew"]["ticket_id"] for r in mine.timeline)


async def test_mcp_checklist_ack(engine):
    from strata.mcp_server import mcp

    async with Client(mcp) as c:
        _, kids = await _approved(c)
        env = env_of(await c.call_tool("checklist", {"action": "ack", "ticket_id": kids["rigging_crew"]["ticket_id"],
                                                     "by_role": "rigging_crew"}))
        assert env.status.value == "ok" and env.timeline[0]["state"] == "acknowledged"


async def test_mcp_checklist_done(engine):
    from strata.mcp_server import mcp

    async with Client(mcp) as c:
        _, kids = await _approved(c)
        env = env_of(await c.call_tool("checklist", {"action": "done", "by_role": "commissioning_agent",
                                                     "ticket_id": kids["commissioning_agent"]["ticket_id"],
                                                     "note": "re-planned"}))
        assert env.status.value == "ok" and env.timeline[0]["state"] == "proof_submitted"


async def test_mcp_checklist_cant_do(engine):
    from strata.mcp_server import mcp

    async with Client(mcp) as c:
        _, kids = await _approved(c)
        tid = kids["mechanical_foreman"]["ticket_id"]
        no = env_of(await c.call_tool("checklist", {"action": "cant_do", "ticket_id": tid,
                                                    "by_role": "mechanical_foreman"}))
        assert no.status.value == "error"
        yes = env_of(await c.call_tool("tickets", {"action": "cant_do", "ticket_id": tid,
                                                   "by_role": "mechanical_foreman", "note": "pipe not on site"}))
        assert yes.status.value == "ok" and "pipe not on site" in yes.summary


async def test_mcp_inbox_read_and_mark(engine):
    from strata.mcp_server import mcp

    async with Client(mcp) as c:
        _, kids = await _approved(c)
        await c.call_tool("checklist", {"action": "ack", "ticket_id": kids["rigging_crew"]["ticket_id"],
                                        "by_role": "rigging_crew"})
        box = env_of(await c.call_tool("inbox", {"role": "project_manager", "unread_only": True}))
        n = next(x for x in box.timeline if x["kind"] == "checklist_acked")
        after = env_of(await c.call_tool("inbox", {"role": "project_manager", "unread_only": True,
                                                   "mark_read": [n["id"]]}))
        assert all(x["id"] != n["id"] for x in after.timeline)


async def test_mcp_crew_scores(engine):
    from strata.mcp_server import mcp

    async with Client(mcp) as c:
        env = env_of(await c.call_tool("crew_scores", {}))
        assert env.status.value == "ok" and env.timeline[-1]["kind"] == "rules"
        for r in env.timeline[:-1]:
            assert len(r["events"]["assigned"]) == r["assigned"]
            assert r["enough"] or r["note"] == "not enough work yet"


def test_rest_checklist_cascade_crew(engine):
    from strata.api import app

    c = TestClient(app)
    rows = c.get("/api/projects/alpha/changes", params={"view": "approvals", "include_answered": True}).json()["timeline"]
    cid = next(x["id"] for x in rows if x.get("decision_id") == "dec:cap_016#d1")
    assert c.post(f"/api/projects/alpha/changes/{cid}/approve", json={"by_role": "project_manager"}).json()["status"] == "ok"
    casc = c.get(f"/api/projects/alpha/changes/{cid}/cascade").json()
    assert casc["status"] == "ok" and casc["timeline"][0]["total"] == 4
    tid = casc["timeline"][0]["children"][0]["ticket_id"]
    role = casc["timeline"][0]["children"][0]["role"]
    r = c.post(f"/api/projects/alpha/tickets/{tid}/cant_do", json={"by_role": role, "note": "blocked"}).json()
    assert r["status"] == "ok"
    assert c.get("/api/projects/alpha/checklist", params={"role": "project_manager"}).json()["status"] == "ok"
    assert c.get("/api/projects/alpha/crew", params={"period": "week"}).json()["status"] == "ok"
