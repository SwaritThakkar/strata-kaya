"""Video / site walk decomposition with ffmpeg: keyframes (scene change, or 1 fps capped) + audio track."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from strata import config


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg not found on PATH")
    return exe


def probe(path: Path) -> dict:
    exe = shutil.which("ffprobe")
    if not exe:
        return {}
    out = subprocess.run([exe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                         capture_output=True, text=True)
    try:
        return json.loads(out.stdout or "{}")
    except json.JSONDecodeError:
        return {}


def duration(path: Path) -> float | None:
    info = probe(path)
    try:
        return float(info.get("format", {}).get("duration"))
    except (TypeError, ValueError):
        return None


def has_audio(path: Path) -> bool:
    return any(s.get("codec_type") == "audio" for s in probe(path).get("streams", []))


def has_video(path: Path) -> bool:
    return any(s.get("codec_type") == "video" for s in probe(path).get("streams", []))


def keyframes(path: Path, out_dir: Path) -> list[tuple[float, Path]]:
    """Scene-change keyframes (+ the first frame). Falls back to evenly spaced frames (<= 1 fps, max N)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    done = out_dir / "frames.json"
    if done.exists():
        return [(t, out_dir / f) for t, f in json.loads(done.read_text())]
    for old in out_dir.glob("*.jpg"):
        old.unlink()
    dur = duration(path) or 0.0
    proc = subprocess.run(
        [_ffmpeg(), "-hide_banner", "-nostdin", "-i", str(path), "-vf",
         f"select='eq(n,0)+gt(scene,{config.VIDEO_SCENE_THRESHOLD})',showinfo", "-vsync", "vfr", "-q:v", "3",
         str(out_dir / "sc_%03d.jpg")], capture_output=True, text=True)
    times = [float(m) for m in re.findall(r"pts_time:([\d.]+)", proc.stderr)]
    files = sorted(out_dir.glob("sc_*.jpg"))
    frames = list(zip(times, files)) if len(times) == len(files) else []
    if len(frames) < 2 or len(frames) > config.VIDEO_MAX_FRAMES:
        for f in out_dir.glob("*.jpg"):
            f.unlink()
        n = max(1, min(config.VIDEO_MAX_FRAMES, int(dur * config.VIDEO_FALLBACK_FPS) or 1))
        step = dur / n if dur else 1.0
        frames = []
        for i in range(n):
            t = round(i * step + step / 2 if dur else 0.0, 3)
            fp = out_dir / f"fx_{i:03d}.jpg"
            subprocess.run([_ffmpeg(), "-hide_banner", "-nostdin", "-y", "-ss", f"{t}", "-i", str(path),
                            "-frames:v", "1", "-q:v", "3", str(fp)], capture_output=True)
            if fp.exists():
                frames.append((t, fp))
    frames = [(round(t, 3), f) for t, f in frames]
    done.write_text(json.dumps([(t, f.name) for t, f in frames]))
    return frames


def extract_audio(path: Path, out: Path) -> Path | None:
    if not has_audio(path):
        return None
    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([_ffmpeg(), "-hide_banner", "-nostdin", "-y", "-i", str(path), "-vn", "-ac", "1", "-ar", "16000",
                    str(out)], capture_output=True)
    return out if out.exists() else None


def frame_at(frames: list[float], t: float | None) -> float | None:
    """The keyframe on screen at time t: the last frame at or before t (else the first)."""
    if not frames or t is None:
        return frames[0] if frames else None
    before = [f for f in frames if f <= t + 1e-6]
    return max(before) if before else min(frames)
