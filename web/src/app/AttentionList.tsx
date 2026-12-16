// The left column: what needs attention now, ranked. Everything else is folded away.
import { CaretRight } from '@phosphor-icons/react'
import { useEffect, useRef, useState } from 'react'
import { cx } from '../design/primitives'
import type { FindingGroup } from './model'
import { useConsole } from './store'
import { simLabel } from './time'

export default function AttentionList({ className }: { className?: string }) {
  const model = useConsole((s) => s.model)
  const status = useConsole((s) => s.status)
  const loading = useConsole((s) => s.loading)
  const { attention, review, verified, resolved } = model.byBucket

  return (
    <nav aria-label="Findings" className={cx('flex flex-col', className ?? 'w-[360px] shrink-0 border-r border-line 2xl:w-[400px]')}>
      <div className="flex h-12 shrink-0 items-center justify-between px-4">
        <h1 className="text-base font-medium">Needs attention</h1>
        <span className="font-mono text-xs tnum text-ink-3">{status === 'ready' ? attention.length : ''}</span>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-4">
        {status !== 'ready' && <Skeleton />}
        {status === 'ready' && attention.length === 0 && !loading && (
          <p className="px-2 py-3 text-sm text-ink-2">Nothing needs attention at this time.</p>
        )}
        <ul className="flex flex-col gap-0.5">
          {attention.map((g) => (
            <Row key={g.key} g={g} />
          ))}
        </ul>
        <Section title="To check" groups={review} />
        <Section title="Verified" groups={verified} />
        <Section title="Resolved" groups={resolved} />
      </div>
    </nav>
  )
}

function Row({ g, quiet = false }: { g: FindingGroup; quiet?: boolean }) {
  const selected = useConsole((s) => s.selectedGroup === g.key)
  const project = useConsole((s) => s.project)
  const ref = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (selected) ref.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [selected])
  const f = g.lead
  const where = g.roomId ?? f.subject?.tag ?? null
  const when = project ? simLabel(f.detected_at, project.sim_start, project.timezone ?? 'UTC') : ''
  return (
    <li>
      <button
        ref={ref}
        aria-current={selected || undefined}
        onClick={() => useConsole.getState().selectGroup(selected ? null : g.key)}
        onMouseEnter={() => g.subjectId && useConsole.getState().setHover(g.subjectId)}
        onMouseLeave={() => useConsole.getState().setHover(null)}
        className={cx(
          'group w-full rounded-control px-3 py-2.5 text-left transition-colors duration-1 ease-out',
          selected ? 'bg-raised shadow-hl' : 'hover:bg-raised/60',
        )}
      >
        <span className={cx('line-clamp-2 text-base', quiet ? 'text-ink-2' : 'text-ink')}>{f.title}</span>
        <span className="mt-1 flex items-center gap-2 text-xs">
          {f.severity === 'critical' && !f.resolved && <span className="text-conflict">Critical</span>}
          {where && <span className="truncate font-mono text-ink-3">{where}</span>}
          <span className="ml-auto shrink-0 font-mono tnum text-ink-3">{when}</span>
        </span>
      </button>
    </li>
  )
}

function Section({ title, hint, groups }: { title: string; hint?: string; groups: FindingGroup[] }) {
  const [open, setOpen] = useState(false)
  const hasSelected = useConsole((s) => groups.some((g) => g.key === s.selectedGroup))
  useEffect(() => {
    if (hasSelected) setOpen(true)
  }, [hasSelected])
  if (!groups.length) return null
  return (
    <div className="mt-4">
      <button
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        className="flex h-8 w-full items-center gap-2 rounded-control px-2 text-sm text-ink-2 transition-colors duration-1 ease-out hover:text-ink"
      >
        <CaretRight size={12} className={cx('transition-transform duration-2 ease-out', open && 'rotate-90')} aria-hidden />
        {title}
        <span className="ml-auto font-mono text-xs tnum text-ink-3">{groups.length}</span>
      </button>
      {open && (
        <>
          {hint && <p className="px-3 pb-1 text-sm text-ink-3">{hint}</p>}
          <ul className="flex flex-col gap-0.5">
            {groups.map((g) => (
              <Row key={g.key} g={g} quiet />
            ))}
          </ul>
        </>
      )}
    </div>
  )
}

function Skeleton() {
  return (
    <div className="flex flex-col gap-2 px-3 py-2" aria-label="Loading">
      {[0, 1, 2, 3].map((i) => (
        <div key={i} className="flex flex-col gap-2 py-2">
          <div className="h-3 w-4/5 rounded-tag bg-raised" />
          <div className="h-2.5 w-2/5 rounded-tag bg-raised" />
        </div>
      ))}
    </div>
  )
}
