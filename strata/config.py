"""All tunable thresholds, model ids and the pricing table in one place.

Nothing here is project-specific: no tags, rooms or filenames. Values can be
overridden with environment variables where noted.
"""

from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# ------------------------------------------------------------------ paths
CACHE_DIR = Path(os.environ.get("STRATA_CACHE_DIR", REPO_ROOT / ".cache"))
EXTRACT_CACHE_DIR = CACHE_DIR / "extract"  # committed for the demo bundle (model reads only)
LOCAL_EXTRACT_CACHE_DIR = CACHE_DIR / "extract-local"  # offline fallback reads, never mixed in
FRAMES_DIR = CACHE_DIR / "frames"
DB_DIR = Path(os.environ.get("STRATA_DB_DIR", CACHE_DIR / "db"))

# ------------------------------------------------------------------ models
# Defaults are Flash-Lite class models (ai.google.dev pricing page, checked Dec 2026).
VISION_MODEL = os.environ.get("STRATA_VISION_MODEL", "gemini-3.1-flash-lite")
AUDIO_MODEL = os.environ.get("STRATA_AUDIO_MODEL", "gemini-3.1-flash-lite")
GEMINI_API_KEY_ENV = ("GEMINI_API_KEY", "GOOGLE_API_KEY")

# USD per 1M tokens, paid tier list price: (input text/image/video, input audio, output)
PRICING_USD_PER_M: dict[str, tuple[float, float, float]] = {
    "gemini-3.5-flash-lite": (0.30, 0.30, 2.50),
    "gemini-3.1-flash-lite": (0.25, 0.50, 1.50),
    "gemini-2.5-flash-lite": (0.10, 0.30, 0.40),
    "gemini-3-flash-preview": (0.50, 1.00, 3.00),
    "gemini-3.6-flash": (0.75, 0.75, 3.75),
    "gemini-3.8-flash": (0.75, 0.75, 3.75),
    # local / offline / test providers are free
    "rapidocr": (0.0, 0.0, 0.0),
    "mlx-whisper": (0.0, 0.0, 0.0),
    "stub": (0.0, 0.0, 0.0),
}

# Rate limiting for the warm-up CLI / live calls
MIN_SECONDS_BETWEEN_CALLS = float(os.environ.get("STRATA_MIN_CALL_GAP", "4.0"))
MAX_RETRIES = 6
BACKOFF_BASE_SECONDS = 8.0

# ------------------------------------------------------------------ video
VIDEO_SCENE_THRESHOLD = 0.30
VIDEO_MAX_FRAMES = 20
VIDEO_FALLBACK_FPS = 1.0

# ------------------------------------------------------------------ entity resolution (CONTRACT §7)
LINK_THRESHOLD = 0.85
LINK_MARGIN = 0.15
CANDIDATE_THRESHOLD = 0.60
MAX_CANDIDATES = 5

# per-signal scores
SCORE_TAG_EXACT = 1.00
SCORE_TAG_CONFUSABLE = 0.93
SCORE_TAG_FUZZY_MAX = 0.75
SCORE_TAG_SUFFIX = 0.80  # 'seven C' -> AB-7C: spoken / written tag without its letter prefix, unique suffix
SCORE_ROOM_GENERIC = 0.62  # ambiguity level: 'one of the units in <room>'
SCORE_ORDINAL = 0.72  # tentative: 'the second generator' = 2nd of that type by tag order
SCORE_COREF = 0.80  # tentative: adopted from a firm reference in the same sentence / recording
BONUS_TYPE_AGREES = 0.04  # keep same-family soft matches below exact/confusable tag links
TAG_FUZZY_MIN = 0.80
SCORE_SERIAL_EXACT = 0.97
SCORE_SERIAL_CONFUSABLE = 0.90
SCORE_MFR_MODEL = 0.80
SCORE_MODEL_ONLY = 0.70
SCORE_MFR_TYPE = 0.65
SCORE_TYPE_ONLY = 0.40
SCORE_MFR_ONLY = 0.45
BONUS_ATTR_MATCH = 0.08  # per matching numeric rating
PENALTY_ATTR_MISMATCH = 0.15  # per conflicting numeric rating
BONUS_LOCATION_PRIOR = 0.16  # larger than LINK_MARGIN: being expected/last seen in the room said/seen breaks ties
BONUS_SIZE_DESCRIPTOR = 0.25
SCORE_ROOM_TYPE_UNIQUE = 0.72  # tentative: unlabeled unit, the only one of its type expected in that room  # "big" / "small" picks the extreme in a type group
ATTR_REL_TOLERANCE = 0.03  # 3% relative tolerance on numeric ratings

# ------------------------------------------------------------------ location inference
LOC_WEIGHTS = {
    "signage": 0.90,
    "narration": 0.85,
    "qr_door_tag": 0.80,
    "user": 0.70,
    "note": 0.70,
    "drawing_ref": 0.65,
    "ble_beacon": 0.55,
    "previous": 0.35,
    "unknown_hint": 0.50,
}
PREVIOUS_LOCATION_WINDOW_MIN = 30  # a device's last room is a weak prior for this long
LOCATION_CONFIDENT = 0.70
LOC_CONFLICT_PENALTY = 0.15  # confidence *= 1 - penalty * (score of the best disagreeing room)

# ------------------------------------------------------------------ findings
NEEDS_HUMAN_BELOW = 0.75  # any finding with confidence below this asks a human
MIN_FIELD_CONFIDENCE = 0.50  # extracted fields below this are ignored as signals
UNSCORED_DECISION_CONF = 0.6  # a decision the model left unscored (0.0), corroborated by a transcript segment
UNSCORED_DECISION_MATCH = 90  # rapidfuzz partial_ratio of the quote against a segment
UNSCORED_DECISION_ACTIONS = ("move", "hold", "cancel", "substitute", "release")
DAMAGE_MIN_CONFIDENCE = 0.60
STAGING_ROOM_KINDS = ("yard", "laydown", "warehouse", "gate")
# rooms of kind "room" whose name says they are transit / storage space (generic words, no project data)
STAGING_NAME_WORDS = ("dock", "receiving", "loading", "staging", "storage", "laydown")
KEEP_AS_DRAWN_WORDS = ("as drawn", "like the drawing", "per the drawing", "per drawing", "where the drawing",
                       "stays where", "stay where", "keep it where", "back to the original", "as designed")

# Words that mark a decision as an explicit override of an earlier one
OVERRIDE_WORDS = (
    "instead", "scratch that", "scratch what", "forget that", "change of plan", "actually", "revise", "revised",
    "no longer", "cancel that", "disregard", "correction", "update:", "new plan",
)
DECISION_VERBS = {
    "move": ("move", "moving", "relocate", "relocating", "goes to", "go to", "put it in", "put", "send", "shift", "swap"),
    "hold": ("hold", "pause", "don't install", "do not install", "stop", "wait on", "on hold"),
    "cancel": ("cancel", "scratch", "drop", "delete"),
    "substitute": ("substitute", "swap for", "replace with", "use the"),
    "approve": ("approve", "approved", "go ahead", "release"),
}

# Plain-language intents a model may leave as action "other" (generic site vocabulary, no project data).
RETURN_WORDS = ("send it back", "ship it back", "send back", "ship back", "rma", "return it", "return to vendor",
                "do not set", "don't set", "reject")
KEEP_WORDS = ("keeping it", "keep it", "we keep", "not shipping it back", "not sending it back", "set it in",
              "install it", "go ahead")
PLACE_WORDS = ("sets in", "set in", "goes in", "goes to", "lands in", "land it in", "stays in", "put it in",
               "move", "relocate", "rig it into")
NEGATION_RE = r"\b(?:not|don't|do not|no|never|won't|aren't|isn't)\b(?:\s+\w+){0,2}\s*$"
ROLE_WORDS = ("superintendent", "project engineer", "project manager", "mep coordinator", "foreman",
              "electrical foreman", "mechanical foreman", "warehouse lead", "safety manager", "field engineer",
              "general foreman", "pm", "pe")

PROMPT_VERSIONS = {
    "nameplate": "np-v3",
    "slip": "slip-v4",
    "ocr": "ocr-v1",
    "photo": "photo-v3",
    "whiteboard": "wb-v4",
    "voice": "voice-v4",
    "meeting": "voice-v4",
    "video": "video-v4",
    "document": "slip-v3",
}


def gemini_api_key() -> str | None:
    for name in GEMINI_API_KEY_ENV:
        v = os.environ.get(name)
        if v:
            return v
    env_file = REPO_ROOT / ".env"
    if env_file.is_file():
        for raw in env_file.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, value = line.split("=", 1)
            if name.strip() in GEMINI_API_KEY_ENV:
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                    value = value[1:-1]
                return value or None
    return None


def price(model: str, input_tokens: int, output_tokens: int, audio: bool = False) -> float:
    base = model.split("/")[-1]
    p = PRICING_USD_PER_M.get(base)
    if p is None:
        # unknown model: price as the most expensive Flash-Lite entry so we never under-report
        p = PRICING_USD_PER_M["gemini-3.5-flash-lite"]
    inp = p[1] if audio else p[0]
    return round(input_tokens / 1e6 * inp + output_tokens / 1e6 * p[2], 6)

# ------------------------------------------------------------------ workflow (loops, brief)
ESCALATE_CRITICAL_DAYS = 1.0  # an open loop on a critical finding is overdue after this many days
ESCALATE_OTHER_DAYS = 3.0

# ------------------------------------------------------------------ tickets (B1)
ACK_WORKING_HOURS = 4  # an assigned ticket not acknowledged within this many working hours climbs one level
WORK_START = "07:00"  # sim working hours, project tz
SHIFT_END = "18:00"
NEED_BY_BUFFER_H = 0
TICKET_ACTIONS = ("assign", "ack", "start", "submit_proof", "verify", "reject_proof", "close_without_proof",
                  "choose_option", "escalate", "reopen", "authorize", "cant_do")
AUTO_ASSIGN_KINDS = ("prerequisite", "pick", "inspection", "proof_request", "checklist")

# ------------------------------------------------------------------ dependencies (B2)
LOOKAHEAD_DAYS = 3  # calendar days: the site works Sat/Sun
INSPECTION_LEAD_DAYS = 2  # a hold point's inspection must be booked this many days ahead
FIX_LEAD_DAYS = {"delivered": 1, "pad_cured": 0, "room_ready": 1, "submittal_ok": 5, "inspected_L2": 2}
AUTHORIZED_SIGNOFF = {"energized": ["superintendent"], "first_start": ["superintendent"]}
