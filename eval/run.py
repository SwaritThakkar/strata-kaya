"""Run project metrics against the held-as-truth bundle.

Truth is read only here. Extraction defaults to cache-only to avoid unexpected
model calls; pass --provider auto or --provider gemini to request live extraction.
"""

from __future__ import annotations

import argparse
import json
import tempfile
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from strata.schema import Finding, NodeType
from strata.service import Strata

from eval.workflow import run_workflow, workflow_md

ROOT = Path(__file__).resolve().parents[1]


def jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def tag_for(finding: Finding) -> str | None:
    return finding.subject.tag if finding.subject else None


def finding_metrics(service: Strata, expected: list[dict]) -> dict:
    truth = {(r["capture_id"], r["code"], r.get("subject_tag")) for r in expected}
    predicted = set()
    # everything the system said as captures arrived, including findings later superseded by new evidence
    for f in service.store.findings(states=None):
        for capture_id in service.store.finding_captures(f.id):
            predicted.add((capture_id, f.code.value, tag_for(f)))
    tp = truth & predicted
    by_code = {}
    codes = sorted({r[1] for r in truth | predicted})
    for code in codes:
        t = {x for x in truth if x[1] == code}
        p = {x for x in predicted if x[1] == code}
        hit = t & p
        precision = len(hit) / len(p) if p else (1.0 if not t else 0.0)
        recall = len(hit) / len(t) if t else (1.0 if not p else 0.0)
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        by_code[code] = {"expected": len(t), "predicted": len(p), "matched": len(hit),
                         "precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4)}
    precision = len(tp) / len(predicted) if predicted else (1.0 if not truth else 0.0)
    recall = len(tp) / len(truth) if truth else (1.0 if not predicted else 0.0)
    return {"expected": len(truth), "predicted": len(predicted), "matched": len(tp),
            "precision": round(precision, 4), "recall": round(recall, 4),
            "f1": round(2 * precision * recall / (precision + recall), 4) if precision + recall else 0.0,
            "per_code": by_code,
            "false_positives": sorted(predicted - truth, key=lambda x: tuple(str(v or "") for v in x)),
            "false_negatives": sorted(truth - predicted, key=lambda x: tuple(str(v or "") for v in x))}


def _norm_mention(text: str) -> str:
    from strata.resolve.text import alnum, collapse_spelled, spoken_to_digits
    return alnum(collapse_spelled(spoken_to_digits(text or "")))


def _find_link(links: list[dict], item: dict) -> dict | None:
    """Same capture; exact mention, then normalised mention, then fuzzy, then (for a non-null truth) the
    link in that capture that resolved to the expected entity with a similar mention."""
    from rapidfuzz import fuzz
    same = [x for x in links if x["capture_id"] == item["capture_id"]]
    for x in same:
        if x["mention"] == item["mention"]:
            return x
    n = _norm_mention(item["mention"])
    for x in same:
        if n and _norm_mention(x["mention"]) == n:
            return x
    best = max(same, key=lambda x: fuzz.ratio(_norm_mention(x["mention"]), n), default=None)
    if best is not None and n and fuzz.ratio(_norm_mention(best["mention"]), n) >= 80:
        return best
    for x in same:  # mention text inside / around the recorded one ("chiller, 4C" vs "four C")
        m = _norm_mention(x["mention"])
        if n and m and len(n) >= 2 and (n in m or m in n):
            return x
    # the reading differs from the answer key's spelling (e.g. glare 'CH-48' read cleanly as 'CH-4B'): accept the
    # capture's link to the expected entity only when exactly one entity was linked by an image reading in it
    if item.get("entity_tag"):
        ents = {x["entity_id"] for x in same if x.get("entity_id") and x["obs_id"].split("#")[-1][:1] in ("i", "l")}
        if len(ents) == 1:
            return next(x for x in same if x.get("entity_id") in ents)
    return None


BUCKETS = ((0.0, 0.5), (0.5, 0.7), (0.7, 0.85), (0.85, 1.01))


def calibration(service: Strata, expected: list[dict]) -> list[dict]:
    """Confidence buckets vs precision: is a confident finding more often right?"""
    truth = {(r["capture_id"], r["code"], r.get("subject_tag")) for r in expected}
    rows = []
    fs = service.store.findings(states=None)
    for lo, hi in BUCKETS:
        inb = [f for f in fs if lo <= f.confidence < hi]
        ok = sum(1 for f in inb if any((c, f.code.value, tag_for(f)) in truth for c in service.store.finding_captures(f.id)))
        rows.append({"bucket": f"[{lo:.2f}, {min(hi, 1.0):.2f}]", "findings": len(inb), "correct": ok,
                     "precision": round(ok / len(inb), 3) if inb else None,
                     "needs_human": sum(1 for f in inb if f.needs_human)})
    return rows


def capture_detail(service: Strata, capture_id: str) -> list[str]:
    out = []
    cap = service.store.get_node(f"cap:{capture_id}")
    if cap is None:
        return ["  (capture not ingested)"]
    p = cap.props
    out.append(f"  capture: {p.get('kind')} `{p.get('file')}` room={p.get('room_id')} loc_conf={p.get('location_confidence')}")
    for r in (p.get("location_reasons") or [])[:3]:
        out.append(f"    - location: {r}")
    for o in service.store.nodes(type=NodeType.observation):
        q = o.props
        if q.get("capture_id") != capture_id:
            continue
        cands = ", ".join(f"{c['entity'].get('tag')} {c['score']}" for c in q.get("candidates", [])[:3])
        out.append(f"  - obs `{o.id}` src={q.get('source')} mention={q.get('mention')!r} outcome={q.get('outcome')} "
                   f"entity={q.get('entity_id')} room={q.get('room_id')} state={q.get('state')} damage={q.get('damage')} "
                   f"qty={q.get('qty')} recv={q.get('received_qty')} po_line={q.get('po_line_id')} cands=[{cands}]")
    for d in service.store.nodes(type=NodeType.decision):
        q = d.props
        if q.get("capture_id") != capture_id:
            continue
        subj = "; ".join(f"{x.get('mention')}->{x.get('outcome')}:{x.get('entity_id')}" for x in q.get("subjects", []))
        out.append(f"  - decision `{d.id}` {q.get('action')} to={q.get('to_room')} role={q.get('speaker_role')} "
                   f"override={q.get('override_words')} subjects=[{subj}] quote={q.get('quote', '')[:90]!r}")
    return out


def error_report(service: Strata, findings: dict, links: dict, queries: list[dict]) -> str:
    lines = [f"# Error analysis: {service.project_id}", "", "Generated by eval/run.py. One section per wrong prediction.", ""]
    by_key: dict[tuple, Finding] = {}
    for f in service.store.findings(states=None):
        for c in service.store.finding_captures(f.id):
            by_key.setdefault((c, f.code.value, tag_for(f)), f)
    lines += ["## False positives", ""]
    for key in findings["false_positives"]:
        f = by_key.get(tuple(key))
        lines.append(f"### FP {key[0]} {key[1]} {key[2]}")
        if f:
            lines.append(f"  finding `{f.id}` conf={f.confidence} needs_human={f.needs_human}: {f.title}. {f.explanation}")
        lines += capture_detail(service, key[0]) + [""]
    lines += ["## False negatives", ""]
    for key in findings["false_negatives"]:
        lines.append(f"### FN {key[0]} {key[1]} {key[2]}")
        lines += capture_detail(service, key[0]) + [""]
    lines += ["## Wrong links", ""]
    for r in links["incorrect"]:
        lines.append(f"- {r['capture_id']} '{r['mention']}' expected {r.get('entity_tag')} got {r.get('actual_tag')} ({r.get('outcome')})")
    lines += ["", "## Failed queries", ""]
    for q in queries:
        if not q["passed"]:
            lines.append(f"- {q['query_tool']} {json.dumps(q.get('args'))}: expected {json.dumps(q.get('expected'))[:300]} "
                         f"actual {json.dumps(q.get('actual'), default=str)[:300]}")
    return "\n".join(lines) + "\n"


def link_metrics(service: Strata, expected: list[dict]) -> dict:
    links = service.store.links()
    rows = []
    correct = 0
    for item in expected:
        row = _find_link(links, item)
        actual_tag = None
        if row and row.get("entity_id"):
            node = service.store.get_node(row["entity_id"])
            actual_tag = node.props.get("tag") if node else None
        ok = actual_tag == item.get("entity_tag")
        correct += int(ok)
        rows.append({**item, "actual_tag": actual_tag, "outcome": row.get("outcome") if row else None, "correct": ok})
    return {"expected": len(expected), "correct": correct,
            "accuracy": round(correct / len(expected), 4) if expected else 1.0,
            "incorrect": [r for r in rows if not r["correct"]]}


def evidence_capture_ids(service: Strata, evidence_ids: list[str]) -> set[str]:
    ids = set()
    for evidence_id in evidence_ids:
        ev = service.store.get_evidence(evidence_id)
        if ev:
            name = Path(ev.source).name
            for row in service.store.nodes(type=NodeType.capture):
                if Path(str(row.props.get("file", ""))).name == name or row.label == name:
                    ids.add(row.props.get("capture_id", row.id.removeprefix("cap:")))
    return ids


def run_query(service: Strata, item: dict) -> tuple[bool, dict]:
    tool, args, expected = item["query_tool"], item.get("args", {}), item.get("expected", {})
    if tool == "where_is":
        result = service.where_is(args["query"], datetime.fromisoformat(args["as_of"]) if args.get("as_of") else None)
        f = result.findings[0] if result.findings else None
        actual = {"status": result.status.value, "code": f.code.value if f else None,
                  "entity_tag": f.subject.tag if f and f.subject else None,
                  "room_id": f.location.id.removeprefix("room:") if f and f.location else None,
                  "evidence_capture_ids": sorted(evidence_capture_ids(service, f.observed.evidence_ids)) if f and f.observed else [],
                  "history_room_ids": sorted({r.get("room_id") for r in (result.timeline or []) if r.get("room_id")})}
        checks = []
        for key in ("status", "code", "entity_tag", "room_id"):
            if key in expected:
                checks.append(actual.get(key) == expected[key])
        for key in ("evidence_capture_ids", "history_room_ids"):
            if key in expected:
                checks.append(set(expected[key]).issubset(set(actual.get(key, []))))
        if "candidate_tags" in expected:
            tags = {c.entity.tag for c in (f.candidates if f else []) if c.entity.tag}
            checks.append(set(expected["candidate_tags"]).issubset(tags))
        if "needs_human" in expected:
            checks.append(result.needs_human == expected["needs_human"])
    elif tool == "what_was_decided":
        result = service.what_was_decided(**args)
        actual_rows = result.timeline or []
        actual = {"needs_human": result.needs_human,
                  "finding_codes": sorted({f.code.value for f in result.findings}),
                  "decisions": actual_rows}
        checks = []
        if "needs_human" in expected:
            checks.append(actual["needs_human"] == expected["needs_human"])
        if "finding_code" in expected:
            checks.append(expected["finding_code"] in actual["finding_codes"])
        for exp in expected.get("decisions", []):
            match = False
            for row in actual_rows:
                subjects = row.get("subjects", [])
                tags = set()
                for subject in subjects:
                    node = service.store.get_node(subject.get("entity_id")) if subject.get("entity_id") else None
                    if node:
                        tags.add(node.props.get("tag"))
                cap = row.get("capture_id")
                if ((not exp.get("capture_id") or cap == exp["capture_id"]) and
                    (not exp.get("subject_tag") or exp["subject_tag"] in tags) and
                    (not exp.get("to_room_id") or row.get("to_room") == exp["to_room_id"]) and
                    (not exp.get("by_role") or row.get("speaker_role") == exp["by_role"]) and
                    ("active" not in exp or (row.get("status") == "active") == exp["active"])):
                    match = True
                    break
            checks.append(match)
    elif tool == "verify_location":
        result = service.verify_location(args["room_id"], datetime.fromisoformat(args["as_of"]) if args.get("as_of") else None)
        codes = {f.code.value for f in result.findings}
        tags = {f.subject.tag for f in result.findings if f.subject and f.subject.tag}
        checks = [set(expected.get("finding_codes", [])) <= codes,
                  not (set(expected.get("not_codes", [])) & codes),
                  set(expected.get("subject_tags", [])) <= tags]
        actual = {"finding_codes": sorted(codes), "subject_tags": sorted(tags)}
    elif tool == "site_snapshot":
        result = service.site_snapshot(datetime.fromisoformat(args["as_of"]), args.get("room_id"))
        snap = result.snapshot
        node_by_id = {n.id: n for n in (snap.nodes if snap else [])}
        obs_ids = {n.id for n in node_by_id.values() if n.type == NodeType.observation}
        tags = {node_by_id[e.dst].props.get("tag") for e in (snap.edges if snap else [])
                if e.type.value == "DEPICTS" and e.src in obs_ids and e.dst in node_by_id}
        checks = [set(expected.get("observed_equipment_tags", [])) == tags]
        actual = {"observed_equipment_tags": sorted(tags)}
    else:
        return False, {"query_tool": tool, "error": "unsupported query tool"}
    return all(checks), {"query_tool": tool, "args": args, "expected": expected, "actual": actual, "passed": all(checks)}


def audit(service: Strata) -> dict:
    node_ids = {n.id for n in service.store.nodes()}
    entity_refs = set()
    bad_entity_refs = []
    for f in service.store.findings(states=None):
        for n in f.node_ids:
            entity_refs.add(n)
            if n not in node_ids:
                bad_entity_refs.append(n)
        for ent in (f.subject, f.location):
            if ent and ent.id not in node_ids:
                bad_entity_refs.append(ent.id)
    evidence_ids = set()
    for n in service.store.nodes():
        evidence_ids.update(n.evidence_ids)
    for e in service.store.edges():
        evidence_ids.update(e.evidence_ids)
    for f in service.store.findings(states=None):
        for claim in (f.expected, f.observed, f.decision):
            if claim:
                evidence_ids.update(claim.evidence_ids)
    missing, missing_files, invalid_locators = [], [], []
    for eid in evidence_ids:
        ev = service.store.get_evidence(eid)
        if ev is None:
            missing.append(eid)
            continue
        source = Path(ev.source)
        source = source if source.is_absolute() else service.project_dir / source
        if not source.is_file():
            missing_files.append({"evidence_id": eid, "source": ev.source})
        loc = ev.locator
        if not any(getattr(loc, field, None) is not None for field in ("page", "bbox", "row", "t_start", "frame_ts", "svg_element_id")):
            invalid_locators.append(eid)
    violations = len(set(bad_entity_refs)) + len(missing) + len(missing_files) + len(invalid_locators)
    return {"violations": violations, "bad_entity_ids": sorted(set(bad_entity_refs)), "missing_evidence": sorted(missing),
            "missing_source_files": missing_files, "evidence_without_locator": sorted(invalid_locators),
            "evidence_checked": len(evidence_ids)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, help="project directory or id under data/projects")
    parser.add_argument("--provider", choices=("cache", "stub", "auto", "gemini"), default="cache")
    parser.add_argument("--output-dir", default=str(ROOT / "eval" / "reports"))
    args = parser.parse_args()
    project = Path(args.project)
    if not project.is_absolute():
        project = ROOT / (project if project.parts[0] in ("data", ".") else Path("data/projects") / project)
    truth_dir = project / "truth"
    required = [truth_dir / "expected_findings.jsonl", truth_dir / "expected_links.jsonl", truth_dir / "expected_queries.jsonl"]
    absent = [str(p) for p in required if not p.is_file()]
    if absent:
        parser.error("truth files missing: " + ", ".join(absent))

    findings_truth, links_truth, queries_truth = (jsonl(p) for p in required)
    with tempfile.TemporaryDirectory(prefix="strata-eval-") as tmp:
        service = Strata(project, db_path=Path(tmp) / "eval.db", provider=args.provider)
        try:
            service.load_planned()
            replay = service.replay()
            findings = finding_metrics(service, findings_truth)
            links = link_metrics(service, links_truth)
            query_rows = [run_query(service, q)[1] for q in queries_truth]
            query_passed = sum(row["passed"] for row in query_rows)
            capture_nodes = service.store.nodes(type=NodeType.capture)
            missing_cache = sorted(n.props.get("capture_id", n.id.removeprefix("cap:")) for n in capture_nodes
                                   if any("not in extraction cache" in str(w) for w in n.props.get("warnings", [])))
            calib = calibration(service, findings_truth)
            errors_md = error_report(service, findings, links, query_rows)
            report = {"project_id": service.project_id, "provider": args.provider, "calibration": calib,
                      "replay": {"summary": replay.summary, "status": replay.status.value},
                      "extraction_coverage": {"captures": len(capture_nodes),
                                              "with_extraction": len(capture_nodes) - len(missing_cache),
                                              "missing_cache_captures": missing_cache,
                                              "complete": not missing_cache},
                      "findings": findings, "links": links,
                      "queries": {"expected": len(query_rows), "passed": query_passed,
                                  "accuracy": round(query_passed / len(query_rows), 4) if query_rows else 1.0,
                                  "checks": query_rows},
                      "hallucination_audit": audit(service),
                      "telemetry": {"models": [m.model_dump(mode="json") for m in replay.telemetry.models],
                                    "latency_ms": replay.telemetry.latency_ms}}
        finally:
            service.close()
    wf = run_workflow(project, args.provider)
    if wf is not None:
        report["workflow"] = wf

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = project.name
    (out_dir / f"{stem}.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    lines = [f"# Evaluation: {stem}", "",
             f"Provider: `{report['provider']}`", f"Replay: {report['replay']['summary']}", "",
             "## Extraction coverage", "",
             f"{report['extraction_coverage']['with_extraction']}/{report['extraction_coverage']['captures']} captures have cached extractions.",
             ("Complete." if report['extraction_coverage']['complete'] else
              "Partial; findings and query scores are provisional because some captures had no extraction cache."), "",
             "## Findings", "",
             f"Precision {findings['precision']:.3f} · Recall {findings['recall']:.3f} · F1 {findings['f1']:.3f}", "",
             "| Code | Expected | Predicted | Matched | Precision | Recall | F1 |", "|---|---:|---:|---:|---:|---:|---:|"]
    for code, row in findings["per_code"].items():
        lines.append(f"| {code} | {row['expected']} | {row['predicted']} | {row['matched']} | {row['precision']:.3f} | {row['recall']:.3f} | {row['f1']:.3f} |")
    lines += ["", "## Calibration (confidence vs precision)", "", "| Confidence | Findings | Correct | Precision | Needs human |",
              "|---|---:|---:|---:|---:|"]
    for row in report["calibration"]:
        prec = "-" if row["precision"] is None else f"{row['precision']:.3f}"
        lines.append(f"| {row['bucket']} | {row['findings']} | {row['correct']} | {prec} | {row['needs_human']} |")
    lines += ["", "## Links", "", f"{links['correct']}/{links['expected']} correct ({links['accuracy']:.3f}).", "",
              "## Queries", "", f"{query_passed}/{len(query_rows)} passed.", "",
              "## Evidence audit", "", f"{report['hallucination_audit']['violations']} violations across {report['hallucination_audit']['evidence_checked']} evidence references.", "",
              "## Telemetry", "", f"Total replay latency: {report['telemetry']['latency_ms']} ms.", ""]
    for model in report["telemetry"]["models"]:
        lines.append(f"- {model['model']}: {model['calls']} call(s), {model['cache_hits']} cache hit(s), ${model['usd']:.6f}")
    if wf is not None:
        lines += [""] + workflow_md(wf)
    (out_dir / f"{stem}.md").write_text("\n".join(lines), encoding="utf-8")
    (out_dir / f"{stem}_errors.md").write_text(errors_md, encoding="utf-8")
    print(f"Wrote {out_dir / (stem + '.md')} and {out_dir / (stem + '.json')}")
    print(f"Findings F1 {findings['f1']:.3f}; links {links['accuracy']:.3f}; queries {query_passed}/{len(query_rows)}; audit violations {report['hallucination_audit']['violations']}")
    if wf is not None:
        print(f"Workflow checks {wf['passed']}/{wf['total']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
