"""Strata service facade (CONTRACT §5). Every public method returns a schema-valid Envelope."""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from rapidfuzz import fuzz

from strata import config
from strata.diff import engine
from strata.diff.context import DiffContext, claim
from strata.extract.providers import ProviderError
from strata.extract.runner import Extractor
from strata.graph.store import GraphStore
from strata.graph.util import from_iso, iso, sha256_file, short_hash, to_utc
from strata.ingest.observed import CaptureIngestor, CaptureMeta, guess_kind
from strata.ingest.planned import PlannedLoader
from strata.ingest.project import capture_path, load_project, read_manifest, rel_to_project
from strata.resolve.entity import EquipProfile, Mention, resolve
from strata.resolve.text import alnum
from strata.build_steps import BuildStepsMixin
from strata.checklist import ChecklistMixin
from strata.crew import CrewMixin
from strata.deps import DepsMixin
from strata.tickets import TicketMixin
from strata.workflow import WorkflowMixin
from strata.schema import (
    Candidate, CaptureKind, DraftAction, EdgeType, EntityRef, Envelope, Evidence, Finding, FindingCode, GraphDelta,
    GraphSnapshot, Layer, NodeType, Severity, Status, Telemetry,
)

TAG_LIKE = __import__("re").compile(r"^[A-Za-z]{1,6}[- ]?[0-9OIl]{1,4}[A-Za-z]{0,2}$")


class Strata(BuildStepsMixin, ChecklistMixin, CrewMixin, WorkflowMixin, DepsMixin, TicketMixin):
    _ticket_sources = (DepsMixin._deps_source, TicketMixin._wrong_room_source, ChecklistMixin._cascade_source,
                      BuildStepsMixin._steps_source)

    def __init__(self, project_dir: str | Path, db_path: str | Path | None = None, provider: str = "auto"):
        self.project_dir = Path(project_dir).resolve()
        self.info = load_project(self.project_dir)
        self.project_id = self.info.id
        if db_path is None:
            db_path = config.DB_DIR / f"{self.project_id}.db"
        self.store = GraphStore(db_path)
        if provider == "auto" and os.environ.get("STRATA_PROVIDER"):
            provider = os.environ["STRATA_PROVIDER"]
        self.provider = provider
        self.extractor = Extractor(provider)
        self.ingestor = CaptureIngestor(self.info, self.store)
        self._lock = threading.RLock()

    # ================================================================ internals
    @property
    def now(self) -> datetime:
        v = self.store.get_meta("sim_now")
        return from_iso(v) if v else self.info.sim_start

    def _set_now(self, t: datetime):
        if t > self.now or self.store.get_meta("sim_now") is None:
            self.store.set_meta("sim_now", iso(t))

    def _t(self, dt: datetime | str | None) -> datetime | None:
        return to_utc(dt, self.info.timezone) if dt is not None else None

    def _start(self):
        self.extractor.usage.reset()
        return time.monotonic()

    def _ensure_planned(self):
        if self.store.get_meta("planned_loaded") != "1":
            PlannedLoader(self.info, self.store).load()

    def _env(self, tool: str, t0: float, *, summary: str, status: Status | None = None, findings: list[Finding] = (),
             entities: list[EntityRef] = (), actions: list[DraftAction] | None = None, extra_evidence: list[str] = (),
             graph_delta: GraphDelta | None = None, snapshot: GraphSnapshot | None = None,
             timeline: list[dict] | None = None, cursor: str | None = None, as_of: datetime | None = None,
             needs_human: bool | None = None, human_question: str | None = None,
             confidence: float | None = None) -> Envelope:
        findings = list(findings)
        ev_ids: list[str] = list(extra_evidence)
        for f in findings:
            for c in (f.expected, f.observed, f.decision):
                if c:
                    ev_ids += c.evidence_ids
        nodes = (snapshot.nodes if snapshot else []) + (graph_delta.nodes_added if graph_delta else [])
        edges = (snapshot.edges if snapshot else []) + (graph_delta.edges_added if graph_delta else [])
        for x in nodes + edges:
            ev_ids += x.evidence_ids
        evidence = self.store.evidence_many(dict.fromkeys(ev_ids))
        if actions is None:
            actions = self.store.actions_for(a for f in findings for a in f.action_ids)
        ents: dict[str, EntityRef] = {e.id: e for e in entities}
        for f in findings:
            for e in (f.subject, f.location):
                if e:
                    ents.setdefault(e.id, e)
        if needs_human is None:
            needs_human = any(f.needs_human and not f.resolved for f in findings)
        if human_question is None and needs_human:
            human_question = next((f.human_question for f in findings if f.needs_human and f.human_question), None)
        if confidence is None:
            driving = [f.confidence for f in findings if not f.resolved and (f.needs_human or not needs_human)]
            confidence = round(min(driving), 3) if driving else 1.0
        if status is None:
            status = Status.needs_human if needs_human else Status.ok
        prov = hashlib.sha256(
            ("|".join(sorted(e.sha256 for e in evidence)) + "#" + "|".join(sorted(f.id for f in findings))).encode()
        ).hexdigest()
        tel = Telemetry(latency_ms=int((time.monotonic() - t0) * 1000), models=self.extractor.usage.snapshot())
        return Envelope(
            tool=tool, request_id=uuid.uuid4().hex[:12], project_id=self.project_id, as_of=as_of or self.now,
            status=status, summary=summary, confidence=confidence, needs_human=needs_human,
            human_question=human_question, findings=findings, entities=list(ents.values()), actions=actions,
            evidence=evidence, graph_delta=graph_delta, snapshot=snapshot, timeline=timeline, cursor=cursor,
            telemetry=tel, provenance_hash=prov,
        )

    def _error(self, tool: str, t0: float, msg: str, status: Status = Status.error) -> Envelope:
        return self._env(tool, t0, summary=msg, status=status, needs_human=False, confidence=0.0)

    @staticmethod
    def _summarize(findings: list[Finding]) -> str:
        if not findings:
            return "no findings"
        counts: dict[str, int] = {}
        for f in findings:
            counts[f.code.value] = counts.get(f.code.value, 0) + 1
        return ", ".join(f"{n} {c}" for c, n in sorted(counts.items(), key=lambda x: -x[1]))

    def _findings_as_of(self, t: datetime) -> list[Finding]:
        """Findings implied by the graph as of t (bi-temporal), merged with stored state (detected_at, resolved)."""
        out = []
        for em in engine.evaluate(self.store, t, self.info.timezone):
            stored = self.store.get_finding(em.finding.id)
            if stored is not None:
                meta = self.store.finding_meta(stored.id) or {}
                res = meta.get("resolution") or {}
                resolved = stored.resolved and (res.get("at") is None or res["at"] <= iso(t))
                out.append(em.finding.model_copy(update={"detected_at": min(stored.detected_at, t), "resolved": resolved}))
            else:
                out.append(em.finding)
        return out

    # ================================================================ planned
    def load_planned(self) -> Envelope:
        t0 = self._start()
        with self._lock:
            delta = PlannedLoader(self.info, self.store).load()
            if self.store.get_meta("sim_now") is None:
                self.store.set_meta("sim_now", iso(self.info.sim_start))
            counts = {}
            for n in self.store.nodes(layer=Layer.planned):
                counts[n.type.value] = counts.get(n.type.value, 0) + 1
            summary = ("Planned layer loaded: " if delta.nodes_added else "Planned layer already loaded: ") + \
                ", ".join(f"{v} {k}" for k, v in sorted(counts.items()))
            return self._env("load_planned", t0, summary=summary, graph_delta=delta, as_of=self.info.sim_start,
                             timeline=[{"type": k, "count": v} for k, v in sorted(counts.items())])

    # ================================================================ ingest
    def _manifest_entry(self, path: Path):
        for e in read_manifest(self.info):
            p = capture_path(self.info, e.file)
            if p.resolve() == path.resolve():
                return e
        return None

    def _ingest(self, path: Path, kind: str | None, sim_time: datetime | None, device_id: str | None,
                location_hint: str | None, note: str | None, capture_id: str | None = None,
                hint_source: str | None = None, ex=None) -> dict:
        self._ensure_planned()
        if not path.exists():
            raise FileNotFoundError(str(path))
        entry = self._manifest_entry(path) if capture_id is None else None
        if entry is not None:
            capture_id = entry.capture_id
            kind = kind or entry.kind
            sim_time = sim_time or entry.sim_time
            device_id = device_id or entry.device_id
            if location_hint is None:
                location_hint, hint_source = entry.location_hint, entry.hint_source
            note = note if note is not None else entry.note
        capture_id = capture_id or ("up_" + sha256_file(path)[:12])
        if location_hint and not hint_source:
            hint_source = "user"
        kind = (kind.value if isinstance(kind, CaptureKind) else kind) or guess_kind(path)
        sim_time = self._t(sim_time) or self.now
        if self.store.has_node(f"cap:{capture_id}"):
            return {"capture_id": capture_id, "already": True, "delta": GraphDelta(), "changes": None, "loc": None}
        ex = ex if ex is not None else self.extractor.extract(path, kind)  # ex: precomputed (Site Fly)
        meta = CaptureMeta(capture_id=capture_id, sim_time=sim_time, kind=kind, path=path, device_id=device_id,
                           location_hint=location_hint, hint_source=hint_source, note=note)
        delta, loc = self.ingestor.ingest(meta, ex)
        self._set_now(sim_time)
        changes = engine.run(self.store, sim_time, self.info.timezone)
        self._sync_tickets(sim_time)
        self.store.log_change(sim_time, "capture_ingested", f"cap:{capture_id}",
                              {"kind": kind, "file": rel_to_project(self.info, path), "room_id": loc.room_id,
                               "findings_added": [f.id for f in changes["added"]]})
        return {"capture_id": capture_id, "already": False, "delta": delta, "changes": changes, "loc": loc,
                "warnings": ex.warnings}

    def _capture_findings(self, capture_id: str) -> list[Finding]:
        rows = self.store.conn.execute(
            "SELECT f.json FROM findings f JOIN finding_captures c ON c.finding_id=f.id "
            "WHERE c.capture_id=? AND f.state!='superseded' ORDER BY f.detected_at, f.id", (capture_id,))
        return [Finding.model_validate_json(r["json"]) for r in rows]

    def _resolve_path(self, file: str | Path) -> Path:
        p = Path(file)
        if p.is_absolute():
            return p
        if (self.project_dir / p).exists():
            return self.project_dir / p
        return capture_path(self.info, str(p))

    def ingest_capture(self, file: str, kind: CaptureKind | None = None, sim_time: datetime | None = None,
                       device_id: str | None = None, location_hint: str | None = None,
                       note: str | None = None, ticket_id: str | None = None,
                       by_role: str | None = None, capture_id: str | None = None,
                       hint_source: str | None = None, step_id: str | None = None) -> Envelope:
        if step_id:  # Build Steps: this capture claims a step (strata/build_steps.py judges it)
            return self._ingest_step(file, step_id, kind, sim_time, by_role, note, location_hint)
        if (kind.value if isinstance(kind, CaptureKind) else kind) == "flight":  # Site Fly (strata/fly.py)
            from strata import fly
            return fly.ingest_flight(self, file, sim_time=self._t(sim_time))
        t0 = self._start()
        with self._lock:
            try:
                r = self._ingest(self._resolve_path(file), kind, sim_time, device_id, location_hint, note,
                                 capture_id=capture_id, hint_source=hint_source)
            except FileNotFoundError as e:
                return self._error("ingest_capture", t0, f"file not found: {e}")
            except ProviderError as e:
                return self._error("ingest_capture", t0, f"extraction unavailable: {e}")
            if ticket_id:  # the capture is the proof for a ticket: record it as submitted by the doer
                tk = next((x for x in self._tickets(self.now) if x.id == ticket_id), None)
                if tk is not None:
                    cn = self.store.get_node(f"cap:{r['capture_id']}")
                    with self.store:
                        self._ticket_event(ticket_id, "submitted", by_role or tk.doer.role, None,
                                           cn.recorded_at if cn else self.now, capture_id=r["capture_id"])
            return self._ingest_env("ingest_capture", t0, r)

    def _ingest_step(self, file, step_id, kind, sim_time, by_role, note, location_hint) -> Envelope:
        from strata import build_steps
        m = next((r for r in build_steps.manifest(self.project_dir) if file and (
            str(file) in (r["capture_id"], r.get("file")) or (r.get("file") and str(file).endswith(r["file"])))), None)
        if m is not None:  # a step capture from captures/steps (its read is cached in the manifest)
            return self.prove_step(step_id, by_role, m.get("text"), m["capture_id"], sim_time or m["sim_time"])
        p = self._resolve_path(file) if file else None
        if p is None or p.suffix.lower() in (".txt", ".md"):
            text = " ".join(x for x in (p.read_text() if p and p.exists() else None, note) if x)
            return self.prove_step(step_id, by_role, text or None, None, sim_time)
        env = self.ingest_capture(str(p), kind=kind, sim_time=sim_time, location_hint=location_hint, note=note)
        if env.status == Status.error:
            return env
        cid = (env.timeline or [{}])[0].get("capture_id")
        return self.prove_step(step_id, by_role, note, cid, (self.store.get_node(f"cap:{cid}").recorded_at
                                                             if cid and self.store.get_node(f"cap:{cid}") else sim_time))

    def demo_ingest(self, name: str, ticket_id: str | None = None, sim_time: datetime | str | None = None,
                    by_role: str | None = None) -> Envelope:
        """Ingest a stage demo capture listed in captures/demo/manifest.jsonl (kept out of the eval manifests)."""
        p = self.project_dir / "captures" / "demo" / "manifest.jsonl"
        rows = [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.exists() else []
        m = next((r for r in rows if name in (r.get("name"), r.get("capture_id"))), None)
        if m is None:
            return self._error("demo_ingest", self._start(), f"No demo capture '{name}'.", Status.no_match)
        return self.ingest_capture(self.project_dir / m["file"], kind=m.get("kind"), sim_time=sim_time or m["sim_time"],
                                   device_id=m.get("device_id"), location_hint=m.get("location_hint"),
                                   note=m.get("note"), ticket_id=ticket_id, by_role=by_role,
                                   capture_id=m["capture_id"], hint_source=m.get("hint_source"))

    def _ingest_env(self, tool: str, t0: float, r: dict) -> Envelope:
        cid = r["capture_id"]
        findings = self._capture_findings(cid)
        cap = self.store.get_node(f"cap:{cid}")
        loc = cap.props.get("room_id") if cap else None
        lc = cap.props.get("location_confidence") if cap else None
        head = f"Capture {cid}" + (" (already ingested)" if r["already"] else "") + \
            (f" in {loc} (location confidence {lc:.2f})" if loc else " with unknown location") + ": "
        tl = [{"capture_id": cid, "room_id": loc, "location_confidence": lc,
               "location_reasons": cap.props.get("location_reasons") if cap else [],
               "warnings": r.get("warnings") or (cap.props.get("warnings") if cap else []),
               "superseded_findings": (r["changes"] or {}).get("superseded", []) if r.get("changes") else []}]
        return self._env(tool, t0, summary=head + self._summarize(findings), findings=findings,
                         graph_delta=r["delta"], timeline=tl, extra_evidence=cap.evidence_ids if cap else [],
                         as_of=cap.valid_from if cap else self.now)

    def ingest_site_walk(self, video_or_audio: str, started_at: datetime, device_id: str | None = None) -> Envelope:
        from strata.extract import video as vid

        t0 = self._start()
        p = self._resolve_path(video_or_audio)
        kind = "video" if p.exists() and vid.has_video(p) else "meeting"
        with self._lock:
            try:
                r = self._ingest(p, kind, started_at, device_id, None, None)
            except FileNotFoundError as e:
                return self._error("ingest_site_walk", t0, f"file not found: {e}")
            except ProviderError as e:
                return self._error("ingest_site_walk", t0, f"extraction unavailable: {e}")
            return self._ingest_env("ingest_site_walk", t0, r)

    def replay(self, until: datetime | None = None) -> Envelope:
        t0 = self._start()
        until = self._t(until)
        with self._lock:
            self._ensure_planned()
            done, errors, new_ids = [], [], []
            for e in read_manifest(self.info):
                if until is not None and e.sim_time > until:
                    break
                if self.store.has_node(f"cap:{e.capture_id}"):
                    continue
                try:
                    r = self._ingest(capture_path(self.info, e.file), e.kind, e.sim_time, e.device_id, e.location_hint,
                                     e.note, capture_id=e.capture_id, hint_source=e.hint_source)
                    added = [f.id for f in r["changes"]["added"]] if r.get("changes") else []
                    new_ids += added
                    done.append({"capture_id": e.capture_id, "sim_time": iso(e.sim_time), "kind": e.kind,
                                 "room_id": r["loc"].room_id if r.get("loc") else None, "findings_added": added,
                                 "warnings": r.get("warnings") or []})
                except (ProviderError, FileNotFoundError) as ex:
                    errors.append({"capture_id": e.capture_id, "sim_time": iso(e.sim_time), "error": str(ex)})
            if until is not None and until > self.now:
                self._set_now(until)
            active = [f for f in self.store.findings(states=("active",))]
            newly = [f for f in active if f.id in set(new_ids)]
            summary = (f"Replayed {len(done)} capture(s)" + (f" up to {until.isoformat()}" if until else "")
                       + f"; {len(newly)} new finding(s) still active ({self._summarize(newly)}); "
                       + f"{len(active)} active in total" + (f"; {len(errors)} capture(s) failed" if errors else ""))
            return self._env("replay", t0, summary=summary, findings=newly if newly else [],
                             timeline=done + errors, status=Status.error if errors and not done else None)

    def _room_id(self, room_id: str | None) -> str | None:
        """Room id as given, or resolved from text ('east gate' -> the gate room) when it names one clearly."""
        if not room_id:
            return None
        rid = room_id.split(":", 1)[1] if room_id.startswith("room:") else room_id
        if self.store.has_node(f"room:{rid}"):
            return rid
        from strata.resolve.location import RoomProfile, match_room_text
        text = re.sub(r"[-_]+", " ", rid)
        hits = match_room_text(text, [RoomProfile.from_node(n) for n in self.store.nodes(type=NodeType.room)])
        if hits and hits[0][1] >= 0.8 and (len(hits) == 1 or hits[0][1] - hits[1][1] >= 0.1):
            return hits[0][0]
        return rid

    def _type_group(self, q: str, t: datetime):
        """A reference that only names a type ('rooftop air handler'): the units of that type, for a 'which one' question."""
        from strata.resolve.text import types_in_text
        tys = types_in_text(q)
        if not tys:
            return []
        group = [p for p in self._equip_profiles(t) if p.type in tys]
        return [Candidate(entity=p.ref(), score=config.SCORE_ROOM_GENERIC, reasons=[f"a {p.type}; the reference names only the type"])
                for p in sorted(group, key=lambda p: p.tag)][:6]

    # ================================================================ queries
    def verify_location(self, room_id: str, as_of: datetime | None = None) -> Envelope:
        t0 = self._start()
        t = self._t(as_of) or self.now
        rid = room_id.split(":", 1)[1] if room_id.startswith("room:") else room_id
        rnode = self.store.get_node(f"room:{rid}")
        if rnode is None:
            from strata.resolve.location import RoomProfile, match_room_text
            hits = match_room_text(room_id, [RoomProfile.from_node(n) for n in self.store.nodes(type=NodeType.room)])
            if hits and hits[0][1] >= config.LINK_THRESHOLD:
                rid = hits[0][0]
                rnode = self.store.get_node(f"room:{rid}")
        if rnode is None:
            return self._error("verify_location", t0, f"No room '{room_id}' in this project.", Status.no_match)
        ctx = DiffContext(self.store, t, self.info.timezone)
        rows, ents = [], [EntityRef(id=rnode.id, type=NodeType.room, label=rnode.label)]
        expected = {e.src for e in ctx.edges if e.type == EdgeType.specified_at and e.dst == rnode.id}
        planned_here = {e.src for e in self.store.edges(type=EdgeType.specified_at, layer=Layer.planned, dst=rnode.id)
                        if e.recorded_at <= t}
        disputed_here = (expected | planned_here) & ctx.location_conflicts.keys()
        expected -= disputed_here
        if ctx.answers:  # a rejected change sends the item back to its planned room
            expected = {eq for eq in expected | planned_here if any(x.dst == rnode.id for x in ctx.effective_spec(eq))}
        seen_here = {}
        for o in ctx.by_type(NodeType.observation):
            if o.props.get("room_id") == rid and o.props.get("entity_id") and o.props.get("source") != "slip_line":
                seen_here[o.props["entity_id"]] = o
        ev = list(rnode.evidence_ids)
        relevant = expected | planned_here | disputed_here | set(seen_here)
        for eq in sorted(relevant):
            n = ctx.nodes.get(eq)
            if n is None:
                continue
            ents.append(EntityRef(id=n.id, type=n.type, label=n.label, tag=n.props.get("tag")))
            last = ctx.observations_of(eq)
            last_room = last[-1][0].props.get("room_id") if last else None
            status = ("present" if last_room == rid else "elsewhere" if last_room else "not_seen") if eq in expected \
                else "moved_out_by_decision" if eq in planned_here else "not_expected_here"
            if eq in ctx.location_conflicts:
                status = "location_disputed"
            rows.append({"entity_id": eq, "tag": n.props.get("tag"), "expected_here": eq in expected,
                         "planned_here": eq in planned_here, "last_seen_room": last_room,
                         "last_seen_at": iso(last[-1][0].recorded_at) if last else None, "status": status})
        findings = [f for f in self._findings_as_of(t)
                    if (f.location and f.location.id == rnode.id)
                    or (f.subject and f.subject.id in relevant and f.location is None
                        and f.code not in (FindingCode.short_shipment, FindingCode.over_shipment))]
        missing = [r["tag"] for r in rows if r["status"] in ("not_seen", "elsewhere")]
        summary = (f"{rid}: {len(expected)} item(s) expected, "
                   f"{sum(1 for r in rows if r['status'] == 'present')} present"
                   + (f", not seen here: {', '.join(missing)}" if missing else "")
                   + (f"; findings: {self._summarize([f for f in findings if not f.resolved])}" if findings else ""))
        return self._env("verify_location", t0, summary=summary, findings=findings, entities=ents, timeline=rows,
                         extra_evidence=ev, as_of=t)

    def _equip_profiles(self, t: datetime) -> list[EquipProfile]:
        return self.ingestor.equip_profiles(t)

    def where_is(self, query: str, as_of: datetime | None = None) -> Envelope:
        t0 = self._start()
        t = self._t(as_of) or self.now
        q = query.strip()
        m = Mention(text=q, tag=q if TAG_LIKE.match(q) else None, serial=q if len(alnum(q)) >= 5 else None)
        res = resolve(m, self._equip_profiles(t))
        ctx = DiffContext(self.store, t, self.info.timezone)
        if res.outcome == "unmatched" and len(grp := self._type_group(q, t)) >= 2:
            res = type(res)("ambiguous", grp, res.mention)
        elif res.outcome == "unmatched" and len(grp) == 1:
            res = type(res)("tentative", grp, res.mention)
        if res.outcome == "unmatched":
            return self._env("where_is", t0, summary=f"No planned item matches '{q}'. Strata will not guess.",
                             status=Status.no_match, needs_human=False, confidence=0.0, as_of=t,
                             timeline=[{"candidates": [c.model_dump(mode="json") for c in res.candidates[:3]]}])
        if res.outcome == "ambiguous":
            names = " or ".join(c.entity.tag or c.entity.label for c in res.candidates[:3])
            f = Finding(id="fd_" + short_hash("AMBIG_Q", q, n=16), code=FindingCode.ambiguous_identity,
                        severity=Severity.medium, title=f"'{q}' could be {names}",
                        explanation="; ".join(f"{c.entity.tag} {c.score:.2f}: {', '.join(c.reasons[:2])}" for c in res.candidates[:3]),
                        confidence=res.confidence, needs_human=True, human_question=f"Did you mean {names}?",
                        candidates=res.candidates[:3], node_ids=[c.entity.id for c in res.candidates[:3]], detected_at=t)
            return self._env("where_is", t0, summary=f"'{q}' is ambiguous: {names}.", findings=[f], as_of=t,
                             entities=[c.entity for c in res.candidates[:3]])
        eq = res.entity_id
        n = ctx.nodes.get(eq) or self.store.get_node(eq)
        tag = n.props.get("tag") or n.label
        hist = []
        disputed_ids = {decision for e in ctx.location_conflicts.get(eq, []) for decision in (e.src, e.dst)}
        for o, d in ctx.observations_of(eq):
            hist.append({"sim_time": iso(o.recorded_at), "kind": "seen", "room_id": o.props.get("room_id"),
                         "state": o.props.get("state"), "capture_id": o.props.get("capture_id"),
                         "observation_id": o.id, "confidence": round(min(d.confidence, o.props.get("loc_conf") or 0), 3),
                         "evidence_ids": o.evidence_ids})
        for e in self.store.edges(src=eq, type=EdgeType.specified_at):
            if e.recorded_at <= t:
                hist.append({"sim_time": iso(e.valid_from or e.recorded_at), "kind": "specified" if e.layer == Layer.planned else "decided",
                             "room_id": e.dst.split(":", 1)[1], "layer": e.layer.value, "edge_id": e.id,
                             "valid_to": iso(e.valid_to) if e.valid_to and (from_iso(e.props.get("invalidated_recorded_at")) or t) <= t else None,
                             "decision_id": e.props.get("decision_id"), "evidence_ids": e.evidence_ids,
                             **({"disputed": True} if e.props.get("decision_id") in disputed_ids else {})})
        hist.sort(key=lambda x: x["sim_time"] or "")
        eff = ctx.effective_spec(eq)
        disputed = eq in ctx.location_conflicts
        spec_room = eff[0].dst.split(":", 1)[1] if eff else None
        seen = [h for h in hist if h["kind"] == "seen" and h["room_id"]]
        last = seen[-1] if seen else None
        link_conf = res.confidence
        if last:
            run = [last]
            for h in reversed(seen[:-1]):
                if h["room_id"] != last["room_id"]:
                    break
                run.insert(0, h)
            # every consecutive sighting in that room supports the answer; more independent sightings, more confidence
            conf = min(link_conf, 1 - (1 - max(h["confidence"] for h in run)) * (0.6 ** (len(run) - 1)))
            obs_claim = claim(f"Last seen in {ctx.room_label(last['room_id'])} at {last['sim_time']} ({last['state']})"
                              + (f"; seen there {len(run)} times since {run[0]['sim_time']}" if len(run) > 1 else ""),
                              {"room": last["room_id"], "state": last["state"], "at": last["sim_time"],
                               "since": run[0]["sim_time"], "sightings": len(run)},
                              [e for h in run for e in h["evidence_ids"]])
            title = f"{tag} was last seen in {last['room_id']}"
        else:
            conf = link_conf * 0.5
            obs_claim = None
            title = f"{tag} has not been seen on site yet"
        exp_claim = claim(f"Specified for {ctx.room_label(spec_room)}" + (" (by site decision)" if eff and eff[0].layer == Layer.decision else ""),
                          {"room": spec_room}, eff[0].evidence_ids if eff else []) if spec_room else None
        f = Finding(
            id="fd_" + short_hash("LOCATED", eq, last["observation_id"] if last else "none", n=16),
            code=FindingCode.located, severity=Severity.info, title=title,
            explanation=(f"'{q}' resolved to {tag} ({'; '.join(res.top.reasons[:2])}). "
                         + (f"Last sighting {last['sim_time']} in {last['room_id']}; " if last else "No sighting yet; ")
                         + (f"specified for {spec_room}." if spec_room else "no specified location.")),
            subject=EntityRef(id=eq, type=NodeType.equipment, label=n.label, tag=tag),
            location=(EntityRef(id=f"room:{last['room_id']}", type=NodeType.room,
                                label=(ctx.room(last["room_id"]).label if ctx.room(last["room_id"]) else last["room_id"]))
                      if last and ctx.room(last["room_id"]) else None),
            expected=exp_claim, observed=obs_claim, confidence=round(conf, 3),
            needs_human=disputed or res.outcome == "tentative" or conf < config.NEEDS_HUMAN_BELOW,
            human_question=(f"Which location decision stands for {tag}?" if disputed else
                            f"Is '{q}' {tag}?" if res.outcome == "tentative" else
                            f"Please confirm where {tag} is; the last sighting is uncertain ({conf:.2f})."
                            if conf < config.NEEDS_HUMAN_BELOW else None),
            candidates=res.candidates[:3], node_ids=[eq] + [h["observation_id"] for h in seen], detected_at=t)
        conflict_evidence = [eid for e in ctx.location_conflicts.get(eq, [])
                             for decision in (e.src, e.dst) if decision in ctx.nodes
                             for eid in ctx.nodes[decision].evidence_ids]
        summary = f"{title}." + (f" Specified for {spec_room}." if spec_room else
                                " The location decisions need review." if disputed else "")
        return self._env("where_is", t0, summary=summary, findings=[f], timeline=hist, as_of=t,
                         extra_evidence=[e for h in hist for e in h["evidence_ids"]] + conflict_evidence)

    def what_was_decided(self, topic: str | None = None, room_id: str | None = None,
                         since: datetime | None = None, until: datetime | None = None) -> Envelope:
        t0 = self._start()
        until_t = self._t(until) or self.now
        since_t = self._t(since)
        ctx = DiffContext(self.store, until_t, self.info.timezone)
        topic_eqs = set()
        if topic:
            res = resolve(Mention(text=topic, tag=topic if TAG_LIKE.match(topic.strip()) else None), self._equip_profiles(until_t))
            if res.outcome in ("link", "tentative"):
                topic_eqs = {res.entity_id}
            elif res.outcome == "ambiguous":
                topic_eqs = {c.entity.id for c in res.candidates}
        rid = room_id.split(":", 1)[1] if room_id and room_id.startswith("room:") else room_id
        rows, ev = [], []
        disputed_ids = {decision for edges in ctx.location_conflicts.values() for e in edges for decision in (e.src, e.dst)}
        dec_ids = set()
        stored = {f.id: f for f in self.store.findings(states=("active", "resolved"))}
        for d in sorted(ctx.by_type(NodeType.decision), key=lambda x: (x.recorded_at, x.id)):
            p = d.props
            if since_t and d.recorded_at < since_t:
                continue
            subj = [s.get("entity_id") for s in p.get("subjects", []) if s.get("entity_id")]
            if topic:
                text_hit = fuzz.partial_ratio(topic.lower(), (p.get("quote") or "").lower()) >= 80
                if not (set(subj) & topic_eqs) and not text_hit:
                    continue
            if rid:
                rooms = {p.get("to_room"), p.get("from_room"), p.get("said_in_room")}
                for s in subj:
                    pl = ctx.planned_spec(s)
                    if pl:
                        rooms.add(pl.dst.split(":", 1)[1])
                if rid not in rooms:
                    continue
            superseded_by = None
            for e in p.get("new_edges") or []:
                ed = self.store.get_edge(e)
                if ed and ed.invalidated_by and (from_iso(ed.props.get("invalidated_recorded_at")) or until_t) <= until_t:
                    superseded_by = ed.invalidated_by
            dec_ids.add(d.id)
            ev += d.evidence_ids
            rows.append({"decision_id": d.id, "sim_time": iso(d.recorded_at), "action": p.get("action"),
                         "quote": p.get("quote"), "speaker_role": p.get("speaker_role"),
                         "subjects": [{"mention": s.get("mention"), "entity_id": s.get("entity_id"), "outcome": s.get("outcome"),
                                       "confidence": s.get("confidence")} for s in p.get("subjects", [])],
                         "to_room": p.get("to_room"), "to_text": p.get("to_text"), "t_start": p.get("t_start"),
                         "t_end": p.get("t_end"), "capture_id": p.get("capture_id"), "evidence_ids": d.evidence_ids,
                         "superseded_edges": p.get("superseded_edges") or [], "conflicts_with": p.get("conflicts_with") or [],
                         "status": "conflicting" if d.id in disputed_ids else
                         "superseded" if superseded_by else "conflicting" if p.get("conflicts_with") else "active",
                         "superseded_by": superseded_by, "confidence": p.get("confidence")})
        picks = self._pick_outcomes(until_t) if rows else {}
        for r in rows:  # a pick between conflicting decisions: the loser is superseded history, the winner stands
            o = picks.get(r["decision_id"])
            if o and not o["won"]:
                r.update(status="superseded", superseded_by=f"pick:{o['ticket_id']}")
            elif o and r["status"] == "conflicting":
                r["status"] = "active"
        findings = [f for f in stored.values()
                    if f.code in (FindingCode.decision_not_in_system, FindingCode.conflicting_decisions)
                    and set(f.node_ids) & dec_ids and f.detected_at <= until_t]
        ents = []
        for r in rows:
            for s in r["subjects"]:
                if s["entity_id"]:
                    ref = ctx.ref(s["entity_id"])
                    if ref:
                        ents.append(ref)
        summary = (f"{len(rows)} decision(s)" + (f" about '{topic}'" if topic else "") + (f" in {rid}" if rid else "")
                   + (": " + "; ".join(f"{r['action']} — \"{r['quote'][:60]}\"" for r in rows[:3]) if rows else ".")
                   + (f" {n_dnis} not reflected in records." if (n_dnis := sum(1 for f in findings if f.code == FindingCode.decision_not_in_system)) else ""))
        status = None if rows else Status.no_match
        return self._env("what_was_decided", t0, summary=summary, findings=findings, entities=ents, timeline=rows,
                         extra_evidence=ev, as_of=until_t, status=status)

    def get_changes(self, cursor: str | None = None, limit: int = 50) -> Envelope:
        t0 = self._start()
        try:
            after = int(cursor) if cursor else 0
        except ValueError:
            after = 0
        rows = self.store.changes(after, limit)
        delta = GraphDelta()
        fids = []
        for r in rows:
            if r["kind"] == "node_added":
                n = self.store.get_node(r["ref_id"])
                if n:
                    delta.nodes_added.append(n)
            elif r["kind"] == "edge_added":
                e = self.store.get_edge(r["ref_id"])
                if e:
                    delta.edges_added.append(e)
            elif r["kind"] == "edge_invalidated":
                delta.edges_invalidated.append(r["ref_id"])
            elif r["kind"].startswith("finding_"):
                fids.append(r["ref_id"])
        findings = [f for f in (self.store.get_finding(i) for i in dict.fromkeys(fids)) if f]
        new_cursor = str(rows[-1]["seq"]) if rows else str(after)
        more = self.store.last_seq() > int(new_cursor)
        summary = (f"{len(rows)} change(s): {len(delta.nodes_added)} node(s), {len(delta.edges_added)} edge(s), "
                   f"{len(delta.edges_invalidated)} invalidation(s), {len(findings)} finding update(s)"
                   + ("; more available" if more else ""))
        return self._env("get_changes", t0, summary=summary, findings=findings, graph_delta=delta, timeline=rows,
                         cursor=new_cursor)

    def site_snapshot(self, as_of: datetime, room_id: str | None = None, layer: Layer | None = None) -> Envelope:
        t0 = self._start()
        t = self._t(as_of) or self.now
        layer = Layer(layer) if isinstance(layer, str) else layer
        rid = self._room_id(room_id)
        snap = self.store.snapshot(t, rid, layer)
        ids = {n.id for n in snap.nodes}
        findings = [f for f in self._findings_as_of(t)
                    if rid is None or (f.location and f.location.id == f"room:{rid}") or (set(f.node_ids) & ids and f.subject and f.subject.id in ids)]
        summary = (f"Site as of {t.isoformat()}" + (f" in {rid}" if rid else "") + (f" ({layer.value} layer)" if layer else "")
                   + f": {len(snap.nodes)} node(s), {len(snap.edges)} edge(s); {self._summarize([f for f in findings if not f.resolved])}")
        return self._env("site_snapshot", t0, summary=summary, findings=findings, snapshot=snap, as_of=t)

    def explain_finding(self, finding_id: str) -> Envelope:
        t0 = self._start()
        f = self.store.get_finding(finding_id)
        if f is None:
            return self._error("explain_finding", t0, f"No finding {finding_id}.", Status.no_match)
        meta = self.store.finding_meta(finding_id) or {}
        snap = self.store.neighborhood(f.node_ids, depth=1, as_of=None)
        snap.as_of = self.now
        cands = [c.entity for c in f.candidates]
        tl = [{"finding_id": f.id, "state": meta.get("state"), "superseded_by": meta.get("superseded_by"),
               "resolution": meta.get("resolution"), "capture_ids": meta.get("capture_ids"),
               "detected_at": iso(f.detected_at)}]
        summary = f"{f.title}. {f.explanation}" + (f" Status: {meta.get('state')}." if meta.get("state") != "active" else "")
        return self._env("explain_finding", t0, summary=summary, findings=[f], snapshot=snap, timeline=tl, entities=cands)

    def resolve_finding(self, finding_id: str, resolution: str, by_role: str) -> Envelope:
        t0 = self._start()
        with self._lock:
            f = self.store.resolve_finding(finding_id, resolution, by_role, self.now)
            if f is None:
                return self._error("resolve_finding", t0, f"No finding {finding_id}.", Status.no_match)
            meta = self.store.finding_meta(finding_id) or {}
            res = meta.get("resolution") or {}
            return self._env("resolve_finding", t0,
                             summary=f"Finding {finding_id} resolved by {res.get('by_role', by_role)}: {res.get('resolution', resolution)}",
                             findings=[f], needs_human=False, status=Status.ok, timeline=[{"finding_id": finding_id, **res}])

    # ================================================================ retrieval primitives (for Ask)
    def _ref_ids(self, refs: list[str] | None, t: datetime) -> list[str]:
        out = []
        profiles = None
        for r in refs or []:
            if self.store.has_node(r):
                out.append(r)
                continue
            for pre in ("eq:", "room:"):
                if self.store.has_node(pre + r):
                    out.append(pre + r)
                    break
            else:
                profiles = profiles or self._equip_profiles(t)
                res = resolve(Mention(text=r, tag=r if TAG_LIKE.match(r.strip()) else None), profiles)
                if res.entity_id:
                    out.append(res.entity_id)
        return list(dict.fromkeys(out))

    def graph_context(self, entities: list[str] | None = None, room_id: str | None = None,
                      as_of: datetime | None = None, hops: int = 1, max_facts: int = 60,
                      po_lines: list[str] | None = None) -> Envelope:
        """Compact ranked facts around entities / a room as of t (planned vs observed vs decided, location history,
        open findings, latest captures). Every fact carries its evidence ids. Deterministic."""
        t0 = self._start()
        t = self._t(as_of) or self.now
        ctx = DiffContext(self.store, t, self.info.timezone)
        if po_lines:
            wanted = set(po_lines)
            receipts: dict[str, list] = {}
            for obs in ctx.by_type(NodeType.observation):
                line = obs.props.get("po_line_id")
                if obs.props.get("source") == "slip_line" and line in wanted:
                    receipts.setdefault(line, []).append(obs)
            rows = []
            for pl in ctx.by_type(NodeType.po_line):
                if pl.id not in wanted:
                    continue
                seen = receipts.get(pl.id, [])
                counts = [o.props.get("received_qty") for o in seen]
                shipped = [o.props.get("qty") for o in seen]
                units = pl.props.get("uom") or "units"
                counted = sum(counts) if counts and all(q is not None for q in counts) else None
                shipped_qty = sum(shipped) if shipped and all(q is not None for q in shipped) else None
                label = f"{pl.props['po_number']} line {pl.props['line']}"
                message = (f"{label}: counted {counted:g} {units} received" if counted is not None else
                           f"{label}: the site records do not show a complete counted receipt")
                if shipped_qty is not None:
                    message += f", with {shipped_qty:g} {units} listed as shipped"
                evs = list(pl.evidence_ids) + [ev for o in seen for ev in o.evidence_ids]
                rows.append({"fact": message + ".", "kind": "receipt", "entity_ids": [pl.id],
                             "evidence_ids": list(dict.fromkeys(evs)), "valid_from": iso(t),
                             "confidence": min((o.props.get("item_conf") or 0 for o in seen), default=0),
                             "received_qty": counted, "shipped_qty": shipped_qty, "ordered_qty": pl.props.get("qty")})
            rows = rows[:max_facts]
            if not rows:
                return self._env("graph_context", t0, summary="No matching purchase-order lines.",
                                 status=Status.no_match, confidence=0.0, as_of=t)
            missing = any(row["received_qty"] is None for row in rows)
            return self._env("graph_context", t0, summary=" ".join(row["fact"] for row in rows), timeline=rows,
                             extra_evidence=[ev for row in rows for ev in row["evidence_ids"]],
                             needs_human=missing, human_question="Can receiving confirm the counted quantity?" if missing else None,
                             confidence=min(row["confidence"] for row in rows), as_of=t)
        seeds = self._ref_ids(entities, t)
        rid = self._room_id(room_id)
        if rid and ctx.room(rid):
            rnode = ctx.room(rid)
            seeds += [e.src for e in ctx.edges if e.dst == rnode.id and e.type == EdgeType.specified_at]
            seeds += [o.props["entity_id"] for o in ctx.by_type(NodeType.observation)
                      if o.props.get("room_id") == rid and o.props.get("entity_id")]
        eqs = [x for x in dict.fromkeys(seeds) if x.startswith("eq:") and x in ctx.nodes]
        if hops > 1:  # equipment sharing a PO line / activity with a seed
            for eq in list(eqs):
                for et in (EdgeType.ordered_on, EdgeType.scheduled_in):
                    for e in ctx.out(eq, et):
                        eqs += [x.src for x in ctx.inn(e.dst, et) if x.src not in eqs]
        facts: list[dict] = []

        def fact(text, kind, ents, evs, vf, conf, rank):
            facts.append({"fact": text, "kind": kind, "entity_ids": ents, "evidence_ids": list(dict.fromkeys(evs)),
                          "valid_from": iso(vf) if vf else None, "confidence": round(conf, 3), "_rank": rank})

        open_f = [f for f in self.store.findings(states=("active",), as_of=t)]
        for eq in eqs:
            n = ctx.nodes[eq]
            tag = n.props.get("tag")
            for f in open_f:
                if (f.subject and f.subject.id == eq) or eq in f.node_ids:
                    evs = [e for c in (f.expected, f.observed, f.decision) if c for e in c.evidence_ids]
                    fact(f"{f.code.value}: {f.title}" + (f" (needs human: {f.human_question})" if f.needs_human else ""),
                         "finding", [eq] + ([f.location.id] if f.location else []), evs, f.detected_at, f.confidence, 0)
            planned = ctx.planned_spec(eq)
            if planned:
                fact(f"{tag} ({n.props.get('type')}, {n.props.get('manufacturer')} {n.props.get('model')}) is specified "
                     f"for {planned.dst.split(':', 1)[1]} in the planned records", "planned", [eq, planned.dst],
                     planned.evidence_ids, planned.valid_from or planned.recorded_at, 1.0, 3)
            for e in ctx.effective_spec(eq):
                if e.layer == Layer.decision:
                    fact(f"{tag} is now specified for {e.dst.split(':', 1)[1]} by decision {e.props.get('decision_id')}",
                         "decided", [eq, e.dst], e.evidence_ids, e.valid_from, e.confidence, 1)
            for d in sorted((ctx.nodes[x.src] for x in ctx.inn(eq, EdgeType.decided) if x.src in ctx.nodes),
                            key=lambda d: d.recorded_at, reverse=True)[:3]:
                q = d.props
                fact(f"Decision ({q.get('speaker_role') or 'role not stated'}, {q.get('capture_id')}): {q.get('action')} "
                     f"{q.get('to_room') or ''} — \"{q.get('quote')}\"", "decided", [eq, d.id], d.evidence_ids,
                     d.recorded_at, q.get("confidence") or 0.5, 1)
            for o, dep in list(reversed(ctx.observations_of(eq)))[:3]:
                q = o.props
                if q.get("room_id"):
                    fact(f"{tag} {'seen' if q.get('source') == 'item' else 'listed' if q.get('source') == 'slip_line' else 'mentioned'}"
                         f" in {q['room_id']} ({q.get('state')}) at {iso(o.recorded_at)} [{q.get('capture_id')}]", "observed",
                         [eq, f"room:{q['room_id']}", o.id], o.evidence_ids, o.recorded_at,
                         min(dep.confidence, q.get("loc_conf") or 0), 2)
            sub = ctx.latest_submittal(eq)
            if sub:
                fact(f"{tag} submittal {sub.props.get('submittal_id')} rev {sub.props.get('rev')} is {sub.props.get('status')}",
                     "planned", [eq, sub.id], sub.evidence_ids, sub.valid_from, 1.0, 4)
            act, _ = ctx.activity(eq)
            if act:
                fact(f"{tag} schedule {act.props.get('activity_id')} '{act.label}' {act.props.get('start')}..{act.props.get('finish')} "
                     f"status {act.props.get('status')}", "planned", [eq, act.id], act.evidence_ids, None, 1.0, 4)
        if rid and ctx.room(rid):
            for c in sorted((c for c in ctx.by_type(NodeType.capture) if c.props.get("room_id") == rid),
                            key=lambda c: c.recorded_at, reverse=True)[:3]:
                fact(f"Latest capture in {rid}: {c.label} at {iso(c.recorded_at)}", "capture", [c.id, f"room:{rid}"],
                     c.evidence_ids, c.recorded_at, c.props.get("location_confidence") or 0, 2)
            for f in open_f:
                if f.location and f.location.id == f"room:{rid}" and not any(f.title in x["fact"] for x in facts):
                    evs = [e for c in (f.expected, f.observed, f.decision) if c for e in c.evidence_ids]
                    fact(f"{f.code.value}: {f.title}", "finding", [f.location.id], evs, f.detected_at, f.confidence, 0)
        facts.sort(key=lambda x: (x["_rank"], -(x["confidence"] or 0), x["valid_from"] or "", x["fact"]))
        facts = facts[:max_facts]
        for x in facts:
            x.pop("_rank")
        ents = [r for r in (ctx.ref(e) for e in eqs + ([f"room:{rid}"] if rid else [])) if r]
        conf = round(min([x["confidence"] for x in facts] or [1.0]), 3)
        return self._env("graph_context", t0, summary=f"{len(facts)} fact(s) about {len(eqs)} item(s)"
                         + (f" in {rid}" if rid else "") + f" as of {t.isoformat()}", entities=ents, timeline=facts,
                         extra_evidence=[e for x in facts for e in x["evidence_ids"]], as_of=t,
                         needs_human=False, confidence=1.0 if facts else 0.0,
                         status=Status.ok if facts else Status.no_match)

    def resolve_reference(self, text: str, context_entities: list[str] | None = None,
                          room_hint: str | None = None) -> Envelope:
        """Free-text reference (noisy tag, nickname, ordinal, 'the big Acme unit', 'this unit' + room) -> ranked
        planned entities with reasons. Same scorer as ingest-time entity resolution."""
        t0 = self._start()
        t = self.now
        q = text.strip()
        room = room_hint.split(":", 1)[1] if room_hint and room_hint.startswith("room:") else room_hint
        res = resolve(Mention(text=q, tag=q if TAG_LIKE.match(q) else None, room_prior=room), self._equip_profiles(t))
        ctx_ids = set(self._ref_ids(context_entities, t))
        cands = list(res.candidates)
        outcome = res.outcome
        if outcome == "unmatched" and (grp := self._type_group(q, t)):
            cands, outcome = grp, ("ambiguous" if len(grp) > 1 else "tentative")
        if outcome != "link" and ctx_ids:
            hit = [c for c in cands if c.entity.id in ctx_ids]
            if len(hit) == 1:  # the conversation is already about one of the candidates
                c = hit[0].model_copy(update={"score": max(hit[0].score, config.SCORE_COREF),
                                              "reasons": ["already in the conversation context"] + hit[0].reasons})
                cands = [c] + [x for x in cands if x.entity.id != c.entity.id]
                outcome = "tentative"
        top = cands[0] if cands else None
        conf = round(top.score if top and outcome in ("link", "tentative") else 0.0, 3)
        names = " or ".join(c.entity.tag or c.entity.label for c in cands[:3])
        status = Status.no_match if outcome == "unmatched" else Status.ok if outcome == "link" else Status.needs_human
        question = None if status != Status.needs_human else (
            f"Is '{q}' {top.entity.tag}?" if outcome == "tentative" else f"Which one is '{q}': {names}?")
        summary = {"link": f"'{q}' is {top.entity.tag if top else ''}",
                   "tentative": f"'{q}' is probably {top.entity.tag if top else ''}; please confirm",
                   "ambiguous": f"'{q}' could be {names}", "unmatched": f"No planned item matches '{q}'. Strata will not guess."}[outcome]
        rows = [{"entity_id": c.entity.id, "tag": c.entity.tag, "score": c.score, "reasons": c.reasons} for c in cands]
        return self._env("resolve_reference", t0, summary=summary, entities=[c.entity for c in cands[:5]], timeline=rows,
                         status=status, needs_human=status == Status.needs_human, human_question=question,
                         confidence=conf)

    # ================================================================ misc
    def timeline(self) -> list[dict]:
        return self.store.timeline()

    def get_evidence(self, evidence_id: str) -> Evidence:
        ev = self.store.get_evidence(evidence_id)
        if ev is None:
            raise KeyError(evidence_id)
        return ev

    def evidence_file(self, evidence_id: str) -> Path:
        ev = self.get_evidence(evidence_id)
        p = Path(ev.source)
        return p if p.is_absolute() else self.project_dir / p

    def close(self):
        self.store.close()
