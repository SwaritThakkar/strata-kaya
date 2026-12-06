"""Run every diff rule as of t, persist findings idempotently, supersede ones that no longer hold."""

from __future__ import annotations

from datetime import datetime

from strata.diff.context import DiffContext, Emitted
from strata.diff.rules import RULES
from strata.graph.store import GraphStore
from strata.schema import Finding


def evaluate(store: GraphStore, t: datetime, tz: str = "UTC") -> list[Emitted]:
    """Pure: findings implied by the graph as of t (nothing written)."""
    ctx = DiffContext(store, t, tz)
    out: list[Emitted] = []
    seen = set()
    for code, rule in RULES.items():
        for em in rule(ctx):
            if em.finding.id in seen:
                continue
            seen.add(em.finding.id)
            out.append(em)
    return out


def run(store: GraphStore, t: datetime, tz: str = "UTC") -> dict[str, list[Finding]]:
    """Evaluate and persist. Returns {'added': [...], 'updated': [...], 'superseded': [ids...]}."""
    emitted = evaluate(store, t, tz)
    res: dict[str, list] = {"added": [], "updated": [], "superseded": []}
    current = set()
    with store:
        for em in emitted:
            current.add(em.finding.id)
            for a in em.actions:
                store.upsert_action(a, em.finding.id)
            status = store.upsert_finding(em.finding, em.capture_ids, t)
            if status in ("added", "updated"):
                res[status].append(store.get_finding(em.finding.id))
        for f, state in store.findings_with_state():
            if state == "active" and f.id not in current:
                if store.supersede_finding(f.id, by="graph state as of " + t.isoformat(), sim_time=t):
                    res["superseded"].append(f.id)
    return res
