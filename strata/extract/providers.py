"""Extraction providers. Each one turns ONE file (image or audio) into an `Extraction`.

Video is decomposed by strata/extract/video.py into frames + audio first, so providers
only ever see images and audio.
"""

from __future__ import annotations

import io
import json
import mimetypes
import re
import time
from pathlib import Path
from typing import Protocol

from strata import config
from strata.extract.models import (
    Extraction, WAudio, WImage, XField, XItem, XText, Loc, wire_audio_to_extraction, wire_image_to_extraction,
)
from strata.extract.prompts import AUDIO_KINDS, prompt_for
from strata.graph.util import sha256_file


class ProviderError(RuntimeError):
    pass


class NeedsKeyError(ProviderError):
    pass


class RateLimited(ProviderError):
    def __init__(self, msg: str, retry_after: float | None = None):
        super().__init__(msg)
        self.retry_after = retry_after


class Provider(Protocol):
    name: str

    def model_for(self, kind: str) -> str: ...

    def extract(self, path: Path, kind: str, frame_ts: float | None = None) -> Extraction: ...


def _base_kind(kind: str) -> str:
    return "photo" if kind == "video" else kind


# ------------------------------------------------------------------ lenient JSON


def repair_json_text(text: str) -> str:
    """Strip code fences / prose around the object and close a truncated object or array.
    Truncation is cut back to the last complete element, so no partial value survives."""
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    start = t.find("{")
    if start < 0:
        return "{}"
    t = t[start:]
    stack, in_str, esc, last_safe = [], False, False, None
    for i, ch in enumerate(t):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "{[":
            stack.append("}" if ch == "{" else "]")
        elif ch in "}]":
            if stack:
                stack.pop()
            if not stack:
                return t[: i + 1]  # complete object; drop trailing text
            last_safe = (i + 1, list(stack))
        elif ch == "," and not in_str:
            last_safe = (i, list(stack))
    if last_safe is None:
        return "{}"
    cut, st = last_safe
    return t[:cut] + "".join(reversed(st))


def parse_lenient(schema, text: str):
    """Validate model JSON; on failure repair the text, then drop list entries that still fail validation."""
    try:
        return schema.model_validate_json(text)
    except ValueError:
        pass
    try:
        data = json.loads(repair_json_text(text))
    except json.JSONDecodeError:
        return None
    for _ in range(50):
        try:
            return schema.model_validate(data)
        except ValueError as e:
            errs = getattr(e, "errors", lambda: [])()
            if not errs:
                return None
            loc = errs[0]["loc"]
            # remove the innermost list element that contains the error
            idx = max((k for k, x in enumerate(loc) if isinstance(x, int)), default=None)
            if idx is None:
                return None
            node = data
            for key in loc[:idx]:
                node = node[key]
            del node[loc[idx]]
    return None


# ------------------------------------------------------------------ Gemini


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key: str | None = None, vision_model: str | None = None, audio_model: str | None = None):
        key = api_key or config.gemini_api_key()
        if not key:
            raise NeedsKeyError("GEMINI_API_KEY is not set")
        from google import genai  # imported lazily so tests never need it

        self._genai = genai
        self.client = genai.Client(api_key=key)
        self.vision_model = vision_model or config.VISION_MODEL
        self.audio_model = audio_model or config.AUDIO_MODEL
        self._last_call = 0.0

    def model_for(self, kind: str) -> str:
        return self.audio_model if kind in AUDIO_KINDS else self.vision_model

    def _throttle(self):
        gap = config.MIN_SECONDS_BETWEEN_CALLS - (time.monotonic() - self._last_call)
        if gap > 0:
            time.sleep(gap)
        self._last_call = time.monotonic()

    @staticmethod
    def _image_bytes(path: Path) -> tuple[bytes, str]:
        from PIL import Image, ImageOps

        img = Image.open(path)
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((1600, 1600))  # aspect preserved, so normalised boxes stay valid
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=90)
        return buf.getvalue(), "image/jpeg"

    def extract(self, path: Path, kind: str, frame_ts: float | None = None) -> Extraction:
        from google.genai import types, errors

        kind = _base_kind(kind)
        prompt, version = prompt_for(kind)
        audio = kind in AUDIO_KINDS
        model = self.model_for(kind)
        if audio:
            mime = mimetypes.guess_type(str(path))[0] or "audio/wav"
            if path.suffix.lower() == ".m4a":
                mime = "audio/mp4"
            data = path.read_bytes()
            schema = WAudio
        elif path.suffix.lower() == ".pdf":
            data, mime, schema = path.read_bytes(), "application/pdf", WImage
        else:
            (data, mime), schema = self._image_bytes(path), WImage
        part = types.Part.from_bytes(data=data, mime_type=mime)
        cfg = types.GenerateContentConfig(response_mime_type="application/json", response_schema=schema,
                                          temperature=0.0)
        self._throttle()
        t0 = time.monotonic()
        try:
            resp = self.client.models.generate_content(model=model, contents=[part, prompt], config=cfg)
        except errors.APIError as e:  # 429 / 503 are retryable
            if getattr(e, "code", None) in (429, 503):
                raise RateLimited(str(e)) from e
            raise ProviderError(f"gemini error {getattr(e, 'code', '')}: {e}") from e
        latency = int((time.monotonic() - t0) * 1000)
        parsed = resp.parsed if isinstance(resp.parsed, schema) else parse_lenient(schema, resp.text or "{}")
        if parsed is None:
            raise ProviderError("model returned JSON that could not be repaired")
        body = wire_audio_to_extraction(parsed) if audio else wire_image_to_extraction(parsed, frame_ts)
        um = resp.usage_metadata
        return Extraction(
            kind=kind, prompt_version=version, model=model, source_sha256=sha256_file(path),
            input_tokens=int(getattr(um, "prompt_token_count", 0) or 0),
            output_tokens=int(getattr(um, "candidates_token_count", 0) or 0), latency_ms=latency, **body,
        )


# ------------------------------------------------------------------ local fallback (offline)


class LocalProvider:
    """Best-effort offline extraction: rapidocr for image text, mlx-whisper for audio.
    Structure (items, decisions) is then derived by deterministic parsing in textparse.py."""

    name = "local"

    def __init__(self):
        self._ocr = None
        self.whisper_model = config.__dict__.get("LOCAL_WHISPER_MODEL", "mlx-community/whisper-base-mlx")

    def model_for(self, kind: str) -> str:
        return "mlx-whisper" if kind in AUDIO_KINDS else "rapidocr"

    def _ocr_engine(self):
        if self._ocr is None:
            try:
                from rapidocr_onnxruntime import RapidOCR
            except ImportError as e:
                raise NeedsKeyError("no GEMINI_API_KEY and rapidocr-onnxruntime is not installed "
                                    "(uv sync --extra local)") from e
            self._ocr = RapidOCR()
        return self._ocr

    def extract(self, path: Path, kind: str, frame_ts: float | None = None) -> Extraction:
        from strata.extract import textparse

        kind = _base_kind(kind)
        _, version = prompt_for(kind)
        t0 = time.monotonic()
        if kind in AUDIO_KINDS:
            try:
                import mlx_whisper
            except ImportError as e:
                raise NeedsKeyError("no GEMINI_API_KEY and mlx-whisper is not installed (uv sync --extra local)") from e
            res = mlx_whisper.transcribe(str(path), path_or_hf_repo=self.whisper_model)
            segs = [{"t_start": float(s["start"]), "t_end": float(s["end"]), "text": s["text"].strip(),
                     "confidence": max(0.0, min(1.0, 1.0 + float(s.get("avg_logprob", -0.3)) / 2))}
                    for s in res.get("segments", []) if s.get("text", "").strip()]
            ex = textparse.from_segments(kind, version, "mlx-whisper", sha256_file(path), segs)
        else:
            from PIL import Image

            w, h = Image.open(path).size
            result, _ = self._ocr_engine()(str(path))
            lines = []
            for box, text, score in result or []:
                xs, ys = [p[0] for p in box], [p[1] for p in box]
                bbox = [round(min(xs) / w, 4), round(min(ys) / h, 4), round(max(xs) / w, 4), round(max(ys) / h, 4)]
                lines.append({"text": text, "bbox": bbox, "confidence": float(score)})
            ex = textparse.from_ocr_lines(kind, version, "rapidocr", sha256_file(path), lines, frame_ts)
        ex.latency_ms = int((time.monotonic() - t0) * 1000)
        return ex


# ------------------------------------------------------------------ stub (tests only)


class StubProvider:
    """Returns hand-written fixture extractions. FOR TESTS ONLY: fixtures are marked test_fixture=true
    and are never written to the shared cache."""

    name = "stub"

    def __init__(self, fixtures_dir: str | Path | None = None):
        self.dir = Path(fixtures_dir or config.REPO_ROOT / "tests" / "fixtures" / "extractions")

    def model_for(self, kind: str) -> str:
        return "stub"

    def _find(self, path: Path) -> Path | None:
        sha = sha256_file(path)
        for cand in (self.dir / f"{sha}.json", *self.dir.rglob(f"{path.name}.json")):
            if cand.exists():
                return cand
        return None

    def extract(self, path: Path, kind: str, frame_ts: float | None = None) -> Extraction:
        kind = _base_kind(kind)
        _, version = prompt_for(kind)
        fx = self._find(path)
        sha = sha256_file(path)
        if fx is None:
            return Extraction(kind=kind, prompt_version=version, model="stub", source_sha256=sha,
                              warnings=[f"no stub fixture for {path.name}"], test_fixture=True)
        raw = json.loads(fx.read_text())
        raw.update({"kind": raw.get("kind", kind), "prompt_version": version, "model": "stub",
                    "source_sha256": sha, "test_fixture": True})
        return Extraction.model_validate(raw)
