"""Strata command line: ``uv run strata <command>``. ``--json`` prints raw Envelopes."""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from strata.mcp_server import (
    envelope_json,
    error_envelope,
    project_now,
    projects_envelope,
    resolve_input_file,
    run_tool,
)
from strata.schema import CaptureKind, Envelope, Layer, Status

console = Console()
STATUS_STYLE = {Status.ok: "green", Status.needs_human: "yellow", Status.no_match: "cyan", Status.error: "red"}
SEV_STYLE = {"critical": "bold red", "high": "red", "medium": "yellow", "info": "dim"}


# ---------------------------------------------------------------- rendering


def _loc(ev) -> str:
    return ", ".join(f"{k}={v}" for k, v in ev.locator.model_dump(exclude_none=True).items()) or "-"


def render(env: Envelope) -> None:
    style = STATUS_STYLE.get(env.status, "white")
    head = Text()
    head.append(f"{env.status.value.upper()}  ", style=f"bold {style}")
    head.append(env.summary)
    sub = f"{env.tool} · project {env.project_id} · as of {env.as_of.isoformat()} · confidence {env.confidence:.2f}"
    sub += f" · {env.telemetry.latency_ms} ms"
    if env.cursor:
        sub += f" · cursor {env.cursor}"
    body = Text.assemble(head, "\n", (sub, "dim"))
    if env.needs_human:
        body.append("\nNEEDS HUMAN: ", style="bold yellow")
        body.append(env.human_question or "(no question given)")
    console.print(Panel(body, border_style=style))

    if env.findings:
        t = Table(title="Findings", show_lines=False, expand=True)
        for c in ("id", "code", "sev", "title", "subject", "location", "conf", "human?"):
            t.add_column(c, overflow="fold")
        for f in env.findings:
            t.add_row(
                f.id, f.code.value, Text(f.severity.value, style=SEV_STYLE.get(f.severity.value, "")),
                f.title + (" [resolved]" if f.resolved else ""),
                f.subject.label if f.subject else "-", f.location.label if f.location else "-",
                f"{f.confidence:.2f}", Text("yes", style="yellow") if f.needs_human else "no",
            )
        console.print(t)
        for f in env.findings:
            if f.needs_human and f.human_question:
                console.print(f"  [yellow]?[/] {f.id}: {f.human_question}")
    if env.entities:
        console.print("Entities: " + ", ".join(f"{e.label} ({e.type.value})" for e in env.entities))
    if env.actions:
        t = Table(title="Draft actions (never sent; need approval)", expand=True)
        for c in ("kind", "title", "to_role"):
            t.add_column(c, overflow="fold")
        for a in env.actions:
            t.add_row(a.kind, a.title, a.to_role)
        console.print(t)
    if env.timeline:
        t = Table(title="Timeline", expand=True)
        keys: list[str] = []
        for row in env.timeline[:200]:
            for k in row:
                if k not in keys and len(keys) < 6:
                    keys.append(k)
        for k in keys:
            t.add_column(k, overflow="fold")
        for row in env.timeline[:200]:
            t.add_row(*[_short(row.get(k)) for k in keys])
        console.print(t)
        if len(env.timeline) > 200:
            console.print(f"[dim]… {len(env.timeline) - 200} more rows (use --json)[/]")
    if env.snapshot:
        by: dict[str, int] = {}
        for n in env.snapshot.nodes:
            by[f"{n.layer.value}/{n.type.value}"] = by.get(f"{n.layer.value}/{n.type.value}", 0) + 1
        console.print(f"Snapshot as of {env.snapshot.as_of.isoformat()}: {len(env.snapshot.nodes)} nodes, "
                      f"{len(env.snapshot.edges)} edges")
        for k, v in sorted(by.items()):
            console.print(f"  {k}: {v}")
    if env.graph_delta:
        d = env.graph_delta
        console.print(f"Graph delta: +{len(d.nodes_added)} nodes, +{len(d.edges_added)} edges, "
                      f"{len(d.edges_invalidated)} edges invalidated")
    if env.evidence:
        t = Table(title="Evidence", expand=True)
        for c in ("id", "source", "locator", "excerpt"):
            t.add_column(c, overflow="fold")
        for ev in env.evidence:
            t.add_row(ev.id, ev.source, _loc(ev), _short(ev.excerpt, 80))
        console.print(t)
    if env.telemetry.models:
        console.print("[dim]Models: " + "; ".join(
            f"{m.model} calls={m.calls} cache_hits={m.cache_hits} ${m.usd:.4f}" for m in env.telemetry.models) + "[/]")


def _short(v: Any, n: int = 60) -> str:
    if v is None:
        return "-"
    s = v if isinstance(v, str) else json.dumps(v, default=str)
    return s if len(s) <= n else s[: n - 1] + "…"


def emit(env: Envelope, as_json: bool) -> int:
    if as_json:
        print(json.dumps(envelope_json(env), indent=2))
    else:
        render(env)
    return 1 if env.status == Status.error else 0


# ---------------------------------------------------------------- commands


def _parse(rt, v, name):
    from strata.mcp_server import parse_dt

    return parse_dt(v, rt.tz, name)


def cmd(args: argparse.Namespace) -> Envelope:
    p = args.project
    c = args.command
    if c == "projects":
        return projects_envelope()
    if c == "load":
        return run_tool("load_planned", p, lambda svc, rt: svc.load_planned())
    if c == "replay":
        return run_tool("replay", p, lambda svc, rt: svc.replay(until=_parse(rt, args.until, "until")))
    if c == "ingest":
        def fn(svc, rt):
            path = resolve_input_file(rt, args.file)
            t = _parse(rt, args.sim_time, "sim_time")
            if args.site_walk or args.kind == "video":
                return svc.ingest_site_walk(str(path), started_at=t or project_now(rt, svc), device_id=args.device_id)
            return svc.ingest_capture(str(path), kind=CaptureKind(args.kind) if args.kind else None, sim_time=t,
                                      device_id=args.device_id, location_hint=args.location_hint, note=args.note)
        return run_tool("ingest_capture", p, fn)
    if c == "verify":
        return run_tool("verify_location", p, lambda svc, rt: svc.verify_location(args.room, as_of=_parse(rt, args.as_of, "as_of")))
    if c == "where":
        return run_tool("where_is", p, lambda svc, rt: svc.where_is(args.query, as_of=_parse(rt, args.as_of, "as_of")))
    if c == "decisions":
        return run_tool("what_was_decided", p, lambda svc, rt: svc.what_was_decided(
            topic=args.topic, room_id=args.room, since=_parse(rt, args.since, "since"), until=_parse(rt, args.until, "until")))
    if c == "changes":
        return run_tool("get_changes", p, lambda svc, rt: svc.get_changes(cursor=args.cursor, limit=args.limit))
    if c == "snapshot":
        return run_tool("site_snapshot", p, lambda svc, rt: svc.site_snapshot(
            _parse(rt, args.as_of, "as_of") or project_now(rt, svc), room_id=args.room,
            layer=Layer(args.layer) if args.layer else None))
    if c == "explain":
        return run_tool("explain_finding", p, lambda svc, rt: svc.explain_finding(args.finding_id))
    if c == "resolve":
        return run_tool("resolve_finding", p, lambda svc, rt: svc.resolve_finding(args.finding_id, args.resolution, args.by_role))
    return error_envelope(c, p, f"unknown command {c}")


def serve(args: argparse.Namespace) -> int:
    """API (port 8000) and MCP streamable HTTP (port 8001) in one process, sharing engine instances."""
    import asyncio

    import uvicorn

    from strata.api import app
    from strata.mcp_server import mcp_http_app

    async def both() -> None:
        api = uvicorn.Server(uvicorn.Config(app, host=args.host, port=args.api_port, log_level="info"))
        mcp_srv = uvicorn.Server(uvicorn.Config(mcp_http_app(args.host), host=args.host, port=args.mcp_port, log_level="info"))
        console.print(f"[bold]Strata[/] API  http://{args.host}:{args.api_port}/api/projects   (docs: /docs)")
        console.print(f"[bold]Strata[/] MCP  http://{args.host}:{args.mcp_port}/mcp   (streamable HTTP)")
        await asyncio.gather(api.serve(), mcp_srv.serve())

    try:
        asyncio.run(both())
    except KeyboardInterrupt:
        pass
    return 0


def run_eval(args: argparse.Namespace) -> int:
    try:
        from eval import run as eval_run  # type: ignore[attr-defined]
    except ImportError as exc:
        console.print(f"[red]eval.run is not available yet: {exc}[/]")
        return 2
    argv = list(args.eval_args or [])
    if args.project and "--project" not in argv:
        from strata.mcp_server import projects_root

        argv = ["--project", str(projects_root() / args.project)] + argv
    entry = getattr(eval_run, "main", None)
    if entry is None:
        import runpy

        sys.argv = ["eval.run", *argv]
        runpy.run_module("eval.run", run_name="__main__")
        return 0
    try:
        rc = entry(argv)
    except TypeError:
        sys.argv = ["eval.run", *argv]
        rc = entry()
    return int(rc or 0)


def render_answer(env: Envelope) -> None:
    a = env.answer
    if a is None:
        render(env)
        return
    style = STATUS_STYLE.get(env.status, "white")
    body = Text(a.text)
    body.append(f"\n\nspoken: {a.spoken}", style="dim")
    meta = f"confidence {env.confidence:.2f} · grounded {'yes' if a.grounded else 'NO'} · {env.telemetry.latency_ms} ms"
    if a.question_source != "text":
        meta += f" · heard: \"{a.question}\""
    body.append("\n" + meta, style="dim")
    if env.needs_human and env.human_question:
        body.append("\nNEEDS HUMAN: ", style="bold yellow")
        body.append(env.human_question)
    console.print(Panel(body, title=f"{env.status.value} · session {a.session_id}", border_style=style))
    for st in a.steps:
        console.print(f"  [dim]→ {st.tool}({', '.join(f'{k}={v}' for k, v in st.args.items())}) [{st.status.value}] "
                      f"{st.summary[:90]}[/]")
    evs = {e.id: e for e in env.evidence}
    for c in a.citations:
        e = evs.get(c)
        if e:
            console.print(f"  [cyan]{c}[/] {e.source} ({_loc(e)}) {_short(e.excerpt, 50)}")
    if a.draft_capture:
        console.print(f"  [yellow]draft capture:[/] {a.draft_capture.get('kind')} · {a.draft_capture.get('note')}")
    if a.follow_ups:
        console.print("  [dim]try:[/] " + " | ".join(a.follow_ups))
    usage = [m for m in env.telemetry.models if m.calls or m.cache_hits]
    if usage:
        console.print("  [dim]models: " + "; ".join(f"{m.model} calls={m.calls} cached={m.cache_hits} ${m.usd:.5f}"
                                                   for m in usage) + "[/]")


def run_ask(args: argparse.Namespace) -> int:
    import asyncio
    from pathlib import Path

    from strata.ask import ask_once

    env = asyncio.run(ask_once(args.project, args.question, audio=Path(args.audio) if args.audio else None,
                               image=Path(args.image) if args.image else None, session_id=args.session,
                               room_hint=args.room_hint, role=args.role))
    if args.json:
        print(json.dumps(envelope_json(env), indent=2))
    else:
        render_answer(env)
    return 1 if env.status == Status.error else 0


def run_chat(args: argparse.Namespace) -> int:
    """REPL with memory. Attach media with '@path/to/photo.jpg question' or '@path/to/clip.wav'."""
    import asyncio
    from pathlib import Path

    from mcp.client import Client

    from strata.ask import AskAgent
    from strata.mcp_server import mcp, resolve_project_id

    pid = resolve_project_id(args.project)
    console.print(f"[bold]Strata chat[/] · project {pid} · '@file' attaches a photo or audio · 'quit' to leave")

    async def loop() -> None:
        sid = args.session
        async with Client(mcp) as c:
            agent = AskAgent(pid, c)
            while True:
                try:
                    line = await asyncio.to_thread(console.input, "[bold cyan]you>[/] ")
                except (EOFError, KeyboardInterrupt):
                    break
                if line.strip().lower() in ("quit", "exit", ":q"):
                    break
                image = audio = None
                words = []
                for w in line.split():
                    p = Path(w[1:]) if w.startswith("@") else None
                    if p and p.is_file():
                        if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".heic", ".pdf"):
                            image = p
                        else:
                            audio = p
                    else:
                        words.append(w)
                env = await agent.turn(" ".join(words) or None, audio=audio, image=image, session_id=sid,
                                       room_hint=args.room_hint, role=args.role)
                if env.answer:
                    sid = env.answer.session_id
                render_answer(env)

    asyncio.run(loop())
    return 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("-p", "--project", default=os.environ.get("STRATA_PROJECT"),
                        help="project id under data/projects (default: $STRATA_PROJECT, the only project, or alpha)")
    common.add_argument("--json", action="store_true", help="print the raw Envelope as JSON")

    ap = argparse.ArgumentParser(prog="strata", description="Strata: Amber's living memory of the job site.", parents=[common])
    sp = ap.add_subparsers(dest="command", required=True)
    kinds = [k.value for k in CaptureKind]

    sp.add_parser("projects", parents=[common], help="list projects")
    sp.add_parser("load", parents=[common], help="build the planned layer (idempotent)")
    s = sp.add_parser("replay", parents=[common], help="ingest manifest captures in order")
    s.add_argument("--until", help="ISO time; stop after captures at this sim time")
    s = sp.add_parser("ingest", parents=[common], help="ingest one capture file")
    s.add_argument("file")
    s.add_argument("--kind", choices=kinds)
    s.add_argument("--sim-time")
    s.add_argument("--location-hint")
    s.add_argument("--device-id")
    s.add_argument("--note")
    s.add_argument("--site-walk", action="store_true", help="treat as a narrated site walk (video/audio)")
    s = sp.add_parser("verify", parents=[common], help="verify what is in a room")
    s.add_argument("room")
    s.add_argument("--as-of")
    s = sp.add_parser("where", parents=[common], help="where is an item (tag, serial, description)")
    s.add_argument("query")
    s.add_argument("--as-of")
    s = sp.add_parser("decisions", parents=[common], help="what was decided")
    s.add_argument("--topic")
    s.add_argument("--room")
    s.add_argument("--since")
    s.add_argument("--until")
    s = sp.add_parser("changes", parents=[common], help="change feed")
    s.add_argument("--cursor")
    s.add_argument("--limit", type=int, default=50)
    s = sp.add_parser("snapshot", parents=[common], help="graph as of a time")
    s.add_argument("--as-of", help="ISO time (default: project now)")
    s.add_argument("--room")
    s.add_argument("--layer", choices=[layer.value for layer in Layer])
    s = sp.add_parser("explain", parents=[common], help="explain a finding")
    s.add_argument("finding_id")
    s = sp.add_parser("resolve", parents=[common], help="resolve a finding")
    s.add_argument("finding_id")
    s.add_argument("--resolution", required=True)
    s.add_argument("--by-role", required=True)
    s = sp.add_parser("serve", parents=[common], help="run REST API (8000) and MCP HTTP (8001) together")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--api-port", type=int, default=8000)
    s.add_argument("--mcp-port", type=int, default=8001)
    s = sp.add_parser("ask", parents=[common], help="ask the site a question (text, --image, --audio)")
    s.add_argument("question", nargs="?")
    s.add_argument("--image")
    s.add_argument("--audio")
    s.add_argument("--session", help="session id from a previous answer, to continue the conversation")
    s.add_argument("--room-hint")
    s.add_argument("--role")
    s = sp.add_parser("chat", parents=[common], help="interactive conversation with memory")
    s.add_argument("--session")
    s.add_argument("--room-hint")
    s.add_argument("--role")
    s = sp.add_parser("eval", parents=[common], help="run eval.run (extra args passed through)")
    s.add_argument("eval_args", nargs=argparse.REMAINDER)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "serve":
        return serve(args)
    if args.command == "eval":
        return run_eval(args)
    if args.command == "ask":
        return run_ask(args)
    if args.command == "chat":
        return run_chat(args)
    if args.json:
        import logging

        logging.disable(logging.WARNING)
    with console.status(f"strata {args.command}…", spinner="dots") if not args.json and sys.stdout.isatty() else _Null():
        env = cmd(args)
    return emit(env, args.json)


class _Null:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


if __name__ == "__main__":
    sys.exit(main())
