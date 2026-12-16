// One clock for the film. ScrollTrigger writes `film.p` (0..1 across the pinned film),
// the r3f scene reads it every frame. Nothing here goes through React state.

export const film = {
  p: 0,
  /** smoothed pointer in NDC (-1..1), plus a raw target */
  pointer: { x: 0.1, y: -0.5, tx: 0.1, ty: -0.5, inside: false },
  mobile: false,
  /** deterministic mode for frame capture: no damping, no idle drift */
  capture: false,
  /** seconds since start, frozen in capture mode */
  time: 0,
  /** the hero hands over from the HTML sheet to the canvas: the lamp comes on, then the redline */
  lit: false,
  /** seconds since `lit` */
  intro: 0,
}

/** Shot ranges on the master progress. Each shot holds still for part of its range so copy can be read. */
export const SHOT = {
  hero: [0, 0.055],
  turn: [0.055, 0.13],
  rise: [0.13, 0.27],
  explode: [0.27, 0.37],
  layers: [0.37, 0.5],
  moment: [0.5, 0.7],
  walk: [0.7, 0.92],
  resolve: [0.92, 1],
} as const
export type ShotKey = keyof typeof SHOT

export const clamp01 = (v: number) => (v < 0 ? 0 : v > 1 ? 1 : v)
/** v mapped from [a, b] to [0, 1], clamped */
export const span = (v: number, a: number, b: number) => clamp01((v - a) / (b - a))
export const smooth = (t: number) => t * t * (3 - 2 * t)
export const smoother = (t: number) => t * t * t * (t * (t * 6 - 15) + 10)
export const ease = (v: number, a: number, b: number) => smoother(span(v, a, b))
/** 0 → 1 → 0 window with soft edges */
export const win = (v: number, a: number, b: number, f = 0.012) => smooth(span(v, a - f, a + f)) * (1 - smooth(span(v, b - f, b + f)))
export const lerp = (a: number, b: number, t: number) => a + (b - a) * t
/** progress within a shot, 0..1 */
export const inShot = (k: ShotKey, p = film.p) => span(p, SHOT[k][0], SHOT[k][1])
