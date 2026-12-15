"""Workflow scenarios (change approval, loops, notifications, morning brief) checked against
truth/expected_workflow.json. Each scenario replays the project into its own fresh DB."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from strata.service import Strata


def _key(r: dict) -> tuple:
    return (r["tag"], r["action"], r.get("to_room"))


def _rows(env) -> list[dict]:
    return env.timeline or []


def _findings(svc: Strata) -> list[dict]:
    out = []
    for f in svc.store.findings(states=None):
        for cap in svc.store.finding_captures(f.id):
            out.append({"capture_id": cap, "code": f.code.value, "subject_tag": f.subject.tag if f.subject else None,
                        "location_room_id": f.location.id.split(":", 1)[1] if f.location else None,
                        "severity": f.severity.value, "state": (svc.store.finding_meta(f.id) or {}).get("state")})
    return out


def _match(want: dict, got: dict) -> bool:
    return all(got.get(k) == v for k, v in want.items())


def _check(checks: list, name: str, ok: bool, detail: str = "") -> None:
    checks.append({"check": name, "passed": bool(ok), "detail": detail})


def _change_id(svc: Strata, want: dict) -> str | None:
    for r in _rows(svc.pending_changes(include_answered=True)):
        if (r.get("subject") or {}).get("tag") == want["tag"] and r.get("to_room") == want.get("to_room"):
            return r["id"]
    return None


def _scenario(project: Path, provider: str, exp: dict, verdict: str | None, checks: list) -> None:
    with tempfile.TemporaryDirectory(prefix="strata-wf-") as tmp:
        svc = Strata(project, db_path=Path(tmp) / "wf.db", provider=provider)
        try:
            svc.load_planned()
            svc.replay(until=exp["answer_at"])
            if verdict:
                cid = _change_id(svc, exp["answer_change"])
                _check(checks, f"{verdict}: the change is offered for approval", cid is not None)
                if cid is None:
                    return
                fn = svc.approve_change if verdict == "approved" else svc.reject_change
                first = fn(cid, "project_manager")
                n_loops = svc.store.conn.execute("SELECT COUNT(*) FROM loops").fetchone()[0]
                again = fn(cid, "project_manager")
                n_ans = svc.store.conn.execute("SELECT COUNT(*) FROM change_answers").fetchone()[0]
                n_loops2 = svc.store.conn.execute("SELECT COUNT(*) FROM loops").fetchone()[0]
                _check(checks, f"{verdict}: answering twice is idempotent",
                       first.status.value == "ok" and again.status.value == "ok" and n_ans == 1 and n_loops == n_loops2,
                       f"answers {n_ans}, loops {n_loops}->{n_loops2}")
                bad = svc.approve_change(cid, "superintendent")
                _check(checks, f"{verdict}: a non-manager role cannot answer", bad.status.value == "error")
            svc.replay()
            got = _findings(svc)
            block = exp[{"approved": "approve", "rejected": "reject", None: "no_answer"}[verdict]]
            for w in block.get("expect_findings", []):
                _check(checks, f"{verdict or 'no answer'}: expect {w['code']} {w.get('subject_tag')} on {w.get('capture_id')}",
                       any(_match(w, g) for g in got))
            for w in block.get("forbid_findings", []):
                hits = [g for g in got if _match(w, g)]
                _check(checks, f"{verdict or 'no answer'}: no {w['code']} {w.get('subject_tag')}", not hits,
                       "; ".join(f"{h['capture_id']}" for h in hits))
            for role in block.get("notified_roles", []):
                inbox = _rows(svc.notifications(role))
                _check(checks, f"{verdict}: {role} was told", any(n.get("change_id") for n in inbox),
                       inbox[0]["title"] if inbox else "empty inbox")
            if block.get("site_loops_closed_after"):
                loops = [x for x in _rows(svc.list_loops(status="all", as_of=block["site_loops_closed_after"]))
                         if x["change_id"] and x["kind"] == "notify"]
                _check(checks, f"{verdict}: site loops close once a capture verifies it",
                       bool(loops) and all(x["status"] == "closed" for x in loops),
                       ", ".join(f"{x['owner_role']}={x['status']}" for x in loops))
        finally:
            svc.close()


def run_workflow(project: Path, provider: str = "cache") -> dict | None:
    path = project / "truth" / "expected_workflow.json"
    if not path.is_file():
        return None
    exp = json.loads(path.read_text())
    checks: list[dict] = []
    with tempfile.TemporaryDirectory(prefix="strata-wf-") as tmp:
        svc = Strata(project, db_path=Path(tmp) / "wf.db", provider=provider)
        try:
            svc.load_planned()
            for p in exp.get("pending", []):
                svc.replay(until=p["as_of"])
                got = {(((r.get("subject") or {}).get("tag")), r["action"], r.get("to_room"))
                       for r in _rows(svc.pending_changes(as_of=p["as_of"]))}
                want = {_key(c) for c in p["changes"]}
                ok = got == want if p["mode"] == "exact" else want <= got
                _check(checks, f"pending changes at {p['as_of'][:10]} ({p['mode']})", ok,
                       f"expected {sorted(want, key=str)}, got {sorted(got, key=str)}")
            svc.replay()
            for b in exp.get("brief", []):
                env = svc.morning_brief(b["date"])
                lines = _rows(env)
                fmap = {f.id: f for f in env.findings}

                def codes(section):
                    return sorted({(fmap[x["finding_id"]].code.value,
                                    fmap[x["finding_id"]].subject.tag if fmap[x["finding_id"]].subject else None)
                                   for x in lines if x["section"] == section and x.get("finding_id") in fmap}, key=str)
                for sec, key in (("new", "new_codes"), ("deliveries", "delivery_codes")):
                    want = sorted({tuple(x) for x in b[key]}, key=str)
                    _check(checks, f"brief {b['date']}: {sec}", codes(sec) == want, f"expected {want}, got {codes(sec)}")
                ver = sorted(t for _, t in codes("verified"))
                _check(checks, f"brief {b['date']}: verified", ver == sorted(b["verified_tags"]), f"got {ver}")
                apr = [x["text"] for x in lines if x["section"] == "approvals"]
                _check(checks, f"brief {b['date']}: approvals",
                       len(apr) == len(b["approval_tags"]) and all(any(t in a for a in apr) for t in b["approval_tags"]),
                       "; ".join(apr))
                _check(checks, f"brief {b['date']}: every line cites evidence and no ids in text",
                       all(x["evidence_ids"] and "fd_" not in x["text"] and "ev_" not in x["text"] for x in lines))
        finally:
            svc.close()
    for verdict in ("approved", "rejected", None):
        _scenario(project, provider, exp, verdict, checks)
    passed = sum(c["passed"] for c in checks)
    return {"checks": checks, "passed": passed, "total": len(checks)}


def workflow_md(wf: dict) -> list[str]:
    lines = ["## Workflow (change approval, loops, inbox, brief)", "",
             f"{wf['passed']}/{wf['total']} checks passed against truth/expected_workflow.json.", "",
             "| Check | Result | Detail |", "|---|---|---|"]
    for c in wf["checks"]:
        lines.append(f"| {c['check']} | {'pass' if c['passed'] else 'FAIL'} | {c['detail'].replace('|', '/')} |")
    return lines + [""]
