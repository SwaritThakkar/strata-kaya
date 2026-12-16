// Today: what needs attention now. My tickets and the ranked findings on the left, the selected one open on
// the right with the plan framed on it. Hovering a row shows that item on the plan. On a phone the list and
// the open item take turns.
import { ArrowLeft } from '@phosphor-icons/react'
import { useEffect, useState } from 'react'
import AttentionList from '../AttentionList'
import FindingPanel from '../FindingPanel'
import Sheet from '../Sheet'
import { selectedGroupOf, useConsole } from '../store'
import TicketSheet from '../tickets/TicketSheet'
import TicketStrip from '../tickets/TicketStrip'
import { useWork } from '../tickets/work'
import { cx } from '../../design/primitives'

const WIDE = '(min-width: 768px)'
function useWide() {
  const [wide, setWide] = useState(() => window.matchMedia?.(WIDE).matches ?? true)
  useEffect(() => {
    const m = window.matchMedia?.(WIDE)
    if (!m) return
    const on = () => setWide(m.matches)
    m.addEventListener('change', on)
    return () => m.removeEventListener('change', on)
  }, [])
  return wide
}

export default function Today() {
  const status = useConsole((s) => s.status)
  const group = useConsole(selectedGroupOf)
  const attention = useConsole((s) => s.model.byBucket.attention)
  const hover = useConsole((s) => s.hoverItem)
  const selectedItem = useConsole((s) => s.selectedItem)
  const items = useConsole((s) => s.model.items)
  const selectedTicket = useWork((s) => s.selected)
  const ticket = useWork((s) => [...s.decide, ...s.tickets].find((t) => t.id === s.selected) ?? null)
  const wide = useWide()

  // open on the most urgent item, so the screen always has one thing to act on (a phone opens on the list)
  useEffect(() => {
    if (wide && status === 'ready' && !useConsole.getState().selectedGroup && !useWork.getState().selected && attention[0])
      useConsole.getState().selectGroup(attention[0].key)
  }, [status, attention, wide])

  // a finding and a ticket are never open at once
  useEffect(() => {
    if (group && useWork.getState().selected) useWork.getState().select(null)
  }, [group])
  useEffect(() => {
    if (selectedTicket && useConsole.getState().selectedGroup) useConsole.getState().selectGroup(null)
  }, [selectedTicket])

  const ticketItem = ticket?.subject?.id && items.has(ticket.subject.id) ? ticket.subject.id : null
  const follow = (hover && items.has(hover) ? hover : ticket ? ticketItem : selectedItem) ?? null
  const level = (follow && items.get(follow)?.planned.levelId) || (!ticket && group?.levelId) || undefined
  const open = !!ticket || !!group
  const back = () => {
    useWork.getState().select(null)
    useConsole.getState().selectGroup(null)
  }

  return (
    <div className="flex h-full min-w-0 flex-1">
      <div className={cx('min-h-0 flex-col border-line md:flex md:w-[360px] md:shrink-0 md:border-r 2xl:w-[400px]', open && !wide ? 'hidden' : 'flex w-full')}>
        <div className="min-h-0 flex-1 overflow-y-auto md:flex md:flex-col md:overflow-hidden">
          <TicketStrip />
          <AttentionList className="min-h-0 md:flex-1" />
        </div>
      </div>
      <section className={cx('min-w-0 flex-1 flex-col overflow-hidden', open || wide ? 'flex' : 'hidden')}>
        {open && !wide && (
          <button onClick={back} className="flex h-11 shrink-0 items-center gap-2 px-4 text-md text-ink-2 transition-colors duration-1 ease-out hover:text-ink">
            <ArrowLeft size={18} aria-hidden />
            Back
          </button>
        )}
        <div className="min-h-0 flex-1">
          {ticket ? (
            <div className="mx-auto h-full max-w-[880px]">
              <TicketSheet ticket={ticket} preview={level ? <Sheet key="preview-ticket" pane="overlay" compact follow={follow} level={level} /> : undefined} />
            </div>
          ) : group ? (
            <div className="mx-auto h-full max-w-[880px]">
              <FindingPanel closable={false} preview={level ? <Sheet key="preview" pane="overlay" compact follow={follow} level={level} /> : undefined} />
            </div>
          ) : (
            status === 'ready' && (
              <div className="flex h-full items-center justify-center p-8 text-center">
                <div className="max-w-sm">
                  <h2 className="text-lg font-medium">Nothing needs attention right now</h2>
                  <p className="mt-2 text-ink-2">Pick a finding on the left, or move the time back to see what was open then.</p>
                </div>
              </div>
            )
          )}
        </div>
      </section>
    </div>
  )
}
