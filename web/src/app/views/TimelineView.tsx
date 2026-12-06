// Timeline: what came in from site, day by day, and what Strata concluded from it.
// Picking a moment moves the whole console to that time.
import { useMemo } from 'react'
import { useNavigate } from 'react-router-dom'
import { cx } from '../../design/primitives'
import { useConsole } from '../store'
import TimeScrubber from '../Timeline'
import { clock, dayIndex } from '../time'

const KIND: Record<string, string> = {
  photo: 'Photo',
  nameplate: 'Nameplate photo',
  slip: 'Delivery slip',
  voice: 'Voice note',
  meeting: 'Meeting recording',
  video: 'Site-walk video',
  whiteboard: 'Whiteboard photo',
  document: 'Document',
}
const QUIET = new Set(['VERIFIED_MATCH', 'LOCATED'])

interface Entry {
  t: string
  kind: string
  file: string
  room: string | null
  findings: { id: string; title: string; quiet: boolean }[]
}

export default function TimelineView() {
  const project = useConsole((s) => s.project)
  const log = useConsole((s) => s.log)
  const asOf = useConsole((s) => s.asOf)
  const navigate = useNavigate()
  const tz = project?.timezone ?? 'UTC'

  const days = useMemo(() => {
    if (!project) return []
    const titles = new Map<string, { title: string; code: string }>()
    for (const r of log) if (r.kind === 'finding_added') titles.set(String(r.ref_id), { title: String(r.title), code: String(r.code) })
    const entries: Entry[] = log
      .filter((r) => r.kind !== 'finding_added')
      .map((r) => ({
        t: String(r.sim_time),
        kind: String(r.kind),
        file: String(r.file ?? '').split('/').pop()!,
        room: (r.room_id as string | null) ?? null,
        findings: ((r.findings_added as string[] | undefined) ?? []).map((id) => ({ id, title: titles.get(id)?.title ?? id, quiet: QUIET.has(titles.get(id)?.code ?? '') })),
      }))
      .sort((a, b) => Date.parse(a.t) - Date.parse(b.t))
    const by = new Map<number, Entry[]>()
    for (const e of entries) {
      const d = dayIndex(e.t, project.sim_start, tz)
      by.set(d, [...(by.get(d) ?? []), e])
    }
    return [...by.entries()]
  }, [log, project, tz])

  const now = Date.parse(asOf)
  const openFinding = (fid: string) => {
    const g = useConsole.getState().model.findingToGroup.get(fid)
    if (g) {
      useConsole.getState().selectGroup(g.key)
      navigate('/app')
    }
  }

  return (
    <div className="flex h-full min-w-0 flex-1 flex-col">
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto max-w-[820px] px-6 py-6">
          <h1 className="text-xl font-medium">What came in from site</h1>
          <p className="mt-1 text-ink-2">Pick a row to see the site at that moment</p>
          {days.map(([day, entries]) => (
            <section key={day} className="mt-8">
              <h2 className="sticky top-0 z-10 bg-bg py-2 text-base font-medium">Day {day}</h2>
              <ol className="border-l border-line">
                {entries.map((e, i) => {
                  const past = Date.parse(e.t) <= now
                  const current = past && (i === entries.length - 1 || Date.parse(entries[i + 1].t) > now) && Date.parse(e.t) > now - 86_400_000
                  return (
                    <li key={e.t + e.file} className="relative pl-6">
                      <span aria-hidden className={cx('absolute -left-[4.5px] top-4 h-2 w-2 rounded-full', past ? 'bg-ink' : 'border border-line-strong bg-bg')} />
                      <button
                        onClick={() => useConsole.getState().setAsOf(new Date(e.t).toISOString())}
                        className={cx('w-full rounded-control px-3 py-2.5 text-left transition-colors duration-1 ease-out hover:bg-raised/60', current && 'bg-raised shadow-hl')}
                      >
                        <span className="flex items-baseline gap-3">
                          <span className="w-12 shrink-0 font-mono text-sm tnum text-ink-3">{clock(e.t, tz)}</span>
                          <span className={cx('text-base', past ? 'text-ink' : 'text-ink-3')}>{KIND[e.kind] ?? e.kind}</span>
                          {e.room && <span className="font-mono text-xs text-ink-3">{e.room}</span>}
                          <span className="ml-auto truncate font-mono text-xs text-ink-3">{e.file}</span>
                        </span>
                      </button>
                      {e.findings.filter((f) => !f.quiet).length > 0 && (
                        <ul className="mb-2 ml-[60px] flex flex-col gap-1 pl-3">
                          {e.findings
                            .filter((f) => !f.quiet)
                            .map((f) => (
                              <li key={f.id}>
                                <button onClick={() => openFinding(f.id)} className="text-left text-sm text-conflict underline-offset-2 hover:underline">
                                  {f.title}
                                </button>
                              </li>
                            ))}
                        </ul>
                      )}
                    </li>
                  )
                })}
              </ol>
            </section>
          ))}
        </div>
      </div>
      <TimeScrubber />
    </div>
  )
}
