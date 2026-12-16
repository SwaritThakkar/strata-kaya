"""Integrity checks for project bundles (CONTRACT section 4).

    uv run --group data python scripts/data/validate.py [alpha bravo ...]   (default: every project)

Checks referential integrity across the planned CSVs, the manifest and truth; that every manifest
file exists; that every svg_element_id exists in its sheet; that room x/y lies inside its polygon;
that every truth tag exists (or is null). Exit code 1 on any error.
"""

from __future__ import annotations

import csv
import json
import sys
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROJECTS = ROOT / "data" / "projects"

KINDS = {"photo", "nameplate", "slip", "voice", "meeting", "video", "whiteboard", "document"}
CODES = {"VERIFIED_MATCH", "WRONG_LOCATION", "DECISION_NOT_IN_SYSTEM", "SPEC_MISMATCH", "SHORT_SHIPMENT",
         "OVER_SHIPMENT", "DAMAGED_ON_ARRIVAL", "UNMATCHED_ITEM", "AMBIGUOUS_IDENTITY", "INSTALL_BEFORE_APPROVAL",
         "AREA_NOT_READY", "CONFLICTING_DECISIONS", "STALE_RECORD", "LOCATED"}
HEADERS = {
    "rooms.csv": ["room_id", "level_id", "name", "kind", "drawing_sheet", "svg_element_id", "x", "y"],
    "equipment.csv": ["tag", "type", "manufacturer", "model", "attributes_json", "room_id", "submittal_id", "po_number",
                      "po_line", "activity_id"],
    "po_lines.csv": ["po_number", "line", "vendor", "description", "manufacturer", "model", "qty", "uom", "tags",
                     "required_on_site", "status"],
    "submittals.csv": ["submittal_id", "tag", "rev", "status", "date", "attributes_json"],
    "schedule.csv": ["activity_id", "name", "room_id", "start", "finish", "predecessors", "status"],
    "deliveries.csv": ["delivery_id", "po_number", "expected_date", "gate", "status"],
}
ROOM_KINDS = {"room", "yard", "laydown", "warehouse", "gate"}
SUB_STATUS = {"approved", "approved_as_noted", "revise_resubmit", "pending"}
SCH_STATUS = {"not_started", "in_progress", "complete"}
DEL_STATUS = {"expected", "received", "partial"}
HINT_SRC = {"qr_door_tag", "ble_beacon", "user", None}
SVGNS = "{http://www.w3.org/2000/svg}"
MEDIA_EXT = {".jpg", ".jpeg", ".png", ".wav", ".m4a", ".mp4", ".pdf"}


class Report:
    def __init__(self, name: str):
        self.name, self.errors, self.warnings, self.ok = name, [], [], []

    def err(self, m: str) -> None:
        self.errors.append(m)

    def warn(self, m: str) -> None:
        self.warnings.append(m)

    def check(self, cond: bool, m: str) -> bool:
        if not cond:
            self.err(m)
        return cond


def read_csv(r: Report, path: Path) -> list[dict]:
    if not r.check(path.exists(), f"missing {path.name}"):
        return []
    with path.open(newline="") as f:
        rd = csv.DictReader(f)
        rows = list(rd)
        exp = HEADERS.get(path.name)
        if exp:
            r.check(rd.fieldnames == exp, f"{path.name}: header {rd.fieldnames} != {exp}")
    return rows


def point_in_poly(x: float, y: float, pts: list[tuple[float, float]]) -> bool:
    inside, n = False, len(pts)
    for i in range(n):
        (x1, y1), (x2, y2) = pts[i], pts[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def iso(r: Report, s: str, what: str) -> datetime | None:
    try:
        return datetime.fromisoformat(s)
    except Exception:  # noqa: BLE001
        r.err(f"{what}: bad ISO date {s!r}")
        return None


def validate(pdir: Path) -> Report:
    r = Report(pdir.name)
    pj_path = pdir / "project.json"
    if not r.check(pj_path.exists(), "missing project.json"):
        return r
    pj = json.loads(pj_path.read_text())
    for k in ("id", "name", "site_address", "timezone", "sim_start", "sim_end", "levels"):
        r.check(k in pj, f"project.json missing {k}")
    r.check(pj.get("id") == pdir.name, "project.json id != folder name")
    t0, t1 = iso(r, pj["sim_start"], "sim_start"), iso(r, pj["sim_end"], "sim_end")
    levels = {lv["id"]: lv for lv in pj["levels"]}
    sheets: dict[str, ET.Element] = {}
    for lv in pj["levels"]:
        dp = pdir / lv["drawing"]
        if r.check(dp.exists(), f"level {lv['id']}: drawing {lv['drawing']} missing"):
            sheets[dp.stem] = ET.parse(dp).getroot()

    P = pdir / "planned"
    rooms = read_csv(r, P / "rooms.csv")
    equip = read_csv(r, P / "equipment.csv")
    pos = read_csv(r, P / "po_lines.csv")
    subs = read_csv(r, P / "submittals.csv")
    sched = read_csv(r, P / "schedule.csv")
    dels = read_csv(r, P / "deliveries.csv")

    room_ids = {x["room_id"] for x in rooms}
    tags = {x["tag"] for x in equip}
    r.check(len(room_ids) == len(rooms), "duplicate room_id")
    r.check(len(tags) == len(equip), "duplicate equipment tag")

    # rooms vs drawings
    for rm in rooms:
        rid = rm["room_id"]
        r.check(rm["level_id"] in levels, f"room {rid}: unknown level {rm['level_id']}")
        r.check(rm["kind"] in ROOM_KINDS, f"room {rid}: bad kind {rm['kind']}")
        lvl = levels.get(rm["level_id"])
        if lvl:
            r.check(Path(lvl["drawing"]).stem == rm["drawing_sheet"], f"room {rid}: sheet {rm['drawing_sheet']} != level drawing")
        root = sheets.get(rm["drawing_sheet"])
        if not r.check(root is not None, f"room {rid}: sheet {rm['drawing_sheet']} not found"):
            continue
        el = next((e for e in root.iter() if e.get("id") == rm["svg_element_id"]), None)
        if not r.check(el is not None, f"room {rid}: svg element {rm['svg_element_id']} not in {rm['drawing_sheet']}.svg"):
            continue
        r.check(el.get("data-room") == rid, f"room {rid}: data-room={el.get('data-room')}")
        if el.tag == SVGNS + "polygon":
            pts = [tuple(map(float, p.split(","))) for p in el.get("points").split()]
        elif el.tag == SVGNS + "rect":
            x, y, w, h = (float(el.get(k)) for k in ("x", "y", "width", "height"))
            pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
        else:
            r.warn(f"room {rid}: element <{el.tag}> not checked for x/y")
            continue
        r.check(point_in_poly(float(rm["x"]), float(rm["y"]), pts), f"room {rid}: x/y ({rm['x']},{rm['y']}) outside polygon")
        vb = [float(v) for v in root.get("viewBox").split()]
        r.check(vb[0] <= float(rm["x"]) <= vb[0] + vb[2] and vb[1] <= float(rm["y"]) <= vb[1] + vb[3], f"room {rid}: x/y outside viewBox")

    # equipment
    sub_by_id = {s["submittal_id"]: s for s in subs}
    po_by_key = {(p["po_number"], p["line"]): p for p in pos}
    act_ids = {a["activity_id"] for a in sched}
    room_sheet = {x["room_id"]: x["drawing_sheet"] for x in rooms}
    for e in equip:
        t = e["tag"]
        r.check(e["room_id"] in room_ids, f"equipment {t}: room {e['room_id']} unknown")
        try:
            json.loads(e["attributes_json"])
        except Exception:  # noqa: BLE001
            r.err(f"equipment {t}: attributes_json not JSON")
        s = sub_by_id.get(e["submittal_id"])
        if r.check(s is not None, f"equipment {t}: submittal {e['submittal_id']} unknown"):
            r.check(s["tag"] == t, f"equipment {t}: submittal {s['submittal_id']} is for {s['tag']}")
        p = po_by_key.get((e["po_number"], e["po_line"]))
        if r.check(p is not None, f"equipment {t}: PO {e['po_number']}#{e['po_line']} unknown"):
            r.check(t in p["tags"].split(";"), f"equipment {t}: not listed in PO {e['po_number']}#{e['po_line']} tags")
            r.check(p["manufacturer"] == e["manufacturer"], f"equipment {t}: manufacturer differs from PO line")
        r.check(e["activity_id"] in act_ids, f"equipment {t}: activity {e['activity_id']} unknown")
        root = sheets.get(room_sheet.get(e["room_id"], ""))
        if root is not None:
            r.check(any(el.get("data-tag") == t for el in root.iter()), f"equipment {t}: no data-tag symbol on {room_sheet[e['room_id']]}.svg")
    for p in pos:
        for t in filter(None, p["tags"].split(";")):
            r.check(t in tags, f"PO {p['po_number']}#{p['line']}: tag {t} not in equipment")
        r.check(int(p["qty"]) > 0, f"PO {p['po_number']}#{p['line']}: qty")
    for s in subs:
        r.check(s["tag"] in tags, f"submittal {s['submittal_id']}: tag {s['tag']} unknown")
        r.check(s["status"] in SUB_STATUS, f"submittal {s['submittal_id']}: bad status {s['status']}")
        json.loads(s["attributes_json"])
    for a in sched:
        r.check(a["room_id"] in room_ids, f"activity {a['activity_id']}: room {a['room_id']} unknown")
        r.check(a["status"] in SCH_STATUS, f"activity {a['activity_id']}: bad status")
        for pr in filter(None, a["predecessors"].split(";")):
            r.check(pr in act_ids, f"activity {a['activity_id']}: predecessor {pr} unknown")
        r.check(a["start"] <= a["finish"], f"activity {a['activity_id']}: start after finish")
    po_numbers = {p["po_number"] for p in pos}
    for d in dels:
        r.check(d["po_number"] in po_numbers, f"delivery {d['delivery_id']}: PO {d['po_number']} unknown")
        r.check(d["gate"] in room_ids, f"delivery {d['delivery_id']}: gate {d['gate']} not a room")
        r.check(d["status"] in DEL_STATUS, f"delivery {d['delivery_id']}: bad status")

    # manifest
    mp = pdir / "captures" / "manifest.jsonl"
    caps: dict[str, dict] = {}
    if r.check(mp.exists(), "missing captures/manifest.jsonl"):
        prev = None
        for i, line in enumerate(mp.read_text().splitlines(), 1):
            c = json.loads(line)
            cid = c.get("capture_id")
            for k in ("capture_id", "sim_time", "kind", "file", "device_id", "location_hint", "hint_source", "note"):
                r.check(k in c, f"manifest line {i}: missing {k}")
            r.check(cid not in caps, f"manifest: duplicate {cid}")
            caps[cid] = c
            r.check(c["kind"] in KINDS, f"{cid}: bad kind {c['kind']}")
            t = iso(r, c["sim_time"], cid)
            if t and t0 and t1:
                r.check(t0 <= t <= t1, f"{cid}: sim_time outside sim window")
                r.check(prev is None or t >= prev, f"{cid}: manifest not in sim-time order")
                prev = t
            f = pdir / c["file"]
            r.check(c["file"].startswith("captures/"), f"{cid}: file not under captures/")
            if r.check(f.exists(), f"{cid}: file {c['file']} missing"):
                r.check(f.stat().st_size > 1000, f"{cid}: file {c['file']} is a placeholder")
            r.check(c["location_hint"] is None or c["location_hint"] in room_ids, f"{cid}: hint {c['location_hint']} unknown")
            r.check(c["hint_source"] in HINT_SRC, f"{cid}: bad hint_source")
            r.check((c["location_hint"] is None) == (c["hint_source"] is None), f"{cid}: hint/hint_source mismatch")
        r.check(len(caps) <= 40, f"{len(caps)} captures > 40")
        stray = [p.name for p in (pdir / "captures").rglob("*") if p.is_file() and p.name != "manifest.jsonl"
                 and p.relative_to(pdir / "captures").parts[0] != "demo"  # stage demo files, own manifest
                 and str(p.relative_to(pdir)) not in {c["file"] for c in caps.values()}]
        r.check(not stray, f"files in captures/ not in manifest: {stray}")
        bad_ext = [c["file"] for c in caps.values() if Path(c["file"]).suffix.lower() not in MEDIA_EXT]
        r.check(not bad_ext, f"unexpected media types: {bad_ext}")

    # truth
    T = pdir / "truth"
    room_ok = lambda x: x is None or x in room_ids  # noqa: E731
    tag_ok = lambda x: x is None or x in tags  # noqa: E731
    codes_seen: dict[str, int] = {}
    for line in (T / "expected_findings.jsonl").read_text().splitlines():
        f = json.loads(line)
        r.check(set(f) == {"capture_id", "code", "subject_tag", "location_room_id", "notes"}, f"finding keys {sorted(f)}")
        r.check(f["capture_id"] in caps, f"finding: capture {f['capture_id']} unknown")
        r.check(f["code"] in CODES, f"finding: bad code {f['code']}")
        r.check(tag_ok(f["subject_tag"]), f"finding {f['capture_id']}: tag {f['subject_tag']} unknown")
        r.check(room_ok(f["location_room_id"]), f"finding {f['capture_id']}: room {f['location_room_id']} unknown")
        if f["code"] == "UNMATCHED_ITEM":
            r.check(f["subject_tag"] is None, f"finding {f['capture_id']}: UNMATCHED must have null tag")
        codes_seen[f["code"]] = codes_seen.get(f["code"], 0) + 1
    for line in (T / "expected_links.jsonl").read_text().splitlines():
        l_ = json.loads(line)
        r.check(set(l_) == {"capture_id", "mention", "entity_tag"}, f"link keys {sorted(l_)}")
        r.check(l_["capture_id"] in caps, f"link: capture {l_['capture_id']} unknown")
        r.check(tag_ok(l_["entity_tag"]), f"link {l_['capture_id']}: tag {l_['entity_tag']} unknown")
    n_q = 0
    for line in (T / "expected_queries.jsonl").read_text().splitlines():
        q = json.loads(line)
        n_q += 1
        r.check(set(q) == {"query_tool", "args", "expected"}, f"query keys {sorted(q)}")
        a, e = q["args"], q["expected"]
        r.check(room_ok(a.get("room_id")), f"query: room {a.get('room_id')} unknown")
        if e.get("code") == "LOCATED":
            codes_seen["LOCATED"] = codes_seen.get("LOCATED", 0) + 1
        for k in ("room_id", "to_room_id", "from_room_id"):
            r.check(room_ok(e.get(k)), f"query expected {k}={e.get(k)} unknown")
        r.check(tag_ok(e.get("entity_tag")), f"query expected tag {e.get('entity_tag')} unknown")
        for k in ("history_room_ids",):
            for x in e.get(k, []):
                r.check(x in room_ids, f"query expected {k} {x} unknown")
        for k in ("candidate_tags", "subject_tags", "observed_equipment_tags"):
            for x in e.get(k, []):
                r.check(x in tags, f"query expected {k} {x} unknown")
        for x in e.get("evidence_capture_ids", []):
            r.check(x in caps, f"query evidence capture {x} unknown")
        for d in e.get("decisions", []):
            r.check(tag_ok(d.get("subject_tag")), f"decision tag {d.get('subject_tag')} unknown")
            r.check(room_ok(d.get("to_room_id")) and room_ok(d.get("from_room_id")), "decision room unknown")
            r.check(d.get("capture_id") in caps, f"decision capture {d.get('capture_id')} unknown")
    # sidecars must stay in truth/
    leaks = [p.name for p in (pdir / "captures").rglob("*.json")]
    r.check(not leaks, f"truth sidecars leaked into captures/: {leaks}")

    media = sum(p.stat().st_size for p in (pdir / "captures").rglob("*") if p.is_file())
    hints = sum(1 for c in caps.values() if c["location_hint"])
    r.ok += [f"{len(rooms)} rooms, {len(equip)} equipment, {len(pos)} PO lines, {len(subs)} submittals, "
             f"{len(sched)} activities, {len(dels)} deliveries, {len(sheets)} sheets",
             f"{len(caps)} captures ({hints} with location_hint = {100 * hints / max(1, len(caps)):.0f}%), media {media / 1e6:.1f} MB",
             f"truth: {sum(v for k, v in codes_seen.items() if k != 'LOCATED')} findings, {n_q} queries; codes "
             + ", ".join(f"{k}:{v}" for k, v in sorted(codes_seen.items()))]
    missing = CODES - set(codes_seen)
    if missing:
        r.warn(f"codes not covered: {sorted(missing)}")
    return r


def main() -> int:
    names = sys.argv[1:] or sorted(p.name for p in PROJECTS.iterdir() if (p / "project.json").exists())
    bad = 0
    for n in names:
        rep = validate(PROJECTS / n)
        status = "PASS" if not rep.errors else "FAIL"
        print(f"== {n}: {status}")
        for m in rep.ok:
            print("   ", m)
        for m in rep.warnings:
            print("   warn:", m)
        for m in rep.errors:
            print("   ERROR:", m)
        bad += bool(rep.errors)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
