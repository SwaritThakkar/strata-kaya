// Shows the cited source itself: the photo with its boxes, the waveform with the cited
// seconds, the video at the frame, the CSV row, or the drawing element.
import { Pause, Play } from '@phosphor-icons/react'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { evidenceFileUrl } from '../api/client'
import { cx, IconButton } from '../design/primitives'
import { readColors } from '../design/tokens'
import type { Evidence } from '../types'
import { drawingVars, loadDrawing } from './drawing'

const isWhole = (b?: number[] | null) => !!b && b[0] <= 0.001 && b[1] <= 0.001 && b[2] >= 0.999 && b[3] >= 0.999

export default function EvidenceView({ pid, evidence, excerpts = true }: { pid: string; evidence: Evidence[]; excerpts?: boolean }) {
  const first = evidence[0]
  const kind = first.source_kind
  return (
    <div>
      {kind === 'image' && <ImageEvidence pid={pid} evidence={evidence} excerpts={excerpts} />}
      {kind === 'audio' && <AudioEvidence pid={pid} evidence={evidence} />}
      {kind === 'video' && <VideoEvidence pid={pid} evidence={evidence} />}
      {kind === 'csv' && <CsvEvidence evidence={evidence} />}
      {kind === 'svg' && <DrawingEvidence pid={pid} evidence={evidence} />}
      {!['image', 'audio', 'video', 'csv', 'svg'].includes(kind) && <Excerpts evidence={evidence} />}
      <div className={cx('mt-2 items-center gap-2 text-xs text-ink-3', excerpts ? 'flex' : 'hidden')}>
        <span className="truncate font-mono" title={first.source}>
          {first.source}
        </span>
        {first.extracted_by && <span className="ml-auto shrink-0">Read by {first.extracted_by.replace(/^cache:/, '')}</span>}
      </div>
    </div>
  )
}

function Frame({ children, className }: { children: React.ReactNode; className?: string }) {
  return <div className={cx('relative overflow-hidden rounded-card border border-line bg-bg-deep', className)}>{children}</div>
}

function Boxes({ evidence, active, onPick }: { evidence: Evidence[]; active: string | null; onPick: (id: string) => void }) {
  const boxes = evidence.filter((e) => e.locator.bbox && !isWhole(e.locator.bbox))
  return (
    <svg className="absolute inset-0 h-full w-full" viewBox="0 0 1 1" preserveAspectRatio="none" aria-hidden>
      {boxes.map((e) => {
        const [x0, y0, x1, y1] = e.locator.bbox as number[]
        const on = e.id === active
        return (
          <rect
            key={e.id}
            x={x0}
            y={y0}
            width={Math.max(0.004, x1 - x0)}
            height={Math.max(0.004, y1 - y0)}
            fill={on ? 'rgb(var(--c-conflict) / 0.12)' : 'none'}
            stroke={on ? 'var(--conflict)' : 'rgb(255 255 255 / 0.85)'}
            strokeWidth={on ? 2 : 1.25}
            vectorEffect="non-scaling-stroke"
            style={{ pointerEvents: 'all', cursor: 'pointer' }}
            onMouseEnter={() => onPick(e.id)}
          />
        )
      })}
    </svg>
  )
}

function Excerpts({ evidence, active, onPick }: { evidence: Evidence[]; active?: string | null; onPick?: (id: string) => void }) {
  const rows = evidence.filter((e) => e.excerpt && !/^(nameplate|photo|slip|whiteboard) capture /.test(e.excerpt))
  if (!rows.length) return null
  return (
    <ul className="mt-2 flex flex-col">
      {rows.map((e) => (
        <li key={e.id}>
          <button
            onMouseEnter={() => onPick?.(e.id)}
            onFocus={() => onPick?.(e.id)}
            className={cx(
              'w-full rounded-tag px-2 py-1 text-left font-mono text-xs transition-colors duration-1 ease-out',
              e.id === active ? 'bg-raised text-ink' : 'text-ink-2 hover:text-ink',
            )}
          >
            {e.excerpt}
          </button>
        </li>
      ))}
    </ul>
  )
}

function ImageEvidence({ pid, evidence, excerpts }: { pid: string; evidence: Evidence[]; excerpts: boolean }) {
  const pick = evidence.find((e) => e.locator.bbox && !isWhole(e.locator.bbox) && /tag|model/i.test(e.excerpt ?? '')) ?? evidence.find((e) => e.locator.bbox && !isWhole(e.locator.bbox))
  const [active, setActive] = useState<string | null>(pick?.id ?? null)
  const [failed, setFailed] = useState(false)
  return (
    <>
      <Frame>
        {failed ? (
          <div className="flex h-40 items-center justify-center text-sm text-ink-3">The photo is not available offline</div>
        ) : (
          <div className="relative">
            <img src={evidenceFileUrl(pid, evidence[0])} alt={`Site capture ${evidence[0].source.split('/').pop()}`} className="block w-full" onError={() => setFailed(true)} />
            <Boxes evidence={evidence} active={active} onPick={setActive} />
          </div>
        )}
      </Frame>
      {excerpts && <Excerpts evidence={evidence} active={active} onPick={setActive} />}
    </>
  )
}

const mmss = (s: number) => `${Math.floor(s / 60)}:${(s % 60).toFixed(1).padStart(4, '0')}`

function AudioEvidence({ pid, evidence }: { pid: string; evidence: Evidence[] }) {
  const host = useRef<HTMLDivElement>(null)
  const ws = useRef<import('wavesurfer.js').default | null>(null)
  const [playing, setPlaying] = useState(false)
  const [ready, setReady] = useState(false)
  const cited = evidence.find((e) => e.locator.t_start !== null && e.locator.t_start !== undefined) ?? evidence[0]
  const t0 = cited.locator.t_start ?? 0
  const t1 = cited.locator.t_end ?? t0 + 2

  useEffect(() => {
    let dead = false
    let destroy = () => {}
    void (async () => {
      const [{ default: WaveSurfer }, { default: Regions }] = await Promise.all([import('wavesurfer.js'), import('wavesurfer.js/dist/plugins/regions.esm.js')])
      if (dead || !host.current) return
      const c = readColors()
      const regions = Regions.create()
      const w = WaveSurfer.create({
        container: host.current,
        url: evidenceFileUrl(pid, cited),
        height: 64,
        waveColor: c['ink-3'],
        progressColor: c.ink,
        cursorColor: c.ink,
        cursorWidth: 1,
        barWidth: 2,
        barGap: 2,
        barRadius: 1,
        normalize: true,
        plugins: [regions],
      })
      ws.current = w
      w.on('ready', () => {
        setReady(true)
        regions.addRegion({ start: t0, end: t1, color: 'rgb(229 176 78 / 0.22)', drag: false, resize: false })
        w.setTime(t0)
      })
      w.on('play', () => setPlaying(true))
      w.on('pause', () => setPlaying(false))
      w.on('timeupdate', (t) => {
        if (t >= t1 && w.isPlaying()) w.pause()
      })
      destroy = () => w.destroy()
    })()
    return () => {
      dead = true
      destroy()
    }
  }, [pid, cited, t0, t1])

  return (
    <>
      <Frame className="flex items-center gap-3 px-3 py-3">
        <IconButton
          label={playing ? 'Pause' : 'Play the cited seconds'}
          disabled={!ready}
          onClick={() => {
            const w = ws.current
            if (!w) return
            if (w.isPlaying()) w.pause()
            else {
              w.setTime(t0)
              void w.play()
            }
          }}
        >
          {playing ? <Pause size={16} weight="fill" /> : <Play size={16} weight="fill" />}
        </IconButton>
        <div ref={host} className="min-w-0 flex-1" />
      </Frame>
      <div className="mt-2 flex items-baseline gap-3">
        <span className="shrink-0 font-mono text-xs tnum text-ink-3">
          {mmss(t0)} to {mmss(t1)}
        </span>
        {cited.excerpt && <q className="text-sm text-ink">{cited.excerpt}</q>}
      </div>
    </>
  )
}

function VideoEvidence({ pid, evidence }: { pid: string; evidence: Evidence[] }) {
  const ref = useRef<HTMLVideoElement>(null)
  const cited = evidence.find((e) => e.locator.frame_ts !== null && e.locator.frame_ts !== undefined) ?? evidence.find((e) => e.locator.t_start !== null && e.locator.t_start !== undefined) ?? evidence[0]
  const ts = cited.locator.frame_ts ?? cited.locator.t_start ?? 0
  const [active, setActive] = useState<string | null>(cited.id)
  return (
    <>
      <Frame>
        <div className="relative">
          <video
            ref={ref}
            src={evidenceFileUrl(pid, cited)}
            controls
            muted
            playsInline
            preload="metadata"
            className="block w-full"
            onLoadedMetadata={() => {
              if (ref.current) ref.current.currentTime = ts
            }}
          />
          <Boxes evidence={evidence.filter((e) => (e.locator.frame_ts ?? -1) === ts)} active={active} onPick={setActive} />
        </div>
      </Frame>
      <div className="mt-2 flex items-center gap-3 font-mono text-xs tnum text-ink-3">
        Frame at {mmss(ts)}
        {cited.source.startsWith('captures/flights/') && (
          <Link to={`/app/fly?src=${encodeURIComponent(cited.source)}&t=${Math.floor(ts)}`} className="font-sans text-sm text-ink underline decoration-line-strong underline-offset-2">
            Open the flight at {mmss(ts)}
          </Link>
        )}
      </div>
      <Excerpts evidence={evidence} active={active} onPick={setActive} />
    </>
  )
}

function CsvEvidence({ evidence }: { evidence: Evidence[] }) {
  return (
    <div className="flex flex-col gap-3">
      {evidence.map((e) => {
        const pairs = (e.excerpt ?? '').split(/, (?=[a-z_]+=)/i).map((p) => {
          const i = p.indexOf('=')
          return i > 0 ? [p.slice(0, i), p.slice(i + 1)] : ['', p]
        })
        return (
          <Frame key={e.id} className="px-3 py-2">
            <div className="flex justify-between pb-1 text-xs text-ink-3">
              <span className="font-mono">{e.source.split('/').pop()}</span>
              {e.locator.row && <span className="font-mono tnum">Row {e.locator.row}</span>}
            </div>
            <table className="w-full table-fixed text-xs">
              <tbody>
                {pairs.map(([k, v], i) => (
                  <tr key={i} className="border-t border-line align-top">
                    <td className="w-32 py-1 pr-2 font-mono text-ink-3">{k}</td>
                    <td className="break-words py-1 font-mono text-ink">{v}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Frame>
        )
      })}
    </div>
  )
}

function DrawingEvidence({ pid, evidence }: { pid: string; evidence: Evidence[] }) {
  const host = useRef<HTMLDivElement>(null)
  const e = evidence[0]
  const sheet = e.source.split('/').pop()!.replace(/\.svg$/, '')
  const elId = e.locator.svg_element_id
  useEffect(() => {
    let dead = false
    void loadDrawing(pid, sheet).then((txt) => {
      if (dead || !host.current) return
      host.current.innerHTML = txt
      const svg = host.current.querySelector('svg')
      if (!svg) return
      svg.removeAttribute('width')
      svg.removeAttribute('height')
      svg.setAttribute('class', 'block h-full w-full')
      svg.querySelectorAll('#titleblock, #scale, .frame, .paper, title').forEach((n) => n.remove())
      const target = elId ? svg.querySelector<SVGGraphicsElement>(`#${CSS.escape(elId)}`) : null
      if (target) {
        const b = target.getBBox()
        const pad = Math.max(140, b.width)
        svg.setAttribute('viewBox', `${b.x - pad} ${b.y - pad * 0.6} ${b.width + pad * 2} ${b.height + pad * 1.2}`)
        target.querySelectorAll('rect, polygon, path, line, circle').forEach((n) => {
          ;(n as SVGElement).style.stroke = 'var(--planned)'
          ;(n as SVGElement).style.strokeWidth = '3'
        })
      }
    })
    return () => {
      dead = true
    }
  }, [pid, sheet, elId])
  const vars = drawingVars(readColors())
  return (
    <>
      <Frame className="h-48">
        <div ref={host} className="h-full w-full" style={vars as React.CSSProperties} aria-label={`Drawing ${sheet}`} role="img" />
      </Frame>
      {e.excerpt && <div className="mt-2 font-mono text-xs text-ink-2">{e.excerpt}</div>}
    </>
  )
}
