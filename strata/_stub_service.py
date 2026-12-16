"""A stand-in for ``strata.service.Strata`` so the MCP server, REST API, CLI and UI can be built
and tested before the engine is ready. Select it with ``STRATA_STUB=1``.

It returns schema-valid Envelopes with obviously synthetic content. It does no extraction: it
reads only ids that already exist in the project's planned CSVs (or invents clearly-labelled
``STUB-*`` ids when there are none) and cites a small generated audio and text file so that
evidence serving, Range requests and the UI's media scrubbing can be exercised.
"""

from __future__ import annotations

import csv
import hashlib
import json
import struct
import tempfile
import wave
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from strata.schema import (
    CaptureKind,
    Claim,
    DraftAction,
    Edge,
    EdgeType,
    EntityRef,
    Envelope,
    Evidence,
    Finding,
    FindingCode,
    GraphDelta,
    GraphSnapshot,
    Layer,
    Locator,
    ModelUsage,
    Node,
    NodeType,
    Severity,
    Status,
    Telemetry,
)


def _h(*parts: Any) -> str:
    return hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:12]


def _sha_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _read_csv(p: Path) -> list[dict[str, str]]:
    if not p.is_file():
        return []
    with p.open(newline="") as f:
        return list(csv.DictReader(f))


_CYCLE = [
    FindingCode.decision_not_in_system,
    FindingCode.wrong_location,
    FindingCode.short_shipment,
    FindingCode.unmatched_item,
    FindingCode.verified_match,
]


class StubStrata:
    """Same signatures as CONTRACT §5. In-memory only."""

    def __init__(self, project_dir: str | Path, db_path: str | Path | None = None, provider: str = "auto"):
        self.project_dir = Path(project_dir).resolve()
        meta_p = self.project_dir / "project.json"
        self.meta = json.loads(meta_p.read_text()) if meta_p.is_file() else {}
        self.project_id = self.meta.get("id") or self.project_dir.name
        self.nodes: dict[str, Node] = {}
        self.edges: dict[str, Edge] = {}
        self.findings: dict[str, Finding] = {}
        self.actions: dict[str, DraftAction] = {}
        self.evidence: dict[str, Evidence] = {}
        self.evidence_paths: dict[str, Path] = {}
        self.changes: list[str] = []  # finding ids in detection order
        self.ingested: set[str] = set()
        self.timeline_rows: list[dict[str, Any]] = []
        start = self.meta.get("sim_start")
        self.now = datetime.fromisoformat(start) if start else datetime(2026, 11, 2, 7, 0, tzinfo=UTC)
        if self.now.tzinfo is None:
            self.now = self.now.replace(tzinfo=UTC)
        self._make_media()
        rooms = _read_csv(self.project_dir / "planned" / "rooms.csv")
        equip = _read_csv(self.project_dir / "planned" / "equipment.csv")
        self.room_ids = [r["room_id"] for r in rooms if r.get("room_id")] or ["STUB-ROOM-A", "STUB-ROOM-B"]
        if len(self.room_ids) < 2:
            self.room_ids.append("STUB-ROOM-B")
        self.tags = [e["tag"] for e in equip if e.get("tag")] or ["STUB-EQ-1"]

    # ------------------------------------------------------------ helpers

    def _make_media(self) -> None:
        d = Path(tempfile.gettempdir()) / "strata_stub" / self.project_id
        d.mkdir(parents=True, exist_ok=True)
        wav = d / "stub_voice_note.wav"
        if not wav.exists():
            with wave.open(str(wav), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(8000)
                w.writeframes(b"".join(struct.pack("<h", 0) for _ in range(8000 * 4)))
        txt = d / "stub_extraction.txt"
        if not txt.exists():
            txt.write_text("STUB extraction: placeholder text produced by strata._stub_service.\n")
        self.wav, self.txt = wav, txt

    def _ev(self, path: Path, kind: str, locator: Locator, excerpt: str) -> Evidence:
        eid = "ev_" + _h(path, locator.model_dump_json(), excerpt)
        ev = Evidence(
            id=eid,
            source=str(path),
            source_kind=kind,  # type: ignore[arg-type]
            sha256=_sha_file(path),
            locator=locator,
            excerpt=excerpt,
            extracted_by="stub",
        )
        self.evidence[eid] = ev
        self.evidence_paths[eid] = path
        return ev

    def _room(self, i: int) -> EntityRef:
        rid = self.room_ids[i % len(self.room_ids)]
        return EntityRef(id=f"room:{rid}", type=NodeType.room, label=rid)

    def _eq(self, i: int) -> EntityRef:
        tag = self.tags[i % len(self.tags)]
        return EntityRef(id=f"eq:{tag}", type=NodeType.equipment, label=tag, tag=tag)

    def _env(self, tool: str, summary: str, findings: list[Finding] | None = None, **kw: Any) -> Envelope:
        findings = findings or []
        ev_ids: set[str] = set()
        for f in findings:
            for c in (f.expected, f.observed, f.decision):
                if c:
                    ev_ids.update(c.evidence_ids)
        evidence = [self.evidence[i] for i in sorted(ev_ids) if i in self.evidence] + kw.pop("extra_evidence", [])
        driving = [f for f in findings if not f.resolved]
        conf = min((f.confidence for f in driving), default=1.0)
        nh = [f for f in driving if f.needs_human]
        status = kw.pop("status", None) or (Status.needs_human if nh else Status.ok)
        actions = [self.actions[a] for f in findings for a in f.action_ids if a in self.actions]
        prov = hashlib.sha256(
            "\n".join(sorted(e.sha256 for e in evidence) + sorted(f.id for f in findings)).encode()
        ).hexdigest()
        return Envelope(
            tool=tool,
            request_id="req_" + _h(tool, datetime.now(UTC).isoformat()),
            project_id=self.project_id,
            as_of=kw.pop("as_of", None) or self.now,
            status=status,
            summary=summary,
            confidence=conf,
            needs_human=bool(nh),
            human_question=nh[0].human_question if nh else None,
            findings=findings,
            actions=actions,
            evidence=evidence,
            telemetry=Telemetry(latency_ms=1, models=[ModelUsage(model="stub", calls=0)]),
            provenance_hash=prov,
            **kw,
        )

    def _finding(self, n: int, capture_id: str, at: datetime) -> tuple[Finding, list[Node], list[Edge]]:
        code = _CYCLE[n % len(_CYCLE)]
        eq, planned_room, seen_room = self._eq(n), self._room(n), self._room(n + 1)
        e_row = self._ev(self.txt, "text", Locator(row=n + 1), f"STUB planned row for {eq.label}")
        e_img = self._ev(self.txt, "text", Locator(bbox=[0.1, 0.2, 0.4, 0.5]), f"STUB observed {eq.label}")
        e_aud = self._ev(self.wav, "audio", Locator(t_start=1.0, t_end=3.0), f"STUB: '{eq.label} goes to {seen_room.label} instead'")
        fid = "fd_" + _h(code.value, eq.id, capture_id)
        obs_id = f"obs:{capture_id}#1"
        needs = code in (FindingCode.unmatched_item, FindingCode.decision_not_in_system)
        actions: list[str] = []
        if code == FindingCode.decision_not_in_system:
            a = DraftAction(
                id="act_" + _h(fid, "rfi"),
                kind="rfi",
                title=f"STUB RFI: confirm relocation of {eq.label}",
                to_role="project_engineer",
                body=f"STUB draft. A spoken decision moved {eq.label} to {seen_room.label}; records still show {planned_room.label}.",
            )
            self.actions[a.id] = a
            actions.append(a.id)
        f = Finding(
            id=fid,
            code=code,
            severity=Severity.high if code != FindingCode.verified_match else Severity.info,
            title=f"STUB {code.value} for {eq.label}",
            explanation=f"STUB finding generated by the interface stub from capture {capture_id}.",
            subject=eq if code != FindingCode.unmatched_item else None,
            location=seen_room,
            expected=Claim(summary=f"Specified in {planned_room.label}", values={"room": planned_room.label}, evidence_ids=[e_row.id]),
            observed=Claim(summary=f"Seen in {seen_room.label}", values={"room": seen_room.label}, evidence_ids=[e_img.id]),
            decision=Claim(summary=f"Moved to {seen_room.label} (spoken)", values={"by_role": "superintendent"}, evidence_ids=[e_aud.id])
            if code == FindingCode.decision_not_in_system
            else None,
            confidence=0.55 if needs else 0.92,
            needs_human=needs,
            human_question=f"STUB: confirm {eq.label} belongs in {seen_room.label}?" if needs else None,
            action_ids=actions,
            node_ids=[eq.id, seen_room.id, obs_id],
            edge_ids=[],
            detected_at=at,
        )
        node = Node(id=obs_id, type=NodeType.observation, layer=Layer.observed, label=f"STUB observation {capture_id}",
                    valid_from=at, recorded_at=at, evidence_ids=[e_img.id])
        edge = Edge(id="e_" + _h(obs_id, seen_room.id), type=EdgeType.observed_at, src=obs_id, dst=seen_room.id,
                    layer=Layer.observed, confidence=0.9, valid_from=at, recorded_at=at, evidence_ids=[e_img.id])
        f.edge_ids = [edge.id]
        return f, [node], [edge]

    def _ingest(self, capture_id: str, at: datetime) -> tuple[list[Finding], GraphDelta]:
        if capture_id in self.ingested:
            return [], GraphDelta()
        self.ingested.add(capture_id)
        self.now = max(self.now, at)
        f, nodes, edges = self._finding(len(self.ingested) - 1, capture_id, at)
        for n in nodes:
            self.nodes[n.id] = n
        for e in edges:
            self.edges[e.id] = e
        self.findings[f.id] = f
        self.changes.append(f.id)
        self.timeline_rows.append({"sim_time": at.isoformat(), "kind": "capture", "capture_id": capture_id, "finding_ids": [f.id]})
        return [f], GraphDelta(nodes_added=nodes, edges_added=edges)

    def _manifest(self) -> list[dict[str, Any]]:
        p = self.project_dir / "captures" / "manifest.jsonl"
        if not p.is_file():
            return []
        return [json.loads(line) for line in p.read_text().splitlines() if line.strip()]

    # ------------------------------------------------------------ contract §5

    def load_planned(self) -> Envelope:
        nodes = []
        for rid in self.room_ids:
            n = Node(id=f"room:{rid}", type=NodeType.room, layer=Layer.planned, label=rid, recorded_at=self.now)
            self.nodes[n.id] = n
            nodes.append(n)
        for tag in self.tags:
            n = Node(id=f"eq:{tag}", type=NodeType.equipment, layer=Layer.planned, label=tag, recorded_at=self.now, props={"tag": tag})
            self.nodes[n.id] = n
            nodes.append(n)
        return self._env("load_planned", f"STUB planned layer: {len(self.room_ids)} rooms, {len(self.tags)} equipment.",
                         graph_delta=GraphDelta(nodes_added=nodes))

    def ingest_capture(self, file: str, kind: CaptureKind | None = None, sim_time: datetime | None = None,
                       device_id: str | None = None, location_hint: str | None = None, note: str | None = None,
                       ticket_id: str | None = None, by_role: str | None = None, **_: Any) -> Envelope:
        if not Path(file).is_file():
            raise FileNotFoundError(file)
        at = sim_time or self.now + timedelta(minutes=5)
        cid = "cap_" + _h(Path(file).name, _sha_file(Path(file)))
        findings, delta = self._ingest(cid, at)
        return self._env("ingest_capture", f"STUB ingested {Path(file).name}: {len(findings)} new finding(s).", findings, graph_delta=delta)

    def ingest_site_walk(self, video_or_audio: str, started_at: datetime, device_id: str | None = None) -> Envelope:
        env = self.ingest_capture(video_or_audio, CaptureKind.video, started_at, device_id)
        env.tool = "ingest_site_walk"
        return env

    def replay(self, until: datetime | None = None) -> Envelope:
        found: list[Finding] = []
        delta = GraphDelta()
        rows = self._manifest() or [{"capture_id": "stub_cap_0", "sim_time": self.now.isoformat()}]
        for row in rows:
            at = datetime.fromisoformat(row["sim_time"])
            if at.tzinfo is None:
                at = at.replace(tzinfo=until.tzinfo if until and until.tzinfo else UTC)
            if until and at > until:
                break
            fs, d = self._ingest(row["capture_id"], at)
            found += fs
            delta.nodes_added += d.nodes_added
            delta.edges_added += d.edges_added
        return self._env("replay", f"STUB replay: {len(found)} new finding(s), {len(self.ingested)} capture(s) ingested.", found, graph_delta=delta)

    def verify_location(self, room_id: str, as_of: datetime | None = None) -> Envelope:
        fs = [f for f in self.findings.values() if f.location and f.location.label == room_id]
        room = EntityRef(id=f"room:{room_id}", type=NodeType.room, label=room_id)
        if f"room:{room_id}" not in self.nodes:
            return self._env("verify_location", f"STUB: no room '{room_id}' in the plan.", status=Status.no_match)
        return self._env("verify_location", f"STUB: {len(fs)} finding(s) in {room_id}.", fs, entities=[room], as_of=as_of)

    def where_is(self, query: str, as_of: datetime | None = None) -> Envelope:
        q = query.strip().upper()
        hits = [t for t in self.tags if t.upper() == q]
        if not hits:
            return self._env("where_is", f"STUB: nothing matches '{query}'.", status=Status.no_match, as_of=as_of)
        eq = EntityRef(id=f"eq:{hits[0]}", type=NodeType.equipment, label=hits[0], tag=hits[0])
        room = self._room(1)
        ev = self._ev(self.txt, "text", Locator(bbox=[0.3, 0.3, 0.6, 0.7]), f"STUB sighting of {eq.label}")
        f = Finding(id="fd_" + _h("LOCATED", eq.id), code=FindingCode.located, severity=Severity.info,
                    title=f"STUB {eq.label} last seen in {room.label}", explanation="STUB located answer.",
                    subject=eq, location=room, observed=Claim(summary=f"Seen in {room.label}", evidence_ids=[ev.id]),
                    confidence=0.88, needs_human=False, detected_at=self.now)
        tl = [{"sim_time": self.now.isoformat(), "event": "observed", "room_id": room.label, "evidence_ids": [ev.id]}]
        return self._env("where_is", f"STUB: {eq.label} last seen in {room.label}.", [f], entities=[eq, room], timeline=tl, as_of=as_of)

    def what_was_decided(self, topic: str | None = None, room_id: str | None = None,
                         since: datetime | None = None, until: datetime | None = None) -> Envelope:
        fs = [f for f in self.findings.values() if f.code == FindingCode.decision_not_in_system]
        if topic:
            fs = [f for f in fs if f.subject and topic.lower() in f.subject.label.lower()]
        tl = [{"sim_time": f.detected_at.isoformat(), "by_role": "superintendent", "what": f.decision.summary if f.decision else "",
               "evidence_ids": f.decision.evidence_ids if f.decision else []} for f in fs]
        st = None if fs else Status.no_match
        return self._env("what_was_decided", f"STUB: {len(fs)} decision(s).", fs, timeline=tl, status=st)

    def get_changes(self, cursor: str | None = None, limit: int = 50) -> Envelope:
        start = int(cursor) if cursor and cursor.isdigit() else 0
        ids = self.changes[start : start + limit]
        fs = [self.findings[i] for i in ids]
        return self._env("get_changes", f"STUB: {len(fs)} change(s) since cursor {start}.", fs, cursor=str(start + len(ids)))

    def site_snapshot(self, as_of: datetime, room_id: str | None = None, layer: Layer | None = None) -> Envelope:
        nodes = [n for n in self.nodes.values() if n.recorded_at <= as_of and (layer is None or n.layer == layer)]
        edges = [e for e in self.edges.values() if e.recorded_at <= as_of and (layer is None or e.layer == layer)]
        if room_id:
            rid = f"room:{room_id}"
            keep = {rid} | {e.src for e in edges if e.dst == rid}
            edges = [e for e in edges if e.src in keep and e.dst in keep]
            nodes = [n for n in nodes if n.id in keep]
        return self._env("site_snapshot", f"STUB snapshot: {len(nodes)} nodes, {len(edges)} edges.",
                         snapshot=GraphSnapshot(as_of=as_of, nodes=nodes, edges=edges), as_of=as_of)

    def explain_finding(self, finding_id: str) -> Envelope:
        f = self.findings.get(finding_id)
        if not f:
            return self._env("explain_finding", f"STUB: no finding {finding_id}.", status=Status.no_match)
        return self._env("explain_finding", f.title, [f])

    def resolve_finding(self, finding_id: str, resolution: str, by_role: str) -> Envelope:
        f = self.findings.get(finding_id)
        if not f:
            return self._env("resolve_finding", f"STUB: no finding {finding_id}.", status=Status.no_match)
        f.resolved = True
        f.needs_human = False
        return self._env("resolve_finding", f"STUB: {finding_id} resolved by {by_role}: {resolution}", [f])

    def graph_context(self, entities: list[str] | None = None, room_id: str | None = None,
                      as_of: datetime | None = None, hops: int = 1, max_facts: int = 60) -> Envelope:
        want = {e.split(":", 1)[-1].upper() for e in entities or []}
        facts, fs = [], []
        for f in self.findings.values():
            if (f.subject and f.subject.label.upper() in want) or (room_id and f.location and f.location.label == room_id):
                fs.append(f)
                ev = (f.observed.evidence_ids if f.observed else [])
                facts.append({"fact": f"STUB {f.title}; seen in {f.location.label if f.location else 'unknown'}",
                              "kind": "finding", "entity_ids": [f.subject.id] if f.subject else [],
                              "evidence_ids": ev, "valid_from": f.detected_at.isoformat(), "confidence": f.confidence})
        for tag in self.tags:
            if tag.upper() in want:
                facts.append({"fact": f"STUB {tag} is specified for {self.room_ids[0]}", "kind": "planned",
                              "entity_ids": [f"eq:{tag}"], "evidence_ids": [], "valid_from": None, "confidence": 1.0})
        st = None if facts else Status.no_match
        return self._env("graph_context", f"STUB {len(facts)} fact(s).", fs[:max_facts], timeline=facts[:max_facts],
                         status=st, as_of=as_of)

    def resolve_reference(self, text: str, context_entities: list[str] | None = None,
                          room_hint: str | None = None) -> Envelope:
        q = text.strip().upper().replace(" ", "-")
        hits = [t for t in self.tags if t.upper() == q or t.upper().replace("-", "") == q.replace("-", "")]
        if not hits:
            return self._env("resolve_reference", f"No planned item matches '{text}'. Strata will not guess.",
                             status=Status.no_match)
        ent = EntityRef(id=f"eq:{hits[0]}", type=NodeType.equipment, label=hits[0], tag=hits[0])
        return self._env("resolve_reference", f"'{text}' is {hits[0]}", entities=[ent],
                         timeline=[{"entity_id": ent.id, "tag": hits[0], "score": 1.0, "reasons": ["tag exact"]}])

    def timeline(self) -> list[dict]:
        return list(self.timeline_rows)

    def evidence_file(self, evidence_id: str) -> Path:
        if evidence_id not in self.evidence_paths:
            raise KeyError(f"unknown evidence id {evidence_id}")
        return self.evidence_paths[evidence_id]

    def get_evidence(self, evidence_id: str) -> Evidence:
        if evidence_id not in self.evidence:
            raise KeyError(f"unknown evidence id {evidence_id}")
        return self.evidence[evidence_id]

    # ------------------------------------------------------------ tickets, dependencies, inbox (stub)

    def _stub_ticket(self, state: str = "draft") -> dict[str, Any]:
        tag = self.tags[0] if self.tags else "STUB-EQ-1"
        room = self.room_ids[0] if self.room_ids else "STUB-ROOM-1"
        return {"id": "tk_stub0001", "kind": "fix", "source": "finding", "source_id": "fd_stub", "parent_id": None,
                "children": [], "title": f"STUB move {tag} to {room}", "body": "", "room_id": room,
                "subject": {"id": f"eq:{tag}", "type": "Equipment", "label": tag, "tag": tag},
                "doer": {"role": "rigging_crew", "company": None}, "accountable": "superintendent",
                "verifier_role": "superintendent", "state": state, "need_by": None, "options": [], "drafts": [],
                "events": [], "proof": {"kind": "photo_serial_room", "tag": tag, "room_id": room, "text": "STUB proof"},
                "opened_at": self.now.isoformat(), "updated_at": self.now.isoformat(), "severity": "high",
                "interrupt": False, "escalated": False, "waiting_roles": [], "blocks": [], "evidence_ids": []}

    def list_tickets(self, role: str | None = None, state: str | None = "open", source: str | None = None,
                     as_of: datetime | None = None, flat: bool = False) -> Envelope:
        return self._env("list_tickets", "STUB 1 ticket.", timeline=[self._stub_ticket()])

    def get_ticket(self, ticket_id: str, as_of: datetime | None = None) -> Envelope:
        if ticket_id != "tk_stub0001":
            return self._env("get_ticket", f"STUB no ticket {ticket_id}.", status=Status.no_match)
        return self._env("get_ticket", "STUB ticket.", timeline=[self._stub_ticket()])

    def ticket_action(self, ticket_id: str, action: str, by_role: str, note: str | None = None,
                      capture_id: str | None = None, option_id: str | None = None, at: datetime | None = None) -> Envelope:
        if ticket_id != "tk_stub0001":
            return self._env("ticket_action", f"STUB no ticket {ticket_id}.", status=Status.no_match)
        state = {"assign": "assigned", "ack": "acknowledged", "start": "in_progress", "submit_proof": "proof_submitted",
                 "verify": "verified"}.get(action, "draft")
        return self._env("ticket_action", f"STUB {action} by {by_role}.", timeline=[self._stub_ticket(state)])

    def dependencies(self, tag: str | None = None, activity_id: str | None = None, lookahead_days: int = 3,
                     as_of: datetime | None = None) -> Envelope:
        rows: list[dict[str, Any]] = [{"kind": "frontier", "step": "st:STUB:set", "label": "STUB set", "owner": "rigging_crew"}]
        if tag:
            rows = [{"kind": "chain", "tag": tag, "sentence": f"STUB: nothing blocks {tag}.", "steps": [], "risks": 0,
                     "evidence_ids": []}]
        return self._env("dependencies", f"STUB dependencies for {tag or 'the site'}.", timeline=rows)

    def pending_changes(self, as_of: datetime | None = None, include_answered: bool = False) -> Envelope:
        return self._env("pending_changes", "STUB 0 change(s) waiting for approval.", timeline=[])

    def approve_change(self, change_id: str, by_role: str, note: str | None = None, at: datetime | None = None) -> Envelope:
        return self._env("approve_change", f"STUB approved {change_id} by {by_role}.", timeline=[])

    def reject_change(self, change_id: str, by_role: str, note: str | None = None, at: datetime | None = None) -> Envelope:
        return self._env("reject_change", f"STUB rejected {change_id} by {by_role}.", timeline=[])

    def pick_decision(self, finding_id: str, keep: str, by_role: str, note: str | None = None,
                      at: datetime | None = None) -> Envelope:
        return self._env("pick_decision", f"STUB kept {keep} for {finding_id} by {by_role}.", timeline=[])

    def notifications(self, role: str, as_of: datetime | None = None, unread_only: bool = False, limit: int = 50) -> Envelope:
        return self._env("notifications", f"STUB 0 unread for the {role}.", timeline=[])

    def mark_notifications_read(self, role: str, ids: list[str] | None = None) -> Envelope:
        return self._env("mark_notifications_read", "STUB 0 marked read.", timeline=[{"marked": 0}])

    def build_steps(self, action: str = "next", **_: Any) -> Envelope:
        return self._env("build_steps", "STUB no instruction book.", status=Status.no_match, timeline=[])

    def demo_ingest(self, name: str, ticket_id: str | None = None, sim_time: datetime | None = None,
                    by_role: str | None = None) -> Envelope:
        return self._env("demo_ingest", f"STUB no demo capture '{name}'.", status=Status.no_match)
