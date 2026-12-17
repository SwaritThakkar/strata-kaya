"""Extraction runner: content-hash cache, provider chain, rate-limit backoff, telemetry.

provider:
  auto   = cache, then Gemini if a key is set, else the local offline fallback
  gemini = cache, then Gemini (error if no key)
  cache  = cache only (missing files give an empty extraction with a warning)
  local  = offline fallback only (rapidocr / mlx-whisper)
  stub   = hand-written test fixtures only (never cached)
"""

from __future__ import annotations

import json
import locale
import time
from pathlib import Path

from strata import config
from strata.extract import textparse, video
from strata.extract.timefix import normalize_times
from strata.extract.slipparse import rebuild_lines
from strata.extract.models import Extraction, Loc, XFrame
from strata.extract.prompts import AUDIO_KINDS
from strata.extract.providers import (
    GeminiProvider, LocalProvider, NeedsKeyError, ProviderError, RateLimited, StubProvider,
)
from strata.graph.util import sha256_file
from strata.schema import ModelUsage


class UsageTracker:
    def __init__(self):
        self.models: dict[str, ModelUsage] = {}
        self.latency_ms = 0

    def record(self, ex: Extraction, cache_hit: bool):
        m = self.models.setdefault(ex.model, ModelUsage(model=ex.model))
        if cache_hit:
            m.cache_hits += 1
            return
        m.calls += 1
        m.input_tokens += ex.input_tokens
        m.output_tokens += ex.output_tokens
        m.usd = round(m.usd + config.price(ex.model, ex.input_tokens, ex.output_tokens, audio=ex.kind in AUDIO_KINDS), 6)
        self.latency_ms += ex.latency_ms

    def snapshot(self) -> list[ModelUsage]:
        return [m.model_copy() for m in self.models.values()]

    def reset(self):
        self.models.clear()
        self.latency_ms = 0


def cache_file(sha: str, version: str, base: Path | None = None) -> Path:
    return (base or config.EXTRACT_CACHE_DIR) / f"{sha}_{version}.json"


def read_cached_extraction(path: Path) -> Extraction:
    data = path.read_bytes()
    try:
        payload = data.decode("utf-8")
    except UnicodeDecodeError:
        payload = data.decode(locale.getencoding())  # caches written before UTF-8 was explicit
    return Extraction.model_validate_json(payload)


class Extractor:
    def __init__(self, provider: str = "auto", fixtures_dir: str | Path | None = None):
        self.mode = provider
        self.usage = UsageTracker()
        self._gemini: GeminiProvider | None = None
        self._local: LocalProvider | None = None
        self._stub = StubProvider(fixtures_dir) if provider == "stub" else None

    # -------------------------------------------------------------- providers
    def _gemini_p(self) -> GeminiProvider | None:
        if self._gemini is None and config.gemini_api_key():
            self._gemini = GeminiProvider()
        return self._gemini

    def _local_p(self) -> LocalProvider:
        if self._local is None:
            self._local = LocalProvider()
        return self._local

    def describe(self) -> str:
        if self.mode == "auto":
            return "auto(cache→gemini)" if config.gemini_api_key() else "auto(cache→local)"
        return self.mode

    # -------------------------------------------------------------- single file
    def _call_with_backoff(self, fn, *a):
        delay = config.BACKOFF_BASE_SECONDS
        for attempt in range(config.MAX_RETRIES):
            try:
                return fn(*a)
            except RateLimited as e:
                if attempt == config.MAX_RETRIES - 1:
                    raise
                time.sleep(e.retry_after or delay)
                delay *= 2
        raise ProviderError("unreachable")

    def extract_file(self, path: Path, kind: str, frame_ts: float | None = None) -> Extraction:
        version = config.PROMPT_VERSIONS[kind]
        sha = sha256_file(path)
        if self.mode == "stub":
            ex = self._stub.extract(path, kind, frame_ts)
            self.usage.record(ex, cache_hit=False)
            return ex
        if self.mode in ("auto", "gemini", "cache"):
            cf = cache_file(sha, version)
            if cf.exists():
                ex = read_cached_extraction(cf)
                self.usage.record(ex, cache_hit=True)
                return self._with_frame_ts(ex, frame_ts)
            if self.mode == "cache":
                return Extraction(kind=kind, prompt_version=version, model="cache", source_sha256=sha,
                                  warnings=["not in extraction cache"])
            g = self._gemini_p()
            if g is not None:
                try:
                    ex = self._call_with_backoff(g.extract, path, kind, frame_ts)
                except (ProviderError, ValueError) as err:
                    if kind in ("ocr",) or kind in AUDIO_KINDS or path.suffix.lower() == ".pdf":
                        raise
                    ex = self._transcription_fallback(path, kind, frame_ts, str(err))
                cf.parent.mkdir(parents=True, exist_ok=True)
                cf.write_text(ex.model_dump_json(indent=1), encoding="utf-8")
                self.usage.record(ex, cache_hit=False)
                return ex
            if self.mode == "gemini":
                raise NeedsKeyError("provider=gemini but GEMINI_API_KEY is not set")
        # local fallback (separate cache so it never masquerades as a model read)
        lf = cache_file(sha, version, config.LOCAL_EXTRACT_CACHE_DIR)
        if lf.exists():
            ex = read_cached_extraction(lf)
            self.usage.record(ex, cache_hit=True)
            return self._with_frame_ts(ex, frame_ts)
        ex = self._local_p().extract(path, kind, frame_ts)
        lf.parent.mkdir(parents=True, exist_ok=True)
        lf.write_text(ex.model_dump_json(indent=1), encoding="utf-8")
        self.usage.record(ex, cache_hit=False)
        return ex

    @staticmethod
    def _with_frame_ts(ex: Extraction, frame_ts: float | None) -> Extraction:
        if frame_ts is None:
            return ex
        for it in ex.items:
            it.loc.frame_ts = frame_ts
            for f in (it.description, it.equipment_type, it.tag, it.manufacturer, it.model, it.serial, it.state, it.damage):
                if f:
                    f.loc.frame_ts = frame_ts
            for a in it.attributes:
                a.loc.frame_ts = frame_ts
        for t in ex.texts:
            t.loc.frame_ts = frame_ts
        return ex

    # -------------------------------------------------------------- any capture
    def extract(self, path: Path, kind: str) -> Extraction:
        if kind == "document" and path.suffix.lower() == ".txt":
            lines = " ".join(path.read_text(encoding="utf-8-sig").split())
            return textparse.from_segments(kind, config.PROMPT_VERSIONS[kind], "text", sha256_file(path), [
                {"text": lines, "t_start": 0, "t_end": 0, "confidence": 1.0},
            ] if lines else [], reported=True)
        if kind == "video":
            return self.extract_video(path)
        ex = self.extract_file(path, kind)
        if kind in ("slip", "document"):
            if not ex.texts:
                self._borrow_texts(ex, path)
            if not ex.texts and not any(it.qty for it in ex.items) and self.mode in ("auto", "gemini", "cache"):
                # the structured read dropped the text boxes: a plain transcription pass (own cached prompt)
                try:
                    ocr = self.extract_file(path, "ocr")
                except ProviderError:
                    ocr = None
                if ocr is not None and ocr.texts:
                    ex.texts = ocr.texts
                    ex.warnings = list(dict.fromkeys(ex.warnings + ["text boxes from a separate transcription pass"]))
            rebuild_lines(ex)
        if kind in AUDIO_KINDS:
            ex = normalize_times(ex, video.duration(path))
            if ex.segments and not ex.decisions:
                ex.decisions = textparse.decisions_from_segments(ex.segments)
        return ex

    def _transcription_fallback(self, path: Path, kind: str, frame_ts, why: str) -> Extraction:
        """The structured read failed (e.g. unrepairable JSON): transcribe the text instead and derive tags,
        nameplate fields or slip lines from it deterministically. Readings only."""
        ocr = self.extract_file(path, "ocr", frame_ts)
        lines = [{"text": t.text, "bbox": t.loc.bbox, "confidence": t.confidence} for t in ocr.texts if t.loc.bbox]
        ex = textparse.from_ocr_lines(kind, config.PROMPT_VERSIONS[kind], ocr.model, ocr.source_sha256, lines, frame_ts)
        ex.texts = ocr.texts
        ex.warnings = list(dict.fromkeys(ex.warnings + [f"structured read failed ({why[:80]}); used a transcription pass"]))
        return ex

    @staticmethod
    def _borrow_texts(ex: Extraction, path: Path) -> None:
        """A read that came back without its text boxes reuses the text an earlier prompt version read from
        the same file bytes (same sha256). Readings only; nothing is synthesised."""
        sha = sha256_file(path)
        for base in (config.EXTRACT_CACHE_DIR, config.LOCAL_EXTRACT_CACHE_DIR):
            for f in sorted(base.glob(f"{sha}_*.json"), reverse=True):
                try:
                    old = read_cached_extraction(f)
                except ValueError:
                    continue
                if old.texts and old.prompt_version != ex.prompt_version:
                    ex.texts = old.texts
                    if ex.document is None or ex.document.notes is None:
                        if old.document is not None:
                            ex.document = ex.document or old.document
                            ex.document.notes = ex.document.notes or old.document.notes
                    ex.warnings = list(dict.fromkeys(ex.warnings + [f"text boxes reused from {old.prompt_version} read of the same file"]))
                    return

    @staticmethod
    def _align_video(ex: Extraction, path: Path) -> Extraction:
        """Repair narration times, then re-align narration to the frame on screen."""
        ex = normalize_times(ex, video.duration(path))
        fts = sorted(f.frame_ts for f in ex.frames)
        for d in ex.decisions:
            if d.loc.t_start is not None:
                d.loc.frame_ts = video.frame_at(fts, d.loc.t_start)
        for m in ex.mentions:
            if m.loc.t_start is not None:
                m.loc.frame_ts = video.frame_at(fts, m.loc.t_start)
        return ex

    def extract_video(self, path: Path) -> Extraction:
        version = config.PROMPT_VERSIONS["video"]
        sha = sha256_file(path)
        if self.mode == "stub":
            fx = self._stub._find(path)
            if fx:
                raw = json.loads(fx.read_text())
                raw.update({"kind": "video", "prompt_version": version, "model": "stub", "source_sha256": sha,
                            "test_fixture": True})
                ex = Extraction.model_validate(raw)
                self.usage.record(ex, cache_hit=False)
                return ex
        cf = cache_file(sha, version)
        lf = cache_file(sha, version, config.LOCAL_EXTRACT_CACHE_DIR)
        cands = [lf] if self.mode == "local" else [cf] if self.mode in ("gemini", "cache") else [cf, lf]
        for c in cands:
            if c.exists():
                ex = read_cached_extraction(c)
                self.usage.record(ex, cache_hit=True)
                return self._align_video(ex, path)
        if self.mode == "cache":
            return Extraction(kind="video", prompt_version=version, model="cache", source_sha256=sha,
                              warnings=["not in extraction cache"])
        fdir = config.FRAMES_DIR / sha[:16]
        frames = video.keyframes(path, fdir) if video.has_video(path) else []
        merged = Extraction(kind="video", prompt_version=version, model="", source_sha256=sha,
                            duration_s=video.duration(path))
        models = set()
        for ts, fp in frames:
            fx = self.extract_file(fp, "photo", frame_ts=ts)
            models.add(fx.model)
            fx = self._with_frame_ts(fx, ts)
            merged.items += fx.items
            merged.texts += fx.texts
            merged.decisions += [d.model_copy(update={"loc": Loc(bbox=d.loc.bbox, frame_ts=ts)}) for d in fx.decisions]
            merged.warnings += fx.warnings
            merged.frames.append(XFrame(frame_ts=ts, file=str(fp), sha256=sha256_file(fp)))
        audio = video.extract_audio(path, fdir / "audio.wav")
        if audio is not None:
            ax = normalize_times(self.extract_file(audio, "voice"), video.duration(audio))
            models.add(ax.model)
            if ax.segments and not ax.decisions:
                ax.decisions = textparse.decisions_from_segments(ax.segments)
            merged.segments, merged.mentions = ax.segments, ax.mentions
            merged.decisions += ax.decisions
            merged.warnings += ax.warnings
        # narration -> frame alignment: what was on screen when it was said
        fts = [f.frame_ts for f in merged.frames]
        for d in merged.decisions:
            if d.loc.frame_ts is None and d.loc.t_start is not None:
                d.loc.frame_ts = video.frame_at(fts, d.loc.t_start)
        for m in merged.mentions:
            if m.loc.frame_ts is None and m.loc.t_start is not None:
                m.loc.frame_ts = video.frame_at(fts, m.loc.t_start)
        merged.model = "+".join(sorted(models)) or "none"
        if self.mode != "stub" and models and "cache" not in models:
            local = bool(models & {"rapidocr", "mlx-whisper"})
            out = lf if local else cf
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(merged.model_dump_json(indent=1), encoding="utf-8")
        return merged
