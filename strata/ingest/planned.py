"""Planned layer: planned/*.csv + drawings/*.svg -> graph. Idempotent.

Every node and edge carries Evidence: the CSV row it came from and, where the
drawing has it, the SVG element id.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from strata.graph.store import GraphStore
from strata.graph.util import sha256_file, short_hash, to_utc
from strata.ingest.project import ProjectInfo, read_csv
from strata.schema import Edge, EdgeType, Evidence, GraphDelta, Layer, Locator, Node, NodeType


def ev_id(source: str, locator: Locator, excerpt: str | None = None) -> str:
    return "ev_" + short_hash(source, locator.model_dump(exclude_none=True), excerpt or "")


def make_evidence(info: ProjectInfo, rel: str, kind: str, locator: Locator, excerpt: str | None,
                  extracted_by: str) -> Evidence:
    path = info.dir / rel if not Path(rel).is_absolute() else Path(rel)
    return Evidence(id=ev_id(rel, locator, excerpt), source=rel, source_kind=kind, sha256=sha256_file(path),
                    locator=locator, excerpt=excerpt, extracted_by=extracted_by)


def edge_id(t: EdgeType, src: str, dst: str, extra: str = "") -> str:
    return f"e:{t.value}:{short_hash(src, dst, extra, n=10)}"


def parse_attrs(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        v = json.loads(raw)
        return v if isinstance(v, dict) else {}
    except json.JSONDecodeError:
        return {}


def split_list(raw: str | None) -> list[str]:
    return [s.strip() for s in re.split(r"[;,]", raw or "") if s.strip()]


def to_num(v):
    try:
        f = float(str(v).replace(",", ""))
        return int(f) if f.is_integer() else f
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------ SVG

_TRANSLATE = re.compile(r"translate\(\s*([-\d.eE]+)[ ,]*([-\d.eE]+)?\s*\)")


def _num(v) -> float | None:
    try:
        return float(re.sub(r"[a-z%]+$", "", str(v)))
    except (TypeError, ValueError):
        return None


def _center(el: ET.Element) -> tuple[float, float] | None:
    a = el.attrib
    if _num(a.get("cx")) is not None and _num(a.get("cy")) is not None:
        return _num(a["cx"]), _num(a["cy"])
    if _num(a.get("x")) is not None and _num(a.get("y")) is not None:
        w, h = _num(a.get("width")) or 0, _num(a.get("height")) or 0
        return _num(a["x"]) + w / 2, _num(a["y"]) + h / 2
    if a.get("points"):
        pts = [float(p) for p in re.split(r"[ ,]+", a["points"].strip()) if p]
        xs, ys = pts[0::2], pts[1::2]
        if xs and ys:
            return sum(xs) / len(xs), sum(ys) / len(ys)
    for child in el:
        c = _center(child)
        if c:
            return c
    return None


@dataclass
class SvgIndex:
    sheet: str
    rel: str
    rooms: dict[str, dict] = field(default_factory=dict)  # room_id -> {element_id, xy}
    tags: dict[str, dict] = field(default_factory=dict)  # tag -> {element_id, xy}
    element_ids: set[str] = field(default_factory=set)


def parse_svg(path: Path, rel: str) -> SvgIndex:
    idx = SvgIndex(sheet=path.stem, rel=rel)
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError:
        return idx

    def walk(el: ET.Element, ox: float, oy: float):
        tr = el.attrib.get("transform", "")
        m = _TRANSLATE.search(tr)
        if m:
            ox += float(m.group(1))
            oy += float(m.group(2) or 0)
        eid = el.attrib.get("id")
        if eid:
            idx.element_ids.add(eid)
        c = None
        if "data-room" in el.attrib or "data-tag" in el.attrib:
            c = _center(el)
            xy = [round(ox + (c[0] if c else 0), 2), round(oy + (c[1] if c else 0), 2)] if (c or m) else None
            if "data-room" in el.attrib:
                idx.rooms[el.attrib["data-room"]] = {"element_id": eid, "xy": xy}
            if "data-tag" in el.attrib:
                idx.tags[el.attrib["data-tag"]] = {"element_id": eid, "xy": xy}
        for ch in el:
            walk(ch, ox, oy)

    walk(root, 0.0, 0.0)
    return idx


def load_drawings(info: ProjectInfo) -> dict[str, SvgIndex]:
    d = info.dir / "planned" / "drawings"
    out = {}
    if d.exists():
        for p in sorted(d.glob("*.svg")):
            out[p.stem] = parse_svg(p, str(p.relative_to(info.dir)))
    return out


# ------------------------------------------------------------------ loader


class PlannedLoader:
    def __init__(self, info: ProjectInfo, store: GraphStore):
        self.info = info
        self.store = store
        self.t0 = info.sim_start
        self.delta = GraphDelta()

    def _ev(self, rel: str, kind: str, locator: Locator, excerpt: str | None) -> str:
        return self.store.add_evidence(make_evidence(self.info, rel, kind, locator, excerpt, "csv" if kind == "csv" else "deterministic"))

    def _row_ev(self, csv_name: str, row_no: int, row: dict) -> str:
        rel = f"planned/{csv_name}"
        excerpt = ", ".join(f"{k}={v}" for k, v in row.items() if v not in (None, ""))
        return self._ev(rel, "csv", Locator(row=row_no), excerpt)

    def _node(self, **kw) -> Node:
        n = Node(layer=Layer.planned, recorded_at=kw.pop("recorded_at", self.t0), **kw)
        if self.store.add_node(n, sim_time=n.recorded_at):
            self.delta.nodes_added.append(n)
        return n

    def _edge(self, t: EdgeType, src: str, dst: str, evs: list[str], extra: str = "", **kw) -> Edge:
        e = Edge(id=edge_id(t, src, dst, extra), type=t, src=src, dst=dst, layer=Layer.planned,
                 recorded_at=kw.pop("recorded_at", self.t0), evidence_ids=evs, **kw)
        if self.store.add_edge(e, sim_time=e.recorded_at):
            self.delta.edges_added.append(e)
        return e

    def load(self) -> GraphDelta:
        info, P = self.info, self.info.dir / "planned"
        drawings = load_drawings(info)
        with self.store:
            pj_rel = "project.json"
            # The JSON project manifest is a single structured record; row 1 and
            # its top-level identity fields locate the supporting project facts.
            pj_ev = [self._ev(pj_rel, "json", Locator(row=1, column="id,name,timezone,sim_start,sim_end"),
                              f"project {info.id}: {info.name}")] if (info.dir / pj_rel).exists() else []
            proj = self._node(id=f"project:{info.id}", type=NodeType.project, label=info.name,
                              props={"timezone": info.timezone, "site_address": info.raw.get("site_address")},
                              evidence_ids=pj_ev)
            level_sheet = {}
            for lv in info.levels:
                lid = lv.get("id")
                if not lid:
                    continue
                level_sheet[lid] = Path(lv["drawing"]).stem if lv.get("drawing") else None
                self._node(id=f"level:{lid}", type=NodeType.level, label=lv.get("name") or lid,
                           props={"drawing": lv.get("drawing")}, evidence_ids=pj_ev)
                self._edge(EdgeType.located_in, f"level:{lid}", proj.id, pj_ev)

            # rooms ------------------------------------------------------------
            for i, r in read_csv(P / "rooms.csv"):
                rid = r.get("room_id")
                if not rid:
                    continue
                evs = [self._row_ev("rooms.csv", i, r)]
                sheet = (Path(r["drawing_sheet"]).stem if r.get("drawing_sheet") else None) or level_sheet.get(r.get("level_id"))
                svg = drawings.get(sheet) if sheet else None
                el = r.get("svg_element_id")
                if svg and el and (el in svg.element_ids):
                    evs.append(self._ev(svg.rel, "svg", Locator(svg_element_id=el), f"room {rid} on {sheet}"))
                xy = [to_num(r.get("x")), to_num(r.get("y"))]
                if None in xy:
                    xy = (svg.rooms.get(rid) or {}).get("xy") if svg else None
                lvl = r.get("level_id")
                if lvl and not self.store.has_node(f"level:{lvl}"):
                    self._node(id=f"level:{lvl}", type=NodeType.level, label=lvl, props={"drawing": sheet}, evidence_ids=evs[:1])
                    self._edge(EdgeType.located_in, f"level:{lvl}", proj.id, evs[:1])
                self._node(id=f"room:{rid}", type=NodeType.room, label=r.get("name") or rid, xy=xy,
                           props={"room_id": rid, "level_id": lvl, "name": r.get("name"), "kind": r.get("kind") or "room",
                                  "drawing_sheet": sheet, "svg_element_id": el}, evidence_ids=evs)
                if lvl:
                    self._edge(EdgeType.located_in, f"room:{rid}", f"level:{lvl}", evs[:1])

            # PO lines -----------------------------------------------------------
            po_rows = read_csv(P / "po_lines.csv")
            po_by_number: dict[str, list[str]] = {}
            for i, r in po_rows:
                po, ln = r.get("po_number"), r.get("line")
                if not po:
                    continue
                nid = f"po:{po}#{ln}"
                po_by_number.setdefault(po, []).append(nid)
                self._node(id=nid, type=NodeType.po_line, label=f"{po} line {ln}: {r.get('description', '')}".strip(),
                           props={"po_number": po, "line": ln, "vendor": r.get("vendor"), "description": r.get("description"),
                                  "manufacturer": r.get("manufacturer"), "model": r.get("model"), "qty": to_num(r.get("qty")),
                                  "uom": r.get("uom"), "tags": split_list(r.get("tags")),
                                  "required_on_site": r.get("required_on_site"), "status": r.get("status")},
                           evidence_ids=[self._row_ev("po_lines.csv", i, r)])

            # submittals (one node per revision; later revisions supersede earlier ones) -------
            subs: dict[str, list[tuple]] = {}
            for i, r in read_csv(P / "submittals.csv"):
                sid = r.get("submittal_id")
                if not sid:
                    continue
                date = to_utc(r.get("date"), info.timezone) if r.get("date") else None
                nid = f"sub:{sid}#r{r.get('rev') or '0'}"
                ev = self._row_ev("submittals.csv", i, r)
                rec = max(self.t0, date) if date else self.t0
                self._node(id=nid, type=NodeType.submittal, label=f"{sid} rev {r.get('rev')} ({r.get('status')})",
                           props={"submittal_id": sid, "tag": r.get("tag"), "rev": r.get("rev"), "status": r.get("status"),
                                  "date": r.get("date"), "attributes": parse_attrs(r.get("attributes_json"))},
                           valid_from=date, recorded_at=rec, evidence_ids=[ev])
                subs.setdefault(sid, []).append((date, nid, ev, rec, r.get("tag")))

            # schedule -----------------------------------------------------------
            sched_rows = read_csv(P / "schedule.csv")
            for i, r in sched_rows:
                aid = r.get("activity_id")
                if not aid:
                    continue
                ev = self._row_ev("schedule.csv", i, r)
                self._node(id=f"act:{aid}", type=NodeType.activity, label=r.get("name") or aid,
                           props={"activity_id": aid, "name": r.get("name"), "room_id": r.get("room_id"),
                                  "start": r.get("start"), "finish": r.get("finish"),
                                  "predecessors": split_list(r.get("predecessors")), "status": r.get("status")},
                           evidence_ids=[ev])
                if r.get("room_id") and self.store.has_node(f"room:{r['room_id']}"):
                    self._edge(EdgeType.located_in, f"act:{aid}", f"room:{r['room_id']}", [ev])
            for i, r in sched_rows:
                aid = r.get("activity_id")
                for p in split_list(r.get("predecessors")):
                    if self.store.has_node(f"act:{p}"):
                        self._edge(EdgeType.precedes, f"act:{p}", f"act:{aid}", [self._row_ev("schedule.csv", i, r)])

            # deliveries ---------------------------------------------------------
            for i, r in read_csv(P / "deliveries.csv"):
                did = r.get("delivery_id")
                if not did:
                    continue
                ev = self._row_ev("deliveries.csv", i, r)
                self._node(id=f"del:{did}", type=NodeType.delivery, label=f"Delivery {did} ({r.get('po_number')})",
                           props={"delivery_id": did, "po_number": r.get("po_number"), "expected_date": r.get("expected_date"),
                                  "gate": r.get("gate"), "status": r.get("status")}, evidence_ids=[ev])
                for pl in po_by_number.get(r.get("po_number") or "", []):
                    self._edge(EdgeType.delivered_on, pl, f"del:{did}", [ev])

            # equipment ----------------------------------------------------------
            for i, r in read_csv(P / "equipment.csv"):
                tag = r.get("tag")
                if not tag:
                    continue
                row_ev = self._row_ev("equipment.csv", i, r)
                rid = r.get("room_id")
                room = self.store.get_node(f"room:{rid}") if rid else None
                sheet = room.props.get("drawing_sheet") if room else None
                svg_hit, svg_ev = None, None
                for s in ([drawings[sheet]] if sheet in drawings else []) + list(drawings.values()):
                    if tag in s.tags:
                        svg_hit = s.tags[tag]
                        if svg_hit.get("element_id"):
                            svg_ev = self._ev(s.rel, "svg", Locator(svg_element_id=svg_hit["element_id"]),
                                              f"symbol {tag} on {s.sheet}")
                        break
                evs = [row_ev] + ([svg_ev] if svg_ev else [])
                xy = (svg_hit or {}).get("xy") or (room.xy if room else None)
                eq_id = f"eq:{tag}"
                self._node(id=eq_id, type=NodeType.equipment, label=tag, xy=xy,
                           props={"tag": tag, "type": r.get("type"), "manufacturer": r.get("manufacturer"),
                                  "model": r.get("model"), "attributes": parse_attrs(r.get("attributes_json")),
                                  "room_id": rid, "submittal_id": r.get("submittal_id"), "po_number": r.get("po_number"),
                                  "po_line": r.get("po_line"), "activity_id": r.get("activity_id"),
                                  "level_id": room.props.get("level_id") if room else None},
                           evidence_ids=evs)
                if room:
                    self._edge(EdgeType.specified_at, eq_id, room.id, evs)
                pl = f"po:{r.get('po_number')}#{r.get('po_line')}"
                if r.get("po_number") and self.store.has_node(pl):
                    self._edge(EdgeType.ordered_on, eq_id, pl, [row_ev])
                else:
                    # fall back to PO lines that list this tag
                    for _, pr in po_rows:
                        if tag in split_list(pr.get("tags")):
                            self._edge(EdgeType.ordered_on, eq_id, f"po:{pr['po_number']}#{pr['line']}", [row_ev])
                if r.get("activity_id") and self.store.has_node(f"act:{r['activity_id']}"):
                    self._edge(EdgeType.scheduled_in, eq_id, f"act:{r['activity_id']}", [row_ev])
                # approvals: all revisions of the submittal(s) for this tag, later revs invalidate earlier
                sids = {r.get("submittal_id")} | {sid for sid, revs in subs.items() if any(x[4] == tag for x in revs)}
                for sid in sorted(s for s in sids if s and s in subs):
                    revs = sorted(subs[sid], key=lambda x: (x[0] is not None, x[0]))
                    prev = None
                    for date, nid, ev, rec, _ in revs:
                        e = self._edge(EdgeType.approved_by, eq_id, nid, [ev], valid_from=date, recorded_at=rec)
                        if prev is not None and date is not None:
                            self.store.invalidate_edge(prev.id, date, nid, rec)
                        prev = e
        self.store.set_meta("planned_loaded", "1")
        return self.delta
