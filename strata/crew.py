"""Crew: points and a task tracker per role, derived only from ticket events (internal/plans/11_four_tabs.md §2).

Rules (shown to people under Details; keep RULES and score_tickets in step):
  +10 done on time, +5 done late, +3 acked within the window, +5 proof accepted first time,
  -5 per reopen, -3 missed ack. A role with fewer than MIN_TASKS assigned tasks is not ranked.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from statistics import median

from strata.schema import TICKET_OPEN, Envelope, Status, Ticket

POINTS = {"done_on_time": 10, "done_late": 5, "acked_in_window": 3, "first_pass": 5, "reopened": -5,
          "missed_ack": -3}
RULES = ["+10 done on time", "+5 done late", "+3 acknowledged within the window", "+5 proof accepted first time",
         "−5 reopened", "−3 missed the acknowledge window"]
MIN_TASKS = 3
ACK_EVENTS = ("acknowledged", "started", "submitted")
DONE_STATES = ("verified", "closed")


def _ref(tk: Ticket, status: str, at: datetime | None) -> dict:
    return {"ticket_id": tk.id, "title": tk.title, "status": status, "at": at.isoformat() if at else None}


def _week(at: datetime) -> str:
    d = at.date() - timedelta(days=at.weekday())
    return d.isoformat()


def score_tickets(tickets: list[Ticket], t: datetime, since: datetime | None = None) -> list[dict]:
    """One row per doer role. Pure: the same tickets (events) and t always give the same rows."""
    rows: dict[str, dict] = {}
    for tk in sorted(tickets, key=lambda x: x.id):
        evs = [e for e in tk.events if e.at <= t]
        asg = next((e for e in evs if e.status == "assigned"), None)
        if asg is None or (since is not None and asg.at < since):
            continue
        r = rows.setdefault(tk.doer.role, {
            "role": tk.doer.role, "assigned": 0, "done_on_time": 0, "done_late": 0, "late": 0, "acked_in_window": 0,
            "missed_ack": 0, "first_pass": 0, "reopened": 0, "open_now": 0, "ack_hours": [], "points": 0,
            "weeks": {}, "events": {k: [] for k in ("assigned", "done_on_time", "done_late", "late", "acked_in_window",
                                                     "missed_ack", "first_pass", "reopened", "open_now")}})

        def add(key: str, ref: dict, at: datetime | None) -> None:
            r[key] += 1
            r["events"][key].append(ref)
            if key in POINTS:
                r["points"] += POINTS[key]
                wk = _week(at or t)
                r["weeks"][wk] = r["weeks"].get(wk, 0) + POINTS[key]

        add("assigned", _ref(tk, "assigned", asg.at), asg.at)
        ack = next((e for e in evs if e.status in ACK_EVENTS and e.at >= asg.at), None)
        if ack is not None:
            r["ack_hours"].append((ack.at - asg.at).total_seconds() / 3600)
            if tk.ack_by is None or ack.at <= tk.ack_by:
                add("acked_in_window", _ref(tk, ack.status, ack.at), ack.at)
            else:
                add("missed_ack", _ref(tk, ack.status, ack.at), ack.at)
        elif tk.ack_by is not None and t > tk.ack_by:
            add("missed_ack", _ref(tk, "not acknowledged", tk.ack_by), tk.ack_by)
        for e in evs:
            if e.status == "reopened":
                add("reopened", _ref(tk, "reopened", e.at), e.at)
        done = next((e for e in reversed(evs) if e.status in ("verified", "authorized")), None)
        if tk.state in DONE_STATES and done is not None:
            if tk.need_by is None or done.at <= tk.need_by:
                add("done_on_time", _ref(tk, done.status, done.at), done.at)
            else:
                add("done_late", _ref(tk, done.status, done.at), done.at)
                r["late"] += 1
                r["events"]["late"].append(_ref(tk, "done late", done.at))
            if not any(e.status in ("proof_rejected", "reopened") for e in evs):
                add("first_pass", _ref(tk, done.status, done.at), done.at)
        if tk.state in TICKET_OPEN:
            r["open_now"] += 1
            r["events"]["open_now"].append(_ref(tk, tk.state, tk.updated_at))
            if tk.need_by is not None and t > tk.need_by:
                r["late"] += 1
                r["events"]["late"].append(_ref(tk, "overdue", tk.need_by))
    out = []
    for r in rows.values():
        hs = r.pop("ack_hours")
        r["median_ack_h"] = round(median(hs), 1) if hs else None
        r["enough"] = r["assigned"] >= MIN_TASKS
        r["note"] = None if r["enough"] else "not enough work yet"
        r["weeks"] = [{"week": k, "points": v} for k, v in sorted(r["weeks"].items())]
        out.append(r)
    ranked = sorted((r for r in out if r["enough"]), key=lambda r: (-r["points"], r["role"]))
    for i, r in enumerate(ranked):
        r["rank"] = i + 1
    for r in out:
        r.setdefault("rank", None)
    out.sort(key=lambda r: (r["rank"] is None, r["rank"] or 0, -r["assigned"], r["role"]))
    return out


class CrewMixin:
    def crew_scores(self, period: str | None = None, as_of: datetime | str | None = None) -> Envelope:
        t0 = self._start()
        t = self._t(as_of) or self.now
        p = (period or "all").strip().lower()
        if p == "all":
            since = None
        elif p == "week":
            since = t - timedelta(days=7)
        else:
            try:
                since = self._t(p)
            except ValueError:
                return self._error("crew_scores", t0, f"period must be 'all', 'week' or an ISO date, got '{period}'.")
        with self._lock:
            tks = self._tickets(t, write=False)
        rows = score_tickets(tks, t, since)
        ranked = [r for r in rows if r["enough"]]
        if not rows:
            summary = "No ticket work yet: not enough work to score anyone."
        else:
            top = ", ".join(f"{r['role'].replace('_', ' ')} {r['points']}" for r in ranked[:3])
            thin = len(rows) - len(ranked)
            summary = (f"Points for {len(ranked)} role(s)" + (f": {top}" if top else "")
                       + (f". {thin} role(s) have fewer than {MIN_TASKS} tasks (not enough work yet)" if thin else "")
                       + ". Points come only from ticket events.")
        return self._env("crew_scores", t0, summary=summary, as_of=t,
                         timeline=[{"kind": "crew", **r} for r in rows] + [{"kind": "rules", "rules": RULES,
                                                                            "min_tasks": MIN_TASKS}],
                         status=Status.ok, needs_human=False, confidence=1.0)
