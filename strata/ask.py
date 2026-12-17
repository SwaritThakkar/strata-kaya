"""Ask: a multimodal, multi-turn conversation with the job site (docs/ASK_DESIGN.md).

The Ask agent is a client of the Strata MCP server: every graph read or write goes through MCP
`call_tool` (in-memory transport by default). It never imports the engine. Perception (speech
transcription, image reading) reuses the shared extraction prompts and the same content-hash cache
as capture ingest; that reads the media only and never touches the graph.

Turn pipeline:
  1. normalize   audio -> transcript (cached), image -> extraction (cached); both become Evidence
  2. resolve     tags, rooms, pronouns ("it", "the other one"), ordinals, nicknames, "this" + photo,
                 "here" + room_hint, times ("on Tuesday", "day 3", "4 Mar"); ambiguity -> clarifying question
  3. plan + act  Gemini function calling over MCP list_tools (at most 6 calls), or the deterministic rule
                 planner when there is no key, no quota or the model fails
  4. compose     from the numbered facts of this turn's envelopes only
  5. verify      every tag, room, number and date in the answer must appear in the facts of this or an
                 earlier turn; unsupported sentences are dropped (template answer if nothing is left)
  6. respond     Envelope with `answer` (AskAnswer), findings, evidence, entities, follow-ups

"Telling" turns ("we just moved X to Y", photo + "this arrived damaged") produce a draft capture that is
ingested through MCP `ingest_capture` only after the user confirms.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import threading
import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from strata import config
from strata.schema import (
    AskAnswer,
    AskStep,
    DraftAction,
    EntityRef,
    Envelope,
    Evidence,
    Finding,
    Locator,
    ModelUsage,
    NodeType,
    Status,
    Telemetry,
)

MAX_STEPS = 6
PRIMARY = ("where_is", "verify_location", "what_was_decided", "explain_finding", "ingest_capture")  # their needs_human is the answer's
ASK_MODEL = os.environ.get("STRATA_ASK_MODEL", config.VISION_MODEL)
PROMPT_VERSION = "ask-v1"
LLM_CACHE = config.CACHE_DIR / "ask"  # model calls only (plans, phrasing); safe to commit
PRIVATE_DIR = config.CACHE_DIR / "tmp" / "ask"  # question media + their evidence index; gitignored
PLANNER_TOOLS = ("graph_context", "where_is", "verify_location", "what_was_decided", "get_changes",
                 "site_snapshot", "explain_finding", "resolve_reference")
EQUIP_WORDS = ("chiller", "generator", "genset", "transformer", "switchgear", "switchboard", "ups", "pdu", "ahu",
               "crah", "pump", "panel", "panelboard", "battery", "busway", "drive", "vfd", "ats", "tower", "unit",
               "crate", "skid", "breaker")
from strata.resolve.text import TYPE_SYNONYMS as _TYPES
# the engine's type vocabulary too ("air handler", "transfer switch", ...), longest first so phrases win
EQUIP_WORDS = tuple(sorted(set(EQUIP_WORDS) | {w for syns in _TYPES.values() for w in syns if len(w) > 2} | set(_TYPES),
                           key=len, reverse=True))
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def _sha(*parts: Any) -> str:
    return hashlib.sha256("\x1f".join(p if isinstance(p, str) else json.dumps(p, sort_keys=True, default=str)
                                      for p in parts).encode()).hexdigest()


def _norm(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", s.upper())


# ====================================================================== evidence minted by Ask


def _ev_index(project_id: str) -> Path:
    return PRIVATE_DIR / "evidence" / f"{project_id}.jsonl"


_ev_lock = threading.Lock()


def save_ask_evidence(project_id: str, ev: Evidence) -> None:
    with _ev_lock:
        p = _ev_index(project_id)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a") as f:
            f.write(ev.model_dump_json() + "\n")


def load_ask_evidence(project_id: str, evidence_id: str) -> Evidence | None:
    p = _ev_index(project_id)
    if not evidence_id.startswith("ev_ask_") or not p.is_file():
        return None
    for line in reversed(p.read_text().splitlines()):
        if f'"{evidence_id}"' in line:
            return Evidence.model_validate_json(line)
    return None


def stash_media(project_id: str, data: bytes, filename: str) -> Path:
    ext = Path(filename).suffix.lower() or ".bin"
    d = PRIVATE_DIR / "media" / project_id
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{hashlib.sha256(data).hexdigest()[:20]}{ext}"
    if not p.exists():
        p.write_bytes(data)
    return p


def to_wav(path: Path) -> Path:
    """Gemini and whisper take wav/mp3/m4a/flac/aac/aiff; browsers send webm/ogg. Transcode the rest."""
    if path.suffix.lower() in (".wav", ".mp3", ".m4a", ".flac", ".aac", ".aiff"):
        return path
    out = path.with_suffix(".wav")
    if not out.exists():
        ff = shutil.which("ffmpeg")
        if not ff:
            raise RuntimeError("ffmpeg is needed to read this audio format")
        subprocess.run([ff, "-y", "-loglevel", "error", "-i", str(path), "-ac", "1", "-ar", "16000", str(out)],
                       check=True, timeout=60)
    return out


# ====================================================================== sessions (SQLite, project DB)


def _db_path(project_id: str) -> Path:
    return Path(os.environ.get("STRATA_DB_DIR", config.DB_DIR)) / f"{project_id}.db"


class SessionStore:
    def __init__(self, project_id: str):
        self.project_id = project_id
        p = _db_path(project_id)
        p.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(p), timeout=15, check_same_thread=False)
        self.conn.execute("CREATE TABLE IF NOT EXISTS ask_sessions (session_id TEXT PRIMARY KEY, project_id TEXT, "
                          "created_at TEXT, updated_at TEXT, state TEXT)")
        self.conn.commit()

    def get(self, session_id: str | None) -> tuple[str, dict]:
        if session_id:
            row = self.conn.execute("SELECT state FROM ask_sessions WHERE session_id=?", (session_id,)).fetchone()
            if row:
                return session_id, json.loads(row[0])
        sid = session_id or "ses_" + uuid.uuid4().hex[:12]
        return sid, {"turns": [], "focus": {"entities": [], "room": None, "as_of": None}, "resolved": {},
                     "mentioned": [], "alternates": [], "pending": None, "facts": []}

    def put(self, session_id: str, state: dict) -> None:
        now = datetime.now(UTC).isoformat()
        state["facts"] = state.get("facts", [])[-200:]
        state["turns"] = state.get("turns", [])[-30:]
        self.conn.execute("INSERT INTO ask_sessions VALUES (?,?,?,?,?) ON CONFLICT(session_id) DO UPDATE SET "
                          "updated_at=excluded.updated_at, state=excluded.state",
                          (session_id, self.project_id, now, now, json.dumps(state, default=str)))
        self.conn.commit()


# ====================================================================== usage + model layer


class Usage:
    def __init__(self):
        self.models: dict[str, ModelUsage] = {}
        self.notes: list[str] = []

    def add(self, model: str, inp: int = 0, out: int = 0, cached: bool = False, audio: bool = False):
        m = self.models.setdefault(model, ModelUsage(model=model))
        if cached:
            m.cache_hits += 1
            return
        m.calls += 1
        m.input_tokens += inp
        m.output_tokens += out
        m.usd = round(m.usd + config.price(model, inp, out, audio=audio), 6)

    def merge(self, models: list[ModelUsage]):
        for u in models:
            m = self.models.setdefault(u.model, ModelUsage(model=u.model))
            m.calls += u.calls
            m.cache_hits += u.cache_hits
            m.input_tokens += u.input_tokens
            m.output_tokens += u.output_tokens
            m.usd = round(m.usd + u.usd, 6)


class ModelUnavailable(RuntimeError):
    pass


_quota_until = 0.0
_last_call = 0.0
_call_lock = threading.Lock()


class GeminiAsk:
    """Gemini function calling + JSON phrasing, every call cached by content hash under .cache/ask/."""

    name = "gemini"

    def __init__(self, model: str | None = None):
        key = config.gemini_api_key()
        if not key:
            raise ModelUnavailable("no GEMINI_API_KEY")
        from google import genai

        self.client = genai.Client(api_key=key)
        self.model = model or ASK_MODEL

    def step(self, system: str, history: list[dict], tools: list[dict], usage: Usage) -> dict:
        """One planning step. Returns {"calls": [{"name","args","sig"}], "text": str | None}."""
        global _quota_until, _last_call
        key = _sha(PROMPT_VERSION, self.model, system, history, tools)
        cf = LLM_CACHE / f"{key}.json"
        if cf.exists():
            usage.add(self.model, cached=True)
            return json.loads(cf.read_text())
        if time.monotonic() < _quota_until:
            raise ModelUnavailable("quota exhausted (cooling down)")
        from google.genai import errors, types

        contents = []
        for h in history:
            if h["role"] == "user":
                contents.append(types.Content(role="user", parts=[types.Part(text=h["text"])]))
            elif h["role"] == "model":
                parts = [types.Part(function_call=types.FunctionCall(name=c["name"], args=c["args"]),
                                    thought_signature=base64.b64decode(c["sig"]) if c.get("sig") else None)
                         for c in h["calls"]]
                contents.append(types.Content(role="model", parts=parts))
            else:
                contents.append(types.Content(role="user", parts=[
                    types.Part(function_response=types.FunctionResponse(name=r["name"], response=r["response"]))
                    for r in h["results"]]))
        decls = [types.FunctionDeclaration(name=t["name"], description=t["description"],
                                           parameters_json_schema=t["parameters"]) for t in tools]
        cfg = types.GenerateContentConfig(
            system_instruction=system, temperature=0.0,
            tools=[types.Tool(function_declarations=decls)] if decls else None,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True))
        with _call_lock:
            gap = config.MIN_SECONDS_BETWEEN_CALLS - (time.monotonic() - _last_call)
            if gap > 0:
                time.sleep(gap)
            _last_call = time.monotonic()
        try:
            resp = self.client.models.generate_content(model=self.model, contents=contents, config=cfg)
        except errors.APIError as e:
            if getattr(e, "code", None) == 429:
                _quota_until = time.monotonic() + 60
                raise ModelUnavailable(f"quota: {e}") from e
            raise ModelUnavailable(f"gemini error {getattr(e, 'code', '')}: {e}") from e
        except Exception as e:  # network etc.
            raise ModelUnavailable(f"gemini unreachable: {e}") from e
        calls, texts = [], []
        for cand in (resp.candidates or [])[:1]:
            for part in (cand.content.parts if cand.content and cand.content.parts else []):
                if part.function_call:
                    sig = base64.b64encode(part.thought_signature).decode() if part.thought_signature else None
                    calls.append({"name": part.function_call.name, "args": dict(part.function_call.args or {}),
                                  "sig": sig})
                elif part.text and not part.thought:
                    texts.append(part.text)
        um = resp.usage_metadata
        inp, out = int(getattr(um, "prompt_token_count", 0) or 0), int(getattr(um, "candidates_token_count", 0) or 0)
        out += int(getattr(um, "thoughts_token_count", 0) or 0)
        usage.add(self.model, inp, out)
        result = {"calls": calls, "text": "\n".join(texts).strip() or None, "usage": [inp, out]}
        cf.parent.mkdir(parents=True, exist_ok=True)
        cf.write_text(json.dumps(result))
        return result


GENERAL_SYSTEM = ("Answer a construction-site worker's general question in at most 3 short sentences of plain language, "
                  "from general construction knowledge. Do not mention any specific project, equipment tag, room, vendor, "
                  "person, date or quantity from a project. If it is not a construction question, say briefly that you only "
                  "help with the job site.")


def _general_call(self, q: str, usage: Usage) -> str | None:
    r = self.step(GENERAL_SYSTEM, [{"role": "user", "text": q}], [], usage)
    return (r.get("text") or "").strip() or None


GeminiAsk.general = _general_call  # type: ignore[attr-defined]


def default_model() -> Any:
    mode = os.environ.get("STRATA_ASK_PROVIDER", "auto")
    if mode in ("rules", "stub"):
        return None
    try:
        return GeminiAsk()
    except ModelUnavailable:
        if mode == "gemini":
            raise
        return None
    except ImportError:
        return None


# ====================================================================== perception (read-only, cached)


def perceive(path: Path, kind: str, usage: Usage, allow_model: bool = True):
    """Read audio/image with the shared extraction prompts and cache. Never touches the graph."""
    from strata.extract.models import Extraction
    from strata.extract.prompts import AUDIO_KINDS
    from strata.extract.runner import cache_file, read_cached_extraction
    from strata.graph.util import sha256_file

    version = config.PROMPT_VERSIONS[kind]
    sha = sha256_file(path)
    kinds = [kind] + ([k for k in ("nameplate", "photo", "slip", "whiteboard", "document") if k != kind]
                      if kind not in AUDIO_KINDS else [k for k in ("voice", "meeting") if k != kind])
    for k in kinds:  # any cached reading of this exact file is reused before spending a model call
        for base in (config.EXTRACT_CACHE_DIR, config.LOCAL_EXTRACT_CACHE_DIR):
            cf = cache_file(sha, config.PROMPT_VERSIONS[k], base)
            if cf.exists():
                ex = read_cached_extraction(cf)
                usage.add(ex.model, cached=True)
                return ex
    if os.environ.get("STRATA_ASK_PROVIDER") == "stub":
        raise ModelUnavailable("stub provider: no perception fixture")
    ex = None
    if allow_model and config.gemini_api_key() and time.monotonic() >= _quota_until:
        from strata.extract.providers import GeminiProvider, ProviderError

        try:
            ex = GeminiProvider().extract(path, kind)
            cf = cache_file(sha, version)
        except ProviderError as e:
            usage.notes.append(f"perception model unavailable: {e}")
    if ex is None:
        from strata.extract.providers import LocalProvider, ProviderError

        try:
            ex = LocalProvider().extract(path, kind)
            cf = cache_file(sha, version, config.LOCAL_EXTRACT_CACHE_DIR)
        except (ProviderError, Exception) as e:
            raise ModelUnavailable(f"cannot read {path.name}: {e}") from e
    cf.parent.mkdir(parents=True, exist_ok=True)
    cf.write_text(ex.model_dump_json(indent=1), encoding="utf-8")
    usage.add(ex.model, ex.input_tokens, ex.output_tokens, audio=kind in AUDIO_KINDS)
    return ex


# ====================================================================== facts, time, text helpers

ISO_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?")


def local_str(dt: datetime, tz: ZoneInfo) -> str:
    d = dt.astimezone(tz)
    return f"{d.strftime('%a')} {d.day} {d.strftime('%b')} {d.strftime('%H:%M')}"


def localize(text: str, tz: ZoneInfo) -> str:
    def rep(m):
        try:
            dt = datetime.fromisoformat(m.group(0).replace("Z", "+00:00"))
            return local_str(dt if dt.tzinfo else dt.replace(tzinfo=tz), tz)
        except ValueError:
            return m.group(0)
    return ISO_RE.sub(rep, text)


class Facts:
    """Numbered facts from tool envelopes. The composer may only use these; the verifier checks against them."""

    def __init__(self, tz: ZoneInfo):
        self.tz = tz
        self.items: list[dict] = []
        self.codes: list[str] = []
        self.followup: str | None = None

    def add(self, text: str, evidence_ids: list[str], tool: str, weight: int = 1) -> int:
        text = plain_codes(localize(" ".join(str(text).split()), self.tz))
        text = re.sub(r"\s*\[(?:cap|obs)_[^\]]*\]|\s*\(unknown\)", "", text)
        for it in self.items:
            if it["fact"] == text:
                it["evidence_ids"] = list(dict.fromkeys(it["evidence_ids"] + evidence_ids))
                return it["n"]
        n = len(self.items) + 1
        self.items.append({"n": n, "fact": text, "evidence_ids": list(dict.fromkeys(evidence_ids))[:8],
                           "tool": tool, "weight": weight})
        return n

    def from_envelope(self, tool: str, env: Envelope, limit: int = 10) -> list[int]:
        ns: list[int] = []
        lead_ev = []
        for f in env.findings[:3]:
            lead_ev += _finding_ev(f)
        if env.status != Status.error and (env.status != Status.no_match or tool == "where_is"):
            summ = env.summary.split(" Truncated to ")[0] if tool == "site_snapshot" else \
                _where_summary(env) if tool == "where_is" else env.summary
            ns.append(self.add(summ, lead_ev[:6] or [e.id for e in env.evidence[:3]], tool,
                               weight=1 if tool == "graph_context" else 3))
        if tool == "site_snapshot" and env.findings:
            day = env.as_of.astimezone(self.tz).date()
            today = [f for f in env.findings if f.detected_at.astimezone(self.tz).date() == day and not f.resolved]
            if today:
                ev = [e for f in today[:4] for e in _finding_ev(f)]
                ns.append(self.add(f"New on {day.day} {day.strftime('%b')}: " + "; ".join(f.title for f in today[:5]),
                                   ev, tool, weight=1 if self.codes else 4))
        if env.human_question:
            ns.append(self.add(f"Open question: {env.human_question}", lead_ev[:3], tool, weight=2))
        rows = env.timeline or []
        if tool == "where_is" and env.status == Status.no_match and rows and rows[0].get("candidates"):
            close = [c["entity"].get("tag") or c["entity"].get("label") for c in rows[0]["candidates"][:3]
                     if c.get("score", 0) >= 0.3 and c.get("entity")]
            if close:
                ns.append(self.add(f"Closest items in the records: {', '.join(close)}.", [], tool, weight=3))
        if tool == "graph_context":
            for r in rows[:limit]:
                if r.get("fact"):
                    ns.append(self.add(r["fact"], r.get("evidence_ids") or [], tool, weight=2))
        elif tool == "where_is":
            seen = [r for r in rows if r.get("kind") == "seen" and r.get("room_id")]
            for r in seen[-4:]:
                ns.append(self.add(f"Seen in {r['room_id']} at {r.get('sim_time')}" + (f" ({r['state']})" if r.get("state") not in (None, "", "unknown") else ""),
                                   r.get("evidence_ids") or [], tool))
            for r in rows:
                if r.get("kind") in ("specified", "decided") and not r.get("valid_to"):
                    if r.get("disputed"):
                        text = f"Disputed location decision for {r['room_id']}"
                    else:
                        label = "Specified" if r["kind"] == "specified" else "Moved by decision"
                        text = f"{label} for {r['room_id']}"
                    ns.append(self.add(text, r.get("evidence_ids") or [], tool))
        elif tool == "what_was_decided":
            for r in rows[:limit]:
                if r.get("quote"):
                    who = r.get("speaker_role") or "someone"
                    to = f", to {r['to_room']}" if r.get("to_room") else ""
                    ns.append(self.add(f"{r.get('sim_time')}: {who} said \"{r['quote']}\" ({r.get('action')}{to}; {r.get('status')})",
                                       r.get("evidence_ids") or [], tool, weight=2))
        elif tool == "verify_location":
            for r in rows[:limit]:
                if r.get("tag"):
                    ns.append(self.add(f"{r['tag']}: {str(r.get('status', '')).replace('_', ' ')}"
                                       + (f", last seen in {r['last_seen_room']}" if r.get("last_seen_room") else ""),
                                       [], tool))
        for a in env.actions[:3] if tool in ("explain_finding", "verify_location") else []:
            ns.append(self.add(f"Drafted for approval: {a.title} (to the {a.to_role.replace('_', ' ')})", [], tool,
                               weight=5 if self.followup == "todo" else 1))
        if self.codes:
            hits = [f for f in env.findings if f.code.value in self.codes and not f.resolved]
            for f in hits[:4]:
                ns.append(self.add(f"{f.code.value.replace('_', ' ').lower()}: {f.title}. {f.explanation[:220]}",
                                   _finding_ev(f), tool, weight=5))
        for f in env.findings[: limit if tool != "site_snapshot" else 6]:
            if tool == "where_is" and f.code.value == "LOCATED":
                continue
            w = 3 if f.severity.value in ("critical", "high") else 2 if f.severity.value == "medium" else 1
            ns.append(self.add(f"{f.code.value.replace('_', ' ').lower()}: {f.title}. {f.explanation[:220]}",
                               _finding_ev(f), tool, weight=w))
        return list(dict.fromkeys(ns))

    def get(self, n: int) -> dict | None:
        return self.items[n - 1] if 0 < n <= len(self.items) else None


PLAIN_CODES = {
    "VERIFIED_MATCH": "verified", "WRONG_LOCATION": "wrong location", "DECISION_NOT_IN_SYSTEM": "decided on site but not yet in the records",
    "SPEC_MISMATCH": "spec mismatch", "SHORT_SHIPMENT": "short shipment", "OVER_SHIPMENT": "over-shipment",
    "DAMAGED_ON_ARRIVAL": "damaged on arrival", "UNMATCHED_ITEM": "unmatched item", "AMBIGUOUS_IDENTITY": "unclear identity",
    "INSTALL_BEFORE_APPROVAL": "installed before approval", "AREA_NOT_READY": "area not ready",
    "CONFLICTING_DECISIONS": "conflicting decisions", "STALE_RECORD": "stale record", "LOCATED": "located"}


def plain_codes(text: str) -> str:
    """Finding codes are for machines; prose gets plain words ("DECISION_NOT_IN_SYSTEM" -> "decided on site but ...")."""
    return re.sub(r"\b(%s)\b" % "|".join(PLAIN_CODES), lambda m: PLAIN_CODES[m.group(1)], text)


def dedupe_sentences(text: str) -> str:
    out: list[str] = []
    seen: list[str] = []
    for sent in re.split(r"(?<=[.!?])\s+", text.strip()):
        key = re.sub(r"[^a-z0-9]", "", sent.lower())
        if not key or any(key == k or (len(key) > 30 and key in k) for k in seen):
            continue
        seen.append(key)
        out.append(sent)
    return " ".join(out)


def _where_summary(env: Envelope) -> str:
    """where_is says 'Specified for X' even when X came from a site decision: say which is which."""
    rows = env.timeline or []
    planned = next((r["room_id"] for r in rows if r.get("kind") == "specified" and r.get("room_id")), None)
    decided = next((r["room_id"] for r in rows if r.get("kind") == "decided" and r.get("room_id") and not r.get("valid_to")), None)
    m = re.search(r"Specified for ([\w-]+)\.", env.summary)
    if m and decided and m.group(1) == decided:
        moved = f"Moved to {decided} by a site decision" + (f" (planned for {planned})" if planned and planned != decided else "")
        return env.summary.replace(m.group(0), moved + ".")
    if m and planned and m.group(1) == planned:
        return env.summary.replace(m.group(0), f"Planned for {planned}.")
    return env.summary


def _finding_ev(f: Finding) -> list[str]:
    out: list[str] = []
    for c in (f.observed, f.decision, f.expected):
        if c:
            out += c.evidence_ids
    return out


# ---------------------------------------------------------------- grounding verifier

TAG_TOKEN = re.compile(r"\b(?=[A-Za-z0-9-]*\d)(?=[A-Za-z0-9-]*[A-Za-z])[A-Za-z0-9]+(?:-[A-Za-z0-9]+)+\b|\b[A-Z]{1,6}\d+[A-Z]?\b")
NUM_TOKEN = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?![\w])")
DATE_TOKEN = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b|"
                        r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b|"
                        r"\b\d{4}-(\d{2})-(\d{2})\b", re.I)


def _dates(text: str) -> set[tuple[int, int]]:
    out = set()
    for m in DATE_TOKEN.finditer(text):
        if m.group(1):
            out.add((MONTHS[m.group(2).lower()[:3]], int(m.group(1))))
        elif m.group(3):
            out.add((MONTHS[m.group(3).lower()[:3]], int(m.group(4))))
        else:
            out.add((int(m.group(5)), int(m.group(6))))
    return out


class Pool:
    """Everything an answer may assert: facts of this turn and earlier turns."""

    def __init__(self, texts: list[str]):
        blob = "\n".join(texts)
        self.tags: set[str] = set()
        for m in TAG_TOKEN.finditer(blob):
            segs = m.group(0).split("-")
            for i in range(1, len(segs) + 1):
                self.tags.add(_norm("-".join(segs[:i])))
        self.nums = {float(x) for x in re.findall(r"\d+(?:\.\d+)?", blob)}
        self.dates = _dates(blob)


def claims(text: str) -> dict[str, list]:
    tags = [m.group(0) for m in TAG_TOKEN.finditer(text)]
    rest = TAG_TOKEN.sub(" ", DATE_TOKEN.sub(" ", text))
    rest = re.sub(r"\b(fd|ev)_[0-9a-f]+\b", " ", rest)
    return {"tags": tags, "numbers": NUM_TOKEN.findall(rest), "dates": sorted(_dates(text))}


def unsupported(text: str, pool: Pool) -> list[str]:
    c = claims(text)
    bad = [t for t in c["tags"] if _norm(t) not in pool.tags]
    bad += [n for n in c["numbers"] if float(n) not in pool.nums]
    bad += [f"{d[1]}/{d[0]}" for d in c["dates"] if tuple(d) not in pool.dates]
    return bad


def n_claims(text: str) -> int:
    c = claims(text)
    return len(c["tags"]) + len(c["numbers"]) + len(c["dates"])


def load_bearing(removed: list[str], kept_text: str, asked: list[str]) -> bool:
    """A verifier repair needs a person only when what it dropped mattered: a dropped sentence named something the
    user asked about, or the kept answer no longer mentions any of it. Dropping side remarks is not a hand-off."""
    if not removed:
        return False
    asked = [a.lower() for a in asked if a]
    if not asked:
        return not kept_text.strip()
    low_kept = kept_text.lower()
    if not any(a in low_kept for a in asked):
        return True
    return any(a in r.lower() for r in removed for a in asked) and not any(a in low_kept for a in asked)


def verify(text: str, pool: Pool) -> tuple[str, list[str]]:
    """Drop every sentence that carries an unsupported tag, room, number or date."""
    kept, removed = [], []
    for sent in re.split(r"(?<=[.!?])\s+", text.strip()):
        bad = unsupported(sent, pool)
        if bad:
            removed += bad
        elif sent:
            kept.append(sent)
    return " ".join(kept).strip(), removed


def spoken_form(text: str, max_words: int = 40, labels: dict[str, str] | None = None) -> str:
    t = re.sub(r"\([^)]*\)", "", text)
    for rid, label in sorted((labels or {}).items(), key=lambda x: -len(x[0])):
        if label and rid in t:  # "L3-MECH-302" reads better as its room name
            t = t.replace(f"{rid} is {label}", f"This is {label}").replace(f"{rid} ({label})", label)
            t = re.sub(rf"\b{re.escape(rid)}\b", label, t)
    t = re.sub(r"\b(fd|ev|req)_[0-9a-zA-Z]+\b|\b(eq|room|po|obs|dec|cap):", "", t)
    t = re.sub(r"\b[A-Z]{3,}(?:_[A-Z]+)+\b", lambda m: m.group(0).replace("_", " ").lower(), t)
    t = t.replace("(s)", "s")
    t = re.sub(r"(?<=[A-Za-z0-9])[-_/](?=[A-Za-z0-9])", " ", t)
    t = re.sub(r"(?<=\d):(?=\d)", "\x00", t)
    t = re.sub(r"[^A-Za-z0-9 ,.'?!\x00]", " ", t).replace("\x00", ":")
    t = re.sub(r"\s+([,.?!])", r"\1", re.sub(r"\s+", " ", t)).strip()
    words, out = 0, []
    for sent in re.split(r"(?<=[.!?])\s+", t):
        w = len(sent.split())
        if words + w > max_words:
            if not out:
                out.append(" ".join(sent.split()[:max_words]).rstrip(",.") + ".")
            break
        out.append(sent)
        words += w
    return " ".join(out)


# ====================================================================== the agent


class Vocab:
    def __init__(self, snapshot_env: Envelope | None):
        self.tags: dict[str, dict] = {}
        self.rooms: dict[str, str] = {}
        self.room_level: dict[str, str] = {}
        self.records: dict[str, Any] = {}  # PO lines, deliveries, submittals, schedule activities by their ids
        self.levels_label: dict[str, str] = {}
        self.project: Any = None
        self.room_nodes: dict[str, Any] = {}
        self.evidence = {e.id: e for e in snapshot_env.evidence} if snapshot_env else {}
        if snapshot_env and snapshot_env.snapshot:
            for n in snapshot_env.snapshot.nodes:
                t = n.type.value
                if t == "Project":
                    self.project = n
                elif t == "Level":
                    self.levels_label[n.id.split(":", 1)[1]] = n.label
                elif t in ("POLine", "Delivery", "Submittal", "ScheduleActivity"):
                    for key in (n.props.get("po_number"), n.id.split(":", 1)[1].split("#")[0], n.props.get("delivery_id"),
                                n.props.get("submittal_id"), n.props.get("activity_id")):
                        if key and (t == "POLine" or key == n.id.split(":", 1)[1].split("#")[0]):
                            self.records.setdefault(_norm(key), []).append(n)
            for n in snapshot_env.snapshot.nodes:
                if n.type == NodeType.equipment and n.props.get("tag"):
                    self.tags[_norm(n.props["tag"])] = {"id": n.id, "tag": n.props["tag"], "label": n.label,
                                                       "type": n.props.get("type") or n.props.get("equipment_type"),
                                                       "room": n.props.get("room_id"), "props": n.props,
                                                       "ev": n.evidence_ids}
                elif n.type == NodeType.room:
                    rid = n.id.split(":", 1)[1]
                    self.rooms[rid] = n.label
                    self.room_nodes[rid] = n
                    if n.props.get("level_id"):
                        self.room_level[rid] = n.props["level_id"]

    def find_records(self, text: str) -> list[Any]:
        out: list[Any] = []
        for m in re.finditer(r"\b(?:PO|DEL|SUB|A)[- ]?\d[\d-]*\b", text, re.I):
            for n in self.records.get(_norm(m.group(0)), []):
                if n not in out:
                    out.append(n)
        return out

    def describe_room(self, rid: str) -> tuple[str, list[str]]:
        n = self.room_nodes.get(rid)
        lvl = self.room_level.get(rid)
        eqs = sorted(v["tag"] for v in self.tags.values() if v.get("room") == rid)
        kind = (n.props.get("kind") if n else None) or "room"
        txt = (f"{rid} is {self.rooms.get(rid) or rid}, a {kind} on {self.levels_label.get(lvl, lvl) if lvl else 'the site'}"
               + (f"; planned for it: {', '.join(eqs)}" if eqs else "; no equipment is specified for it") + ".")
        return txt, list(n.evidence_ids) if n else []

    def describe_unit(self, tag: str) -> tuple[str, list[str]]:
        v = self.tags.get(_norm(tag)) or {}
        p = v.get("props") or {}
        bits = [f"{tag} is a {v.get('type') or 'unit'}"]
        if p.get("manufacturer") or p.get("model"):
            bits.append(f"{p.get('manufacturer', '')} {p.get('model', '')}".strip())
        if v.get("room"):
            bits.append(f"originally specified for {v['room']} ({self.rooms.get(v['room'], '')}) in the planned records")
        if p.get("po_number"):
            bits.append(f"ordered on {p['po_number']} line {p.get('po_line', '?')}")
        if p.get("submittal_id"):
            bits.append(f"submittal {p['submittal_id']}")
        return ", ".join(bits) + ".", list(v.get("ev") or [])

    def describe_record(self, n: Any) -> tuple[str, list[str]]:
        p, t = n.props, n.type.value
        if t == "POLine":
            txt = (f"{n.label}: {p.get('manufacturer', '')} {p.get('model', '')}, qty {p.get('qty')} {p.get('uom', '')} from "
                   f"{p.get('vendor', 'the vendor')}, status {str(p.get('status', '')).replace('_', ' ')}, required on site "
                   f"{p.get('required_on_site')}" + (f", for {', '.join(p['tags'])}" if p.get("tags") else "") + ".")
        elif t == "Delivery":
            txt = f"{n.label}: expected {p.get('expected_date')} at {p.get('gate')}, status {p.get('status')}."
        elif t == "Submittal":
            txt = f"{n.label}, dated {p.get('date')}."
        else:
            txt = (f"Schedule activity {p.get('activity_id')} '{p.get('name')}' in {p.get('room_id')}, "
                   f"{p.get('start')} to {p.get('finish')}, {str(p.get('status', '')).replace('_', ' ')}.")
        return re.sub(r"\s+", " ", txt), list(n.evidence_ids)

    def describe_project(self, meta: dict) -> tuple[str, list[str]]:
        types: dict[str, int] = {}
        for v in self.tags.values():
            types[v.get("type") or "unit"] = types.get(v.get("type") or "unit", 0) + 1
        top = ", ".join(f"{n} {t}{'s' if n > 1 else ''}" for t, n in sorted(types.items(), key=lambda x: -x[1])[:6])
        name = self.project.label if self.project else meta.get("name", "this project")
        levels = "; ".join(self.levels_label.get(x, x) for x in sorted(self.levels_label))
        txt = (f"{name}. Site records run from {str(meta.get('sim_start', ''))[:10]} to {str(meta.get('sim_end', ''))[:10]}; "
               f"{len(self.rooms)} rooms and areas, {len(self.tags)} tracked units ({top}). Levels: {levels}.")
        return txt, list(self.project.evidence_ids) if self.project else []

    def closest(self, tok: str, k: int = 3) -> list[str]:
        """Real planned tags nearest to an unknown one (same letter prefix first), for 'did you mean'."""
        from rapidfuzz import fuzz

        n = _norm(tok)
        pre = re.match(r"[A-Z]+", n)
        pool = [v["tag"] for v in self.tags.values()]
        same = [t for t in pool if pre and _norm(t).startswith(pre.group(0))]
        ranked = sorted(same or pool, key=lambda t: -fuzz.ratio(n, _norm(t)))
        return [t for t in ranked if fuzz.ratio(n, _norm(t)) >= 40][:k]

    def levels(self) -> set[str]:
        return set(self.room_level.values())

    def units_of_type(self, word: str) -> list[dict]:
        """All planned units whose type is this word or one of the engine's synonyms for it."""
        w = word.lower().rstrip("s") if word.lower() not in ("ups", "ats") else word.lower()
        canon = {w} | {k for k, syns in _TYPES.items() if w == k or w in syns or w + "s" in syns}
        for k in list(canon):
            canon |= set(_TYPES.get(k, ()))
        return sorted((v for v in self.tags.values() if (v.get("type") or "").lower() in canon
                       or any(c in (v.get("type") or "").lower().split() for c in canon if len(c) > 3)),
                      key=lambda v: v["tag"])

    def find_tags(self, text: str) -> tuple[list[dict], list[str]]:
        found, unknown = [], []
        spans: list[tuple[int, int]] = []
        for m in TAG_TOKEN.finditer(text):  # hyphenated / letter+digit tokens, longest first
            tok = m.group(0)
            hit = self.tags.get(_norm(tok))
            if hit:
                found.append(hit)
            elif not self._room_of(tok) and _norm(tok) not in self.records and \
                    not re.fullmatch(r"(?i)(L\d|day\d+|PO-?\d+.*|fd_.*)", tok):
                unknown.append(tok)
            spans.append(m.span())
        for m in re.finditer(r"\b[A-Za-z]{1,6}[ ]\d{1,4}[A-Za-z]{0,2}\b", text):  # spoken form "CH 4B", "UPS 2B"
            if any(a <= m.start() < b for a, b in spans) or re.fullmatch(
                    r"(?i)(day|room|bay|level|gate|pad|line|po|hall|yard|mech|on|at|in|the)\s?\d+\w*", m.group(0)):
                continue
            hit = self.tags.get(_norm(m.group(0)))
            if hit:
                found.append(hit)
        return list({h["id"]: h for h in found}.values()), unknown

    def _room_of(self, tok: str) -> str | None:
        n = _norm(tok)
        return next((r for r in self.rooms if _norm(r) == n), None)

    def find_room(self, text: str) -> str | None:
        for m in re.finditer(r"\b[A-Za-z0-9]{1,5}(?:-[A-Za-z0-9]+){1,3}\b", text):
            r = self._room_of(m.group(0))
            if r:
                return r
        low = text.lower()
        for rid, label in sorted(self.rooms.items(), key=lambda x: -len(x[1] or "")):
            if label and len(label) > 5 and label.lower() in low:
                return rid
        m = re.search(r"\b(?:room|rm|mech(?:anical)?|bay|hall|dh|gate|yard)\s*#?\s*(\d{1,3}[A-Za-z]?)\b", text, re.I)
        if m:
            num = m.group(1).upper()
            hits = [r for r in self.rooms if re.search(rf"(?:^|-)0*{re.escape(num)}$", r)]
            if len(hits) == 1:
                return hits[0]
        return None

    def siblings(self, tag: str) -> list[dict]:
        prefix = re.match(r"[A-Za-z]+-?\d*", tag)
        p = _norm(prefix.group(0)) if prefix else _norm(tag)[:3]
        return [v for k, v in self.tags.items() if k.startswith(p) and v["tag"] != tag]


YES = re.compile(r"^\s*(yes|yeah|yep|confirm(ed)?|go ahead|do it|log it|ok(ay)?|sure|correct|please do)\b", re.I)
NO = re.compile(r"^\s*(no|nope|cancel|don'?t|discard|never ?mind|stop)\b", re.I)
PRONOUN = re.compile(r"\b(it|its|it's|that one|this one|that unit|this unit|the same one|them|they|there)\b", re.I)
OTHER = re.compile(r"\b(the other|the others|other one|other ones|the rest)\b", re.I)
OTHER_MANY = re.compile(r"\b(other (two|three|four|ones)|the others|the rest|both of the others)\b", re.I)
GREET = re.compile(r"^\s*(hi|hey|hello|hiya|yo|howdy|good (morning|afternoon|evening)|morning|afternoon|sup|ok(ay)?|so|um+|uh+|"
                   r"quick question)\b[\s,!.:-]*", re.I)
SMALL = re.compile(r"^\s*(how are (you|ya)|how'?s it going|what'?s up|you there|are you there|test(ing)?)\W*$", re.I)
THANKS = re.compile(r"^\s*(thanks|thank you|thx|ty|cheers|great|perfect|cool|got it|ok(ay)?|that'?s all|that'?s it|bye|"
                    r"see (ya|you)|later)\b[\w\s,!.']{0,30}$", re.I)
WHY = re.compile(r"^\s*(and\s+)?(why|how come|what for|explain( that)?|what'?s the (reason|problem|issue))\b", re.I)
TODO = re.compile(r"\b(what should (i|we) do|what do (i|we) do|next steps?|what now|how do (i|we) fix|what'?s the fix|"
                  r"who do (i|we) (tell|call))\b", re.I)
SHOW = re.compile(r"^\s*(show me|proof|evidence|where'?s the proof|send me the (photo|proof))\b", re.I)
GROUP_TAIL = r"(stuff|things|situation|status|side|issues|lot|package)"
AGG = re.compile(r"\b(anything|any (issues?|problems?|concerns?|surprises?)|what'?s open|what is open|still open|whole site|"
                 r"everything|everywhere|site-?wide|open (items|issues|findings|problems)|"
                 r"worr(y|ied)|concern(ed|s)?|attention|watch out|keep an eye|what changed|what'?s new|changes|going on|"
                 r"status|update|outstanding|problems|issues|happened|overview|summary|rundown)\b", re.I)
CHANGE_WORDS = re.compile(r"\b(changed|changes|new|happened|update)\b", re.I)
CASUAL = [(r"\bwhere'?s\b", "where is"), (r"\bwhat'?s\b", "what is"), (r"\bhow'?s\b", "how is"),
          (r"\bwho'?s\b", "who is"), (r"\bthat'?s\b", "that is"), (r"\bu\b", "you"), (r"\br\b", "are"),
          (r"\bpls\b|\bplz\b", "please"), (r"\bgonna\b", "going to"), (r"\bwanna\b", "want to"), (r"\bya\b", "you")]
_ORD = {"first": 1, "1st": 1, "ground": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4}
SEV_RANK = {"critical": 0, "high": 1, "medium": 2, "info": 3}


DESCRIBE = re.compile(r"\b(what is|what are|what's|whats|tell me (about|more)|describe|info (on|about)|details (on|about)|"
                      r"status of|what about|how about|anything on)\b", re.I)
PROJECT_Q = re.compile(r"\b(what('?s| is) (this|the) (project|job)|about (this|the) (project|job|site)|summari[sz]e|overview|"
                       r"big picture|rundown|what are we building)\b", re.I)
COUNT = re.compile(r"\bhow many\s+([a-z][a-z ]*?)(?:\s+(?:are|is|do|does|have|on|in|at|we|there)\b|\?|$)", re.I)
LEVEL_WHAT = re.compile(r"\bwhat('?s| is| do we have)? (?:on|at|in) (?:the )?(?:level|floor|lvl)\s*(\d)\b|"
                        r"\bwhat('?s| is)? (?:on|at|in) (?:the )?(first|second|third|fourth|ground) (?:floor|level)\b", re.I)
GENERAL = re.compile(r"^\s*(what('?s| is| are| does)\s+(a|an|the)?\s*[a-z]|why (do|does|is|are|would)\b|how (do|does|is|are)\b|"
                     r"explain\b|define\b|what does .* mean|difference between)", re.I)
NO_MATCH_TALK = re.compile(r"\b(no match|nothing (in the (project |site )?records )?matches|not (found )?in the (project |site )?records|"
                           r"(does ?n[o']t|did ?n[o']t) (exist|appear|show up)|no record of)\b", re.I)


def smalltalk(q: str) -> tuple[str, list[str]] | None:
    """Greetings, small talk and thanks get a short human reply that steers back to the site. No tools."""
    rest = GREET.sub("", q, count=1).strip(" ,.!?")
    if THANKS.match(q) and "?" not in q and not re.search(r"\b(where|what|who|which|why|is|are|did|any)\b", q, re.I):
        return "Anytime. Shout if anything else comes up on site.", ["What should I worry about today?"]
    if not rest or SMALL.match(rest) or (GREET.match(q) and len(rest.split()) <= 1 and not re.search(r"\d", rest)):
        return ("Hi! I can tell you where any piece of equipment is, what's in a room, what was decided on site, "
                "or what needs attention today. What do you need?",
                ["What should I worry about today?", "What changed today?"])
    return None


def tidy(q: str) -> str:
    """Casual phrasing and typos -> something the rules can read. The original wording is kept for the answer."""
    from rapidfuzz import fuzz

    t = GREET.sub("", q, count=1).strip() or q
    for rx, to in CASUAL:
        t = re.sub(rx, to, t, flags=re.I)
    targets = set(EQUIP_WORDS) | {w + "s" for w in EQUIP_WORDS if " " not in w} | {
        "level", "floor", "yard", "warehouse", "decided", "decision", "delivery", "worry", "sorted", "generator"}
    out = []
    for w in t.split():
        core = re.sub(r"[^A-Za-z]", "", w).lower()
        if len(core) >= 5 and core not in targets and not re.search(r"\d", w):
            best = max(targets, key=lambda x: fuzz.ratio(core, x))
            if fuzz.ratio(core, best) >= 85:
                w = w.lower().replace(core, best)
        out.append(w)
    return " ".join(out)


def group_in(q: str, vocab: "Vocab") -> tuple[str, list[dict]] | None:
    """'the generators', 'generator stuff', 'all the chillers' -> every unit of that type."""
    words = sorted({w for w in EQUIP_WORDS if " " in w or len(w) > 2}, key=len, reverse=True)
    alt = "|".join(re.escape(w) for w in words)
    m = (re.search(rf"\b(?:all|every|each|both|any of)\s+(?:the\s+|of the\s+|our\s+)?({alt})s?\b", q, re.I)
         or re.search(rf"\b({alt})\s+{GROUP_TAIL}\b", q, re.I)
         or re.search(rf"\b(?:the\s+)?({alt})s\b(?!\s+(?:in|at)\s+\w+-)", q, re.I))
    if not m:
        return None
    units = vocab.units_of_type(m.group(1))
    return (m.group(1).lower(), units) if len(units) >= 2 else None


def scope_in(q: str, vocab: "Vocab", now: datetime, tz: ZoneInfo, sim_start: datetime | None,
             force: bool = False) -> dict | None:
    """'anything to worry about on level 1 today?' -> {levels, label, window}. None when not an aggregate question."""
    if not (AGG.search(q) or force):
        return None
    levels: set[str] | None = None
    label = "the project"
    lv = vocab.levels()
    m = re.search(r"\b(?:level|lvl|floor)\s*(\d)\b|\bL(\d)\b(?!-)|\b(first|second|third|fourth|ground|1st|2nd|3rd|4th)\s+(?:floor|level)\b", q, re.I)
    if m:
        n = m.group(1) or m.group(2) or _ORD[m.group(3).lower()]
        if f"L{n}" in lv:
            levels, label = {f"L{n}"}, f"Level {n}"
    elif re.search(r"\b(yards?|laydown|gate|outside|exterior)\b", q, re.I):
        site = {x for x in lv if not re.fullmatch(r"L\d+", x) and x not in ("WH",)} or None
        levels, label = site, "the yards and laydown"
    elif re.search(r"\b(warehouse|off-?site)\b", q, re.I) and "WH" in lv:
        levels, label = {"WH"}, "the warehouse"
    loc = now.astimezone(tz)
    day0 = datetime(loc.year, loc.month, loc.day, tzinfo=tz)
    window, wlabel = None, None
    if re.search(r"\btoday|this morning|so far\b", q, re.I):
        window, wlabel = (day0, now), "today"
    elif re.search(r"\byesterday\b", q, re.I):
        window, wlabel = (day0 - timedelta(days=1), day0), "yesterday"
    elif re.search(r"\bthis week\b", q, re.I):
        window, wlabel = (day0 - timedelta(days=loc.weekday()), now), "this week"
    else:
        for i, wd in enumerate(WEEKDAYS):
            mm = re.search(rf"\b(on|since|last)\s+{wd}\b", q, re.I)
            if mm:
                d = day0 - timedelta(days=(loc.weekday() - i) % 7)
                window = (d, now) if mm.group(1).lower() == "since" else (d, d + timedelta(days=1))
                wlabel = f"{'since' if mm.group(1).lower() == 'since' else 'on'} {wd.title()}"
                break
    return {"levels": sorted(levels) if levels else None, "label": label,
            "window": [window[0].isoformat(), window[1].isoformat()] if window else None, "window_label": wlabel,
            "changes": bool(CHANGE_WORDS.search(q))}


def split_parts(q: str) -> list[str]:
    parts = re.split(r"\?\s+(?=\S)|;\s*|,?\s+and\s+(?=(?:where|what|who|when|why|is|are|did|has|how|which)\b)", q, flags=re.I)
    return [p.strip() for p in parts if p and len(p.split()) >= 2]
HERE = re.compile(r"\b(here|this room|in here|this area|where i am)\b", re.I)
TELL = re.compile(r"\b(we|i|they|crew)\s+(just\s+|have\s+|'ve\s+)?(moved|set|installed|delivered|received|relocated|put|dropped|"
                  r"unloaded|staged|placed|returned)\b|\b(just|has|have)\s+(arrived|been delivered|been damaged)\b|"
                  r"\barrived damaged\b|\b(log|record|report|note) (this|that)\b|\bfyi\b", re.I)
INTENTS = {
    "explain": re.compile(r"\bfd_[0-9a-f]{6,}\b|\b(explain|why is (that|it) flagged)\b", re.I),
    "decisions": re.compile(r"\b(decid\w*|decision\w*|said|agree\w*|instruct\w*|told|who (moved|changed|approved)|why (was|is|did) .* moved)\b", re.I),
    "where": re.compile(r"\b(where|find|locat\w*|which (room|bay|yard|area)|stored|sitting)\b", re.I),
    "verify": re.compile(r"\b(verify|check|right (place|room|spot|one|unit)|supposed|belong\w*|correct|wrong|should)\b", re.I),
    "room": re.compile(r"\bwhat('s| is| was| else)? (is )?(in|at)\b|\binventory\b|\bwhat else\b", re.I),
    "changes": re.compile(r"\b(what'?s new|chang\w*|latest|today|happen\w*|updates?|open findings|issues|problems|attention|"
                          r"need\w* a person|needs? human)\b", re.I),
}


# work intents (deterministic, read-only: no model call). Kept narrow so ordinary questions never match.
TASKS = re.compile(r"\b(my (tasks?|tickets?|work|jobs?|to-?do)|what'?s on me|what is on me|what do i have( to do)?|"
                   r"(what'?s|what is|anything) waiting on me|on my plate|on my (check)?list|my checklist)\b", re.I)
BLOCKING = re.compile(r"\b(what'?s blocking|what is blocking|what blocks|who'?s blocking|who is blocking|"
                      r"what'?s holding up|what is holding up|why can'?t (we|they|i|the crew))\b", re.I)
NEXT_STEP = re.compile(r"\b(what do i do next|what should i do next|what'?s next for me|what is next for me|"
                       r"my next step|next step for me|what'?s my next step)\b", re.I)
TICKET_READS = ("list", "get")


def _need_by_text(iso_s: str | None, tz: ZoneInfo) -> str | None:
    if not iso_s:
        return None
    d = datetime.fromisoformat(iso_s).astimezone(tz)
    h = d.hour % 12 or 12
    hm = f"{h}" if d.minute == 0 else f"{h}:{d.minute:02d}"
    return f"{d:%a} {d.day} {d:%b} {hm} {'am' if d.hour < 12 else 'pm'}"


CODE_WORDS = [  # generic words for each finding type (no project data)
    ("INSTALL_BEFORE_APPROVAL", r"before (its |the )?(submittal|approval)|without (an )?approv|not approved"),
    ("SHORT_SHIPMENT", r"\bshort\b|missing from (a |the )?deliver|fewer than"),
    ("OVER_SHIPMENT", r"over[- ]?ship|too many|extra (units|items|lengths)"),
    ("DAMAGED_ON_ARRIVAL", r"damag"),
    ("WRONG_LOCATION", r"wrong (room|location|place|spot)|should not be there|shouldn'?t be there|misplaced"),
    ("AREA_NOT_READY", r"not ready|ready (for|to)|pad .*(cur|pour)"),
    ("SPEC_MISMATCH", r"wrong (model|rating|size|spec)|spec(ification)? mismatch|doesn'?t match the (order|submittal|spec)"),
    ("STALE_RECORD", r"stale|out of date|records? (are |is )?wrong"),
    ("CONFLICTING_DECISIONS", r"conflict|contradict"),
    ("DECISION_NOT_IN_SYSTEM", r"not in the (system|records)|never (made it|reached) (into )?the (system|records)"),
    ("UNMATCHED_ITEM", r"unmatched|unknown item|not on (any|the) (po|order)"),
]


def codes_in(q: str) -> list[str]:
    return [c for c, rx in CODE_WORDS if re.search(rx, q, re.I)]


def parse_when(q: str, now: datetime, tz: ZoneInfo, sim_start: datetime | None) -> datetime | None:
    ql = q.lower()
    loc_now = now.astimezone(tz)

    def eod(d) -> datetime:
        return datetime(d.year, d.month, d.day, 23, 59, 59, tzinfo=tz)

    m = re.search(r"\bday\s+(\d{1,2})\b", ql)
    if m and sim_start:
        return eod((sim_start.astimezone(tz) + timedelta(days=int(m.group(1)) - 1)).date())
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", ql)
    if m:
        return eod(datetime(int(m.group(1)), int(m.group(2)), int(m.group(3))).date())
    ds = _dates(ql)
    if ds:
        mo, dd = sorted(ds)[0]
        return eod(datetime(loc_now.year, mo, dd).date())
    if "yesterday" in ql:
        return eod((loc_now - timedelta(days=1)).date())
    for i, wd in enumerate(WEEKDAYS):
        if re.search(rf"\b(on |last )?{wd}\b", ql):
            back = (loc_now.weekday() - i) % 7
            return eod((loc_now - timedelta(days=back)).date())
    if re.search(r"\b(right now|currently|now|today)\b", ql):
        return None
    return None


class AskAgent:
    """One project. Uses an MCP client session for every graph call."""

    def __init__(self, project_id: str, client: Any, model: Any = "default"):
        self.pid = project_id
        self.client = client
        self.model = default_model() if model == "default" else model
        self.sessions = SessionStore(project_id)

    # ------------------------------------------------------------ MCP gateway

    async def call(self, tool: str, args: dict) -> Envelope:
        args = {k: v for k, v in args.items() if v not in (None, "", [])}
        args["project_id"] = self.pid
        if tool == "tickets" and args.get("action") not in TICKET_READS:
            from strata.mcp_server import error_envelope

            return error_envelope(tool, self.pid, "Ask only reads tickets (list, get); it never changes one.")
        try:
            r = await self.client.call_tool(tool, args)
            if r.structured_content:
                return Envelope.model_validate(r.structured_content)
            msg = r.content[0].text if r.content else "no content"
        except Exception as exc:  # protocol / validation failure
            msg = f"{type(exc).__name__}: {exc}"
        from strata.mcp_server import error_envelope

        return error_envelope(tool, self.pid, f"Tool call failed: {msg}"[:400])

    async def _project(self) -> dict:
        res = await self.client.read_resource("strata://projects")
        env = Envelope.model_validate_json(res.contents[0].text)
        meta = next((p for p in env.timeline or [] if p.get("project_id") == self.pid), {})
        return meta

    _vocab_cache: dict[str, tuple[float, Vocab, dict]] = {}

    async def _context(self) -> tuple[Vocab, dict]:
        hit = self._vocab_cache.get(self.pid)
        if hit and time.monotonic() - hit[0] < 600:
            return hit[1], hit[2]
        meta = await self._project()
        snap = await self.call("site_snapshot", {"layer": "planned", "max_nodes": 5000})
        v = Vocab(snap)
        self._vocab_cache[self.pid] = (time.monotonic(), v, meta)
        return v, meta

    async def _tools(self) -> list[dict]:
        out = []
        for t in (await self.client.list_tools()).tools:
            if t.name in PLANNER_TOOLS:
                out.append({"name": t.name, "description": (t.description or "")[:900],
                            "parameters": _clean_schema(t.input_schema)})
        return out

    # ------------------------------------------------------------ the turn

    async def turn(self, question: str | None = None, *, audio: Path | None = None, image: Path | None = None,
                   session_id: str | None = None, room_hint: str | None = None, role: str | None = None,
                   emit: Callable[[str, Any], Awaitable[None] | None] | None = None,
                   entity_hint: str | None = None) -> Envelope:
        t0 = time.perf_counter()
        usage = Usage()
        sid, state = self.sessions.get(session_id)

        async def say(event: str, data: Any):
            if emit:
                r = emit(event, data)
                if asyncio.iscoroutine(r):
                    await r

        for f in (audio, image):
            if f is not None and not Path(f).is_file():
                from strata.mcp_server import error_envelope

                return error_envelope("ask_site", self.pid, f"Not found: attached file {f}")
        vocab, meta = await self._context()
        tz = ZoneInfo(meta.get("timezone") or "UTC")
        sim_start = datetime.fromisoformat(meta["sim_start"]) if meta.get("sim_start") else None
        now_env = await self.call("get_changes", {"limit": 1})
        now = now_env.as_of
        facts = Facts(tz)
        ask_ev: list[Evidence] = []
        steps: list[AskStep] = []
        envs: list[tuple[str, Envelope]] = []

        # 1. normalize ------------------------------------------------
        q = (question or "").strip()
        sources = ["text"] if q else []
        transcript_id = image_id = None
        image_ex = None
        if audio is not None:
            sources.append("audio")
            try:
                wav = to_wav(audio)
                ex = perceive(wav, "voice", usage)
                segs = [s for s in ex.segments if s.text.strip()]
                heard = " ".join(s.text.strip() for s in segs)
                if heard:
                    ev = _ask_evidence(wav, "audio", Locator(t_start=segs[0].t_start, t_end=segs[-1].t_end), heard, ex.model)
                    ask_ev.append(ev)
                    transcript_id = ev.id
                    q = f"{q} {heard}".strip() if q else heard
                await say("transcript", {"text": heard, "evidence_id": transcript_id})
            except Exception as e:
                usage.notes.append(f"transcription failed: {e}")
        if image is not None:
            sources.append("image")
            kind = "nameplate" if re.search(r"\b(nameplate|plate|label|serial|tag)\b", q, re.I) else \
                "slip" if re.search(r"\b(slip|ticket|bill of lading|bol|delivery note)\b", q, re.I) else "photo"
            try:
                image_ex = perceive(image, kind, usage)
                read = _describe_extraction(image_ex)
                bbox = next((it.loc.bbox for it in image_ex.items if it.loc.bbox), None)
                ev = _ask_evidence(image, "image", Locator(bbox=bbox), read or "photo (nothing legible)", image_ex.model)
                ask_ev.append(ev)
                image_id = ev.id
                if read:
                    facts.add(f"The photo shows: {read}", [ev.id], "photo", weight=2)
            except Exception as e:
                usage.notes.append(f"image reading failed: {e}")
                ev = _ask_evidence(image, "image", Locator(), "photo (not read)", None)
                ask_ev.append(ev)
                image_id = ev.id
        for ev in ask_ev:
            save_ask_evidence(self.pid, ev)
        if not q and image is not None:
            q = "What is this, and is it in the right place?"
        source = "mixed" if len(sources) > 1 else (sources[0] if sources else "text")

        def finish(**kw) -> Envelope:
            return self._respond(sid, state, q, source, transcript_id, image_id, facts, steps, envs, ask_ev,
                                 usage, now, t0, room_hint, **kw)

        if not q:
            return await self._emit_final(say, finish(text="I didn't catch a question. Could you say or type it again?",
                                                      needs_human=True, abstain=True,
                                                      human_question="What would you like to know about the site?"))

        # 2. pending: confirmation of a draft, or the answer to a clarifying question --------
        pending = state.get("pending")
        forced: list[dict] = []
        if pending and pending.get("type") == "draft":
            if YES.match(q):
                return await self._emit_final(say, await self._confirm_draft(pending, state, facts, steps, envs, finish, say))
            state["pending"] = None
            if NO.match(q):
                return await self._emit_final(say, finish(text="Okay, I did not log anything.", plain=True))
        elif pending and pending.get("type") == "clarify":
            pick = _pick_candidate(q, pending["candidates"])
            if pick:
                forced = [pick]
                q = pending["question"]
                state["pending"] = None
            else:
                state["pending"] = None

        self._labels = vocab.rooms
        # 2b. small talk, thanks, casual phrasing ------------------------
        st = smalltalk(q) if image is None and not forced else None
        if st:
            return await self._emit_final(say, finish(text=st[0], plain=True, follow=st[1], smalltalk=True))
        rq = tidy(q)

        # 2c. work: "what's on me", "what's blocking X" (read-only tickets / dependencies, no model) ----------
        if image is None and not forced and NEXT_STEP.search(q) and role:  # Build Steps: the next step card
            env, _ = await self._run_step("build_steps", {"action": "next", "crew": role}, steps, envs, facts, say)
            if env.status == Status.ok:
                card = next((r for r in env.timeline or [] if r.get("kind") == "next"), None)
                if card:
                    facts.add(env.summary, [], "build_steps", weight=4)
                return await self._emit_final(say, finish(text=env.summary, plain=True,
                                                          follow=["What's on me?"] + ([f"What's blocking {card['element']}?"]
                                                                                      if card else [])))
        if image is None and not forced and (TASKS.search(q) or BLOCKING.search(q)):
            work = await self._work(q, rq, role, vocab, tz, steps, envs, facts, say)
            if work is not None:
                return await self._emit_final(say, finish(**work))

        # 3. resolve references ----------------------------------------
        self._entity_hint = entity_hint
        refs = await self._resolve(rq, state, vocab, room_hint, image_ex, forced, now, tz, sim_start, steps, envs, facts)
        refs["records"] = [n.id for n in vocab.find_records(rq)]
        if not refs["entities"] and not refs.get("clarify"):
            refs["scope"] = scope_in(rq, vocab, now, tz, sim_start, force=bool(PROJECT_Q.search(rq) or LEVEL_WHAT.search(rq)))
            if refs["scope"] and refs.get("room"):
                refs["scope"] = None  # a named room is answered by verify_location, not a level sweep
            if not refs.get("scope") and (state.get("last_findings") or (state.get("focus") or {}).get("entities")):
                refs["followup"] = "why" if WHY.match(rq) else "todo" if TODO.search(rq) else "show" if SHOW.match(rq) else None
        await say("resolved", {"entities": [e["tag"] for e in refs["entities"]], "room": refs["room"],
                               "as_of": refs["as_of"], "clarify": refs.get("clarify")})
        if refs.get("clarify"):
            c = refs["clarify"]
            state["pending"] = {"type": "clarify", "question": q, "candidates": c["candidates"]}
            names = " or ".join(x["tag"] for x in c["candidates"][:4])
            return await self._emit_final(say, finish(text=c["question"], needs_human=True, human_question=c["question"], refs=refs,
                                                      plain=True, follow=[f"I mean {x['tag']}" for x in c["candidates"][:3]],
                                                      clarify_names=names))

        # 4. telling ---------------------------------------------------
        if TELL.search(q) and not re.search(r"\?\s*$", q):
            draft = await self._draft(q, refs, audio, image, room_hint, now, tz)
            if draft:
                state["pending"] = {"type": "draft", **draft}
                where = f" in {draft['location_hint']}" if draft.get("location_hint") else ""
                text = (f"I can log this as a {draft['kind']} capture{where}: \"{draft['note']}\". "
                        "Say confirm to add it to the site record, or cancel.")
                return await self._emit_final(say, finish(text=text, needs_human=True, plain=True, draft=draft, refs=refs,
                                                          human_question="Confirm logging this capture to the site record?"))

        po_lines = [nid for nid in refs.get("records", []) if nid.startswith("po:")]
        quantity_question = re.search(r"\b(how many|how much|quantity|count|number of)\b", q, re.I)
        if po_lines and quantity_question and re.search(r"\b(received|counted|arrived|delivered|shipped|receipt)\b", q, re.I):
            line = re.search(r"\bline\s+(\d+)\b", q, re.I)
            if line:
                po_lines = [nid for nid in po_lines if nid.rsplit("#", 1)[-1] == line.group(1)]
            if not po_lines:
                return await self._emit_final(say, finish(text="The site records do not show that purchase-order line.",
                                                          needs_human=True, refs=refs, plain=True))
            env, used = await self._run_step("graph_context", {"po_lines": po_lines, "as_of": refs["as_of"]},
                                             steps, envs, facts, say)
            if env.status in (Status.ok, Status.needs_human):
                return await self._emit_final(say, finish(composed={"text": env.summary, "facts": used}, refs=refs,
                                                          needs_human=env.needs_human, human_question=env.human_question))
            return await self._emit_final(say, finish(text="I can't confirm the receipt quantities from the site records.",
                                                      needs_human=True, refs=refs, plain=True))

        facts.codes = refs.get("codes") or []
        facts.followup = refs.get("followup")
        self._describe(rq, refs, vocab, meta, facts)
        self._facts_ref = facts
        if self._is_general(rq, refs):
            return await self._emit_final(say, await self._general(rq, usage, finish))
        await self._prefetch(rq, refs, state, vocab, now, tz, steps, envs, facts, say)
        parts = split_parts(rq)
        # 5. plan + act ------------------------------------------------
        planner = "rules"
        final: dict | None = None
        if self.model is not None:
            try:
                final = await self._plan_model(q, refs, state, role, room_hint, meta, now, tz, image_ex, facts, steps,
                                               envs, usage, say)
                planner = "gemini"
            except ModelUnavailable as e:
                usage.notes.append(f"planner fell back to rules: {e}")
                planner = "rules (model unavailable)"
        if (not envs or planner.startswith("rules")) and not refs.get("prefetched"):
            plans = [(rq, refs)]
            if len(parts) > 1 and planner.startswith("rules"):  # answer each part of a multi-part question
                plans = []
                for part in parts[:3]:
                    pr = await self._resolve(part, state, vocab, room_hint, None, [], now, tz, sim_start, steps, envs, facts)
                    plans.append((part, pr))
                    for e in pr["entities"]:
                        if e["id"] not in {x["id"] for x in refs["entities"]}:
                            refs["entities"].append(e)
            for part_q, part_refs in plans:
                for tool, args in rule_plan(part_q, part_refs, state):
                    if len([s for s in steps if s.tool != "resolve_reference"]) >= MAX_STEPS:
                        break
                    await self._run_step(tool, args, steps, envs, facts, say)

        # 6. compose + verify + respond ----------------------------------
        return await self._emit_final(say, finish(composed=final, refs=refs, planner=planner))

    # ------------------------------------------------------------ work intents

    async def _work(self, q, rq, role, vocab: "Vocab", tz, steps, envs, facts, say) -> dict | None:
        """Tickets for the asking role, or the blocking sentence for an item. Read-only, deterministic."""
        if BLOCKING.search(q):
            tags, _ = vocab.find_tags(rq)
            if not tags:  # a building element (Build Steps): "why can't we strip F-C4?"
                m = re.search(r"\b([A-Z]{1,4}-[A-Z0-9]{1,4}(?:-[A-Z0-9]{1,4})?)\b", q.upper())
                if m:
                    env, _ = await self._run_step("build_steps", {"action": "why_blocked", "element": m.group(1)},
                                                  steps, envs, facts, say)
                    if env.status == Status.ok:
                        return {"text": env.summary, "plain": True, "follow": ["What do I do next?"]}
                return None  # no item named: the normal path answers it
            tag = tags[0]["tag"]
            env, _ = await self._run_step("dependencies", {"tag": tag}, steps, envs, facts, say)
            refs = {"entities": [{"id": tags[0]["id"], "tag": tag}], "room": None, "as_of": None, "unknown": []}
            if env.status == Status.ok:
                return {"text": env.summary, "plain": True, "refs": refs,
                        "follow": [f"Where is {tag}?", "What's on me?"]}
            return {"text": f"{tag} has no ordered steps in the schedule.", "plain": True, "refs": refs}
        if not role:
            return {"text": "Who are you on site? Pick your role, then ask again.", "plain": True, "needs_human": True,
                    "human_question": "Which role should I look up?"}
        who = role.replace("_", " ")
        env, _ = await self._run_step("tickets", {"action": "list", "role": role}, steps, envs, facts, say)
        if env.status == Status.error:
            return {"text": "I couldn't read the work list just now.", "plain": True}
        rows = env.timeline or []
        if not rows:
            return {"text": f"Nothing is waiting on the {who} right now.", "plain": True}
        # the person's own work first (doer, or the proof waiting on them), then by severity and need-by
        mine = lambda r: r["doer"]["role"] == role or (r["verifier_role"] == role and r["state"] == "proof_submitted")
        rows = sorted(rows, key=lambda r: (SEV_RANK.get(r.get("severity"), 9), not mine(r), not r.get("interrupt"),
                                           r.get("need_by") or "9999"))
        lines = []
        for r in rows[:3]:
            nb = _need_by_text(r.get("need_by"), tz)
            line = r["title"].rstrip(".") + (f", needed by {nb}" if nb else "")
            facts.add(line, list(r.get("evidence_ids") or [])[:4], "tickets", weight=4)
            lines.append(line)
        head = f"{len(rows)} ticket{'s' if len(rows) != 1 else ''} for the {who}."
        text = f"{head} First: {lines[0]}." + (f" Then: {'; '.join(lines[1:])}." if len(lines) > 1 else "")
        tags = [{"id": r["subject"]["id"], "tag": r["subject"].get("tag") or r["subject"]["label"]}
                for r in rows[:3] if r.get("subject")]
        refs = {"entities": tags, "room": None, "as_of": None, "unknown": []}
        follow = [f"What's blocking {tags[0]['tag']}?"] if tags else []
        return {"text": text, "plain": True, "refs": refs, "follow": follow}

    # ------------------------------------------------------------ steps

    async def _run_step(self, tool: str, args: dict, steps, envs, facts, say) -> tuple[Envelope, list[int]]:
        env = await self.call(tool, args)
        steps.append(AskStep(tool=tool, args={k: v for k, v in args.items() if k != "project_id"},
                             status=env.status, summary=env.summary[:300]))
        envs.append((tool, env))
        ns = facts.from_envelope(tool, env)
        await say("step", {"tool": tool, "args": args, "status": env.status.value, "summary": env.summary})
        return env, ns

    async def _resolve(self, q, state, vocab: Vocab, room_hint, image_ex, forced, now, tz, sim_start, steps, envs, facts) -> dict:
        focus = state.get("focus") or {}
        alternatives: list[str] = []
        ents, unknown = ([], []) if forced else vocab.find_tags(q)
        ents = forced or ents
        how = "named" if ents else None
        conf = 1.0
        clarify = None
        room = vocab.find_room(q) or (room_hint if room_hint and HERE.search(q) else None)
        # photo: "this unit" + what the plate says
        if not ents and image_ex is not None:
            read = _describe_extraction(image_ex) + " " + " ".join(t.text for t in image_ex.texts)
            exact, odd = vocab.find_tags(read)
            if exact:
                ents, how = exact[:2], "photo"
            tries = [] if exact else odd[:1] + [
                " ".join(x.value for x in (it.manufacturer, it.model, it.serial) if x and x.value) for it in image_ex.items[:2]]
            for text in tries:
                if not text.strip():
                    continue
                env, _ = await self._run_step("resolve_reference", {"text": text, "room_hint": room_hint}, steps, envs, facts, _noop)
                if env.status == Status.ok and env.entities:
                    e = env.entities[0]
                    ents.append({"id": e.id, "tag": e.tag or e.label, "label": e.label})
                    how, conf = "photo", min(conf, env.confidence or 1.0)
                elif env.status == Status.needs_human and env.entities:
                    clarify = {"question": env.human_question or "Which one is in the photo?",
                               "candidates": [{"id": e.id, "tag": e.tag or e.label} for e in env.entities[:4]]}
                break
        # a group: "the generators", "generator stuff" -> the whole set
        group = None
        if not ents and not clarify and image_ex is None:
            g = group_in(q, vocab)
            if g:
                group = g[0]
                ents, how = [{"id": u["id"], "tag": u["tag"]} for u in g[1][:8]], "group"
        # pronouns / "the other one" / ordinals against conversation memory
        if not ents and not clarify:
            alts = [a for a in state.get("alternates", []) if a["id"] not in {e["id"] for e in focus.get("entities", [])}] or \
                [a for a in state.get("mentioned", []) if a["id"] not in {e["id"] for e in focus.get("entities", [])}]
            if OTHER_MANY.search(q) and alts:
                ents, how = alts[:4], "the others"
                if len(alts) > 1:
                    group = "others"
            elif OTHER.search(q):
                if not alts and focus.get("entities"):
                    alts = [{"id": s["id"], "tag": s["tag"]} for s in vocab.siblings(focus["entities"][0]["tag"])]
                if len(alts) == 1:
                    ents, how = [alts[0]], "the other one"
                elif alts:
                    clarify = {"question": "Which one do you mean: " + " or ".join(a["tag"] for a in alts[:4]) + "?",
                               "candidates": alts[:4]}
            elif m := re.search(r"\b(first|second|third|1st|2nd|3rd)\b", q, re.I):
                idx = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2}[m.group(1).lower()]
                pool = state.get("alternates") or []
                if idx < len(pool):
                    ents, how = [pool[idx]], "ordinal"
            elif PRONOUN.search(q) and focus.get("entities"):
                ents, how = list(focus["entities"]), "pronoun"
        hint = getattr(self, "_entity_hint", None)
        if not ents and not clarify and hint and not OTHER.search(q):
            hinted, _ = vocab.find_tags(hint)
            if hinted:  # the UI says which unit the person is looking at
                ents, how = [{"id": h["id"], "tag": h["tag"]} for h in hinted[:2]], "hint"
        # descriptive phrase -> engine resolver ("the big Trane unit")
        if not ents and not clarify:
            m = re.search(r"\b(?:the|this|that|our|a|an)\s+((?:[\w-]+\s+){0,3}?(?:%s)s?)\b" % "|".join(EQUIP_WORDS), q, re.I)
            if m and GENERAL.match(q) and re.match(r"(?i)an?\b", m.group(0)) and not re.search(
                    r"\b(our|this|that|the|here|site)\b", q, re.I):
                m = None  # "why does a transformer need a pad?" is about transformers in general
            phrase = m.group(1) if m else (unknown[0] if unknown else None)
            generic = bool(m) and not (set(re.findall(r"[a-z0-9-]+", phrase.lower())) - set(EQUIP_WORDS) -
                                       {"right", "correct", "wrong", "same", "new", "s", "one", "equipment"})
            if phrase and not (generic and room):
                env, _ = await self._run_step("resolve_reference", {"text": phrase, "room_hint": room_hint or room,
                                                                    "context_entities": [e["id"] for e in focus.get("entities", [])]},
                                              steps, envs, facts, _noop)
                rows = env.timeline or []
                clear_lead = (env.status == Status.needs_human and len(rows) >= 1 and rows[0].get("score", 0) >= 0.6
                              and (len(rows) == 1 or rows[0]["score"] - rows[1].get("score", 0) >= config.LINK_MARGIN))
                if (env.status == Status.ok or clear_lead) and env.entities:
                    # a tentative reference with a clear lead is answered (with its lower confidence) rather than
                    # turned into a pick-list question; the low confidence still asks for confirmation
                    e = env.entities[0]
                    ents, how, conf = [{"id": e.id, "tag": e.tag or e.label}], ("resolved" if env.status == Status.ok
                                                                                else "tentative"), env.confidence
                elif env.status == Status.needs_human and env.entities:
                    cands = [{"id": e.id, "tag": e.tag or e.label} for e in env.entities[:4]]
                    lead, rest = await self._salience(cands, focus, steps)
                    if lead:  # one candidate clearly matters more right now: answer it, name the others
                        ents, how, conf = [lead], "salient", max(min(env.confidence or 0.8, 0.9), 0.8)
                        state["alternates"] = rest
                        alternatives = [r["tag"] for r in rest[:3]]
                    else:
                        clarify = {"question": env.human_question or f"Which one is '{phrase}'?", "candidates": cands}
                        state["alternates"] = cands
                state.setdefault("resolved", {})[phrase.lower()] = ents[0]["id"] if ents else None
        if not room and not ents and focus.get("room") and (PRONOUN.search(q) or HERE.search(q)):
            room = focus["room"]
        as_of = parse_when(q, now, tz, sim_start)
        if as_of is None and re.search(r"\b(then|that day|at that time)\b", q, re.I) and focus.get("as_of"):
            as_of = datetime.fromisoformat(focus["as_of"])
        if as_of and as_of > now:
            as_of = None
        return {"entities": [{"id": e["id"], "tag": e["tag"]} for e in ents], "unknown": unknown, "room": room,
                "codes": codes_in(q), "group": group, "alternatives": alternatives,
                "as_of": as_of.isoformat() if as_of else None, "how": how, "confidence": conf, "clarify": clarify}

    def _describe(self, q: str, refs: dict, vocab: Vocab, meta: dict, facts: Facts) -> None:
        """Facts straight from the planned graph (fetched over MCP): what a room, unit, record or the project is."""
        lead = bool(DESCRIBE.search(q)) and not refs.get("group")
        if PROJECT_Q.search(q):
            t, ev = vocab.describe_project(meta)
            facts.add(t, ev, "planned", weight=9)
        m = COUNT.search(q)
        if m:
            word = m.group(1).strip().lower()
            if re.match(r"rooms?|areas?|spaces?", word):
                scope = refs.get("scope") or {}
                rooms = [r for r in vocab.rooms if not scope.get("levels") or vocab.room_level.get(r) in scope["levels"]]
                facts.add(f"There are {len(rooms)} rooms and areas" + (f" on {scope.get('label')}" if scope.get("levels") else "")
                          + f": {', '.join(sorted(rooms)[:12])}.", [], "planned", weight=9)
            else:
                units = vocab.units_of_type(word.split()[-1])
                if units:
                    facts.add(f"There are {len(units)} {word.rstrip('s')}s in the planned records: "
                              + ", ".join(u["tag"] for u in units) + ".", [e for u in units for e in (u.get("ev") or [])][:6],
                              "planned", weight=9)
                    refs["prefetched"] = True
        lm = LEVEL_WHAT.search(q)
        if lm:
            n = lm.group(2) or _ORD[lm.group(4).lower()]
            rooms = sorted(r for r, lv in vocab.room_level.items() if lv == f"L{n}")
            eqs = sorted(v["tag"] for v in vocab.tags.values() if v.get("room") in rooms)
            if rooms:
                facts.add(f"{vocab.levels_label.get(f'L{n}', f'Level {n}')}: rooms {', '.join(rooms)}; equipment planned there: "
                          f"{', '.join(eqs) or 'none'}.", [], "planned", weight=9)
        if refs.get("room"):
            t, ev = vocab.describe_room(refs["room"])
            facts.add(t, ev, "planned", weight=9 if lead and not refs["entities"] else 1)
        for tok in refs.get("unknown", [])[:1]:
            near = vocab.closest(tok)
            if near:
                facts.add(f"'{tok}' is not a tag in this project; the closest real tags are {', '.join(near)}.", [],
                          "planned", weight=4)
        for e in refs["entities"][:3] if lead and not refs.get("group") else []:  # only when asked what a unit is
            t, ev = vocab.describe_unit(e["tag"])
            facts.add(t, ev, "planned", weight=8 if len(refs["entities"]) == 1 else 2)
        for nid in refs.get("records", [])[:3]:
            node = next((n for ns in vocab.records.values() for n in ns if n.id == nid), None)
            if node is not None:
                t, ev = vocab.describe_record(node)
                facts.add(t, ev, "planned", weight=9)
                refs["prefetched"] = refs.get("prefetched") or not refs["entities"]
        self._vocab_ev = vocab.evidence

    def _is_general(self, q: str, refs: dict) -> bool:
        """A domain question with no project subject at all ("what's a submittal?")."""
        if refs["entities"] or refs.get("room") or refs.get("records") or refs.get("unknown") or refs.get("scope") \
                or refs.get("group") or refs.get("followup") or refs.get("clarify") or refs.get("codes"):
            return False
        if PROJECT_Q.search(q) or COUNT.search(q) or LEVEL_WHAT.search(q) or TELL.search(q):
            return False
        if re.search(r"\b(our|site|job|project|room|unit|here|today|yesterday|we|i|open|this|that|these|those|it)\b", q, re.I):
            return False
        if re.search(r"\b(phone|number|email|contact|address|who is|whose|foreman|manager|name)\b", q, re.I):
            return False  # people and contact details are never answered from general knowledge
        if any(f["tool"] == "photo" for f in self._facts_ref.items):
            return False
        return bool(GENERAL.search(q))

    async def _general(self, q: str, usage: Usage, finish) -> Envelope:
        """General construction knowledge, clearly labelled, with no project claims (verified: no tags or ids)."""
        body = None
        if self.model is not None and hasattr(self.model, "general"):
            try:
                body = await asyncio.get_running_loop().run_in_executor(None, self.model.general, q, usage)
            except ModelUnavailable as e:
                usage.notes.append(f"general answer unavailable: {e}")
        if not body:
            return finish(text="That's a general construction question, and I can only answer it with the language model, "
                               "which is unavailable right now. I can still answer anything about this site's records.",
                          needs_human=True, plain=True, abstain=True,
                          human_question="Ask a colleague, or try again when the model is available.")
        if re.search(r"\bonly help with\b|\bcan(no|')t help\b|\bnot a construction\b", body, re.I):
            return finish(text="That isn't something the site records or I can answer.", needs_human=True, plain=True,
                          abstain=True, human_question="Please ask a colleague for this one.")
        kept = [x for x in re.split(r"(?<=[.!?])\s+", body.strip()) if x and not TAG_TOKEN.search(x)]
        text = "General knowledge, not from this project's records: " + " ".join(kept[:3])
        return finish(text=text, plain=True, general=True, follow=["What should I worry about today?"])

    async def _salience(self, cands: list[dict], focus: dict, steps) -> tuple[dict | None, list[dict]]:
        """Rank look-alike candidates by what is going on with them (open findings, decisions, sightings, focus).
        Returns (lead, others) when one clearly leads, else (None, ranked)."""
        args = {"entities": [c["tag"] for c in cands], "max_facts": 80}
        env = await self.call("graph_context", args)
        steps.append(AskStep(tool="graph_context", args=args, status=env.status, summary="salience: " + env.summary[:200]))
        score = {c["id"]: 0.0 for c in cands}
        for r in env.timeline or []:
            k, txt = r.get("kind"), str(r.get("fact", ""))
            w = (3.0 if k == "finding" and not txt.startswith("VERIFIED") else 0.5 if k == "finding"
                 else 2.0 if k in ("decided", "decision") else 0.5 if k == "observed" else 0.0)
            for eid in r.get("entity_ids") or []:
                if eid in score:
                    score[eid] += w
        for e in focus.get("entities") or []:
            if e["id"] in score:
                score[e["id"]] += 3
        ranked = sorted(cands, key=lambda c: -score[c["id"]])
        top = score[ranked[0]["id"]]
        second = score[ranked[1]["id"]] if len(ranked) > 1 else 0.0
        if top >= 2 and top - second >= 2:
            return ranked[0], ranked[1:]
        return None, ranked

    async def _prefetch(self, q, refs, state, vocab: Vocab, now, tz, steps, envs, facts: Facts, say) -> None:
        """Deterministic retrieval for questions that are about a scope, a group or the previous answer."""
        scope, group, fu = refs.get("scope"), refs.get("group"), refs.get("followup")
        if scope and not refs["entities"]:
            t_end = datetime.fromisoformat(scope["window"][1]) if scope.get("window") else None
            env, _ = await self._run_step("site_snapshot", {"as_of": (t_end or now).isoformat(), "max_nodes": 1},
                                          steps, envs, Facts(tz), say)
            levels = set(scope["levels"] or [])

            def in_scope(f: Finding) -> bool:
                if not levels:
                    return True
                rid = f.location.id.split(":", 1)[-1] if f.location else None
                if not rid and f.subject:
                    rid = (vocab.tags.get(_norm(f.subject.tag or "")) or {}).get("room")
                return vocab.room_level.get(rid or "") in levels

            include_ok = scope.get("changes") and scope.get("window")
            pool = [f for f in env.findings if not f.resolved and in_scope(f)
                    and f.code.value != "LOCATED" and (include_ok or f.code.value != "VERIFIED_MATCH")
                    and (not refs.get("codes") or f.code.value in refs["codes"])]
            pool.sort(key=lambda f: (SEV_RANK.get(f.severity.value, 9), -f.confidence))
            when = local_str(t_end or now, tz)
            if scope.get("window"):
                a, b = (datetime.fromisoformat(x) for x in scope["window"])
                new = [f for f in pool if a <= f.detected_at <= b]
                still = [f for f in pool if f.code.value != "VERIFIED_MATCH"]
                lead = (f"{len(new)} new on {scope['label']} {scope['window_label']}; {len(still)} open there in total."
                        if new else f"Nothing new on {scope['label']} {scope['window_label']}; {len(still)} still open.")
                top = new or still
            else:
                lead = (f"{len(pool)} open item(s) on {scope['label']} as of {when}." if pool
                        else f"Nothing open on {scope['label']} as of {when}.")
                top = pool
            facts.add(lead, [e for f in top[:3] for e in _finding_ev(f)][:6], "site_snapshot", weight=8)
            for i, f in enumerate(top[:4]):
                facts.add(f"{f.severity.value.title()}: {f.title}.", _finding_ev(f), "site_snapshot", weight=7 - i)
            env.findings[:] = top[:8]
            refs["prefetched"] = True
        elif group and refs["entities"]:
            tags = [e["tag"] for e in refs["entities"]]
            env, _ = await self._run_step("graph_context", {"entities": tags, "max_facts": 80}, steps, envs, Facts(tz), say)
            lines, evs = [], []
            for tag in tags:
                eid = next(e["id"] for e in refs["entities"] if e["tag"] == tag)
                rows = [r for r in env.timeline or [] if eid in (r.get("entity_ids") or [])]
                open_ = [r for r in rows if r.get("kind") == "finding" and not str(r["fact"]).startswith("VERIFIED")]
                ok = [r for r in rows if r.get("kind") == "finding" and str(r["fact"]).startswith("VERIFIED")]
                if open_:
                    what = "; ".join(str(r["fact"]).split(" (needs human")[0].split(": ", 1)[-1] for r in open_[:2])
                    lines.append(f"{tag} still open: {what}")
                    evs += [e for r in open_[:2] for e in r.get("evidence_ids") or []]
                elif ok:
                    lines.append(f"{tag} verified in place")
                    evs += [e for r in ok[:1] for e in r.get("evidence_ids") or []]
                else:
                    lines.append(f"{tag} has nothing open")
            n_open = sum(1 for x in lines if "still open" in x)
            noun = "units" if group == "others" else group + "s"
            head = (f"{n_open} of the {len(tags)} {noun} still {'has' if n_open == 1 else 'have'} something open" if n_open
                    else ("Both are clear" if len(tags) == 2 else f"All {len(tags)} {noun} are clear"))
            facts.add(f"{head}: " + "; ".join(lines) + ".", evs[:8], "graph_context", weight=8)
            refs["prefetched"] = True
        elif refs.get("records") and not refs["entities"]:
            env, _ = await self._run_step("site_snapshot", {"max_nodes": 1}, steps, envs, Facts(tz), say)
            keys = {nid.split(":", 1)[1].split("#")[0] for nid in refs["records"]}
            rel = [f for f in env.findings if any(k in f"{f.title} {f.explanation}" for k in keys)]
            for f in rel[:3]:
                facts.add(f"{f.code.value.replace('_', ' ').lower()}: {f.title}.", _finding_ev(f), "site_snapshot", weight=8)
            env.findings[:] = rel[:6]
            refs["prefetched"] = True
        elif fu:
            fid = (state.get("last_findings") or [None])[0]
            if fid and fu == "todo" and (state.get("focus") or {}).get("entities"):
                pass  # explain_finding carries the drafted actions
            if fid:
                await self._run_step("explain_finding", {"finding_id": fid}, steps, envs, facts, say)
            elif (state.get("focus") or {}).get("entities"):
                focus_ents = list(state["focus"]["entities"])
                ids = {e["id"] for e in focus_ents}
                room = (vocab.tags.get(_norm(focus_ents[0]["tag"])) or {}).get("room")
                found = None
                if room:  # the open finding about this unit, so "why" gets its full reasoning and drafted actions
                    env = await self.call("verify_location", {"room_id": room})
                    steps.append(AskStep(tool="verify_location", args={"room_id": room}, status=env.status,
                                         summary=env.summary[:300]))
                    cands = sorted((f for f in env.findings if f.subject and f.subject.id in ids
                                    and f.code.value not in ("VERIFIED_MATCH", "LOCATED") and not f.resolved),
                                   key=lambda f: SEV_RANK.get(f.severity.value, 9))
                    found = cands[0].id if cands else None
                if found:
                    await self._run_step("explain_finding", {"finding_id": found}, steps, envs, facts, say)
                else:
                    await self._run_step("graph_context", {"entities": [e["tag"] for e in focus_ents][:3], "max_facts": 20},
                                         steps, envs, facts, say)
                refs["entities"] = focus_ents
            refs["prefetched"] = bool(fid or refs["entities"])

    async def _draft(self, q, refs, audio, image, room_hint, now, tz) -> dict | None:
        kind, file = None, None
        if image is not None:
            kind = "slip" if re.search(r"\b(slip|ticket|delivery|arrived|received)\b", q, re.I) else "photo"
            file = image
        elif audio is not None:
            kind, file = "voice", to_wav(audio)
        else:
            kind = "document"
        return {"kind": kind, "file": str(file) if file else None, "note": q, "location_hint": refs.get("room") or room_hint,
                "sim_time": now.isoformat(),
                "interpretation": {"entities": [e["tag"] for e in refs["entities"]], "room": refs.get("room"),
                                   "action": next((a for a, words in config.DECISION_VERBS.items()
                                                   if any(re.search(rf"\b{re.escape(w)}", q, re.I) for w in words)), "report")}}

    async def _confirm_draft(self, d, state, facts, steps, envs, finish, say) -> Envelope:
        from strata.mcp_server import get_runtime, save_upload

        rt = get_runtime(self.pid)
        if d.get("file"):
            src = Path(d["file"])
            dest = save_upload(rt, src.name, src.read_bytes())
        else:
            dest = save_upload(rt, f"tell_{_sha(d['note'])[:16]}.txt", d["note"].encode("utf-8"))
        env, _ = await self._run_step("ingest_capture", {"file": str(dest), "kind": d["kind"],
                                                         "location_hint": d.get("location_hint"), "note": d["note"],
                                                         "sim_time": d.get("sim_time")}, steps, envs, facts, say)
        state["pending"] = None
        if env.status == Status.error:
            return finish(text=f"I could not log it: {env.summary}", needs_human=True, plain=True,
                          human_question="Logging failed; can someone add this capture manually?")
        return finish(planner="confirm", logged=True)

    async def _plan_model(self, q, refs, state, role, room_hint, meta, now, tz, image_ex, facts, steps, envs, usage, say):
        tools = await self._tools()
        system = PLANNER_SYSTEM.format(project=meta.get("name") or self.pid, now=local_str(now, tz),
                                       now_iso=now.isoformat(), tzname=str(tz), max_steps=MAX_STEPS)
        ctx = [f"Question: {q}"]
        if role:
            ctx.append(f"Asked by role: {role}")
        if room_hint:
            ctx.append(f"The person is standing in room {room_hint}.")
        if refs["entities"]:
            ctx.append("Resolved references (use these ids): " + ", ".join(f"{e['tag']} ({e['id']})" for e in refs["entities"])
                       + (f" [via {refs['how']}]" if refs.get("how") else ""))
        if refs.get("alternatives"):
            ctx.append("The reference was ambiguous; the unit with the most going on was chosen. Look-alikes: "
                       + ", ".join(refs["alternatives"]))
        if refs.get("group"):
            ctx.append(f"The question is about the whole group ({refs['group']}); summarize every unit.")
        if refs.get("scope"):
            ctx.append(f"The question is about {refs['scope']['label']}" + (f" {refs['scope']['window_label']}"
                       if refs['scope'].get('window_label') else "") + "; the open items are listed in the facts.")
        if refs["unknown"]:
            ctx.append("Tags the person said that are NOT in the project: " + ", ".join(refs["unknown"]))
        if refs["room"]:
            ctx.append(f"Room in question: {refs['room']}")
        if refs["as_of"]:
            ctx.append(f"Time asked about (pass as as_of / until): {refs['as_of']}")
        if refs.get("codes") and not refs["entities"] and not refs["room"]:
            ctx.append("Finding types asked about: " + ", ".join(refs["codes"]) + ". site_snapshot (max_nodes=1) returns "
                       "every open finding; answer from the ones of these types.")
        for t in state.get("turns", [])[-3:]:
            ctx.append(f"Earlier: Q: {t['q']} | A: {t['a'][:200]}")
        if facts.items:
            ctx.append("Facts already known:\n" + "\n".join(f"[{f['n']}] {f['fact']}" for f in facts.items))
        history: list[dict] = [{"role": "user", "text": "\n".join(ctx)}]
        calls_made = 0
        loop = asyncio.get_running_loop()
        for _ in range(MAX_STEPS + 1):
            r = await loop.run_in_executor(None, self.model.step, system, history, tools if calls_made < MAX_STEPS else [], usage)
            if not r["calls"]:
                return _parse_compose(r.get("text"))
            results = []
            for c in r["calls"]:
                if c["name"] not in PLANNER_TOOLS or calls_made >= MAX_STEPS:
                    results.append({"name": c["name"], "response": {"error": "tool not allowed or step limit reached"}})
                    continue
                args = dict(c["args"])
                if c["name"] == "explain_finding":
                    known = list(dict.fromkeys([f.id for _, e in envs for f in e.findings if f.code.value != "LOCATED"]
                                               + (state.get("last_findings") or []) + (state.get("seen_findings") or [])))
                    if args.get("finding_id") not in known:
                        if not known:
                            results.append({"name": c["name"], "response": {
                                "error": "unknown finding id; use an id from an earlier tool result"}})
                            continue
                        args["finding_id"] = (state.get("last_findings") or known)[0]  # never an invented id
                calls_made += 1
                env, ns = await self._run_step(c["name"], args, steps, envs, facts, say)
                results.append({"name": c["name"], "response": {
                    "status": env.status.value, "summary": localize(env.summary, tz)[:600],
                    "facts": [f"[{n}] {facts.get(n)['fact'][:300]}" for n in ns[:12]]}})
            history.append({"role": "model", "calls": r["calls"]})
            history.append({"role": "tool", "results": results})
        return None

    # ------------------------------------------------------------ compose, verify, respond

    async def _emit_final(self, say, env: Envelope) -> Envelope:
        if env.answer:
            words = env.answer.text.split()
            for i in range(0, len(words), 8):
                await say("answer_delta", {"text": " ".join(words[i:i + 8]) + " "})
        await say("answer", env.model_dump(mode="json", by_alias=True))
        return env

    def _respond(self, sid, state, q, source, transcript_id, image_id, facts: Facts, steps, envs, ask_ev, usage: Usage,
                 now, t0, room_hint, *, text: str | None = None, composed: dict | None = None, refs: dict | None = None,
                 planner: str = "rules", needs_human: bool = False, human_question: str | None = None, abstain=False,
                 plain=False, draft: dict | None = None, follow: list[str] | None = None, logged=False,
                 clarify_names: str | None = None, smalltalk: bool = False, general: bool = False) -> Envelope:
        from strata.mcp_server import make_envelope

        refs = refs or {"entities": [], "room": None, "as_of": None, "unknown": []}
        ev_pool: dict[str, Evidence] = dict(getattr(self, "_vocab_ev", {}) or {})
        ev_pool.update({e.id: e for e in ask_ev})
        findings: dict[str, Finding] = {}
        ents: dict[str, EntityRef] = {}
        actions: dict[str, DraftAction] = {}
        for _, env in envs:
            for e in env.evidence:
                ev_pool.setdefault(e.id, e)
            for e in env.entities:
                ents.setdefault(e.id, e)
            for a in env.actions:
                actions.setdefault(a.id, a)
        ok_envs = [e for t, e in envs if e.status in (Status.ok, Status.needs_human) and t != "resolve_reference"]
        prior = [f for f in state.get("facts", [])]
        pool = Pool([f["fact"] for f in facts.items] + prior + ([q, refs.get("room") or "", room_hint or ""]
                                                                 + [e["tag"] for e in refs.get("entities", [])] if plain else []))
        removed: list[str] = []
        used: list[int] = []
        grounded_raw = True
        if text is None:
            if composed and composed.get("text") and NO_MATCH_TALK.search(composed["text"]) and (
                    refs.get("entities") or refs.get("room") or refs.get("records")):
                usage.notes.append("composer said 'no match' about a real room/unit/record; used the grounded template")
                composed = None
            if composed and composed.get("text"):
                vt, removed = verify(composed["text"], pool)
                grounded_raw = not removed
                asked_now = [e["tag"] for e in refs.get("entities", [])] + [refs.get("room") or ""]
                # a draft that lost its load-bearing sentence is replaced by the grounded template answer
                text = "" if load_bearing(removed, vt, asked_now) else vt
                used = [n for n in composed.get("facts", []) if facts.get(n)]
                spoken = composed.get("spoken") or ""
                if unsupported(spoken, pool) or len(spoken.split()) > 40 or re.search(r"[_:#/\\\[\]{}<>|*]|\b(fd|ev)_", spoken):
                    spoken = ""
            else:
                spoken = ""
            if not text:
                text, used = self._template(facts, envs, refs, logged)
                text, more = verify(text, pool)
                removed += more
                spoken = ""
            if not ok_envs and not logged and not any(f["tool"] == "planned" and f["weight"] >= 8 for f in facts.items):
                abstain = True
        else:
            spoken = ""
            used = [f["n"] for f in facts.items if f["tool"] in ("photo",)]
        if not text:
            text = "I can't answer that from the site records."
            abstain = True
        if refs.get("alternatives") and text and not abstain:
            alt = " or ".join(refs["alternatives"][:3])
            extra = f"If you meant {alt} instead, just say."
            if not unsupported(extra, pool):
                text = f"{text} {extra}"
        if re.search(r"\b(records|facts|site records) (do|does) not (show|contain|have|include|mention)|\bno (information|record)s? "
                     r"(about|on|regarding|of)\b|\bcan(no|')t answer\b", text, re.I):
            abstain = True  # the composer itself says the graph has no answer: hand it to a person
        text = dedupe_sentences(plain_codes(text))
        spoken = spoken_form(text, labels=getattr(self, "_labels", None))  # deterministic: matches the verified text
        # needs_human: abstention, engine says so, or ungrounded composer output
        hq = human_question
        subject_words = [e["tag"] for e in refs.get("entities", [])] + [refs.get("room") or ""] + \
            re.findall(r"\b[A-Z]{1,6}(?:-[A-Z0-9]{1,4}){1,3}\b", text or "")
        subject_words = [w.lower() for w in subject_words if w]

        def about_subject(qn: str | None) -> bool:
            """An engine question only matters to this answer if it is about something asked or answered."""
            if not qn:
                return False
            tags_in_q = [t.lower() for t in re.findall(r"\b[A-Z]{1,6}(?:-[A-Z0-9]{1,4}){1,3}\b", qn)]
            eq_words = [w for w in subject_words if w != (refs.get("room") or "").lower()]
            if tags_in_q and eq_words:  # a question about another unit is not about this answer
                return any(t in eq_words for t in tags_in_q)
            return not subject_words or any(w in qn.lower() for w in subject_words)
        for t, env in envs:
            if env.needs_human and env.human_question and not hq and t in PRIMARY and about_subject(env.human_question):
                hq = env.human_question
        if abstain:
            needs_human = True
            missing = refs.get("unknown") or []
            hq = hq or (f"'{missing[0]}' is not in the project records. Can someone check the tag on the unit or send a nameplate photo?"
                        if missing else "I couldn't find this in the site records. Which equipment tag or room do you mean?")
        elif any(e.needs_human and (about_subject(e.human_question) or not e.human_question)
                 for t, e in envs if e in ok_envs and t in PRIMARY) or \
                load_bearing(removed, text, [e["tag"] for e in refs.get("entities", [])] + [refs.get("room") or ""]):
            crucial = load_bearing(removed, text, [e["tag"] for e in refs.get("entities", [])] + [refs.get("room") or ""])
            needs_human = needs_human or bool(hq) or crucial
            if crucial and not hq:
                hq = "Part of the drafted answer could not be backed by site records; please check before acting."
        # citations: evidence behind the facts used (or the lead facts of each tool)
        if not used:
            used = [f["n"] for f in sorted(facts.items, key=lambda f: -f["weight"])[:4]]
        cites = [e for n in used for e in (facts.get(n) or {}).get("evidence_ids", []) if e in ev_pool]
        cites = list(dict.fromkeys(([transcript_id] if transcript_id else []) + ([image_id] if image_id else []) + cites))[:12]
        # findings shown with the answer: those whose evidence was cited, else the first few
        all_f = [f for _, env in envs for f in env.findings]
        for f in all_f:
            if set(_finding_ev(f)) & set(cites):
                findings.setdefault(f.id, f)
        for f in all_f:
            if len(findings) >= 8:
                break
            findings.setdefault(f.id, f)
        need_ev = set(cites) | {e for f in findings.values() for e in _finding_ev(f)}
        evidence = [ev_pool[e] for e in ev_pool if e in need_ev]
        act = [a for a in actions.values() if any(a.id in f.action_ids for f in findings.values())]
        confs = [e.confidence for t, e in envs if e in ok_envs and t in PRIMARY] + \
            ([refs.get("confidence", 1.0)] if refs.get("entities") else [])
        confidence = 0.0 if abstain else 0.6 if general else round(min(confs), 3) if confs else 1.0
        if confidence < config.NEEDS_HUMAN_BELOW and not abstain and ok_envs:
            needs_human = True
            hq = hq or "Confidence is low; please confirm on site before acting."
        follow_ups = follow or self._follow_ups(refs, findings, act, state, now, steps)
        status = Status.needs_human if needs_human else Status.ok
        if abstain and envs and all(e.status == Status.no_match for _, e in envs):
            status = Status.no_match if not needs_human else Status.needs_human
        n_total = 0 if general else n_claims(text)
        grounding = {"claims": n_total, "unsupported_in_final": 0 if general else len(unsupported(text, pool)),
                     "general_knowledge": general,
                     "removed_from_draft": removed, "composer_grounded": grounded_raw, "planner": planner}
        answer = AskAnswer(
            question=q, question_source=source, transcript_evidence_id=transcript_id, image_evidence_id=image_id,
            text=text, spoken=spoken, citations=cites, steps=steps,
            grounded=grounding["unsupported_in_final"] == 0 and grounded_raw,
            session_id=sid, follow_ups=follow_ups, draft_capture=draft)
        timeline = [{"kind": "fact", **{k: v for k, v in f.items() if k != "weight"}} for f in facts.items]
        timeline.append({"kind": "grounding", **grounding, "notes": usage.notes})
        for _, env in envs:
            usage.merge(env.telemetry.models)
        as_of = datetime.fromisoformat(refs["as_of"]) if refs.get("as_of") else now
        env = make_envelope(
            "ask_site", self.pid, text.split(". ")[0][:300], status=status, as_of=as_of, confidence=confidence,
            needs_human=needs_human, human_question=hq if needs_human else None, findings=list(findings.values()),
            entities=list(ents.values()), actions=act, evidence=evidence, timeline=timeline, answer=answer,
            telemetry=Telemetry(latency_ms=int((time.perf_counter() - t0) * 1000), models=list(usage.models.values())))
        # memory
        ranked_f = sorted((f for f in findings.values() if f.code.value not in ("LOCATED",)),
                          key=lambda f: (f.code.value == "VERIFIED_MATCH", SEV_RANK.get(f.severity.value, 9)))
        state["seen_findings"] = list(dict.fromkeys((state.get("seen_findings") or []) + [
            f.id for _, e in envs for f in e.findings if f.code.value != "LOCATED"]))[-50:]
        if steps and not smalltalk:  # the previous answer's findings, for "why?" / "what should I do?"
            subj = {e["id"] for e in new_ents_preview} if (new_ents_preview := refs.get("entities") or []) else set()
            about = [f for f in ranked_f if not subj or (f.subject and f.subject.id in subj)]
            state["last_findings"] = [f.id for f in about[:5]]
        new_ents = refs.get("entities") or []
        focus = state.setdefault("focus", {"entities": [], "room": None, "as_of": None})
        if new_ents:
            focus["entities"] = new_ents
            for e in new_ents:
                state["mentioned"] = [m for m in state.get("mentioned", []) if m["id"] != e["id"]] + [e]
        if refs.get("room"):
            focus["room"] = refs["room"]
        focus["as_of"] = refs.get("as_of") or focus.get("as_of")
        state["facts"] = state.get("facts", []) + [f["fact"] for f in facts.items]
        state.setdefault("turns", []).append({"q": q, "source": source, "a": text, "citations": cites,
                                              "tools": [s.tool for s in steps], "at": datetime.now(UTC).isoformat()})
        self.sessions.put(sid, state)
        return env

    def _template(self, facts: Facts, envs, refs, logged) -> tuple[str, list[int]]:
        """Deterministic answer: the lead fact of each useful tool call, then the strongest supporting facts."""
        chosen: list[int] = [f["n"] for f in sorted(facts.items, key=lambda f: -f["weight"]) if f["weight"] >= 4][:3]
        for tool, env in envs:
            if tool in ("resolve_reference", "graph_context") or env.status == Status.error:
                continue
            summ = env.summary.split(" Truncated to ")[0] if tool == "site_snapshot" else \
                _where_summary(env) if tool == "where_is" else env.summary
            summ = plain_codes(summ)
            lead = next((f for f in facts.items if f["fact"] == localize(" ".join(summ.split()), facts.tz)), None)
            if lead and lead["n"] not in chosen and not (chosen and tool == "site_snapshot"):
                chosen.append(lead["n"])
        extra = sorted((f for f in facts.items if f["n"] not in chosen and f["tool"] != "resolve_reference"
                        and f["weight"] >= 2), key=lambda f: -f["weight"])
        for f in extra[:2]:
            if sum(len(facts.get(n)["fact"].split()) for n in chosen) > 70:
                break
            chosen.append(f["n"])
        text = " ".join(_sentence(facts.get(n)["fact"]) for n in chosen[:4])
        return text, chosen

    def _follow_ups(self, refs, findings, actions, state, now, steps) -> list[str]:
        out: list[str] = []
        tag = refs["entities"][0]["tag"] if refs.get("entities") else None
        tools = {s.tool for s in steps}
        if any(f.code.value not in ("VERIFIED_MATCH", "LOCATED") for f in findings.values()):
            out.append("Why?" if "explain_finding" not in tools else "What should I do?")
        if actions:
            a = actions[0]
            out.append(f"Show the {a.kind.replace('_', ' ')} draft" + (f" for {tag}" if tag else ""))
        if refs.get("alternatives"):
            out.append(f"And the other {'two' if len(refs['alternatives']) == 2 else 'ones'}?")
        if tag:
            if "what_was_decided" not in tools:
                out.append(f"What was decided about {tag}?")
            if "where_is" not in tools:
                out.append(f"Where is {tag} now?")
            else:
                day = (now - timedelta(days=3))
                out.append(f"Where was {tag} on {day.day} {day.strftime('%b')}?")
        room = refs.get("room")
        if room:
            out.append(f"What else is in {room}?")
        if len(out) < 2:
            out += ["What changed today?", "Which findings need a person?"]
        return list(dict.fromkeys(out))[:3]


async def _noop(*_a, **_k):
    return None


def _sentence(s: str) -> str:
    s = s.strip()
    return s if s.endswith((".", "?", "!")) else s + "."


def _pick_candidate(q: str, cands: list[dict]) -> dict | None:
    nq = _norm(q)
    hits = [c for c in cands if c.get("tag") and _norm(c["tag"]) in nq]
    if len(hits) == 1:
        return hits[0]
    suffix = [c for c in cands if c.get("tag") and re.search(rf"\b{re.escape(c['tag'].split('-')[-1])}\b", q, re.I)]
    if len(suffix) == 1:
        return suffix[0]
    m = re.search(r"\b(first|second|third|1st|2nd|3rd)\b", q, re.I)
    if m:
        idx = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2}[m.group(1).lower()]
        return cands[idx] if idx < len(cands) else None
    return None


def _describe_extraction(ex) -> str:
    bits = []
    for it in ex.items[:3]:
        parts = [f"{name} {f.value}" for name, f in (("tag", it.tag), ("manufacturer", it.manufacturer),
                                                    ("model", it.model), ("serial", it.serial), ("type", it.equipment_type),
                                                    ("state", it.state), ("damage", it.damage), ("qty", it.qty))
                 if f is not None and f.value and f.value.lower() not in ("none", "unknown", "null")]
        parts += [f"{a.name} {a.value}{(' ' + a.unit) if a.unit else ''}" for a in it.attributes[:3]]
        if parts:
            bits.append(", ".join(parts))
    signs = [t.text for t in ex.texts if t.role in ("signage", "door_tag")][:2]
    if signs:
        bits.append("signs: " + "; ".join(signs))
    return " | ".join(bits)


def _ask_evidence(path: Path, kind: str, loc: Locator, excerpt: str, model: str | None) -> Evidence:
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    return Evidence(id="ev_ask_" + _sha(sha, loc.model_dump_json())[:12], source=str(path.resolve()),
                    source_kind=kind, sha256=sha, locator=loc, excerpt=excerpt[:500],  # type: ignore[arg-type]
                    extracted_by=model)


def _clean_schema(s: Any) -> Any:
    """MCP JSON schema -> a form Gemini accepts: no project_id, no titles, nullable unions flattened."""
    if isinstance(s, dict):
        if "anyOf" in s:
            arms = [a for a in s["anyOf"] if a.get("type") != "null"]
            base = _clean_schema(arms[0]) if len(arms) == 1 else {"type": "string"}
            for k in ("description", "default"):
                if k in s:
                    base[k] = s[k]
            s = base
        out = {k: _clean_schema(v) for k, v in s.items() if k not in ("title", "default")}
        if "properties" in out:
            out["properties"] = {k: v for k, v in out["properties"].items() if k != "project_id"}
            out["required"] = [r for r in out.get("required", []) if r != "project_id"]
            if not out["required"]:
                out.pop("required")
        return out
    if isinstance(s, list):
        return [_clean_schema(x) for x in s]
    return s


def _parse_compose(text: str | None) -> dict | None:
    if not text:
        return None
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return {"text": text.strip(), "spoken": "", "facts": []}
    try:
        d = json.loads(m.group(0))
        return {"text": str(d.get("text") or ""), "spoken": str(d.get("spoken") or ""),
                "facts": [int(x) for x in d.get("facts", []) if str(x).isdigit()]}
    except (json.JSONDecodeError, ValueError):
        return {"text": text.strip(), "spoken": "", "facts": []}


def rule_plan(q: str, refs: dict, state: dict) -> list[tuple[str, dict]]:
    """Deterministic planner: intent keywords + resolved ids. Used without a model or when it fails."""
    tags = [e["tag"] for e in refs["entities"]]
    room, as_of = refs.get("room"), refs.get("as_of")
    m = re.search(r"\bfd_[0-9a-f]{6,}\b", q)
    if m:
        return [("explain_finding", {"finding_id": m.group(0)})]
    if INTENTS["decisions"].search(q):
        if tags:
            return [("what_was_decided", {"topic": tags[0], "until": as_of})]
        return [("what_was_decided", {"room_id": room, "until": as_of})]
    if (INTENTS["changes"].search(q) or refs.get("codes")) and not tags and not room:
        return [("site_snapshot", {"as_of": as_of, "max_nodes": 1})]
    plan: list[tuple[str, dict]] = []
    if tags:
        for t in tags[:2]:
            plan.append(("where_is", {"query": t, "as_of": as_of}))
        if INTENTS["verify"].search(q) or not INTENTS["where"].search(q):
            plan.append(("graph_context", {"entities": tags[:2], "as_of": as_of, "max_facts": 12}))
        if room and INTENTS["verify"].search(q):
            plan.append(("verify_location", {"room_id": room, "as_of": as_of}))
        return plan
    if room:
        return [("verify_location", {"room_id": room, "as_of": as_of}),
                ("graph_context", {"room_id": room, "as_of": as_of, "max_facts": 12})]
    if refs.get("unknown"):
        return [("where_is", {"query": refs["unknown"][0], "as_of": as_of})]
    return []


PLANNER_SYSTEM = """You are Ask, the site companion for {project}. You answer questions from people on a construction
site using ONLY the Strata tools (a bi-temporal site graph: planned records, site observations, spoken decisions).
Site time now: {now} ({now_iso}, timezone {tzname}).

How to work:
- Call the tools you need, several at once when they are independent; at most {max_steps} calls in total.
- Use the resolved ids you are given. Never invent tags, rooms, numbers or dates. A tag the person said that is not in
  the project is unknown: say so (where_is returns no_match), never substitute a near match.
- For "where", call where_is; for "is this right / what is in this room", verify_location and graph_context; for
  "who decided / what was said", what_was_decided; for history at a time, pass as_of. graph_context gives ranked facts.
- If a tool asks a question (needs_human), pass that question on; do not pick a candidate yourself.
When you have enough, stop calling tools and reply with ONLY this JSON:
{{"text": "<= 3 short sentences answering the question, using only facts from tool results, with tags and room ids
written exactly as in the facts>", "spoken": "<= 40 words for text-to-speech: no ids, no symbols, tags spaced out
like C H 4 B>", "facts": [<numbers of the facts you used>]}}
If the facts do not answer the question, say plainly that the site records don't show it.
Voice: talk like an experienced superintendent helping a colleague. Lead with the answer, then one short line of why;
plain, warm and brief, no jargon codes like DECISION_NOT_IN_SYSTEM (say "the records haven't caught up with the
decision"). Answer every part of a multi-part question. Always name tags and room ids exactly (never just "here" or
"there"), and keep the key numbers (ratings, quantities, dates) from the facts. A room, unit or record described in the
facts exists: never say it is not in the records. If facts already given answer the question, reply with the
JSON straight away. If the person was understood to mean one unit out of several look-alikes, answer about it."""


# ====================================================================== entry points


async def ask_once(project_id: str, question: str | None = None, *, audio: Path | None = None, image: Path | None = None,
                   session_id: str | None = None, room_hint: str | None = None, role: str | None = None,
                   emit: Callable | None = None, model: Any = "default", client: Any = None,
                   entity_hint: str | None = None) -> Envelope:
    """Run one Ask turn against the in-process MCP server (or a given MCP client session)."""
    from mcp.client import Client

    from strata.mcp_server import error_envelope, mcp, resolve_project_id

    try:
        pid = resolve_project_id(project_id)
    except LookupError as exc:
        return error_envelope("ask_site", project_id, str(exc))
    try:
        if client is not None:
            return await AskAgent(pid, client, model).turn(question, audio=audio, image=image, session_id=session_id,
                                                           room_hint=room_hint, role=role, emit=emit,
                                                      entity_hint=entity_hint)
        async with Client(mcp) as c:
            return await AskAgent(pid, c, model).turn(question, audio=audio, image=image, session_id=session_id,
                                                      room_hint=room_hint, role=role, emit=emit,
                                                      entity_hint=entity_hint)
    except Exception as exc:  # never an unhandled exception for the caller
        import logging

        logging.getLogger("strata.ask").exception("ask failed")
        return error_envelope("ask_site", pid, f"Ask failed: {type(exc).__name__}: {exc}")


def answer_text(env: Envelope) -> str:
    return env.answer.text if env.answer else env.summary

