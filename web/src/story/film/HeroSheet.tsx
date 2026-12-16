import { memo, useEffect, useRef } from 'react'

// The hero sheet as HTML: A-101 laid on the screen exactly where the WebGL paper will be.
// It paints before three.js has loaded and inks itself in while the film loads; once the
// film is lit, the paper hands over to the canvas and only the redline stays, in pencil,
// circling the unit that the site photo found in the other hall.

const SHEET = '/story/drawings/A-101.svg'
const RED = '#c8402c'
/** matches the longest stagger + stroke duration in film.css */
const INK_MS = 2000

/** scope the sheet's own <style> to this layer so `.room`, `.door` etc. never leak */
function scope(svg: string) {
  return svg.replace(/<style>([\s\S]*?)<\/style>/, (_, css: string) => {
    const out = css.replace(/(^|})\s*([^{}]+)\{/g, (_m, close: string, sel: string) => `${close}\n${sel.split(',').map((s) => `.fm-sheet-ink ${s.trim()}`).join(',')}{`)
    return `<style>${out}</style>`
  })
}

/** a hand-drawn loop around CRAH-101-03 and its tag, overshooting where the pencil lifts */
function loop() {
  const cx = 232
  const cy = 386
  const rx = 96
  const ry = 54
  const rot = -0.07
  const pts: string[] = []
  const n = 64
  const a0 = 3.55
  const sweep = Math.PI * 2 * 1.08
  for (let i = 0; i <= n; i++) {
    const t = i / n
    const a = a0 + sweep * t
    const wob = 1 + 0.035 * Math.sin(a * 3 + 0.8) + 0.018 * Math.sin(a * 7 + 2.1) + 0.07 * t
    const x = Math.cos(a) * rx * wob
    const y = Math.sin(a) * ry * wob
    pts.push(`${(cx + x * Math.cos(rot) - y * Math.sin(rot)).toFixed(1)},${(cy + x * Math.sin(rot) + y * Math.cos(rot)).toFixed(1)}`)
  }
  return `M${pts.join(' L')}`
}
const LOOP = loop()
const ARROW = 'M262,446 C266,500 290,540 334,556'
const HEAD = 'M316,558 L335,557 L325,540'

type Props = { note: string; sub: string; onInked: () => void; capture: boolean }

export const HeroSheet = memo(
  function HeroSheet({ note, sub, onInked, capture }: Props) {
    const ink = useRef<HTMLDivElement>(null)
    const done = useRef(onInked)
    done.current = onInked

    useEffect(() => {
      let live = true
      fetch(SHEET)
        .then((r) => (r.ok ? r.text() : Promise.reject(new Error(String(r.status)))))
        .then((svg) => {
          const el = ink.current
          if (!live || !el) return
          el.innerHTML = scope(svg)
          const s = el.querySelector('svg')
          s?.removeAttribute('width')
          s?.removeAttribute('height')
          s?.querySelector('title')?.remove()
          // every stroke gets a unit length so CSS can draw it in, roughly in drawing order
          const strokes = Array.from(el.querySelectorAll<SVGGeometryElement>('polygon, rect:not(.paper):not(.door-gap), path, polyline, line, circle'))
          strokes.forEach((p, i) => {
            if (p.classList.contains('grid')) return
            p.setAttribute('pathLength', '1')
            p.style.setProperty('--i', (i / strokes.length).toFixed(3))
          })
          el.querySelectorAll<SVGElement>('text').forEach((t, i, all) => t.style.setProperty('--i', (i / all.length).toFixed(3)))
          el.classList.add('inking')
          // the film takes over once the drawing has finished inking in
          window.setTimeout(() => live && done.current(), capture ? 0 : INK_MS)
        })
        .catch(() => live && done.current())
      return () => {
        live = false
      }
    }, [capture])

    return (
      <>
        <div className="fm-sheet-paper">
          <div className="fm-sheet-ink" ref={ink} />
        </div>
        <svg className="fm-redline" viewBox="0 0 1600 1100" aria-hidden>
          <path className="fm-rl-loop" d={LOOP} pathLength={1} stroke={RED} />
          <path className="fm-rl-arrow" d={ARROW} pathLength={1} stroke={RED} />
          <path className="fm-rl-head" d={HEAD} pathLength={1} stroke={RED} />
          <text className="fm-rl-note" x={344} y={566} fill={RED}>
            {note}
          </text>
          <text className="fm-rl-sub" x={345} y={590} fill={RED}>
            {sub}
          </text>
        </svg>
      </>
    )
  },
  (a, b) => a.note === b.note && a.sub === b.sub && a.capture === b.capture,
)
