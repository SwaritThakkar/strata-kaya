import * as THREE from 'three'

// The building, read from the six real drawing sheets. Rooms are polygons, doors are
// door-gap rects, equipment is a tagged <g> with a footprint rect. Walls are the merged
// room edges with the door gaps cut out. Everything is in metres after `toWorld`.

export type LevelId = 'L1' | 'L2' | 'L3' | 'L4' | 'SITE'
export const BUILDING: LevelId[] = ['L1', 'L2', 'L3', 'L4']
export const SHEET_OF: Record<LevelId, string> = { L1: 'A-101', L2: 'E-201', L3: 'M-301', L4: 'M-401', SITE: 'C-101' }

/** sheet units per metre: grid bays are 150 units = 30 ft */
export const UNIT = 16.4
export const S = 1 / UNIT
export const CX = 665
export const CY = 450
export const FLOOR = 6.5
export const WALL_H = 5.6
export const SLAB = 0.42
/** building footprint in sheet units (all four levels share it) */
export const FOOT = { x0: 140, y0: 120, x1: 1190, y1: 780 }
/** C-101 is drawn at a smaller scale: its "BUILDING 1 FOOTPRINT" rect maps onto FOOT */
const SITE_K = 2.4
const SITE_O = { u: 746, v: 346 }
/** site equipment footprints are drawn generously; shrink their size (not position) */
export const SITE_EQ_K = 1.45

export const siteToSheet = (u: number, v: number): [number, number] => [(u - SITE_O.u) * SITE_K + FOOT.x0, (v - SITE_O.v) * SITE_K + FOOT.y0]
/** sheet units → world x, z (metres) */
export const toWorld = (x: number, y: number): [number, number] => [(x - CX) * S, (y - CY) * S]
export const levelY = (id: LevelId) => (id === 'SITE' ? 0 : BUILDING.indexOf(id) * FLOOR)

export type Wall = { x: number; z: number; len: number; thick: number; h: number; base: number; rotY: number; ext: boolean }
export type EqItem = { tag: string; type: string; level: LevelId; x: number; z: number; w: number; d: number; poly?: [number, number][] }
export type Fence = { a: [number, number]; b: [number, number] }
export type Sheet = { level: LevelId; sheet: string; svg: string; walls: Wall[]; equipment: EqItem[]; fences: Fence[]; rooms: { id: string; kind: string; pts: [number, number][] }[]; openings: { x0: number; z0: number; x1: number; z1: number }[] }

type Seg = { o: 'h' | 'v'; c: number; a: number; b: number; ext: boolean }

function mergeIntervals(list: [number, number][]) {
  const s = [...list].sort((p, q) => p[0] - q[0])
  const out: [number, number][] = []
  for (const iv of s) {
    const last = out[out.length - 1]
    if (last && iv[0] <= last[1] + 0.5) last[1] = Math.max(last[1], iv[1])
    else out.push([iv[0], iv[1]])
  }
  return out
}

function subtract(iv: [number, number], cuts: [number, number][]) {
  let parts: [number, number][] = [iv]
  for (const c of cuts) {
    const next: [number, number][] = []
    for (const p of parts) {
      if (c[1] <= p[0] || c[0] >= p[1]) next.push(p)
      else {
        if (c[0] > p[0]) next.push([p[0], c[0]])
        if (c[1] < p[1]) next.push([c[1], p[1]])
      }
    }
    parts = next
  }
  return parts.filter((p) => p[1] - p[0] > 1)
}

function parse(level: LevelId, svg: string): Sheet {
  const doc = new DOMParser().parseFromString(svg, 'image/svg+xml')
  const site = level === 'SITE'
  const map = (x: number, y: number) => (site ? siteToSheet(x, y) : ([x, y] as [number, number]))
  const rooms: Sheet['rooms'] = []
  const segs: Seg[] = []
  const fences: Fence[] = []
  doc.querySelectorAll('polygon.room').forEach((el) => {
    const pts = (el.getAttribute('points') ?? '')
      .trim()
      .split(/\s+/)
      .map((p) => p.split(',').map(Number) as [number, number])
    const kind = el.getAttribute('data-kind') ?? 'room'
    rooms.push({ id: el.getAttribute('data-room') ?? '', kind, pts: pts.map(([x, y]) => map(x, y)) })
    for (let i = 0; i < pts.length; i++) {
      const [x0, y0] = map(...pts[i])
      const [x1, y1] = map(...pts[(i + 1) % pts.length])
      if (kind === 'room' || kind === 'warehouse') {
        if (Math.abs(y0 - y1) < 0.5) segs.push({ o: 'h', c: y0, a: Math.min(x0, x1), b: Math.max(x0, x1), ext: false })
        else if (Math.abs(x0 - x1) < 0.5) segs.push({ o: 'v', c: x0, a: Math.min(y0, y1), b: Math.max(y0, y1), ext: false })
      } else {
        fences.push({ a: toWorld(x0, y0), b: toWorld(x1, y1) })
      }
    }
  })
  if (!site) {
    const F = FOOT
    segs.push({ o: 'h', c: F.y0, a: F.x0, b: F.x1, ext: true }, { o: 'h', c: F.y1, a: F.x0, b: F.x1, ext: true })
    segs.push({ o: 'v', c: F.x0, a: F.y0, b: F.y1, ext: true }, { o: 'v', c: F.x1, a: F.y0, b: F.y1, ext: true })
  }
  // door gaps cut openings
  const doors: { o: 'h' | 'v'; c: number; a: number; b: number }[] = []
  doc.querySelectorAll('rect.door-gap').forEach((el) => {
    const x = +el.getAttribute('x')!
    const y = +el.getAttribute('y')!
    const w = +el.getAttribute('width')!
    const h = +el.getAttribute('height')!
    const [mx, my] = map(x + w / 2, y + h / 2)
    if (w < h) doors.push({ o: 'v', c: mx, a: my - (h / 2) * (site ? SITE_K : 1), b: my + (h / 2) * (site ? SITE_K : 1) })
    else doors.push({ o: 'h', c: my, a: mx - (w / 2) * (site ? SITE_K : 1), b: mx + (w / 2) * (site ? SITE_K : 1) })
  })
  // merge colinear segments
  const lines = new Map<string, { o: 'h' | 'v'; c: number; ivs: [number, number][]; ext: boolean }>()
  for (const s of segs) {
    const k = `${s.o}:${Math.round(s.c)}`
    const L = lines.get(k) ?? { o: s.o, c: s.c, ivs: [], ext: false }
    L.ivs.push([s.a, s.b])
    // a line on the footprint edge is exterior
    if (s.ext) L.ext = true
    lines.set(k, L)
  }
  const walls: Wall[] = []
  const openings: Sheet['openings'] = []
  const T = 6
  for (const L of lines.values()) {
    const cuts = doors.filter((d) => d.o === L.o && Math.abs(d.c - L.c) < 6).map((d) => [d.a, d.b] as [number, number])
    for (const iv of mergeIntervals(L.ivs)) {
      // extend by half the thickness so corners close
      const full: [number, number] = [iv[0] - T / 2, iv[1] + T / 2]
      for (const [a, b] of subtract(full, cuts)) {
        const mid = (a + b) / 2
        const [x, z] = L.o === 'h' ? toWorld(mid, L.c) : toWorld(L.c, mid)
        walls.push({ x, z, len: (b - a) * S, thick: (L.ext ? 9 : T) * S, h: WALL_H, base: 0, rotY: L.o === 'h' ? 0 : Math.PI / 2, ext: L.ext })
      }
      for (const [a, b] of cuts) {
        if (a < iv[0] || b > iv[1]) continue
        const mid = (a + b) / 2
        const [x, z] = L.o === 'h' ? toWorld(mid, L.c) : toWorld(L.c, mid)
        // lintel over the door
        walls.push({ x, z, len: (b - a) * S, thick: (L.ext ? 9 : T) * S, h: WALL_H - 2.6, base: 2.6, rotY: L.o === 'h' ? 0 : Math.PI / 2, ext: L.ext })
        const [x0, z0] = L.o === 'h' ? toWorld(a, L.c - 8) : toWorld(L.c - 8, a)
        const [x1, z1] = L.o === 'h' ? toWorld(b, L.c + 8) : toWorld(L.c + 8, b)
        openings.push({ x0, z0, x1, z1 })
      }
    }
  }
  const equipment: EqItem[] = []
  doc.querySelectorAll('g.equip').forEach((g) => {
    const tag = g.getAttribute('data-tag') ?? ''
    const type = g.getAttribute('data-type') ?? ''
    const r = g.querySelector('rect.eq')
    const pl = g.querySelector('polyline.bus')
    if (pl) {
      const pts = (pl.getAttribute('points') ?? '')
        .trim()
        .split(/\s+/)
        .map((p) => {
          const [x, y] = p.split(',').map(Number)
          return toWorld(...map(x, y))
        })
      const [x, z] = pts[0]
      equipment.push({ tag, type, level, x, z, w: 0, d: 0, poly: pts })
      return
    }
    if (!r) return
    const x = +r.getAttribute('x')!
    const y = +r.getAttribute('y')!
    const w = +r.getAttribute('width')!
    const h = +r.getAttribute('height')!
    const [cx, cy] = map(x + w / 2, y + h / 2)
    const [wx, wz] = toWorld(cx, cy)
    const k = site ? SITE_EQ_K : 1
    equipment.push({ tag, type, level, x: wx, z: wz, w: w * S * k, d: h * S * k })
  })
  return { level, sheet: SHEET_OF[level], svg, walls, equipment, fences, rooms, openings }
}

export type Plans = Record<LevelId, Sheet>

const BASE = '/story/drawings/'

export async function loadPlans(onSheet?: (n: number) => void): Promise<Plans> {
  let n = 0
  const ids = Object.keys(SHEET_OF) as LevelId[]
  const sheets = await Promise.all(
    ids.map(async (id) => {
      const svg = await (await fetch(`${BASE}${SHEET_OF[id]}.svg`)).text()
      onSheet?.(++n)
      return parse(id, svg)
    }),
  )
  return Object.fromEntries(sheets.map((s) => [s.level, s])) as Plans
}

/**
 * Rasterise a sheet as a luminance mask: black paper, white linework, door gaps erased.
 * The shaders tint it (graphite on vellum in the hero, pencil on concrete afterwards).
 */
export async function sheetMask(svg: string, width: number, aniso: number): Promise<THREE.CanvasTexture> {
  const vars =
    'svg{--paper:#000;--ink:#fff;--ink-faint:rgba(255,255,255,.5);--room-fill:transparent;--equip-fill:transparent}.paper{fill:#000}.door-gap{fill:#000}'
  const text = svg.replace(/(<svg[^>]*>)/, `$1<style>${vars}</style>`)
  const src = URL.createObjectURL(new Blob([text], { type: 'image/svg+xml' }))
  const img = new Image()
  img.src = src
  await img.decode()
  const H = Math.round((width * 1100) / 1600)
  const c = document.createElement('canvas')
  c.width = width
  c.height = H
  const ctx = c.getContext('2d')!
  ctx.fillStyle = '#000'
  ctx.fillRect(0, 0, width, H)
  ctx.drawImage(img, 0, 0, width, H)
  URL.revokeObjectURL(src)
  const tex = new THREE.CanvasTexture(c)
  tex.colorSpace = THREE.NoColorSpace
  tex.anisotropy = aniso
  tex.minFilter = THREE.LinearMipmapLinearFilter
  tex.generateMipmaps = true
  return tex
}
