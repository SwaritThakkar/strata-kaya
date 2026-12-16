// Maps the 1600 x 1100 drawing sheet onto the screen as a CSS matrix3d, so an HTML/SVG
// layer can lie exactly on the WebGL paper. No three.js here: the hero paints this before
// the film chunk has loaded, and the film reuses it every frame with its own projection.

// same constants as sheets.ts (which imports three, so it cannot be pulled in here)
const CX = 665
const CY = 450
const S = 1 / 16.4

export type Pt = [number, number]

/** world x, z of the sheet corners, in the order (0,0) (1600,0) (1600,1100) (0,1100) */
export const SHEET_CORNERS: [number, number][] = [
  [(0 - CX) * S, (0 - CY) * S],
  [(1600 - CX) * S, (0 - CY) * S],
  [(1600 - CX) * S, (1100 - CY) * S],
  [(0 - CX) * S, (1100 - CY) * S],
]
/** the paper sits a hair above the desk */
export const SHEET_Y = 0.012

/** Heckbert's square-to-quad, scaled to a 1600 x 1100 element. Returns a CSS transform. */
export function quadMatrix(q: [Pt, Pt, Pt, Pt]): string {
  const [[x0, y0], [x1, y1], [x2, y2], [x3, y3]] = q
  const dx1 = x1 - x2
  const dx2 = x3 - x2
  const dx3 = x0 - x1 + x2 - x3
  const dy1 = y1 - y2
  const dy2 = y3 - y2
  const dy3 = y0 - y1 + y2 - y3
  let g = 0
  let h = 0
  const den = dx1 * dy2 - dx2 * dy1
  if (Math.abs(dx3) > 1e-9 || Math.abs(dy3) > 1e-9) {
    g = (dx3 * dy2 - dx2 * dy3) / den
    h = (dx1 * dy3 - dx3 * dy1) / den
  }
  const a = x1 - x0 + g * x1
  const b = x3 - x0 + h * x3
  const d = y1 - y0 + g * y1
  const e = y3 - y0 + h * y3
  const W = 1600
  const H = 1100
  const m = [a / W, d / W, 0, g / W, b / H, e / H, 0, h / H, 0, 0, 1, 0, x0, y0, 0, 1]
  return `matrix3d(${m.map((v) => +v.toPrecision(9)).join(',')})`
}

type V3 = [number, number, number]
const sub = (a: V3, b: V3): V3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
const dot = (a: V3, b: V3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
const cross = (a: V3, b: V3): V3 => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
const norm = (a: V3): V3 => {
  const l = Math.hypot(...a) || 1
  return [a[0] / l, a[1] / l, a[2] / l]
}

/** a close crop of data halls 101/102 and the redline, sitting in the lower part of the screen */
const CROP_AT: V3 = [-18.3, 0, 0]
const CROP_W = 30
/** a steeper look down than the whole-sheet framing, so the halls fill the height */
const CROP_DIR: V3 = norm([0, 0.78, 0.62])

/**
 * Portrait-phone hero camera. `crop` 0 is the original whole-sheet framing (what the first
 * scroll beat starts from); 1 is the close crop the hero opens on. Film.tsx uses this too,
 * so the HTML sheet and the canvas always agree.
 */
export function portraitCam(aspect: number, crop: number): { pos: V3; tgt: V3 } {
  const t = Math.tan((9 * Math.PI) / 180)
  const v = norm([0, 0.53, 0.85])
  const d = 104 / (2 * t * aspect)
  const A = { pos: [8.2 + v[0] * d, v[1] * d, 6.1 + v[2] * d] as V3, tgt: [8.2, 30, -2] as V3 }
  const d2 = CROP_W / (2 * t * aspect)
  const u = CROP_DIR
  const up = norm([0, u[2], -u[1]])
  const h = 0.48 * d2 * t
  const B = {
    pos: [CROP_AT[0] + u[0] * d2, CROP_AT[1] + u[1] * d2, CROP_AT[2] + u[2] * d2] as V3,
    tgt: [CROP_AT[0] + up[0] * h, CROP_AT[1] + up[1] * h, CROP_AT[2] + up[2] * h] as V3,
  }
  const mix = (a: V3, b: V3): V3 => [a[0] + (b[0] - a[0]) * crop, a[1] + (b[1] - a[1]) * crop, a[2] + (b[2] - a[2]) * crop]
  return { pos: mix(A.pos, B.pos), tgt: mix(A.tgt, B.tgt) }
}

/**
 * The film's opening camera (camera.ts key 0 plus the portrait-phone framing and the
 * pointer parallax in Film.tsx), projected without three.js.
 */
export function heroQuad(w: number, h: number, mobile: boolean, px: number, py: number): [Pt, Pt, Pt, Pt] {
  const aspect = w / h
  const fov = 18
  let pos: V3 = [8.2, 128, 196]
  let tgt: V3 = [8.2, 21, -8]
  if (mobile && aspect < 1) {
    const c = portraitCam(aspect, 1)
    pos = c.pos
    tgt = c.tgt
  }
  pos = [pos[0] + px * 9, pos[1], pos[2] - py * 7]
  const zc = norm(sub(pos, tgt))
  const xc = norm(cross([0, 1, 0], zc))
  const yc = cross(zc, xc)
  const t = Math.tan(((fov / 2) * Math.PI) / 180)
  return SHEET_CORNERS.map(([x, z]) => {
    const r = sub([x, SHEET_Y, z], pos)
    const cz = -dot(r, zc)
    const nx = dot(r, xc) / cz / (t * aspect)
    const ny = dot(r, yc) / cz / t
    return [((nx + 1) / 2) * w, ((1 - ny) / 2) * h] as Pt
  }) as [Pt, Pt, Pt, Pt]
}
