// Pure scene builder: from the site model to the marks, labels and leaders of one sheet pane.
import type { Colors } from '../design/tokens'
import type { Layers } from './store'
import type { Item, SiteModel } from './model'

export type Pane = 'overlay' | 'planned' | 'observed' | 'diff'

export interface VNode {
  key: string
  x: number
  y: number
  size: number
  color: string
  opacity: number
  z: number
  item: string | null
}

export interface VLabel {
  at: string // node key
  text: string
  sub?: string
  tone: 'ink' | 'conflict' | 'muted' | 'decision'
  side?: 'right' | 'left'
}

export interface VLeader {
  from: string
  to: string
  tone: 'conflict' | 'muted' | 'decision'
  fromR: number
  toR: number
}

export interface VStub {
  at: string
  r: number
  text: string
  tone: 'conflict' | 'muted'
}

export interface Scene {
  nodes: VNode[]
  labels: VLabel[]
  leaders: VLeader[]
  stubs: VStub[]
  litRooms: string[]
  focus: { x: number; y: number }[]
}

export interface SceneOpts {
  level: string
  pane: Pane
  layers: Layers
  selected: string | null
  hover: string | null
  zoom: 'overview' | 'level' | 'detail'
  colors: Colors
}

const RING = 8
const HOLE = 6.25
const MARK_IN = 4
const MARK = 5.5
const DEC = 4

export function buildScene(m: SiteModel, o: SceneOpts): Scene {
  const c = o.colors
  const nodes: VNode[] = []
  const labels: VLabel[] = []
  const leaders: VLeader[] = []
  const stubs: VStub[] = []
  const lit = new Set<string>()
  const focus: { x: number; y: number }[] = []
  const diff = o.pane === 'diff'
  const showGhost = o.pane !== 'observed'
  const showMark = o.pane !== 'planned'

  const isVisible = (it: Item) => {
    if (it.id === o.selected || it.id === o.hover) return true
    if (it.state === 'conflict') return true
    if (diff) return false
    if (o.zoom === 'detail' && it.state === 'review') return true
    if (o.layers.planned && it.planned.levelId === o.level) return true
    if (o.layers.observed && it.observed?.levelId === o.level) return true
    return false
  }

  // room aggregation when zoomed out past the level
  if (o.zoom === 'overview') {
    for (const r of m.rooms.values()) {
      if (r.levelId !== o.level || (!r.attention && !r.review)) continue
      const n = r.attention || r.review
      nodes.push({
        key: `r:${r.roomId}`,
        x: r.x,
        y: r.y,
        size: 6 + Math.min(n, 6) * 1.5,
        color: r.attention ? c.conflict : c['ink-3'],
        opacity: r.attention ? 1 : 0.6,
        z: 1,
        item: null,
      })
      labels.push({ at: `r:${r.roomId}`, text: `${r.roomId}`, sub: r.attention ? `${r.attention} to act on` : `${r.review} to review`, tone: r.attention ? 'ink' : 'muted' })
    }
    return { nodes, labels, leaders, stubs, litRooms: [], focus }
  }

  // observed slots per room so several marks in one room don't stack
  const slot = new Map<string, number>()
  const observedXY = (it: Item) => {
    const ob = it.observed!
    if (!it.displaced) return { x: it.planned.x, y: it.planned.y }
    const k = ob.roomId
    const i = slot.get(k) ?? 0
    slot.set(k, i + 1)
    const dx = (i % 3) * 34 - (i % 3 === 2 ? 68 : 0)
    return { x: ob.x + dx, y: ob.y - 44 - Math.floor(i / 3) * 30 }
  }

  const selectedItem = o.selected ? m.items.get(o.selected) : undefined

  for (const it of m.items.values()) {
    if (!isVisible(it)) continue
    const onPlanned = it.planned.levelId === o.level
    const onObserved = it.observed?.levelId === o.level
    if (!onPlanned && !onObserved) continue
    const conflict = it.state === 'conflict'
    const sel = it.id === o.selected
    const emphasis = sel || it.id === o.hover
    const dim = !!selectedItem && !sel ? 0.45 : 1
    const ink = diff ? (conflict ? c.conflict : c['ink-3']) : c.ink
    const ghostColor = diff ? c['ink-3'] : c.planned

    if (sel) {
      lit.add(it.planned.roomId)
      if (it.observed) lit.add(it.observed.roomId)
      if (onPlanned) focus.push({ x: it.planned.x, y: it.planned.y })
      if (onObserved && it.observed) focus.push({ x: it.observed.x, y: it.observed.y - 44 })
    }

    const gKey = `g:${it.id}`
    const oKey = `o:${it.id}`
    if (onPlanned && showGhost) {
      if (sel) nodes.push({ key: `s:${it.id}`, x: it.planned.x, y: it.planned.y, size: 16, color: c.ink, opacity: 0.12, z: 0, item: it.id })
      // a conflict with nothing seen on site (records vs decision) puts the accent on the ring
      const ringColor = conflict && !it.observed ? c.conflict : ghostColor
      nodes.push({ key: gKey, x: it.planned.x, y: it.planned.y, size: RING, color: ringColor, opacity: dim, z: 2, item: it.id })
      nodes.push({ key: `h:${it.id}`, x: it.planned.x, y: it.planned.y, size: HOLE, color: c.bg, opacity: 1, z: 3, item: it.id })
    }

    let markXY: { x: number; y: number } | null = null
    if (it.observed && onObserved && showMark) {
      markXY = o.pane === 'observed' && !it.displaced ? { x: it.planned.x, y: it.planned.y } : observedXY(it)
      const inside = !it.displaced && onPlanned && showGhost
      const color = conflict ? c.conflict : ink
      if (sel && !showGhost) nodes.push({ key: `s:${it.id}`, x: markXY.x, y: markXY.y, size: 16, color: c.ink, opacity: 0.12, z: 0, item: it.id })
      nodes.push({ key: oKey, x: markXY.x, y: markXY.y, size: inside ? MARK_IN : MARK, color, opacity: diff && !conflict ? 0.6 : dim, z: 4, item: it.id })
    }

    // the displacement leader, same sheet
    if (onPlanned && showGhost && markXY && it.displaced && !it.crossLevel) {
      leaders.push({ from: gKey, to: oKey, tone: conflict ? 'conflict' : 'muted', fromR: RING + 3, toR: MARK + 3 })
    }
    // the displacement crosses levels: a stub and a note
    if (it.crossLevel && o.pane !== 'observed' && onPlanned && showGhost) {
      stubs.push({ at: gKey, r: RING + 3, text: `Seen in ${it.observed!.roomId}`, tone: conflict ? 'conflict' : 'muted' })
    }
    if (it.crossLevel && onObserved && showMark && markXY) {
      stubs.push({ at: oKey, r: MARK + 3, text: `Planned for ${it.planned.roomId}`, tone: 'muted' })
    }

    const showLabel = emphasis || conflict || o.zoom === 'detail'
    if (showLabel) {
      const at = onPlanned && showGhost ? gKey : oKey
      const sub = sel || it.id === o.hover ? undefined : undefined
      labels.push({ at, text: it.tag, sub, tone: emphasis ? 'ink' : conflict ? 'ink' : 'muted' })
    }

    // decisions about this item
    const showDec = o.layers.decision || diff || sel || o.pane === 'planned'
    if (showDec && onPlanned && it.decisionIds.length) {
      // one amber mark per item, however many times it was discussed; the panel lists them
      const decs = it.decisionIds.map((id) => m.decisions.get(id)).filter((d) => !!d && (!diff || d.supersedes))
      if (decs.length) {
        const key = `d:${it.id}`
        nodes.push({ key, x: it.planned.x + 24, y: it.planned.y - 24, size: DEC, color: c.decision, opacity: dim, z: 5, item: it.id })
        if (sel || diff) leaders.push({ from: key, to: gKey, tone: 'decision', fromR: DEC + 2, toR: RING + 3 })
      }
    }
  }

  return { nodes, labels, leaders, stubs, litRooms: [...lit], focus }
}
