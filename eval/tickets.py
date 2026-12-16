"""Story eval for the ticket engine: truth/expected_tickets.json, sections engine/deps/wrong_room/court/brief/promises.

Run: uv run python -m eval.tickets --project alpha   (wired into eval/run.py in B9)
"""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

from strata.service import Strata

SECTIONS = ("engine", "deps", "wrong_room", "court", "brief", "promises", "steps")
ROOT = Path(__file__).resolve().parents[1]


def _get(d, path: str):
    if path.endswith(".len"):
        v = _get(d, path[:-4])
        return len(v) if v is not None else None
    for k in path.split("."):
        if isinstance(d, list) and k.isdigit():
            d = d[int(k)] if int(k) < len(d) else None
        else:
            d = d.get(k) if isinstance(d, dict) else None
    return d


def _match(row: dict, m: dict) -> bool:
    return all(_get(row, k) == v for k, v in m.items())


def _check(project: Path, provider: str, c: dict) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory(prefix="strata-tk-") as tmp:
        svc = Strata(project, db_path=Path(tmp) / "tk.db", provider=provider)
        try:
            svc.load_planned()
            last = max([c["as_of"]] + [s["at"] for s in c.get("setup", []) if s.get("at")])
            svc.replay(until=last)
            for s in c.get("setup", []):
                rows = svc.list_tickets(state="all", flat=True, as_of=s.get("at")).timeline
                tk = next((r for r in rows if _match(r, s["match"])), None)
                if tk is None:
                    return False, f"setup: no ticket matching {s['match']}"
                env = svc.ticket_action(tk["id"], s["action"], s["by_role"], at=s.get("at"), note=s.get("note"),
                                        option_id=s.get("option_id"))
                if env.status.value != "ok":
                    return False, f"setup {s['action']}: {env.summary}"
            env = getattr(svc, c["call"])(**{**c.get("args", {}), "as_of": c["as_of"]})
            row = next((r for r in env.timeline if _match(r, c.get("match", {}))), None)
            if row is None:
                return False, f"no row matching {c.get('match')}"
            bad = [f"{k}={_get(row, k)!r} (want {v!r})" for k, v in c.get("expect", {}).items() if _get(row, k) != v]
            bad += [f"{k}={v!r} is forbidden" for k, v in c.get("forbid", {}).items() if _get(row, k) == v]
            return not bad, "; ".join(bad)
        finally:
            svc.close()


def run_tickets(project: str | Path, provider: str = "cache") -> dict | None:
    project = Path(project)
    if not project.is_dir():
        project = ROOT / "data" / "projects" / str(project)
    path = project / "truth" / "expected_tickets.json"
    if not path.exists():
        return None
    exp = json.loads(path.read_text())
    checks = []
    for sec in SECTIONS:
        for c in exp.get(sec, []):
            ok, detail = _check(project, provider, c)
            xfail = c.get("xfail")
            checks.append({"section": sec, "id": c["id"], "passed": ok, "xfail": xfail, "detail": detail,
                           "why": c.get("why", "")})
    return {"checks": checks, "passed": sum(x["passed"] for x in checks), "total": len(checks)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default="alpha")
    ap.add_argument("--provider", default="cache")
    a = ap.parse_args()
    r = run_tickets(a.project, a.provider)
    if r is None:
        print("no truth/expected_tickets.json")
        return
    for x in r["checks"]:
        print(f"{x['section']:<10} {x['id']:<5} {'pass' if x['passed'] else 'XFAIL' if x['xfail'] else 'FAIL'}"
              + (f"  {x['detail']}" if x["detail"] else ""))
    print(f"Ticket checks {r['passed']}/{r['total']}")


if __name__ == "__main__":
    main()
