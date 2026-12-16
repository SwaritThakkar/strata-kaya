"""Site Fly: two drone flights rendered from our own alpha site, read from the committed content-hash cache
(no model calls), diffed against the records. Flights never enter the eval manifests."""

from __future__ import annotations

import csv
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mcp.client import Client

from strata import config, fly
from strata.schema import Envelope, Status

pytestmark = pytest.mark.anyio
ALPHA = Path(__file__).resolve().parents[1] / "data" / "projects" / "alpha"
A_ITEMS = {"GEN-01", "GEN-02", "CRAH-101-01", "CRAH-101-02", "PDU-1A", "PDU-2B", "CRAH-102-01", "CRAH-101-03"}
A_ROOMS = {"SITE-YARD-GEN", "L1-DH-101", "L1-DH-102"}
B_ITEMS = {"TX-1", "TX-2", "SWGR-MV-1", "P-CHW-1", "CH-4B"}
B_ROOMS = {"SITE-YARD-TX", "L1-ELEC-110", "L3-MECH-301", "L3-MECH-302"}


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
    run_tool("replay", "alpha", lambda svc, rt: svc.replay())
    yield alpha_copy / "alpha"
    reset_runtimes()


@pytest.fixture()
def anyio_backend():
    return "asyncio"


def env_of(r) -> Envelope:
    return Envelope.model_validate(r.structured_content)


def _flight(fid: str) -> tuple[dict, object]:
    from strata.mcp_server import get_runtime, run_tool

    env = run_tool("site_fly", "alpha", lambda svc, rt: fly.site_fly(svc, "get", flight_id=fid))
    assert env.status == Status.ok, env.summary
    return env.timeline[0], get_runtime("alpha")


def _by_label(tags: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for x in tags:
        out.setdefault(x["label"], []).append(x)
    return out


def test_cell_box_maps_grid_to_frame():
    assert fly._cell_box([0.6, 0.6, 0.8, 0.9]) == (3, [0.2, 0.2, 0.6, 0.8])
    assert fly._cell_box([0.1, 0.1, 0.3, 0.2])[0] == 0


def test_flights_not_in_eval_manifest():
    rows = (ALPHA / "captures" / "manifest.jsonl").read_text()
    assert "flights/" not in rows


def test_flight_a_truth(engine):
    rec, _ = _flight("fly_A")
    tags = rec["tags"]
    eq = {x["label"] for x in tags if x["kind"] == "equipment" and x["entity_id"]}
    rooms = {x["room_id"] for x in tags if x["kind"] == "sign"}
    found = len(eq & A_ITEMS) + len(rooms & A_ROOMS)
    assert found >= 0.9 * (len(A_ITEMS) + len(A_ROOMS)), (eq, rooms)
    crah = [x for x in tags if x["label"] == "CRAH-101-03"]
    assert crah and all(x["verdict"] == "contradicts" and x["finding_code"] == "WRONG_LOCATION" for x in crah)
    assert crah[0]["room_id"] == "L1-DH-102" and crah[0]["planned_room_id"] == "L1-DH-101" and crah[0]["ticket_id"]
    false = [x["label"] for x in tags if x["verdict"] == "contradicts" and x["label"] != "CRAH-101-03"]
    assert not false, false


def test_flight_b_truth(engine):
    rec, _ = _flight("fly_B")
    by = _by_label(rec["tags"])
    assert any(x["verdict"] == "contradicts" and x["finding_code"] == "SPEC_MISMATCH" and x["ticket_id"] for x in by["TX-2"])
    assert any(x["verdict"] == "updates" for x in by["CH-4B"])
    false = [x["label"] for x in rec["tags"] if x["verdict"] == "contradicts" and x["label"] != "TX-2"]
    assert not false, false


def test_tags_point_at_records_and_cite_frames(engine):
    """Every equipment tag names a real record (tag, planned room) and cites the flight frame: second + bbox."""
    planned = {r["tag"]: r["room_id"] for r in csv.DictReader((ALPHA / "planned" / "equipment.csv").open())}
    room_ids = {r["room_id"] for r in csv.DictReader((ALPHA / "planned" / "rooms.csv").open())}
    rec, rt = _flight("fly_A")
    for x in rec["tags"]:
        assert x["room_id"] in room_ids and x["flight_id"] == "fly_A"
        if x["kind"] != "equipment" or not x["entity_id"]:
            continue
        assert x["entity_id"] == f"eq:{x['label']}" and x["planned_room_id"] == planned[x["label"]]
        evs = rt.call(lambda svc: svc.store.evidence_many(x["evidence_ids"]))
        assert evs and all(e.source.endswith("FLIGHT_A_yard_to_L1.mp4") for e in evs)
        assert any(e.locator.frame_ts is not None and x["t_start"] <= e.locator.frame_ts < x["t_end"]
                   and e.locator.bbox for e in evs)


def test_findings_from_a_flight_cite_the_frame(engine):
    """A finding the flight itself raised (a verified match) cites the flight video at a second with a box."""
    from strata.mcp_server import run_tool

    _flight("fly_A")
    env = run_tool("verify_location", "alpha", lambda svc, rt: svc.verify_location("L1-DH-102"))
    cites = [e for e in env.evidence if e.source.endswith("FLIGHT_A_yard_to_L1.mp4")]
    assert cites and all(e.locator.frame_ts is not None for e in cites)
    fid = next(f.id for f in env.findings if f.observed and set(f.observed.evidence_ids) & {e.id for e in cites})
    ex = run_tool("explain_finding", "alpha", lambda svc, rt: svc.explain_finding(fid))
    assert any(e.source.endswith(".mp4") and e.locator.frame_ts is not None and e.locator.bbox for e in ex.evidence)


async def test_mcp_site_fly_actions(engine):
    from strata.mcp_server import mcp

    async with Client(mcp) as c:
        assert "site_fly" in {t.name for t in (await c.list_tools()).tools}
        lst = env_of(await c.call_tool("site_fly", {"action": "list"}))
        assert lst.status == Status.ok and [r["flight_id"] for r in lst.timeline] == ["fly_A"]  # B is uploaded live

        got = env_of(await c.call_tool("site_fly", {"action": "get", "flight_id": "fly_A", "verdict": "contradicts"}))
        assert {x["label"] for x in got.timeline[0]["tags"]} == {"CRAH-101-03"}
        assert got.timeline[0]["tags"][0]["ticket_id"]
        win = env_of(await c.call_tool("site_fly", {"action": "get", "flight_id": "fly_A", "t_from": 0, "t_to": 5}))
        assert all(x["t_start"] <= 5 for x in win.timeline[0]["tags"])

        ing = env_of(await c.call_tool("ingest_capture", {"file": "captures/flights/FLIGHT_B_tx_yard_to_L3.mp4",
                                                          "kind": "flight"}))
        assert ing.status == Status.ok and ing.timeline[0]["flight_id"] == "fly_B"
        assert any(f.code.value == "SPEC_MISMATCH" for f in ing.findings)

        st = env_of(await c.call_tool("site_fly", {"action": "status", "flight_id": "fly_B"}))
        assert st.timeline[0]["status"] == "done"

        req = env_of(await c.call_tool("site_fly", {"action": "request", "area": "SITE-YARD-TX"}))
        row = req.timeline[0]
        assert row["doer"]["role"] == "drone_operator" and row["operator"]["phone"] == "+91 00000 00000"
        assert "sent" not in req.summary.lower()
        tk = env_of(await c.call_tool("tickets", {"action": "list", "role": "drone_operator"}))
        assert any(t["id"] == row["id"] for t in tk.timeline)


def test_rest_upload_b_is_instant_and_opens_ticket(engine):
    from strata.api import app

    with TestClient(app) as cl:
        data = (engine / "captures" / "flights" / "FLIGHT_B_tx_yard_to_L3.mp4").read_bytes()
        r = cl.post("/api/projects/alpha/flights", files={"file": ("my_flight.mp4", data, "video/mp4")})
        assert r.status_code == 200, r.text
        rec = r.json()["timeline"][0]
        assert rec["flight_id"] == "fly_B" and rec["from_cache"] is True
        tx2 = next(x for x in rec["tags"] if x["label"] == "TX-2")
        assert tx2["verdict"] == "contradicts" and tx2["ticket_id"]
        assert {f["flight_id"] for f in cl.get("/api/projects/alpha/flights").json()["timeline"]} == {"fly_A", "fly_B"}
        tags = cl.get("/api/projects/alpha/flights/fly_B/tags", params={"verdict": "updates"}).json()
        assert {x["label"] for x in tags["timeline"][0]["tags"]} == {"CH-4B"}
        assert cl.get("/api/projects/alpha/flights/fly_B/video").status_code == 200
        req = cl.post("/api/projects/alpha/flights/request", json={"by_role": "project_manager"}).json()
        assert req["timeline"][0]["operator"]["phone"] == "+91 00000 00000"
