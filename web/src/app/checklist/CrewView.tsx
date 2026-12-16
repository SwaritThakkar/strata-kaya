// Crew: points and a task tracker per role, only from ticket events. Every number opens the events behind it.
import { useEffect, useState } from 'react'
import { checklistApi, type CrewRow } from '../../api/checklist'
import { cx, Details, Segmented } from '../../design/primitives'
import { useConsole } from '../store'
import { dayTime, roleLabel, useWork } from '../tickets/work'

type Period = 'all' | 'week'
type Col = { key: keyof CrewRow & string; label: string; ev: string }
const COLS: Col[] = [
  { key: 'assigned', label: 'Assigned', ev: 'assigned' },
  { key: 'done_on_time', label: 'On time', ev: 'done_on_time' },
  { key: 'late', label: 'Late', ev: 'late' },
  { key: 'first_pass', label: 'First pass', ev: 'first_pass' },
  { key: 'reopened', label: 'Reopened', ev: 'reopened' },
  { key: 'open_now', label: 'Open', ev: 'open_now' },
]

export default function CrewView() {
  const mode = useConsole((s) => s.mode)
  const pid = useConsole((s) => s.project?.id ?? 'alpha')
  const tz = useWork((s) => s.tz)
  const tick = useWork((s) => s.tickets)
  const [period, setPeriod] = useState<Period>('all')
  const [rows, setRows] = useState<CrewRow[] | null>(null)
  const [rules, setRules] = useState<string[]>([])
  const [pick, setPick] = useState<{ role: string; col: string; label: string } | null>(null)

  useEffect(() => {
    let live = true
    checklistApi
      .crew(pid, period)
      .then((env) => {
        if (!live) return
        const tl = (env.timeline ?? []) as unknown as (CrewRow | { kind: 'rules'; rules: string[] })[]
        setRows(tl.filter((r): r is CrewRow => r.kind === 'crew'))
        setRules((tl.find((r) => r.kind === 'rules') as { rules: string[] } | undefined)?.rules ?? [])
      })
      .catch(() => live && setRows([]))
    return () => {
      live = false
    }
  }, [pid, period, tick])

  if (mode === 'offline') return <p className="m-8 text-md text-ink-2">Crew needs the live API.</p>
  const sel = pick && rows?.find((r) => r.role === pick.role)
  const evs = sel && pick ? (sel.events[pick.col] ?? []) : []
  return (
    <div className="min-w-0 flex-1 overflow-y-auto">
      <div className="mx-auto max-w-[1100px] px-4 py-6 md:px-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h1 className="text-xl font-medium">Crew</h1>
          <Segmented<Period>
            label="Period"
            value={period}
            onChange={setPeriod}
            options={[
              { value: 'all', label: 'All time' },
              { value: 'week', label: 'This week' },
            ]}
          />
        </div>
        <p className="mt-2 text-md text-ink-2">Points come only from ticket events. Tap a number to see the events behind it.</p>
        <ul className="mt-5 flex flex-col gap-2 md:hidden">
          {(rows ?? []).map((r) => (
            <li key={r.role} className={cx('rounded-card border border-line bg-surface px-4 py-3', !r.enough && 'text-ink-3')}>
              <p className="flex items-baseline justify-between gap-3 text-md">
                <span>
                  {r.rank && <span className="mr-2 font-mono text-sm tnum text-ink-3">{r.rank}</span>}
                  {roleLabel(r.role)}
                </span>
                <span className="font-mono tnum">{r.enough ? `${r.points} pts` : <span className="font-sans text-sm">not enough work yet</span>}</span>
              </p>
              <div className="mt-2 flex flex-wrap gap-1">
                {COLS.map((c) => {
                  const v = r[c.key] as number
                  const on = pick?.role === r.role && pick.col === c.ev
                  return (
                    <button
                      key={c.key}
                      disabled={!v}
                      aria-pressed={on}
                      onClick={() => setPick(on ? null : { role: r.role, col: c.ev, label: c.label })}
                      className={cx('h-11 rounded-control border border-line px-3 text-sm', on && 'bg-raised shadow-hl', c.ev === 'late' && v ? 'text-conflict' : '', !v && 'text-ink-3')}
                    >
                      {c.label} <span className="font-mono tnum">{v}</span>
                    </button>
                  )
                })}
              </div>
            </li>
          ))}
        </ul>
        <div className="mt-5 hidden overflow-x-auto rounded-card border border-line bg-surface md:block">
          <table className="w-full min-w-[640px] text-md">
            <thead>
              <tr className="border-b border-line text-left text-sm text-ink-3">
                <th className="px-4 py-2 font-normal">Role</th>
                <th className="px-3 py-2 text-right font-normal">Points</th>
                {COLS.map((c) => (
                  <th key={c.key} className="px-3 py-2 text-right font-normal">
                    {c.label}
                  </th>
                ))}
                <th className="px-3 py-2 text-right font-normal">Median ack</th>
                <th className="px-4 py-2 font-normal">Weekly</th>
              </tr>
            </thead>
            <tbody>
              {(rows ?? []).map((r) => (
                <tr key={r.role} className={cx('border-b border-line last:border-0', !r.enough && 'text-ink-3')}>
                  <td className="px-4 py-2.5">
                    {r.rank && <span className="mr-2 font-mono text-sm tnum text-ink-3">{r.rank}</span>}
                    {roleLabel(r.role)}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono tnum">{r.enough ? r.points : <span className="whitespace-nowrap font-sans text-sm">not enough work yet</span>}</td>
                  {COLS.map((c) => {
                    const v = r[c.key] as number
                    const on = pick?.role === r.role && pick.col === c.ev
                    return (
                      <td key={c.key} className="px-1 py-1 text-right">
                        <button
                          disabled={!v}
                          aria-pressed={on}
                          onClick={() => setPick(on ? null : { role: r.role, col: c.ev, label: c.label })}
                          className={cx('h-9 min-w-[44px] rounded-control px-2 font-mono tnum transition-colors duration-1 ease-out', on ? 'bg-raised shadow-hl' : 'hover:bg-raised/60', c.ev === 'late' && v ? 'text-conflict' : '', !v && 'text-ink-3')}
                        >
                          {v}
                        </button>
                      </td>
                    )
                  })}
                  <td className="px-3 py-2.5 text-right font-mono tnum">{r.median_ack_h === null ? '—' : `${r.median_ack_h} h`}</td>
                  <td className="px-4 py-2.5">
                    <Trend weeks={r.weeks} />
                  </td>
                </tr>
              ))}
              {rows && rows.length === 0 && (
                <tr>
                  <td colSpan={COLS.length + 4} className="px-4 py-6 text-ink-3">
                    No ticket work yet: not enough work to score anyone.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        {sel && pick && (
          <section aria-label="Events" className="mt-5 rounded-card border border-line bg-surface px-4 py-3">
            <h2 className="text-md font-medium">
              {roleLabel(sel.role)} · {pick.label} · {evs.length}
            </h2>
            <ul className="mt-2">
              {evs.map((e, i) => (
                <li key={`${e.ticket_id}-${i}`} className="flex flex-wrap gap-x-3 border-b border-line py-2 text-md last:border-0">
                  <span className="min-w-0 flex-1 text-ink">{e.title}</span>
                  <span className="text-ink-2">{e.status.replace(/_/g, ' ')}</span>
                  {e.at && <span className="text-ink-3">{dayTime(e.at, tz)}</span>}
                </li>
              ))}
            </ul>
          </section>
        )}
        <Details className="mt-4" label="How points work">
          <ul className="text-md text-ink-2">
            {rules.map((x) => (
              <li key={x}>{x}</li>
            ))}
            <li className="mt-1 text-ink-3">Roles with fewer than 3 tasks are not ranked: not enough work yet.</li>
          </ul>
        </Details>
      </div>
    </div>
  )
}

function Trend({ weeks }: { weeks: { week: string; points: number }[] }) {
  const last = weeks.slice(-6)
  if (!last.length) return <span className="text-sm text-ink-3">—</span>
  const max = Math.max(1, ...last.map((w) => Math.abs(w.points)))
  return (
    <span className="flex h-6 items-end gap-0.5" aria-label={last.map((w) => `week of ${w.week}: ${w.points}`).join(', ')}>
      {last.map((w) => (
        <span key={w.week} title={`Week of ${w.week}: ${w.points}`} className={cx('w-2 rounded-sm', w.points < 0 ? 'bg-conflict' : 'bg-ink-3')} style={{ height: `${Math.max(8, (Math.abs(w.points) / max) * 100)}%` }} />
      ))}
    </span>
  )
}
