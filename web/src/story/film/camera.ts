import * as THREE from 'three'

// The camera path: named keys on the master progress. Positions and targets run through
// centripetal Catmull-Rom curves; `hold` keys ease to a stop so the copy can be read.

export type Key = { p: number; pos: [number, number, number]; tgt: [number, number, number]; fov: number; shift?: number; roll?: number; hold?: boolean }

const orbit = (tgt: [number, number, number], dir: [number, number, number], dist: number): [number, number, number] => {
  const v = new THREE.Vector3(...dir).normalize().multiplyScalar(dist)
  return [tgt[0] + v.x, tgt[1] + v.y, tgt[2] + v.z]
}


export function buildKeys(): Key[] {
  const B: [number, number, number] = [0, 10, 0]
  const M: [number, number, number] = [9.6, 25, -8.5]
  return [
    // hero: the sheet lies on the desk below the headline, seen at a low angle
    { p: 0, pos: [8.2, 128, 196], tgt: [8.2, 21, -8], fov: 18, hold: true },
    { p: 0.05, pos: [8.2, 118, 182], tgt: [8.2, 18, -7], fov: 18, hold: true },
    { p: 0.095, pos: orbit([1, 3, 1], [0.55, 0.92, 1.2], 150), tgt: [1, 3, 1], fov: 23, shift: 0.06 },
    { p: 0.13, pos: orbit([0, 2, 0], [0.95, 1.0, 1.25], 128), tgt: [0, 2, 0], fov: 26, shift: 0.12, hold: true },
    { p: 0.2, pos: orbit([0, 7, 0], [1.05, 0.78, 1.2], 150), tgt: [0, 7, 0], fov: 28, shift: 0.13 },
    { p: 0.255, pos: orbit(B, [1.15, 0.62, 1.0], 136), tgt: B, fov: 30, shift: 0.13, hold: true },
    { p: 0.28, pos: orbit(B, [1.15, 0.58, 0.95], 138), tgt: B, fov: 30, shift: 0.13, hold: true },
    { p: 0.325, pos: orbit([0, 21, 0], [1.2, 0.5, 0.92], 170), tgt: [0, 21, 0], fov: 30, shift: 0.13, hold: true },
    { p: 0.37, pos: orbit([0, 21, 0], [1.0, 0.52, 1.12], 168), tgt: [0, 21, 0], fov: 30, shift: 0.13, hold: true },
    { p: 0.425, pos: orbit([0, 40, 0], [0.92, 0.42, 1.2], 222), tgt: [0, 40, 0], fov: 30, shift: 0.13, hold: true },
    { p: 0.49, pos: orbit([0, 40, 0], [0.78, 0.48, 1.28], 216), tgt: [0, 40, 0], fov: 30, shift: 0.13, hold: true },
    { p: 0.545, pos: orbit(M, [0.95, 0.8, 0.72], 66), tgt: M, fov: 32, shift: 0.13, hold: true },
    { p: 0.62, pos: orbit(M, [0.78, 0.82, 0.95], 62), tgt: M, fov: 32, shift: 0.13 },
    { p: 0.69, pos: orbit([9.6, 24, -8.5], [0.6, 0.78, 1.05], 70), tgt: [9.6, 24, -8.5], fov: 32, shift: 0.13, hold: true },
    // the site walk, from above the yards down to eye height and in through the dock door
    { p: 0.715, pos: [-50, 62, 34], tgt: [-72, 0, -24], fov: 36, shift: 0 },
    { p: 0.738, pos: [-104, 1.7, -19], tgt: [-86, 2.4, -33], fov: 40 },
    { p: 0.765, pos: [-86, 1.7, -22], tgt: [-66, 2.6, -36], fov: 40 },
    { p: 0.79, pos: [-62, 1.7, -25.5], tgt: [-40, 2.2, -39], fov: 40 },
    { p: 0.815, pos: [-30, 1.7, -27], tgt: [-8, 4.5, -21], fov: 40 },
    { p: 0.84, pos: [12, 1.7, -30], tgt: [22.9, 2.4, -18], fov: 40 },
    { p: 0.856, pos: [22.9, 1.7, -22.5], tgt: [22.6, 2.2, -10], fov: 42 },
    { p: 0.872, pos: [21, 8, -12], tgt: [3, 1, -3], fov: 42 },
    { p: 0.895, pos: [15, 15, -5], tgt: [-6, 1, -6], fov: 40 },
    { p: 0.92, pos: [0, 34, 14], tgt: [-17, 0, -8], fov: 36, hold: true },
    { p: 0.965, pos: orbit([0, 24, 0], [1.22, 0.5, 0.9], 175), tgt: [0, 24, 0], fov: 30, shift: 0 },
    { p: 1, pos: orbit([0, 26, 0], [1.3, 0.45, 0.8], 182), tgt: [0, 26, 0], fov: 30, shift: 0, hold: true },
  ]
}

export class CameraPath {
  keys: Key[]
  pos: THREE.CatmullRomCurve3
  tgt: THREE.CatmullRomCurve3
  constructor(keys: Key[]) {
    this.keys = keys
    this.pos = new THREE.CatmullRomCurve3(
      keys.map((k) => new THREE.Vector3(...k.pos)),
      false,
      'centripetal',
    )
    this.tgt = new THREE.CatmullRomCurve3(
      keys.map((k) => new THREE.Vector3(...k.tgt)),
      false,
      'centripetal',
    )
  }
  /** fills pos/tgt and returns fov/shift/roll for progress p */
  sample(p: number, pos: THREE.Vector3, tgt: THREE.Vector3) {
    const K = this.keys
    let i = 0
    while (i < K.length - 2 && p >= K[i + 1].p) i++
    const a = K[i]
    const b = K[i + 1]
    const t = Math.min(1, Math.max(0, (p - a.p) / (b.p - a.p)))
    // cubic Hermite in time: zero slope at hold keys, linear through moving keys
    const m0 = a.hold ? 0 : 1
    const m1 = b.hold ? 0 : 1
    const t2 = t * t
    const t3 = t2 * t
    const f = (t3 - 2 * t2 + t) * m0 + (-2 * t3 + 3 * t2) + (t3 - t2) * m1
    // curve parameter by key index (getPoint, not getPointAt: keys sit at i/(n-1))
    const u = (i + f) / (K.length - 1)
    this.pos.getPoint(u, pos)
    this.tgt.getPoint(u, tgt)
    const s = (-2 * t3 + 3 * t2)
    return {
      fov: a.fov + (b.fov - a.fov) * s,
      shift: (a.shift ?? 0) + ((b.shift ?? 0) - (a.shift ?? 0)) * s,
      roll: (a.roll ?? 0) + ((b.roll ?? 0) - (a.roll ?? 0)) * s,
    }
  }
}
