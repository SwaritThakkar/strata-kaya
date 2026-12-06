"""Export real engine output for the story page.

Run from the repo root:  uv run python web/src/story/data/export.py
Writes web/public/story/story.json from a fresh replay of project alpha (cached extractions only).
"""
from __future__ import annotations

import json
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))

from strata.service import Strata  # noqa: E402

OUT = ROOT / "web/public/story/story.json"


def main() -> None:
    proj = ROOT / "data/projects/alpha"
    with tempfile.TemporaryDirectory() as tmp:
        s = Strata(proj, db_path=Path(tmp) / "alpha.db", provider="cache")
        planned = s.load_planned()
        rep = s.replay()
        info = s.info
        start = info.sim_start
        last = s.site_snapshot((start + timedelta(days=9)).replace(hour=23, minute=59)).snapshot
        room_level = {n.id.split(":", 1)[1]: n.props.get("level_id") for n in last.nodes if n.type.value == "Room"}
        rooms = [{"id": n.id.split(":", 1)[1], "label": n.label, "level": n.props.get("level_id"), "xy": n.xy,
                  "kind": n.props.get("kind")} for n in last.nodes if n.type.value == "Room"]
        equipment = [{"tag": n.label, "level": n.props.get("level_id") or room_level.get(n.props.get("room_id")),
                      "room": n.props.get("room_id"), "xy": n.xy, "type": n.props.get("type")}
                     for n in last.nodes if n.type.value == "Equipment"]
        by_id = {n.id: n for n in last.nodes}
        caps: dict[str, dict] = {}
        for n in last.nodes:
            if n.type.value == "Capture":
                cid = n.id.split(":", 1)[1]
                caps[cid] = {"id": cid, "label": n.label, "room": n.props.get("room_id"), "tags": [], "decided": [],
                             "decided_rooms": [],
                             "obs": 0, "evidence": []}
        for e in last.edges:
            src = by_id.get(e.src)
            if src is None:
                continue
            cid = e.src.split(":", 1)[1].split("#")[0]
            if cid not in caps:
                continue
            if e.type.value == "DEPICTS" and e.dst.startswith("eq:"):
                caps[cid]["tags"].append(e.dst[3:])
            if e.type.value == "DECIDED" and e.dst.startswith("eq:"):
                caps[cid]["decided"].append(e.dst[3:])
            if e.type.value == "DECIDED" and e.dst.startswith("room:"):
                caps[cid]["decided_rooms"].append(e.dst[5:])
        for n in last.nodes:
            if n.type.value in ("Observation", "Decision"):
                cid = n.id.split(":", 1)[1].split("#")[0]
                if cid in caps:
                    caps[cid]["obs"] += 1
                    for ev in s.store.evidence_many(n.evidence_ids):
                        if ev.source.startswith("captures/") and (ev.locator.bbox or ev.locator.t_start is not None):
                            caps[cid]["evidence"].append({"id": ev.id, "source": ev.source, "kind": ev.source_kind,
                                                          "bbox": ev.locator.bbox, "t": [ev.locator.t_start, ev.locator.t_end],
                                                          "frame_ts": ev.locator.frame_ts, "excerpt": ev.excerpt,
                                                          "by": ev.extracted_by, "node": n.label})
        for c in caps.values():
            c["tags"] = sorted(set(c["tags"]))
            c["decided"] = sorted(set(c["decided"]))
            c["decided_rooms"] = sorted(set(c["decided_rooms"]))
            seen = set()
            c["evidence"] = [x for x in c["evidence"] if not (x["id"] in seen or seen.add(x["id"]))][: (80 if c["label"].startswith("video") else 12)]
        days = []
        for d in range(10):
            t = (start + timedelta(days=d)).replace(hour=23, minute=59)
            env = s.site_snapshot(t)
            snap = env.snapshot
            layers: dict[str, int] = {}
            for n in snap.nodes:
                layers[n.layer.value] = layers.get(n.layer.value, 0) + 1
            codes: dict[str, int] = {}
            for f in env.findings:
                if not f.resolved:
                    codes[f.code.value] = codes.get(f.code.value, 0) + 1
            days.append({"day": d + 1, "as_of": t.isoformat(), "nodes": len(snap.nodes), "edges": len(snap.edges),
                         "layers": layers, "findings": codes})
        # the star finding, as a full envelope
        star = None
        for f in s.store.findings(states=("active",)):
            if f.code.value == "DECISION_NOT_IN_SYSTEM" and f.subject and "CH-4B" in f.subject.label:
                star = s.explain_finding(f.id)
                break
        if star is None:
            for f in s.store.findings(states=("active",)):
                if f.code.value == "DECISION_NOT_IN_SYSTEM":
                    star = s.explain_finding(f.id)
                    break
        where = s.where_is("CH-4B")
        manifest = [json.loads(line) for line in (proj / "captures/manifest.jsonl").read_text().splitlines() if line.strip()]
        out = {
            "exported_at": datetime.now().isoformat(timespec="seconds"),
            "project": json.loads(planned.model_dump_json(include={"project_id", "summary"})),
            "replay_summary": rep.summary,
            "days": days,
            "levels": info.levels,
            "rooms": rooms,
            "equipment": equipment,
            "captures": [caps[m["capture_id"]] | {"t": m["sim_time"], "kind": m["kind"], "file": m["file"],
                                                  "hint": m["location_hint"]} for m in manifest if m["capture_id"] in caps],
            "star": json.loads(star.model_dump_json()) if star else None,
            "where_ch4b": json.loads(where.model_dump_json()),
        }
        labels = {
            "alpha": "Alpha, the project the rules were tuned on",
            "bravo": "Bravo, held out, first contact before any fixes",
            "bravo_after_fixes": "Bravo, held out, after general fixes",
        }
        for name, label in labels.items():
            rpt = ROOT / f"eval/reports/{name}.json"
            if rpt.exists():
                report = json.loads(rpt.read_text()) | {"label": label}
                (OUT.parent / f"eval-{name}.json").write_text(json.dumps(report))
        OUT.write_text(json.dumps(out, indent=None, default=str))
        print("wrote", OUT, OUT.stat().st_size, "bytes;", rep.summary)
        s.close()


if __name__ == "__main__":
    main()
