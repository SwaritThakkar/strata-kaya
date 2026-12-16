"""REST API: every route in CONTRACT §9, Range requests, multipart upload, SSE during a paced replay."""

from __future__ import annotations

import json
import threading

import pytest
from fastapi.testclient import TestClient

from strata.api import app
from strata.schema import Envelope, Status


@pytest.fixture()
def client(project):
    with TestClient(app) as c:
        yield c


def env(r, code: int = 200) -> Envelope:
    assert r.status_code == code, r.text
    return Envelope.model_validate(r.json())


def replayed(client) -> Envelope:
    e = env(client.post("/api/projects/demo/replay"))
    assert e.findings and e.evidence
    return e


def test_projects_and_load(client):
    e = env(client.get("/api/projects"))
    assert [x.id for x in e.entities] == ["demo"]
    assert e.timeline[0]["timezone"] == "America/New_York"
    assert env(client.post("/api/projects/demo/load")).tool == "load_planned"


def test_unknown_project_is_404_envelope(client):
    e = env(client.get("/api/projects/nope/changes"), 404)
    assert e.status == Status.error and "demo" in e.summary


def test_replay_until_and_queries(client):
    part = env(client.post("/api/projects/demo/replay", params={"until": "2026-11-02T23:00:00"}))
    assert len(part.findings) == 3, "until is read in the project timezone"
    rest = replayed(client)
    assert len(rest.findings) == 3, "replay is incremental and never repeats findings"
    fid = rest.findings[0].id

    snap = env(client.get("/api/projects/demo/snapshot", params={"as_of": "2026-11-06T00:00:00-05:00", "layer": "observed"}))
    assert snap.snapshot and all(n.layer.value == "observed" for n in snap.snapshot.nodes)
    assert env(client.get("/api/projects/demo/snapshot")).snapshot is not None
    assert env(client.get("/api/projects/demo/timeline")).timeline
    ch = env(client.get("/api/projects/demo/changes", params={"limit": 4}))
    assert len(ch.findings) == 4 and ch.cursor
    assert len(env(client.get("/api/projects/demo/changes", params={"cursor": ch.cursor})).findings) == 2
    assert env(client.get("/api/projects/demo/rooms/R-102/verify")).tool == "verify_location"
    assert env(client.get("/api/projects/demo/where", params={"q": "EQ-9"})).findings[0].code.value == "LOCATED"
    assert env(client.get("/api/projects/demo/decisions", params={"topic": "EQ-9"})).timeline is not None
    assert env(client.get(f"/api/projects/demo/findings/{fid}")).findings[0].id == fid
    res = env(client.post(f"/api/projects/demo/findings/{fid}/resolve", json={"resolution": "done", "by_role": "superintendent"}))
    assert res.findings[0].resolved


def test_bad_params_are_422_envelopes(client):
    assert env(client.get("/api/projects/demo/snapshot", params={"as_of": "soon"}), 422).status == Status.error
    assert env(client.get("/api/projects/demo/snapshot", params={"layer": "bogus"}), 422).status == Status.error
    assert env(client.post("/api/projects/demo/findings/x/resolve", json={}), 422).status == Status.error
    assert env(client.get("/api/projects/demo/where"), 422).status == Status.error


def test_evidence_json_and_range(client):
    e = replayed(client)
    audio = next(ev for ev in e.evidence if ev.source_kind == "audio")
    j = env(client.get(f"/api/projects/demo/evidence/{audio.id}"))
    assert j.evidence[0].id == audio.id and j.evidence[0].locator.t_start is not None

    full = client.get(f"/api/projects/demo/evidence/{audio.id}/file")
    assert full.status_code == 200 and full.headers["accept-ranges"] == "bytes"
    assert full.headers["content-type"].startswith("audio/")
    part = client.get(f"/api/projects/demo/evidence/{audio.id}/file", headers={"Range": "bytes=10-109"})
    assert part.status_code == 206
    assert len(part.content) == 100 and part.content == full.content[10:110]
    assert part.headers["content-range"] == f"bytes 10-109/{len(full.content)}"
    tail = client.get(f"/api/projects/demo/evidence/{audio.id}/file", headers={"Range": "bytes=-16"})
    assert tail.status_code == 206 and tail.content == full.content[-16:]

    assert env(client.get("/api/projects/demo/evidence/ev_missing/file"), 404).status == Status.error
    assert env(client.get("/api/projects/demo/evidence/ev_missing"), 404).status == Status.error


def test_drawing(client, project):
    r = client.get("/api/projects/demo/drawings/M-101.svg")
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")
    assert b'data-room="R-101"' in r.content
    assert client.get("/api/projects/demo/drawings/NOPE.svg").status_code == 404
    assert client.get("/api/projects/demo/drawings/..%2F..%2Fproject.svg").status_code == 404


def test_multipart_upload(client, project):
    r = client.post(
        "/api/projects/demo/captures",
        files={"file": ("gate slip.jpg", b"\xff\xd8\xffslip", "image/jpeg")},
        data={"kind": "slip", "sim_time": "2026-11-03T10:15:00", "location_hint": "R-101"},
    )
    e = env(r)
    assert e.tool == "ingest_capture" and e.findings
    assert (project / "captures" / "uploads" / "gate_slip.jpg").read_bytes() == b"\xff\xd8\xffslip"
    v = env(client.post("/api/projects/demo/captures", files={"file": ("walk.mp4", b"\0\0\0 ftyp", "video/mp4")},
                        data={"kind": "video"}))
    assert v.tool == "ingest_site_walk"
    assert env(client.post("/api/projects/demo/captures", files={"file": ("x.jpg", b"", "image/jpeg")}), 422)
    assert env(client.post("/api/projects/demo/captures", files={"file": ("x.jpg", b"1", "image/jpeg")},
                           data={"kind": "selfie"}), 422)


def test_cors(client):
    r = client.options("/api/projects", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_sse_streams_findings_during_paced_replay(client):
    events: list[tuple[str, dict]] = []
    started = threading.Event()

    def listen():
        with client.stream("GET", "/api/projects/demo/stream", params={"max_events": 40}) as r:
            assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
            name = None
            for line in r.iter_lines():
                if line.startswith("event:"):
                    name = line.split(":", 1)[1].strip()
                elif line.startswith("data:") and name:
                    events.append((name, json.loads(line.split(":", 1)[1])))
                    if name == "hello":
                        started.set()
                    if name == "replay_done":
                        return

    t = threading.Thread(target=listen, daemon=True)
    t.start()
    assert started.wait(10), "no hello event"
    kicked = env(client.post("/api/projects/demo/replay", params={"pace_ms": 20}), 202)
    assert "6 capture" in kicked.summary
    t.join(20)
    names = [n for n, _ in events]
    assert names[0] == "hello" and names[1] == "replay_started" and names[-1] == "replay_done"
    findings = [d for n, d in events if n == "finding"]
    assert len(findings) == 6 and len({f["finding"]["id"] for f in findings}) == 6, "one event per new finding, no dupes"
    assert all(f["evidence"] for f in findings), "findings stream with their evidence"
    assert names.count("graph_delta") == 6 and names.count("replay_progress") == 6
    progress = [d for n, d in events if n == "replay_progress"]
    assert [p["step"] for p in progress] == list(range(1, 7))


def test_ticket_dependency_inbox_routes(client):
    """Slice 1 REST twins (stub engine): same Envelopes as the MCP tools."""
    lst = env(client.get("/api/projects/demo/tickets", params={"role": "superintendent"}))
    assert lst.tool == "list_tickets" and lst.timeline[0]["id"] == "tk_stub0001"
    assert env(client.get("/api/projects/demo/tickets/tk_stub0001")).timeline[0]["doer"]["role"] == "rigging_crew"
    act = env(client.post("/api/projects/demo/tickets/tk_stub0001/assign", json={"by_role": "project_manager"}))
    assert act.timeline[0]["state"] == "assigned"
    bad = env(client.post("/api/projects/demo/tickets/tk_stub0001/assign", json={"by_role": "boss"}))
    assert bad.status == Status.error and "Unknown by_role" in bad.summary
    assert env(client.post("/api/projects/demo/tickets/tk_stub0001/fly", json={"by_role": "project_manager"}), 422)
    proof = env(client.post("/api/projects/demo/tickets/tk_stub0001/proof",
                            files={"file": ("fix.jpg", b"\xff\xd8\xfffix", "image/jpeg")}, data={"by_role": "rigging_crew"}))
    assert proof.tool == "ingest_capture" and proof.timeline[0]["id"] == "tk_stub0001"
    assert env(client.post("/api/projects/demo/tickets/tk_stub0001/proof",
                           files={"file": ("fix.jpg", b"x", "image/jpeg")}, data={"by_role": "boss"}), 422)
    deps = env(client.get("/api/projects/demo/dependencies", params={"tag": "EQ-9"}))
    assert deps.tool == "dependencies" and deps.timeline[0]["kind"] == "chain"
    assert env(client.get("/api/projects/demo/dependencies", params={"role": "rigging_crew"})).timeline
    assert env(client.get("/api/projects/demo/inbox", params={"role": "superintendent"})).tool == "notifications"
    assert env(client.post("/api/projects/demo/inbox/read", json={"role": "superintendent"})).tool == "notifications"
    assert env(client.get("/api/projects/demo/inbox", params={"role": "boss"}), 422).status == Status.error


def test_demo_routes_need_flag(client, monkeypatch):
    assert env(client.post("/api/projects/demo/demo/reset"), 404).status == Status.error
    assert env(client.post("/api/projects/demo/demo/ingest/x"), 404).status == Status.error
    monkeypatch.setenv("STRATA_DEMO", "1")
    r = env(client.post("/api/projects/demo/demo/reset", params={"until": "2026-11-02T23:00:00"}))
    assert r.tool == "replay" and len(r.findings) == 3 and "now" in r.timeline[0]
    assert env(client.post("/api/projects/demo/demo/ingest/x", json={})).status == Status.no_match


def test_sse_ticket_event(client):
    events: list[tuple[str, dict]] = []
    started = threading.Event()

    def listen():
        with client.stream("GET", "/api/projects/demo/stream", params={"max_events": 2}) as r:
            name = None
            for line in r.iter_lines():
                if line.startswith("event:"):
                    name = line.split(":", 1)[1].strip()
                elif line.startswith("data:") and name:
                    events.append((name, json.loads(line.split(":", 1)[1])))
                    if name == "hello":
                        started.set()
                    if name == "ticket":
                        return

    t = threading.Thread(target=listen, daemon=True)
    t.start()
    assert started.wait(10)
    env(client.post("/api/projects/demo/tickets/tk_stub0001/verify", json={"by_role": "superintendent"}))
    t.join(10)
    tk = [d for n, d in events if n == "ticket"]
    assert tk and tk[0]["ticket"]["id"] == "tk_stub0001" and tk[0]["source"] == "tickets"
