// "My tickets" above the findings in Today: the role's work, most urgent first. Collapses when empty.
import { CaretRight } from '@phosphor-icons/react'
import { useState } from 'react'
import { cx } from '../../design/primitives'
import type { Ticket } from '../../types'
import { needByLine, pickedSide, useWork } from './work'

const SHOW = 3

export default function TicketStrip({ onOpen }: { onOpen?: (t: Ticket) => void }) {
  const tickets = useWork((s) => s.tickets)
  const decide = useWork((s) => s.decide)
  const status = useWork((s) => s.status)
  if (status !== 'ready' || (tickets.length === 0 && decide.length === 0)) return null
  return (
    <>
      {decide.length > 0 && <Group title="Decide" rows={decide} onOpen={onOpen} />}
      {tickets.length > 0 && <Group title="My tickets" rows={tickets} onOpen={onOpen} />}
    </>
  )
}

function Group({ title, rows: tickets, onOpen }: { title: string; rows: Ticket[]; onOpen?: (t: Ticket) => void }) {
  const [all, setAll] = useState(false)
  const rows = all ? tickets : tickets.slice(0, SHOW)
  return (
    <section aria-label={title} className="border-b border-line pb-2">
      <div className="flex h-12 items-center justify-between px-4">
        <h2 className="text-base font-medium">{title}</h2>
        <span className="font-mono text-xs tnum text-ink-3">{tickets.length}</span>
      </div>
      <ul className="flex flex-col gap-0.5 px-2 md:max-h-[42vh] md:overflow-y-auto">
        {rows.map((t) => (
          <Row key={t.id} t={t} onOpen={onOpen} />
        ))}
      </ul>
      {tickets.length > SHOW && (
        <button
          aria-expanded={all}
          onClick={() => setAll((a) => !a)}
          className="mx-2 mt-1 flex h-8 items-center gap-2 rounded-control px-2 text-sm text-ink-2 transition-colors duration-1 ease-out hover:text-ink"
        >
          <CaretRight size={12} className={cx('transition-transform duration-2 ease-out', all && 'rotate-90')} aria-hidden />
          {all ? 'Fewer' : `All ${tickets.length}`}
        </button>
      )}
    </section>
  )
}

function Row({ t, onOpen }: { t: Ticket; onOpen?: (t: Ticket) => void }) {
  const selected = useWork((s) => s.selected === t.id)
  const tz = useWork((s) => s.tz)
  const decided = !!pickedSide(t)
  const nb = decided ? null : needByLine(t, tz)
  return (
    <li>
      <button
        data-ticket-row
        aria-current={selected || undefined}
        onClick={() => {
          useWork.getState().select(selected ? null : t.id)
          if (!selected) onOpen?.(t)
        }}
        className={cx('w-full rounded-control px-3 py-2.5 text-left transition-colors duration-1 ease-out', selected ? 'bg-raised shadow-hl' : 'hover:bg-raised/60')}
      >
        <span className="line-clamp-2 text-md text-ink">{t.title}</span>
        <span className="mt-1 flex items-center gap-2 text-xs">
          {decided && <span className="text-positive">Decided</span>}
          {t.severity === 'critical' && !decided && <span className="text-conflict">Critical</span>}
          {t.escalated && t.severity !== 'critical' && <span className="text-ink-2">Overdue</span>}
          {nb && <span className="truncate text-ink-3">{nb.replace(/ because .*/, '')}</span>}
          {t.children.length > 0 && <span className="ml-auto shrink-0 font-mono tnum text-ink-3">+{t.children.length} linked</span>}
        </span>
      </button>
    </li>
  )
}
