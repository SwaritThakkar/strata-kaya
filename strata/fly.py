"""Site Fly: a drone flight video, tagged frame by frame and diffed against the records.

Pipeline (Gemini free tier, minimal calls):
1. sample frames at 1 fps (ffmpeg)
2. pack 4 frames into one 2x2 grid image and read it with the existing photo extractor
   (one call per 4 s of video, cached by the grid's content hash like every capture)
3. split the grid read back into per-frame items / signs and cache the merged read by the
   video's content hash (`<sha>_flight-v1.json`): a second upload of the same bytes is instant
4. ingest it as a timed capture (signs give the room at each second), run the diff rules
5. tags = observations merged into time intervals, each with a verdict against the records:
   match | updates (the record is behind the site) | contradicts (a finding, with its ticket)

Flights never enter the eval manifests: they live in captures/flights/manifest.jsonl.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Callable

from strata import config
from strata.extract import video as vid
from strata.extract.models import Extraction, Loc, XFrame
from strata.extract.runner import Extractor, cache_file
from strata.graph.util import from_iso, iso, sha256_file
from strata.schema import EdgeType, EntityRef, FindingCode, NodeType, Party, ProofSpec, Severity, Ticket

FLIGHT_VERSION = "flight-v1"
FPS = 1
GRID = 2  # 2x2 frames per model call
CONTRADICTS = {FindingCode.wrong_location, FindingCode.spec_mismatch, FindingCode.install_before_approval,
               FindingCode.area_not_ready, FindingCode.damaged_on_arrival, FindingCode.done_against_rejected_change}
UPDATES = {FindingCode.decision_not_in_system, FindingCode.stale_record}
OPERATOR_ROLE = "drone_operator"
DEFAULT_OPERATOR = {"name": "Site drone operator", "role": OPERATOR_ROLE, "company": "Aerial survey crew (placeholder)",
                    "phone": "+91 00000 00000", "note": "Phone shown as text so the PM can call. Strata never dials or texts."}


# ------------------------------------------------------------------ files

def flights_dir(project_dir: Path) -> Path:
    return Path(project_dir) / "captures" / "flights"


def manifest(project_dir: Path) -> list[dict]:
    p = flights_dir(project_dir) / "manifest.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.exists() else []


def operator(project_dir: Path) -> dict:
    p = flights_dir(project_dir) / "operator.json"
    return {**DEFAULT_OPERATOR, **(json.loads(p.read_text()) if p.exists() else {})}


def manifest_row_for(project_dir: Path, sha: str) -> dict | None:
    for r in manifest(project_dir):
        f = Path(project_dir) / r["file"]
        if f.is_file() and (r.get("sha256") == sha or sha256_file(f) == sha):
            return r
    return None


# ------------------------------------------------------------------ frames and grids

def sample_frames(path: Path, out_dir: Path, fps: int = FPS) -> list[tuple[float, Path]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    done = out_dir / "frames.json"
    if done.exists():
        return [(t, out_dir / f) for t, f in json.loads(done.read_text())]
    for old in out_dir.glob("f_*.jpg"):
        old.unlink()
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg not found on PATH")
    # ffmpeg's fps filter emits output frame i from the middle of second i: t = (i + 0.5) / fps
    subprocess.run([exe, "-hide_banner", "-nostdin", "-y", "-i", str(path), "-vf", f"fps={fps}:start_time=0:round=near,"
                    f"setpts=PTS", "-q:v", "2", str(out_dir / "f_%03d.jpg")], capture_output=True, check=False)
    files = sorted(out_dir.glob("f_*.jpg"))
    frames = [(round((i + 0.5) / fps, 3), f) for i, f in enumerate(files)]
    done.write_text(json.dumps([(t, f.name) for t, f in frames]))
    return frames


def grid_image(frames: list[Path], out: Path) -> Path:
    from PIL import Image

    ims = [Image.open(f).convert("RGB") for f in frames]
    w, h = ims[0].size
    g = Image.new("RGB", (w * GRID, h * GRID), (0, 0, 0))
    for i, im in enumerate(ims):
        g.paste(im.resize((w, h)), ((i % GRID) * w, (i // GRID) * h))
    out.parent.mkdir(parents=True, exist_ok=True)
    g.save(out, "JPEG", quality=90)
    return out


ROOMISH = re.compile(r"\b(ROOM|HALL|YARD|LAYDOWN|GATE|DOCK)\b|^(L\d|SITE|WH)-", re.I)


def _alnum(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _cell_box(bbox: list[float] | None) -> tuple[int, list[float] | None]:
    """Grid bbox (0..1) -> (cell index, bbox inside that cell, 0..1)."""
    if not bbox:
        return -1, None
    cx, cy = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
    col, row = min(GRID - 1, int(cx * GRID)), min(GRID - 1, int(cy * GRID))
    f = lambda v, o: max(0.0, min(1.0, v * GRID - o))  # noqa: E731
    return row * GRID + col, [round(f(bbox[0], col), 4), round(f(bbox[1], row), 4),
                              round(f(bbox[2], col), 4), round(f(bbox[3], row), 4)]


def _relocate(loc: Loc, cell_ts: list[float]) -> tuple[int, Loc]:
    i, bb = _cell_box(loc.bbox)
    ts = cell_ts[i] if 0 <= i < len(cell_ts) else (cell_ts[0] if cell_ts else None)
    return i, Loc(bbox=bb, frame_ts=ts)


def split_grid(gx: Extraction, cell_ts: list[float], out: Extraction) -> None:
    """Move a grid read's items and texts onto the frame each one sits in. A tag read is placed by the cell its
    printed text sits in (the text boxes are tighter than the item boxes on a 2x2 grid)."""
    by_text = {}
    for tx in gx.texts:
        if tx.loc.bbox:
            by_text.setdefault(_alnum(tx.text), []).append(tx.loc.bbox)
    used: dict[str, int] = {}
    for it in gx.items:
        tag = it.tag.value if it.tag and it.tag.value else None
        if tag and (ROOMISH.search(tag) or tag.strip().isdigit()):
            continue  # a room sign (or its number) read as an item: the sign is in `texts` already
        if not any(f and f.value for f in (it.tag, it.manufacturer, it.model, it.serial)):
            continue  # nothing identifying: no tag to show and nothing to diff
        boxes = by_text.get(_alnum(tag or ""), [])
        if boxes:
            k = used.get(_alnum(tag), 0)
            if _cell_box(it.loc.bbox)[0] != _cell_box(boxes[min(k, len(boxes) - 1)])[0]:
                it.loc.bbox = boxes[min(k, len(boxes) - 1)]
            used[_alnum(tag)] = k + 1
        i, loc = _relocate(it.loc, cell_ts)
        if i >= len(cell_ts):
            continue
        if tag and loc.bbox and (loc.bbox[0] < 0.01 or loc.bbox[2] > 0.99):
            continue  # the plate is cut by the frame edge: a partial tag is not a reading of the tag
        it.loc = loc
        for f in (it.description, it.equipment_type, it.tag, it.manufacturer, it.model, it.serial, it.state, it.damage):
            if f:
                f.loc = _relocate(f.loc, cell_ts)[1] if f.loc.bbox else Loc(frame_ts=loc.frame_ts)
                f.loc.frame_ts = loc.frame_ts
        for a in it.attributes:
            a.loc = _relocate(a.loc, cell_ts)[1] if a.loc.bbox else Loc(frame_ts=loc.frame_ts)
            a.loc.frame_ts = loc.frame_ts
        out.items.append(it)
    for tx in gx.texts:
        i, loc = _relocate(tx.loc, cell_ts)
        if i >= len(cell_ts):
            continue
        tx.loc = loc
        out.texts.append(tx)
    out.warnings += gx.warnings


# ------------------------------------------------------------------ extraction (cached by content hash)

def cached_read(path: Path) -> Extraction | None:
    cf = cache_file(sha256_file(path), FLIGHT_VERSION)
    return Extraction.model_validate_json(cf.read_text()) if cf.exists() else None


def extract_flight(path: Path, extractor: Extractor,
                   progress: Callable[[int, int, Extraction], None] | None = None) -> tuple[Extraction, bool]:
    """(read, from_cache). Grid reads go through the shared photo extractor, so they are cached too."""
    sha = sha256_file(path)
    cf = cache_file(sha, FLIGHT_VERSION)
    if cf.exists():
        return Extraction.model_validate_json(cf.read_text()), True
    fdir = config.FRAMES_DIR / f"fly_{sha[:16]}"
    frames = sample_frames(path, fdir)
    merged = Extraction(kind="video", prompt_version=FLIGHT_VERSION, model="", source_sha256=sha,
                        duration_s=vid.duration(path))
    merged.frames = [XFrame(frame_ts=t, file=str(f), sha256=None) for t, f in frames]
    chunks = [frames[i:i + GRID * GRID] for i in range(0, len(frames), GRID * GRID)]
    models = set()
    for n, ch in enumerate(chunks, 1):
        g = grid_image([f for _, f in ch], fdir / f"grid_{n:03d}.jpg")
        gx = extractor.extract_file(g, "photo")
        models.add(gx.model)
        split_grid(gx, [t for t, _ in ch], merged)
        if progress:
            progress(n, len(chunks), merged)
    merged.model = "+".join(sorted(models)) or "none"
    if extractor.mode != "stub" and models and "cache" not in models:
        cf.parent.mkdir(parents=True, exist_ok=True)
        cf.write_text(merged.model_dump_json(indent=1))
    return merged, False


# ------------------------------------------------------------------ tags and verdicts

def _ticket_for(svc, finding_id: str) -> str | None:
    r = svc.store.conn.execute("SELECT id FROM loops WHERE finding_id=? ORDER BY opened_at LIMIT 1", (finding_id,)).fetchone()
    return r[0] if r else None


def _verdict_for(svc, eq_id: str, room_id: str | None, attrs: dict, findings) -> tuple[str, object | None]:
    best = None
    for f in findings:
        if not f.subject or f.subject.id != eq_id or f.resolved:
            continue
        loc = f.location.id.removeprefix("room:") if f.location else None
        if f.code == FindingCode.spec_mismatch:
            obs = (f.observed.values if f.observed else {}) or {}
            if obs and attrs and all(str(attrs.get(k)) == str(v) for k, v in obs.items() if k in attrs) \
                    and any(k in attrs for k in obs):
                return "contradicts", f
            continue
        if room_id and loc and loc != room_id:
            continue
        if f.code in CONTRADICTS:
            return "contradicts", f
        if f.code in UPDATES and best is None:
            best = f
    return ("updates", best) if best else ("match", None)


def build_tags(svc, capture_id: str, ex: Extraction, at: datetime) -> list[dict]:
    """Observations of this flight merged into time intervals, each with its verdict."""
    from strata.resolve.location import match_room_text

    st = svc.store
    findings = svc._findings_as_of(at)
    obs = [n for n in st.nodes(type=NodeType.observation) if n.props.get("capture_id") == capture_id]
    groups: dict[str, dict] = {}
    for o in sorted(obs, key=lambda n: n.props.get("frame_ts") or 0):
        p = o.props
        ts = p.get("frame_ts")
        if ts is None:
            continue
        dep = next(iter(st.edges(type=EdgeType.depicts, src=o.id)), None)
        eq = dep.dst if dep else None
        en = st.get_node(eq) if eq else None
        label = (en.props.get("tag") if en else None) or p.get("tag") or p.get("description") or p.get("type") or "item"
        key = f"eq:{eq}" if eq else f"raw:{label}"
        g = groups.setdefault(key, {"key": key, "kind": "equipment", "label": label, "entity_id": eq, "rooms": [],
                                    "attributes": {}, "boxes": [], "times": [], "evidence": [],
                                    "planned_room_id": svc._planned_room(eq) if eq else None})
        g["times"].append(ts)
        g["evidence"].append({"t": ts, "ids": list(o.evidence_ids)})
        if p.get("bbox"):
            g["boxes"].append({"t": ts, "bbox": p["bbox"]})
        if p.get("room_id") and p["room_id"] not in g["rooms"]:
            g["rooms"].append(p["room_id"])
        g["attributes"].update({k: v for k, v in (p.get("attributes") or {}).items()})
        g["state"] = p.get("state")
    rooms = svc.ingestor.room_profiles(at)
    for tx in ex.texts:
        if tx.role not in ("signage", "door_tag") or tx.loc.frame_ts is None:
            continue
        hit = match_room_text(tx.text, rooms, strict=True)[:1]
        if not hit:
            continue
        rid = hit[0][0]
        g = groups.setdefault(f"room:{rid}", {"key": f"room:{rid}", "kind": "sign", "label": tx.text.strip(),
                                              "entity_id": f"room:{rid}", "rooms": [rid], "attributes": {},
                                              "boxes": [], "times": [], "evidence": [], "planned_room_id": rid})
        g["times"].append(tx.loc.frame_ts)
        if len(tx.text.strip()) > len(g["label"]):
            g["label"] = tx.text.strip()  # the fullest reading of the sign
        if tx.loc.bbox:
            g["boxes"].append({"t": tx.loc.frame_ts, "bbox": tx.loc.bbox})
    out = []
    for g0 in groups.values():
        times = sorted(set(g0.pop("times")))
        runs, cur = [], [times[0]]
        for x in times[1:]:  # a gap of more than 2 s starts a new interval (the drone came back to it)
            if x - cur[-1] > 2.0 / FPS:
                runs.append(cur)
                cur = []
            cur.append(x)
        runs.append(cur)
        for k, run in enumerate(runs):
            g = {**g0, "key": g0["key"] + (f"#{k}" if k else ""), "t_start": round(run[0] - 0.5 / FPS, 3),
                 "t_end": round(run[-1] + 0.5 / FPS, 3),
                 "frames": len(run), "boxes": [b for b in g0["boxes"] if run[0] <= b["t"] <= run[-1]],
                 # each sighting is evidence: the flight video, the second and the box (Locator frame_ts + bbox)
                 "evidence_ids": list(dict.fromkeys(i for e in g0["evidence"] if run[0] <= e["t"] <= run[-1]
                                                    for i in e["ids"]))}
            g.pop("evidence", None)
            out.append(_judge(svc, g, findings))
    return sorted(out, key=lambda x: (x["t_start"], x["label"]))


def _judge(svc, g: dict, findings) -> dict:
    g["room_id"] = g["rooms"][-1] if g["rooms"] else None
    g["finding_id"] = g["ticket_id"] = g["finding_code"] = g["why"] = None
    if g["kind"] == "sign":
        g["verdict"], g["why"] = "match", f"Room sign for {g['room_id']}"
    elif not g["entity_id"]:
        g["verdict"], g["why"] = "unknown", "Not matched to any record"
    else:
        v, f = _verdict_for(svc, g["entity_id"], g["room_id"], g["attributes"], findings)
        g["verdict"] = v
        if f is not None:
            g.update(finding_id=f.id, finding_code=f.code.value, ticket_id=_ticket_for(svc, f.id), why=f.title)
        else:
            g["why"] = f"Seen in {g['room_id']}, as recorded" if g["room_id"] else "Matches the record"
    return g


# ------------------------------------------------------------------ service-side operations (run on the engine thread)

def _registry(svc) -> dict:
    raw = svc.store.get_meta("flights")
    return json.loads(raw) if raw else {}


def _save_registry(svc, reg: dict) -> None:
    svc.store.set_meta("flights", json.dumps(reg))


def flight_record(svc, path: Path, ex: Extraction, flight_id: str | None = None, sim_time: datetime | str | None = None,
                  title: str | None = None, from_cache: bool = False) -> dict:
    """Ingest a flight's read into the graph (idempotent) and return the flight with its tags."""
    sha = ex.source_sha256 or sha256_file(path)
    row = manifest_row_for(svc.project_dir, sha)
    flight_id = flight_id or (row or {}).get("flight_id") or f"fly_{sha[:12]}"
    t = svc._t(sim_time or (row or {}).get("sim_time")) or svc.now
    cid = flight_id
    if not svc.store.has_node(f"cap:{cid}"):
        svc._ingest(path, "video", t, (row or {}).get("device_id", "dev-drone-01"), None,
                    (row or {}).get("note") or "drone flight", capture_id=cid, ex=ex)
    cap = svc.store.get_node(f"cap:{cid}")
    at = cap.valid_from if cap and cap.valid_from else t
    tags = build_tags(svc, cid, ex, max(at, t))
    for x in tags:
        x["flight_id"] = flight_id
    reg = _registry(svc)
    rec = {"flight_id": flight_id, "title": (row or {}).get("title") or title or path.name, "file": str(path),
           "sha256": sha, "sim_time": iso(at), "duration_s": ex.duration_s, "frames": len(ex.frames),
           "from_cache": from_cache, "status": "done",
           "counts": {v: sum(1 for x in tags if x["verdict"] == v) for v in ("match", "updates", "contradicts", "unknown")}}
    reg[flight_id] = rec
    _save_registry(svc, reg)
    return {**rec, "tags": tags}


def list_flights(svc) -> list[dict]:
    reg = _registry(svc)
    out = []
    for r in manifest(svc.project_dir):
        if r["flight_id"] in reg:
            out.append(reg[r["flight_id"]])
        elif r.get("preload"):
            out.append({"flight_id": r["flight_id"], "title": r.get("title"), "file": str(svc.project_dir / r["file"]),
                        "sim_time": r.get("sim_time"), "status": "ready", "preload": True})
    out += [v for k, v in reg.items() if not any(k == r["flight_id"] for r in manifest(svc.project_dir))]
    return out


def video_path(svc, flight_id: str) -> Path | None:
    reg = _registry(svc)
    if flight_id in reg:
        return Path(reg[flight_id]["file"])
    r = next((r for r in manifest(svc.project_dir) if r["flight_id"] == flight_id), None)
    return (svc.project_dir / r["file"]) if r else None


def get_flight(svc, flight_id: str) -> dict | None:
    """A flight with its tags. A preloaded flight is ingested on first view (its read is cached)."""
    p = video_path(svc, flight_id)
    if p is None or not p.exists():
        return None
    ex = cached_read(p)
    if ex is None:
        rec = _registry(svc).get(flight_id)
        return {**rec, "tags": []} if rec else {"flight_id": flight_id, "status": "not_processed", "tags": []}
    return flight_record(svc, p, ex, flight_id=flight_id, from_cache=True)


def filter_tags(tags: list[dict], verdict: str | None = None, t_from: float | None = None,
                t_to: float | None = None) -> list[dict]:
    out = tags
    if verdict:
        want = set(verdict.split(","))
        out = [x for x in out if x["verdict"] in want]
    if t_from is not None:
        out = [x for x in out if x["t_end"] >= t_from]
    if t_to is not None:
        out = [x for x in out if x["t_start"] <= t_to]
    return out


def request_flight(svc, by_role: str = "project_manager", area: str | None = None, note: str | None = None,
                   sim_time: datetime | None = None) -> tuple[Ticket, dict]:
    """In-app request ticket to the drone operator. Nothing is sent outside the app."""
    from strata.graph.util import short_hash

    t = sim_time or svc.now
    n = svc.store.conn.execute("SELECT COUNT(*) FROM loops WHERE id LIKE 'tk_fly%'").fetchone()[0]
    tid = "tk_fly" + short_hash("flight_request", str(n), iso(t), area or "", n=10)
    where = area or "the whole site"
    text = f"Fly {where} and upload the video in Site Fly." + (f" {note}" if note else "")
    tk = Ticket(id=tid, kind="proof_request", source="flight", source_id=tid, title=f"Drone flight requested: {where}",
                body=text, room_id=area, doer=Party(role=OPERATOR_ROLE), accountable=by_role,
                verifier_role=by_role, proof=ProofSpec(kind="confirm", room_id=area, text=text),
                opened_at=t, updated_at=t, severity=Severity.info,
                subject=EntityRef(id=f"room:{area}", type=NodeType.room, label=area) if area else None)
    with svc.store:
        svc._open_ticket(tk, t)
        svc._ticket_event(tid, "assigned", by_role, "flight requested in the app", t)
        svc._ticket_notify(OPERATOR_ROLE, "ticket_assigned", tk, t, False)
    return tk, operator(svc.project_dir)


def parse_time(v: str | None) -> datetime | None:
    return from_iso(v) if v else None


# ------------------------------------------------------------------ envelopes (service facade)

def _tag_findings(svc, tags: list[dict]):
    ids = list(dict.fromkeys(x["finding_id"] for x in tags if x.get("finding_id")))
    return [f for f in (svc.store.get_finding(i) for i in ids) if f is not None]


def _summary(rec: dict) -> str:
    c = rec.get("counts") or {}
    tags = rec.get("tags") or []
    bad = [x for x in tags if x["verdict"] == "contradicts"]
    s = (f"Flight {rec['flight_id']}: {len(tags)} tag(s), {c.get('match', 0)} match, {c.get('updates', 0)} update the "
         f"record, {c.get('contradicts', 0)} contradict it")
    if bad:
        s += ": " + "; ".join(f"{x['why']} (ticket {x['ticket_id'] or 'none'})" for x in bad)
    return s + (" (read from the content-hash cache)" if rec.get("from_cache") else "") + "."


def ingest_flight(svc, file: str | Path, sim_time: datetime | None = None, title: str | None = None,
                  progress: Callable[[int, int, Extraction], None] | None = None, flight_id: str | None = None):
    t0 = svc._start()
    path = svc._resolve_path(file)
    if not path.exists():
        return svc._error("ingest_capture", t0, f"file not found: {path}")
    ex, cached = extract_flight(path, svc.extractor, progress)
    with svc._lock:
        rec = flight_record(svc, path, ex, flight_id=flight_id, sim_time=sim_time, title=title, from_cache=cached)
        return svc._env("ingest_capture", t0, summary=_summary(rec), findings=_tag_findings(svc, rec["tags"]),
                        timeline=[rec], needs_human=False)


def site_fly(svc, action: str, flight_id: str | None = None, verdict: str | None = None, t_from: float | None = None,
             t_to: float | None = None, area: str | None = None, note: str | None = None,
             by_role: str = "project_manager"):
    t0 = svc._start()
    with svc._lock:
        if action == "list":
            rows = list_flights(svc)
            return svc._env("site_fly", t0, summary=f"{len(rows)} flight(s): " + ", ".join(
                f"{r['flight_id']} ({r.get('status')})" for r in rows), timeline=rows, needs_human=False)
        if action == "get":
            if not flight_id:
                return svc._error("site_fly", t0, "ValueError: flight_id is required for action=get")
            rec = get_flight(svc, flight_id)
            if rec is None:
                return svc._error("site_fly", t0, f"Not found: flight {flight_id}")
            rec = {**rec, "tags": filter_tags(rec.get("tags") or [], verdict, t_from, t_to),
                   "operator": operator(svc.project_dir)}
            return svc._env("site_fly", t0, summary=_summary({**rec, "from_cache": False}),
                            findings=_tag_findings(svc, rec["tags"]), timeline=[rec], needs_human=False)
        if action == "request":
            tk, op = request_flight(svc, by_role=by_role, area=area, note=note)
            return svc._env("site_fly", t0, summary=(f"Flight requested in the app: ticket {tk.id} assigned to the "
                                                     f"drone operator. Operator phone (shown, never dialled): {op['phone']}."),
                            timeline=[{**tk.model_dump(mode="json"), "state": "assigned", "operator": op}],
                            needs_human=False)
    return svc._error("site_fly", t0, f"ValueError: unknown action '{action}' (list | get | request)")
