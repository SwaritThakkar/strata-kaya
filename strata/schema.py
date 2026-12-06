"""Shared data contract for Strata. Every module, the MCP server, the REST API and the
web UI speak these types. Change only with the integrator's agreement (see docs/CONTRACT.md).
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field

SCHEMA_VERSION = "strata/1.0"


# ---------------------------------------------------------------- enums


class Layer(str, Enum):
    planned = "planned"  # what the systems say (POs, submittals, drawings, schedule)
    observed = "observed"  # what the site shows (photos, audio, video, slips)
    decision = "decision"  # what people decided (spoken / written on site)


class NodeType(str, Enum):
    project = "Project"
    level = "Level"
    room = "Room"  # rooms, yards, laydown areas, warehouse bays: anything with a location id
    equipment = "Equipment"  # a tagged asset, e.g. CH-4B, GEN-01
    po_line = "POLine"
    submittal = "Submittal"
    activity = "ScheduleActivity"
    delivery = "Delivery"
    capture = "Capture"  # one photo / audio / video / document received from site
    observation = "Observation"  # one thing seen or heard inside a capture
    decision = "Decision"
    role = "Role"  # synthetic role id only (e.g. "superintendent"); never a real person


class EdgeType(str, Enum):
    located_in = "LOCATED_IN"  # Room -> Level, Level -> Project
    specified_at = "SPECIFIED_AT"  # Equipment -> Room (planned)
    ordered_on = "ORDERED_ON"  # Equipment -> POLine
    approved_by = "APPROVED_BY"  # Equipment -> Submittal
    scheduled_in = "SCHEDULED_IN"  # Equipment -> ScheduleActivity
    precedes = "PRECEDES"  # ScheduleActivity -> ScheduleActivity
    delivered_on = "DELIVERED_ON"  # POLine -> Delivery
    observed_at = "OBSERVED_AT"  # Observation -> Room
    depicts = "DEPICTS"  # Observation -> Equipment (entity resolution result)
    part_of = "PART_OF"  # Observation -> Capture
    same_as = "SAME_AS"  # mention -> entity, with confidence
    decided = "DECIDED"  # Decision -> Equipment / Room
    supersedes = "SUPERSEDES"  # Decision -> the planned edge it overrides
    contradicts = "CONTRADICTS"  # Decision -> Decision
    blocks = "BLOCKS"
    stored_at = "STORED_AT"  # Equipment -> Room (warehouse / laydown) observed


class CaptureKind(str, Enum):
    photo = "photo"  # general site photo (installed equipment, room state, damage)
    nameplate = "nameplate"  # close-up of an equipment nameplate / tag
    slip = "slip"  # packing slip / bill of lading / delivery ticket
    voice = "voice"  # voice note (synthetic voice)
    meeting = "meeting"  # longer recording: site walk, coordination call
    video = "video"  # site-walk video, frames + narration
    whiteboard = "whiteboard"  # handwritten / whiteboard / markup photo
    document = "document"  # PDF or other doc dropped from site


class FindingCode(str, Enum):
    verified_match = "VERIFIED_MATCH"
    wrong_location = "WRONG_LOCATION"
    decision_not_in_system = "DECISION_NOT_IN_SYSTEM"
    spec_mismatch = "SPEC_MISMATCH"
    short_shipment = "SHORT_SHIPMENT"
    over_shipment = "OVER_SHIPMENT"
    damaged_on_arrival = "DAMAGED_ON_ARRIVAL"
    unmatched_item = "UNMATCHED_ITEM"
    ambiguous_identity = "AMBIGUOUS_IDENTITY"
    install_before_approval = "INSTALL_BEFORE_APPROVAL"
    area_not_ready = "AREA_NOT_READY"
    conflicting_decisions = "CONFLICTING_DECISIONS"
    stale_record = "STALE_RECORD"  # systems say X, site shows not-X (e.g. "delivered" but still at yard)
    located = "LOCATED"  # answer to where_is


class Severity(str, Enum):
    critical = "critical"
    high = "high"
    medium = "medium"
    info = "info"


class Status(str, Enum):
    ok = "ok"
    needs_human = "needs_human"
    no_match = "no_match"
    error = "error"


# ---------------------------------------------------------------- evidence


class Locator(BaseModel):
    """Where inside a source the evidence sits. Fill only the fields that apply."""

    page: int | None = None  # 1-based, for PDFs
    bbox: list[float] | None = None  # [x0, y0, x1, y1] normalised 0..1 on image / page / frame
    row: int | None = None  # 1-based data row, for CSV
    column: str | None = None
    t_start: float | None = None  # seconds, for audio / video
    t_end: float | None = None
    frame_ts: float | None = None  # seconds, for a video frame
    svg_element_id: str | None = None  # for drawings


class Evidence(BaseModel):
    id: str  # "ev_" + short hash
    source: str  # path relative to the project dir, e.g. "captures/day3/IMG_0412.jpg"
    source_kind: Literal[
        "image", "audio", "video", "pdf", "csv", "svg", "json", "text"
    ]
    sha256: str  # hash of the source file
    locator: Locator = Field(default_factory=Locator)
    excerpt: str | None = None  # the exact text read / heard / the row values
    extracted_by: str | None = None  # "gemini-…", "csv", "deterministic", "cache:gemini-…"


# ---------------------------------------------------------------- graph


class Node(BaseModel):
    id: str  # stable, e.g. "eq:CH-4B", "room:L4-MECH-401", "po:PO-4422#3", "obs:cap_0012#1"
    type: NodeType
    layer: Layer
    label: str
    props: dict[str, Any] = Field(default_factory=dict)
    valid_from: datetime | None = None  # when it became true on site (event time)
    valid_to: datetime | None = None  # None = still true
    recorded_at: datetime  # when Strata learned it (transaction time)
    evidence_ids: list[str] = Field(default_factory=list)
    xy: list[float] | None = None  # [x, y] in the drawing coordinate space of its level, if known


class Edge(BaseModel):
    id: str
    type: EdgeType
    src: str
    dst: str
    layer: Layer
    confidence: float = 1.0
    props: dict[str, Any] = Field(default_factory=dict)
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    recorded_at: datetime
    invalidated_by: str | None = None  # edge/decision id that ended it
    evidence_ids: list[str] = Field(default_factory=list)


class GraphDelta(BaseModel):
    nodes_added: list[Node] = Field(default_factory=list)
    edges_added: list[Edge] = Field(default_factory=list)
    edges_invalidated: list[str] = Field(default_factory=list)


class GraphSnapshot(BaseModel):
    as_of: datetime
    nodes: list[Node]
    edges: list[Edge]


# ---------------------------------------------------------------- findings and actions


class EntityRef(BaseModel):
    id: str
    type: NodeType
    label: str
    tag: str | None = None


class Claim(BaseModel):
    """One side of a comparison: what the records say, or what the site shows."""

    summary: str  # "Specified in L4-MECH-401 (drawing M-401)"
    values: dict[str, Any] = Field(default_factory=dict)  # {"room": "L4-MECH-401", "kva": 2500}
    evidence_ids: list[str] = Field(default_factory=list)


class Candidate(BaseModel):
    entity: EntityRef
    score: float
    reasons: list[str]


class DraftAction(BaseModel):
    id: str
    kind: Literal[
        "hold_install", "rfi", "change_order_request", "osd_claim", "notify",
        "update_record", "request_resubmittal", "verify_on_site"
    ]
    title: str
    to_role: str  # synthetic role, e.g. "project_engineer"
    body: str
    status: Literal["draft"] = "draft"  # Strata never sends anything
    requires_approval: bool = True


class Finding(BaseModel):
    id: str  # stable: "fd_" + hash(code, subject, key evidence)
    code: FindingCode
    severity: Severity
    title: str
    explanation: str  # plain English, cites what disagrees with what
    subject: EntityRef | None = None
    location: EntityRef | None = None
    expected: Claim | None = None  # planned / system side
    observed: Claim | None = None  # site side
    decision: Claim | None = None  # spoken decision side, when relevant
    confidence: float
    needs_human: bool
    human_question: str | None = None
    candidates: list[Candidate] = Field(default_factory=list)
    action_ids: list[str] = Field(default_factory=list)
    node_ids: list[str] = Field(default_factory=list)  # subgraph to highlight in the UI
    edge_ids: list[str] = Field(default_factory=list)
    detected_at: datetime  # sim time when the finding appeared
    resolved: bool = False


# ---------------------------------------------------------------- ask (multimodal Q&A)


class AskStep(BaseModel):
    """One deterministic tool call the answer was built from."""

    tool: str  # e.g. "where_is"
    args: dict[str, Any] = Field(default_factory=dict)
    status: Status
    summary: str


class AskAnswer(BaseModel):
    question: str  # the question as understood (typed, or transcribed from audio)
    question_source: Literal["text", "audio", "image", "mixed"]
    transcript_evidence_id: str | None = None  # when the question came from audio
    image_evidence_id: str | None = None  # when a photo was attached
    text: str  # the answer, built only from facts in the steps' envelopes
    spoken: str  # short version for text-to-speech (≤ 40 words, no ids or symbols)
    citations: list[str] = Field(default_factory=list)  # evidence ids backing the answer
    steps: list[AskStep] = Field(default_factory=list)
    grounded: bool  # every tag/room/number in `text` was found in the step envelopes
    session_id: str | None = None  # conversation id; pass it back to continue (follow-ups, confirmations)
    follow_ups: list[str] = Field(default_factory=list)  # 2-3 suggested next questions built from the graph
    draft_capture: dict[str, Any] | None = None  # a "telling" turn's capture, awaiting the user's confirmation


# ---------------------------------------------------------------- envelope


class ModelUsage(BaseModel):
    model: str
    calls: int = 0
    cache_hits: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    usd: float = 0.0


class Telemetry(BaseModel):
    latency_ms: int
    models: list[ModelUsage] = Field(default_factory=list)


class Envelope(BaseModel):
    """Every MCP tool and REST endpoint returns exactly this."""

    schema_: str = Field(default=SCHEMA_VERSION, alias="schema")
    tool: str
    request_id: str
    project_id: str
    as_of: datetime
    status: Status
    summary: str  # one sentence a superintendent can act on
    confidence: float  # min over findings that drive the status, 1.0 if none
    needs_human: bool
    human_question: str | None = None
    findings: list[Finding] = Field(default_factory=list)
    entities: list[EntityRef] = Field(default_factory=list)
    actions: list[DraftAction] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)  # every evidence id referenced above
    graph_delta: GraphDelta | None = None
    snapshot: GraphSnapshot | None = None
    timeline: list[dict[str, Any]] | None = None  # tool-specific ordered events (where_is, decisions)
    cursor: str | None = None  # for get_changes
    answer: AskAnswer | None = None  # for ask_site
    telemetry: Telemetry
    provenance_hash: str  # sha256 over sorted evidence sha256s + finding ids

    model_config = {"populate_by_name": True}
