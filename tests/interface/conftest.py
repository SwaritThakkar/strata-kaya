"""Fixtures for interface tests: a throwaway project bundle served by the stub engine."""

from __future__ import annotations

import json
import struct
import wave
from pathlib import Path

import pytest


def _write_project(root: Path) -> Path:
    p = root / "demo"
    (p / "planned" / "drawings").mkdir(parents=True)
    (p / "captures").mkdir()
    (p / "project.json").write_text(json.dumps({
        "id": "demo", "name": "Demo site", "timezone": "America/New_York",
        "sim_start": "2026-11-02T07:00:00-05:00", "sim_end": "2026-11-06T17:00:00-05:00",
        "levels": [{"id": "L1", "name": "Level 1", "drawing": "M-101"}],
    }))
    (p / "planned" / "rooms.csv").write_text("room_id,level_id,name\nR-101,L1,Room 101\nR-102,L1,Room 102\n")
    (p / "planned" / "equipment.csv").write_text("tag,type\nEQ-9,chiller\n")
    (p / "planned" / "drawings" / "M-101.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"><rect id="r101" data-room="R-101"/></svg>')
    (p / "captures" / "photo1.jpg").write_bytes(b"\xff\xd8\xff" + b"0" * 500)
    with wave.open(str(p / "captures" / "note1.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)
        w.writeframes(struct.pack("<h", 0) * 8000)
    rows = [
        {"capture_id": f"c{i}", "sim_time": f"2026-11-0{2 + i // 3}T{8 + i % 3:02d}:00:00-05:00",
         "kind": "photo", "file": "captures/photo1.jpg", "device_id": "dev_1", "location_hint": None,
         "hint_source": None, "note": None}
        for i in range(6)
    ]
    (p / "captures" / "manifest.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    return p


@pytest.fixture()
def project(tmp_path, monkeypatch) -> Path:
    """Fresh projects dir + fresh engine cache per test (stub engine)."""
    root = tmp_path / "projects"
    root.mkdir()
    p = _write_project(root)
    monkeypatch.setenv("STRATA_STUB", "1")
    monkeypatch.setenv("STRATA_PROJECTS_DIR", str(root))
    monkeypatch.delenv("STRATA_PROJECT", raising=False)
    from strata.mcp_server import reset_runtimes

    reset_runtimes()
    yield p
    reset_runtimes()


@pytest.fixture()
def anyio_backend():
    return "asyncio"
