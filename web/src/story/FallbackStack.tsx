import type { Level } from './data'
import { drawing } from './data'

// Used when WebGL is unavailable or reduced motion is on: the same drawing sheets,
// stacked in CSS 3D. No animation.

const ORDER = ['SITE', 'L1', 'L2', 'L3', 'L4']

export function FallbackStack({ levels, still }: { levels: Level[]; still?: boolean }) {
  const sheets = ORDER.map((id) => levels.find((l) => l.id === id)).filter((l): l is Level => !!l)
  return (
    <div className={still ? 'st-fallback st-fallback-still' : 'st-fallback'} aria-hidden>
      <div className="st-fallback-stack">
        {sheets.map((l, i) => (
          <div key={l.id} className="st-fallback-sheet" style={{ transform: `translateZ(${i * 56}px)` }}>
            <img src={drawing(l.drawing)} alt="" loading="lazy" />
          </div>
        ))}
      </div>
    </div>
  )
}
