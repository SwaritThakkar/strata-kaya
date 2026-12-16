"""Slice 1 acceptance over MCP and REST on the real engine (internal/plans/04_mcp_api.md M1-M8, M10 intents).

Alpha is copied to a scratch projects dir (uploads never touch the repo), the DB is scratch, extraction is
cache-only (no model calls), and Ask runs with no model (deterministic work intents).
"""

from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mcp.client import Client

from strata import config
from strata.schema import Envelope, Status

pytestmark = pytest.mark.anyio
ALPHA = Path(__file__).resolve().parents[1] / "data" / "projects" / "alpha"
TAG = "CRAH-101-03"
DEMO_JPG = "captures/demo/IMG_FIX_CRAH10103.jpg"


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
    run_tool("replay", "alpha", lambda svc, rt: svc.replay(until=svc._t("2027-03-08T23:59")))
    yield alpha_copy / "alpha"
    reset_runtimes()


@pytest.fixture()
def anyio_backend():
    return "asyncio"


def env_of(r) -> Envelope:
    return Envelope.model_validate(r.structured_content)


def _fix(rows: list[dict]) -> dict:
    return next(r for r in rows if r["kind"] == "fix" and (r.get("subject") or {}).get("tag") == TAG)


async def test_m1_m6_mcp_cycle(engine):
    from strata.mcp_server import mcp

    async with Client(mcp) as c:
        names = {t.name for t in (await c.list_tools()).tools}
        assert {"tickets", "dependencies", "inbox", "changes", "checklist", "crew_scores"} <= names  # M1 (+ B6, tabs)
        assert len(names) >= 18

        lst = env_of(await c.call_tool("tickets", {"action": "list", "role": "superintendent"}))  # M2
        assert lst.status == Status.ok
        t = _fix(lst.timeline)
        assert t["source"] == "finding"
        assert datetime.fromisoformat(t["need_by"]) == datetime.fromisoformat("2027-03-10T07:00:00-05:00")

        dep = env_of(await c.call_tool("dependencies", {"tag": "UPS-2B", "as_of": "2027-03-05T18:00:00"}))  # M3
        assert dep.summary == ("UPS-2B set (A-1620, Mon 8 Mar, rigging crew) ← UPS-2B on site (receiving clerk): "
                               "DEL-0412 says received 26 Feb, but the 4 Mar photo shows it in Warehouse Bay 03.")
        assert dep.timeline[0]["kind"] == "chain"
        assert any(r.get("kind") == "risk" and r.get("step") == "st:UPS-2B:set" for r in dep.timeline)

        r = await c.call_tool("tickets", {"action": "verify", "ticket_id": t["id"], "by_role": "rigging_crew"})  # M4
        assert r.is_error and "Two-person rule" in env_of(r).summary

        ing = env_of(await c.call_tool("ingest_capture", {  # M5
            "file": DEMO_JPG, "kind": "nameplate", "sim_time": "2027-03-09T16:00:00", "location_hint": "L1-DH-101",
            "ticket_id": t["id"]}))
        assert ing.status != Status.error, ing.summary
        assert any(f.code.value == "VERIFIED_MATCH" and f.subject and f.subject.tag == TAG for f in ing.findings)
        got = env_of(await c.call_tool("tickets", {"action": "get", "ticket_id": t["id"]}))
        assert got.timeline[0]["state"] == "proof_submitted" and got.timeline[0]["precheck"]["passed"] is True
        v = env_of(await c.call_tool("tickets", {"action": "verify", "ticket_id": t["id"], "by_role": "superintendent"}))
        assert v.status == Status.ok and v.timeline[0]["state"] == "verified"

        box = env_of(await c.call_tool("inbox", {"role": "commissioning_agent"}))  # M6
        assert any(n["kind"] in ("ticket_verified", "step_released") and TAG in n["title"] for n in box.timeline)
        holds = env_of(await c.call_tool("inbox", {"role": "mechanical_foreman"}))
        assert any(n["title"].startswith(f"DO NOT CONNECT {TAG}") for n in holds.timeline)
        assert any(n["title"].startswith(f"Hold lifted: {TAG}") for n in holds.timeline)
        marked = env_of(await c.call_tool("inbox", {"role": "mechanical_foreman", "mark_read": ["all"],
                                                    "unread_only": True}))
        assert marked.status == Status.ok and marked.timeline == []


def test_m7_m8_rest(engine):
    from strata.api import app

    with TestClient(app) as cl:
        r = cl.get("/api/projects/alpha/tickets", params={"role": "superintendent"})  # M7
        assert r.status_code == 200
        t = _fix(Envelope.model_validate(r.json()).timeline)
        dep = Envelope.model_validate(cl.get("/api/projects/alpha/dependencies", params={"tag": TAG}).json())
        assert dep.timeline[0]["kind"] == "chain" and dep.timeline[0]["steps"]
        pm = cl.post(f"/api/projects/alpha/tickets/{t['id']}/choose_option",
                     json={"by_role": "superintendent", "option_id": "move"})
        assert pm.status_code == 200 and pm.json()["status"] == "error"  # only the PM chooses; nothing changed
        data = (engine / DEMO_JPG).read_bytes()  # M8: the same photo, uploaded from a phone
        r = cl.post(f"/api/projects/alpha/tickets/{t['id']}/proof", files={"file": ("IMG_0001.jpg", data, "image/jpeg")},
                    data={"by_role": "rigging_crew"})
        assert r.status_code == 200, r.text
        e = Envelope.model_validate(r.json())
        assert e.timeline[0]["id"] == t["id"] and e.timeline[0]["state"] == "proof_submitted"
        assert not (engine / "captures" / "uploads").exists() or not any((engine / "captures" / "uploads").iterdir())


async def test_m10_ask_work_intents(engine):
    from strata.ask import BLOCKING, TASKS, AskAgent
    from strata.mcp_server import mcp

    for q in ("Where is CH-4B?", "what should I do?", "Is generator GEN3 ready to be set on its pad?",
              "what changed yesterday?", "Who decided to move it there?", "anything I should worry about on level 1 today?"):
        assert not TASKS.search(q) and not BLOCKING.search(q), q
    async with Client(mcp) as c:
        agent = AskAgent("alpha", c, model=None)
        env = await agent.turn("what's on me?", role="superintendent")
        assert TAG in env.answer.text and env.answer.grounded and not env.needs_human
        assert [s.tool for s in env.answer.steps] == ["tickets"]
        env = await agent.turn("what's blocking UPS-2B?", role="rigging_crew")
        assert env.answer.text.startswith("UPS-2B") and [s.tool for s in env.answer.steps] == ["dependencies"]
        bad = await agent.call("tickets", {"action": "verify", "ticket_id": "tk_x", "by_role": "superintendent"})
        assert bad.status == Status.error and "only reads" in bad.summary
