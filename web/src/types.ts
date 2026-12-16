// Mirrors strata/schema.py (SCHEMA_VERSION "strata/1.0"). Datetimes arrive as ISO strings.

export type ISODate = string

export type Layer = 'planned' | 'observed' | 'decision'

export type NodeType =
  | 'Project'
  | 'Level'
  | 'Room'
  | 'Equipment'
  | 'POLine'
  | 'Submittal'
  | 'ScheduleActivity'
  | 'Delivery'
  | 'Capture'
  | 'Observation'
  | 'Decision'
  | 'Role'

export type EdgeType =
  | 'LOCATED_IN'
  | 'SPECIFIED_AT'
  | 'ORDERED_ON'
  | 'APPROVED_BY'
  | 'SCHEDULED_IN'
  | 'PRECEDES'
  | 'DELIVERED_ON'
  | 'OBSERVED_AT'
  | 'DEPICTS'
  | 'PART_OF'
  | 'SAME_AS'
  | 'DECIDED'
  | 'SUPERSEDES'
  | 'CONTRADICTS'
  | 'BLOCKS'
  | 'STORED_AT'

export type CaptureKind =
  | 'photo'
  | 'nameplate'
  | 'slip'
  | 'voice'
  | 'meeting'
  | 'video'
  | 'whiteboard'
  | 'document'

export const CAPTURE_KINDS: CaptureKind[] = [
  'photo',
  'nameplate',
  'slip',
  'voice',
  'meeting',
  'video',
  'whiteboard',
  'document',
]

export type FindingCode =
  | 'VERIFIED_MATCH'
  | 'WRONG_LOCATION'
  | 'DECISION_NOT_IN_SYSTEM'
  | 'SPEC_MISMATCH'
  | 'SHORT_SHIPMENT'
  | 'OVER_SHIPMENT'
  | 'DAMAGED_ON_ARRIVAL'
  | 'UNMATCHED_ITEM'
  | 'AMBIGUOUS_IDENTITY'
  | 'INSTALL_BEFORE_APPROVAL'
  | 'AREA_NOT_READY'
  | 'CONFLICTING_DECISIONS'
  | 'STALE_RECORD'
  | 'LOCATED'

export type Severity = 'critical' | 'high' | 'medium' | 'info'
export const SEVERITIES: Severity[] = ['critical', 'high', 'medium', 'info']

export type Status = 'ok' | 'needs_human' | 'no_match' | 'error'

export interface Locator {
  page?: number | null
  bbox?: [number, number, number, number] | number[] | null
  row?: number | null
  column?: string | null
  t_start?: number | null
  t_end?: number | null
  frame_ts?: number | null
  svg_element_id?: string | null
}

export type SourceKind = 'image' | 'audio' | 'video' | 'pdf' | 'csv' | 'svg' | 'json' | 'text'

export interface Evidence {
  id: string
  source: string
  source_kind: SourceKind
  sha256: string
  locator: Locator
  excerpt?: string | null
  extracted_by?: string | null
}

export interface GraphNode {
  id: string
  type: NodeType
  layer: Layer
  label: string
  props: Record<string, unknown>
  valid_from?: ISODate | null
  valid_to?: ISODate | null
  recorded_at: ISODate
  evidence_ids: string[]
  xy?: [number, number] | number[] | null
}

export interface GraphEdge {
  id: string
  type: EdgeType
  src: string
  dst: string
  layer: Layer
  confidence: number
  props: Record<string, unknown>
  valid_from?: ISODate | null
  valid_to?: ISODate | null
  recorded_at: ISODate
  invalidated_by?: string | null
  evidence_ids: string[]
}

export interface GraphDelta {
  nodes_added: GraphNode[]
  edges_added: GraphEdge[]
  edges_invalidated: string[]
}

export interface GraphSnapshot {
  as_of: ISODate
  nodes: GraphNode[]
  edges: GraphEdge[]
}

export interface EntityRef {
  id: string
  type: NodeType
  label: string
  tag?: string | null
}

export interface Claim {
  summary: string
  values: Record<string, unknown>
  evidence_ids: string[]
}

export interface Candidate {
  entity: EntityRef
  score: number
  reasons: string[]
}

export type DraftActionKind =
  | 'hold_install'
  | 'rfi'
  | 'change_order_request'
  | 'osd_claim'
  | 'notify'
  | 'update_record'
  | 'request_resubmittal'
  | 'verify_on_site'
  | 'move_order'

export interface DraftAction {
  id: string
  kind: DraftActionKind
  title: string
  to_role: string
  body: string
  status: 'draft'
  requires_approval: boolean
}

export interface Finding {
  id: string
  code: FindingCode
  severity: Severity
  title: string
  explanation: string
  subject?: EntityRef | null
  location?: EntityRef | null
  expected?: Claim | null
  observed?: Claim | null
  decision?: Claim | null
  confidence: number
  needs_human: boolean
  human_question?: string | null
  candidates: Candidate[]
  action_ids: string[]
  node_ids: string[]
  edge_ids: string[]
  detected_at: ISODate
  resolved: boolean
}

export interface AskStep {
  tool: string
  args: Record<string, unknown>
  status: Status
  summary: string
}

export interface AskAnswer {
  question: string
  question_source: 'text' | 'audio' | 'image' | 'mixed'
  transcript_evidence_id?: string | null
  image_evidence_id?: string | null
  text: string
  spoken: string
  citations: string[]
  steps: AskStep[]
  grounded: boolean
}

export interface ModelUsage {
  model: string
  calls: number
  cache_hits: number
  input_tokens: number
  output_tokens: number
  usd: number
}

export interface Telemetry {
  latency_ms: number
  models: ModelUsage[]
}

export interface Envelope {
  schema: string
  tool: string
  request_id: string
  project_id: string
  as_of: ISODate
  status: Status
  summary: string
  confidence: number
  needs_human: boolean
  human_question?: string | null
  findings: Finding[]
  entities: EntityRef[]
  actions: DraftAction[]
  evidence: Evidence[]
  graph_delta?: GraphDelta | null
  snapshot?: GraphSnapshot | null
  timeline?: Record<string, unknown>[] | null
  cursor?: string | null
  answer?: AskAnswer | null
  telemetry: Telemetry
  provenance_hash: string
}

// ---- UI-side derived shapes (not part of the wire contract)

export interface LevelInfo {
  id: string
  name: string
  drawing: string // sheet id, used for /drawings/{sheet}.svg
}

export interface ProjectInfo {
  id: string
  name: string
  site_address?: string
  timezone?: string
  sim_start: ISODate
  sim_end: ISODate
  levels: LevelInfo[]
}

export type TimelineEventType =
  | 'capture'
  | 'finding'
  | 'decision'
  | 'delivery'
  | 'graph'
  | 'resolve'
  | 'other'

export interface TimelineEvent {
  t: ISODate
  type: TimelineEventType
  label: string
  ref?: string
  raw: Record<string, unknown>
}

// ---------------------------------------------------------------- tickets, dependencies, inbox (strata/schema.py)

export type TicketState = 'draft' | 'assigned' | 'acknowledged' | 'in_progress' | 'proof_submitted' | 'verified' | 'closed' | 'superseded'
export const TICKET_OPEN: TicketState[] = ['draft', 'assigned', 'acknowledged', 'in_progress', 'proof_submitted']

export interface Party {
  role: string
  company?: string | null
}

export interface ProofSpec {
  kind: 'photo_serial_room' | 'photo_room' | 'document_report' | 'record_change' | 'pick' | 'signed_permit' | 'confirm'
  tag?: string | null
  room_id?: string | null
  serial?: string | null
  states?: string[]
  finding_id?: string | null
  report_type?: string | null
  safety?: boolean
  text: string
}

export interface Precheck {
  passed: boolean | null
  reasons: string[]
  capture_id?: string | null
  evidence_ids: string[]
}

export interface RecordChange {
  record: string
  ref?: string | null
  before?: string | null
  after?: string | null
  text: string
  evidence_ids: string[]
}

/** One side of a decision conflict: what was said, when, and where to hear it. */
export interface DecisionSource {
  decision_ids: string[]
  quotes: string[]
  said_at: ISODate
  capture_id?: string | null
  source_kind?: string | null
  speaker_role?: string | null
  evidence_id?: string | null
  t_start?: number | null
  t_end?: number | null
  summary: string
}

/** What picking an option changes (records, superseded tickets, roles told, work already done). */
export interface OptionImpact {
  records: RecordChange[]
  supersedes: string[]
  told: string[]
  schedule?: string | null
  work_done: string
}

export interface TicketOption {
  id: string
  label: string
  cost_driver?: string | null
  owner_role?: string | null
  effect: string
  proof_kind?: string | null
  source?: DecisionSource | null
  impact?: OptionImpact | null
}

export interface TicketEvent {
  status: string
  by_role?: string | null
  note?: string | null
  at: ISODate
  capture_id?: string | null
  option_id?: string | null
}

export interface Ticket {
  id: string
  kind: 'fix' | 'prerequisite' | 'promise' | 'pick' | 'records' | 'inspection' | 'gate' | 'proof_request' | 'checklist'
  source: 'finding' | 'change' | 'promise' | 'dependency' | 'conflict' | 'closeout'
  source_id: string
  source_ids?: string[]
  parent_id?: string | null
  children: string[]
  title: string
  body: string
  subject?: EntityRef | null
  room_id?: string | null
  doer: Party
  accountable: string
  verifier_role: string
  proof: ProofSpec
  precheck?: Precheck | null
  need_by?: ISODate | null
  need_by_basis?: string | null
  state: TicketState
  escalated: boolean
  escalation_level?: number
  blocks: string[]
  waiting_roles: string[]
  interrupt: boolean
  interrupt_reason?: string | null
  options: TicketOption[]
  chosen_option?: string | null
  drafts: DraftAction[]
  events: TicketEvent[]
  opened_at: ISODate
  updated_at: ISODate
  verified_at?: ISODate | null
  closed_at?: ISODate | null
  close_reason?: string | null
  reopened_count?: number
  step_id?: string | null
  severity: Severity
  evidence_ids: string[]
  proof_evidence_ids: string[]
}

export interface StepRow {
  id: string
  name: string
  label: string
  state: 'done' | 'in_progress' | 'not_started' | 'blocked' | 'contradicted' | 'unknown' | string
  reason?: string | null
  start?: string | null
  end?: string | null
  owner: string
  cx?: string | null
  itp?: 'hold' | 'witness' | 'gate' | null
}

export interface ChainRow {
  kind: 'chain'
  tag: string
  sentence: string
  risks: number
  evidence_ids: string[]
  steps: StepRow[]
}

export interface Notification {
  id: string
  role: string
  kind: string
  title: string
  body: string
  created_at: ISODate
  read: boolean
  ticket_id?: string | null
  finding_id?: string | null
  interrupt: boolean
  evidence_ids: string[]
}

