"""Bi-temporal graph store on SQLite.

Every node and edge has
  valid_from / valid_to : when the fact was true on site (event time)
  recorded_at           : when Strata learned it (transaction time)
Invalidation sets valid_to + invalidated_by and records *when* the invalidation was
learned (`invalidated_recorded_at`), so `as_of(t)` answers "what did Strata believe
was true at t, knowing only what it had been told by t". Nothing is ever deleted.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

import networkx as nx

from strata.graph.util import from_iso, iso
from strata.schema import (
    Edge, EdgeType, Evidence, Finding, DraftAction, GraphSnapshot, Layer, Node, NodeType,
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS nodes (
  id TEXT PRIMARY KEY, type TEXT NOT NULL, layer TEXT NOT NULL, label TEXT NOT NULL,
  props TEXT NOT NULL, valid_from TEXT, valid_to TEXT, ended_recorded_at TEXT,
  recorded_at TEXT NOT NULL, evidence_ids TEXT NOT NULL, xy TEXT, seq INTEGER
);
CREATE INDEX IF NOT EXISTS nodes_type ON nodes(type);
CREATE TABLE IF NOT EXISTS edges (
  id TEXT PRIMARY KEY, type TEXT NOT NULL, src TEXT NOT NULL, dst TEXT NOT NULL,
  layer TEXT NOT NULL, confidence REAL NOT NULL, props TEXT NOT NULL,
  valid_from TEXT, valid_to TEXT, recorded_at TEXT NOT NULL,
  invalidated_by TEXT, invalidated_recorded_at TEXT, evidence_ids TEXT NOT NULL, seq INTEGER
);
CREATE INDEX IF NOT EXISTS edges_src ON edges(src);
CREATE INDEX IF NOT EXISTS edges_dst ON edges(dst);
CREATE INDEX IF NOT EXISTS edges_type ON edges(type);
CREATE TABLE IF NOT EXISTS evidence (id TEXT PRIMARY KEY, json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS findings (
  id TEXT PRIMARY KEY, code TEXT NOT NULL, json TEXT NOT NULL, state TEXT NOT NULL,
  detected_at TEXT NOT NULL, updated_at TEXT NOT NULL, superseded_by TEXT, resolution TEXT
);
CREATE TABLE IF NOT EXISTS finding_captures (
  finding_id TEXT NOT NULL, capture_id TEXT NOT NULL, PRIMARY KEY (finding_id, capture_id)
);
CREATE TABLE IF NOT EXISTS actions (id TEXT PRIMARY KEY, finding_id TEXT NOT NULL, json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS links (
  capture_id TEXT NOT NULL, obs_id TEXT NOT NULL, mention TEXT NOT NULL, outcome TEXT NOT NULL,
  entity_id TEXT, score REAL, candidates TEXT NOT NULL, PRIMARY KEY (obs_id, mention)
);
CREATE TABLE IF NOT EXISTS changes (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, sim_time TEXT NOT NULL, kind TEXT NOT NULL,
  ref_id TEXT NOT NULL, payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS change_answers (
  change_id TEXT PRIMARY KEY, decision_id TEXT NOT NULL, subject TEXT NOT NULL, verdict TEXT NOT NULL,
  by_role TEXT NOT NULL, note TEXT, at TEXT NOT NULL, recorded_wall TEXT NOT NULL, payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS loops (
  id TEXT PRIMARY KEY, action_id TEXT NOT NULL, finding_id TEXT, change_id TEXT, owner_role TEXT NOT NULL,
  opened_at TEXT NOT NULL, json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS loop_events (
  id TEXT PRIMARY KEY, loop_id TEXT NOT NULL, status TEXT NOT NULL, by_role TEXT, note TEXT, at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS loop_events_loop ON loop_events(loop_id);
CREATE TABLE IF NOT EXISTS notifications (
  id TEXT PRIMARY KEY, role TEXT NOT NULL, created_at TEXT NOT NULL, json TEXT NOT NULL, read_at TEXT
);
CREATE INDEX IF NOT EXISTS notifications_role ON notifications(role);
CREATE TABLE IF NOT EXISTS step_proofs (
  id TEXT PRIMARY KEY, step_id TEXT NOT NULL, ticket_id TEXT, by_role TEXT, at TEXT NOT NULL, json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS promise_confirms (
  id TEXT PRIMARY KEY, promise_id TEXT NOT NULL, by_role TEXT, at TEXT NOT NULL, json TEXT NOT NULL
);
"""

_VISIBLE = (
    "recorded_at <= :t AND (valid_from IS NULL OR valid_from <= :t) "
    "AND NOT (valid_to IS NOT NULL AND valid_to <= :t AND COALESCE({ended}, recorded_at) <= :t)"
)
NODE_VISIBLE = _VISIBLE.format(ended="ended_recorded_at")
EDGE_VISIBLE = _VISIBLE.format(ended="invalidated_recorded_at")


def _j(v: Any) -> str:
    return json.dumps(v, sort_keys=True, default=str)


class GraphStore:
    def __init__(self, db_path: str | Path = ":memory:"):
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL" if self.db_path != ":memory:" else "PRAGMA journal_mode=MEMORY")
        self.conn.executescript(_SCHEMA)
        self.conn.commit()
        self._batch = 0

    # ------------------------------------------------------------ tx
    def __enter__(self):
        with self._lock:
            self._batch += 1
        return self

    def __exit__(self, exc_type, exc, tb):
        with self._lock:
            self._batch -= 1
            if self._batch == 0:
                if exc_type:
                    self.conn.rollback()
                else:
                    self.conn.commit()

    def _commit(self):
        if self._batch == 0:
            self.conn.commit()

    def close(self):
        self.conn.close()

    # ------------------------------------------------------------ meta
    def get_meta(self, key: str, default: str | None = None) -> str | None:
        r = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return r["value"] if r else default

    def set_meta(self, key: str, value: str) -> None:
        with self._lock:
            self.conn.execute("INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)", (key, value))
            self._commit()

    # ------------------------------------------------------------ change approvals (workflow)
    def change_answers(self, as_of: datetime | None = None) -> dict[str, dict]:
        """change_id -> answer row (verdict approved|rejected, by_role, at), valid at or before as_of."""
        q, args = "SELECT * FROM change_answers", []
        if as_of is not None:
            q += " WHERE at <= ?"
            args.append(iso(as_of))
        return {r["change_id"]: {**dict(r), "payload": json.loads(r["payload"])} for r in self.conn.execute(q, args)}

    # ------------------------------------------------------------ change log
    def log_change(self, sim_time: datetime, kind: str, ref_id: str, payload: dict | None = None) -> int:
        with self._lock:
            cur = self.conn.execute(
                "INSERT INTO changes(sim_time,kind,ref_id,payload) VALUES(?,?,?,?)",
                (iso(sim_time), kind, ref_id, _j(payload or {})),
            )
            self._commit()
            return int(cur.lastrowid)

    def changes(self, after_seq: int = 0, limit: int | None = None) -> list[dict]:
        q = "SELECT * FROM changes WHERE seq > ? ORDER BY seq"
        args: list[Any] = [after_seq]
        if limit:
            q += " LIMIT ?"
            args.append(limit)
        return [
            {"seq": r["seq"], "sim_time": r["sim_time"], "kind": r["kind"], "ref_id": r["ref_id"],
             **json.loads(r["payload"])}
            for r in self.conn.execute(q, args)
        ]

    def last_seq(self) -> int:
        r = self.conn.execute("SELECT MAX(seq) AS m FROM changes").fetchone()
        return int(r["m"] or 0)

    # ------------------------------------------------------------ evidence
    def add_evidence(self, ev: Evidence) -> str:
        with self._lock:
            self.conn.execute("INSERT OR IGNORE INTO evidence(id,json) VALUES(?,?)", (ev.id, ev.model_dump_json()))
            self._commit()
        return ev.id

    def get_evidence(self, ev_id: str) -> Evidence | None:
        r = self.conn.execute("SELECT json FROM evidence WHERE id=?", (ev_id,)).fetchone()
        return Evidence.model_validate_json(r["json"]) if r else None

    def evidence_many(self, ids: Iterable[str]) -> list[Evidence]:
        out, seen = [], set()
        for i in ids:
            if i in seen:
                continue
            seen.add(i)
            ev = self.get_evidence(i)
            if ev:
                out.append(ev)
        return out

    def all_evidence(self) -> list[Evidence]:
        return [Evidence.model_validate_json(r["json"]) for r in self.conn.execute("SELECT json FROM evidence")]

    # ------------------------------------------------------------ nodes
    @staticmethod
    def _row_node(r: sqlite3.Row) -> Node:
        return Node(
            id=r["id"], type=NodeType(r["type"]), layer=Layer(r["layer"]), label=r["label"],
            props=json.loads(r["props"]), valid_from=from_iso(r["valid_from"]), valid_to=from_iso(r["valid_to"]),
            recorded_at=from_iso(r["recorded_at"]), evidence_ids=json.loads(r["evidence_ids"]),
            xy=json.loads(r["xy"]) if r["xy"] else None,
        )

    def add_node(self, node: Node, sim_time: datetime | None = None) -> bool:
        """Insert if new. Returns True if inserted (idempotent: same id = no-op)."""
        with self._lock:
            if self.conn.execute("SELECT 1 FROM nodes WHERE id=?", (node.id,)).fetchone():
                return False
            seq = self.log_change(sim_time or node.recorded_at, "node_added", node.id,
                                  {"type": node.type.value, "layer": node.layer.value, "label": node.label})
            self.conn.execute(
                "INSERT INTO nodes VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (node.id, node.type.value, node.layer.value, node.label, _j(node.props), iso(node.valid_from),
                 iso(node.valid_to), None, iso(node.recorded_at), _j(node.evidence_ids),
                 _j(node.xy) if node.xy else None, seq),
            )
            self._commit()
            return True

    def update_node_props(self, node_id: str, props: dict) -> None:
        """Merge non-temporal annotation props (e.g. observed serials). Never used for facts with time."""
        with self._lock:
            n = self.get_node(node_id)
            if not n:
                return
            merged = {**n.props, **props}
            self.conn.execute("UPDATE nodes SET props=? WHERE id=?", (_j(merged), node_id))
            self._commit()

    def add_node_evidence(self, node_id: str, ev_ids: list[str]) -> None:
        with self._lock:
            n = self.get_node(node_id)
            if not n:
                return
            ids = list(dict.fromkeys(n.evidence_ids + ev_ids))
            self.conn.execute("UPDATE nodes SET evidence_ids=? WHERE id=?", (_j(ids), node_id))
            self._commit()

    def get_node(self, node_id: str) -> Node | None:
        r = self.conn.execute("SELECT * FROM nodes WHERE id=?", (node_id,)).fetchone()
        return self._row_node(r) if r else None

    def has_node(self, node_id: str) -> bool:
        return self.conn.execute("SELECT 1 FROM nodes WHERE id=?", (node_id,)).fetchone() is not None

    def nodes(self, as_of: datetime | None = None, type: NodeType | None = None,
              layer: Layer | None = None) -> list[Node]:
        q, args = "SELECT * FROM nodes WHERE 1=1", {}
        if as_of is not None:
            q += " AND " + NODE_VISIBLE
            args["t"] = iso(as_of)
        if type is not None:
            q += " AND type=:type"
            args["type"] = type.value
        if layer is not None:
            q += " AND layer=:layer"
            args["layer"] = layer.value
        q += " ORDER BY seq"
        return [self._row_node(r) for r in self.conn.execute(q, args)]

    # ------------------------------------------------------------ edges
    @staticmethod
    def _row_edge(r: sqlite3.Row) -> Edge:
        props = json.loads(r["props"])
        if r["invalidated_recorded_at"]:
            props = {**props, "invalidated_recorded_at": r["invalidated_recorded_at"]}
        return Edge(
            id=r["id"], type=EdgeType(r["type"]), src=r["src"], dst=r["dst"], layer=Layer(r["layer"]),
            confidence=r["confidence"], props=props, valid_from=from_iso(r["valid_from"]),
            valid_to=from_iso(r["valid_to"]), recorded_at=from_iso(r["recorded_at"]),
            invalidated_by=r["invalidated_by"], evidence_ids=json.loads(r["evidence_ids"]),
        )

    def add_edge(self, edge: Edge, sim_time: datetime | None = None) -> bool:
        with self._lock:
            if self.conn.execute("SELECT 1 FROM edges WHERE id=?", (edge.id,)).fetchone():
                return False
            for end in (edge.src,):
                if not self.has_node(end):
                    raise KeyError(f"edge {edge.id}: unknown src node {end}")
            if edge.type != EdgeType.supersedes and not self.has_node(edge.dst):
                raise KeyError(f"edge {edge.id}: unknown dst node {edge.dst}")
            seq = self.log_change(sim_time or edge.recorded_at, "edge_added", edge.id,
                                  {"type": edge.type.value, "src": edge.src, "dst": edge.dst, "layer": edge.layer.value})
            self.conn.execute(
                "INSERT INTO edges VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (edge.id, edge.type.value, edge.src, edge.dst, edge.layer.value, edge.confidence, _j(edge.props),
                 iso(edge.valid_from), iso(edge.valid_to), iso(edge.recorded_at), edge.invalidated_by, None,
                 _j(edge.evidence_ids), seq),
            )
            self._commit()
            return True

    def invalidate_edge(self, edge_id: str, valid_to: datetime, invalidated_by: str, recorded_at: datetime) -> bool:
        """End an edge's validity. Never deletes. Idempotent: an already-invalidated edge is left alone."""
        with self._lock:
            r = self.conn.execute("SELECT valid_to, invalidated_by FROM edges WHERE id=?", (edge_id,)).fetchone()
            if r is None:
                raise KeyError(edge_id)
            if r["invalidated_by"] is not None:
                return False
            self.conn.execute(
                "UPDATE edges SET valid_to=?, invalidated_by=?, invalidated_recorded_at=? WHERE id=?",
                (iso(valid_to), invalidated_by, iso(recorded_at), edge_id),
            )
            self.log_change(recorded_at, "edge_invalidated", edge_id, {"by": invalidated_by, "valid_to": iso(valid_to)})
            self._commit()
            return True

    def get_edge(self, edge_id: str) -> Edge | None:
        r = self.conn.execute("SELECT * FROM edges WHERE id=?", (edge_id,)).fetchone()
        return self._row_edge(r) if r else None

    def edges(self, as_of: datetime | None = None, type: EdgeType | None = None, src: str | None = None,
              dst: str | None = None, layer: Layer | None = None) -> list[Edge]:
        q, args = "SELECT * FROM edges WHERE 1=1", {}
        if as_of is not None:
            q += " AND " + EDGE_VISIBLE
            args["t"] = iso(as_of)
        for col, val in (("type", type.value if type else None), ("src", src), ("dst", dst),
                         ("layer", layer.value if layer else None)):
            if val is not None:
                q += f" AND {col}=:{col}"
                args[col] = val
        q += " ORDER BY seq"
        return [self._row_edge(r) for r in self.conn.execute(q, args)]

    # ------------------------------------------------------------ findings
    def upsert_finding(self, f: Finding, capture_ids: Iterable[str], sim_time: datetime) -> str:
        """Returns 'added' | 'updated' | 'unchanged'. Keeps detected_at and resolved state of the first sighting."""
        with self._lock:
            r = self.conn.execute("SELECT json, state, detected_at FROM findings WHERE id=?", (f.id,)).fetchone()
            for c in capture_ids:
                self.conn.execute("INSERT OR IGNORE INTO finding_captures VALUES(?,?)", (f.id, c))
            if r is None:
                self.conn.execute(
                    "INSERT INTO findings VALUES(?,?,?,?,?,?,?,?)",
                    (f.id, f.code.value, f.model_dump_json(), "resolved" if f.resolved else "active",
                     iso(f.detected_at), iso(sim_time), None, None),
                )
                self.log_change(sim_time, "finding_added", f.id, {"code": f.code.value, "title": f.title})
                self._commit()
                return "added"
            old = Finding.model_validate_json(r["json"])
            f = f.model_copy(update={"detected_at": old.detected_at, "resolved": old.resolved})
            if _j(old.model_dump(mode="json")) == _j(f.model_dump(mode="json")) and r["state"] != "superseded":
                self._commit()
                return "unchanged"
            state = "resolved" if old.resolved else "active"
            self.conn.execute("UPDATE findings SET json=?, state=?, updated_at=?, superseded_by=NULL WHERE id=?",
                              (f.model_dump_json(), state, iso(sim_time), f.id))
            self.log_change(sim_time, "finding_updated", f.id, {"code": f.code.value, "title": f.title})
            self._commit()
            return "updated"

    def supersede_finding(self, finding_id: str, by: str, sim_time: datetime) -> bool:
        with self._lock:
            r = self.conn.execute("SELECT state FROM findings WHERE id=?", (finding_id,)).fetchone()
            if not r or r["state"] != "active":
                return False
            self.conn.execute("UPDATE findings SET state='superseded', superseded_by=?, updated_at=? WHERE id=?",
                              (by, iso(sim_time), finding_id))
            self.log_change(sim_time, "finding_superseded", finding_id, {"by": by})
            self._commit()
            return True

    def resolve_finding(self, finding_id: str, resolution: str, by_role: str, sim_time: datetime) -> Finding | None:
        with self._lock:
            r = self.conn.execute("SELECT json, state, resolution FROM findings WHERE id=?", (finding_id,)).fetchone()
            if not r:
                return None
            f = Finding.model_validate_json(r["json"])
            if r["state"] == "resolved":
                return f
            f = f.model_copy(update={"resolved": True})
            res = _j({"resolution": resolution, "by_role": by_role, "at": iso(sim_time)})
            self.conn.execute("UPDATE findings SET json=?, state='resolved', resolution=?, updated_at=? WHERE id=?",
                              (f.model_dump_json(), res, iso(sim_time), finding_id))
            self.log_change(sim_time, "finding_resolved", finding_id, {"resolution": resolution, "by_role": by_role})
            self._commit()
            return f

    def get_finding(self, finding_id: str) -> Finding | None:
        r = self.conn.execute("SELECT json FROM findings WHERE id=?", (finding_id,)).fetchone()
        return Finding.model_validate_json(r["json"]) if r else None

    def finding_meta(self, finding_id: str) -> dict | None:
        r = self.conn.execute("SELECT state, superseded_by, resolution, updated_at FROM findings WHERE id=?",
                              (finding_id,)).fetchone()
        if not r:
            return None
        return {"state": r["state"], "superseded_by": r["superseded_by"],
                "resolution": json.loads(r["resolution"]) if r["resolution"] else None,
                "updated_at": r["updated_at"], "capture_ids": self.finding_captures(finding_id)}

    def finding_captures(self, finding_id: str) -> list[str]:
        return [r["capture_id"] for r in self.conn.execute(
            "SELECT capture_id FROM finding_captures WHERE finding_id=? ORDER BY capture_id", (finding_id,))]

    def findings(self, states: Iterable[str] | None = ("active", "resolved"), as_of: datetime | None = None,
                 code: str | None = None) -> list[Finding]:
        q, args = "SELECT json FROM findings WHERE 1=1", []
        if states is not None:
            st = list(states)
            q += f" AND state IN ({','.join('?' * len(st))})"
            args += st
        if as_of is not None:
            q += " AND detected_at <= ?"
            args.append(iso(as_of))
        if code:
            q += " AND code=?"
            args.append(code)
        q += " ORDER BY detected_at, id"
        return [Finding.model_validate_json(r["json"]) for r in self.conn.execute(q, args)]

    def findings_with_state(self) -> list[tuple[Finding, str]]:
        return [(Finding.model_validate_json(r["json"]), r["state"])
                for r in self.conn.execute("SELECT json, state FROM findings ORDER BY detected_at, id")]

    # ------------------------------------------------------------ actions
    def upsert_action(self, a: DraftAction, finding_id: str) -> None:
        with self._lock:
            self.conn.execute("INSERT OR REPLACE INTO actions VALUES(?,?,?)", (a.id, finding_id, a.model_dump_json()))
            self._commit()

    def actions_for(self, ids: Iterable[str]) -> list[DraftAction]:
        out = []
        for i in dict.fromkeys(ids):
            r = self.conn.execute("SELECT json FROM actions WHERE id=?", (i,)).fetchone()
            if r:
                out.append(DraftAction.model_validate_json(r["json"]))
        return out

    # ------------------------------------------------------------ resolution links (for eval / explain)
    def record_link(self, capture_id: str, obs_id: str, mention: str, outcome: str, entity_id: str | None,
                    score: float | None, candidates: list[dict]) -> None:
        with self._lock:
            self.conn.execute("INSERT OR REPLACE INTO links VALUES(?,?,?,?,?,?,?)",
                              (capture_id, obs_id, mention, outcome, entity_id, score, _j(candidates)))
            self._commit()

    def links(self, capture_id: str | None = None) -> list[dict]:
        q, args = "SELECT * FROM links", []
        if capture_id:
            q += " WHERE capture_id=?"
            args.append(capture_id)
        return [dict(r) | {"candidates": json.loads(r["candidates"])} for r in self.conn.execute(q, args)]

    # ------------------------------------------------------------ views
    def snapshot(self, as_of: datetime, room_id: str | None = None, layer: Layer | None = None) -> GraphSnapshot:
        nodes = self.nodes(as_of=as_of)
        edges = self.edges(as_of=as_of)
        if layer is not None:
            # keep the structural skeleton (project/levels/rooms) so the layer has somewhere to sit
            skeleton = {NodeType.project, NodeType.level, NodeType.room}
            nodes = [n for n in nodes if n.layer == layer or n.type in skeleton]
            edges = [e for e in edges if e.layer == layer or e.type == EdgeType.located_in]
        if room_id is not None:
            keep = self.room_members(room_id, nodes, edges)
            nodes = [n for n in nodes if n.id in keep]
            edges = [e for e in edges if e.src in keep and (e.dst in keep or e.type == EdgeType.supersedes)]
        ids = {n.id for n in nodes}
        edges = [e for e in edges if e.src in ids and (e.dst in ids or e.type == EdgeType.supersedes)]
        return GraphSnapshot(as_of=as_of, nodes=nodes, edges=edges)

    @staticmethod
    def room_members(room_id: str, nodes: list[Node], edges: list[Edge]) -> set[str]:
        """Room node + everything placed in it (specified, observed, stored, decided) + one hop around those."""
        rid = room_id if room_id.startswith("room:") else f"room:{room_id}"
        direct = {rid}
        placing = {EdgeType.specified_at, EdgeType.observed_at, EdgeType.stored_at, EdgeType.decided}
        for e in edges:
            if e.dst == rid and e.type in placing:
                direct.add(e.src)
            if e.dst == rid and e.type == EdgeType.located_in:
                direct.add(e.src)  # e.g. schedule activity located in the room
        hop = set(direct)
        for e in edges:
            if e.src in direct and e.type in (EdgeType.depicts, EdgeType.part_of, EdgeType.decided,
                                               EdgeType.ordered_on, EdgeType.approved_by, EdgeType.scheduled_in):
                hop.add(e.dst)
            if e.dst in direct and e.type in (EdgeType.depicts, EdgeType.decided):
                hop.add(e.src)
        return hop

    def neighborhood(self, node_ids: Iterable[str], depth: int = 1, as_of: datetime | None = None) -> GraphSnapshot:
        edges = self.edges(as_of=as_of)
        frontier = {n for n in node_ids if self.has_node(n)}
        seen = set(frontier)
        kept: dict[str, Edge] = {}
        for _ in range(depth):
            nxt = set()
            for e in edges:
                if e.src in frontier or e.dst in frontier:
                    kept[e.id] = e
                    for x in (e.src, e.dst):
                        if x not in seen and self.has_node(x):
                            nxt.add(x)
            seen |= nxt
            frontier = nxt
        nodes = [n for n in (self.get_node(i) for i in seen) if n]
        ids = {n.id for n in nodes}
        es = [e for e in kept.values() if e.src in ids and (e.dst in ids or e.type == EdgeType.supersedes)]
        from datetime import timezone
        return GraphSnapshot(as_of=as_of or datetime.now(timezone.utc), nodes=nodes, edges=es)

    def to_networkx(self, as_of: datetime | None = None) -> nx.MultiDiGraph:
        g = nx.MultiDiGraph()
        for n in self.nodes(as_of=as_of):
            g.add_node(n.id, type=n.type.value, layer=n.layer.value, label=n.label, **{"props": n.props})
        for e in self.edges(as_of=as_of):
            if e.type == EdgeType.supersedes or not g.has_node(e.dst):
                g.add_node(e.dst, type="EdgeRef", layer=e.layer.value, label=e.dst)
            g.add_edge(e.src, e.dst, key=e.id, type=e.type.value, layer=e.layer.value, confidence=e.confidence)
        return g

    def timeline(self) -> list[dict]:
        """Every graph change with sim time, in recording order (for the UI time slider)."""
        return self.changes(0)
