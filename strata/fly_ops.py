"""Site Fly calls shared by MCP and REST: the slow model reads run off the engine thread with progress,
the graph write runs on it. Progress is published on the project stream as `flight_progress`."""

from __future__ import annotations

import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from strata import fly
from strata.graph.util import sha256_file
from strata.schema import Envelope, Status

JOBS: dict[tuple[str, str], dict] = {}  # (project, flight_id) -> {status, done, total, error}
_LOCK = threading.Lock()


def _job(pid: str, fid: str, **kw) -> dict:
    with _LOCK:
        j = JOBS.setdefault((pid, fid), {"flight_id": fid, "status": "processing", "done": 0, "total": 0})
        j.update(kw)
        return dict(j)


def jobs_for(pid: str) -> list[dict]:
    with _LOCK:
        return [dict(v) for (p, _), v in JOBS.items() if p == pid]


def flight_id_for(project_dir: Path, path: Path) -> tuple[str, Path, dict | None]:
    """(flight id, canonical file, manifest row): bytes equal to a prepared flight reuse its id and file."""
    sha = sha256_file(path)
    row = fly.manifest_row_for(project_dir, sha)
    if row:
        return row["flight_id"], project_dir / row["file"], row
    return f"fly_{sha[:12]}", path, None


def is_cached(path: Path) -> bool:
    return fly.cached_read(path) is not None


def ingest_flight_call(project_id: str | None, path: Path, sim_time: datetime | None = None,
                       title: str | None = None) -> Envelope:
    """Blocking: read (cache or model, off the engine thread, publishing progress), then record on the engine."""
    from strata.extract.runner import Extractor
    from strata.mcp_server import error_envelope, get_runtime, run_tool

    rt = get_runtime(project_id)
    pid = rt.project_id
    fid, path, _row = flight_id_for(rt.path, path)
    total = None
    if not is_cached(path):
        provider = rt.call(lambda svc: getattr(svc, "provider", "auto"))
        ext = Extractor(provider)

        def progress(n: int, of: int, merged) -> None:
            j = _job(pid, fid, done=n, total=of, status="processing", items=len(merged.items))
            rt.publish("flight_progress", j)

        _job(pid, fid, status="processing", done=0, total=0)
        rt.publish("flight_progress", _job(pid, fid))
        try:
            fly.extract_flight(path, ext, progress)
        except Exception as exc:  # report, never crash the stream
            j = _job(pid, fid, status="error", error=f"{type(exc).__name__}: {exc}")
            rt.publish("flight_progress", j)
            return error_envelope("ingest_capture", pid, f"flight read failed: {j['error']}")
        total = _job(pid, fid)["total"]
    env = run_tool("ingest_capture", pid, lambda svc, _rt: fly.ingest_flight(svc, path, sim_time=sim_time, title=title,
                                                                             flight_id=fid), mutating=True)
    j = _job(pid, fid, status="error" if env.status == Status.error else "done", done=total or 0, total=total or 0)
    rt.publish("flight_progress", {**j, "summary": env.summary})
    return env


def start_flight(project_id: str | None, path: Path, sim_time: datetime | None = None,
                 title: str | None = None) -> tuple[str, bool]:
    """Background ingest for uploads. Returns (flight id, already cached)."""
    from strata.mcp_server import get_runtime

    rt = get_runtime(project_id)
    fid, cpath, _ = flight_id_for(rt.path, path)
    cached = is_cached(cpath)
    _job(rt.project_id, fid, status="processing", done=0, total=0)
    threading.Thread(target=ingest_flight_call, args=(project_id, path, sim_time, title), daemon=True,
                     name=f"flight-{fid}").start()
    return fid, cached


def site_fly_call(action: str, project_id: str | None, **kw: Any) -> Envelope:
    from strata.mcp_server import run_ticket_write, run_tool

    if action == "request":
        return run_ticket_write("site_fly", project_id, lambda svc, rt: fly.site_fly(svc, "request", **kw))
    if action == "status":
        fid = kw.get("flight_id")

        def fn(svc, rt):
            env = fly.site_fly(svc, "list")
            running = [j for j in jobs_for(rt.project_id) if not fid or j["flight_id"] == fid]
            rows = [r for r in (env.timeline or []) if not fid or r.get("flight_id") == fid]
            byid = {r["flight_id"]: r for r in rows}
            for j in running:
                byid[j["flight_id"]] = {**byid.get(j["flight_id"], {}), **j}
            env.timeline = list(byid.values())
            env.summary = "; ".join(f"{r['flight_id']}: {r.get('status')}" + (
                f" ({r.get('done')}/{r.get('total')} frame grids read)" if r.get("status") == "processing" and r.get("total") else "")
                for r in env.timeline) or "No flights."
            return env
        return run_tool("site_fly", project_id, fn)
    return run_tool("site_fly", project_id, lambda svc, rt: fly.site_fly(svc, action, **kw))
