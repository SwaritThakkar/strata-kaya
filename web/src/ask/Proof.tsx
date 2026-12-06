// The proof under every answer: one tile per cited source. A photo is cropped to its box, a
// recording plays the cited seconds, a record shows its row, a drawing shows where on the sheet.
// Tapping a tile opens the full source with the console's evidence view.
import { Pause, Play, X } from '@phosphor-icons/react'
import * as Dialog from '@radix-ui/react-dialog'
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { evidenceFileUrl } from '../api/client'
import EvidenceView from '../app/Evidence'
import { drawingVars, loadDrawing } from '../app/drawing'
import { cx } from '../design/primitives'
import { readColors } from '../design/tokens'
import type { Evidence } from '../types'

type BBox = [number, number, number, number]

const isWhole = (b?: number[] | null) => !b || (b[2] - b[0]) * (b[3] - b[1]) > 0.7
const fileOf = (s: string) => s.split('/').pop() ?? s
const mmss = (t: number) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, '0')}`

export interface Group {
  key: string
  kind: Evidence['source_kind']
  items: Evidence[]
}

/** Cited evidence, grouped so several boxes on one photo make one tile. Order follows the citations. */
export function groupEvidence(citations: string[], evidence: Evidence[]): Group[] {
  const byId = new Map(evidence.map((e) => [e.id, e]))
  const ordered = [...citations.map((c) => byId.get(c)).filter((e): e is Evidence => !!e)]
  if (!ordered.length) ordered.push(...evidence)
  const groups = new Map<string, Group>()
  for (const e of ordered) {
    const key = e.source_kind === 'csv' || e.source_kind === 'svg' ? e.id : `${e.source}@${e.locator.frame_ts ?? ''}`
    const g = groups.get(key)
    if (g) g.items.push(e)
    else groups.set(key, { key, kind: e.source_kind, items: [e] })
  }
  return [...groups.values()]
}

const KIND_LABEL: Record<string, string> = { image: 'Photo', video: 'Video frame', audio: 'Recording', csv: 'Record', svg: 'Drawing', pdf: 'Document', json: 'Record', text: 'Note' }

function locatorText(g: Group) {
  const e = g.items[0]
  const l = e.locator
  if (g.kind === 'csv') return `${fileOf(e.source)} row ${l.row ?? '?'}`
  if (g.kind === 'svg') return `${fileOf(e.source).replace(/\.svg$/, '')} ${l.svg_element_id?.replace(/^(eq|rm)-/, '') ?? ''}`
  if (g.kind === 'audio') return `${fileOf(e.source)} ${l.t_start !== null && l.t_start !== undefined ? mmss(l.t_start) : ''}`
  if (g.kind === 'video') return `${fileOf(e.source)} ${mmss(l.frame_ts ?? l.t_start ?? 0)}`
  return fileOf(e.source)
}

export default function ProofStrip({ pid, groups, label, narrow }: { pid: string; groups: Group[]; label: string; narrow?: boolean }) {
  const [open, setOpen] = useState<Group | null>(null)
  if (!groups.length) return null
  return (
    <section aria-label={label}>
      <ul className={cx('ask-strip flex snap-x snap-mandatory gap-3 overflow-x-auto pb-2', !narrow && '-mx-4 px-4 sm:mx-0 sm:px-0')}>
        {groups.map((g) => (
          <li key={g.key} className={cx('shrink-0 snap-start', narrow ? 'w-[200px]' : 'w-[232px] sm:w-[248px] lg:w-[calc((100%-24px)/3)]')}>
            <Tile pid={pid} group={g} onOpen={() => setOpen(g)} />
          </li>
        ))}
      </ul>
      <Dialog.Root open={!!open} onOpenChange={(o) => !o && setOpen(null)}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-40 bg-black/40 data-[state=open]:animate-[fadeRise_160ms_cubic-bezier(0.22,1,0.36,1)]" />
          <Dialog.Content className="fixed inset-x-0 bottom-0 z-50 max-h-[88dvh] overflow-y-auto rounded-t-panel border border-line bg-surface p-4 pb-8 shadow-float outline-none sm:inset-auto sm:left-1/2 sm:top-1/2 sm:w-[720px] sm:-translate-x-1/2 sm:-translate-y-1/2 sm:rounded-panel sm:p-6">
            {open && (
              <>
                <div className="mb-4 flex items-center gap-3">
                  <Dialog.Title className="min-w-0 flex-1 truncate text-lg font-medium">
                    {KIND_LABEL[open.kind] ?? 'Source'} <span className="font-mono text-base text-ink-2">{fileOf(open.items[0].source)}</span>
                  </Dialog.Title>
                  <Dialog.Close className="inline-flex h-11 w-11 items-center justify-center rounded-control text-ink-2 hover:bg-raised hover:text-ink" aria-label="Close">
                    <X size={20} />
                  </Dialog.Close>
                </div>
                <Dialog.Description className="sr-only">The full cited source with every located excerpt</Dialog.Description>
                <EvidenceView pid={pid} evidence={open.items} />
              </>
            )}
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </section>
  )
}

function Tile({ pid, group, onOpen }: { pid: string; group: Group; onOpen: () => void }) {
  const e = group.items[0]
  const excerpt = group.items.find((x) => x.locator.bbox && !isWhole(x.locator.bbox))?.excerpt ?? e.excerpt
  return (
    <div className="overflow-hidden rounded-card border border-line bg-surface">
      {group.kind === 'audio' ? (
        <AudioFace pid={pid} e={group.items.find((x) => x.locator.t_end !== null && x.locator.t_end !== undefined) ?? e} />
      ) : (
        <button type="button" onClick={onOpen} className="block w-full text-left" aria-label={`Open ${KIND_LABEL[group.kind] ?? 'source'} ${fileOf(e.source)}`}>
          {group.kind === 'image' && <Crop pid={pid} items={group.items} />}
          {group.kind === 'video' && <Crop pid={pid} items={group.items} video />}
          {group.kind === 'csv' && <RowFace e={e} />}
          {group.kind === 'svg' && <PlanFace pid={pid} e={e} />}
          {!['image', 'video', 'csv', 'svg'].includes(group.kind) && <Face>{e.excerpt}</Face>}
        </button>
      )}
      <button type="button" onClick={onOpen} className="block w-full border-t border-line px-3 py-2 text-left hover:bg-raised">
        <span className="flex items-baseline gap-2 text-xs">
          <span className="text-ink-2">{KIND_LABEL[group.kind] ?? 'Source'}</span>
          <span className="truncate font-mono tnum text-ink-3">{locatorText(group)}</span>
        </span>
        {group.kind !== 'audio' && group.kind !== 'csv' && excerpt && <span className="mt-0.5 block truncate text-sm text-ink">{excerpt}</span>}
      </button>
    </div>
  )
}

function Face({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cx('relative aspect-[4/3] overflow-hidden bg-bg-deep', className)}>{children}</div>
}

function Crop({ pid, items, video }: { pid: string; items: Evidence[]; video?: boolean }) {
  const [size, setSize] = useState<[number, number] | null>(null)
  const [failed, setFailed] = useState(false)
  const vref = useRef<HTMLVideoElement>(null)
  const boxed = items.filter((x) => x.locator.bbox && !isWhole(x.locator.bbox))
  const focus = (boxed.find((x) => /^tag|^model|item/i.test(x.excerpt ?? '')) ?? boxed[0])?.locator.bbox as BBox | undefined
  const ts = items[0].locator.frame_ts ?? 0

  // crop window in image fractions, matching the 4:3 tile
  const win = useMemo(() => {
    if (!size || !focus) return { x: 0, y: 0, w: 1, h: 1 }
    const imgAspect = size[0] / size[1]
    const [x0, y0, x1, y1] = focus
    const cxm = (x0 + x1) / 2
    const cym = (y0 + y1) / 2
    let w = Math.min(1, Math.max((x1 - x0) * 2.2, 0.32))
    let h = (w * imgAspect) / (4 / 3)
    if (h < (y1 - y0) * 1.8) {
      h = Math.min(1, (y1 - y0) * 1.8)
      w = Math.min(1, (h * (4 / 3)) / imgAspect)
    }
    const x = Math.min(Math.max(cxm - w / 2, 0), 1 - w)
    const y = Math.min(Math.max(cym - h / 2, 0), 1 - h)
    return { x, y, w, h }
  }, [size, focus])

  const src = evidenceFileUrl(pid, items[0])
  const media = { width: `${100 / win.w}%`, height: `${100 / win.h}%`, left: `${(-win.x / win.w) * 100}%`, top: `${(-win.y / win.h) * 100}%` }

  return (
    <Face>
      {failed ? (
        <div className="flex h-full items-center justify-center px-4 text-center text-sm text-ink-3">Not available offline</div>
      ) : (
        <div className="absolute" style={size ? media : { inset: 0 }}>
          {video ? (
            <video
              ref={vref}
              src={src}
              muted
              playsInline
              preload="metadata"
              className="block h-full w-full object-cover"
              onLoadedMetadata={(ev) => {
                const v = ev.currentTarget
                setSize([v.videoWidth || 16, v.videoHeight || 9])
                v.currentTime = ts
              }}
              onError={() => setFailed(true)}
            />
          ) : (
            <img
              src={src}
              alt=""
              decoding="async"
              className="block h-full w-full object-cover"
              onLoad={(ev) => setSize([ev.currentTarget.naturalWidth, ev.currentTarget.naturalHeight])}
              onError={() => setFailed(true)}
            />
          )}
          {size && (
            <svg className="absolute inset-0 h-full w-full" viewBox="0 0 1 1" preserveAspectRatio="none" aria-hidden>
              {boxed.map((b) => {
                const [x0, y0, x1, y1] = b.locator.bbox as BBox
                const on = b.locator.bbox === focus
                return (
                  <rect
                    key={b.id}
                    x={x0}
                    y={y0}
                    width={x1 - x0}
                    height={y1 - y0}
                    fill="none"
                    stroke={on ? 'var(--conflict)' : 'rgb(255 255 255 / 0.7)'}
                    strokeWidth={on ? 2 : 1}
                    vectorEffect="non-scaling-stroke"
                  />
                )
              })}
            </svg>
          )}
        </div>
      )}
    </Face>
  )
}

function RowFace({ e }: { e: Evidence }) {
  const PRIORITY = ['tag', 'po_number', 'line', 'delivery_id', 'activity_id', 'submittal_id', 'qty', 'status', 'room_id', 'name', 'expected_date', 'rev', 'description', 'model', 'manufacturer']
  const pairs = (e.excerpt ?? '')
    .split(/, (?=[a-z_]+=)/i)
    .map((p) => {
      const i = p.indexOf('=')
      return i > 0 ? ([p.slice(0, i), p.slice(i + 1)] as const) : (['', p] as const)
    })
    .filter(([k]) => k !== 'attributes_json')
  const shown = [...pairs].sort((a, b) => (PRIORITY.indexOf(a[0]) + 99) % 99 - (PRIORITY.indexOf(b[0]) + 99) % 99).slice(0, 5)
  return (
    <Face className="bg-surface px-3 py-2">
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 text-xs">
        {shown.map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="border-t border-line py-1.5 font-mono text-ink-3 first-of-type:border-t-0">{k}</dt>
            <dd className="truncate border-t border-line py-1.5 font-mono text-ink">{v}</dd>
          </div>
        ))}
      </dl>
    </Face>
  )
}

function PlanFace({ pid, e }: { pid: string; e: Evidence }) {
  const host = useRef<HTMLDivElement>(null)
  const [failed, setFailed] = useState(false)
  const sheet = fileOf(e.source).replace(/\.svg$/, '')
  const elId = e.locator.svg_element_id
  useEffect(() => {
    let dead = false
    loadDrawing(pid, sheet)
      .then((txt) => {
        if (dead || !host.current) return
        host.current.innerHTML = txt
        const svg = host.current.querySelector('svg')
        if (!svg) return
        svg.removeAttribute('width')
        svg.removeAttribute('height')
        svg.setAttribute('class', 'block h-full w-full')
        svg.setAttribute('aria-hidden', 'true')
        svg.querySelectorAll('#titleblock, #scale, .frame, .paper, title, .tb, .tb-s, .tb-m, .tb-l, .tb-n').forEach((n) => n.remove())
        const target = elId ? svg.querySelector<SVGGraphicsElement>(`#${CSS.escape(elId)}`) : null
        if (!target) return
        const b = target.getBBox()
        const isRoom = elId?.startsWith('rm-')
        const span = Math.max(b.width, b.height) * (isRoom ? 1.3 : 1) + (isRoom ? 120 : 520)
        const w = span
        const h = (span * 3) / 4
        svg.setAttribute('viewBox', `${b.x + b.width / 2 - w / 2} ${b.y + b.height / 2 - h / 2} ${w} ${h}`)
        svg.setAttribute('preserveAspectRatio', 'xMidYMid meet')
        target.querySelectorAll<SVGElement>('rect, polygon, path, circle').forEach((n) => {
          n.style.stroke = 'var(--planned)'
          n.style.strokeWidth = isRoom ? '8' : '4'
          n.style.fill = 'none'
        })
        if (!isRoom) {
          // planned position: a hollow ring, the way the console draws planned items
          const ring = document.createElementNS('http://www.w3.org/2000/svg', 'circle')
          ring.setAttribute('cx', String(b.x + b.width / 2))
          ring.setAttribute('cy', String(b.y + b.height / 2))
          ring.setAttribute('r', String(Math.max(b.width, b.height) / 2 + 28))
          ring.setAttribute('fill', 'none')
          ring.setAttribute('stroke', 'var(--planned)')
          ring.setAttribute('stroke-width', '6')
          svg.appendChild(ring)
        }
        if (target.tagName === 'polygon' || target.tagName === 'rect') {
          target.style.stroke = 'var(--planned)'
          target.style.strokeWidth = '8'
        }
      })
      .catch(() => !dead && setFailed(true))
    return () => {
      dead = true
    }
  }, [pid, sheet, elId])
  return (
    <Face className="bg-bg">
      {failed ? (
        <div className="flex h-full items-center justify-center text-sm text-ink-3">Drawing {sheet} not available</div>
      ) : (
        <div ref={host} className="h-full w-full" style={drawingVars(readColors()) as React.CSSProperties} role="img" aria-label={`Drawing ${sheet}, ${elId ?? ''}`} />
      )}
    </Face>
  )
}

let activeAudio: HTMLAudioElement | null = null

function AudioFace({ pid, e }: { pid: string; e: Evidence }) {
  const ref = useRef<HTMLAudioElement>(null)
  const [playing, setPlaying] = useState(false)
  const [dur, setDur] = useState<number | null>(null)
  const [pos, setPos] = useState<number | null>(null)
  const t0 = e.locator.t_start ?? 0
  const t1 = e.locator.t_end ?? t0 + 3
  const end = Math.max(t1, t0 + 1.5) + 0.4

  const toggle = () => {
    const a = ref.current
    if (!a) return
    if (!a.paused) return a.pause()
    activeAudio?.pause()
    activeAudio = a
    a.currentTime = Math.max(0, t0 - 0.3)
    void a.play().catch(() => setPlaying(false))
  }
  const total = dur ?? Math.max(end * 1.2, 10)
  const pct = (t: number) => `${Math.min(100, (t / total) * 100)}%`
  return (
    <Face className="flex flex-col justify-between bg-surface p-3">
      <audio
        ref={ref}
        src={evidenceFileUrl(pid, e)}
        preload="metadata"
        onLoadedMetadata={(ev) => setDur(ev.currentTarget.duration || null)}
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onTimeUpdate={(ev) => {
          const t = ev.currentTarget.currentTime
          setPos(t)
          if (t >= end) ev.currentTarget.pause()
        }}
      />
      <q className="line-clamp-4 text-base text-ink">{e.excerpt}</q>
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={toggle}
          aria-label={playing ? 'Stop' : `Play ${mmss(t0)} to ${mmss(t1)}`}
          className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-ink text-bg transition-transform duration-1 ease-out active:scale-[0.96]"
        >
          {playing ? <Pause size={18} weight="fill" /> : <Play size={18} weight="fill" />}
        </button>
        <div className="min-w-0 flex-1">
          <div className="relative h-1 rounded-full bg-raised" aria-hidden>
            <div className="absolute inset-y-0 rounded-full bg-decision" style={{ left: pct(t0), width: `max(3px, calc(${pct(t1)} - ${pct(t0)}))` }} />
            {pos !== null && playing && <div className="absolute -top-1 h-3 w-px bg-ink" style={{ left: pct(pos) }} />}
          </div>
          <div className="mt-1.5 font-mono text-xs tnum text-ink-3">
            {mmss(t0)} to {mmss(t1)}
          </div>
        </div>
      </div>
    </Face>
  )
}
