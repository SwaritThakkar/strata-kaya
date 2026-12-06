import * as THREE from 'three'
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js'
import { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js'
import type { EqItem } from './sheets'

// Parametric equipment, one builder per type, sized from the footprint on the drawing.
// Two geometries per unit: painted body (light) and details (graphite: skids, grilles,
// waterboxes, fins). Local frame: long axis on x, base at y = 0.

type Parts = { body: THREE.BufferGeometry[]; dark: THREE.BufferGeometry[] }
export type Built = { body: THREE.BufferGeometry; dark: THREE.BufferGeometry; edges: THREE.BufferGeometry; h: number }

function norm(g: THREE.BufferGeometry) {
  const n = g.index ? g.toNonIndexed() : g
  if (n.getAttribute('uv')) n.deleteAttribute('uv')
  return n
}

function box(w: number, h: number, d: number, x: number, y: number, z: number, r = 0) {
  const g = r > 0 ? new RoundedBoxGeometry(w, h, d, 2, Math.min(r, w / 2.2, h / 2.2, d / 2.2)) : new THREE.BoxGeometry(w, h, d)
  g.translate(x, y + h / 2, z)
  return g
}

function cyl(r: number, len: number, x: number, y: number, z: number, axis: 'x' | 'y' | 'z', seg = 28) {
  const g = new THREE.CylinderGeometry(r, r, len, seg, 1)
  if (axis === 'x') g.rotateZ(Math.PI / 2)
  if (axis === 'z') g.rotateX(Math.PI / 2)
  g.translate(x, y, z)
  return g
}

function cabinets(L: number, D: number, n: number, H: number, kind: string): Parts {
  const p: Parts = { body: [], dark: [] }
  p.dark.push(box(L, 0.1, D * 0.96, 0, 0, 0))
  const sw = L / n
  for (let i = 0; i < n; i++) {
    const x = -L / 2 + sw * (i + 0.5)
    p.body.push(box(sw - 0.035, H - 0.1, D, x, 0.1, 0, 0.03))
    // handle and a vent band on the front face
    p.dark.push(box(0.05, 0.32, 0.05, x + sw * 0.32, H * 0.5, -D / 2 - 0.02))
    p.dark.push(box(sw * 0.6, 0.12, 0.02, x, H - 0.42, -D / 2 - 0.01))
    if (kind === 'mv_switchgear') p.dark.push(box(sw * 0.34, 0.26, 0.02, x, H * 0.66, -D / 2 - 0.01))
    if (kind === 'ups' && i === 0) p.dark.push(box(sw * 0.5, 0.34, 0.02, x, H * 0.7, -D / 2 - 0.01))
    if (kind === 'battery_cabinet') for (let k = 0; k < 6; k++) p.dark.push(box(sw * 0.7, 0.03, 0.02, x, 0.4 + k * 0.22, -D / 2 - 0.01))
  }
  p.dark.push(box(L * 0.98, 0.06, D * 0.7, 0, H, 0))
  return p
}

function chiller(L: number, D: number): Parts {
  const p: Parts = { body: [], dark: [] }
  p.dark.push(box(L * 0.94, 0.22, D * 0.86, 0, 0, 0))
  for (const sx of [-0.36, 0.36]) p.dark.push(box(0.35, 0.55, D * 0.8, sx * L, 0.22, 0))
  const re = D * 0.22
  const rc = D * 0.18
  const ye = 0.22 + 0.25 + re
  const yc = 0.22 + 0.22 + rc
  const sl = L * 0.8
  p.body.push(cyl(re, sl, 0, ye, -D * 0.2, 'x', 40))
  p.body.push(cyl(rc, sl, 0, yc, D * 0.23, 'x', 40))
  for (const s of [-1, 1]) {
    p.dark.push(cyl(re * 1.1, 0.42, (s * (sl + 0.42)) / 2, ye, -D * 0.2, 'x', 40))
    p.dark.push(cyl(rc * 1.12, 0.42, (s * (sl + 0.42)) / 2, yc, D * 0.23, 'x', 40))
  }
  // compressor and motor riding on the shells
  const rk = D * 0.17
  const yk = ye + re + rk * 0.7
  p.body.push(cyl(rk, L * 0.42, -L * 0.08, yk, -D * 0.04, 'x', 36))
  p.body.push(cyl(rk * 0.86, L * 0.16, L * 0.22, yk, -D * 0.04, 'x', 36))
  p.dark.push(cyl(rk * 1.04, 0.12, L * 0.13, yk, -D * 0.04, 'x', 36))
  p.dark.push(cyl(rk * 0.5, 0.9, -L * 0.3, yk + rk * 0.5, -D * 0.04, 'y', 20))
  // control panel and water nozzles at the plant end
  p.body.push(box(1.1, 1.9, 0.42, L * 0.36, 0.22, D * 0.5, 0.04))
  for (const [zz, rr] of [
    [-D * 0.3, re],
    [-D * 0.1, re],
    [D * 0.15, rc],
    [D * 0.32, rc],
  ] as const)
    p.dark.push(cyl(0.17, 3.3 - (ye - rr), -(sl / 2 + 0.25), (3.3 + (ye - rr)) / 2 + rr * 0.2, zz, 'y', 18))
  return p
}

function generator(L: number, D: number): Parts {
  const p: Parts = { body: [], dark: [] }
  p.dark.push(box(L, 0.62, D, 0, 0, 0, 0.04))
  const eh = 2.9
  p.body.push(box(L * 0.97, eh, D * 0.94, 0, 0.62, 0, 0.1))
  for (const s of [-1, 1]) {
    for (let k = 0; k < 15; k++) p.dark.push(box(0.05, 0.07, D * 0.72, (s * L * 0.97) / 2 + s * 0.02, 0.95 + k * 0.15, 0))
  }
  for (let k = 1; k < 6; k++) {
    const x = -L * 0.485 + (k * L * 0.97) / 6
    p.dark.push(box(0.035, eh - 0.25, 0.02, x, 0.74, -D * 0.47 - 0.01))
    p.dark.push(box(0.035, eh - 0.25, 0.02, x, 0.74, D * 0.47 + 0.01))
    p.dark.push(box(0.04, 0.2, 0.05, x - 0.14, 2.0, -D * 0.47 - 0.03))
  }
  for (const z of [-D * 0.18, D * 0.18]) {
    p.dark.push(cyl(0.24, 1.5, L * 0.3, 0.62 + eh + 0.75, z, 'y', 20))
    p.dark.push(cyl(0.32, 0.06, L * 0.3, 0.62 + eh + 1.52, z, 'y', 20))
  }
  return p
}

function transformer(L: number, D: number): Parts {
  const p: Parts = { body: [], dark: [] }
  const tw = L * 0.56
  const td = D * 0.46
  p.body.push(box(tw, 2.1, td, 0, 0.12, D * 0.06, 0.06))
  p.body.push(box(tw, 1.75, D * 0.3, 0, 0.12, -D * 0.33, 0.05))
  p.dark.push(box(tw * 1.02, 0.12, D * 0.92, 0, 0, -D * 0.04))
  for (const s of [-1, 1])
    for (let k = 0; k < 11; k++) p.dark.push(box(0.035, 1.6, D * 0.32, s * (tw / 2 + 0.25), 0.35, D * 0.06 - td * 0.42 + k * td * 0.084))
  for (const s of [-1, 1]) p.dark.push(box(0.3, 0.12, td * 0.9, s * (tw / 2 + 0.12), 1.7, D * 0.06))
  for (let k = 0; k < 3; k++) {
    p.dark.push(cyl(0.09, 0.5, -tw * 0.25 + k * tw * 0.25, 2.47, D * 0.1, 'y', 14))
    p.body.push(cyl(0.05, 0.25, -tw * 0.25 + k * tw * 0.25, 2.8, D * 0.1, 'y', 10))
  }
  p.dark.push(box(0.05, 0.3, 0.05, tw * 0.3, 1.0, -D * 0.48 - 0.02))
  return p
}

function crah(L: number, D: number): Parts {
  const p: Parts = { body: [], dark: [] }
  const d = Math.min(D, 1.0)
  const H = 2.05
  p.dark.push(box(L * 0.98, 0.08, d * 0.98, 0, 0, 0))
  for (let i = 0; i < 3; i++) {
    const sw = (L * 0.98) / 3
    p.body.push(box(sw - 0.03, H - 0.08, d, -L * 0.49 + sw * (i + 0.5), 0.08, 0, 0.03))
  }
  for (let k = 0; k < 13; k++) p.dark.push(box(L * 0.86, 0.04, 0.02, 0, 0.35 + k * 0.1, d / 2 + 0.01))
  p.dark.push(box(L * 0.9, 0.06, d * 0.8, 0, H, 0))
  p.dark.push(box(0.26, 0.16, 0.02, L * 0.35, H - 0.32, d / 2 + 0.01))
  return p
}

function pump(L: number, D: number): Parts {
  const p: Parts = { body: [], dark: [] }
  p.dark.push(box(L * 0.92, 0.16, D * 0.6, 0, 0, 0, 0.02))
  p.body.push(cyl(0.36, 0.95, L * 0.16, 0.6, 0, 'x', 32))
  p.dark.push(cyl(0.34, 0.16, L * 0.16 + 0.55, 0.6, 0, 'x', 32))
  for (let k = 0; k < 8; k++) p.dark.push(box(0.84, 0.03, 0.03, L * 0.16, 0.6 + 0.37 * Math.cos((k / 8) * Math.PI * 2), 0.37 * Math.sin((k / 8) * Math.PI * 2)))
  p.dark.push(box(0.34, 0.42, 0.42, -L * 0.1, 0.36, 0, 0.04))
  p.body.push(cyl(0.48, 0.36, -L * 0.33, 0.62, 0, 'z', 36))
  p.dark.push(cyl(0.15, 1.5, -L * 0.33, 1.2, 0, 'y', 18))
  p.dark.push(cyl(0.15, 0.7, -L * 0.33, 0.62, 0.45, 'z', 18))
  return p
}

function busway(poly: [number, number][], x0: number, z0: number): Parts {
  const p: Parts = { body: [], dark: [] }
  const y = 3.6
  for (let i = 0; i < poly.length - 1; i++) {
    const [ax, az] = [poly[i][0] - x0, poly[i][1] - z0]
    const [bx, bz] = [poly[i + 1][0] - x0, poly[i + 1][1] - z0]
    const len = Math.hypot(bx - ax, bz - az)
    const g = box(len + 0.3, 0.2, 0.34, 0, 0, 0, 0.02)
    g.rotateY(-Math.atan2(bz - az, bx - ax))
    g.translate((ax + bx) / 2, y, (az + bz) / 2)
    p.body.push(g)
    const n = Math.max(1, Math.floor(len / 2.6))
    for (let k = 0; k <= n; k++) {
      const t = k / n
      p.dark.push(cyl(0.02, 1.5, ax + (bx - ax) * t, y + 0.95, az + (bz - az) * t, 'y', 6))
    }
  }
  return p
}

const H: Record<string, number> = { chiller: 3.3, generator: 5.2, transformer: 2.9, mv_switchgear: 2.4, lv_switchboard: 2.3, ats: 2.2, ups: 2.0, battery_cabinet: 2.0, pdu: 1.9, crah: 2.1, pump: 1.6, busway: 3.8 }

export function buildEquipment(e: EqItem): Built {
  let parts: Parts
  const long = Math.max(e.w, e.d)
  const short = Math.min(e.w, e.d)
  switch (e.type) {
    case 'chiller':
      parts = chiller(long, short)
      break
    case 'generator':
      parts = generator(long, short)
      break
    case 'transformer':
      parts = transformer(long, short)
      break
    case 'crah':
      parts = crah(long, short)
      break
    case 'pump':
      parts = pump(long, short)
      break
    case 'busway':
      parts = busway(e.poly ?? [], e.x, e.z)
      break
    default: {
      const n = { mv_switchgear: 5, lv_switchboard: 4, ats: 2, ups: 5, battery_cabinet: 4, pdu: 2 }[e.type] ?? 2
      parts = cabinets(long, short, n, H[e.type] ?? 2.1, e.type)
    }
  }
  const rot = e.type !== 'busway' && e.d > e.w
  const merge = (list: THREE.BufferGeometry[]) => {
    const g = mergeGeometries(list.map(norm), false)!
    if (rot) g.rotateY(Math.PI / 2)
    g.computeBoundingSphere()
    return g
  }
  const body = merge(parts.body)
  const dark = merge(parts.dark)
  const edges = new THREE.EdgesGeometry(body, 38)
  return { body, dark, edges, h: H[e.type] ?? 2 }
}
