// Steps: the site as an instruction book. Pick an area; the plan shows done work greyed, the current step
// highlighted and caught mistakes in red; a "Step N of M" card pages through the book like a Lego booklet.
// The PM sees the whole book; a trade role sees only its steps, in its rooms, plus the rules for its trade.
import { CaretLeft, CaretRight } from '@phosphor-icons/react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { drawingUrl } from '../../api/client'
import { stepsApi, type AreaRow, type BookRow, type CatchRow, type CrewNext, type ElementRow, type ProgressRow, type RuleRow, type StepRow } from '../../api/steps'
import { Button, cx, Details, Segmented } from '../../design/primitives'
import { useResolvedTheme } from '../../design/theme'
import { readColors } from '../../design/tokens'
import { drawingVars, loadDrawing } from '../drawing'
import { useConsole } from '../store'
import { roleLabel, useWork, who } from '../tickets/work'

const PM = new Set(['project_manager', 'superintendent'])
const STATE: Record<StepRow['state'], { text: string; tone: string }> = {
  done: { text: 'Done', tone: 'text-positive' },
  ready: { text: 'Ready', tone: 'text-ink' },
  curing: { text: 'Curing', tone: 'text-ink-2' },
  waiting: { text: 'Waiting', tone: 'text-ink-3' },
  caught: { text: 'Caught', tone: 'text-conflict' },
}

function day(iso: string | null) {
  if (!iso) return ''
  const d = new Date(`${iso}T12:00:00Z`)
  return d.toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' })
}

export default function StepsView() {
  const mode = useConsole((s) => s.mode)
  const pid = useConsole((s) => s.project?.id ?? 'alpha')
  const role = useWork((s) => s.role)
  const tick = useWork((s) => s.tickets)
  const trade = !PM.has(role)
  const [area, setArea] = useState('dh101')
  const [rows, setRows] = useState<BookRow[] | null>(null)
  const [crews, setCrews] = useState<CrewNext[]>([])
  const [summary, setSummary] = useState('')
  const [page, setPage] = useState<number | null>(null)
  const [stamp, setStamp] = useState(0)

  useEffect(() => {
    let live = true
    const crew = trade ? role : undefined
    Promise.all([stepsApi.list(pid, { area, crew }), stepsApi.next(pid, { area, crew })])
      .then(([l, n]) => {
        if (!live) return
        setRows((l.timeline ?? []) as unknown as BookRow[])
        setSummary(l.summary)
        setCrews(((n.timeline ?? []) as unknown as BookRow[]).filter((r): r is CrewNext => r.kind === 'crew'))
      })
      .catch(() => live && setRows([]))
    return () => {
      live = false
    }
  }, [pid, area, role, trade, tick, stamp])

  const steps = useMemo(() => (rows ?? []).filter((r): r is StepRow => r.kind === 'step'), [rows])
  const els = useMemo(() => (rows ?? []).filter((r): r is ElementRow => r.kind === 'element'), [rows])
  const catches = useMemo(() => (rows ?? []).filter((r): r is CatchRow => (r.kind === 'catch' && !r.fixed) || r.kind === 'risk'), [rows])
  const rules = useMemo(() => (rows ?? []).filter((r): r is RuleRow => r.kind === 'rule'), [rows])
  const areas = useMemo(() => (rows ?? []).filter((r): r is AreaRow => r.kind === 'area'), [rows])
  const prog = (rows ?? []).find((r): r is ProgressRow => r.kind === 'progress')
  useEffect(() => setPage(null), [area, role])
  const n = Math.min(page ?? prog?.current ?? 1, Math.max(steps.length, 1))
  const cur = steps[n - 1]
  const go = (sid: string) => {
    const i = steps.findIndex((s) => s.id === sid)
    if (i >= 0) setPage(i + 1)
  }

  if (mode === 'offline') return <p className="m-8 text-md text-ink-2">Steps needs the live API.</p>
  const sheet = areas.find((a) => a.id === area)?.sheet ?? 'A-101'
  return (
    <div className="min-w-0 flex-1 overflow-y-auto">
      <div className="mx-auto max-w-[1100px] px-4 py-6 md:px-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h1 className="text-xl font-medium">Steps</h1>
          <Segmented<string>
            label="Area"
            value={area}
            onChange={setArea}
            options={(areas.length ? areas : [{ id: 'dh101', name: 'Data Hall 101' } as AreaRow]).map((a) => ({
              value: a.id,
              label: a.id === 'dh101' ? 'Data Hall 101' : a.id === 'elec111' ? 'Room 111' : 'Yard',
              title: a.name,
            }))}
          />
        </div>
        <p className="mt-2 text-md text-ink-2">
          {trade ? `Your steps as the ${who(role)}, in your rooms. ` : ''}
          {prog ? `${prog.done} of ${prog.total} steps done here.` : ' '}
        </p>
        <div className="mt-5 grid gap-5 lg:grid-cols-[minmax(0,1fr)_360px]">
          <Plan pid={pid} sheet={sheet} els={els} current={cur?.element} />
          <section aria-label="Booklet" className="flex flex-col gap-4">
            {cur ? <Card s={cur} n={n} m={steps.length} onPrev={() => setPage(Math.max(1, n - 1))} onNext={() => setPage(Math.min(steps.length, n + 1))} pid={pid} role={role} onProved={() => setStamp((x) => x + 1)} /> : <p className="text-md text-ink-3">{rows ? 'No steps for this role here.' : 'Loading the book'}</p>}
          </section>
        </div>
        {catches.length > 0 && (
          <section aria-label="Caught" className="mt-6">
            <h2 className="text-md font-medium">Caught and at risk</h2>
            <ul className="mt-2 flex flex-col gap-2">
              {catches.map((c) => (
                <li key={`${c.kind}-${c.step}`}>
                  <button onClick={() => go(c.step)} className="w-full rounded-card border border-line bg-surface px-4 py-3 text-left transition-colors duration-1 ease-out hover:border-line-strong">
                    <span className={cx('mr-2 text-sm font-medium', c.kind === 'catch' ? 'text-conflict' : 'text-ink-2')}>{c.word}</span>
                    <span className="text-md">{c.sentence}</span>
                  </button>
                </li>
              ))}
            </ul>
          </section>
        )}
        {crews.length > 0 && (
          <section aria-label="Crews" className="mt-6">
            <h2 className="text-md font-medium">Next up, by crew</h2>
            <ul className="mt-2 divide-y divide-line rounded-card border border-line bg-surface">
              {crews.map((c) => (
                <li key={c.role} className="flex min-h-[44px] flex-wrap items-center justify-between gap-2 px-4 py-2">
                  <span className="text-md">
                    <span className="text-ink-2">{roleLabel(c.role)}</span> · {c.sentence.replace(/^Next up: /, '')}
                  </span>
                  <Button size="sm" variant="ghost" className="h-11 md:h-8" onClick={() => go(c.next)}>
                    Show
                  </Button>
                </li>
              ))}
            </ul>
          </section>
        )}
        {trade && rules.length > 0 && (
          <section aria-label="Rules for my trade" className="mt-6">
            <h2 className="text-md font-medium">Rules for my trade</h2>
            <ul className="mt-2 flex flex-col gap-1.5 text-md text-ink-2">
              {rules.map((r) => (
                <li key={r.id}>
                  {r.plain} <span className="text-sm text-ink-3">({r.cite})</span>
                </li>
              ))}
            </ul>
          </section>
        )}
        <Details className="mt-6" label="Summary">
          <p className="text-sm text-ink-2">{summary}</p>
          {prog && (
            <p className="mt-1 text-sm text-ink-3">
              {Object.entries(prog.by_trade)
                .map(([k, v]) => `${k} ${v.done}/${v.total}`)
                .join(' · ')}
            </p>
          )}
        </Details>
      </div>
    </div>
  )
}

function Card({ s, n, m, onPrev, onNext, pid, role, onProved }: { s: StepRow; n: number; m: number; onPrev: () => void; onNext: () => void; pid: string; role: string; onProved: () => void }) {
  const [note, setNote] = useState('')
  const [msg, setMsg] = useState<string | null>(null)
  useEffect(() => setMsg(null), [s.id])
  const st = STATE[s.state]
  const mine = s.owner === role || PM.has(role)
  return (
    <div className={cx('rounded-card border bg-surface px-4 py-4', s.state === 'caught' ? 'border-conflict/60' : 'border-line')}>
      <div className="flex items-center justify-between gap-2">
        <span className="font-mono text-sm tnum text-ink-3">
          Step {n} of {m}
        </span>
        <div className="flex gap-1">
          <button aria-label="Previous step" disabled={n <= 1} onClick={onPrev} className="flex h-11 w-11 items-center justify-center rounded-control text-ink-2 hover:bg-raised disabled:text-ink-3/50 md:h-9 md:w-9">
            <CaretLeft size={18} />
          </button>
          <button aria-label="Next step" disabled={n >= m} onClick={onNext} className="flex h-11 w-11 items-center justify-center rounded-control text-ink-2 hover:bg-raised disabled:text-ink-3/50 md:h-9 md:w-9">
            <CaretRight size={18} />
          </button>
        </div>
      </div>
      <h2 className="mt-2 text-lg font-medium">{s.label}</h2>
      <p className="mt-1 text-md text-ink-2">
        <span className={cx('font-medium', st.tone)}>{st.text}</span> · {roleLabel(s.owner)}
        {s.date ? ` · ${day(s.date)}` : ''}
        {s.itp === 'hold' ? ' · hold point' : ''}
      </p>
      <p className={cx('mt-2 text-md', s.state === 'caught' ? 'text-conflict' : 'text-ink-2')}>{s.reason}</p>
      {s.rule && <p className="mt-2 text-md text-ink-2">{s.rule}</p>}
      {s.state !== 'done' && s.proof?.text && <p className="mt-2 text-sm text-ink-3">Proof: {s.proof.text}</p>}
      {s.state !== 'done' && mine && (
        <form
          className="mt-3 flex gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            stepsApi
              .prove(pid, s.id, role, note || `${s.label} done`)
              .then((env) => {
                setMsg(env.summary)
                setNote('')
                onProved()
              })
              .catch(() => setMsg('Could not record it. Try again.'))
          }}
        >
          <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="What was done" aria-label="Proof note" className="h-11 min-w-0 flex-1 rounded-control border border-line bg-bg px-3 text-md md:h-9" />
          <Button size="sm" className="h-11 md:h-9" type="submit">
            Mark done
          </Button>
        </form>
      )}
      {msg && <p className="mt-2 text-sm text-ink-2">{msg}</p>}
      <Details className="mt-2">
        <p className="font-mono text-xs text-ink-3">
          {s.id}
          {s.cite ? ` · ${s.cite}` : ''}
        </p>
      </Details>
    </div>
  )
}

function Plan({ pid, sheet, els, current }: { pid: string; sheet: string; els: ElementRow[]; current?: string }) {
  const host = useRef<HTMLDivElement>(null)
  const theme = useResolvedTheme()
  const vars = useMemo(() => drawingVars(readColors()), [theme]) // eslint-disable-line react-hooks/exhaustive-deps
  const boxes = els.filter((e) => e.box && e.sheet === sheet)
  const vb = useMemo(() => {
    if (!boxes.length) return [0, 0, 1600, 1100]
    const x0 = Math.min(...boxes.map((e) => e.box![0])) - 60
    const y0 = Math.min(...boxes.map((e) => e.box![1])) - 60
    const x1 = Math.max(...boxes.map((e) => e.box![0] + e.box![2])) + 60
    const y1 = Math.max(...boxes.map((e) => e.box![1] + e.box![3])) + 60
    return [x0, y0, x1 - x0, y1 - y0]
  }, [boxes])
  const view = vb.join(' ')
  useEffect(() => {
    let live = true
    loadDrawing(pid, sheet)
      .then((txt) => {
        if (!live || !host.current) return
        host.current.innerHTML = txt
        const svg = host.current.querySelector('svg')
        if (!svg) return
        svg.querySelectorAll('#titleblock, #scale, .frame, .paper, title').forEach((el) => el.remove())
        svg.setAttribute('viewBox', view)
        svg.setAttribute('width', '100%')
        svg.setAttribute('height', '100%')
        svg.setAttribute('aria-hidden', 'true')
      })
      .catch(() => undefined)
    return () => {
      live = false
    }
  }, [pid, sheet, view])
  // big boxes (deck, pads, trenches) first so pieces on top stay clickable and visible
  const order = [...boxes].sort((a, b) => b.box![2] * b.box![3] - a.box![2] * a.box![3])
  return (
    <figure className="relative w-full overflow-hidden rounded-card border border-line bg-bg" style={{ aspectRatio: `${vb[2]} / ${vb[3]}`, maxHeight: '62vh' }} aria-label={`Plan ${sheet}`}>
      <div ref={host} className="pointer-events-none absolute inset-0 opacity-60" style={vars as React.CSSProperties} data-src={drawingUrl(pid, sheet)} />
      <svg viewBox={view} className="absolute inset-0 h-full w-full">
        {order.map((e) => {
          const [x, y, w, h] = e.box!
          const on = e.id === current
          const tone = e.status === 'caught' ? 'var(--steps-bad)' : on ? 'var(--steps-on)' : e.status === 'done' ? 'var(--steps-done)' : 'var(--steps-todo)'
          return (
            <g key={e.id}>
              <title>{`${e.name}: ${e.status.replace('_', ' ')}`}</title>
              <rect x={x} y={y} width={w} height={h} rx={1.5} fill={tone} fillOpacity={e.status === 'done' && !on ? 0.25 : on || e.status === 'caught' ? 0.4 : 0.08} stroke={tone} strokeWidth={on ? 3 : e.status === 'caught' ? 2.5 : 1.2} strokeDasharray={e.status === 'not_started' && !on ? '4 3' : undefined} />
            </g>
          )
        })}
      </svg>
      <figcaption className="absolute bottom-2 left-3 flex gap-3 text-xs text-ink-3">
        <span>Grey: done</span>
        <span className="text-decision">Amber: this step</span>
        <span className="text-conflict">Red: caught</span>
      </figcaption>
    </figure>
  )
}
