// Token values for code that cannot read CSS directly (sigma/WebGL, canvas, GSAP).
// Colours resolve from the live CSS variables, so they follow the current theme.

export const EASE = 'cubic-bezier(0.22, 1, 0.36, 1)'
/** Same curve as a cubic-bezier tuple, for motion/framer-motion. */
export const EASE_TUPLE: [number, number, number, number] = [0.22, 1, 0.36, 1]
/** Durations in seconds (GSAP / motion). */
export const DUR = { fast: 0.14, menu: 0.2, panel: 0.36, scene: 0.64 } as const
export const STAGGER = 0.05

export const prefersReducedMotion = () =>
  typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

/** Motion duration respecting reduced motion. */
export const dur = (s: number) => (prefersReducedMotion() ? 0 : s)

export type ColorRole =
  | 'bg-deep'
  | 'bg'
  | 'surface'
  | 'raised'
  | 'ink'
  | 'ink-2'
  | 'ink-3'
  | 'planned'
  | 'observed'
  | 'decision'
  | 'conflict'
  | 'positive'

const ROLES: ColorRole[] = ['bg-deep', 'bg', 'surface', 'raised', 'ink', 'ink-2', 'ink-3', 'planned', 'observed', 'decision', 'conflict', 'positive']

const toHex = (triplet: string) =>
  '#' +
  triplet
    .trim()
    .split(/\s+/)
    .slice(0, 3)
    .map((n) => Number(n).toString(16).padStart(2, '0'))
    .join('')

export type Colors = Record<ColorRole, string> & { line: string; draft: string; isDark: boolean }

/** Resolved hex colours for the current theme. Call again after a theme change. */
export function readColors(el: Element = document.documentElement): Colors {
  const cs = getComputedStyle(el)
  const out = {} as Colors
  for (const r of ROLES) out[r] = toHex(cs.getPropertyValue(`--c-${r}`) || '0 0 0')
  const ink = cs.getPropertyValue('--c-ink').trim().split(/\s+/).map(Number)
  const la = Number(cs.getPropertyValue('--line-a')) || 0.1
  const da = Number(cs.getPropertyValue('--draft-a')) || 0.3
  out.line = `rgba(${ink.join(',')},${la})`
  out.draft = `rgba(${ink.join(',')},${da})`
  out.isDark = cs.colorScheme.includes('dark')
  return out
}

/** Mix a hex colour toward another (0..1). Used to fade nodes into the sheet. */
export function mix(a: string, b: string, t: number) {
  const pa = [1, 3, 5].map((i) => parseInt(a.slice(i, i + 2), 16))
  const pb = [1, 3, 5].map((i) => parseInt(b.slice(i, i + 2), 16))
  return '#' + pa.map((v, i) => Math.round(v + (pb[i] - v) * t).toString(16).padStart(2, '0')).join('')
}
