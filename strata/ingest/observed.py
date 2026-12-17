"""Observed + decision layers: one capture -> extraction -> observations, location, links, decisions.

The model output is treated as *readings*. Everything here (which room, which entity,
what a decision changes) is deterministic Python over the graph.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from rapidfuzz import fuzz

from strata import config
from strata.diff.decisions import apply_decision
from strata.extract.models import Extraction, Loc, XDecision, XField, XItem
from strata.graph.store import GraphStore
from strata.graph.util import iso, sha256_file, source_kind_for
from strata.ingest.planned import edge_id, make_evidence
from strata.ingest.project import ProjectInfo, rel_to_project
from strata.resolve.entity import EquipProfile, Mention, Resolution, mention_from_item, resolve
from strata.resolve.location import LocSignal, LocationResult, RoomProfile, hint_weight, infer, match_room_text
from strata.resolve.text import alnum, canon_attr, canon_type, canon_value, collapse_spelled, spoken_to_digits, to_float
from strata.extract.textparse import TAG_STRICT_RE, classify_action, role_in
from strata.schema import Edge, EdgeType, GraphDelta, Layer, Locator, Node, NodeType

DEICTIC_RE = re.compile(r"^\s*(this|that|it|these|those|this one|that one|this unit|that unit|this thing|here)\s*$", re.I)
EXT_KIND = {"image": "photo", "audio": "voice", "video": "video", "pdf": "document"}


@dataclass
class CaptureMeta:
    capture_id: str
    sim_time: datetime
    kind: str
    path: Path
    device_id: str | None = None
    location_hint: str | None = None
    hint_source: str | None = None
    note: str | None = None


def guess_kind(path: Path) -> str:
    return EXT_KIND.get(source_kind_for(path), "document")


def _locator(loc: Loc) -> Locator:
    return Locator(bbox=loc.bbox, t_start=loc.t_start, t_end=loc.t_end, frame_ts=loc.frame_ts, page=loc.page)


class CaptureIngestor:
    def __init__(self, info: ProjectInfo, store: GraphStore):
        self.info = info
        self.store = store

    # ------------------------------------------------------------ helpers
    def _ev(self, meta: CaptureMeta, loc: Loc | None, excerpt: str | None, by: str) -> str:
        rel = rel_to_project(self.info, meta.path)
        locator = _locator(loc or Loc())
        if meta.path.suffix.lower() == ".txt":
            locator = Locator(column="text")
        # A file-level citation still needs a useful locator when the extractor has
        # no finer span (for example the deterministic capture receipt or an
        # offline provider that found no text). Use the complete image/page or the
        # beginning of a temporal source rather than returning an empty locator.
        if not any(getattr(locator, field) is not None for field in
                   ("page", "bbox", "t_start", "frame_ts", "svg_element_id")):
            source_kind = source_kind_for(meta.path)
            if source_kind == "image":
                locator.bbox = [0.0, 0.0, 1.0, 1.0]
            elif source_kind == "pdf":
                locator.page = 1
            elif source_kind == "audio":
                locator.t_start = 0.0
            elif source_kind == "video":
                locator.frame_ts = 0.0
        ev = make_evidence(self.info, rel, source_kind_for(meta.path), locator, excerpt, by)
        return self.store.add_evidence(ev)

    def _node(self, n: Node, t: datetime, delta: GraphDelta) -> Node:
        if self.store.add_node(n, sim_time=t):
            delta.nodes_added.append(n)
        return n

    def _edge(self, t: EdgeType, src: str, dst: str, layer: Layer, at: datetime, evs: list[str], delta: GraphDelta,
              conf: float = 1.0, props: dict | None = None, extra: str = "") -> Edge:
        e = Edge(id=edge_id(t, src, dst, extra), type=t, src=src, dst=dst, layer=layer, confidence=round(conf, 3),
                 valid_from=at, recorded_at=at, evidence_ids=evs, props=props or {})
        if self.store.add_edge(e, sim_time=at):
            delta.edges_added.append(e)
        return e

    def room_profiles(self, t: datetime) -> list[RoomProfile]:
        return [RoomProfile.from_node(n) for n in self.store.nodes(as_of=t, type=NodeType.room)]

    def equip_profiles(self, t: datetime) -> list[EquipProfile]:
        out = []
        for n in self.store.nodes(as_of=t, type=NodeType.equipment):
            rooms = {e.dst.split(":", 1)[1] for e in self.store.edges(as_of=t, src=n.id, type=EdgeType.specified_at)}
            last = self.last_seen(n.id, t)
            if last:
                rooms.add(last)
            out.append(EquipProfile.from_node(n, rooms))
        return out

    @staticmethod
    def _promote_visible_tags(items: list[XItem], ex: Extraction, profiles: list[EquipProfile]) -> None:
        """Attach a visibly transcribed planned tag to its pictured item.

        Gemini sometimes returns a tag in its text list but leaves the structured
        item.tag empty. Promote only exact planned-tag strings actually present in
        recognized text, and only when that text box overlaps the item's box (or
        there is a single item in the capture). This is deterministic joining of
        two extracted fields; it does not synthesize or fuzzy-correct a tag.
        """
        if not items or not ex.texts or not profiles:
            return
        frames = {it.loc.frame_ts for it in items}
        if len(frames) > 1:  # video: join text and items frame by frame
            for ft in frames:
                sub = Extraction(kind=ex.kind, prompt_version=ex.prompt_version, model=ex.model,
                                 source_sha256=ex.source_sha256, texts=[x for x in ex.texts if x.loc.frame_ts == ft])
                CaptureIngestor._promote_visible_tags([it for it in items if it.loc.frame_ts == ft], sub, profiles)
            return
        for tx in ex.texts:
            upper = tx.text.upper()
            hits = []
            for profile in profiles:
                tag = profile.tag
                if not tag:
                    continue
                pattern = re.escape(tag.upper()).replace(r"\-", r"[-\s]?")
                if re.search(rf"(?<![A-Z0-9]){pattern}(?![A-Z0-9])", upper):
                    hits.append(tag)
            if len(hits) != 1:
                continue
            tag = hits[0]
            target = None
            if tx.loc.bbox:
                x0, y0, x1, y1 = tx.loc.bbox
                cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
                containing = [it for it in items if it.loc.bbox and
                              it.loc.bbox[0] <= cx <= it.loc.bbox[2] and it.loc.bbox[1] <= cy <= it.loc.bbox[3]]
                if len(containing) == 1:
                    target = containing[0]
            if target is None and len(items) == 1:
                target = items[0]
            if target is not None and target.tag is None:
                target.tag = XField(value=tag, confidence=min(tx.confidence, 0.99), loc=tx.loc)

    def last_seen(self, eq_id: str, t: datetime) -> str | None:
        best = None
        for d in self.store.edges(as_of=t, dst=eq_id, type=EdgeType.depicts):
            for o in self.store.edges(as_of=t, src=d.src, type=EdgeType.observed_at):
                if best is None or o.recorded_at >= best[0]:
                    best = (o.recorded_at, o.dst.split(":", 1)[1])
        return best[1] if best else None

    # ------------------------------------------------------------ location
    def _sign_rooms(self, tx, rooms: list[RoomProfile]) -> list[tuple[str, float, str]]:
        """Room a piece of read text names, if it is a room sign. Text that carries an equipment tag is a label,
        not a sign ('AHU-201-03' must not place the photo in room 201). Untyped text needs an id / name match."""
        if tx.confidence < config.MIN_FIELD_CONFIDENCE or tx.role not in ("signage", "door_tag", "drawing_ref", "other", "label"):
            return []
        tags = getattr(self, "_tag_norms", set())
        from strata.resolve.entity import numnorm, _spaced_windows
        if tags and any(numnorm(w) in tags for w in _spaced_windows(tx.text, 5)):
            return []
        hits = match_room_text(tx.text, rooms, strict=True)[:1]
        floor = 0.9 if tx.role in ("other", "label") else 0.0
        return [h for h in hits if h[1] >= floor]

    def _location_signals(self, meta: CaptureMeta, ex: Extraction, rooms: list[RoomProfile]) -> list[LocSignal]:
        sig: list[LocSignal] = []
        valid = {r.room_id for r in rooms}
        by = ex.model
        if meta.kind not in ("slip", "document"):
            for tx in ex.texts:
                for rid, s, why in self._sign_rooms(tx, rooms):
                    src = "drawing_ref" if tx.role == "drawing_ref" else "signage"
                    sig.append(LocSignal(rid, src, round(config.LOC_WEIGHTS[src] * min(s, tx.confidence), 3),
                                         f"sign reads '{tx.text}' ({why})", [self._ev(meta, tx.loc, tx.text, by)]))
        dec_targets = {(d.to_location or "").lower() for d in ex.decisions} | {(d.from_location or "").lower() for d in ex.decisions}
        for m in ex.mentions:
            if m.kind != "location" or m.text.lower() in dec_targets or m.confidence < config.MIN_FIELD_CONFIDENCE:
                continue
            for rid, s, why in match_room_text(m.text, rooms)[:1]:
                sig.append(LocSignal(rid, "narration", round(config.LOC_WEIGHTS["narration"] * min(s, m.confidence), 3),
                                     f"narration says '{m.text}' ({why})", [self._ev(meta, m.loc, m.text, by)]))
        if meta.location_hint:
            src, w = hint_weight(meta.hint_source)
            rid = meta.location_hint
            if rid not in valid:
                hits = match_room_text(rid, rooms, strict=True)
                rid = hits[0][0] if hits else None
            if rid:
                sig.append(LocSignal(rid, src, w, f"capture hint {meta.location_hint} from {meta.hint_source or 'unknown source'}"))
        if meta.note:
            for rid, s, why in match_room_text(meta.note, rooms)[:1]:
                if s >= 0.6:
                    sig.append(LocSignal(rid, "note", round(config.LOC_WEIGHTS["note"] * s, 3), f"note: '{meta.note}' ({why})"))
        if meta.device_id and not any(s.source in ("signage", "narration", "qr_door_tag", "user") for s in sig):
            prev = self._previous_room(meta)
            if prev:
                sig.append(LocSignal(prev[0], "previous", config.LOC_WEIGHTS["previous"],
                                     f"device {meta.device_id} was last placed in {prev[0]} at {prev[1]}"))
        return sig

    def _previous_room(self, meta: CaptureMeta) -> tuple[str, str] | None:
        window = meta.sim_time - timedelta(minutes=config.PREVIOUS_LOCATION_WINDOW_MIN)
        best = None
        for c in self.store.nodes(as_of=meta.sim_time, type=NodeType.capture):
            p = c.props
            if p.get("device_id") != meta.device_id or not p.get("room_id") or c.id == f"cap:{meta.capture_id}":
                continue
            ct = c.valid_from
            if ct and window <= ct <= meta.sim_time and (best is None or ct > best[0]) \
                    and (p.get("location_confidence") or 0) >= config.LOCATION_CONFIDENT:
                best = (ct, p["room_id"])
        return (best[1], iso(best[0])) if best else None

    def _timed_rooms(self, meta: CaptureMeta, ex: Extraction, rooms: list[RoomProfile]) -> list[tuple[float, str, float, str]]:
        """For video / walks: (t, room, score, why) from signage in frames and narration, in time order."""
        out = []
        dec_targets = {(d.to_location or "").lower() for d in ex.decisions}
        for tx in ex.texts:
            if tx.loc.frame_ts is None:
                continue
            for rid, s, why in self._sign_rooms(tx, rooms):
                out.append((tx.loc.frame_ts, rid, config.LOC_WEIGHTS["signage"] * s, f"sign '{tx.text}' at {tx.loc.frame_ts:.1f}s"))
        for m in ex.mentions:
            if m.kind != "location" or m.loc.t_start is None or m.text.lower() in dec_targets:
                continue
            for rid, s, why in match_room_text(m.text, rooms)[:1]:
                out.append((m.loc.t_start, rid, config.LOC_WEIGHTS["narration"] * s, f"narration '{m.text}' at {m.loc.t_start:.1f}s"))
        return sorted(out)

    # ------------------------------------------------------------ main
    def ingest(self, meta: CaptureMeta, ex: Extraction) -> tuple[GraphDelta, LocationResult]:
        delta = GraphDelta()
        t = meta.sim_time
        st = self.store
        by = ("stub:" if ex.test_fixture else "") + ex.model
        rel = rel_to_project(self.info, meta.path)
        cap_ev = self._ev(meta, Loc(), f"{meta.kind} capture {Path(rel).name}", "deterministic")
        rooms = self.room_profiles(t)
        profiles = self.equip_profiles(t)
        from strata.resolve.entity import numnorm
        self._tag_norms = {numnorm(p.tag) for p in profiles if any(c.isdigit() for c in p.tag)}
        self._promote_visible_tags(ex.items, ex, profiles)
        signals = self._location_signals(meta, ex, rooms)
        loc = infer(signals)
        timed = self._timed_rooms(meta, ex, rooms) if meta.kind in ("video", "meeting") else []

        with st:
            cap = self._node(Node(
                id=f"cap:{meta.capture_id}", type=NodeType.capture, layer=Layer.observed, label=f"{meta.kind} {Path(rel).name}",
                props={"capture_id": meta.capture_id, "kind": meta.kind, "file": rel, "device_id": meta.device_id,
                       "location_hint": meta.location_hint, "hint_source": meta.hint_source, "note": meta.note,
                       "room_id": loc.room_id, "location_confidence": loc.confidence, "location_reasons": loc.reasons,
                       "location_disagreement": loc.disagreement, "extracted_by": by, "warnings": ex.warnings,
                       "sha256": sha256_file(meta.path), "duration_s": ex.duration_s,
                       "document": ex.document.model_dump(mode="json") if ex.document else None,
                       "location_evidence": loc.evidence_ids},
                valid_from=t, recorded_at=t, evidence_ids=[cap_ev]), t, delta)

            def room_at(ts: float | None) -> tuple[str | None, float, list[str]]:
                if timed and ts is not None:
                    prior = [x for x in timed if x[0] <= ts + 2.0]
                    if prior:
                        x = prior[-1]
                        return x[1], round(min(0.95, x[2]), 3), [x[3]]
                return loc.room_id, loc.confidence, loc.reasons

            # ---------------------------------------------------- items / slip lines
            items_by_frame: dict[float | None, list[tuple[str, Resolution]]] = {}
            po_number = None
            if ex.document and ex.document.po_number and ex.document.po_number.confidence >= config.MIN_FIELD_CONFIDENCE:
                po_number = ex.document.po_number.value
            po_lines = self._po_lines(t, po_number) if meta.kind in ("slip", "document") else []
            self._po_matched = bool(po_number and po_lines)
            for i, it in enumerate(ex.items, start=1):
                ts = it.loc.frame_ts
                rid, rconf, rwhy = room_at(ts)
                is_line = meta.kind in ("slip", "document") and (it.qty is not None or it.line_ref is not None)
                written = meta.kind in ("whiteboard", "document") and not is_line
                if written and not (it.tag and it.tag.value):
                    continue  # writing about equipment without a tag: covered by the mention / decision readings
                obs_id = f"obs:{meta.capture_id}#{'l' if is_line else 'i'}{i}"
                field_ev = {}
                for fname in ("tag", "serial", "manufacturer", "model", "equipment_type", "description", "state",
                              "damage", "qty", "received_qty", "uom", "line_ref"):
                    f = getattr(it, fname)
                    if f is not None and f.value:
                        field_ev[fname] = self._ev(meta, f.loc if (f.loc.bbox or f.loc.t_start is not None) else it.loc,
                                                   f"{fname}: {f.value}", by)
                attrs, attr_ev = {}, {}
                for a in it.attributes:
                    cv = canon_value(a.name, a.value, a.unit)
                    if cv is not None and a.confidence >= config.MIN_FIELD_CONFIDENCE:
                        k, v = cv
                        attrs[k] = v
                        attr_ev[k] = self._ev(meta, a.loc if a.loc.bbox else it.loc, f"{a.name}: {a.value}{(' ' + a.unit) if a.unit else ''}", by)
                item_ev = self._ev(meta, it.loc, (it.description.value if it.description else None) or "item", by) \
                    if (it.loc.bbox or it.loc.frame_ts is not None) else None
                evs = list(dict.fromkeys(([item_ev] if item_ev else []) + list(field_ev.values()) + list(attr_ev.values()))) or [cap_ev]
                val = lambda f: f.value if f is not None and f.value and f.confidence >= config.MIN_FIELD_CONFIDENCE else None
                damage = val(it.damage)
                if damage and damage.strip().lower() in ("none", "no", "no damage", "n/a", "undamaged"):
                    damage = None
                props = {"source": "slip_line" if is_line else "mention" if written else "item", "capture_id": meta.capture_id,
                         "capture_kind": meta.kind, "room_id": rid, "loc_conf": rconf, "loc_reasons": rwhy,
                         "tag": val(it.tag), "serial": val(it.serial), "manufacturer": val(it.manufacturer),
                         "model": val(it.model), "type": canon_type(val(it.equipment_type)), "description": val(it.description),
                         "attributes": attrs, "attr_ev": attr_ev, "field_ev": field_ev,
                         "state": (val(it.state) or "unknown").lower(), "damage": damage,
                         "damage_conf": it.damage.confidence if it.damage and damage else None,
                         "qty": to_float(val(it.qty)), "received_qty": to_float(val(it.received_qty)), "uom": val(it.uom), "line_ref": val(it.line_ref),
                         "frame_ts": ts, "bbox": it.loc.bbox, "po_number": po_number, "item_conf": it.confidence}
                mention = mention_from_item(it, room_prior=rid)
                identifying = any((mention.tag, mention.serial, mention.model, mention.manufacturer))
                props["identifying"] = identifying
                res = resolve(mention, profiles)
                if is_line:
                    pl, pl_score, pl_why = self._match_po_line(props, po_lines)
                    props.update({"po_line_id": pl, "po_line_score": pl_score, "po_line_reasons": pl_why})
                    if pl and res.outcome not in ("link",):
                        tags = (st.get_node(pl).props.get("tags") or []) if pl else []
                        cand = [p for p in profiles if p.tag in tags]
                        if len(cand) == 1:
                            from strata.schema import Candidate
                            res = Resolution("link" if pl_score >= config.LINK_THRESHOLD else "tentative",
                                             [Candidate(entity=cand[0].ref(), score=round(pl_score, 3),
                                                        reasons=[f"slip line matches {pl}, which is ordered for {cand[0].tag}"] + pl_why)],
                                             mention)
                props.update({"outcome": res.outcome, "entity_id": res.entity_id, "link_conf": res.confidence,
                              "candidates": [c.model_dump(mode="json") for c in res.candidates],
                              "mention": mention.label()})
                label = f"{'slip line' if is_line else 'seen'}: {mention.label()}"
                obs = self._node(Node(id=obs_id, type=NodeType.observation, layer=Layer.observed, label=label, props=props,
                                      valid_from=t, recorded_at=t, evidence_ids=evs), t, delta)
                self._edge(EdgeType.part_of, obs.id, cap.id, Layer.observed, t, [cap_ev], delta)
                if rid and not is_line:
                    self._edge(EdgeType.observed_at, obs.id, f"room:{rid}", Layer.observed, t, loc.evidence_ids or [cap_ev], delta, rconf)
                elif rid and is_line:
                    self._edge(EdgeType.observed_at, obs.id, f"room:{rid}", Layer.observed, t, loc.evidence_ids or [cap_ev], delta, rconf)
                if is_line and props.get("po_line_id"):
                    self._edge(EdgeType.same_as, obs.id, props["po_line_id"], Layer.observed, t, evs, delta, props["po_line_score"])
                if res.entity_id:
                    self._edge(EdgeType.depicts, obs.id, res.entity_id, Layer.observed, t, evs, delta, res.confidence,
                               {"outcome": res.outcome})
                    room_node = st.get_node(f"room:{rid}") if rid else None
                    if room_node and room_node.props.get("kind") in config.STAGING_ROOM_KINDS:
                        self._edge(EdgeType.stored_at, res.entity_id, room_node.id, Layer.observed, t, evs, delta,
                                   min(res.confidence, rconf), {"observation_id": obs.id}, extra=obs.id)
                    if props["serial"] and res.outcome == "link":
                        eqn = st.get_node(res.entity_id)
                        ser = list(dict.fromkeys((eqn.props.get("observed_serials") or []) + [props["serial"]]))
                        st.update_node_props(res.entity_id, {"observed_serials": ser})
                if identifying or is_line or res.outcome in ("link", "tentative", "ambiguous"):
                    st.record_link(meta.capture_id, obs.id, mention.label(), res.outcome, res.entity_id,
                                   res.top.score if res.top else None, props["candidates"])
                items_by_frame.setdefault(ts, []).append((obs.id, res))

            # ---------------------------------------------------- spoken / written mentions and decisions
            frame_list = sorted(k for k in items_by_frame if k is not None)
            seg_rooms = self._segment_rooms(ex, rooms)
            capture_role = None
            if meta.kind in ("voice", "meeting"):
                roles = {r for r in (role_in(sg.text) for sg in ex.segments) if r}
                capture_role = next(iter(roles)) if len(roles) == 1 and meta.kind == "voice" else None

            def segs_of(lo: Loc, text: str) -> set[int]:
                """Sentence(s) a mention / quote belongs to: the one that contains its words, nearest in time."""
                low = (text or "").lower()
                by_text = [i for i, sg in enumerate(ex.segments) if low and low in sg.text.lower()]
                by_time = set()
                if lo.t_start is not None:
                    for i, sg in enumerate(ex.segments):
                        if sg.t_start - 0.5 <= lo.t_start <= sg.t_end + 0.5 or \
                                (lo.t_end is not None and lo.t_start <= sg.t_start and lo.t_end >= sg.t_end):
                            by_time.add(i)
                if by_text and lo.t_start is not None:
                    near = min(by_text, key=lambda i: abs(ex.segments[i].t_start - lo.t_start))
                    return {near}
                return set(by_text[:1]) or by_time or {-1}

            def room_for(segs: set[int], lo: Loc) -> tuple[str | None, float]:
                if meta.kind == "video" and lo.t_start is not None:
                    r, c, _ = room_at(lo.t_start)
                    return r, c
                for i in sorted(segs):
                    if i in seg_rooms:
                        return seg_rooms[i]
                if meta.kind in ("voice", "meeting") and len(set(seg_rooms.values())) == 1:
                    return next(iter(seg_rooms.values()))
                return None, 0.0

            # 1) resolve every equipment mention and decision subject
            entries: list[dict] = []
            from strata.extract.models import XMention
            from strata.resolve.text import spelled_tag_spans
            have = {alnum(collapse_spelled(spoken_to_digits(m.text))) for m in ex.mentions}
            tag_al = {p.tag_alnum: p for p in profiles}
            for sg in ex.segments:  # a tag spelled out in blocks ("Q R X, M two, oh five") that the reader split up
                for span, al in spelled_tag_spans(sg.text, tag_al):
                    if al not in have:
                        have.add(al)
                        ex.mentions.append(XMention(text=span, kind="equipment", confidence=sg.confidence or 0.8,
                                                    loc=Loc(t_start=sg.t_start, t_end=sg.t_end)))
            for mn in ex.mentions:
                if mn.kind != "equipment" or mn.confidence < config.MIN_FIELD_CONFIDENCE or DEICTIC_RE.match(mn.text):
                    continue
                sg = segs_of(mn.loc, mn.text)
                rid, rc = room_for(sg, mn.loc)
                r = resolve(Mention(text=mn.text, room_prior=rid, confidence=mn.confidence), profiles)
                rhit = match_room_text(mn.text, rooms, strict=True)
                if r.outcome == "unmatched" and rhit and rhit[0][1] >= config.LINK_THRESHOLD:
                    continue  # it names a room, not equipment
                entries.append({"kind": "mention", "m": mn, "segs": sg, "room": rid, "room_conf": rc, "res": r})
            decisions = []
            for j, d in enumerate(ex.decisions, start=1):
                if d.confidence == 0.0 and d.action in config.UNSCORED_DECISION_ACTIONS and d.quote.strip() and any(
                        fuzz.partial_ratio(d.quote.lower(), sg.text.lower()) >= config.UNSCORED_DECISION_MATCH
                        for sg in ex.segments) and any(
                        resolve(Mention(text=sm), profiles).outcome in ("link", "tentative")
                        for sm in d.subject_mentions if not DEICTIC_RE.match(sm)):
                    d = d.model_copy(update={"confidence": config.UNSCORED_DECISION_CONF})  # unscored, not zero:
                    # the model gave no confidence but the transcript holds the quote and the item resolves
                if d.confidence < config.MIN_FIELD_CONFIDENCE * 0.8:
                    continue
                sg = segs_of(d.loc, d.quote)
                ts_ref = d.loc.frame_ts if d.loc.frame_ts is not None else d.loc.t_start
                rid_here = room_at(ts_ref)[0] if meta.kind == "video" else room_for(sg, d.loc)[0]
                subs = []
                for sm in (d.subject_mentions or ["this"]):
                    if DEICTIC_RE.match(sm) and (frame_list or items_by_frame or meta.kind not in ("voice", "meeting")):
                        subs.append({"deictic": True, **self._resolve_deictic(sm, ts_ref, items_by_frame, frame_list)})
                        continue
                    if DEICTIC_RE.match(sm):  # a pronoun in audio: resolved by co-reference below, never guessed
                        e = {"kind": "subject", "text": sm, "segs": sg, "pronoun": True, "override": False,
                             "res": Resolution("unmatched", [], Mention(text=sm))}
                        entries.append(e)
                        subs.append(e)
                        continue
                    r = resolve(Mention(text=sm, room_prior=rid_here, confidence=d.confidence), profiles)
                    e = {"kind": "subject", "text": sm, "segs": sg, "res": r,
                         "override": any(w in d.quote.lower() for w in config.OVERRIDE_WORDS)}
                    entries.append(e)
                    subs.append(e)
                decisions.append((j, d, sg, rid_here, subs))

            # 2) co-reference: an unresolved / ambiguous reference adopts the one entity that a firm reference in the
            #    same sentence (or, for a single-topic voice note, the whole note) resolved to, if that entity is
            #    among its own candidates. "the big Acme unit ... 7C" -> AB-7C; "the dented AHU ... 202-02".
            anchors: dict[int, set[str]] = {}
            for e in entries:
                r = e["res"]
                if r.outcome in ("link", "tentative") and r.top and r.top.score >= config.LINK_THRESHOLD - 0.06:
                    for sgi in e["segs"]:
                        anchors.setdefault(sgi, set()).add(r.entity_id)
            from strata.resolve.entity import _digit_runs
            for i, sg in enumerate(ex.segments):  # tag numbers spoken but not listed as mentions ("ache 201-03")
                for run in _digit_runs(collapse_spelled(spoken_to_digits(sg.text))):
                    if len(run) < 3:
                        continue
                    rr = resolve(Mention(text=run), profiles)
                    if rr.outcome == "link" or (rr.outcome == "tentative" and rr.top.score >= config.SCORE_TAG_SUFFIX
                                                and sum(c.score >= config.CANDIDATE_THRESHOLD for c in rr.candidates) == 1):
                        anchors.setdefault(i, set()).add(rr.entity_id)
            all_anchors = set().union(*anchors.values()) if anchors else set()
            prior_decided = {x.dst for x in st.edges(as_of=t, type=EdgeType.decided) if x.dst.startswith("eq:")}
            for e in entries:
                r = e["res"]
                if r.outcome == "link":
                    continue
                pool = set().union(*(anchors.get(i, set()) for i in e["segs"]))
                if not [a for a in pool if a in {c.entity.id for c in r.candidates}]:
                    pool = set().union(*(anchors.get(j, set()) for i in e["segs"] if i >= 0 for j in (i - 1, i + 1)))
                if e.get("override") and not [a for a in pool if a in {c.entity.id for c in r.candidates}]:
                    pool = prior_decided  # a retraction refers to something decided earlier
                if meta.kind == "voice" and len(all_anchors) == 1:
                    pool |= all_anchors  # single-topic voice note
                cand_ids = {c.entity.id for c in r.candidates}
                hit = [a for a in pool if a in cand_ids] if r.candidates else []
                if e.get("pronoun"):
                    near = set().union(*(anchors.get(j, set()) for i in e["segs"] for j in (i - 1, i, i + 1)))
                    hit = sorted(near) if len(near) == 1 else []
                if len(hit) != 1 and meta.kind == "voice" and len(all_anchors) == 1 and e["kind"] == "subject" \
                        and not TAG_STRICT_RE.search(e.get("text", "").upper()):
                    hit = list(all_anchors)  # "it" / "the side panel" in a one-item voice note
                if len(hit) == 1 and hit[0] != r.entity_id:
                    prof = next(p for p in profiles if p.node.id == hit[0])
                    base = next((c.score for c in r.candidates if c.entity.id == hit[0]), 0.0)
                    score = round(max(base, config.SCORE_COREF), 3)
                    from strata.schema import Candidate
                    cand = Candidate(entity=prof.ref(), score=score,
                                     reasons=["refers to the same item as a firm reference in the same sentence"
                                              if pool & anchors.get(next(iter(e['segs'])), set()) else
                                              "the only equipment identified in this recording"]
                                     + next((c.reasons for c in r.candidates if c.entity.id == hit[0]), []))
                    e["res"] = Resolution("tentative", [cand] + [c for c in r.candidates if c.entity.id != hit[0]],
                                          r.mention)

            # 3) mention observations: what was said about which equipment, where (voice evidence for where_is)
            for k, e in enumerate([x for x in entries if x["kind"] == "mention"], start=1):
                mn, r = e["m"], e["res"]
                obs_id = f"obs:{meta.capture_id}#m{k}"
                m_ev = self._ev(meta, mn.loc, mn.text, by)
                tag_like = bool(TAG_STRICT_RE.search(collapse_spelled(spoken_to_digits(mn.text)).upper()))
                props = {"source": "mention", "capture_id": meta.capture_id, "capture_kind": meta.kind,
                         "room_id": e["room"], "loc_conf": e["room_conf"], "mention": mn.text, "identifying": tag_like,
                         "outcome": r.outcome, "entity_id": r.entity_id, "link_conf": r.confidence,
                         "candidates": [c.model_dump(mode="json") for c in r.candidates], "state": "unknown",
                         "t_start": mn.loc.t_start, "t_end": mn.loc.t_end, "frame_ts": mn.loc.frame_ts,
                         "field_ev": {"mention": m_ev}, "attributes": {}}
                obs = self._node(Node(id=obs_id, type=NodeType.observation, layer=Layer.observed, label=f"said: {mn.text}",
                                      props=props, valid_from=t, recorded_at=t, evidence_ids=[m_ev]), t, delta)
                self._edge(EdgeType.part_of, obs.id, cap.id, Layer.observed, t, [cap_ev], delta)
                if e["room"]:
                    self._edge(EdgeType.observed_at, obs.id, f"room:{e['room']}", Layer.observed, t, [m_ev], delta, e["room_conf"])
                if r.entity_id:
                    self._edge(EdgeType.depicts, obs.id, r.entity_id, Layer.observed, t, [m_ev], delta, r.confidence,
                               {"outcome": r.outcome, "reasons": r.top.reasons[:3] if r.top else []})
                st.record_link(meta.capture_id, obs.id, mn.text, r.outcome, r.entity_id, r.top.score if r.top else None,
                               props["candidates"])

            # 4) decisions (statements with no intent are not decisions; their equipment is covered by mentions)
            for j, d, sg, rid_here, subs in decisions:
                to_room = to_conf = to_why = None
                if d.to_location:
                    hits = match_room_text(d.to_location, rooms)
                    if hits and hits[0][1] >= config.CANDIDATE_THRESHOLD:
                        to_room, to_conf, to_why = hits[0]
                action = classify_action(d.quote, d.action, to_room is not None)
                if action == "other":
                    continue
                dec_id = f"dec:{meta.capture_id}#d{j}"
                d_ev = self._ev(meta, d.loc, d.quote, by)
                subjects = []
                for e in subs:
                    if e.get("deictic"):
                        subjects.append({k: v for k, v in e.items() if k != "deictic"})
                        continue
                    r = e["res"]
                    subjects.append({"mention": e["text"], "outcome": r.outcome, "entity_id": r.entity_id,
                                     "confidence": r.confidence, "tag_like": bool(TAG_STRICT_RE.search(
                                         collapse_spelled(spoken_to_digits(e["text"])).upper())),
                                     "candidates": [c.model_dump(mode="json") for c in r.candidates]})
                    st.record_link(meta.capture_id, dec_id, e["text"], r.outcome, r.entity_id,
                                   r.top.score if r.top else None, subjects[-1]["candidates"])
                from_room = None
                if d.from_location:
                    hits = match_room_text(d.from_location, rooms)
                    from_room = hits[0][0] if hits and hits[0][1] >= config.CANDIDATE_THRESHOLD else None
                role = (d.speaker_role or "").strip().lower().replace(" ", "_") or \
                    next((ex.segments[i].speaker_role for i in sorted(sg) if i >= 0 and ex.segments[i].speaker_role), None) \
                    or capture_role
                role = role.strip().lower().replace(" ", "_") if role else None
                low_q = d.quote.lower()
                override = list(dict.fromkeys(d.override_words + [w for w in config.OVERRIDE_WORDS if w in low_q]
                                              + [w for w in config.KEEP_AS_DRAWN_WORDS if w in low_q]))
                conf = d.confidence if to_conf is None else min(d.confidence, to_conf)
                dec = self._node(Node(
                    id=dec_id, type=NodeType.decision, layer=Layer.decision, label=f"{action}: {d.quote[:80]}",
                    props={"action": action, "model_action": d.action, "quote": d.quote, "speaker_role": role,
                           "override_words": override, "subjects": subjects, "to_text": d.to_location,
                           "to_room": to_room, "to_room_conf": to_conf, "to_room_reason": to_why,
                           "from_text": d.from_location, "from_room": from_room, "confidence": round(conf, 3),
                           "t_start": d.loc.t_start, "t_end": d.loc.t_end, "frame_ts": d.loc.frame_ts,
                           "capture_id": meta.capture_id, "capture_kind": meta.kind, "said_in_room": rid_here,
                           "ev_id": d_ev},
                    valid_from=t, recorded_at=t, evidence_ids=[d_ev]), t, delta)
                self._edge(EdgeType.part_of, dec.id, cap.id, Layer.decision, t, [d_ev], delta)
                if role:
                    self._node(Node(id=f"role:{role}", type=NodeType.role, layer=Layer.decision, label=role,
                                    props={"role": role}, valid_from=None, recorded_at=t, evidence_ids=[d_ev]), t, delta)
                for s_ in subjects:
                    if s_.get("entity_id"):
                        self._edge(EdgeType.decided, dec.id, s_["entity_id"], Layer.decision, t, [d_ev], delta,
                                   min(conf, s_["confidence"] or conf))
                if to_room:
                    self._edge(EdgeType.decided, dec.id, f"room:{to_room}", Layer.decision, t, [d_ev], delta, conf,
                               {"role": "target"})
                apply_decision(st, st.get_node(dec.id), t, delta)
        return delta, loc

    def _segment_rooms(self, ex: Extraction, rooms: list[RoomProfile]) -> dict[int, tuple[str, float]]:
        """Room named inside each transcript segment (where the speaker says things are)."""
        out: dict[int, tuple[str, float]] = {}
        dec_targets = {(d.to_location or "").lower() for d in ex.decisions}
        dec_quotes = [d.quote.lower() for d in ex.decisions if d.to_location]
        for i, sg in enumerate(ex.segments):
            low = sg.text.lower()
            if any(q[:40] in low or low[:40] in q for q in dec_quotes if q):
                continue  # "move it to 302" says where it should go, not where it is
            cands = [m for m in ex.mentions if m.kind == "location" and m.text.lower() not in dec_targets
                     and m.text.lower() in low
                     and not re.search(rf"\b(?:to|into|onto|towards?)\s+(?:the\s+)?(?:\w+\s+){{0,2}}{re.escape(m.text.lower())}", low)]
            for m in cands:
                hits = match_room_text(m.text, rooms)
                if hits and hits[0][1] >= config.CANDIDATE_THRESHOLD:
                    out[i] = (hits[0][0], round(config.LOC_WEIGHTS["narration"] * hits[0][1], 3))
                    break
            if i not in out and not cands:
                # no location was listed for this sentence: a place phrase in it ("sits in the lay down")
                for ph in re.findall(r"\b(?:in|at|on|inside)\s+(?:the\s+)?((?:[\w-]+\s*){1,3})", low):
                    words = ph.split()
                    tries = [match_room_text(" ".join(words[:k]), rooms) for k in range(len(words), 0, -1)]
                    hits = max(tries, key=lambda h: h[0][1] if h else 0)
                    if hits and hits[0][1] >= 0.8 and (len(hits) == 1 or hits[0][1] - hits[1][1] >= 0.1):
                        out[i] = (hits[0][0], round(config.LOC_WEIGHTS["narration"] * hits[0][1] * 0.9, 3))
                        break
        return out

    def _resolve_deictic(self, sm: str, ts: float | None, items_by_frame: dict, frame_list: list[float]) -> dict:
        """'this one' -> the single resolved item on screen when the words were said."""
        if frame_list and ts is not None:
            before = [f for f in frame_list if f <= ts + 1e-6]
            key = before[-1] if before else frame_list[0]
            pool = items_by_frame.get(key, [])
        else:
            pool = [x for v in items_by_frame.values() for x in v]
        linked = {r.entity_id: (obs, r) for obs, r in pool if r.entity_id}
        if len(linked) == 1:
            eid, (obs, r) = next(iter(linked.items()))
            return {"mention": sm, "outcome": r.outcome, "entity_id": eid, "confidence": r.confidence, "via_observation": obs,
                    "candidates": [c.model_dump(mode="json") for c in r.candidates[:1]],
                    "reason": f"'{sm}' refers to the item on screen ({obs})"}
        cands = [c.model_dump(mode="json") for _, r in pool for c in r.candidates[:1] if r.entity_id]
        return {"mention": sm, "outcome": "ambiguous" if len(linked) > 1 else "unmatched", "entity_id": None,
                "confidence": 0.0, "candidates": cands,
                "reason": f"'{sm}' with {len(linked)} identified items in view"}

    # ------------------------------------------------------------ PO lines
    def _po_lines(self, t: datetime, po_number: str | None) -> list[Node]:
        lines = self.store.nodes(as_of=t, type=NodeType.po_line)
        if not po_number:
            return lines
        same = [n for n in lines if alnum(n.props.get("po_number")) == alnum(po_number)]
        if not same:
            from strata.resolve.text import fold
            same = [n for n in lines if fold(n.props.get("po_number")) == fold(po_number)]
        return same

    def _match_po_line(self, props: dict, lines: list[Node]) -> tuple[str | None, float, list[str]]:
        best = (None, 0.0, [])
        po_hit = getattr(self, "_po_matched", False)
        for n in lines:
            p = n.props
            s, why = 0.0, []
            line_conflict = bool(props.get("line_ref")) and str(p.get("line")) != re.sub(r"\D", "", str(props["line_ref"]))
            desc_sim = (fuzz.token_set_ratio((props.get("description") or "").lower(),
                                             " ".join(x for x in (p.get("description"), p.get("model")) if x).lower()) / 100
                        if props.get("description") and p.get("description") else None)
            if po_hit:
                # a single-line PO does not absorb a slip line that names a different line and different goods
                lone = len(lines) == 1 and not (line_conflict and desc_sim is not None and desc_sim < 0.5)
                s += 0.25 + (0.4 if lone else 0.0)
                why.append(f"slip names {p.get('po_number')}" + (" (single-line PO)" if len(lines) == 1 else ""))
            if props.get("line_ref") and str(p.get("line")) == re.sub(r"\D", "", str(props["line_ref"])):
                s += 0.45
                why.append(f"line number {props['line_ref']}")
            if props.get("tag") and any(alnum(props["tag"]) == alnum(tg) for tg in p.get("tags") or []):
                s += 0.5
                why.append(f"tag {props['tag']}")
            if props.get("model") and p.get("model") and alnum(props["model"]) == alnum(p["model"]):
                s += 0.4
                why.append(f"model {p['model']}")
            desc = " ".join(x for x in (props.get("description"), props.get("model")) if x)
            if desc and p.get("description"):
                r = fuzz.token_set_ratio(desc.lower(), " ".join(x for x in (p.get("description"), p.get("model"), p.get("manufacturer")) if x).lower()) / 100
                if r >= 0.6:
                    s += 0.35 * r
                    why.append(f"description {int(r*100)}% similar")
            s = min(1.0, s)
            if s > best[1]:
                best = (n.id, round(s, 3), why)
        if best[1] < config.CANDIDATE_THRESHOLD:
            return None, best[1], best[2]
        return best
