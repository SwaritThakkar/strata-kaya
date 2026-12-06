// Turns a snapshot (nodes, edges, findings) into what the console draws: equipment with a
// planned spot and an observed spot, decisions, rooms, and findings grouped and ranked.
import type { Finding, FindingCode, GraphEdge, GraphNode, Severity } from '../types'

export type Bucket = 'attention' | 'review' | 'verified' | 'resolved'

export interface FindingGroup {
  key: string
  lead: Finding
  all: Finding[]
  bucket: Bucket
  subjectId: string | null
  roomId: string | null
  levelId: string | null
}

export interface Spot {
  roomId: string
  levelId: string
  x: number
  y: number
}

export interface Item {
  id: string
  tag: string
  levelId: string
  planned: Spot
  observed: (Spot & { t: string | null }) | null
  displaced: boolean
  crossLevel: boolean
  state: 'conflict' | 'review' | 'verified' | 'quiet'
  groups: FindingGroup[]
  decisionIds: string[]
}

export interface DecisionMark {
  id: string
  quote: string
  action: string
  subjectIds: string[]
  roomIds: string[]
  supersedes: boolean
  t: string | null
}

export interface RoomInfo {
  id: string
  roomId: string
  name: string
  levelId: string
  svgId: string
  x: number
  y: number
  attention: number
  review: number
}

export interface SiteModel {
  items: Map<string, Item>
  rooms: Map<string, RoomInfo>
  decisions: Map<string, DecisionMark>
  groups: FindingGroup[]
  byBucket: Record<Bucket, FindingGroup[]>
  levelAttention: Record<string, number>
  findingToGroup: Map<string, FindingGroup>
}

export const SEVERITY_RANK: Record<Severity, number> = { critical: 0, high: 1, medium: 2, info: 3 }

const CODE_RANK: Partial<Record<FindingCode, number>> = {
  DECISION_NOT_IN_SYSTEM: 0,
  WRONG_LOCATION: 1,
  INSTALL_BEFORE_APPROVAL: 2,
  CONFLICTING_DECISIONS: 3,
  SPEC_MISMATCH: 4,
  DAMAGED_ON_ARRIVAL: 5,
  SHORT_SHIPMENT: 6,
  OVER_SHIPMENT: 6,
  STALE_RECORD: 7,
  AREA_NOT_READY: 7,
}

export const CODE_LABEL: Record<FindingCode, string> = {
  VERIFIED_MATCH: 'Verified',
  WRONG_LOCATION: 'Wrong location',
  DECISION_NOT_IN_SYSTEM: 'Decision not in the records',
  SPEC_MISMATCH: 'Spec mismatch',
  SHORT_SHIPMENT: 'Short shipment',
  OVER_SHIPMENT: 'Over shipment',
  DAMAGED_ON_ARRIVAL: 'Damaged on arrival',
  UNMATCHED_ITEM: 'Unmatched',
  AMBIGUOUS_IDENTITY: 'Ambiguous identity',
  INSTALL_BEFORE_APPROVAL: 'Installed before approval',
  AREA_NOT_READY: 'Area not ready',
  CONFLICTING_DECISIONS: 'Conflicting decisions',
  STALE_RECORD: 'Stale record',
  LOCATED: 'Located',
}

const ALWAYS_ATTENTION = new Set<FindingCode>(['DECISION_NOT_IN_SYSTEM', 'WRONG_LOCATION', 'CONFLICTING_DECISIONS', 'INSTALL_BEFORE_APPROVAL', 'DAMAGED_ON_ARRIVAL'])

export function bucketOf(f: Finding): Bucket {
  if (f.resolved) return 'resolved'
  if (f.code === 'VERIFIED_MATCH' || f.code === 'LOCATED') return 'verified'
  if (ALWAYS_ATTENTION.has(f.code)) return 'attention'
  if (f.severity === 'critical' || f.severity === 'high') return 'attention'
  if (f.code === 'STALE_RECORD' && !f.needs_human) return 'attention'
  return 'review'
}

const strip = (id: string | null | undefined, prefix: string) => (id ? id.replace(new RegExp(`^${prefix}:`), '') : null)
const tOf = (n: { valid_from?: string | null; recorded_at: string }) => n.valid_from ?? n.recorded_at

export function compareGroups(a: FindingGroup, b: FindingGroup) {
  return (
    SEVERITY_RANK[a.lead.severity] - SEVERITY_RANK[b.lead.severity] ||
    (CODE_RANK[a.lead.code] ?? 9) - (CODE_RANK[b.lead.code] ?? 9) ||
    Date.parse(b.lead.detected_at) - Date.parse(a.lead.detected_at)
  )
}

export function buildModel(nodes: GraphNode[], edges: GraphEdge[], findings: Finding[]): SiteModel {
  const byId = new Map(nodes.map((n) => [n.id, n]))

  // rooms
  const rooms = new Map<string, RoomInfo>()
  for (const n of nodes) {
    if (n.type !== 'Room' || !n.xy) continue
    const roomId = String(n.props.room_id ?? strip(n.id, 'room'))
    rooms.set(roomId, {
      id: n.id,
      roomId,
      name: String(n.props.name ?? n.label),
      levelId: String(n.props.level_id ?? ''),
      svgId: String(n.props.svg_element_id ?? `rm-${roomId}`),
      x: n.xy[0],
      y: n.xy[1],
      attention: 0,
      review: 0,
    })
  }
  const spotOf = (roomId: string | null | undefined): Spot | null => {
    const r = roomId ? rooms.get(roomId) : undefined
    return r ? { roomId: r.roomId, levelId: r.levelId, x: r.x, y: r.y } : null
  }

  // groups
  const groupMap = new Map<string, FindingGroup>()
  for (const f of findings) {
    const key = `${f.code}|${f.subject?.id ?? `${f.location?.id ?? ''}|${f.title}`}`
    const g = groupMap.get(key)
    if (g) {
      g.all.push(f)
      if (Date.parse(f.detected_at) > Date.parse(g.lead.detected_at)) g.lead = f
    } else groupMap.set(key, { key, lead: f, all: [f], bucket: 'review', subjectId: f.subject?.id ?? null, roomId: null, levelId: null })
  }
  const groups = [...groupMap.values()]
  for (const g of groups) {
    g.bucket = bucketOf(g.lead)
    if (g.all.some((f) => !f.resolved) && g.bucket === 'resolved') g.bucket = bucketOf({ ...g.lead, resolved: false })
    const subj = g.subjectId ? byId.get(g.subjectId) : undefined
    g.roomId = strip(g.lead.location?.id, 'room') ?? (subj ? String(subj.props.room_id ?? '') || null : null)
    g.levelId = (subj?.type === 'Equipment' ? String(subj.props.level_id ?? '') : null) || (g.roomId ? rooms.get(g.roomId)?.levelId ?? null : null)
  }
  groups.sort(compareGroups)
  const byBucket: Record<Bucket, FindingGroup[]> = { attention: [], review: [], verified: [], resolved: [] }
  for (const g of groups) byBucket[g.bucket].push(g)
  const findingToGroup = new Map<string, FindingGroup>()
  for (const g of groups) for (const f of g.all) findingToGroup.set(f.id, g)

  // observations: obs -DEPICTS-> eq, obs -OBSERVED_AT-> room ; eq -STORED_AT-> room
  const obsRoom = new Map<string, string>()
  const depicts = new Map<string, string[]>()
  const stored = new Map<string, { roomId: string; t: string }>()
  for (const e of edges) {
    if (e.type === 'OBSERVED_AT') obsRoom.set(e.src, strip(e.dst, 'room')!)
    else if (e.type === 'DEPICTS') depicts.set(e.dst, [...(depicts.get(e.dst) ?? []), e.src])
    else if (e.type === 'STORED_AT') {
      const prev = stored.get(e.src)
      const t = tOf(e)
      if (!prev || Date.parse(t) >= Date.parse(prev.t)) stored.set(e.src, { roomId: strip(e.dst, 'room')!, t })
    }
  }

  // decisions
  const decisions = new Map<string, DecisionMark>()
  const supersedes = new Set(edges.filter((e) => e.type === 'SUPERSEDES').map((e) => e.src))
  for (const n of nodes) {
    if (n.type !== 'Decision') continue
    decisions.set(n.id, {
      id: n.id,
      quote: String(n.props.quote ?? n.label),
      action: String(n.props.action ?? 'other'),
      subjectIds: [],
      roomIds: [],
      supersedes: supersedes.has(n.id),
      t: tOf(n),
    })
  }
  for (const e of edges) {
    if (e.type !== 'DECIDED') continue
    const d = decisions.get(e.src)
    if (!d) continue
    if (e.dst.startsWith('eq:')) d.subjectIds.push(e.dst)
    else if (e.dst.startsWith('room:')) d.roomIds.push(strip(e.dst, 'room')!)
  }

  // equipment
  const items = new Map<string, Item>()
  for (const n of nodes) {
    if (n.type !== 'Equipment' || !n.xy) continue
    const levelId = String(n.props.level_id ?? '')
    const roomId = String(n.props.room_id ?? '')
    const planned: Spot = { roomId, levelId, x: n.xy[0], y: n.xy[1] }
    const myGroups = groups.filter((g) => g.subjectId === n.id)

    // where the site shows it: a wrong-location finding is authoritative, then the latest sighting
    let obs: { roomId: string; t: string | null } | null = null
    const wl = myGroups.find((g) => g.lead.code === 'WRONG_LOCATION' && !g.lead.resolved)
    const wlRoom = wl?.lead.observed?.values?.room
    if (typeof wlRoom === 'string') obs = { roomId: wlRoom, t: wl!.lead.detected_at }
    else {
      for (const oid of depicts.get(n.id) ?? []) {
        const o = byId.get(oid)
        const r = obsRoom.get(oid)
        if (!o || !r) continue
        const t = tOf(o)
        if (!obs || Date.parse(t) >= Date.parse(obs.t ?? '0')) obs = { roomId: r, t }
      }
      const st = stored.get(n.id)
      if (st && (!obs || Date.parse(st.t) >= Date.parse(obs.t ?? '0'))) obs = st
    }
    const obsSpot = obs ? spotOf(obs.roomId) : null
    const observed = obsSpot ? { ...obsSpot, t: obs!.t } : null
    const displaced = !!observed && observed.roomId !== roomId
    const active = myGroups.filter((g) => g.bucket !== 'resolved')
    const state: Item['state'] = active.some((g) => g.bucket === 'attention')
      ? 'conflict'
      : active.some((g) => g.bucket === 'review')
        ? 'review'
        : active.some((g) => g.bucket === 'verified')
          ? 'verified'
          : 'quiet'
    items.set(n.id, {
      id: n.id,
      tag: String(n.props.tag ?? n.label),
      levelId,
      planned,
      observed: displaced ? observed : observed ? { ...planned, t: observed.t } : null,
      displaced,
      crossLevel: displaced && observed!.levelId !== levelId,
      state,
      groups: myGroups,
      decisionIds: [...decisions.values()].filter((d) => d.subjectIds.includes(n.id)).map((d) => d.id),
    })
  }

  // per-room and per-level counts
  const levelAttention: Record<string, number> = {}
  for (const g of groups) {
    if (g.bucket !== 'attention' && g.bucket !== 'review') continue
    const r = g.roomId ? rooms.get(g.roomId) : undefined
    if (r) r[g.bucket] += 1
    if (g.bucket === 'attention' && g.levelId) levelAttention[g.levelId] = (levelAttention[g.levelId] ?? 0) + 1
  }

  return { items, rooms, decisions, groups, byBucket, levelAttention, findingToGroup }
}
