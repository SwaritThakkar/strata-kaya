"""Strata MCP server: the interface Amber connects to.

Run over stdio (``uv run strata-mcp``) or streamable HTTP on port 8001
(``uv run strata-mcp --http``). Every tool returns an ``Envelope`` as structured
content (with a published output schema) plus a one-line text summary.

This module also holds the small runtime shared by the MCP server, the REST API
and the CLI: project discovery, one cached ``Strata`` engine per project (each on
its own worker thread, so engine state is never touched by two threads at once),
envelope helpers that turn any failure into a ``status=error`` envelope, and an
in-process event bus that feeds the REST SSE stream.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import concurrent.futures
import hashlib
import hmac
import json
import logging
import os
import re
import sys
import threading
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

from pydantic import Field, ValidationError

from strata.schema import (
    ROLES,
    CaptureKind,
    EntityRef,
    Envelope,
    Evidence,
    Finding,
    Layer,
    NodeType,
    Status,
    Telemetry,
)

log = logging.getLogger("strata.interface")

# ---------------------------------------------------------------- envelope helpers


def new_request_id() -> str:
    return "req_" + uuid.uuid4().hex[:12]


def provenance_hash(evidence: list[Evidence], findings: list[Finding]) -> str:
    """sha256 over sorted evidence sha256s + finding ids (CONTRACT, Envelope)."""
    parts = sorted(e.sha256 for e in evidence) + sorted(f.id for f in findings)
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()


def make_envelope(
    tool: str,
    project_id: str,
    summary: str,
    *,
    status: Status = Status.ok,
    as_of: datetime | None = None,
    confidence: float = 1.0,
    needs_human: bool = False,
    human_question: str | None = None,
    started: float | None = None,
    **fields: Any,
) -> Envelope:
    findings = fields.get("findings") or []
    evidence = fields.get("evidence") or []
    latency = int((time.perf_counter() - started) * 1000) if started else 0
    return Envelope(
        tool=tool,
        request_id=new_request_id(),
        project_id=project_id,
        as_of=as_of or datetime.now(UTC),
        status=status,
        summary=summary,
        confidence=confidence,
        needs_human=needs_human,
        human_question=human_question,
        telemetry=fields.pop("telemetry", None) or Telemetry(latency_ms=latency),
        provenance_hash=provenance_hash(evidence, findings),
        **fields,
    )


def error_envelope(tool: str, project_id: str | None, message: str, started: float | None = None) -> Envelope:
    return make_envelope(
        tool,
        project_id or "",
        message,
        status=Status.error,
        confidence=0.0,
        started=started,
    )


def envelope_json(env: Envelope) -> dict[str, Any]:
    return env.model_dump(mode="json", by_alias=True)


def one_line(env: Envelope) -> str:
    """The one-line text twin of an envelope, for clients that only read text."""
    bits = [f"[{env.status.value}] {env.summary}", f"confidence {env.confidence:.2f}"]
    if env.findings:
        bits.append(f"{len(env.findings)} finding(s)")
    if env.evidence:
        bits.append(f"{len(env.evidence)} evidence")
    if env.needs_human and env.human_question:
        bits.append(f"NEEDS HUMAN: {env.human_question}")
    return " | ".join(bits).replace("\n", " ")


# ---------------------------------------------------------------- project discovery

_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


def projects_root() -> Path:
    env = os.environ.get("STRATA_PROJECTS_DIR")
    if env:
        return Path(env).expanduser().resolve()
    repo = Path(__file__).resolve().parent.parent / "data" / "projects"
    if repo.is_dir():
        return repo
    return (Path.cwd() / "data" / "projects").resolve()


def read_project_meta(path: Path) -> dict[str, Any]:
    meta: dict[str, Any] = {}
    pj = path / "project.json"
    if pj.is_file():
        try:
            meta = json.loads(pj.read_text())
        except (OSError, json.JSONDecodeError) as exc:
            meta = {"error": f"project.json unreadable: {exc}"}
    meta.setdefault("id", path.name)
    meta["project_id"] = path.name
    return meta


def list_projects() -> list[dict[str, Any]]:
    root = projects_root()
    if not root.is_dir():
        return []
    out = []
    for p in sorted(root.iterdir()):
        if p.is_dir() and _SAFE_ID.match(p.name) and ((p / "project.json").is_file() or (p / "planned").is_dir()):
            out.append(read_project_meta(p))
    return out


class ProjectNotFound(LookupError):
    pass


def resolve_project_id(project_id: str | None) -> str:
    """Explicit id, else $STRATA_PROJECT, else the only project, else 'alpha' if present."""
    ids = [p["project_id"] for p in list_projects()]
    pid = project_id or os.environ.get("STRATA_PROJECT")
    if not pid:
        if len(ids) == 1:
            return ids[0]
        if "alpha" in ids:
            return "alpha"
        raise ProjectNotFound(f"project_id is required; available projects: {', '.join(ids) or 'none'}")
    if not _SAFE_ID.match(pid) or pid not in ids:
        raise ProjectNotFound(
            f"Unknown project '{pid}'. Available projects under {projects_root()}: {', '.join(ids) or 'none'}"
        )
    return pid


def parse_dt(value: str | datetime | None, tz: ZoneInfo | None = None, field: str = "time") -> datetime | None:
    """ISO 8601 -> aware datetime. A naive value is read in the project's timezone."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = datetime.fromisoformat(value.strip())
        except ValueError:
            raise ValueError(
                f"{field} must be an ISO 8601 datetime such as 2026-11-03T14:00:00-05:00, got {value!r}"
            ) from None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz or UTC)
    return dt


# ---------------------------------------------------------------- engine runtime


def _service_factory() -> tuple[Callable[..., Any], str]:
    """STRATA_STUB=1 -> stub; STRATA_STUB=0 -> real engine only; unset -> engine, else stub."""
    mode = os.environ.get("STRATA_STUB", "").strip()
    if mode == "1":
        from strata._stub_service import StubStrata

        return StubStrata, "stub"
    try:
        from strata.service import Strata  # type: ignore[import-not-found]

        return Strata, "engine"
    except ImportError as exc:
        if mode == "0":
            raise
        log.warning("strata.service unavailable (%s); falling back to the stub service", exc)
        from strata._stub_service import StubStrata

        return StubStrata, "stub"


class ProjectRuntime:
    """One engine instance per project, pinned to a single worker thread."""

    def __init__(self, project_id: str, path: Path):
        self.project_id = project_id
        self.path = path
        self.meta = read_project_meta(path)
        tzname = self.meta.get("timezone")
        try:
            self.tz: ZoneInfo | None = ZoneInfo(tzname) if tzname else None
        except Exception:
            self.tz = None
        self.backend = "uninitialised"
        self.svc: Any = None
        self.load_error: str | None = None
        self.evidence_index: dict[str, Evidence] = {}
        self.finding_index: dict[str, Finding] = {}
        self._executor = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"strata-{project_id}")
        self._subs: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = []
        self._subs_lock = threading.Lock()
        self._sent_findings: set[tuple[str, bool]] = set()
        self.replay_lock = threading.Lock()

    # -- engine access

    def _ensure(self) -> Any:
        if self.svc is None:
            factory, self.backend = _service_factory()
            self.svc = factory(self.path)
            try:
                env = self.svc.load_planned()
                self._index(env)
                if os.environ.get("STRATA_AUTO_REPLAY") == "1":
                    self._index(self.svc.replay())
            except Exception as exc:  # keep serving; tools will report it
                self.load_error = f"{type(exc).__name__}: {exc}"
                log.exception("load_planned failed for %s", self.project_id)
        return self.svc

    def submit(self, fn: Callable[[Any], Any]) -> concurrent.futures.Future:
        return self._executor.submit(lambda: fn(self._ensure()))

    def call(self, fn: Callable[[Any], Any]) -> Any:
        return self.submit(fn).result()

    async def acall(self, fn: Callable[[Any], Any]) -> Any:
        return await asyncio.wrap_future(self.submit(fn))

    def _index(self, env: Any) -> None:
        if isinstance(env, Envelope):
            for ev in env.evidence:
                self.evidence_index[ev.id] = ev
            for f in env.findings:
                self.finding_index[f.id] = f

    def coerce(self, tool: str, result: Any, started: float) -> Envelope:
        if isinstance(result, Envelope):
            env = result
        elif isinstance(result, dict):
            env = Envelope.model_validate(result)
        else:
            return error_envelope(tool, self.project_id, f"Engine returned {type(result).__name__}, not an Envelope", started)
        self._index(env)
        return env

    # -- event bus (feeds GET /api/projects/{pid}/stream)

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=10_000)
        with self._subs_lock:
            self._subs.append((asyncio.get_running_loop(), q))
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        with self._subs_lock:
            self._subs = [(lp, s) for lp, s in self._subs if s is not q]

    def publish(self, event: str, data: Any) -> None:
        payload = {"event": event, "project_id": self.project_id, "data": data}
        with self._subs_lock:
            subs = list(self._subs)
        for loop, q in subs:
            try:
                loop.call_soon_threadsafe(q.put_nowait, payload)
            except (RuntimeError, asyncio.QueueFull):
                pass

    def broadcast_envelope(self, env: Envelope, source: str) -> None:
        """Push findings and graph deltas from a mutating call to stream subscribers."""
        for f in env.findings:
            key = (f.id, f.resolved)
            if key in self._sent_findings:
                continue
            self._sent_findings.add(key)
            ev_ids = _finding_evidence_ids(f)
            self.publish(
                "finding",
                {
                    "source": source,
                    "finding": f.model_dump(mode="json"),
                    "evidence": [e.model_dump(mode="json") for e in env.evidence if e.id in ev_ids],
                },
            )
        d = env.graph_delta
        if d and (d.nodes_added or d.edges_added or d.edges_invalidated):
            self.publish(
                "graph_delta",
                {"source": source, "as_of": env.as_of.isoformat(), "delta": d.model_dump(mode="json")},
            )
        self.publish(
            "envelope",
            {
                "source": source,
                "tool": env.tool,
                "status": env.status.value,
                "summary": env.summary,
                "as_of": env.as_of.isoformat(),
                "request_id": env.request_id,
                "finding_ids": [f.id for f in env.findings],
            },
        )

    def broadcast_tickets(self, tickets: list[dict], notifications: list[dict], source: str) -> None:
        """SSE `ticket` (one per changed ticket) and `notification` (one per new in-app message) events."""
        for tk in tickets:
            self.publish("ticket", {"source": source, "ticket": tk})
        for n in notifications:
            self.publish("notification", {"source": source, "notification": n})

    def reset_engine(self, until: datetime | None) -> Any:
        """Stage kit: drop the engine and its DB file, then load the plan and replay up to `until` (forward only)."""

        def body() -> Any:
            old = self.svc
            db = getattr(getattr(old, "store", None), "db_path", None)
            if old is not None and callable(getattr(old, "close", None)):
                old.close()
            if db and db != ":memory:":
                for suffix in ("", "-wal", "-shm"):
                    Path(db + suffix).unlink(missing_ok=True)
            self.evidence_index.clear()
            self.finding_index.clear()
            self._sent_findings.clear()
            factory, self.backend = _service_factory()
            self.svc = factory(self.path)
            self.load_error = None
            self._index(self.svc.load_planned())
            env = self.svc.replay(until=until)
            self._index(env)
            return env

        return self._executor.submit(body).result()

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)


def _finding_evidence_ids(f: Finding) -> set[str]:
    ids: set[str] = set()
    for c in (f.expected, f.observed, f.decision):
        if c:
            ids.update(c.evidence_ids)
    return ids


_runtimes: dict[str, ProjectRuntime] = {}
_runtimes_lock = threading.Lock()


def get_runtime(project_id: str | None) -> ProjectRuntime:
    pid = resolve_project_id(project_id)
    with _runtimes_lock:
        rt = _runtimes.get(pid)
        if rt is None:
            rt = ProjectRuntime(pid, projects_root() / pid)
            _runtimes[pid] = rt
        return rt


def reset_runtimes() -> None:
    """Drop every cached engine (tests, or after the projects dir changes)."""
    with _runtimes_lock:
        for rt in _runtimes.values():
            rt.shutdown()
        _runtimes.clear()


def _guarded(tool: str, project_id: str | None, body: Callable[[ProjectRuntime, float], Envelope]) -> Envelope:
    started = time.perf_counter()
    try:
        rt = get_runtime(project_id)
    except ProjectNotFound as exc:
        return error_envelope(tool, project_id, str(exc), started)
    try:
        return body(rt, started)
    except (FileNotFoundError, KeyError) as exc:
        detail = exc.args[0] if exc.args else exc
        return error_envelope(tool, rt.project_id, f"Not found: {detail}", started)
    except (ValueError, ValidationError) as exc:
        return error_envelope(tool, rt.project_id, f"{type(exc).__name__}: {exc}", started)
    except Exception as exc:
        log.exception("%s failed", tool)
        return error_envelope(tool, rt.project_id, f"Internal error in {tool}: {type(exc).__name__}: {exc}", started)


def run_tool(tool: str, project_id: str | None, fn: Callable[[Any, ProjectRuntime], Any], *, mutating: bool = False) -> Envelope:
    """Run ``fn(service, runtime)`` on the project's engine thread; always returns an Envelope."""

    def body(rt: ProjectRuntime, started: float) -> Envelope:
        env = rt.coerce(tool, rt.call(lambda svc: fn(svc, rt)), started)
        if mutating:
            rt.broadcast_envelope(env, tool)
        return env

    return _guarded(tool, project_id, body)


async def arun_tool(
    tool: str, project_id: str | None, fn: Callable[[Any, ProjectRuntime], Any], *, mutating: bool = False
) -> Envelope:
    return await asyncio.to_thread(run_tool, tool, project_id, fn, mutating=mutating)


def _notification_ids(svc: Any) -> set[str] | None:
    store = getattr(svc, "store", None)
    if store is None:
        return None
    try:
        return {r[0] for r in store.conn.execute("SELECT id FROM notifications")}
    except Exception:
        return None


def _new_notifications(svc: Any, before: set[str] | None) -> list[dict]:
    if before is None:
        return []
    try:
        rows = svc.store.conn.execute("SELECT id, json FROM notifications").fetchall()
    except Exception:
        return []
    return [json.loads(r[1]) for r in rows if r[0] not in before]


def _ticket_rows(env: Any) -> list[dict]:
    return [r for r in (getattr(env, "timeline", None) or []) if isinstance(r, dict) and "doer" in r and "state" in r]


def run_ticket_write(tool: str, project_id: str | None, fn: Callable[[Any, ProjectRuntime], Any],
                     ticket_id: str | None = None) -> Envelope:
    """A write that may change tickets: run it, then stream the changed ticket(s) and the new in-app notifications."""
    out: dict[str, Any] = {"tickets": [], "notes": []}

    def body(svc: Any, rt: ProjectRuntime) -> Any:
        before = _notification_ids(svc)
        env = fn(svc, rt)
        rows = _ticket_rows(env)
        if not rows and ticket_id and callable(getattr(svc, "get_ticket", None)):
            got = svc.get_ticket(ticket_id)
            rows = _ticket_rows(got)
        out["tickets"], out["notes"] = rows, _new_notifications(svc, before)
        return env

    env = run_tool(tool, project_id, body, mutating=True)
    if env.status != Status.error:
        try:
            get_runtime(env.project_id or project_id).broadcast_tickets(out["tickets"], out["notes"], tool)
        except ProjectNotFound:
            pass
    return env


def demo_manifest(rt: ProjectRuntime) -> list[dict]:
    """Stage captures (captures/demo/manifest.jsonl), kept out of the eval manifests."""
    p = rt.path / "captures" / "demo" / "manifest.jsonl"
    if not p.is_file():
        return []
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]


def demo_entry_for(rt: ProjectRuntime, path: Path | None = None, sha: str | None = None) -> dict | None:
    """The demo manifest row whose file is `path`, or whose bytes hash to `sha` (an upload of the same photo)."""
    for row in demo_manifest(rt):
        f = (rt.path / row.get("file", "")).resolve()
        if path is not None and f == path.resolve():
            return row
        if sha and f.is_file() and hashlib.sha256(f.read_bytes()).hexdigest() == sha:
            return row
    return None


# ---------------------------------------------------------------- shared operations


def project_now(rt: ProjectRuntime, svc: Any) -> datetime:
    """Best guess at the project's 'now': latest timeline sim time, else sim_end, else wall clock."""
    best: datetime | None = None
    try:
        for row in svc.timeline() or []:
            for key in ("sim_time", "t", "at", "time", "recorded_at", "valid_from"):
                v = row.get(key) if isinstance(row, dict) else None
                if v:
                    try:
                        dt = parse_dt(v, rt.tz)
                    except (ValueError, TypeError):
                        continue
                    if dt and (best is None or dt > best):
                        best = dt
                    break
    except Exception:
        pass
    if best is None:
        best = parse_dt(rt.meta.get("sim_end"), rt.tz) if rt.meta.get("sim_end") else None
    return best or datetime.now(UTC)


def resolve_input_file(rt: ProjectRuntime, file: str | None, content_base64: str | None = None, filename: str | None = None) -> Path:
    """Locate a capture file: absolute path, project-relative path, or inline base64 saved to captures/uploads/."""
    if content_base64:
        data = base64.b64decode(content_base64, validate=True)
        return save_upload(rt, filename or (Path(file).name if file else "upload.bin"), data)
    if not file:
        raise ValueError("Provide `file` (a path) or `content_base64` + `filename`.")
    p = Path(file).expanduser()
    candidates = [p] if p.is_absolute() else [rt.path / p, Path.cwd() / p]
    for c in candidates:
        if c.is_file():
            return c.resolve()
    raise FileNotFoundError(f"Capture file not found: {file} (looked in {', '.join(str(c) for c in candidates)})")


def save_upload(rt: ProjectRuntime, filename: str, data: bytes) -> Path:
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(filename).name).strip("._") or "upload.bin"
    updir = rt.path / "captures" / "uploads"
    updir.mkdir(parents=True, exist_ok=True)
    dest = updir / name
    if dest.exists():
        dest = updir / f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%S%f')}_{name}"
    dest.write_bytes(data)
    return dest


_EXT_KIND = {
    "image": {".jpg", ".jpeg", ".png", ".webp", ".heic", ".gif"},
    "audio": {".wav", ".m4a", ".mp3", ".aac", ".ogg", ".flac"},
    "video": {".mp4", ".mov", ".m4v", ".webm"},
    "pdf": {".pdf"},
    "csv": {".csv"},
    "svg": {".svg"},
    "json": {".json", ".jsonl"},
}


def source_kind_for(path: Path) -> str:
    ext = path.suffix.lower()
    for kind, exts in _EXT_KIND.items():
        if ext in exts:
            return kind
    return "text"


def lookup_evidence(rt: ProjectRuntime, svc: Any, evidence_id: str) -> Evidence:
    """Engine get_evidence() if it has one, else evidence seen in earlier envelopes, else a bare record from evidence_file()."""
    getter = getattr(svc, "get_evidence", None)
    got: Any = None
    if callable(getter):
        try:
            got = getter(evidence_id)
        except KeyError:
            got = None
        if isinstance(got, Envelope):
            for ev in got.evidence:
                if ev.id == evidence_id:
                    return ev
        elif isinstance(got, Evidence):
            return got
        elif isinstance(got, dict):
            return Evidence.model_validate(got)
    if evidence_id in rt.evidence_index:
        return rt.evidence_index[evidence_id]
    extra = extra_evidence(rt.project_id, evidence_id)
    if extra is not None:
        return extra
    path = Path(svc.evidence_file(evidence_id))
    if not path.is_file():
        raise FileNotFoundError(f"Evidence {evidence_id} points to a missing file: {path}")
    try:
        source = str(path.resolve().relative_to(rt.path.resolve()))
    except ValueError:
        source = str(path)
    return Evidence(
        id=evidence_id,
        source=source,
        source_kind=source_kind_for(path),  # type: ignore[arg-type]
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
    )


def extra_evidence(project_id: str, evidence_id: str) -> Evidence | None:
    """Evidence minted outside the engine store (Ask transcripts and photos), persisted by strata.ask."""
    try:
        from strata.ask import load_ask_evidence
    except ImportError:
        return None
    return load_ask_evidence(project_id, evidence_id)


def evidence_path(rt: ProjectRuntime, svc: Any, evidence_id: str) -> Path:
    try:
        p = Path(svc.evidence_file(evidence_id))
    except KeyError:
        ev = extra_evidence(rt.project_id, evidence_id)
        if ev is None:
            raise
        p = Path(ev.source)
    return p if p.is_absolute() else rt.path / p


def evidence_envelope(tool: str, rt: ProjectRuntime, svc: Any, evidence_id: str, started: float) -> Envelope:
    ev = lookup_evidence(rt, svc, evidence_id)
    loc = ev.locator.model_dump(exclude_none=True)
    where = ", ".join(f"{k}={v}" for k, v in loc.items()) or "whole file"
    return make_envelope(
        tool,
        rt.project_id,
        f"Evidence {ev.id}: {ev.source} ({where})",
        evidence=[ev],
        started=started,
    )


def projects_envelope(tool: str = "list_projects") -> Envelope:
    started = time.perf_counter()
    try:
        projects = list_projects()
    except Exception as exc:
        return error_envelope(tool, "*", f"Could not list projects: {exc}", started)
    for p in projects:
        rt = _runtimes.get(p["project_id"])
        p["backend"] = rt.backend if rt else "not_loaded"
    entities = [EntityRef(id=p["project_id"], type=NodeType.project, label=str(p.get("name") or p["project_id"])) for p in projects]
    summary = (
        f"{len(projects)} project(s): {', '.join(p['project_id'] for p in projects)}"
        if projects
        else f"No projects found under {projects_root()}"
    )
    return make_envelope(
        tool,
        "*",
        summary,
        status=Status.ok if projects else Status.no_match,
        entities=entities,
        timeline=projects,
        started=started,
    )


# ---------------------------------------------------------------- MCP server

from mcp.server import MCPServer  # noqa: E402
from mcp.server.mcpserver import Context  # noqa: E402
from mcp.types import CallToolResult, TextContent, ToolAnnotations  # noqa: E402

INSTRUCTIONS = """\
Strata is the living memory of a construction job site: a bi-temporal graph that joins what the
systems say (POs, submittals, drawings, schedule: layer "planned") with what the site shows
(photos, nameplates, packing slips, voice notes, site-walk video: layer "observed") and what
people decided out loud (layer "decision"). Disagreements between layers become Findings.

Every tool returns one Envelope (structuredContent, schema in each tool's outputSchema):
- status: ok | needs_human | no_match | error. "error" means the call failed; read `summary`.
- confidence: 0..1, the minimum over the findings that drive the status.
- needs_human + human_question: when true, do NOT act on the answer yourself. Put
  `human_question` to the responsible person (see DraftAction.to_role) and wait.
- findings[].code: VERIFIED_MATCH, WRONG_LOCATION, DECISION_NOT_IN_SYSTEM, SPEC_MISMATCH,
  SHORT_SHIPMENT, OVER_SHIPMENT, DAMAGED_ON_ARRIVAL, UNMATCHED_ITEM, AMBIGUOUS_IDENTITY,
  INSTALL_BEFORE_APPROVAL, AREA_NOT_READY, CONFLICTING_DECISIONS, STALE_RECORD, LOCATED.
- evidence[]: every evidence id cited anywhere in the envelope, each a file plus a locator
  (pixel bbox, audio seconds, CSV row, drawing element). Quote these when you report.
- actions[]: DraftActions (RFI, hold install, OS&D claim...). Strata never sends them; they
  require human approval.
Strata never invents tags, vendors or models: an unrecognised item comes back as UNMATCHED_ITEM.
Times are ISO 8601; a time without an offset is read in the project's timezone.
Push model: poll get_changes with the returned cursor to receive new findings as captures stream in.
Every tool takes an optional project_id (see resource strata://projects); it defaults to the only
or the 'alpha' project.

Tickets: every finding that needs work, every dependency risk and every wrong-room install is a ticket with a
doer, an accountable role, a verifier (never the doer), a typed proof and a need-by time.
Which tool when:
1. tickets(action="list", role=...) for someone's work ("what's on the superintendent?").
2. dependencies(tag=...) before booking a crew or a crane: the ordered steps, what blocks them, the risks.
3. ingest_capture(file, ticket_id=..., by_role=...) to submit a photo as the proof for a ticket.
4. tickets(action="verify", ticket_id=..., by_role=...) only as a role other than the doer (two-person rule).
5. inbox(role=...) for a role's in-app messages (holds such as DO NOT CONNECT, released steps).
6. changes(action="list") for what waits on the project manager: changes heard on site to approve or reject, and
   conflicting decisions to pick between. Put human_question to that person; never approve or pick on your own.
   changes(action="pick", finding_id=..., keep="A"|"B"|<decision id>|"need_engineer", by_role=...) records their
   pick: the other decision stays on record as superseded history and the listed roles get the final answer in-app.
7. checklist(action="list", role=...) for "what's on my list": a role's checklist; for the project manager also the
   changes in flight (who was told, acked, done, late, can't do). checklist(action="cascade", change_id=...) for one
   change. The doer acts with checklist(action="ack"|"done"|"cant_do", ticket_id=..., by_role=..., note=reason).
   inbox(role=...) is the notification center; inbox(mark_read=[...]) marks read.
8. crew_scores(period=...) for "who's behind this week?": points per role from ticket events only, each number with
   the events behind it. Roles with fewer than 3 tasks are "not enough work yet": never rank or judge them.
9. Never claim anything was "sent". Notifications are in-app only; say "queued in-app for the <role>".
10. Drone flights (Site Fly): ingest_capture(kind="flight", file=...) reads a flight video; site_fly(action="status")
   shows progress; site_fly(action="get", flight_id=..., verdict="contradicts") lists tags with their finding_id and
   ticket_id (follow up with tickets); site_fly(action="request", area=...) asks the drone operator in-app and returns
   the operator card with a phone shown as text. Never dial or text it.
11. Build Steps (the instruction book for every trade): build_steps(action="next", crew=...) for "what do I do
   next?"; build_steps(action="list", area=...) for the booklet (Step N of M, the plan, catches, look-ahead);
   build_steps(action="why_blocked", element=...) for "why can't we pour / set / board?"; build_steps(action=
   "explain", element=...) for one element. Prove a step with ingest_capture(step_id=..., file=... or note=...):
   out-of-order, too-early, skipped and wrong-piece work is caught and becomes a ticket (tickets tool).
Strata never releases a gate step (energized, first start): a person signs it off.
"""

mcp = MCPServer(
    "strata",
    title="Strata: job-site memory",
    instructions=INSTRUCTIONS,
    version="0.1.0",
)

ProjectId = Annotated[
    str | None,
    Field(description="Project id, a folder under data/projects (see resource strata://projects). Optional when only one project exists."),
]
IsoTime = Annotated[
    str | None,
    Field(description="ISO 8601 datetime, e.g. '2026-11-03T14:00:00-05:00'. Omit for 'now' (the latest ingested capture)."),
]
CaptureKindLit = Literal["photo", "nameplate", "slip", "voice", "meeting", "video", "whiteboard", "document", "flight"]
LayerLit = Literal["planned", "observed", "decision"]

READ = ToolAnnotations(read_only_hint=True, idempotent_hint=True, open_world_hint=False)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)
WRITE_IDEMPOTENT = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False)

EnvelopeResult = Annotated[CallToolResult, Envelope]


CHARACTER_LIMIT = int(os.environ.get("STRATA_MCP_TEXT_LIMIT", "25000"))


def write_denied(tool: str, project_id: str | None, ctx: Context | None) -> Envelope | None:
    """Hosted honesty fix: with STRATA_WRITE_TOKEN set, a write over HTTP needs `Authorization: Bearer <token>`.
    stdio and in-process clients carry no HTTP request and are exempt."""
    token = os.environ.get("STRATA_WRITE_TOKEN")
    if not token or ctx is None:
        return None
    try:
        req = ctx.request_context.request
    except (ValueError, AttributeError):
        return None
    headers = getattr(req, "headers", None)
    if req is None or headers is None:
        return None
    got = (headers.get("authorization") or "").strip()
    if hmac.compare_digest(got.encode(), f"Bearer {token}".encode()):
        return None
    return error_envelope(tool, project_id, "write tools need a bearer token: send the header "
                          "'Authorization: Bearer <STRATA_WRITE_TOKEN>'. Nothing changed; read tools still work.")


def to_result(env: Envelope) -> CallToolResult:
    """Structured Envelope + a one-line summary + (per the MCP spec's back-compat advice) the JSON as
    text. The JSON text copy is dropped when it exceeds CHARACTER_LIMIT; structuredContent is always whole."""
    data = envelope_json(env)
    content = [TextContent(type="text", text=one_line(env))]
    if os.environ.get("STRATA_MCP_TEXT", "full") != "summary":
        text = json.dumps(data, separators=(",", ":"))
        if len(text) > CHARACTER_LIMIT:
            text = (f"(Envelope is {len(text)} characters; the full JSON is in structuredContent. "
                    "Narrow the call (room_id, layer, a smaller limit) for a text copy.)")
        content.append(TextContent(type="text", text=text))
    return CallToolResult(content=content, structured_content=data, is_error=env.status == Status.error)


@mcp.tool(title="Ingest a site capture", annotations=WRITE)
async def ingest_capture(
    file: Annotated[
        str | None,
        Field(description="Path to the capture: absolute, or relative to the project folder (e.g. 'captures/day3/IMG_0412.jpg'). Omit when sending content_base64."),
    ] = None,
    kind: Annotated[
        CaptureKindLit | None,
        Field(description="What the capture is. Omit to let Strata infer it from the file."),
    ] = None,
    sim_time: Annotated[str | None, Field(description="When it was captured on site, ISO 8601. Defaults to now.")] = None,
    device_id: Annotated[str | None, Field(description="Synthetic device id, e.g. 'dev_tablet_07'. Never a person.")] = None,
    location_hint: Annotated[
        str | None,
        Field(description="Room id from a door QR tag, BLE beacon or the user, if known. May be wrong; Strata cross-checks it."),
    ] = None,
    note: Annotated[str | None, Field(description="Free-text note typed by the person capturing.")] = None,
    content_base64: Annotated[
        str | None,
        Field(description="File bytes, base64. Use when you cannot share a filesystem path (remote HTTP clients). Saved to captures/uploads/."),
    ] = None,
    filename: Annotated[str | None, Field(description="File name for content_base64, with extension (e.g. 'slip.jpg').")] = None,
    ticket_id: Annotated[
        str | None,
        Field(description="A ticket id ('tk_...'): this capture is the proof for that ticket. The ticket moves to "
                          "proof_submitted and Strata pre-checks the photo (tag, serial, room). A person still verifies."),
    ] = None,
    by_role: Annotated[str | None, Field(description="Role submitting the proof (defaults to the ticket's doer), e.g. 'rigging_crew'.")] = None,
    step_id: Annotated[
        str | None,
        Field(description="A Build Steps step id ('bs:W-111-N:board', from build_steps): this capture claims that step "
                          "is done. Strata judges it in order: it proves the step, or it is caught (out_of_order, "
                          "too_early, skipped, wrong_piece) and a ticket opens. A text note can go in `note` with no file."),
    ] = None,
    project_id: ProjectId = None,
    ctx: Context | None = None,
) -> EnvelopeResult:
    """Add one photo, nameplate close-up, packing slip, voice note, meeting recording, whiteboard
    photo or PDF from the site, and get back what it changed.

    Use it whenever a new capture arrives from site. Strata extracts what is seen or heard
    (each with a pixel box or audio timestamp), resolves it to planned equipment, rooms, PO lines
    and decisions, and runs every disagreement rule.

    Returns an Envelope with:
    - findings: anything new this capture caused (e.g. WRONG_LOCATION, SHORT_SHIPMENT,
      DECISION_NOT_IN_SYSTEM, UNMATCHED_ITEM when an item matches nothing in the records).
    - graph_delta: the observation nodes and edges added, and the planned edges invalidated.
    - evidence: the cited crops, timestamps and CSV rows. actions: draft RFIs, holds, OS&D claims.
    If status is needs_human, ask human_question before acting. For a site-walk video with
    narration, prefer ingest_site_walk. With ticket_id the capture is recorded as that ticket's proof.
    """
    denied = write_denied("ingest_capture", project_id, ctx)
    if denied:
        return to_result(denied)
    if by_role is not None and by_role not in ROLES:
        return to_result(error_envelope("ingest_capture", project_id, f"Unknown role '{by_role}'. Roles: {', '.join(ROLES)}."))

    if step_id:  # Build Steps: the capture claims a step; SSE `step` + any ticket it opens
        def prove(svc: Any, rt: ProjectRuntime) -> Any:
            path = None
            if file or content_base64:
                path = str(resolve_input_file(rt, file, content_base64, filename)) if content_base64 or not \
                    str(file).startswith("stc_") else file
            return svc.ingest_capture(path, kind=CaptureKind(kind) if kind else None,
                                      sim_time=parse_dt(sim_time, rt.tz, "sim_time"), by_role=by_role, note=note,
                                      location_hint=location_hint, step_id=step_id)
        env = await asyncio.to_thread(run_ticket_write, "ingest_capture", project_id, prove)
        publish_step(project_id, env)
        return to_result(env)

    if kind == "flight":  # Site Fly: model reads run off the engine thread, progress on the stream
        from strata.fly_ops import ingest_flight_call

        def flight() -> Envelope:
            rt = get_runtime(project_id)
            return ingest_flight_call(project_id, resolve_input_file(rt, file, content_base64, filename),
                                      parse_dt(sim_time, rt.tz, "sim_time"))
        return to_result(await asyncio.to_thread(_guarded, "ingest_capture", project_id, lambda rt, st: flight()))

    def fn(svc: Any, rt: ProjectRuntime) -> Any:
        path = resolve_input_file(rt, file, content_base64, filename)
        demo = demo_entry_for(rt, path) if not content_base64 else None
        if demo is not None and callable(getattr(svc, "demo_ingest", None)):
            # a stage capture: keep its capture id, kind and door-tag hint so the cached read is used
            return svc.demo_ingest(demo["name"], ticket_id=ticket_id, by_role=by_role,
                                   sim_time=parse_dt(sim_time, rt.tz, "sim_time"))
        extra = {"ticket_id": ticket_id, "by_role": by_role} if ticket_id else {}
        return svc.ingest_capture(
            str(path),
            kind=CaptureKind(kind) if kind else None,
            sim_time=parse_dt(sim_time, rt.tz, "sim_time"),
            device_id=device_id,
            location_hint=location_hint,
            note=note,
            **extra,
        )

    if ticket_id:
        return to_result(await asyncio.to_thread(run_ticket_write, "ingest_capture", project_id, fn, ticket_id))
    return to_result(await arun_tool("ingest_capture", project_id, fn, mutating=True))


@mcp.tool(title="Ingest a site-walk video or recording", annotations=WRITE)
async def ingest_site_walk(
    file: Annotated[
        str | None,
        Field(description="Path to the video (.mp4) or audio (.wav/.m4a) of the walk: absolute or project-relative."),
    ] = None,
    started_at: Annotated[str | None, Field(description="ISO 8601 time the walk started. Frame and narration times are offsets from it.")] = None,
    device_id: Annotated[str | None, Field(description="Synthetic device id.")] = None,
    content_base64: Annotated[str | None, Field(description="File bytes, base64, when you cannot share a path.")] = None,
    filename: Annotated[str | None, Field(description="File name for content_base64, with extension.")] = None,
    project_id: ProjectId = None,
    ctx: Context | None = None,
) -> EnvelopeResult:
    """Ingest a narrated site walk: a phone video, or an audio recording of a walk or call.

    Strata splits video into keyframes plus narration, aligns what is said ("this one goes to 401
    instead") with the frame on screen, records spoken decisions in the decision layer and diffs
    everything against the plan.

    Returns an Envelope like ingest_capture: findings (often DECISION_NOT_IN_SYSTEM when a spoken
    decision has not reached the drawing, submittal or schedule), graph_delta, evidence with
    frame_ts / t_start / t_end locators, and draft actions. This call can take a while on long files.
    """
    denied = write_denied("ingest_site_walk", project_id, ctx)
    if denied:
        return to_result(denied)

    def fn(svc: Any, rt: ProjectRuntime) -> Any:
        path = resolve_input_file(rt, file, content_base64, filename)
        start = parse_dt(started_at, rt.tz, "started_at") or datetime.now(UTC)
        return svc.ingest_site_walk(str(path), started_at=start, device_id=device_id)

    return to_result(await arun_tool("ingest_site_walk", project_id, fn, mutating=True))


@mcp.tool(title="Verify what is in a room", annotations=READ)
async def verify_location(
    room_id: Annotated[str, Field(description="Room / area id from the plan, e.g. 'L4-MECH-401' (yards, laydown and warehouse bays count).")],
    as_of: IsoTime = None,
    project_id: ProjectId = None,
) -> EnvelopeResult:
    """Is the right thing in the right place? Compares everything observed in a room with what
    is specified, ordered, approved and scheduled for it, with spoken decisions applied.

    Use before an install, at hand-over, or when a crew asks "is this the one that goes here?".
    Returns an Envelope whose findings cover each item in or planned for the room: VERIFIED_MATCH,
    WRONG_LOCATION, SPEC_MISMATCH, INSTALL_BEFORE_APPROVAL, AREA_NOT_READY, or
    DECISION_NOT_IN_SYSTEM (the item is right per a decision but the records are stale).
    entities lists the room and items. as_of answers "as of that moment" (bi-temporal).
    """

    def fn(svc: Any, rt: ProjectRuntime) -> Any:
        return svc.verify_location(room_id, as_of=parse_dt(as_of, rt.tz, "as_of"))

    return to_result(await arun_tool("verify_location", project_id, fn))


@mcp.tool(title="Find where something is", annotations=READ)
async def where_is(
    query: Annotated[str, Field(description="An equipment tag ('CH-4B'), serial number, PO line, or a description ('2500 kVA transformer').")],
    as_of: IsoTime = None,
    project_id: ProjectId = None,
) -> EnvelopeResult:
    """Where is it now, and where has it been? Finds an item by tag, serial, PO or description
    and returns its last observed location.

    Returns an Envelope with a LOCATED finding (location = the room, confidence = how sure the
    sighting is, cited to the photo or narration that placed it) and `timeline`: every sighting,
    move and decision for the item in time order. Several plausible items come back as
    AMBIGUOUS_IDENTITY with ranked `candidates` and needs_human=true; nothing matching gives
    status no_match. Never treat a candidate as confirmed without asking.
    """

    def fn(svc: Any, rt: ProjectRuntime) -> Any:
        return svc.where_is(query, as_of=parse_dt(as_of, rt.tz, "as_of"))

    return to_result(await arun_tool("where_is", project_id, fn))


@mcp.tool(title="What was decided", annotations=READ)
async def what_was_decided(
    topic: Annotated[str | None, Field(description="Equipment tag, system or keyword, e.g. 'CH-4B' or 'chiller'.")] = None,
    room_id: Annotated[str | None, Field(description="Limit to decisions about this room.")] = None,
    since: IsoTime = None,
    until: IsoTime = None,
    project_id: ProjectId = None,
) -> EnvelopeResult:
    """Decisions people made out loud on site walks, calls and meetings, with what each
    superseded in the records.

    Use when someone asks "who said what about X", before raising a WRONG_LOCATION yourself, or
    when drafting an RFI / change order. Returns an Envelope whose `timeline` lists decisions in
    order (role id, what, when, the audio seconds it was said) and whose findings flag
    DECISION_NOT_IN_SYSTEM (not yet in the drawings / submittals / schedule) and
    CONFLICTING_DECISIONS. People appear only as role ids, never names.
    """

    def fn(svc: Any, rt: ProjectRuntime) -> Any:
        return svc.what_was_decided(
            topic=topic,
            room_id=room_id,
            since=parse_dt(since, rt.tz, "since"),
            until=parse_dt(until, rt.tz, "until"),
        )

    return to_result(await arun_tool("what_was_decided", project_id, fn))


@mcp.tool(title="Get new findings since a cursor", annotations=READ)
async def get_changes(
    cursor: Annotated[str | None, Field(description="The `cursor` from your previous get_changes call. Omit on the first call to start from the beginning.")] = None,
    limit: Annotated[int, Field(ge=1, le=500, description="Maximum findings to return.")] = 50,
    project_id: ProjectId = None,
) -> EnvelopeResult:
    """The change feed. Strata is push-based: captures stream in from site, and this returns the
    findings (and graph changes) that appeared since your cursor.

    Call it on a loop, passing back the `cursor` from the previous Envelope. Findings have stable
    ids and are never repeated. Triage by severity (critical, high, medium, info); for any finding
    with needs_human=true, route its human_question to the right role and attach the draft actions.
    """

    def fn(svc: Any, rt: ProjectRuntime) -> Any:
        return svc.get_changes(cursor=cursor, limit=limit)

    env = await arun_tool("get_changes", project_id, fn)
    if env.status != Status.error and len(env.findings) >= limit and env.cursor:
        env.summary += f" More may be waiting: call get_changes again with cursor={env.cursor!r}."
    return to_result(env)


@mcp.tool(title="Site snapshot at a moment", annotations=READ)
async def site_snapshot(
    as_of: IsoTime = None,
    room_id: Annotated[str | None, Field(description="Limit to one room / area.")] = None,
    layer: Annotated[LayerLit | None, Field(description="Only one layer: planned (records), observed (site) or decision (spoken).")] = None,
    max_nodes: Annotated[int, Field(ge=1, le=5000, description="Cap on nodes returned (edges are kept only between returned nodes). The summary says when it was hit.")] = 300,
    project_id: ProjectId = None,
) -> EnvelopeResult:
    """What did the site look like at time t? Returns the graph as it was valid AND known at
    as_of (bi-temporal), optionally for one room or one layer.

    Use for "what was in the yard on day 3", hand-over records, or disputes. The Envelope's
    `snapshot` has nodes (rooms, equipment, observations, decisions) and edges (LOCATED_IN,
    SPECIFIED_AT, OBSERVED_AT, DEPICTS, SUPERSEDES...), each with evidence ids.
    """

    def fn(svc: Any, rt: ProjectRuntime) -> Any:
        t = parse_dt(as_of, rt.tz, "as_of") or project_now(rt, svc)
        return svc.site_snapshot(t, room_id=room_id, layer=Layer(layer) if layer else None)

    return to_result(cap_snapshot(await arun_tool("site_snapshot", project_id, fn), max_nodes))


def cap_snapshot(env: Envelope, max_nodes: int) -> Envelope:
    """Trim a snapshot to max_nodes (decision and observed nodes first) and say so in the summary."""
    snap = env.snapshot
    if snap is None or len(snap.nodes) <= max_nodes:
        return env
    order = {Layer.decision: 0, Layer.observed: 1, Layer.planned: 2}
    keep = sorted(snap.nodes, key=lambda n: order.get(n.layer, 3))[:max_nodes]
    ids = {n.id for n in keep}
    total_n, total_e = len(snap.nodes), len(snap.edges)
    snap.nodes = keep
    snap.edges = [e for e in snap.edges if e.src in ids and e.dst in ids]
    env.summary += (f" Truncated to {len(snap.nodes)} of {total_n} nodes and {len(snap.edges)} of {total_e} edges;"
                    " pass room_id or layer, or raise max_nodes, for the rest.")
    return env


@mcp.tool(title="Explain a finding", annotations=READ)
async def explain_finding(
    finding_id: Annotated[str, Field(description="A finding id ('fd_...') from any earlier Envelope.")],
    project_id: ProjectId = None,
) -> EnvelopeResult:
    """Full reasoning behind one finding: what the records say (expected), what the site shows
    (observed), what was decided (decision), the ranked candidates considered, the draft actions,
    and every cited evidence item with its locator.

    Use before you act on or forward a finding, or when a person asks "why?".
    """

    def fn(svc: Any, rt: ProjectRuntime) -> Any:
        return svc.explain_finding(finding_id)

    return to_result(await arun_tool("explain_finding", project_id, fn))


@mcp.tool(title="Graph context (GraphRAG retrieval)", annotations=READ)
async def graph_context(
    entities: Annotated[
        list[str] | None,
        Field(description="Equipment tags or entity ids to centre on, e.g. ['CH-4B'] or ['eq:CH-4B']."),
    ] = None,
    room_id: Annotated[str | None, Field(description="Room / area id to centre on, e.g. 'L3-MECH-302'.")] = None,
    as_of: IsoTime = None,
    hops: Annotated[int, Field(ge=1, le=2, description="1 = the entities themselves; 2 = also equipment sharing their PO line or schedule activity.")] = 1,
    max_facts: Annotated[int, Field(ge=1, le=200, description="Cap on facts returned, highest ranked first.")] = 60,
    project_id: ProjectId = None,
    po_lines: Annotated[list[str] | None, Field(description="Purchase-order line IDs like po:PO-91340#1 for receipt counts.")] = None,
) -> EnvelopeResult:
    """Compact, ranked facts about equipment and/or a room as of a moment: where it is specified
    (planned, or moved by a decision), where it was seen and when, open findings, delivery and
    submittal state, latest captures. This is the retrieval step to call before answering a
    free-form question about an item or a room.

    Returns an Envelope whose `timeline` is the fact list: each row has `fact` (one plain sentence),
    `kind`, `entity_ids`, `evidence_ids`, `valid_from` and `confidence`. Quote facts only with their
    evidence ids. Unknown tags simply yield no facts (status no_match); never fill the gap yourself.
    """

    def fn(svc: Any, rt: ProjectRuntime) -> Any:
        args = {"po_lines": po_lines} if po_lines else {}
        return svc.graph_context(entities=entities, room_id=room_id, as_of=parse_dt(as_of, rt.tz, "as_of"),
                                 hops=hops, max_facts=max_facts, **args)

    return to_result(await arun_tool("graph_context", project_id, fn))


@mcp.tool(title="Resolve a free-text reference", annotations=READ)
async def resolve_reference(
    text: Annotated[str, Field(description="How a person referred to the item: a noisy tag ('CH 48'), a nickname ('the big Trane unit'), 'this unit'.")],
    context_entities: Annotated[
        list[str] | None,
        Field(description="Entity ids or tags already in the conversation; a candidate among them wins ties."),
    ] = None,
    room_hint: Annotated[str | None, Field(description="Room the person is standing in, if known.")] = None,
    project_id: ProjectId = None,
) -> EnvelopeResult:
    """Turn a spoken or written reference into planned equipment, with the same scorer Strata uses
    at ingest time (exact and OCR-confusable tags, serials, manufacturer + model, ratings, room prior).

    Returns an Envelope: `entities` are the ranked candidates, `timeline` has each candidate's
    score and reasons. status ok = one confident link; needs_human = ambiguous or tentative (ask
    `human_question`, do not pick yourself); no_match = nothing plausible (Strata will not guess).
    """

    def fn(svc: Any, rt: ProjectRuntime) -> Any:
        return svc.resolve_reference(text, context_entities=context_entities, room_hint=room_hint)

    return to_result(await arun_tool("resolve_reference", project_id, fn))


@mcp.tool(title="Ask the site (conversational)", annotations=WRITE)
async def ask_site(
    question: Annotated[str | None, Field(description="The question or report in plain words, e.g. 'Where is the big Trane unit?' or 'we just moved PDU-2B to Data Hall 101'. Optional when audio is sent.")] = None,
    image_base64: Annotated[str | None, Field(description="A site photo (base64), e.g. a nameplate: 'is this the right unit for this room?'.")] = None,
    audio_base64: Annotated[str | None, Field(description="A spoken question (base64; wav, m4a, mp3, ogg or webm).")] = None,
    filename: Annotated[str | None, Field(description="File name with extension for the image or audio, e.g. 'q.webm' or 'plate.jpg'.")] = None,
    session_id: Annotated[str | None, Field(description="Pass back answer.session_id to continue the conversation (follow-ups like 'where was it on Tuesday?', confirmations).")] = None,
    room_hint: Annotated[str | None, Field(description="Room the person is standing in, if known (door QR / beacon).")] = None,
    role: Annotated[str | None, Field(description="Synthetic role id of the person asking, e.g. 'superintendent'.")] = None,
    entity_hint: Annotated[str | None, Field(description="Tag of the unit the person is looking at (e.g. selected in a UI); used as the subject when the question names none.")] = None,
    project_id: ProjectId = None,
    ctx: Context | None = None,
) -> EnvelopeResult:
    """Ask the job site a question in plain language, by text, voice or photo, and keep a conversation.

    Strata resolves what is meant ("it", "the other one", "this unit" + photo, "here"), calls its own
    read tools (where_is, verify_location, what_was_decided, graph_context, ...) at most 6 times,
    and writes an answer ONLY from the facts those tools returned. A verifier removes any tag, room,
    number or date that the facts do not support.

    Returns an Envelope whose `answer` (AskAnswer) has: text, spoken (<= 40 words for TTS), citations
    (evidence ids), steps (each tool call), grounded, session_id, follow_ups, and draft_capture.
    - status needs_human + human_question: a clarifying question ("Which one: CH-4A or CH-4B?") or an
      abstention ("not in the project records"). Answer it in the same session.
    - "Telling" turns ("we just moved X to Y", photo + "this arrived damaged") return draft_capture and
      ask for confirmation; reply "confirm" in the same session to ingest it into the site graph.
    Not read-only only because a confirmed telling turn ingests a capture.
    """
    from strata.ask import ask_once, stash_media

    denied = write_denied("ask_site", project_id, ctx)
    if denied:
        return to_result(denied)

    pid = project_id
    try:
        image = audio = None
        if image_base64:
            image = stash_media(resolve_project_id(pid), base64.b64decode(image_base64, validate=True),
                                filename if filename and not audio_base64 else "photo.jpg")
        if audio_base64:
            audio = stash_media(resolve_project_id(pid), base64.b64decode(audio_base64, validate=True),
                                filename if filename and not image_base64 else "question.wav")
    except (ValueError, ProjectNotFound) as exc:
        return to_result(error_envelope("ask_site", pid, f"{type(exc).__name__}: {exc}"))
    env = await ask_once(pid, question, audio=audio, image=image, session_id=session_id, room_hint=room_hint, role=role,
                         entity_hint=entity_hint)
    if env.answer and env.answer.steps and any(s.tool == "ingest_capture" for s in env.answer.steps):
        try:
            get_runtime(env.project_id).broadcast_envelope(env, "ask_site")
        except ProjectNotFound:
            pass
    return to_result(env)


@mcp.tool(title="Resolve a finding", annotations=WRITE_IDEMPOTENT)
async def resolve_finding(
    finding_id: Annotated[str, Field(description="The finding id ('fd_...') to close.")],
    resolution: Annotated[str, Field(description="What was done, e.g. 'RFI-112 issued; drawing M-401 to be revised'.")],
    by_role: Annotated[str, Field(description="Synthetic role id of the person who resolved it, e.g. 'superintendent'.")],
    project_id: ProjectId = None,
    ctx: Context | None = None,
) -> EnvelopeResult:
    """Mark a finding resolved once a person has dealt with it. Idempotent: resolving twice is
    harmless. Only call this after a human confirmed the resolution. Strata records who
    (role id) and how, and the finding stops driving needs_human. Returns the updated finding.
    """
    denied = write_denied("resolve_finding", project_id, ctx)
    if denied:
        return to_result(denied)

    def fn(svc: Any, rt: ProjectRuntime) -> Any:
        return svc.resolve_finding(finding_id, resolution, by_role)

    return to_result(await arun_tool("resolve_finding", project_id, fn, mutating=True))


# ---------------------------------------------------------------- tickets, dependencies, inbox

TicketActionLit = Literal["list", "get", "assign", "ack", "start", "submit_proof", "verify", "reject_proof",
                          "choose_option", "close_without_proof", "escalate", "reopen", "authorize", "cant_do"]
TICKET_READS = ("list", "get")
RoleArg = Annotated[str | None, Field(description="Synthetic role id: " + ", ".join(ROLES) + ".")]


def _role_error(tool: str, project_id: str | None, role: str | None, field: str) -> Envelope | None:
    if role is not None and role not in ROLES:
        return error_envelope(tool, project_id, f"Unknown {field} '{role}'. Roles: {', '.join(ROLES)}.")
    return None


def tickets_call(action: str, project_id: str | None, *, ticket_id: str | None = None, role: str | None = None,
                 state: str | None = "open", source: str | None = None, by_role: str | None = None,
                 note: str | None = None, capture_id: str | None = None, option_id: str | None = None,
                 as_of: str | None = None, flat: bool = False) -> Envelope:
    """Shared by the MCP `tickets` tool and the REST ticket routes. Always returns an Envelope."""
    tool = "tickets"
    bad = _role_error(tool, project_id, role, "role") or _role_error(tool, project_id, by_role, "by_role")
    if bad:
        return bad
    if action == "list":
        return run_tool(tool, project_id, lambda svc, rt: svc.list_tickets(
            role=role, state=state or "open", source=source, as_of=parse_dt(as_of, rt.tz, "as_of"), flat=flat))
    if not ticket_id:
        return error_envelope(tool, project_id, f"tickets(action='{action}') needs ticket_id (a 'tk_...' id from list).")
    if action == "get":
        return run_tool(tool, project_id, lambda svc, rt: svc.get_ticket(ticket_id, as_of=parse_dt(as_of, rt.tz, "as_of")))
    if not by_role:
        return error_envelope(tool, project_id, f"tickets(action='{action}') needs by_role: who is doing it. Nothing changed.")
    return run_ticket_write(tool, project_id, lambda svc, rt: svc.ticket_action(
        ticket_id, action, by_role, note=note, capture_id=capture_id, option_id=option_id,
        at=parse_dt(as_of, rt.tz, "as_of")), ticket_id)


@mcp.tool(title="Tickets: work with a doer, a proof and a verifier", annotations=WRITE)
async def tickets(
    action: Annotated[TicketActionLit, Field(description="list | get read; the rest change the ticket: assign (PM), ack / start / submit_proof (doer), verify / reject_proof (verifier, never the doer), choose_option (PM), close_without_proof (PM, needs a note), escalate, reopen, authorize (gate sign-off by the authorized role), cant_do (doer, needs a reason; goes back to the accountable role).")],
    ticket_id: Annotated[str | None, Field(description="Ticket id ('tk_...') for every action except list.")] = None,
    role: Annotated[str | None, Field(description="list only: tickets where this role is the doer, accountable, verifier or waiting.")] = None,
    state: Annotated[str | None, Field(description="list only: 'open' (default), 'all', or one state (draft, assigned, acknowledged, in_progress, proof_submitted, verified, closed, superseded).")] = "open",
    source: Annotated[str | None, Field(description="list only: finding, change, promise, dependency, conflict or closeout.")] = None,
    by_role: Annotated[str | None, Field(description="Who is acting (required for every write): " + ", ".join(ROLES) + ".")] = None,
    note: Annotated[str | None, Field(description="A short note kept on the ticket (required for close_without_proof).")] = None,
    capture_id: Annotated[str | None, Field(description="submit_proof: the capture that proves the work (or use ingest_capture with ticket_id).")] = None,
    option_id: Annotated[str | None, Field(description="choose_option: the option id from the ticket's options, e.g. 'move' or 'accept_as_built'.")] = None,
    as_of: IsoTime = None,
    project_id: ProjectId = None,
    ctx: Context | None = None,
) -> EnvelopeResult:
    """The work list. A ticket is one piece of work opened by a finding, a dependency risk or a wrong-room
    install: a doer, an accountable role, a verifier (never the doer: the two-person rule), the proof it needs
    (for example a photo of the unit in its room showing its serial), a need-by time and the steps it blocks.

    action="list" returns parent tickets (one per root cause, children listed under them), interrupt items
    first; action="get" returns one. Every other action changes it and is refused, with a reason and nothing
    changed, when the role may not do it: only the project manager assigns or chooses an option, only the
    verifier verifies. Returns an Envelope whose `timeline` rows are Tickets (state, need_by, options, drafts,
    precheck, events). A pre-check never verifies; a person does. Notifications are in-app only.
    """
    if action not in TICKET_READS:
        denied = write_denied("tickets", project_id, ctx)
        if denied:
            return to_result(denied)
    env = await asyncio.to_thread(tickets_call, action, project_id, ticket_id=ticket_id, role=role, state=state,
                                  source=source, by_role=by_role, note=note, capture_id=capture_id,
                                  option_id=option_id, as_of=as_of)
    return to_result(env)


ChangesActionLit = Literal["list", "approve", "reject", "pick"]


def changes_call(action: str, project_id: str | None, *, change_id: str | None = None, finding_id: str | None = None,
                 keep: str | None = None, by_role: str | None = None, note: str | None = None,
                 as_of: str | None = None, include_answered: bool = False) -> Envelope:
    """Shared by the MCP `changes` tool and the REST changes / conflicts routes. Always returns an Envelope."""
    tool = "changes"
    bad = _role_error(tool, project_id, by_role, "by_role")
    if bad:
        return bad
    if action == "list":
        def fn(svc: Any, rt: ProjectRuntime) -> Any:
            t = parse_dt(as_of, rt.tz, "as_of")
            env = svc.pending_changes(as_of=t, include_answered=include_answered)
            picks = svc.open_picks(t or svc.now) if callable(getattr(svc, "open_picks", None)) else []
            if not picks or env.status == Status.error:
                return env
            tags = ", ".join(sorted({(p.proof.tag or "?") for p in picks}))
            first = picks[0]
            q = (f"Which decision stands for {first.proof.tag}: "
                 + " or ".join(f"({o.id}) {o.label}" for o in first.options if o.source) + "?")
            env.timeline = [p.model_dump(mode="json") for p in picks] + list(env.timeline or [])
            env.summary = (f"{len(picks)} conflicting decision(s) to pick between ({tags}); " + env.summary[:1].lower()
                           + env.summary[1:])
            env.status, env.needs_human = Status.needs_human, True
            env.human_question = q
            return env
        return run_tool(tool, project_id, fn)
    if not by_role:
        return error_envelope(tool, project_id, f"changes(action='{action}') needs by_role: who is deciding. Nothing changed.")
    if action in ("approve", "reject"):
        if not change_id:
            return error_envelope(tool, project_id, f"changes(action='{action}') needs change_id (a 'chg_...' id from "
                                  "list). Nothing changed.")
        verb = "approve_change" if action == "approve" else "reject_change"
        return run_ticket_write(tool, project_id, lambda svc, rt: getattr(svc, verb)(
            change_id, by_role, note=note, at=parse_dt(as_of, rt.tz, "as_of")))
    if action == "pick":
        if not finding_id or not keep:
            return error_envelope(tool, project_id, "changes(action='pick') needs finding_id (a CONFLICTING_DECISIONS "
                                  "'fd_...' id, or the pick ticket id) and keep ('A', 'B', a decision id or "
                                  "'need_engineer'). Nothing changed.")
        return run_ticket_write(tool, project_id, lambda svc, rt: svc.pick_decision(
            finding_id, keep, by_role, note=note, at=parse_dt(as_of, rt.tz, "as_of")))
    return error_envelope(tool, project_id, f"Unknown action '{action}'. Use list, approve, reject or pick.")


@mcp.tool(title="Changes: approve, reject, or pick between conflicting decisions", annotations=WRITE)
async def changes(
    action: Annotated[ChangesActionLit, Field(description="list reads; approve / reject answer one change heard on site (project manager); pick keeps one of two conflicting decisions (the role with authority, usually the project manager).")],
    change_id: Annotated[str | None, Field(description="approve / reject: the change id ('chg_...') from list.")] = None,
    finding_id: Annotated[str | None, Field(description="pick: a CONFLICTING_DECISIONS finding id ('fd_...') or the pick ticket id ('tk_...').")] = None,
    keep: Annotated[str | None, Field(description="pick: 'A' (the earlier decision), 'B' (the later one), a decision id from either side, or 'need_engineer' (an RFI; the pick stays open).")] = None,
    by_role: Annotated[str | None, Field(description="Who is deciding (required for every write): " + ", ".join(ROLES) + ".")] = None,
    note: Annotated[str | None, Field(description="A short note kept with the answer.")] = None,
    as_of: IsoTime = None,
    include_answered: Annotated[bool, Field(description="list only: also return answered and overtaken changes.")] = False,
    project_id: ProjectId = None,
    ctx: Context | None = None,
) -> EnvelopeResult:
    """What waits on the project manager, and their answer. A change is a decision heard on site (a meeting, a
    voice note, a whiteboard) that would change the records: move, cancel, hold or restore an item. A pick is
    two decisions about the same item that disagree, where the later one never said it replaces the earlier.

    action="list" returns pick tickets first (kind "pick": options A and B each carry the quote, when it was said,
    the source kind, the audio seconds of the clip and an impact preview: records it changes, tickets it
    supersedes, roles told, work already done), then ChangeRequests. needs_human is true while anything waits:
    put human_question to the person, never answer it yourself. approve / reject record the project manager's
    answer to one change. pick records the authorised role's choice: the losing decision stays on record as
    superseded history, its conflict findings resolve, and every role that heard either decision gets the final
    answer in-app. A wrong role is refused with nothing changed. Strata never sends SMS or email.
    """
    if action != "list":
        denied = write_denied("changes", project_id, ctx)
        if denied:
            return to_result(denied)
    env = await asyncio.to_thread(changes_call, action, project_id, change_id=change_id, finding_id=finding_id,
                                  keep=keep, by_role=by_role, note=note, as_of=as_of,
                                  include_answered=include_answered)
    return to_result(env)


def dependencies_call(project_id: str | None, *, tag: str | None = None, activity_id: str | None = None,
                      lookahead_days: int = 3, frontier_role: str | None = None, as_of: str | None = None) -> Envelope:
    bad = _role_error("dependencies", project_id, frontier_role, "frontier_role")
    if bad:
        return bad

    def fn(svc: Any, rt: ProjectRuntime) -> Any:
        env = svc.dependencies(tag=tag, activity_id=activity_id, lookahead_days=lookahead_days,
                               as_of=parse_dt(as_of, rt.tz, "as_of"))
        if frontier_role and isinstance(env, Envelope) and env.timeline:
            env.timeline = [r for r in env.timeline if r.get("kind") != "frontier" or r.get("owner") == frontier_role]
        return env

    return run_tool("dependencies", project_id, fn)


@mcp.tool(title="Dependencies: ordered steps, blockers and look-ahead", annotations=READ)
async def dependencies(
    tag: Annotated[str | None, Field(description="Equipment tag, e.g. 'UPS-2B' or 'GEN-03': its step chain and the one sentence saying who is blocking whom.")] = None,
    activity_id: Annotated[str | None, Field(description="Limit risks to one schedule activity id.")] = None,
    lookahead_days: Annotated[int, Field(ge=1, le=14, description="Calendar days to look ahead for risks (the site works weekends).")] = 3,
    frontier_role: Annotated[str | None, Field(description="Without tag: only the ready-now steps this role owns.")] = None,
    as_of: IsoTime = None,
    project_id: ProjectId = None,
) -> EnvelopeResult:
    """Before booking a crew or a crane: what has to happen first, in order, and what is blocking it.

    Each item follows a step template (room ready or pad cured, submittal, delivered, set, anchored, L2
    inspection, connected, tested, energized or first start). Step states come from what the site showed.
    With tag: `summary` is the blocking sentence and `timeline` starts with a `chain` row (the ordered steps
    with state, owner, Cx level, hold or witness point) followed by `risk` rows (a dated step whose
    prerequisite will not be done in time, with options). Without tag: every risk in the look-ahead plus the
    `frontier` (steps ready to start now). Gate steps (energized, first start) are never released by Strata.
    """
    env = await asyncio.to_thread(dependencies_call, project_id, tag=tag, activity_id=activity_id,
                                  lookahead_days=lookahead_days, frontier_role=frontier_role, as_of=as_of)
    return to_result(env)


def inbox_call(project_id: str | None, role: str, *, unread_only: bool = False, mark_read: list[str] | None = None,
               as_of: str | None = None) -> Envelope:
    bad = _role_error("inbox", project_id, role, "role")
    if bad:
        return bad
    if mark_read:
        ids = None if mark_read == ["all"] else mark_read
        env = run_tool("inbox", project_id, lambda svc, rt: svc.mark_notifications_read(role, ids), mutating=True)
        if env.status == Status.error:
            return env
    return run_tool("inbox", project_id, lambda svc, rt: svc.notifications(
        role, as_of=parse_dt(as_of, rt.tz, "as_of"), unread_only=unread_only))


@mcp.tool(title="Inbox: a role's in-app messages", annotations=WRITE_IDEMPOTENT)
async def inbox(
    role: Annotated[str, Field(description="Whose inbox: " + ", ".join(ROLES) + ".")],
    unread_only: Annotated[bool, Field(description="Only messages not yet marked read.")] = False,
    mark_read: Annotated[list[str] | None, Field(description="Notification ids ('nt_...') to mark read first, or ['all'].")] = None,
    as_of: IsoTime = None,
    project_id: ProjectId = None,
    ctx: Context | None = None,
) -> EnvelopeResult:
    """A role's in-app messages, newest first: tickets assigned, proofs to check, DO NOT CONNECT holds placed
    and lifted, steps released ("unblocked: L2 inspection can be booked"), verifications, escalations.

    Strata never sends SMS, email or calls: this inbox is the only channel, so say "queued in-app for the
    <role>", never "sent". Each row is a Notification (kind, title, body, created_at, read, ticket_id,
    interrupt). interrupt=true means it should interrupt now; the rest is digest. Pass mark_read to mark
    messages read (the only write this tool makes); it is idempotent.
    """
    if mark_read:
        denied = write_denied("inbox", project_id, ctx)
        if denied:
            return to_result(denied)
    env = await asyncio.to_thread(inbox_call, project_id, role, unread_only=unread_only, mark_read=mark_read,
                                  as_of=as_of)
    return to_result(env)


ChecklistActionLit = Literal["list", "cascade", "ack", "done", "cant_do"]
CHECKLIST_WRITES = {"ack": "ack", "done": "submit_proof", "cant_do": "cant_do"}


def checklist_call(action: str, project_id: str | None, *, role: str | None = None, change_id: str | None = None,
                   ticket_id: str | None = None, by_role: str | None = None, note: str | None = None,
                   capture_id: str | None = None, date: str | None = None, as_of: str | None = None) -> Envelope:
    """Shared by the MCP `checklist` tool and the REST checklist routes."""
    tool = "checklist"
    bad = _role_error(tool, project_id, role, "role") or _role_error(tool, project_id, by_role, "by_role")
    if bad:
        return bad
    if action == "list":
        if not role:
            return error_envelope(tool, project_id, "checklist(action='list') needs role.")
        return run_tool(tool, project_id, lambda svc, rt: svc.checklist(
            role, date=date, as_of=parse_dt(as_of, rt.tz, "as_of")))
    if action == "cascade":
        if not change_id:
            return error_envelope(tool, project_id, "checklist(action='cascade') needs change_id ('chg_...').")
        return run_tool(tool, project_id, lambda svc, rt: svc.change_cascade(
            change_id, as_of=parse_dt(as_of, rt.tz, "as_of")))
    if action not in CHECKLIST_WRITES:
        return error_envelope(tool, project_id, f"Unknown action '{action}'. Use list, cascade, ack, done or cant_do.")
    return tickets_call(CHECKLIST_WRITES[action], project_id, ticket_id=ticket_id, by_role=by_role, note=note,
                        capture_id=capture_id)


@mcp.tool(title="Checklist: who must act on an approved change, and their status", annotations=WRITE)
async def checklist(
    action: Annotated[ChecklistActionLit, Field(description="list (a role's checklist; for the project manager also the changes in flight) | cascade (one approved change: who was told, acked, done, late, can't do) | ack / done / cant_do (the doer acts on one item).")],
    role: Annotated[str | None, Field(description="list: whose checklist: " + ", ".join(ROLES) + ".")] = None,
    change_id: Annotated[str | None, Field(description="cascade: the approved change id ('chg_...').")] = None,
    ticket_id: Annotated[str | None, Field(description="ack / done / cant_do: the item's ticket id ('tk_...').")] = None,
    by_role: Annotated[str | None, Field(description="ack / done / cant_do: who is acting (the item's doer).")] = None,
    note: Annotated[str | None, Field(description="cant_do: the reason (required; it goes back to the project manager). done: an optional note.")] = None,
    capture_id: Annotated[str | None, Field(description="done: the capture that proves it (or ingest_capture with ticket_id).")] = None,
    date: Annotated[str | None, Field(description="list: YYYY-MM-DD; only items needed by the end of that day (overdue included).")] = None,
    as_of: IsoTime = None,
    project_id: ProjectId = None,
    ctx: Context | None = None,
) -> EnvelopeResult:
    """The change cascade. When the project manager approves a change ("CH-4B goes to L3-MECH-302") or picks
    between conflicting decisions, every affected role gets one checklist item (a ticket of kind "checklist"):
    whoever had the old place, whoever does the new work, and whoever is downstream in the dependency chain.
    Each item has an ack window, a need-by from the dependency chain and a proof.

    action="list" returns `item` rows for the role (open, sorted by need-by; status told, acked, late,
    never_acked, cant_do, to_check) and, for the project manager, `change` rows first: total, done, late,
    never_acked, cant_do (with reasons), closed, and the children. action="cascade" returns one change row.
    ack / done / cant_do act on one item as its doer: done submits the proof (the verifier then checks it with
    tickets(action="verify")); cant_do needs a reason. Every child's state rolls up to the project manager
    in-app (inbox kinds checklist_acked, checklist_late, checklist_cant_do, checklist_closed). The change
    closes when all children are done. Strata never sends SMS or email.
    """
    if action in CHECKLIST_WRITES:
        denied = write_denied("checklist", project_id, ctx)
        if denied:
            return to_result(denied)
    env = await asyncio.to_thread(checklist_call, action, project_id, role=role, change_id=change_id,
                                  ticket_id=ticket_id, by_role=by_role, note=note, capture_id=capture_id, date=date,
                                  as_of=as_of)
    return to_result(env)


def crew_call(project_id: str | None, *, period: str | None = None, as_of: str | None = None) -> Envelope:
    return run_tool("crew_scores", project_id, lambda svc, rt: svc.crew_scores(
        period=period, as_of=parse_dt(as_of, rt.tz, "as_of")))


@mcp.tool(title="Crew scores: points per role from ticket events", annotations=READ)
async def crew_scores(
    period: Annotated[str | None, Field(description="'all' (default), 'week' (the 7 days before as_of) or an ISO date to count from.")] = None,
    as_of: IsoTime = None,
    project_id: ProjectId = None,
) -> EnvelopeResult:
    """Who is keeping up: one `crew` row per role (the roles are the people in this data) with assigned,
    done_on_time, done_late, late (done late + overdue now), median_ack_h, first_pass (proof accepted without a
    reject), reopened, open_now, points, weekly points and `events`: for every number, the ticket events behind
    it (ticket_id, status, at). The last row (kind "rules") lists the point rules: +10 done on time, +5 done
    late, +3 acked within the window, +5 proof accepted first time, -5 reopened, -3 missed ack. Points come only
    from ticket events. A role with fewer than 3 tasks gets note "not enough work yet" and no rank: say so
    rather than judging it.
    """
    env = await asyncio.to_thread(crew_call, project_id, period=period, as_of=as_of)
    return to_result(env)


# ---------------------------------------------------------------- Build Steps (the instruction book)

BuildActionLit = Literal["next", "list", "explain", "why_blocked"]


def publish_step(project_id: str | None, env: Envelope) -> None:
    """SSE `step` {source, step: row} after a step capture is judged."""
    if env.status == Status.error:
        return
    try:
        rt = get_runtime(env.project_id or project_id)
    except ProjectNotFound:
        return
    for r in env.timeline or []:
        if isinstance(r, dict) and r.get("kind") == "proof":
            rt.publish("step", {"source": "ingest_capture", "step": r})


def build_steps_call(action: str, project_id: str | None, *, element: str | None = None, crew: str | None = None,
                     level: str | None = None, area: str | None = None, as_of: str | None = None,
                     step_id: str | None = None) -> Envelope:
    """Shared by the MCP `build_steps` tool and the REST /steps and /elements routes."""
    if action not in ("next", "list", "explain", "why_blocked"):
        return error_envelope("build_steps", project_id, f"Unknown action '{action}'. Use next, list, explain or why_blocked.")
    bad = _role_error("build_steps", project_id, crew, "crew")
    if bad:
        return bad
    return run_tool("build_steps", project_id, lambda svc, rt: svc.build_steps(
        action, element=element, crew=crew, level=level, area=area, step_id=step_id,
        as_of=parse_dt(as_of, rt.tz, "as_of")))


@mcp.tool(title="Build Steps: the site's instruction book, every trade", annotations=READ)
async def build_steps(
    action: Annotated[BuildActionLit, Field(description="next (the next ready step, plus one 'next up' row per crew) | "
                                                        "list (every step in scope, Step N of M, the plan's elements, "
                                                        "catches, look-ahead risks, progress per trade; for a trade "
                                                        "crew also 'rules for my trade') | explain (one element: its "
                                                        "chain, links, captures, catches, KG place) | why_blocked "
                                                        "(the blocking sentence for an element or step)")],
    element: Annotated[str | None, Field(description="Element id (e.g. 'W-111-N', 'F-C4', 'B-2-14', 'T-07', "
                                                     "'CRAH-101-03') or a step id ('bs:F-C4:strip').")] = None,
    crew: Annotated[str | None, Field(description="A role: only that crew's steps (and, in list, the rules for its "
                                                  "trade). project_manager / superintendent see the whole book.")] = None,
    level: Annotated[str | None, Field(description="Level id, e.g. 'L1' or 'SITE'.")] = None,
    area: Annotated[str | None, Field(description="Area id ('yard', 'dh101', 'elec111') or a room id.")] = None,
    as_of: IsoTime = None,
    project_id: ProjectId = None,
) -> EnvelopeResult:
    """The whole site as an instruction book: every element (footing, column, beam, wall, trench, duct bank, pipe,
    equipment) has its ordered steps from one template library (6 trades, rules cited: OSHA 1926 Subpart R, ACI,
    IBC inspection holds), linked across elements (a beam needs both columns bolted; board needs the rough-in
    inspected) and to the equipment chains of `dependencies`.

    Rows (timeline): `step` {id, element, label, owner, date, state: done | ready | curing | waiting | caught,
    reason, rule, cite, proof, n, of}; `element` {id, box (plan x,y,w,h on `sheet`), status, current}; `catch`
    {catch: wrong_piece | out_of_order | too_early | skipped, sentence, rule, cite, capture_id, ticket_id, fixed};
    `risk` (look-ahead: due in 3 days with an unproven blocker); `crew` {role, sentence 'Next up: ...'}; `rule`
    (plain words, for a trade crew); `progress`. Every catch is a ticket: follow up with tickets(action="get").
    To prove a step use ingest_capture(step_id=..., file=... or note=...): Strata judges the order; it never
    marks a step done on its own.
    """
    env = await asyncio.to_thread(build_steps_call, action, project_id, element=element, crew=crew, level=level,
                                  area=area, as_of=as_of)
    return to_result(env)


# ---------------------------------------------------------------- Site Fly (drone flights)


@mcp.tool(title="Site Fly: drone flights tagged frame by frame", annotations=WRITE)
async def site_fly(
    action: Annotated[Literal["list", "status", "get", "request"], Field(
        description="list: flights; status: progress of flights being read; get: one flight's tags; request: ask the "
                    "drone operator for a new flight (in-app ticket)")],
    flight_id: Annotated[str | None, Field(description="Flight id from list, e.g. 'fly_A' (get, status).")] = None,
    verdict: Annotated[str | None, Field(description="get: only tags with this verdict: match | updates | contradicts | "
                                                     "unknown (comma-separated for several).")] = None,
    t_from: Annotated[float | None, Field(description="get: seconds into the video, tags that end at or after it.")] = None,
    t_to: Annotated[float | None, Field(description="get: seconds into the video, tags that start at or before it.")] = None,
    area: Annotated[str | None, Field(description="request: room or yard id to fly, e.g. 'SITE-YARD-TX'.")] = None,
    note: Annotated[str | None, Field(description="request: what to look for.")] = None,
    by_role: Annotated[str, Field(description="request: who asks (default project_manager).")] = "project_manager",
    project_id: ProjectId = None,
    ctx: Context | None = None,
) -> EnvelopeResult:
    """Drone flight videos of the site, read at 1 frame per second and compared with the records.

    get returns timeline[0] = the flight with `tags`: each tag has t_start / t_end (seconds), label (equipment tag
    or room sign), room_id, verdict (match | updates = the site is ahead of the record | contradicts = a finding),
    boxes [{t, bbox 0..1}], and for updates / contradicts the finding_id and ticket_id: follow up with
    tickets(action="get", ticket_id=...). To add a flight use ingest_capture(kind="flight", file=...).
    request opens an in-app ticket for the drone_operator role and returns the operator card with a phone number
    shown as text. Strata never dials, texts or emails anyone.
    """
    from strata.fly_ops import site_fly_call

    if action == "request":
        denied = write_denied("site_fly", project_id, ctx)
        if denied:
            return to_result(denied)
        if by_role not in ROLES:
            return to_result(error_envelope("site_fly", project_id, f"Unknown by_role '{by_role}'. Roles: {', '.join(ROLES)}."))
        kw = {"area": area, "note": note, "by_role": by_role}
    elif action == "get":
        kw = {"flight_id": flight_id, "verdict": verdict, "t_from": t_from, "t_to": t_to}
    else:
        kw = {"flight_id": flight_id} if action == "status" else {}
    return to_result(await asyncio.to_thread(site_fly_call, action, project_id, **kw))


# ---------------------------------------------------------------- MCP resources


@mcp.resource("strata://projects", name="projects", title="Projects", mime_type="application/json",
              description="Every project Strata can serve: id, name, timezone, levels, sim window, engine backend.")
def projects_resource() -> str:
    return json.dumps(envelope_json(projects_envelope()), indent=1)


@mcp.resource("strata://project/{id}/graph", name="project_graph", title="Project graph (now)", mime_type="application/json",
              description="Envelope with the full current site graph snapshot (all layers) for a project.")
def graph_resource(id: str) -> str:
    def fn(svc: Any, rt: ProjectRuntime) -> Any:
        return svc.site_snapshot(project_now(rt, svc))

    return json.dumps(envelope_json(run_tool("project_graph", id, fn)))


def _search_projects(tool: str, item_id: str, fn: Callable[[Any, ProjectRuntime], Any]) -> Envelope:
    last: Envelope | None = None
    for p in list_projects():
        env = run_tool(tool, p["project_id"], fn)
        if env.status != Status.error and env.status != Status.no_match:
            return env
        last = env
    return last or error_envelope(tool, "*", f"{item_id} not found in any project")


@mcp.resource("strata://finding/{id}", name="finding", title="Finding", mime_type="application/json",
              description="Envelope explaining one finding (searched across projects).")
def finding_resource(id: str) -> str:
    return json.dumps(envelope_json(_search_projects("explain_finding", id, lambda svc, rt: svc.explain_finding(id))))


@mcp.resource("strata://evidence/{id}", name="evidence", title="Evidence", mime_type="application/json",
              description="Envelope holding one Evidence record: source file, sha256, locator, excerpt.")
def evidence_resource(id: str) -> str:
    def fn(svc: Any, rt: ProjectRuntime) -> Any:
        return evidence_envelope("get_evidence", rt, svc, id, time.perf_counter())

    return json.dumps(envelope_json(_search_projects("get_evidence", id, fn)))


# ---------------------------------------------------------------- entry point


def mcp_http_app(host: str = "127.0.0.1"):
    return mcp.streamable_http_app(host=host)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="strata-mcp", description="Strata MCP server (stdio by default).")
    ap.add_argument("--http", action="store_true", help="serve streamable HTTP instead of stdio")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8001)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(levelname)s %(name)s: %(message)s")
    if args.http:
        print(f"Strata MCP (streamable HTTP) on http://{args.host}:{args.port}/mcp", file=sys.stderr)
        mcp.run("streamable-http", host=args.host, port=args.port)
    else:
        mcp.run("stdio")


if __name__ == "__main__":
    main()
