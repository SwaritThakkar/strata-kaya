"""Project bundle reading (CONTRACT §4). Never touches truth/."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from strata.graph.util import to_utc


@dataclass
class ProjectInfo:
    dir: Path
    id: str
    name: str
    timezone: str
    sim_start: datetime
    sim_end: datetime | None
    levels: list[dict] = field(default_factory=list)
    raw: dict = field(default_factory=dict)


def load_project(project_dir: str | Path) -> ProjectInfo:
    d = Path(project_dir)
    pj = d / "project.json"
    raw = json.loads(pj.read_text()) if pj.exists() else {}
    tz = raw.get("timezone") or "UTC"
    start = to_utc(raw.get("sim_start"), tz) or to_utc("2000-01-01T00:00:00", tz)
    return ProjectInfo(
        dir=d, id=raw.get("id") or d.name, name=raw.get("name") or d.name, timezone=tz,
        sim_start=start, sim_end=to_utc(raw.get("sim_end"), tz), levels=raw.get("levels") or [], raw=raw,
    )


def read_csv(path: Path) -> list[tuple[int, dict]]:
    """Rows with their 1-based data row number. Missing file = no rows."""
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:
        return [(i, {k.strip(): (v.strip() if isinstance(v, str) else v) for k, v in row.items() if k})
                for i, row in enumerate(csv.DictReader(f), start=1)]


@dataclass
class ManifestEntry:
    capture_id: str
    sim_time: datetime
    kind: str | None
    file: str
    device_id: str | None
    location_hint: str | None
    hint_source: str | None
    note: str | None
    line: int


def read_manifest(info: ProjectInfo) -> list[ManifestEntry]:
    p = info.dir / "captures" / "manifest.jsonl"
    if not p.exists():
        return []
    out = []
    for i, line in enumerate(p.read_text().splitlines(), start=1):
        line = line.strip()
        if not line:
            continue
        r = json.loads(line)
        out.append(ManifestEntry(
            capture_id=r["capture_id"], sim_time=to_utc(r["sim_time"], info.timezone), kind=r.get("kind"),
            file=r["file"], device_id=r.get("device_id"), location_hint=r.get("location_hint"),
            hint_source=r.get("hint_source"), note=r.get("note"), line=i,
        ))
    out.sort(key=lambda e: (e.sim_time, e.line))
    return out


def capture_path(info: ProjectInfo, file: str) -> Path:
    """Manifest `file` is relative to captures/ (or to the project dir); absolute paths pass through."""
    p = Path(file)
    if p.is_absolute():
        return p
    for base in (info.dir / "captures", info.dir):
        if (base / p).exists():
            return base / p
    return info.dir / "captures" / p


def rel_to_project(info: ProjectInfo, path: Path) -> str:
    try:
        return str(path.resolve().relative_to(info.dir.resolve()))
    except ValueError:
        return str(path.resolve())
