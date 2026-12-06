"""Small shared helpers: ids, hashing, time normalisation."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from dateutil import parser as dtparser

_HASH_CACHE: dict[tuple[str, float, int], str] = {}


def sha256_file(path: str | Path) -> str:
    p = Path(path)
    st = p.stat()
    key = (str(p.resolve()), st.st_mtime, st.st_size)
    if key in _HASH_CACHE:
        return _HASH_CACHE[key]
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    _HASH_CACHE[key] = h.hexdigest()
    return _HASH_CACHE[key]


def short_hash(*parts: Any, n: int = 12) -> str:
    raw = json.dumps(parts, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()[:n]


def to_utc(dt: datetime | str | None, tz: str | None = None) -> datetime | None:
    """Parse/normalise to an aware UTC datetime. Naive values are read in `tz` (project tz)."""
    if dt is None or dt == "":
        return None
    if isinstance(dt, str):
        dt = dtparser.isoparse(dt) if "T" in dt or "-" in dt[:5] else dtparser.parse(dt)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo(tz) if tz else timezone.utc)
    return dt.astimezone(timezone.utc)


def iso(dt: datetime | None) -> str | None:
    """Canonical sortable string: UTC, microseconds, fixed width."""
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f+00:00")


def from_iso(s: str | None) -> datetime | None:
    if not s:
        return None
    return datetime.fromisoformat(s)


def source_kind_for(path: str | Path) -> str:
    ext = Path(path).suffix.lower()
    return {
        ".jpg": "image", ".jpeg": "image", ".png": "image", ".webp": "image", ".heic": "image",
        ".wav": "audio", ".m4a": "audio", ".mp3": "audio", ".aiff": "audio", ".aac": "audio", ".ogg": "audio",
        ".mp4": "video", ".mov": "video", ".m4v": "video", ".webm": "video",
        ".pdf": "pdf", ".csv": "csv", ".svg": "svg", ".json": "json", ".jsonl": "json",
    }.get(ext, "text")
