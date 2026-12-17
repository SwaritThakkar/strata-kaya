"""Ask: conversation memory, abstention, grounding verifier, telling + confirm, REST/SSE/MCP surfaces (stub engine)."""

from __future__ import annotations

import base64
import json
import re

import pytest
from fastapi.testclient import TestClient

from strata import ask as ask_mod
from strata.ask import AskAgent, Pool, ask_once, spoken_form, verify
from strata.schema import Envelope, Status

pytestmark = pytest.mark.anyio


class ScriptedModel:
    """Stub planner: replays scripted steps, never calls a network."""

    name = "stub"

    def __init__(self, steps):
        self.steps = list(steps)
        self.calls = 0

    def step(self, system, history, tools, usage):
        self.calls += 1
        assert {t["name"] for t in tools} <= set(ask_mod.PLANNER_TOOLS)
        assert all("project_id" not in t["parameters"].get("properties", {}) for t in tools)
        return self.steps.pop(0) if self.steps else {"calls": [], "text": None}


@pytest.fixture()
def demo(project, tmp_path, monkeypatch):
    monkeypatch.setenv("STRATA_DB_DIR", str(tmp_path / "db"))
    monkeypatch.setenv("STRATA_ASK_PROVIDER", "stub")
    monkeypatch.setattr(ask_mod, "PRIVATE_DIR", tmp_path / "askprivate")
    monkeypatch.setattr(ask_mod, "LLM_CACHE", tmp_path / "askcache")
    AskAgent._vocab_cache.clear()
    from strata.mcp_server import get_runtime

    rt = get_runtime("demo")
    rt.call(lambda svc: svc.replay())
    return project


def check(env: Envelope) -> Envelope:
    assert env.answer is not None, env.summary
    a = env.answer
    ev = {e.id for e in env.evidence}
    assert set(a.citations) <= ev, "every citation resolves to an evidence record in the envelope"
    assert len(a.spoken.split()) <= 40 and not re.search(r"[_#/\\\[\]{}<>|*]|\b(fd|ev)_", a.spoken)
    assert a.session_id
    if env.needs_human:
        assert env.human_question
    return env


async def test_where_then_pronoun_follow_up(demo):
    e1 = check(await ask_once("demo", "Where is EQ-9?", model=None))
    a = e1.answer
    assert e1.status in (Status.ok, Status.needs_human) and "EQ-9" in a.text and a.grounded
    assert [s.tool for s in a.steps] == ["where_is"] and a.citations and a.follow_ups
    e2 = check(await ask_once("demo", "and what was decided about it?", session_id=a.session_id, model=None))
    assert e2.answer.steps[0].tool == "what_was_decided" and e2.answer.steps[0].args["topic"] == "EQ-9"
    e3 = check(await ask_once("demo", "where was it on day 1?", session_id=a.session_id, model=None))
    st = e3.answer.steps[0]
    assert st.tool == "where_is" and st.args["query"] == "EQ-9" and st.args["as_of"].startswith("2026-11-02T23:59")


async def test_unknown_tag_and_unanswerable_abstain(demo):
    e = check(await ask_once("demo", "Where is ZZ-99?", model=None))
    assert e.needs_human and e.confidence == 0.0 and "ZZ-99" in e.human_question
    e = check(await ask_once("demo", "What's the weather tomorrow?", model=None))
    assert e.needs_human and e.answer.steps == [] and not e.answer.citations


async def test_grounding_verifier_removes_unsupported_claims(demo):
    model = ScriptedModel([
        {"calls": [{"name": "where_is", "args": {"query": "EQ-9"}}], "text": None},
        {"calls": [], "text": json.dumps({
            "text": "EQ-9 was last seen in R-102. It came from vendor ACME-77 on 14 Mar with 12 crates.",
            "spoken": "E Q 9 is in room R 102.", "facts": [1]})},
    ])
    e = check(await ask_once("demo", "Where is EQ-9?", model=model))
    a = e.answer
    assert model.calls == 2
    assert "R-102" in a.text and "ACME-77" not in a.text and "12" not in a.text
    # the dropped sentence was a side remark (vendor, crate count); the answer (room) survived, so no hand-off
    assert a.grounded is False and not e.needs_human
    g = next(r for r in e.timeline if r.get("kind") == "grounding")
    assert {"ACME-77", "12"} <= set(g["removed_from_draft"]) and g["unsupported_in_final"] == 0


def test_verifier_unit():
    pool = Pool(["CH-4B was last seen in L3-MECH-302 at Thu 4 Mar 10:00", "PO-30117 line 1: 0 of 2 received"])
    ok, removed = verify("CH-4B is in L3-MECH-302. It arrived on 4 Mar.", pool)
    assert removed == [] and ok.startswith("CH-4B")
    bad, removed = verify("CH-4C is in L3-MECH-302. 7 of 2 arrived on 5 Mar.", pool)
    assert bad == "" and {"CH-4C", "7", "5/3"} <= set(removed)
    assert spoken_form("CH-4B (eq:CH-4B) is in L3-MECH-302; see fd_abc123.") == "CH 4B is in L3 MECH 302 see."


async def test_telling_turn_drafts_then_ingests_on_confirm(demo):
    photo = demo / "captures" / "photo1.jpg"
    e1 = check(await ask_once("demo", "This just arrived damaged at the gate", image=photo, model=None))
    a = e1.answer
    assert a.draft_capture and a.draft_capture["kind"] in ("photo", "slip") and e1.needs_human
    assert not any(s.tool == "ingest_capture" for s in a.steps), "nothing is written before confirmation"
    e2 = check(await ask_once("demo", "yes, log it", session_id=a.session_id, model=None))
    assert [s.tool for s in e2.answer.steps] == ["ingest_capture"]
    assert any((demo / "captures" / "uploads").iterdir())
    e3 = check(await ask_once("demo", "we just moved EQ-9 to R-102", session_id=a.session_id, image=photo, model=None))
    e4 = check(await ask_once("demo", "cancel", session_id=e3.answer.session_id, model=None))
    assert e4.answer.steps == [] and "not log" in e4.answer.text


async def test_typed_report_can_cancel_and_confirm_without_speech(project, tmp_path, monkeypatch):
    from strata import config
    from strata.mcp_server import get_runtime

    monkeypatch.delenv("STRATA_STUB")
    monkeypatch.setenv("STRATA_DB_DIR", str(tmp_path / "db"))
    monkeypatch.setattr(config, "DB_DIR", tmp_path / "db")
    monkeypatch.setattr(ask_mod, "PRIVATE_DIR", tmp_path / "private")
    AskAgent._vocab_cache.clear()
    rt = get_runtime("demo")
    rt.call(lambda svc: svc.load_planned())
    uploads = project / "captures" / "uploads"
    text = "We just moved EQ-9 to R-102."
    first = check(await ask_once("demo", text, model=None))
    assert first.answer.draft_capture["kind"] == "document"
    assert not uploads.exists()
    cancel = check(await ask_once("demo", "cancel", session_id=first.answer.session_id, model=None))
    assert "not log" in cancel.answer.text and not uploads.exists()

    draft = check(await ask_once("demo", text, model=None))
    confirmed = check(await ask_once("demo", "confirm", session_id=draft.answer.session_id, model=None))
    assert len(confirmed.answer.steps) == 1
    step = confirmed.answer.steps[0]
    assert step.tool == "ingest_capture" and step.status != Status.error, step.summary
    report = next(uploads.glob("*.txt"))
    assert report.read_text(encoding="utf-8") == text
    history = rt.call(lambda svc: svc.what_was_decided(topic="EQ-9"))
    assert history.timeline[0]["to_room"] == "R-102"
    assert any(e.source.endswith(report.name) and e.excerpt == text for e in history.evidence)


async def test_receipt_question_uses_counted_slip_and_never_ordered_quantity(project, tmp_path, monkeypatch):
    from strata import config
    from strata.extract.runner import Extractor
    from strata.mcp_server import get_runtime

    monkeypatch.delenv("STRATA_STUB")
    monkeypatch.setenv("STRATA_DB_DIR", str(tmp_path / "db"))
    monkeypatch.setattr(config, "DB_DIR", tmp_path / "db")
    monkeypatch.setattr(ask_mod, "PRIVATE_DIR", tmp_path / "private")
    AskAgent._vocab_cache.clear()
    (project / "planned" / "po_lines.csv").write_text(
        "po_number,line,description,qty,uom\nPO-91340,1,Rail kit,8,EA\nPO-91340,2,Flex connector,3,EA\n"
    )
    rt = get_runtime("demo")
    rt.call(lambda svc: svc.load_planned())
    q = "How many kits were received on PO-91340 line 1?"
    missing = check(await ask_once("demo", q, model=None))
    assert missing.needs_human and "do not show a complete counted receipt" in missing.answer.text
    assert "8" not in missing.answer.text

    slip = project / "captures" / "counts.jpg"
    slip.write_bytes(b"synthetic slip")
    fields = {"document": {"po_number": {"value": "PO-91340", "confidence": 1}},
              "items": [{"line_ref": {"value": "1", "confidence": 1},
                         "qty": {"value": "8", "confidence": 1},
                         "received_qty": {"value": "6", "confidence": 1, "loc": {"bbox": [0.8, 0.4, 0.85, 0.45]}},
                         "confidence": 1}]}
    (tmp_path / "counts.jpg.json").write_text(json.dumps(fields))

    def ingest(svc):
        svc.extractor = Extractor("stub", fixtures_dir=tmp_path)
        return svc.ingest_capture(str(slip), kind="slip")

    ingested = rt.call(ingest)
    obs = [n for n in ingested.graph_delta.nodes_added if n.props.get("source") == "slip_line"]
    assert len(obs) == 1 and obs[0].props["po_line_id"] == "po:PO-91340#1", obs or ingested.summary
    retrieved = rt.call(lambda svc: svc.graph_context(po_lines=["po:PO-91340#1"]))
    assert retrieved.timeline[0]["received_qty"] == 6, retrieved.summary
    answer = check(await ask_once("demo", q, model=None))
    assert "counted 6 EA received" in answer.answer.text
    assert "8 EA listed as shipped" in answer.answer.text
    assert "line 2" not in answer.answer.text
    assert any(e.id in answer.answer.citations and e.excerpt == "received_qty: 6" for e in answer.evidence)


async def test_mcp_ask_site(demo):
    from mcp.client import Client

    from strata.mcp_server import mcp

    async with Client(mcp) as c:
        r = await c.call_tool("ask_site", {"question": "Where is EQ-9?", "project_id": "demo"})
        env = check(Envelope.model_validate(r.structured_content))
        assert env.tool == "ask_site" and "EQ-9" in env.answer.text
        img = base64.b64encode((demo / "captures" / "photo1.jpg").read_bytes()).decode()
        r = await c.call_tool("ask_site", {"question": "what is this?", "image_base64": img, "filename": "p.jpg",
                                           "session_id": env.answer.session_id})
        env2 = check(Envelope.model_validate(r.structured_content))
        assert env2.answer.image_evidence_id and env2.answer.question_source == "mixed"


def test_rest_ask_and_stream(demo):
    from strata.api import app

    with TestClient(app) as c:
        r = c.post("/api/projects/demo/ask", data={"text": "Where is EQ-9?", "role": "superintendent"})
        assert r.status_code == 200
        env = check(Envelope.model_validate(r.json()))
        sid = env.answer.session_id
        assert "EQ-9" in env.answer.text
        ev = env.answer.citations[0]
        assert c.get(f"/api/projects/demo/evidence/{ev}").status_code == 200
        r = c.post("/api/projects/demo/ask", data={"text": "x"}, files={"image": ("q.jpg", b"\xff\xd8\xffzz", "image/jpeg")})
        img_ev = r.json()["answer"]["image_evidence_id"]
        assert c.get(f"/api/projects/demo/evidence/{img_ev}/file").content == b"\xff\xd8\xffzz"
        events = []
        with c.stream("POST", "/api/projects/demo/ask/stream", data={"text": "what was decided about it?", "session_id": sid}) as s:
            name = None
            for line in s.iter_lines():
                if line.startswith("event:"):
                    name = line.split(":", 1)[1].strip()
                elif line.startswith("data:"):
                    events.append((name, json.loads(line[5:])))
        names = [n for n, _ in events]
        assert names[0] == "resolved" and "step" in names and "answer_delta" in names and names[-1] == "answer"
        final = check(Envelope.model_validate(events[-1][1]))
        assert final.answer.session_id == sid
        assert c.post("/api/projects/nope/ask", data={"text": "hi"}).status_code == 404


async def test_why_follow_up_never_uses_an_invented_finding_id(demo):
    from strata.ask import SessionStore
    from strata.mcp_server import get_runtime

    e1 = check(await ask_once("demo", "Where is EQ-9?", model=None))
    real = set(get_runtime("demo").call(lambda svc: list(svc.findings)))
    assert real
    store = SessionStore("demo")
    sid, st = store.get(e1.answer.session_id)
    st["last_findings"] = sorted(real)[:2]
    store.put(sid, st)
    model = ScriptedModel([
        {"calls": [{"name": "explain_finding", "args": {"finding_id": "fd_made_up_wrong_loc"}}], "text": None},
        {"calls": [], "text": json.dumps({"text": "EQ-9 was flagged. EQ-9 was flagged.", "spoken": "", "facts": []})},
    ])
    e2 = check(await ask_once("demo", "why?", session_id=e1.answer.session_id, model=model))
    ids = [s.args.get("finding_id") for s in e2.answer.steps if s.tool == "explain_finding"]
    assert ids and all(i in real for i in ids), ids
    assert "No finding" not in e2.answer.text and "fd_made_up" not in e2.answer.text
    sents = [x for x in re.split(r"(?<=[.!?])\s+", e2.answer.text) if x]
    assert len(sents) == len(set(sents)), "repeated sentences are removed"


def test_specified_vs_decided_wording_and_plain_codes():
    from datetime import UTC, datetime

    from strata.ask import _where_summary, dedupe_sentences, plain_codes
    from strata.schema import Telemetry

    env = Envelope(tool="where_is", request_id="r", project_id="p", as_of=datetime.now(UTC), status=Status.ok,
                   summary="CH-4B was last seen in L3-MECH-302. Specified for L3-MECH-302.", confidence=0.9,
                   needs_human=False, telemetry=Telemetry(latency_ms=0), provenance_hash="x",
                   timeline=[{"kind": "specified", "room_id": "L4-MECH-402", "valid_to": "2027-03-04"},
                             {"kind": "decided", "room_id": "L3-MECH-302", "valid_to": None}])
    out = _where_summary(env)
    assert "Specified for L3-MECH-302" not in out
    assert "Moved to L3-MECH-302 by a site decision (planned for L4-MECH-402)." in out
    assert plain_codes("findings: 1 DECISION_NOT_IN_SYSTEM, 1 VERIFIED_MATCH") == \
        "findings: 1 decided on site but not yet in the records, 1 verified"
    assert dedupe_sentences("A is here. A is here. B too.") == "A is here. B too."
