"""Strata REST API (FastAPI, port 8000) for the web UI. Routes follow docs/CONTRACT.md §9.

Every JSON response is an Envelope, except raw files (evidence media, drawings) and the SSE
stream. Engine access goes through the same per-project runtime as the MCP server, so a capture
ingested over MCP shows up live on this API's stream when both run in one process
(``uv run strata serve``).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import mimetypes
import os
import threading
import time
from datetime import datetime
from typing import Any, Literal

from fastapi import FastAPI, File, Form, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from strata.mcp_server import (
    ProjectNotFound,
    ProjectRuntime,
    _guarded,
    build_steps_call,
    changes_call,
    publish_step,
    checklist_call,
    crew_call,
    demo_entry_for,
    dependencies_call,
    inbox_call,
    run_ticket_write,
    tickets_call,
    error_envelope,
    envelope_json,
    evidence_envelope,
    evidence_path,
    get_runtime,
    make_envelope,
    parse_dt,
    project_now,
    projects_envelope,
    run_tool,
    save_upload,
)
from strata.schema import ROLES, CaptureKind, Envelope, Layer, Status

app = FastAPI(
    title="Strata API",
    version="0.1.0",
    description="Job-site memory for Amber: a bi-temporal multimodal site graph. Every JSON response is an Envelope.",
    # FastAPI's built-in OpenTelemetry hooks break against the installed opentelemetry-api once any
    # global provider is registered (the MCP SDK registers one); Strata reports its own Telemetry.
    telemetry={"tracing": False, "metrics": False, "logs": False},
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in os.environ.get(
        "STRATA_CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,https://strata-kaya.vercel.app").split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Range", "Accept-Ranges", "Content-Length"],
)

def respond(env: Envelope, code: int | None = None) -> JSONResponse:
    if code is None:
        code = 200
        if env.status == Status.error:
            s = env.summary
            code = 404 if s.startswith(("Unknown project", "Not found")) else (
                422 if s.startswith(("ValueError", "ValidationError", "Unknown role", "Unknown by_role",
                                     "Unknown frontier_role", "tickets(action")) else 500
            )
    return JSONResponse(envelope_json(env), status_code=code)


@app.exception_handler(RequestValidationError)
async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
    pid = request.path_params.get("pid", "")
    msgs = "; ".join(f"{'.'.join(map(str, e.get('loc', [])))}: {e.get('msg')}" for e in exc.errors())
    return respond(error_envelope("http", pid, f"Invalid request: {msgs}"), 422)


@app.exception_handler(Exception)
async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
    pid = request.path_params.get("pid", "")
    return respond(error_envelope("http", pid, f"Internal error: {type(exc).__name__}: {exc}"), 500)


def _rt(pid: str) -> ProjectRuntime | JSONResponse:
    try:
        return get_runtime(pid)
    except ProjectNotFound as exc:
        return respond(error_envelope("http", pid, str(exc)), 404)


async def _tool(tool: str, pid: str, fn, *, mutating: bool = False) -> JSONResponse:
    env = await asyncio.to_thread(run_tool, tool, pid, fn, mutating=mutating)
    return respond(env)


# ---------------------------------------------------------------- projects


@app.get("/api/health")
async def health() -> dict[str, Any]:
    return {"ok": True}


@app.get("/api/projects")
async def projects() -> JSONResponse:
    """Envelope: `entities` = one Project per folder; `timeline` = each project.json (levels, drawings, timezone, backend)."""
    return respond(await asyncio.to_thread(projects_envelope))


@app.post("/api/projects/{pid}/load")
async def load(pid: str) -> JSONResponse:
    return await _tool("load_planned", pid, lambda svc, rt: svc.load_planned(), mutating=True)


# ---------------------------------------------------------------- replay (optionally paced, for the live graph)


def _manifest_times(rt: ProjectRuntime, until: datetime | None) -> list[tuple[datetime, str]]:
    p = rt.path / "captures" / "manifest.jsonl"
    if not p.is_file():
        return []
    steps: list[tuple[datetime, str]] = []
    for line in p.read_text().splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        t = parse_dt(row.get("sim_time"), rt.tz)
        if t is None or (until and t > until):
            continue
        steps.append((t, str(row.get("capture_id", ""))))
    steps.sort(key=lambda s: s[0])
    return steps


def _paced_replay(rt: ProjectRuntime, until: datetime | None, pace_ms: int) -> None:
    """Replay capture by capture (svc.replay(until=t_i) for each manifest time), streaming each step."""
    steps = _manifest_times(rt, until)
    total = len(steps)
    rt.publish("replay_started", {"total": total, "pace_ms": pace_ms, "until": until.isoformat() if until else None})
    findings = 0
    try:
        for i, (t, cid) in enumerate(steps, 1):
            env = run_tool("replay", rt.project_id, lambda svc, _rt, t=t: svc.replay(until=t))
            rt.broadcast_envelope(env, "replay")
            findings += len(env.findings)
            rt.publish("replay_progress", {"step": i, "total": total, "capture_id": cid, "sim_time": t.isoformat(),
                                           "status": env.status.value, "summary": env.summary})
            if env.status == Status.error:
                break
            time.sleep(pace_ms / 1000)
        if until is None:  # pick up anything not in the manifest's timestamps
            env = run_tool("replay", rt.project_id, lambda svc, _rt: svc.replay(until=None))
            rt.broadcast_envelope(env, "replay")
            findings += len(env.findings)
    finally:
        rt.publish("replay_done", {"steps": total, "findings": findings})
        rt.replay_lock.release()


@app.post("/api/projects/{pid}/replay")
async def replay(
    pid: str,
    until: str | None = Query(None, description="ISO 8601; replay captures up to this sim time"),
    pace_ms: int = Query(0, ge=0, le=60_000, description="if > 0, replay one capture at a time in the background, "
                         "sleeping pace_ms between captures, streaming to /stream; returns immediately"),
) -> JSONResponse:
    rt = _rt(pid)
    if isinstance(rt, JSONResponse):
        return rt
    try:
        u = parse_dt(until, rt.tz, "until")
    except ValueError as exc:
        return respond(error_envelope("replay", pid, f"ValueError: {exc}"), 422)
    if pace_ms <= 0:
        env = await asyncio.to_thread(run_tool, "replay", pid, lambda svc, _rt: svc.replay(until=u))
        await asyncio.to_thread(rt.broadcast_envelope, env, "replay")
        return respond(env)
    if not rt.replay_lock.acquire(blocking=False):
        return respond(make_envelope("replay", pid, "A paced replay is already running for this project.",
                                     status=Status.error, confidence=0.0), 409)
    steps = _manifest_times(rt, u)
    threading.Thread(target=_paced_replay, args=(rt, u, pace_ms), daemon=True, name=f"replay-{pid}").start()
    return respond(make_envelope(
        "replay", pid,
        f"Paced replay started: {len(steps)} capture(s) at {pace_ms} ms each; follow GET /api/projects/{pid}/stream.",
        as_of=u or None,
    ), 202)


# ---------------------------------------------------------------- captures


@app.post("/api/projects/{pid}/captures")
async def upload_capture(
    pid: str,
    file: UploadFile = File(...),
    kind: CaptureKind | None = Form(None),
    sim_time: str | None = Form(None),
    location_hint: str | None = Form(None),
    device_id: str | None = Form(None),
    note: str | None = Form(None),
) -> JSONResponse:
    """Multipart upload. Saved to captures/uploads/ then ingested. kind=video goes through ingest_site_walk."""
    rt = _rt(pid)
    if isinstance(rt, JSONResponse):
        return rt
    try:
        t = parse_dt(sim_time, rt.tz, "sim_time")
    except ValueError as exc:
        return respond(error_envelope("ingest_capture", pid, f"ValueError: {exc}"), 422)
    data = await file.read()
    if not data:
        return respond(error_envelope("ingest_capture", pid, "ValueError: uploaded file is empty"), 422)
    path = await asyncio.to_thread(save_upload, rt, file.filename or "upload.bin", data)

    if kind == CaptureKind.video:
        def fn(svc, _rt):
            return svc.ingest_site_walk(str(path), started_at=t or project_now(_rt, svc), device_id=device_id)
        return await _tool("ingest_site_walk", pid, fn, mutating=True)

    def fn(svc, _rt):
        return svc.ingest_capture(str(path), kind=kind, sim_time=t, device_id=device_id,
                                  location_hint=location_hint, note=note)
    return await _tool("ingest_capture", pid, fn, mutating=True)


# ---------------------------------------------------------------- ask (conversational)


async def _ask_inputs(pid: str, audio: UploadFile | None, image: UploadFile | None):
    from strata.ask import stash_media

    a = i = None
    if audio is not None and audio.filename:
        data = await audio.read()
        if data:
            a = stash_media(pid, data, audio.filename or "question.webm")
    if image is not None and image.filename:
        data = await image.read()
        if data:
            i = stash_media(pid, data, image.filename or "photo.jpg")
    return a, i


@app.post("/api/projects/{pid}/ask")
async def ask(
    pid: str,
    text: str | None = Form(None),
    audio: UploadFile | None = File(None),
    image: UploadFile | None = File(None),
    session_id: str | None = Form(None),
    room_hint: str | None = Form(None),
    role: str | None = Form(None),
    entity_hint: str | None = Form(None),
) -> JSONResponse:
    """Conversational Ask (docs/ASK_DESIGN.md). Envelope with `answer` (AskAnswer). Always 200 unless the project is unknown."""
    from strata.ask import ask_once

    rt = _rt(pid)
    if isinstance(rt, JSONResponse):
        return rt
    a, i = await _ask_inputs(pid, audio, image)
    env = await ask_once(pid, text, audio=a, image=i, session_id=session_id or None, room_hint=room_hint or None,
                         role=role or None, entity_hint=entity_hint or None)
    if env.answer and any(s.tool == "ingest_capture" for s in env.answer.steps):
        rt.broadcast_envelope(env, "ask")
    return respond(env, 200)


@app.post("/api/projects/{pid}/ask/stream", response_model=None)
async def ask_stream(
    pid: str,
    text: str | None = Form(None),
    audio: UploadFile | None = File(None),
    image: UploadFile | None = File(None),
    session_id: str | None = Form(None),
    room_hint: str | None = Form(None),
    role: str | None = Form(None),
    entity_hint: str | None = Form(None),
) -> EventSourceResponse | JSONResponse:
    """SSE: `transcript`, `resolved`, `step` (each tool call), `answer_delta`, then `answer` (the final Envelope)."""
    from strata.ask import ask_once

    rt = _rt(pid)
    if isinstance(rt, JSONResponse):
        return rt
    a, i = await _ask_inputs(pid, audio, image)
    q: asyncio.Queue = asyncio.Queue()

    async def emit(event: str, data: Any) -> None:
        await q.put((event, data))

    async def run() -> None:
        try:
            env = await ask_once(pid, text, audio=a, image=i, session_id=session_id or None,
                                 room_hint=room_hint or None, role=role or None, emit=emit,
                                 entity_hint=entity_hint or None)
            if env.answer is None:  # error before the agent could answer
                await q.put(("answer", envelope_json(env)))
            elif any(s.tool == "ingest_capture" for s in env.answer.steps):
                rt.broadcast_envelope(env, "ask")
        finally:
            await q.put(None)

    async def gen():
        task = asyncio.create_task(run())
        try:
            while True:
                item = await q.get()
                if item is None:
                    break
                yield {"event": item[0], "data": json.dumps(item[1], default=str)}
        finally:
            await task

    return EventSourceResponse(gen(), ping=15)


# ---------------------------------------------------------------- queries


def _dt_tool(tool: str, pid: str, call, **times: str | None):
    """Parse ISO params in the project's tz inside the guarded call, then run `call(svc, rt, **parsed)`."""
    def fn(svc, rt):
        parsed = {k: parse_dt(v, rt.tz, k) for k, v in times.items()}
        return call(svc, rt, **parsed)
    return _tool(tool, pid, fn)


@app.get("/api/projects/{pid}/snapshot")
async def snapshot(pid: str, as_of: str | None = None, room_id: str | None = None,
                   layer: Literal["planned", "observed", "decision"] | None = None) -> JSONResponse:
    return await _dt_tool(
        "site_snapshot", pid,
        lambda svc, rt, as_of: svc.site_snapshot(as_of or project_now(rt, svc), room_id=room_id or None,
                                                 layer=Layer(layer) if layer else None),
        as_of=as_of,
    )


@app.get("/api/projects/{pid}/timeline")
async def timeline(pid: str) -> JSONResponse:
    def body(rt: ProjectRuntime, started: float) -> Envelope:
        rows = rt.call(lambda svc: svc.timeline())
        rows = json.loads(json.dumps(rows, default=str))
        return make_envelope("timeline", rt.project_id, f"{len(rows)} graph change(s) on the timeline.",
                             timeline=rows, started=started)
    return respond(await asyncio.to_thread(_guarded, "timeline", pid, body))


@app.get("/api/projects/{pid}/changes")
async def changes(pid: str, cursor: str | None = None, limit: int = Query(50, ge=1, le=500),
                  view: Literal["feed", "approvals"] = "feed", include_answered: bool = False,
                  as_of: str | None = None) -> JSONResponse:
    """view=feed (default): new findings since `cursor` (the push feed). view=approvals: what waits on the project
    manager, the MCP `changes list` twin: pick tickets for conflicting decisions first, then ChangeRequests."""
    if view == "approvals":
        return respond(await asyncio.to_thread(changes_call, "list", pid, include_answered=include_answered,
                                               as_of=as_of or None))
    return await _tool("get_changes", pid, lambda svc, rt: svc.get_changes(cursor=cursor or None, limit=limit))


class AnswerBody(BaseModel):
    by_role: str
    note: str | None = None


@app.post("/api/projects/{pid}/changes/{cid}/{verdict}")
async def answer_change(pid: str, cid: str, verdict: Literal["approve", "reject"], body: AnswerBody) -> JSONResponse:
    """The project manager's answer to one change. A refused answer is a 200 Envelope with status=error."""
    env = await asyncio.to_thread(changes_call, verdict, pid, change_id=cid, by_role=body.by_role, note=body.note)
    return respond(env, 404 if env.summary.startswith("Unknown project") else 200)


class PickBody(BaseModel):
    keep: str
    by_role: str
    note: str | None = None


@app.post("/api/projects/{pid}/conflicts/{fid}/pick")
async def pick_conflict(pid: str, fid: str, body: PickBody) -> JSONResponse:
    """Keep one of two conflicting decisions: keep = A | B | a decision id | need_engineer. `fid` is a
    CONFLICTING_DECISIONS finding id or the pick ticket id. A refused pick is a 200 Envelope with status=error."""
    env = await asyncio.to_thread(changes_call, "pick", pid, finding_id=fid, keep=body.keep, by_role=body.by_role,
                                  note=body.note)
    return respond(env, 404 if env.summary.startswith("Unknown project") else 200)


@app.get("/api/projects/{pid}/rooms/{room_id}/verify")
async def verify(pid: str, room_id: str, as_of: str | None = None) -> JSONResponse:
    return await _dt_tool("verify_location", pid, lambda svc, rt, as_of: svc.verify_location(room_id, as_of=as_of), as_of=as_of)


@app.get("/api/projects/{pid}/where")
async def where(pid: str, q: str = Query(..., min_length=1), as_of: str | None = None) -> JSONResponse:
    return await _dt_tool("where_is", pid, lambda svc, rt, as_of: svc.where_is(q, as_of=as_of), as_of=as_of)


@app.get("/api/projects/{pid}/decisions")
async def decisions(pid: str, topic: str | None = None, room_id: str | None = None,
                    since: str | None = None, until: str | None = None) -> JSONResponse:
    return await _dt_tool(
        "what_was_decided", pid,
        lambda svc, rt, since, until: svc.what_was_decided(topic=topic or None, room_id=room_id or None,
                                                          since=since, until=until),
        since=since, until=until,
    )


@app.get("/api/projects/{pid}/findings/{fid}")
async def finding(pid: str, fid: str) -> JSONResponse:
    return await _tool("explain_finding", pid, lambda svc, rt: svc.explain_finding(fid))


class ResolveBody(BaseModel):
    resolution: str
    by_role: str


@app.post("/api/projects/{pid}/findings/{fid}/resolve")
async def resolve(pid: str, fid: str, body: ResolveBody) -> JSONResponse:
    return await _tool("resolve_finding", pid, lambda svc, rt: svc.resolve_finding(fid, body.resolution, body.by_role),
                       mutating=True)


# ---------------------------------------------------------------- tickets, dependencies, inbox (same calls as MCP)


@app.get("/api/projects/{pid}/tickets")
async def list_tickets(pid: str, role: str | None = None, state: str | None = "open", source: str | None = None,
                       as_of: str | None = None, flat: bool = False) -> JSONResponse:
    """Envelope; `timeline` rows are Tickets (parents with their children ids unless flat=true)."""
    return respond(await asyncio.to_thread(tickets_call, "list", pid, role=role or None, state=state or "open",
                                           source=source or None, as_of=as_of or None, flat=flat))


@app.get("/api/projects/{pid}/tickets/{tid}")
async def get_ticket(pid: str, tid: str, as_of: str | None = None) -> JSONResponse:
    return respond(await asyncio.to_thread(tickets_call, "get", pid, ticket_id=tid, as_of=as_of or None))


@app.post("/api/projects/{pid}/tickets/{tid}/proof")
async def ticket_proof(pid: str, tid: str, file: UploadFile = File(...), by_role: str = Form(...),
                       sim_time: str | None = Form(None)) -> JSONResponse:
    """Multipart photo proof for a ticket: saved to captures/uploads/, ingested with ticket_id, so the ticket moves
    to proof_submitted with a pre-check. A person still verifies. The same photo as a stage capture keeps its id."""
    rt = _rt(pid)
    if isinstance(rt, JSONResponse):
        return rt
    if by_role not in ROLES:
        return respond(error_envelope("ticket_proof", pid, f"ValueError: unknown role '{by_role}'"), 422)
    try:
        t = parse_dt(sim_time, rt.tz, "sim_time")
    except ValueError as exc:
        return respond(error_envelope("ticket_proof", pid, f"ValueError: {exc}"), 422)
    data = await file.read()
    if not data:
        return respond(error_envelope("ticket_proof", pid, "ValueError: uploaded file is empty"), 422)
    demo = await asyncio.to_thread(demo_entry_for, rt, None, hashlib.sha256(data).hexdigest())
    if demo is not None:
        def fn(svc, _rt):
            return svc.demo_ingest(demo["name"], ticket_id=tid, by_role=by_role, sim_time=t)
    else:
        path = await asyncio.to_thread(save_upload, rt, file.filename or "proof.jpg", data)

        def fn(svc, _rt):
            return svc.ingest_capture(str(path), sim_time=t, ticket_id=tid, by_role=by_role)
    env = await asyncio.to_thread(run_ticket_write, "ingest_capture", pid, fn, tid)
    if env.status == Status.error:
        return respond(env)
    tk = await asyncio.to_thread(tickets_call, "get", pid, ticket_id=tid)
    env.timeline = (tk.timeline or []) + (env.timeline or [])
    return respond(env)


class TicketActionBody(BaseModel):
    by_role: str
    note: str | None = None
    capture_id: str | None = None
    option_id: str | None = None


TicketAction = Literal["assign", "ack", "start", "submit_proof", "verify", "reject_proof", "choose_option",
                       "close_without_proof", "escalate", "reopen", "authorize", "cant_do"]


@app.post("/api/projects/{pid}/tickets/{tid}/{action}")
async def ticket_action(pid: str, tid: str, action: TicketAction, body: TicketActionBody) -> JSONResponse:
    """A refused action (wrong role, wrong state) is a 200 Envelope with status=error and the reason: nothing changed."""
    env = await asyncio.to_thread(tickets_call, action, pid, ticket_id=tid, by_role=body.by_role, note=body.note,
                                  capture_id=body.capture_id, option_id=body.option_id)
    return respond(env, 404 if env.summary.startswith("Unknown project") else 200)


@app.get("/api/projects/{pid}/dependencies")
async def dependencies(pid: str, tag: str | None = None, activity_id: str | None = None,
                       days: int = Query(3, ge=1, le=14), role: str | None = None,
                       as_of: str | None = None) -> JSONResponse:
    return respond(await asyncio.to_thread(dependencies_call, pid, tag=tag or None, activity_id=activity_id or None,
                                           lookahead_days=days, frontier_role=role or None, as_of=as_of or None))


@app.get("/api/projects/{pid}/inbox")
async def inbox(pid: str, role: str, unread_only: bool = False, as_of: str | None = None) -> JSONResponse:
    return respond(await asyncio.to_thread(inbox_call, pid, role, unread_only=unread_only, as_of=as_of or None))


class ReadBody(BaseModel):
    role: str
    ids: list[str] | None = None


@app.post("/api/projects/{pid}/inbox/read")
async def inbox_read(pid: str, body: ReadBody) -> JSONResponse:
    return respond(await asyncio.to_thread(inbox_call, pid, body.role, mark_read=body.ids or ["all"]))


@app.get("/api/projects/{pid}/checklist")
async def checklist(pid: str, role: str, date: str | None = None, as_of: str | None = None) -> JSONResponse:
    """A role's checklist (MCP `checklist list` twin); the project manager also gets the changes in flight."""
    return respond(await asyncio.to_thread(checklist_call, "list", pid, role=role, date=date or None,
                                           as_of=as_of or None))


@app.get("/api/projects/{pid}/changes/{cid}/cascade")
async def change_cascade(pid: str, cid: str, as_of: str | None = None) -> JSONResponse:
    return respond(await asyncio.to_thread(checklist_call, "cascade", pid, change_id=cid, as_of=as_of or None))


@app.get("/api/projects/{pid}/crew")
async def crew(pid: str, period: str | None = None, as_of: str | None = None) -> JSONResponse:
    """Points per role from ticket events (MCP `crew_scores` twin)."""
    return respond(await asyncio.to_thread(crew_call, pid, period=period or None, as_of=as_of or None))


# ---------------------------------------------------------------- Build Steps (MCP `build_steps` twin)


@app.get("/api/projects/{pid}/steps")
async def steps(pid: str, action: str = "list", element: str | None = None, crew: str | None = None,
                level: str | None = None, area: str | None = None, as_of: str | None = None) -> JSONResponse:
    """The instruction book: action=list (booklet, plan elements, catches, risks, progress) or next (crew rows)."""
    return respond(await asyncio.to_thread(build_steps_call, action, pid, element=element or None, crew=crew or None,
                                           level=level or None, area=area or None, as_of=as_of or None))


@app.get("/api/projects/{pid}/steps/{step_id}")
async def step(pid: str, step_id: str, view: str = "explain", as_of: str | None = None) -> JSONResponse:
    """One step: its element's chain, evidence and why it is blocked (view=why_blocked for the sentence only)."""
    return respond(await asyncio.to_thread(build_steps_call, "why_blocked" if view == "why_blocked" else "explain",
                                           pid, element=step_id, step_id=step_id, as_of=as_of or None))


@app.get("/api/projects/{pid}/elements/{eid}")
async def element(pid: str, eid: str, as_of: str | None = None) -> JSONResponse:
    return respond(await asyncio.to_thread(build_steps_call, "explain", pid, element=eid, as_of=as_of or None))


class StepProofBody(BaseModel):
    by_role: str
    note: str | None = None
    capture_id: str | None = None  # a step capture from captures/steps (stage kit)
    sim_time: str | None = None


@app.post("/api/projects/{pid}/steps/{step_id}/proof")
async def step_proof(pid: str, step_id: str, body: StepProofBody) -> JSONResponse:
    """Prove a step (ingest_capture with step_id): judged in order, caught work opens a ticket. SSE `step`."""
    if body.by_role not in ROLES:
        return respond(error_envelope("ingest_capture", pid, f"Unknown role '{body.by_role}'."), 422)

    def fn(svc, rt):
        from strata.mcp_server import parse_dt
        return svc.ingest_capture(body.capture_id, by_role=body.by_role, note=body.note, step_id=step_id,
                                  sim_time=parse_dt(body.sim_time, rt.tz, "sim_time"))
    env = await asyncio.to_thread(run_ticket_write, "ingest_capture", pid, fn)
    publish_step(pid, env)
    return respond(env)


# ---------------------------------------------------------------- Site Fly (drone flights; MCP `site_fly` twin)


@app.get("/api/projects/{pid}/flights")
async def flights(pid: str) -> JSONResponse:
    """Envelope; `timeline` rows are flights (id, title, status, counts by verdict, progress while reading)."""
    from strata.fly_ops import site_fly_call
    return respond(await asyncio.to_thread(site_fly_call, "status", pid))


@app.get("/api/projects/{pid}/flights/{fid}/tags")
async def flight_tags(pid: str, fid: str, verdict: str | None = None, t_from: float | None = None,
                      t_to: float | None = None) -> JSONResponse:
    """Envelope; `timeline[0]` is the flight with `tags` (t_start, t_end, label, verdict, boxes, finding/ticket ids)."""
    from strata.fly_ops import site_fly_call
    return respond(await asyncio.to_thread(site_fly_call, "get", pid, flight_id=fid, verdict=verdict or None,
                                           t_from=t_from, t_to=t_to))


@app.get("/api/projects/{pid}/flights/{fid}/video", response_model=None)
async def flight_video(pid: str, fid: str) -> FileResponse | JSONResponse:
    from strata import fly
    rt = _rt(pid)
    if isinstance(rt, JSONResponse):
        return rt
    p = await rt.acall(lambda svc: fly.video_path(svc, fid))
    if p is None or not p.is_file():
        return respond(error_envelope("flight_video", pid, f"Not found: flight {fid}"), 404)
    return FileResponse(p, media_type="video/mp4", filename=p.name, content_disposition_type="inline")


@app.post("/api/projects/{pid}/flights")
async def upload_flight(pid: str, file: UploadFile = File(...), sim_time: str | None = Form(None),
                        title: str | None = Form(None)) -> JSONResponse:
    """Multipart flight video. A video whose bytes were read before returns its tags at once (content-hash cache);
    a new one is read in the background (202) with `flight_progress` events on /stream."""
    from strata import fly
    from strata.fly_ops import flight_id_for, ingest_flight_call, is_cached, start_flight
    rt = _rt(pid)
    if isinstance(rt, JSONResponse):
        return rt
    try:
        t = parse_dt(sim_time, rt.tz, "sim_time")
    except ValueError as exc:
        return respond(error_envelope("ingest_capture", pid, f"ValueError: {exc}"), 422)
    data = await file.read()
    if not data:
        return respond(error_envelope("ingest_capture", pid, "ValueError: uploaded file is empty"), 422)
    sha = hashlib.sha256(data).hexdigest()
    row = await asyncio.to_thread(fly.manifest_row_for, rt.path, sha)
    if row is not None:
        path = rt.path / row["file"]
    else:
        updir = fly.flights_dir(rt.path) / "uploads"
        updir.mkdir(parents=True, exist_ok=True)
        path = updir / f"{sha[:12]}.mp4"
        if not path.exists():
            path.write_bytes(data)
    if await asyncio.to_thread(is_cached, path):
        env = await asyncio.to_thread(ingest_flight_call, pid, path, t, title or file.filename)
        return respond(env)
    fid, _ = await asyncio.to_thread(start_flight, pid, path, t, title or file.filename)
    return respond(make_envelope("ingest_capture", pid, f"Reading flight {fid} in the background; follow "
                                 f"flight_progress on /stream.", timeline=[{"flight_id": fid, "status": "processing"}]),
                   202)


class FlightRequestBody(BaseModel):
    by_role: str = "project_manager"
    area: str | None = None
    note: str | None = None


@app.post("/api/projects/{pid}/flights/request")
async def request_flight(pid: str, body: FlightRequestBody | None = None) -> JSONResponse:
    """An in-app request ticket to the drone operator; the operator card (phone as text) comes back. Nothing is sent."""
    from strata.fly_ops import site_fly_call
    b = body or FlightRequestBody()
    if b.by_role not in ROLES:
        return respond(error_envelope("site_fly", pid, f"ValueError: unknown role '{b.by_role}'"), 422)
    return respond(await asyncio.to_thread(site_fly_call, "request", pid, by_role=b.by_role, area=b.area, note=b.note))


# ---------------------------------------------------------------- stage kit (STRATA_DEMO=1 only)


def _demo_off(pid: str, tool: str) -> JSONResponse | None:
    if os.environ.get("STRATA_DEMO") == "1":
        return None
    return respond(error_envelope(tool, pid, "Not found: demo routes are off (set STRATA_DEMO=1)."), 404)


@app.post("/api/projects/{pid}/demo/reset")
async def demo_reset(pid: str, until: str | None = Query(None, description="ISO 8601; replay up to this sim time")) -> JSONResponse:
    """Delete the project DB, load the plan and replay to `until`. Replay is forward-only: run stage beats in order."""
    off = _demo_off(pid, "demo_reset")
    if off:
        return off
    rt = _rt(pid)
    if isinstance(rt, JSONResponse):
        return rt
    try:
        u = parse_dt(until, rt.tz, "until")
    except ValueError as exc:
        return respond(error_envelope("demo_reset", pid, f"ValueError: {exc}"), 422)

    def body(rt_: ProjectRuntime, started: float) -> Envelope:
        env = rt_.coerce("demo_reset", rt_.reset_engine(u), started)
        now = rt_.call(lambda svc: getattr(svc, "now", None))
        env.timeline = [{"now": now.isoformat() if now else None}] + (env.timeline or [])
        return env

    env = await asyncio.to_thread(_guarded, "demo_reset", pid, body)
    rt.publish("envelope", {"source": "demo_reset", "tool": env.tool, "status": env.status.value, "summary": env.summary,
                            "as_of": env.as_of.isoformat(), "request_id": env.request_id, "finding_ids": []})
    return respond(env)


class DemoIngestBody(BaseModel):
    ticket_id: str | None = None
    by_role: str | None = None
    sim_time: str | None = None


@app.post("/api/projects/{pid}/demo/ingest/{name}")
async def demo_ingest(pid: str, name: str, body: DemoIngestBody | None = None) -> JSONResponse:
    """Ingest a stage capture from captures/demo/manifest.jsonl (optionally as a ticket's proof)."""
    off = _demo_off(pid, "demo_ingest")
    if off:
        return off
    b = body or DemoIngestBody()

    def fn(svc, rt):
        return svc.demo_ingest(name, ticket_id=b.ticket_id, by_role=b.by_role, sim_time=parse_dt(b.sim_time, rt.tz, "sim_time"))
    return respond(await asyncio.to_thread(run_ticket_write, "demo_ingest", pid, fn, b.ticket_id))


# ---------------------------------------------------------------- evidence and drawings


@app.get("/api/projects/{pid}/evidence/{eid}")
async def evidence(pid: str, eid: str) -> JSONResponse:
    def body(rt: ProjectRuntime, started: float) -> Envelope:
        return rt.call(lambda svc: evidence_envelope("get_evidence", rt, svc, eid, started))
    return respond(await asyncio.to_thread(_guarded, "get_evidence", pid, body))


@app.get("/api/projects/{pid}/evidence/{eid}/file", response_model=None)
async def evidence_file(pid: str, eid: str) -> FileResponse | JSONResponse:
    """Raw media. Starlette's FileResponse answers Range requests (206) so audio/video can be scrubbed."""
    rt = _rt(pid)
    if isinstance(rt, JSONResponse):
        return rt
    try:
        path = await rt.acall(lambda svc: evidence_path(rt, svc, eid))
    except Exception as exc:
        return respond(error_envelope("evidence_file", pid, f"Evidence {eid} not found: {exc}"), 404)
    if not path.is_file():
        return respond(error_envelope("evidence_file", pid, f"Evidence {eid} file not found: {path}"), 404)
    media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return FileResponse(path, media_type=media_type, filename=path.name, content_disposition_type="inline")


@app.get("/api/projects/{pid}/drawings/{sheet}.svg", response_model=None)
async def drawing(pid: str, sheet: str) -> FileResponse | JSONResponse:
    rt = _rt(pid)
    if isinstance(rt, JSONResponse):
        return rt
    base = (rt.path / "planned" / "drawings").resolve()
    path = (base / f"{sheet}.svg").resolve()
    if base not in path.parents or not path.is_file():
        return respond(error_envelope("drawing", pid, f"Drawing sheet '{sheet}' not found"), 404)
    return FileResponse(path, media_type="image/svg+xml")


# ---------------------------------------------------------------- SSE stream


@app.get("/api/projects/{pid}/stream", response_model=None)
async def stream(pid: str, request: Request) -> EventSourceResponse | JSONResponse:
    """Server-sent events. Event names:
    - `hello`            {project_id}: sent on connect
    - `finding`          {source, finding, evidence[]}: a new (or newly resolved) finding
    - `graph_delta`      {source, as_of, delta: GraphDelta}: nodes/edges added, edges invalidated
    - `envelope`         {source, tool, status, summary, as_of, request_id, finding_ids}: after each mutating call
    - `replay_started` / `replay_progress` {step,total,capture_id,sim_time} / `replay_done`
    - `ticket`           {source, ticket: Ticket}: after any ticket write (MCP or REST)
    - `notification`     {source, notification: Notification}: each new in-app message (never sent outside)
    - `step`             {source, step: row}: a step capture was judged (proved, or caught with its ticket)
    """
    rt = _rt(pid)
    if isinstance(rt, JSONResponse):
        return rt
    q = rt.subscribe()
    max_events = int(request.query_params.get("max_events", "0") or 0)  # testing aid; 0 = unlimited

    async def gen():
        sent = 0
        try:
            yield {"event": "hello", "data": json.dumps({"project_id": rt.project_id})}
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=1.0)
                except TimeoutError:
                    continue
                sent += 1
                yield {"event": msg["event"], "id": str(sent), "data": json.dumps(msg["data"], default=str)}
                if max_events and sent >= max_events:
                    break
        finally:
            rt.unsubscribe(q)

    return EventSourceResponse(gen(), ping=15)


def main(host: str = "127.0.0.1", port: int = 8000) -> None:
    import uvicorn

    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    main()
