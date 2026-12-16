"""MCP server: tool listing, output schemas, structured content, errors, resources, transports."""

from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
from typing import get_args

import pytest
from mcp.client import Client

from strata.mcp_server import CaptureKindLit, LayerLit, mcp
from strata.schema import CaptureKind, Envelope, Layer, Status

pytestmark = pytest.mark.anyio

TOOLS = {
    "ingest_capture", "ingest_site_walk", "verify_location", "where_is", "what_was_decided",
    "get_changes", "site_snapshot", "explain_finding", "resolve_finding", "graph_context", "resolve_reference",
    "ask_site", "tickets", "dependencies", "inbox", "changes", "checklist", "crew_scores", "site_fly", "build_steps",
}
WRITERS = {"ingest_capture", "ingest_site_walk", "resolve_finding", "ask_site", "tickets", "inbox", "changes",
           "checklist", "site_fly"}


def env_of(result) -> Envelope:
    assert result.structured_content is not None, "tool did not emit structuredContent"
    env = Envelope.model_validate(result.structured_content)
    assert result.content and result.content[0].type == "text"
    assert "\n" not in result.content[0].text, "first text block must be a one-line summary"
    assert result.content[0].text.startswith(f"[{env.status.value}]")
    return env


def test_literals_match_schema_enums():
    assert set(get_args(CaptureKindLit)) == {k.value for k in CaptureKind}
    assert set(get_args(LayerLit)) == {v.value for v in Layer}


async def test_list_tools_have_output_schema_and_annotations(project):
    async with Client(mcp) as c:
        tools = {t.name: t for t in (await c.list_tools()).tools}
    assert set(tools) == TOOLS
    for name, t in tools.items():
        assert t.output_schema, f"{name} has no outputSchema"
        props = t.output_schema["properties"]
        for key in ("schema", "status", "confidence", "needs_human", "findings", "evidence", "provenance_hash"):
            assert key in props, f"{name} outputSchema lacks {key}"
        assert "project_id" in t.input_schema["properties"]
        assert len(t.description or "") > 200, f"{name} docstring too thin for an agent"
        assert t.annotations is not None
        assert t.annotations.read_only_hint is (name not in WRITERS), name
    assert tools["resolve_finding"].annotations.idempotent_hint is True
    assert tools["ingest_capture"].annotations.idempotent_hint is False
    assert tools["tickets"].annotations.idempotent_hint is False
    assert tools["dependencies"].annotations.idempotent_hint is True
    assert tools["inbox"].annotations.idempotent_hint is True
    assert {"ticket_id", "by_role"} <= set(tools["ingest_capture"].input_schema["properties"])
    assert "ctx" not in tools["tickets"].input_schema["properties"]
    kind = json.dumps(tools["ingest_capture"].input_schema["properties"]["kind"])
    assert "nameplate" in kind and "whiteboard" in kind
    assert "decision" in json.dumps(tools["site_snapshot"].input_schema["properties"]["layer"])


async def test_call_every_tool(project):
    async with Client(mcp) as c:
        ing = env_of(await c.call_tool("ingest_capture", {
            "project_id": "demo", "file": "captures/photo1.jpg", "kind": "photo",
            "sim_time": "2026-11-02T08:00:00", "location_hint": "R-101", "device_id": "dev_1"}))
        assert ing.status in (Status.ok, Status.needs_human) and ing.findings
        assert ing.as_of.utcoffset() is not None
        ev_ids = {e.id for e in ing.evidence}
        for f in ing.findings:
            for claim in (f.expected, f.observed, f.decision):
                if claim:
                    assert set(claim.evidence_ids) <= ev_ids, "every cited evidence id is in envelope.evidence"
        fid = ing.findings[0].id

        walk = env_of(await c.call_tool("ingest_site_walk", {
            "project_id": "demo", "file": "captures/note1.wav", "started_at": "2026-11-02T09:00:00-05:00"}))
        assert walk.status != Status.error

        calls = [
            ("verify_location", {"room_id": "R-102"}),
            ("where_is", {"query": "EQ-9", "as_of": "2026-11-05T12:00:00-05:00"}),
            ("what_was_decided", {"topic": "EQ-9", "since": "2026-11-01T00:00:00Z"}),
            ("get_changes", {"limit": 10}),
            ("site_snapshot", {"as_of": "2026-11-03T00:00:00-05:00", "layer": "observed"}),
            ("site_snapshot", {}),
            ("explain_finding", {"finding_id": fid}),
            ("graph_context", {"entities": ["EQ-9"], "room_id": "R-102"}),
            ("resolve_reference", {"text": "EQ 9", "room_hint": "R-101"}),
            ("resolve_finding", {"finding_id": fid, "resolution": "RFI issued", "by_role": "superintendent"}),
            ("resolve_finding", {"finding_id": fid, "resolution": "RFI issued", "by_role": "superintendent"}),
            ("tickets", {"action": "list", "role": "superintendent"}),
            ("tickets", {"action": "get", "ticket_id": "tk_stub0001"}),
            ("tickets", {"action": "assign", "ticket_id": "tk_stub0001", "by_role": "project_manager"}),
            ("dependencies", {}),
            ("dependencies", {"tag": "EQ-9"}),
            ("inbox", {"role": "superintendent"}),
            ("inbox", {"role": "superintendent", "mark_read": ["all"]}),
            ("changes", {"action": "list"}),
            ("changes", {"action": "approve", "change_id": "chg_stub0001", "by_role": "project_manager"}),
            ("changes", {"action": "pick", "finding_id": "fd_stub", "keep": "A", "by_role": "project_manager"}),
            ("ingest_capture", {"file": "captures/photo1.jpg", "ticket_id": "tk_stub0001", "by_role": "rigging_crew"}),
        ]
        for name, args in calls:
            env = env_of(await c.call_tool(name, {"project_id": "demo", **args}))
            assert env.status != Status.error, (name, env.summary)
            assert env.project_id == "demo"

        changes = env_of(await c.call_tool("get_changes", {}))
        assert changes.cursor is not None
        again = env_of(await c.call_tool("get_changes", {"cursor": changes.cursor}))
        assert not again.findings, "nothing new after the cursor"

        snap = env_of(await c.call_tool("site_snapshot", {"as_of": "2026-11-06T00:00:00-05:00"}))
        assert snap.snapshot is not None and snap.snapshot.nodes


async def test_errors_come_back_as_envelopes(project):
    async with Client(mcp) as c:
        cases = [
            ("where_is", {"query": "x", "project_id": "nope"}, "Unknown project"),
            ("where_is", {"query": "x", "project_id": "../etc"}, "Unknown project"),
            ("site_snapshot", {"as_of": "yesterday"}, "ISO 8601"),
            ("ingest_capture", {"file": "captures/missing.jpg"}, "not found"),
            ("ingest_capture", {}, "Provide `file`"),
            ("ingest_capture", {"content_base64": "!!!", "filename": "x.jpg"}, "Error"),
            ("tickets", {"action": "get"}, "needs ticket_id"),
            ("tickets", {"action": "verify", "ticket_id": "tk_stub0001"}, "needs by_role"),
            ("tickets", {"action": "list", "role": "boss"}, "Unknown role"),
            ("inbox", {"role": "boss"}, "Unknown role"),
            ("changes", {"action": "pick", "by_role": "project_manager"}, "needs finding_id"),
            ("changes", {"action": "reject", "change_id": "chg_x"}, "needs by_role"),
            ("ingest_capture", {"file": "captures/photo1.jpg", "ticket_id": "tk_x", "by_role": "boss"}, "Unknown role"),
        ]
        for name, args, needle in cases:
            r = await c.call_tool(name, args)
            assert r.is_error
            env = env_of(r)
            assert env.status == Status.error and env.confidence == 0.0
            assert needle.lower() in env.summary.lower(), env.summary


async def test_engine_exception_becomes_error_envelope(project, monkeypatch):
    from strata._stub_service import StubStrata

    def boom(self, *a, **k):
        raise RuntimeError("engine exploded")

    monkeypatch.setattr(StubStrata, "where_is", boom)
    async with Client(mcp) as c:
        env = env_of(await c.call_tool("where_is", {"query": "EQ-9"}))
    assert env.status == Status.error and "engine exploded" in env.summary


async def test_base64_upload_saved_to_uploads(project):
    import base64

    async with Client(mcp) as c:
        env = env_of(await c.call_tool("ingest_capture", {
            "content_base64": base64.b64encode(b"\xff\xd8\xffhello").decode(), "filename": "gate slip.jpg", "kind": "slip"}))
    assert env.status != Status.error
    assert (project / "captures" / "uploads" / "gate_slip.jpg").is_file()


async def test_resources(project):
    async with Client(mcp) as c:
        uris = {str(r.uri) for r in (await c.list_resources()).resources}
        templates = {t.uri_template for t in (await c.list_resource_templates()).resource_templates}
        assert "strata://projects" in uris
        assert {"strata://project/{id}/graph", "strata://finding/{id}", "strata://evidence/{id}"} <= templates

        projects = Envelope.model_validate_json((await c.read_resource("strata://projects")).contents[0].text)
        assert [e.id for e in projects.entities] == ["demo"]

        ing = env_of(await c.call_tool("ingest_capture", {"file": "captures/photo1.jpg"}))
        fid, eid = ing.findings[0].id, ing.evidence[0].id

        graph = Envelope.model_validate_json((await c.read_resource("strata://project/demo/graph")).contents[0].text)
        assert graph.snapshot is not None
        finding = Envelope.model_validate_json((await c.read_resource(f"strata://finding/{fid}")).contents[0].text)
        assert finding.findings[0].id == fid
        ev = Envelope.model_validate_json((await c.read_resource(f"strata://evidence/{eid}")).contents[0].text)
        assert ev.evidence[0].id == eid and ev.evidence[0].sha256


async def test_stdio_transport(project):
    from mcp.client.stdio import StdioServerParameters

    params = StdioServerParameters(command=sys.executable, args=["-m", "strata.mcp_server"], env=dict(os.environ))
    async with Client(params) as c:
        tools = {t.name for t in (await c.list_tools()).tools}
        assert tools == TOOLS
        env = env_of(await c.call_tool("where_is", {"query": "EQ-9"}))
        assert env.project_id == "demo"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def test_http_writes_need_bearer_token(project, monkeypatch):
    """M9: with STRATA_WRITE_TOKEN set, an HTTP write without the token is refused; reads still work."""
    import httpx2
    import uvicorn
    from mcp.client.streamable_http import streamable_http_client

    from strata.mcp_server import mcp_http_app

    monkeypatch.setenv("STRATA_WRITE_TOKEN", "x")
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(mcp_http_app(), host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    try:
        async with Client(f"http://127.0.0.1:{port}/mcp") as c:
            r = await c.call_tool("tickets", {"action": "assign", "ticket_id": "tk_stub0001", "by_role": "project_manager"})
            assert r.is_error and "write tools need a bearer token" in env_of(r).summary
            r = await c.call_tool("ingest_capture", {"file": "captures/photo1.jpg"})
            assert r.is_error and "bearer token" in env_of(r).summary
            assert env_of(await c.call_tool("tickets", {"action": "list"})).status != Status.error
            assert env_of(await c.call_tool("dependencies", {})).status != Status.error
        auth = httpx2.AsyncClient(headers={"Authorization": "Bearer x"})
        async with Client(streamable_http_client(f"http://127.0.0.1:{port}/mcp", http_client=auth)) as c:
            env = env_of(await c.call_tool("tickets", {"action": "assign", "ticket_id": "tk_stub0001",
                                                       "by_role": "project_manager"}))
            assert env.status != Status.error, env.summary
    finally:
        server.should_exit = True
        t.join(timeout=5)


async def test_streamable_http_transport(project):
    import uvicorn

    from strata.mcp_server import mcp_http_app

    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(mcp_http_app(), host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    try:
        async with Client(f"http://127.0.0.1:{port}/mcp") as c:
            tools = (await c.list_tools()).tools
            assert {t.name for t in tools} == TOOLS and all(t.output_schema for t in tools)
            env = env_of(await c.call_tool("get_changes", {"project_id": "demo"}))
            assert env.status != Status.error
    finally:
        server.should_exit = True
        t.join(timeout=5)
