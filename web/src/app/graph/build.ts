// The knowledge graph as the console draws it. Observations fold into the capture that holds
// them, so a photo is one node linked to the items and room it shows. Findings become nodes
// attached to what they are about. Layout is computed once from the latest snapshot and kept
// stable, so scrubbing time only shows or hides things; nothing jumps.
import Graph from 'graphology'
import forceAtlas2 from 'graphology-layout-forceatlas2'
import noverlap from 'graphology-layout-noverlap'
import type { Finding, GraphEdge, GraphNode, Layer } from '../../types'
import { bucketOf, CODE_LABEL } from '../model'

export type Kind = 'level' | 'room' | 'equipment' | 'po' | 'submittal' | 'delivery' | 'activity' | 'capture' | 'decision' | 'finding'

export const KIND_LABEL: Record<Kind, string> = {
  level: 'Levels',
  room: 'Rooms',
  equipment: 'Equipment',
  po: 'Purchase orders',
  submittal: 'Submittals',
  delivery: 'Deliveries',
  activity: 'Schedule',
  capture: 'Site captures',
  decision: 'Decisions',
  finding: 'Findings',
}

export const KIND_SHAPE: Record<Kind, 'circle' | 'square' | 'diamond' | 'triangle'> = {
  level: 'square',
  room: 'square',
  equipment: 'circle',
  po: 'circle',
  submittal: 'circle',
  delivery: 'circle',
  activity: 'circle',
  capture: 'triangle',
  decision: 'diamond',
  finding: 'circle',
}

const TYPE_KIND: Record<string, Kind> = {
  Level: 'level',
  Room: 'room',
  Equipment: 'equipment',
  POLine: 'po',
  Submittal: 'submittal',
  Delivery: 'delivery',
  ScheduleActivity: 'activity',
  Capture: 'capture',
  Decision: 'decision',
}

export interface KNode {
  id: string
  kind: Kind
  label: string
  layer: Layer | 'conflict'
  sub: string
  levelId: string | null
  node?: GraphNode
  finding?: Finding
  attention?: boolean
}

export interface KEdge {
  id: string
  src: string
  dst: string
  rel: string // plain words
  layer: Layer | 'conflict'
  sourceIds: string[] // underlying graph edge ids (for as_of visibility and supersession)
  evidence: string[]
}

export interface KGraph {
  graph: Graph
  nodes: Map<string, KNode>
  edges: Map<string, KEdge>
}

const REL: Record<string, string> = {
  LOCATED_IN: 'is on',
  SPECIFIED_AT: 'specified for',
  ORDERED_ON: 'ordered on',
  APPROVED_BY: 'submittal',
  SCHEDULED_IN: 'scheduled in',
  DELIVERED_ON: 'delivered on',
  DEPICTS: 'shows',
  OBSERVED_AT: 'taken in',
  STORED_AT: 'stored in',
  DECIDED: 'about',
  CONTRADICTS: 'contradicts',
}

const short = (n: GraphNode) => {
  const p = n.props
  switch (n.type) {
    case 'Room':
      return String(p.room_id ?? n.label)
    case 'Level':
      return n.id.replace(/^level:/, '')
    case 'Equipment':
      return String(p.tag ?? n.label)
    case 'Capture':
      return String(p.file ?? n.label).split('/').pop()!
    case 'Decision':
      return `“${String(p.quote ?? n.label).slice(0, 34)}${String(p.quote ?? '').length > 34 ? '…' : ''}”`
    default:
      return n.label.length > 36 ? `${n.label.slice(0, 35)}…` : n.label
  }
}

const sub = (n: GraphNode) => {
  const p = n.props
  if (n.type === 'Equipment') return [p.manufacturer, p.model].filter(Boolean).join(' ')
  if (n.type === 'Room') return String(p.name ?? '')
  if (n.type === 'Capture') return String(p.kind ?? '')
  if (n.type === 'Decision') return String(p.action ?? '')
  return n.type
}

/** Build the display graph (with a stable clustered layout) from the latest snapshot. */
export function buildKGraph(nodes: GraphNode[], edges: GraphEdge[], findings: Finding[]): KGraph {
  const g = new Graph({ type: 'directed', multi: false })
  const kn = new Map<string, KNode>()
  const ke = new Map<string, KEdge>()

  const levelOf = (n: GraphNode): string | null => {
    const p = n.props
    if (n.type === 'Level') return n.id.replace(/^level:/, '')
    if (p.level_id) return String(p.level_id)
    return null
  }

  for (const n of nodes) {
    const kind = TYPE_KIND[n.type]
    if (!kind) continue
    kn.set(n.id, { id: n.id, kind, label: short(n), sub: sub(n), layer: n.layer, levelId: levelOf(n), node: n })
  }

  const add = (src: string, dst: string, rel: string, layer: KEdge['layer'], sourceId: string, evidence: string[]) => {
    if (!kn.has(src) || !kn.has(dst) || src === dst) return
    const id = `${src}>${dst}`
    const ex = ke.get(id)
    if (ex) {
      ex.sourceIds.push(sourceId)
      ex.evidence.push(...evidence)
      return
    }
    ke.set(id, { id, src, dst, rel, layer, sourceIds: [sourceId], evidence: [...evidence] })
  }

  // observation -> capture, so captures connect directly to what they show
  const obsCapture = new Map<string, string>()
  for (const e of edges) if (e.type === 'PART_OF' && e.src.startsWith('obs:')) obsCapture.set(e.src, e.dst)

  for (const e of edges) {
    switch (e.type) {
      case 'DEPICTS':
      case 'OBSERVED_AT': {
        const cap = obsCapture.get(e.src)
        if (cap) add(cap, e.dst, REL[e.type], 'observed', e.id, e.evidence_ids)
        break
      }
      case 'PART_OF':
      case 'SAME_AS':
      case 'PRECEDES':
      case 'SUPERSEDES':
      case 'BLOCKS':
        break
      default:
        add(e.src, e.dst, REL[e.type] ?? e.type.toLowerCase(), e.layer, e.id, e.evidence_ids)
    }
  }

  // levels for things that lack one: equipment/rooms carry level_id; others inherit from neighbours
  for (const k of kn.values()) if (!k.levelId && k.node?.type === 'Room') k.levelId = String(k.node.props.level_id ?? '') || null

  // findings (not the verified ones: those are the absence of a problem)
  const seen = new Set<string>()
  for (const f of findings) {
    const b = bucketOf(f)
    if (b === 'verified' || b === 'resolved') continue
    const key = `${f.code}|${f.subject?.id ?? f.location?.id ?? f.title}`
    if (seen.has(key)) continue
    seen.add(key)
    const id = `finding:${f.id}`
    kn.set(id, { id, kind: 'finding', label: CODE_LABEL[f.code], sub: f.title, layer: 'conflict', levelId: null, finding: f, attention: b === 'attention' })
    const targets = [f.subject?.id, f.location?.id].filter((x): x is string => !!x && kn.has(x))
    if (!targets.length) for (const nid of f.node_ids) if (kn.has(nid) && !nid.startsWith('cap:')) targets.push(nid)
    for (const t of [...new Set(targets)].slice(0, 2)) add(id, t, 'about', 'conflict', id, [])
  }

  // inherit a level through edges (two passes is enough for this graph's depth)
  for (let pass = 0; pass < 3; pass++)
    for (const e of ke.values()) {
      const a = kn.get(e.src)!
      const b = kn.get(e.dst)!
      if (!a.levelId && b.levelId) a.levelId = b.levelId
      else if (!b.levelId && a.levelId && b.kind !== 'level' && b.kind !== 'room') b.levelId = a.levelId
    }

  // seed: levels on a ring, rooms around their level, everything else near its first anchor
  const levels = [...kn.values()].filter((k) => k.kind === 'level')
  const center = new Map<string, { x: number; y: number }>()
  levels.forEach((l, i) => {
    const a = (i / Math.max(1, levels.length)) * Math.PI * 2 - Math.PI / 2
    center.set(l.levelId!, { x: Math.cos(a) * 1000, y: Math.sin(a) * 1000 })
  })
  const hash = (s: string) => {
    let h = 2166136261
    for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619)
    return ((h >>> 0) % 10000) / 10000
  }
  const pos = new Map<string, { x: number; y: number }>()
  for (const k of kn.values()) {
    const c = (k.levelId && center.get(k.levelId)) || { x: 0, y: 0 }
    const spread = k.kind === 'level' ? 0 : k.kind === 'room' ? 260 : 420
    const a = hash(k.id) * Math.PI * 2
    const r = spread * (0.4 + 0.6 * hash(k.id + 'r'))
    pos.set(k.id, { x: c.x + Math.cos(a) * r, y: c.y + Math.sin(a) * r })
  }

  for (const k of kn.values()) g.addNode(k.id, { ...pos.get(k.id)!, size: SIZE[k.kind] })
  for (const e of ke.values()) {
    const w = e.rel === 'specified for' || e.rel === 'is on' ? 3 : e.layer === 'conflict' ? 2 : 1
    g.addEdgeWithKey(e.id, e.src, e.dst, { weight: w })
  }

  forceAtlas2.assign(g, {
    iterations: 400,
    getEdgeWeight: 'weight',
    settings: { ...forceAtlas2.inferSettings(g), gravity: 0.6, scalingRatio: 18, strongGravityMode: false, barnesHutOptimize: true, adjustSizes: false, edgeWeightInfluence: 1 },
  })
  noverlap.assign(g, { maxIterations: 200, settings: { margin: 6, ratio: 3 } })
  return { graph: g, nodes: kn, edges: ke }
}

export const SIZE: Record<Kind, number> = {
  level: 13,
  room: 8,
  equipment: 6,
  po: 3.5,
  submittal: 3.5,
  delivery: 3.5,
  activity: 3,
  capture: 5,
  decision: 6,
  finding: 6.5,
}

/** Neighbourhood used by focus mode: one hop, plus findings/decisions/captures of an equipment's room. */
export function neighbourhood(k: KGraph, id: string): Set<string> {
  const out = new Set<string>([id])
  if (!k.graph.hasNode(id)) return out
  k.graph.forEachNeighbor(id, (n) => out.add(n))
  const kind = k.nodes.get(id)?.kind
  if (kind === 'equipment' || kind === 'finding') {
    // second hop through findings and decisions, so "why" is in view
    for (const n of [...out])
      if (n !== id && ['finding', 'decision'].includes(k.nodes.get(n)?.kind ?? ''))
        k.graph.forEachNeighbor(n, (m) => {
          if (k.nodes.get(m)?.kind !== 'level') out.add(m)
        })
  }
  return out
}
