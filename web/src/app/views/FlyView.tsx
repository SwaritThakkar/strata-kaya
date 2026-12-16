// Site Fly: a drone flight with what Strata read from it, frame by frame. The video plays with boxes over
// each tag, coloured by how it compares with the records; the list on the right seeks. Upload a new flight or
// ask the drone operator for one (an in-app ticket; the phone number is shown as text, never dialled).
import { AirplaneInFlight as Drone, UploadSimple } from '@phosphor-icons/react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { API_URL } from '../../api/client'
import { Button, cx, Details, Mono } from '../../design/primitives'
import type { Envelope } from '../../types'
import { useConsole } from '../store'
import { useWork } from '../tickets/work'

type Verdict = 'match' | 'updates' | 'contradicts' | 'unknown'
interface FlyTag {
  key: string
  kind: 'equipment' | 'sign'
  label: string
  room_id: string | null
  verdict: Verdict
  why: string | null
  t_start: number
  t_end: number
  boxes: { t: number; bbox: [number, number, number, number] }[]
  finding_id: string | null
  ticket_id: string | null
}
interface Flight {
  flight_id: string
  file?: string
  title?: string
  status?: string
  done?: number
  total?: number
  counts?: Partial<Record<Verdict, number>>
  tags?: FlyTag[]
  error?: string
}
interface Operator {
  name: string
  role: string
  company?: string
  phone: string
  note?: string
}

const TONE: Record<Verdict, { text: string; border: string; label: string }> = {
  match: { text: 'text-positive', border: 'border-positive', label: 'Matches' },
  updates: { text: 'text-decision', border: 'border-decision', label: 'Updates the record' },
  contradicts: { text: 'text-conflict', border: 'border-conflict', label: 'Contradicts' },
  unknown: { text: 'text-ink-3', border: 'border-ink-3', label: 'Not in records' },
}

async function call(path: string, init?: RequestInit): Promise<{ code: number; env: Envelope }> {
  const r = await fetch(`${API_URL}${path}`, init)
  return { code: r.status, env: (await r.json()) as Envelope }
}
const fmt = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`

export default function FlyView() {
  const project = useConsole((s) => s.project)
  const pid = project?.id
  const [flights, setFlights] = useState<Flight[]>([])
  const [current, setCurrent] = useState<string | null>(() => new URLSearchParams(window.location.search).get('f'))
  const [flight, setFlight] = useState<Flight | null>(null)
  const [t, setT] = useState(0)
  const [busy, setBusy] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const video = useRef<HTMLVideoElement>(null)
  const file = useRef<HTMLInputElement>(null)
  // deep link from evidence or Records: /app/fly?f=<flight id>&t=<second>
  const [params] = useSearchParams()
  const want = params.get('f')
  const wantT = params.get('t')
  useEffect(() => {
    if (want) setCurrent(want)
  }, [want])
  const seekTo = useRef<number | null>(wantT ? Number(wantT) : null)

  const loadList = useCallback(async () => {
    if (!pid) return []
    const { env } = await call(`/api/projects/${pid}/flights`)
    const rows = (env.timeline ?? []) as unknown as Flight[]
    setFlights(rows)
    return rows
  }, [pid])

  const loadFlight = useCallback(
    async (fid: string) => {
      if (!pid) return
      const { env } = await call(`/api/projects/${pid}/flights/${fid}/tags`)
      if (env.status === 'error') return setErr(env.summary)
      setFlight((env.timeline?.[0] ?? null) as unknown as Flight)
    },
    [pid],
  )

  useEffect(() => {
    void loadList().then((rows) => {
      const src = new URLSearchParams(window.location.search).get('src')
      const bySrc = src ? rows.find((r) => r.file?.endsWith(src))?.flight_id : undefined
      setCurrent((c) => c ?? bySrc ?? rows[0]?.flight_id ?? null)
    })
  }, [loadList])
  useEffect(() => {
    if (current) void loadFlight(current)
  }, [current, loadFlight])

  // a flight being read: poll its progress, then open it
  const processing = flights.find((f) => f.status === 'processing')
  useEffect(() => {
    if (!processing) return
    const id = window.setInterval(async () => {
      const rows = await loadList()
      const f = rows.find((r) => r.flight_id === processing.flight_id)
      if (f && f.status !== 'processing') {
        setBusy(null)
        setCurrent(f.flight_id)
        void loadFlight(f.flight_id)
        void useWork.getState().refresh()
      }
    }, 2000)
    return () => window.clearInterval(id)
  }, [processing, loadList, loadFlight])

  const upload = async (f: File) => {
    if (!pid) return
    setErr(null)
    setBusy('Reading the flight')
    const fd = new FormData()
    fd.set('file', f)
    const { code, env } = await call(`/api/projects/${pid}/flights`, { method: 'POST', body: fd }).catch((e) => ({ code: 0, env: { summary: String(e) } as Envelope }))
    if (code === 202) return void loadList()
    setBusy(null)
    if (env.status === 'error' || code >= 400 || code === 0) return setErr(env.summary)
    const rec = env.timeline?.[0] as unknown as Flight
    await loadList()
    setCurrent(rec.flight_id)
    setFlight(rec)
    void useWork.getState().refresh()
  }

  const tags = useMemo(() => flight?.tags ?? [], [flight])
  const live = tags.filter((x) => t >= x.t_start && t < x.t_end)
  const seek = (s: number) => {
    if (video.current) video.current.currentTime = s + 0.05
    setT(s + 0.05)
  }

  return (
    <div className="flex min-w-0 flex-1 flex-col overflow-y-auto lg:flex-row lg:overflow-hidden">
      <section className="flex min-w-0 flex-1 flex-col gap-3 p-4 lg:overflow-y-auto">
        <header className="flex flex-wrap items-center gap-2">
          <h1 className="mr-auto text-lg font-medium">Site Fly</h1>
          {flights.length > 1 && (
            <select
              aria-label="Flight"
              value={current ?? ''}
              onChange={(e) => setCurrent(e.target.value)}
              className="h-8 max-w-[16rem] rounded-control border border-line bg-surface px-2 text-sm"
            >
              {flights.map((f) => (
                <option key={f.flight_id} value={f.flight_id}>
                  {f.title ?? f.flight_id}
                </option>
              ))}
            </select>
          )}
          <input ref={file} type="file" accept="video/mp4,video/*" hidden onChange={(e) => e.target.files?.[0] && void upload(e.target.files[0])} />
          <Button size="sm" onClick={() => file.current?.click()} disabled={!!busy}>
            <UploadSimple size={16} aria-hidden />
            Upload a flight
          </Button>
        </header>

        {(busy || processing || err) && (
          <div role="status" className={cx('rounded-control border border-line bg-surface px-3 py-2 text-sm', err ? 'text-conflict' : 'text-ink-2')}>
            {err ??
              (processing?.total
                ? `Reading frames: ${processing.done ?? 0} of ${processing.total} groups of 4 seconds`
                : `${busy ?? 'Reading the flight'}…`)}
            {processing?.total ? (
              <div className="mt-2 h-1 overflow-hidden rounded-full bg-bg-deep">
                <div className="h-full bg-ink transition-[width] duration-2" style={{ width: `${(100 * (processing.done ?? 0)) / processing.total}%` }} />
              </div>
            ) : null}
          </div>
        )}

        {current && pid ? (
          <div className="relative overflow-hidden rounded-card border border-line bg-black">
            <video
              ref={video}
              key={current}
              src={`${API_URL}/api/projects/${pid}/flights/${current}/video`}
              controls
              playsInline
              muted
              className="block aspect-video w-full"
              onLoadedMetadata={(e) => {
                if (seekTo.current !== null) {
                  e.currentTarget.currentTime = seekTo.current + 0.05
                  setT(seekTo.current + 0.05)
                  seekTo.current = null
                }
              }}
              onTimeUpdate={(e) => setT(e.currentTarget.currentTime)}
              onSeeked={(e) => setT(e.currentTarget.currentTime)}
            />
            <div className="pointer-events-none absolute inset-0 aspect-video">
              {live.map((x) => {
                const b = nearestBox(x, t)
                if (!b) return null
                const tone = TONE[x.verdict]
                return (
                  <div
                    key={x.key}
                    className={cx('absolute rounded-tag border-2', tone.border)}
                    style={{ left: `${b[0] * 100}%`, top: `${b[1] * 100}%`, width: `${(b[2] - b[0]) * 100}%`, height: `${(b[3] - b[1]) * 100}%` }}
                  >
                    <span className={cx('absolute -top-6 left-0 whitespace-nowrap rounded-tag bg-surface/95 px-1.5 py-0.5 font-mono text-xs', tone.text)}>
                      {x.label}
                    </span>
                  </div>
                )
              })}
            </div>
          </div>
        ) : (
          <p className="text-ink-3">No flights yet. Upload one, or request a flight.</p>
        )}
        <Legend counts={flight?.counts} />
        <RequestFlight pid={pid} />
      </section>

      <aside aria-label="Tags" className="flex shrink-0 flex-col border-t border-line lg:w-[360px] lg:overflow-y-auto lg:border-l lg:border-t-0">
        <h2 className="px-4 pb-1 pt-4 text-sm text-ink-3">What the drone saw</h2>
        <ul className="flex flex-col pb-4">
          {tags.map((x) => (
            <TagRow key={x.key} tag={x} active={live.some((l) => l.key === x.key)} onSeek={() => seek(x.t_start)} />
          ))}
          {!tags.length && flight && <li className="px-4 text-sm text-ink-3">{flight.status === 'not_processed' ? 'This flight has not been read yet.' : 'No tags.'}</li>}
        </ul>
      </aside>
    </div>
  )
}

function nearestBox(x: FlyTag, t: number) {
  if (!x.boxes.length) return null
  let best = x.boxes[0]
  for (const b of x.boxes) if (Math.abs(b.t - t) < Math.abs(best.t - t)) best = b
  return best.bbox
}

function Legend({ counts }: { counts?: Flight['counts'] }) {
  if (!counts) return null
  return (
    <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-ink-2">
      {(['match', 'updates', 'contradicts'] as Verdict[]).map((v) => (
        <span key={v} className="inline-flex items-center gap-1.5">
          <span className={cx('inline-block h-2.5 w-2.5 rounded-sm border-2', TONE[v].border)} aria-hidden />
          <Mono>{counts[v] ?? 0}</Mono> {TONE[v].label.toLowerCase()}
        </span>
      ))}
    </p>
  )
}

function TagRow({ tag, active, onSeek }: { tag: FlyTag; active: boolean; onSeek: () => void }) {
  const navigate = useNavigate()
  const tone = TONE[tag.verdict]
  const open = tag.verdict === 'contradicts' || tag.verdict === 'updates'
  return (
    <li className={cx('border-l-2 px-4 py-2 transition-colors duration-1', active ? cx('bg-raised', tone.border) : 'border-transparent')}>
      <button onClick={onSeek} className="flex w-full items-baseline gap-3 text-left">
        <Mono className="w-9 shrink-0 text-xs text-ink-3">{fmt(tag.t_start)}</Mono>
        <span className="min-w-0 flex-1 truncate font-mono text-sm">{tag.label}</span>
        <span className={cx('shrink-0 text-xs', tone.text)}>{tone.label}</span>
      </button>
      {open && (
        <div className="ml-12 mt-1 text-sm text-ink-2">
          <p>{tag.why}</p>
          {tag.ticket_id && (
            <button
              className="mt-1 text-sm text-ink underline decoration-line-strong underline-offset-2 hover:decoration-ink"
              onClick={() => {
                useWork.getState().select(tag.ticket_id)
                navigate('/app')
              }}
            >
              Open the ticket
            </button>
          )}
        </div>
      )}
      {open && (
        <Details className="ml-12">
          <p className="font-mono text-xs text-ink-3">
            {tag.finding_id} {tag.ticket_id ? `· ${tag.ticket_id}` : ''} {tag.room_id ? `· ${tag.room_id}` : ''}
          </p>
        </Details>
      )}
    </li>
  )
}

function RequestFlight({ pid }: { pid?: string }) {
  const rooms = useConsole((s) => s.model.rooms)
  const [open, setOpen] = useState(false)
  const [area, setArea] = useState('')
  const [done, setDone] = useState<{ id: string; op: Operator } | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const send = async () => {
    if (!pid) return
    setErr(null)
    const { env } = await call(`/api/projects/${pid}/flights/request`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ by_role: 'project_manager', area: area || null }),
    })
    if (env.status === 'error') return setErr(env.summary)
    const row = env.timeline?.[0] as unknown as { id: string; operator: Operator }
    setDone({ id: row.id, op: row.operator })
    void useWork.getState().refresh()
  }
  return (
    <div className="rounded-card border border-line bg-surface p-3">
      {!open && !done && (
        <Button size="sm" variant="ghost" onClick={() => setOpen(true)}>
          <Drone size={16} aria-hidden />
          Request a new flight
        </Button>
      )}
      {open && !done && (
        <div className="flex flex-wrap items-center gap-2">
          <label className="text-sm text-ink-2" htmlFor="fly-area">
            Fly
          </label>
          <select id="fly-area" value={area} onChange={(e) => setArea(e.target.value)} className="h-8 rounded-control border border-line bg-bg px-2 text-sm">
            <option value="">the whole site</option>
            {[...rooms.values()].map((r) => (
              <option key={r.id} value={r.id}>
                {r.name}
              </option>
            ))}
          </select>
          <Button size="sm" variant="primary" onClick={() => void send()}>
            Request flight
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setOpen(false)}>
            Cancel
          </Button>
          {err && <p className="w-full text-sm text-conflict">{err}</p>}
        </div>
      )}
      {done && (
        <div className="flex flex-col gap-1 text-sm">
          <p>Flight requested in the app. The drone operator sees it in their tickets.</p>
          <p className="text-ink-2">
            {done.op.name} · {done.op.company} · <Mono className="text-ink">{done.op.phone}</Mono>
          </p>
          <p className="text-xs text-ink-3">Call if it is urgent. Strata does not dial or text anyone.</p>
        </div>
      )}
    </div>
  )
}

/** Flight sightings per equipment id (eq:TAG), from every read flight: for Records and evidence links. */
export function useFlightSightings(pid?: string) {
  const [map, setMap] = useState<Map<string, { flight: string; t: number; verdict: Verdict }>>(new Map())
  useEffect(() => {
    if (!pid) return
    let live = true
    void (async () => {
      const { env } = await call(`/api/projects/${pid}/flights`).catch(() => ({ env: { timeline: [] } as unknown as Envelope }))
      const m = new Map<string, { flight: string; t: number; verdict: Verdict }>()
      for (const f of (env.timeline ?? []) as unknown as Flight[]) {
        if (f.status !== 'done') continue
        const { env: e } = await call(`/api/projects/${pid}/flights/${f.flight_id}/tags`)
        for (const x of ((e.timeline?.[0] as unknown as Flight)?.tags ?? []) as (FlyTag & { entity_id?: string })[])
          if (x.entity_id?.startsWith('eq:') && !m.has(x.entity_id)) m.set(x.entity_id, { flight: f.flight_id, t: x.t_start, verdict: x.verdict })
      }
      if (live) setMap(m)
    })()
    return () => {
      live = false
    }
  }, [pid])
  return map
}
export const flightLink = (flight: string, t: number) => `/app/fly?f=${encodeURIComponent(flight)}&t=${Math.floor(t)}`
