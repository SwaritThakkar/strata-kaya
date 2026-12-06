"""Ask evaluation (docs/ASK_DESIGN.md §6).

    uv run python -m eval.ask_run --project data/projects/alpha [--provider auto|gemini|rules]

Fresh scratch DB, full replay, then every item of truth/ask_eval.jsonl through the real Ask agent (which
reaches Strata only over MCP), dialogs in order with their session memory. Writes
eval/reports/<project>_ask.md and .json. Only eval/ reads truth/.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import shutil
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _norm(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", s.upper())


def _pct(xs: list[float], p: float) -> float:
    if not xs:
        return 0.0
    xs = sorted(xs)
    k = min(len(xs) - 1, max(0, round(p * (len(xs) - 1))))
    return xs[k]


async def run(project_dir: Path, provider: str, limit: int | None) -> dict:
    pid = project_dir.name
    scratch = ROOT / ".cache" / "tmp" / "eval-ask" / f"{pid}-{provider}"
    shutil.rmtree(scratch, ignore_errors=True)
    scratch.mkdir(parents=True)
    os.environ["STRATA_DB_DIR"] = str(scratch)
    os.environ["STRATA_PROJECTS_DIR"] = str(project_dir.parent.resolve())
    os.environ["STRATA_ASK_PROVIDER"] = provider
    os.environ.pop("STRATA_STUB", None)

    from mcp.client import Client

    from strata.ask import AskAgent, n_claims
    from strata.mcp_server import mcp, reset_runtimes, run_tool

    reset_runtimes()
    t0 = time.perf_counter()
    rep = run_tool("replay", pid, lambda svc, rt: svc.replay())
    replay_s = time.perf_counter() - t0
    # the uploads made by a confirmed telling turn go to captures/uploads; remember what was there
    uploads = project_dir / "captures" / "uploads"
    before = set(uploads.iterdir()) if uploads.is_dir() else set()

    items = [json.loads(line) for line in (project_dir / "truth" / "ask_eval.jsonl").read_text().splitlines() if line.strip()]
    items = items[:limit] if limit else items
    rows: list[dict] = []
    async with Client(mcp) as client:
        agent = AskAgent(pid, client)
        sessions: dict[str, str | None] = {}
        for it in items:
            exp = it["expect"]
            env = await agent.turn(
                it.get("text"), session_id=sessions.get(it["dialog"]), room_hint=it.get("room_hint"),
                image=(project_dir / it["image"]) if it.get("image") else None,
                audio=(project_dir / it["audio"]) if it.get("audio") else None)
            a = env.answer
            sessions[it["dialog"]] = a.session_id if a else sessions.get(it["dialog"])
            text = a.text if a else env.summary
            g = next((r for r in env.timeline or [] if r.get("kind") == "grounding"), {})
            evs = {e.id: e for e in env.evidence}
            cited = []
            for c in (a.citations if a else []):
                e = evs.get(c)
                if e:
                    src = e.source
                    try:
                        src = str(Path(src).resolve().relative_to(project_dir.resolve()))
                    except ValueError:
                        pass
                    cited.append(src)
            ents_ok = None
            if exp["entities"]:
                hay = _norm(text) + " " + text.lower()
                ents_ok = all((_norm(x) in _norm(text)) if re.search(r"\d", x) else (x.lower() in hay) for x in exp["entities"])
            gem = [m for m in env.telemetry.models if m.model.startswith("gemini")]
            rows.append({
                "id": it["id"], "dialog": it["dialog"], "kind": it["kind"], "question": a.question if a else it.get("text"),
                "status": env.status.value, "needs_human": env.needs_human, "human_question": env.human_question,
                "answer": text, "spoken": a.spoken if a else "", "grounded": a.grounded if a else False,
                "claims": n_claims(text), "unsupported": g.get("unsupported_in_final", 0),
                "removed_from_draft": g.get("removed_from_draft", []), "planner": g.get("planner"), "notes": g.get("notes"),
                "entities_expected": exp["entities"], "entities_ok": ents_ok,
                "expect_needs_human": exp["needs_human"], "expect_general": bool(exp.get("general")),
                "general_ok": (text.startswith("General knowledge") and not re.search(r"\b[A-Z]{1,6}\d*(?:-[A-Z0-9]+)+\b", text))
                if exp.get("general") else None, "follow_up": exp["follow_up"], "telling": exp.get("telling"),
                "draft": bool(a and a.draft_capture), "ingested": bool(a and any(s.tool == "ingest_capture" and s.status.value != "error" for s in a.steps)),
                "cited_sources": cited, "expected_sources": exp["sources"],
                "steps": [f"{s.tool}:{s.status.value}" for s in (a.steps if a else [])],
                "step_args": [{"tool": s.tool, "args": s.args} for s in (a.steps if a else [])],
                "latency_ms": env.telemetry.latency_ms,
                "gemini_calls": sum(m.calls for m in gem), "gemini_cache_hits": sum(m.cache_hits for m in gem),
                "usd": round(sum(m.usd for m in gem), 6),
            })
            print(f"{it['id']} {env.status.value:11} ents={ents_ok} g={rows[-1]['grounded']} {rows[-1]['planner']} "
                  f"{env.telemetry.latency_ms}ms | {text[:90]}", file=sys.stderr)
    # leave the project bundle as we found it
    if uploads.is_dir():
        for p in set(uploads.iterdir()) - before:
            p.unlink()
    return {"project": pid, "provider": provider, "replay_s": round(replay_s, 2), "replay_summary": rep.summary,
            "rows": rows, "metrics": metrics(rows)}


def metrics(rows: list[dict]) -> dict:
    ent = [r for r in rows if r["entities_ok"] is not None]
    fu = [r for r in ent if r["follow_up"]]
    claims = sum(r["claims"] for r in rows)
    unsup = sum(r["unsupported"] for r in rows)
    tp = sum(1 for r in rows if r["needs_human"] and r["expect_needs_human"])
    fp = sum(1 for r in rows if r["needs_human"] and not r["expect_needs_human"])
    fn = sum(1 for r in rows if not r["needs_human"] and r["expect_needs_human"])
    cprec, crec = [], []
    for r in rows:
        caps = [s for s in r["cited_sources"] if s.startswith("captures/")]
        if r["expected_sources"]:
            crec.append(len(set(r["expected_sources"]) & set(caps)) / len(set(r["expected_sources"])))
            if caps:
                cprec.append(sum(1 for s in caps if s in r["expected_sources"]) / len(caps))
    lat = [r["latency_ms"] for r in rows]
    planners: dict[str, int] = {}
    for r in rows:
        planners[r["planner"] or "n/a"] = planners.get(r["planner"] or "n/a", 0) + 1
    tell = [r for r in rows if r["telling"]]
    return {
        "items": len(rows),
        "entity_accuracy": round(sum(r["entities_ok"] for r in ent) / len(ent), 3) if ent else None,
        "entity_items": len(ent),
        "follow_up_resolution": round(sum(r["entities_ok"] for r in fu) / len(fu), 3) if fu else None,
        "follow_up_items": len(fu),
        "grounding_rate": round((claims - unsup) / claims, 4) if claims else 1.0,
        "claims_checked": claims,
        "answers_with_draft_claims_removed": sum(1 for r in rows if r["removed_from_draft"]),
        "citation_precision_captures": round(statistics.mean(cprec), 3) if cprec else None,
        "citation_recall_captures": round(statistics.mean(crec), 3) if crec else None,
        "abstention_precision": round(tp / (tp + fp), 3) if tp + fp else None,
        "abstention_recall": round(tp / (tp + fn), 3) if tp + fn else None,
        "general_knowledge_ok": (f"{sum(1 for r in rows if r.get('general_ok'))}/{sum(1 for r in rows if r.get('expect_general'))}"
                                 if any(r.get("expect_general") for r in rows) else None),
        "telling_ok": all((r["draft"] if r["telling"] == "draft" else r["ingested"]) for r in tell) if tell else None,
        "latency_p50_ms": _pct(lat, 0.5), "latency_p95_ms": _pct(lat, 0.95),
        "gemini_calls": sum(r["gemini_calls"] for r in rows), "gemini_cache_hits": sum(r["gemini_cache_hits"] for r in rows),
        "usd_total": round(sum(r["usd"] for r in rows), 5),
        "usd_per_turn": round(sum(r["usd"] for r in rows) / len(rows), 6) if rows else 0.0,
        "planners": planners,
    }


def report(res: dict) -> str:
    m = res["metrics"]
    f = lambda v: "n/a" if v is None else (f"{v:.3f}" if isinstance(v, float) else str(v))  # noqa: E731
    out = [f"# Ask evaluation: {res['project']} (provider `{res['provider']}`)", "",
           f"Fresh DB, full replay in {res['replay_s']} s, then {m['items']} turns from `truth/ask_eval.jsonl` through the Ask "
           "agent, which reaches Strata only over MCP (in-memory transport). Generated by `eval/ask_run.py`.", "",
           "| Metric | Value | How it is measured |", "|---|---|---|",
           f"| Entity accuracy | {f(m['entity_accuracy'])} ({m['entity_items']} items) | every expected tag / room / role / number appears in the answer text |",
           f"| Follow-up resolution | {f(m['follow_up_resolution'])} ({m['follow_up_items']} items) | entity accuracy on turns that depend on conversation memory |",
           f"| Grounding rate | {f(m['grounding_rate'])} ({m['claims_checked']} claims) | tags, rooms, numbers, dates in final answers supported by tool facts |",
           f"| Drafts repaired by the verifier | {m['answers_with_draft_claims_removed']} | answers where the verifier removed an unsupported claim |",
           f"| Citation precision (captures) | {f(m['citation_precision_captures'])} | cited capture files that are expected evidence |",
           f"| Citation recall (captures) | {f(m['citation_recall_captures'])} | expected evidence files that were cited |",
           f"| Abstention precision / recall | {f(m['abstention_precision'])} / {f(m['abstention_recall'])} | `needs_human` vs items that should clarify or abstain |",
           f"| Telling turn (draft, then ingest on confirm) | {f(m['telling_ok'])} | |",
           f"| General-knowledge answers labelled, no project claims | {f(m.get('general_knowledge_ok'))} | |",
           f"| Latency p50 / p95 | {m['latency_p50_ms']} / {m['latency_p95_ms']} ms | per turn, end to end |",
           f"| Gemini calls / cache hits | {m['gemini_calls']} / {m['gemini_cache_hits']} | Ask planning + phrasing + perception |",
           f"| Cost | ${m['usd_total']:.5f} total, ${m['usd_per_turn']:.6f} per turn | list price, paid tier |",
           f"| Planner used | {', '.join(f'{k}: {v}' for k, v in m['planners'].items())} | `rules` = deterministic fallback |",
           "", "## Turns", "", "| id | kind | question | status | entities | grounded | ms | answer |", "|---|---|---|---|---|---|---|---|"]
    for r in res["rows"]:
        q = (r["question"] or "").replace("|", "/")[:60]
        a = r["answer"].replace("|", "/").replace("\n", " ")[:160]
        out.append(f"| {r['id']} | {r['kind']} | {q} | {r['status']} | {f(r['entities_ok'])} | {r['grounded']} | "
                   f"{r['latency_ms']} | {a} |")
    notes = sorted({n for r in res["rows"] for n in (r["notes"] or [])})
    if notes:
        out += ["", "## Provider notes", ""] + [f"- {n[:300]}" for n in notes]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default="data/projects/alpha")
    ap.add_argument("--provider", default="auto", choices=["auto", "gemini", "rules"])
    ap.add_argument("--limit", type=int)
    ap.add_argument("--out", default=None, help="report basename (default eval/reports/<project>_ask)")
    args = ap.parse_args(argv)
    pdir = Path(args.project).resolve()
    res = asyncio.run(run(pdir, args.provider, args.limit))
    base = Path(args.out) if args.out else ROOT / "eval" / "reports" / f"{pdir.name}_ask"
    base.parent.mkdir(parents=True, exist_ok=True)
    base.with_suffix(".json").write_text(json.dumps(res, indent=1, default=str))
    base.with_suffix(".md").write_text(report(res))
    print(json.dumps(res["metrics"], indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
