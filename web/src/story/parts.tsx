import { useEffect, useMemo, useRef } from 'react'
import type { CapEvidence } from './data'
import { media, mmss } from './data'

// Evidence pieces drawn the way Strata cites them: a box on the pixels, a span on the seconds.

/** Photo with the extractor's boxes. `--draw` (0..1, set by scroll) draws the outlines in. */
export function BoxedPhoto({
  source,
  boxes,
  focus,
  alt,
  aspect = 4 / 3,
}: {
  source: string
  boxes: { bbox: [number, number, number, number]; label?: string; strong?: boolean }[]
  focus?: [number, number, number, number]
  alt: string
  aspect?: number
}) {
  // optional crop: size the inner frame so `focus` exactly fills the figure
  const style = useMemo(() => {
    if (!focus) return undefined
    const [x0, y0, x1, y1] = focus
    const fw = x1 - x0
    const fh = y1 - y0
    return { width: `${100 / fw}%`, height: `${100 / fh}%`, left: `${(-x0 / fw) * 100}%`, top: `${(-y0 / fh) * 100}%`, right: 'auto', bottom: 'auto' }
  }, [focus])
  return (
    <figure className="st-photo" style={{ aspectRatio: focus ? `${(focus[2] - focus[0]) * aspect} / ${focus[3] - focus[1]}` : `${aspect}` }}>
      <div className="st-photo-in" style={style}>
        <img src={media(source)} alt={alt} loading="lazy" decoding="async" draggable={false} />
        {boxes.map((b, i) => (
          <span
            key={i}
            aria-hidden
            className={b.strong ? 'st-box st-box-strong' : 'st-box'}
            style={{
              left: `${b.bbox[0] * 100}%`,
              top: `${b.bbox[1] * 100}%`,
              width: `${(b.bbox[2] - b.bbox[0]) * 100}%`,
              height: `${(b.bbox[3] - b.bbox[1]) * 100}%`,
              ['--i' as string]: i,
            }}
          />
        ))}
      </div>
    </figure>
  )
}

/** Real waveform peaks with the cited spans marked. */
export function Waveform({
  peaks,
  duration,
  spans,
  height = 72,
  label,
}: {
  peaks: number[]
  duration: number
  spans: { t0: number; t1: number; strong?: boolean }[]
  height?: number
  label: string
}) {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const c = ref.current
    if (!c) return
    const draw = () => {
      const dpr = Math.min(2, window.devicePixelRatio || 1)
      const w = c.clientWidth
      c.width = Math.round(w * dpr)
      c.height = Math.round(height * dpr)
      const ctx = c.getContext('2d')!
      ctx.scale(dpr, dpr)
      const cs = getComputedStyle(c)
      const ink = cs.getPropertyValue('--wf-ink').trim() || '#888'
      const hot = cs.getPropertyValue('--wf-hot').trim() || '#e5b04e'
      const n = peaks.length
      const bw = w / n
      const mid = height / 2
      const max = Math.max(0.05, ...peaks)
      for (let i = 0; i < n; i++) {
        const t = (i / n) * duration
        const on = spans.some((s) => t >= s.t0 && t <= s.t1 + duration / n)
        ctx.fillStyle = on ? hot : ink
        const h = Math.max(1, (peaks[i] / max) * (height * 0.46))
        ctx.fillRect(i * bw, mid - h, Math.max(1, bw - 1), h * 2)
      }
    }
    draw()
    const ro = new ResizeObserver(draw)
    ro.observe(c)
    return () => ro.disconnect()
  }, [peaks, duration, spans, height])
  return (
    <div className="st-wave">
      <canvas ref={ref} style={{ height }} role="img" aria-label={label} />
      <div className="st-wave-axis mono">
        <span>0:00</span>
        <span>{mmss(duration)}</span>
      </div>
    </div>
  )
}

/** Fields read from one capture, each tied to its box by a short leader. */
export function FieldList({ items }: { items: CapEvidence[] }) {
  return (
    <dl className="st-fields">
      {items.map((e) => {
        const [k, ...rest] = (e.excerpt ?? '').split(': ')
        const v = rest.join(': ')
        return (
          <div key={e.id} className="st-field">
            <dt>{v ? k.replace(/_/g, ' ') : 'read'}</dt>
            <dd className="mono">{v || k}</dd>
          </div>
        )
      })}
    </dl>
  )
}

export const fmtLocator = (e: { t?: [number | null, number | null]; bbox?: number[] | null; frame_ts?: number | null }) => {
  if (e.bbox) return `bbox ${e.bbox.map((v) => v.toFixed(2)).join(' ')}`
  if (e.t && e.t[0] != null) return `t ${e.t[0]}–${e.t[1]} s`
  if (e.frame_ts != null) return `frame ${e.frame_ts} s`
  return ''
}
