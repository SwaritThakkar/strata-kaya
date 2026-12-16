// /ask "My tasks": the role's tickets, one sentence and one action each, plus the in-app messages.
// Full screen on a phone, a sheet on wider screens. Details hold the owners, proof and history.
import * as Dialog from '@radix-ui/react-dialog'
import { ListChecks, X } from '@phosphor-icons/react'
import { useMemo, useState } from 'react'
import { cx } from '../design/primitives'
import CourtCard from '../app/tickets/CourtCard'
import { isPick, isWrongRoom, needByLine, pickLine, primaryFor, proofVerdict, roleLabel, STATE_WORD, useWork, who } from '../app/tickets/work'
import type { Ticket } from '../types'
import ProofCamera from './ProofCamera'
import RoleSwitch from '../app/tickets/RoleSwitch'

const SHOW = 5

/** Above the composer: who I am, and my tasks when there are any. Hidden until the work list loads. */
export function WorkRow() {
  const status = useWork((s) => s.status)
  if (status !== 'ready') return null
  return (
    <div className="flex min-w-0 items-center gap-2">
      <div className="min-w-0 flex-1">
        <TasksButton />
      </div>
      <RoleSwitch size="touch" className="shrink-0" />
    </div>
  )
}

export function TasksButton() {
  const status = useWork((s) => s.status)
  const n = useWork((s) => s.tickets.length + s.decide.length)
  const unread = useWork((s) => s.inbox.filter((x) => !x.read).length)
  const [open, setOpen] = useState(false)
  if (status !== 'ready' || (n === 0 && unread === 0)) return null
  return (
    <Dialog.Root open={open} onOpenChange={setOpen}>
      <Dialog.Trigger asChild>
        <button
          type="button"
          className="inline-flex h-11 w-full items-center gap-3 rounded-control border border-line bg-surface px-4 text-left text-md text-ink shadow-sm transition-[border-color] duration-1 ease-out hover:border-line-strong active:scale-[0.99]"
        >
          <ListChecks size={20} aria-hidden />
          <span className="min-w-0 flex-1 truncate whitespace-nowrap">My tasks</span>
          <span className="shrink-0 whitespace-nowrap font-mono text-sm tnum text-ink-3">
            {n}
            {unread > 0 && <span className="hidden sm:inline"> · {unread} new</span>}
          </span>
        </button>
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-bg-deep/60" />
        <Dialog.Content
          aria-describedby={undefined}
          className="fixed inset-0 z-40 flex flex-col bg-bg text-ink sm:inset-x-auto sm:bottom-0 sm:right-0 sm:top-0 sm:w-[480px] sm:border-l sm:border-line"
        >
          <Tasks onClose={() => setOpen(false)} />
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}

function Tasks({ onClose }: { onClose: () => void }) {
  const role = useWork((s) => s.role)
  const mine = useWork((s) => s.tickets)
  const decide = useWork((s) => s.decide)
  const tickets = useMemo(() => [...decide, ...mine], [decide, mine])
  const inbox = useWork((s) => s.inbox)
  const [all, setAll] = useState(false)
  const rows = all ? tickets : tickets.slice(0, SHOW)
  const unread = inbox.filter((n) => !n.read)
  const messages = [...unread, ...inbox.filter((n) => n.read)].slice(0, 8)
  return (
    <>
      <header className="flex h-14 shrink-0 items-center gap-3 border-b border-line px-4 pt-[env(safe-area-inset-top)]">
        <Dialog.Title className="flex-1 text-lg font-medium">My tasks</Dialog.Title>
        <span className="text-md text-ink-3">{roleLabel(role)}</span>
        <button type="button" onClick={onClose} aria-label="Close" className="inline-flex h-11 w-11 items-center justify-center rounded-control text-ink-2 hover:bg-raised hover:text-ink">
          <X size={20} />
        </button>
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 pb-[max(24px,env(safe-area-inset-bottom))] pt-4">
        {tickets.length === 0 && <p className="text-md text-ink-2">Nothing is waiting on the {who(role)} right now.</p>}
        <ol className="flex flex-col gap-3">
          {rows.map((t) => (
            <Task key={t.id} t={t} />
          ))}
        </ol>
        {tickets.length > SHOW && (
          <button type="button" onClick={() => setAll((a) => !a)} className="mt-3 inline-flex h-11 items-center rounded-control px-2 text-md text-ink-2 hover:text-ink">
            {all ? 'Fewer' : `All ${tickets.length}`}
          </button>
        )}
        {messages.length > 0 && (
          <section className="mt-8">
            <div className="flex items-center justify-between">
              <h2 className="text-md font-medium">Messages</h2>
              {unread.length > 0 && (
                <button type="button" onClick={() => void useWork.getState().markRead()} className="inline-flex h-11 items-center rounded-control px-2 text-md text-ink-2 hover:text-ink">
                  Mark read
                </button>
              )}
            </div>
            <p className="text-md text-ink-3">In the app only. Nothing goes out by text or email.</p>
            <ul className="mt-3 flex flex-col gap-3">
              {messages.map((n) => (
                <li key={n.id} className="border-t border-line pt-3 text-md">
                  <p className={cx('text-md', n.read ? 'text-ink-2' : 'text-ink')}>{n.title}</p>
                  <p className="text-md text-ink-3">{n.body}</p>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </>
  )
}

function Task({ t }: { t: Ticket }) {
  const role = useWork((s) => s.role)
  const tz = useWork((s) => s.tz)
  const busy = useWork((s) => s.busy === t.id)
  const p = primaryFor(t, role)
  const verdict = t.state === 'proof_submitted' ? proofVerdict(t) : null
  const pick = isPick(t)
  const line = (pick && pickLine(t, tz)) || (verdict?.text ?? needByLine(t, tz) ?? STATE_WORD[t.state])
  const act = useWork.getState()
  const btn = 'inline-flex h-11 items-center justify-center rounded-control px-4 text-md font-medium transition-[background-color] duration-1 ease-out disabled:opacity-40'
  return (
    <li className="rounded-card border border-line bg-surface p-4 text-md">
      {t.severity === 'critical' && t.state !== 'verified' && <p className="text-md text-conflict">Critical</p>}
      <p className="text-md text-ink">{t.title}</p>
      <p className="mt-1 text-md text-ink-2">{line}</p>
      {pick && (
        <div className="mt-3">
          <CourtCard t={t} touch />
        </div>
      )}
      {p && (
        <div className="mt-3 flex flex-wrap gap-2">
          {p.kind === 'proof' ? (
            <ProofCamera ticket={t} />
          ) : p.kind === 'approve_move' ? (
            <button type="button" disabled={busy} onClick={() => void act.approveMove(t)} className={cx(btn, 'bg-ink text-bg hover:bg-ink/90')}>
              Approve the move
            </button>
          ) : (
            <button
              type="button"
              disabled={busy}
              onClick={() => void act.act(t, p.kind === 'verify' ? 'verify' : p.kind === 'assign' ? 'assign' : 'ack')}
              className={cx(btn, 'bg-ink text-bg hover:bg-ink/90')}
            >
              {p.label}
            </button>
          )}
          {p.kind === 'verify' && (
            <button type="button" disabled={busy} onClick={() => void act.act(t, 'reject_proof', { note: 'The photo does not prove it.' })} className={cx(btn, 'border border-line bg-raised text-ink shadow-hl')}>
              Not accepted
            </button>
          )}
        </div>
      )}
      <details className="group mt-2">
        <summary className="inline-flex h-11 cursor-pointer list-none items-center gap-1.5 text-md text-ink-3 hover:text-ink [&::-webkit-details-marker]:hidden">
          <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden className="transition-transform duration-2 ease-out group-open:rotate-90">
            <path d="M3.5 2l3 3-3 3" fill="none" stroke="currentColor" strokeWidth="1.5" />
          </svg>
          Details
        </summary>
        <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-md">
          <dt className="text-ink-3">Doer</dt>
          <dd>{who(t.doer.role)}</dd>
          <dt className="text-ink-3">Accepts it</dt>
          <dd>{who(t.verifier_role)}</dd>
          <dt className="text-ink-3">Proof</dt>
          <dd>{t.proof.text}</dd>
          <dt className="text-ink-3">State</dt>
          <dd>{STATE_WORD[t.state]}</dd>
        </dl>
        {isWrongRoom(t) && t.room_id && <p className="mt-2 text-md text-ink-2">Do not connect it in {t.room_id} until the move is proven.</p>}
        {t.body && <p className="mt-2 text-md text-ink-2">{t.body}</p>}
      </details>
    </li>
  )
}
