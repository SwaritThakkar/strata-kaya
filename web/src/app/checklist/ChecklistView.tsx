// Checklist: an approved change becomes one item per affected role; each item's state rolls up to the PM.
// Role view: "My checklist today". PM view: changes in flight (a small tree each) + the notification center.
import { CaretRight } from '@phosphor-icons/react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { checklistApi, type ChangeRow, type ChecklistItem } from '../../api/checklist'
import ProofCamera from '../../ask/ProofCamera'
import { Button, cx, Details, Segmented } from '../../design/primitives'
import { useConsole } from '../store'
import { dayTime, roleLabel, useWork, who } from '../tickets/work'

const WORD: Record<ChecklistItem['status'], { text: string; tone: string }> = {
  told: { text: 'Told', tone: 'text-ink-3' },
  acked: { text: 'Acknowledged', tone: 'text-ink-2' },
  late: { text: 'Late', tone: 'text-conflict' },
  never_acked: { text: 'Not acknowledged', tone: 'text-conflict' },
  cant_do: { text: "Can't do", tone: 'text-conflict' },
  to_check: { text: 'Done, to check', tone: 'text-ink-2' },
  done: { text: 'Done', tone: 'text-positive' },
  superseded: { text: 'Superseded', tone: 'text-ink-3' },
}

export default function ChecklistView() {
  const mode = useConsole((s) => s.mode)
  const pid = useConsole((s) => s.project?.id ?? 'alpha')
  const role = useWork((s) => s.role)
  const tz = useWork((s) => s.tz)
  const tick = useWork((s) => s.inbox) // refetch whenever the work store refreshes (SSE / poll)
  const [rows, setRows] = useState<(ChangeRow | ChecklistItem)[] | null>(null)
  const [err, setErr] = useState<string | null>(null)

  const load = useCallback(async () => {
    try {
      const env = await checklistApi.list(pid, role)
      if (env.status === 'error') throw new Error(env.summary)
      setRows((env.timeline ?? []) as unknown as (ChangeRow | ChecklistItem)[])
      setErr(null)
    } catch (e) {
      setErr(String((e as Error).message ?? e))
    }
  }, [pid, role])
  useEffect(() => {
    void load()
  }, [load, tick])

  const changes = (rows ?? []).filter((r): r is ChangeRow => r.kind === 'change')
  const items = (rows ?? []).filter((r): r is ChecklistItem => r.kind === 'item')
  const pm = role === 'project_manager'
  const toCheck = useWork((s) => s.tickets).filter((t) => t.kind === 'checklist' && t.state === 'proof_submitted' && t.verifier_role === role)

  if (mode === 'offline') return <Calm text="The checklist needs the live API: it is work, so there is no offline copy." />
  return (
    <div className="min-w-0 flex-1 overflow-y-auto">
      <div className={cx('mx-auto px-4 py-6 md:px-6', pm ? 'max-w-[1200px]' : 'max-w-[760px]')}>
        <h1 className="text-xl font-medium">Checklist</h1>
        {err && <p className="mt-3 text-md text-conflict">{err}</p>}
        <div className={cx('mt-5 grid gap-8', pm && 'lg:grid-cols-[minmax(0,1fr)_minmax(0,420px)]')}>
          <div className="flex min-w-0 flex-col gap-8">
            {pm && (
              <section aria-label="Changes in flight">
                <h2 className="text-md font-medium">Changes in flight</h2>
                {rows && changes.length === 0 && <p className="mt-2 text-md text-ink-3">No approved changes yet. Approving one in Today opens a checklist item for each role it affects.</p>}
                <ul className="mt-3 flex flex-col gap-3">
                  {changes.map((c) => (
                    <ChangeCard key={c.change_id} c={c} tz={tz} />
                  ))}
                </ul>
              </section>
            )}
            <section aria-label="My checklist today">
              <h2 className="text-md font-medium">My checklist today</h2>
              {rows && items.length === 0 && toCheck.length === 0 && <p className="mt-2 text-md text-ink-3">Nothing on the {who(role)}&rsquo;s list.</p>}
              <ul className="mt-3 flex flex-col gap-2">
                {toCheck.map((t) => (
                  <CheckRow key={t.id} tid={t.id} title={t.title} pid={pid} role={role} onDone={load} />
                ))}
                {items.map((i) => (
                  <ItemRow key={i.ticket_id} i={i} tz={tz} pid={pid} role={role} onDone={load} />
                ))}
              </ul>
            </section>
          </div>
          {pm && <Inbox tz={tz} />}
        </div>
      </div>
    </div>
  )
}

function ChangeCard({ c, tz }: { c: ChangeRow; tz: string }) {
  const [open, setOpen] = useState(false)
  const line = c.closed
    ? `All ${c.total} done, change closed`
    : [
        `${c.done} of ${c.total} done`,
        c.late.length ? `${c.late.map(roleLabel).join(', ')} late` : '',
        c.never_acked.length ? `${c.never_acked.map(roleLabel).join(', ')} not acknowledged` : '',
        c.cant_do.length ? `${c.cant_do.map((x) => roleLabel(x.role)).join(', ')} can't do it` : '',
      ]
        .filter(Boolean)
        .join(' · ')
  const bad = !c.closed && (c.late.length || c.never_acked.length || c.cant_do.length)
  return (
    <li className="rounded-card border border-line bg-surface">
      <button aria-expanded={open} onClick={() => setOpen((o) => !o)} className="flex w-full items-start gap-3 px-4 py-3 text-left">
        <CaretRight size={14} aria-hidden className={cx('mt-1.5 shrink-0 text-ink-3 transition-transform duration-2 ease-out', open && 'rotate-90')} />
        <span className="min-w-0 flex-1">
          <span className="block text-md text-ink">{c.title}</span>
          <span className={cx('mt-0.5 block text-md', c.closed ? 'text-positive' : bad ? 'text-conflict' : 'text-ink-2')}>{line}</span>
        </span>
        <Progress done={c.done} total={c.total} />
      </button>
      {open && (
        <ul className="border-t border-line px-4 py-2">
          {c.children.map((k) => (
            <li key={k.ticket_id} className="flex flex-wrap items-baseline gap-x-3 py-2 text-md">
              <span className="w-44 shrink-0 text-ink">{roleLabel(k.role)}</span>
              <span className={cx('shrink-0', WORD[k.status].tone)}>
                {WORD[k.status].text}
                {k.status === 'late' && k.late_hours ? ` ${k.late_hours} h` : ''}
              </span>
              <span className="min-w-0 basis-full text-ink-3 sm:basis-auto sm:flex-1">
                {k.status === 'cant_do' && k.note ? `"${k.note}"` : k.title}
                {k.need_by && k.status !== 'done' ? ` · needed by ${dayTime(k.need_by, tz)}` : ''}
              </span>
            </li>
          ))}
        </ul>
      )}
    </li>
  )
}

function Progress({ done, total }: { done: number; total: number }) {
  return (
    <span className="mt-1.5 flex shrink-0 gap-1" aria-label={`${done} of ${total} done`}>
      {Array.from({ length: total }, (_, i) => (
        <span key={i} className={cx('h-2 w-4 rounded-full', i < done ? 'bg-positive' : 'bg-raised border border-line')} />
      ))}
    </span>
  )
}

function ItemRow({ i, tz, pid, role, onDone }: { i: ChecklistItem; tz: string; pid: string; role: string; onDone: () => void }) {
  const ticket = useWork((s) => s.tickets.find((t) => t.id === i.ticket_id))
  const [busy, setBusy] = useState(false)
  const [why, setWhy] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const photo = i.proof.kind === 'photo_serial_room' || i.proof.kind === 'photo_room'
  const act = async (a: 'ack' | 'submit_proof' | 'cant_do', note?: string) => {
    setBusy(true)
    try {
      const env = await checklistApi.act(pid, i.ticket_id, a, role, note)
      if (env.status === 'error') setErr(env.summary)
      else {
        setErr(null)
        setWhy(null)
      }
      await useWork.getState().refresh()
      onDone()
    } finally {
      setBusy(false)
    }
  }
  const status = WORD[i.status]
  return (
    <li className="rounded-card border border-line bg-surface px-4 py-3">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start">
        <div className="min-w-0 flex-1">
          <p className="text-md text-ink">{i.title}</p>
          <p className="mt-0.5 text-md">
            <span className={status.tone}>
              {status.text}
              {i.status === 'late' && i.late_hours ? ` ${i.late_hours} h` : ''}
            </span>
            {i.need_by && <span className="text-ink-3"> · needed by {dayTime(i.need_by, tz)}</span>}
          </p>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          {i.state === 'assigned' && (
            <Button size="sm" variant="primary" disabled={busy} onClick={() => void act('ack')}>
              Acknowledge
            </Button>
          )}
          {i.state !== 'assigned' && i.state !== 'proof_submitted' && (photo && ticket ? <ProofCamera ticket={ticket} size="sm" /> : (
            <Button size="sm" variant="primary" disabled={busy} onClick={() => void act('submit_proof', 'done')}>
              Done
            </Button>
          ))}
          {i.state !== 'proof_submitted' && i.status !== 'cant_do' && why === null && (
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => setWhy('')}>
              Can&rsquo;t do
            </Button>
          )}
        </div>
      </div>
      {why !== null && (
        <form
          className="mt-3 flex flex-col gap-2 sm:flex-row"
          onSubmit={(e) => {
            e.preventDefault()
            void act('cant_do', why)
          }}
        >
          <input
            autoFocus
            value={why}
            onChange={(e) => setWhy(e.target.value)}
            placeholder="Why not? It goes back to the project manager"
            aria-label="Reason"
            className="h-10 min-w-0 flex-1 rounded-control border border-line bg-bg px-3 text-md outline-none focus:border-line-strong"
          />
          <div className="flex gap-2">
            <Button size="sm" variant="danger" type="submit" disabled={busy || !why.trim()}>
              Send back
            </Button>
            <Button size="sm" variant="ghost" type="button" onClick={() => setWhy(null)}>
              Cancel
            </Button>
          </div>
        </form>
      )}
      {err && <p className="mt-2 text-md text-conflict">{err}</p>}
      <Details className="mt-1">
        <p className="text-sm text-ink-2">{i.proof.text}</p>
        {i.need_by_basis && <p className="text-sm text-ink-3">Need-by from the step chain: {i.need_by_basis}</p>}
        <p className="font-mono text-xs text-ink-3">{i.ticket_id} · checked by the {who(i.verifier_role)}</p>
      </Details>
    </li>
  )
}

function CheckRow({ tid, title, pid, role, onDone }: { tid: string; title: string; pid: string; role: string; onDone: () => void }) {
  const [busy, setBusy] = useState(false)
  return (
    <li className="flex flex-col gap-2 rounded-card border border-line bg-surface px-4 py-3 sm:flex-row sm:items-center">
      <div className="min-w-0 flex-1">
        <p className="text-md text-ink">{title}</p>
        <p className="text-md text-ink-2">Marked done; you check it</p>
      </div>
      <Button
        size="sm"
        variant="primary"
        disabled={busy}
        onClick={async () => {
          setBusy(true)
          await checklistApi.act(pid, tid, 'verify', role).catch(() => null)
          await useWork.getState().refresh()
          onDone()
          setBusy(false)
        }}
      >
        Verify
      </Button>
    </li>
  )
}

type Kind = 'all' | 'checklist' | 'tickets' | 'changes'
const KIND_OF = (k: string): Kind => (k.startsWith('checklist') ? 'checklist' : k.startsWith('change') || k === 'approval_needed' || k === 'decision_final' || k === 'pick_needed' ? 'changes' : 'tickets')

function Inbox({ tz }: { tz: string }) {
  const inbox = useWork((s) => s.inbox)
  const [kind, setKind] = useState<Kind>('all')
  const rows = useMemo(
    () => [...inbox].filter((n) => kind === 'all' || KIND_OF(n.kind) === kind).sort((a, b) => Number(a.read) - Number(b.read) || b.created_at.localeCompare(a.created_at)),
    [inbox, kind],
  )
  const unread = inbox.filter((n) => !n.read).length
  return (
    <section aria-label="Notifications" className="min-w-0">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-md font-medium">
          Notifications {unread > 0 && <span className="font-mono text-sm tnum text-conflict">{unread}</span>}
        </h2>
        {unread > 0 && (
          <Button size="sm" variant="ghost" onClick={() => void useWork.getState().markRead()}>
            Mark all read
          </Button>
        )}
      </div>
      <Segmented<Kind>
        className="mt-3 max-w-full overflow-x-auto"
        label="Filter by kind"
        value={kind}
        onChange={setKind}
        options={[
          { value: 'all', label: 'All' },
          { value: 'checklist', label: 'Checklist' },
          { value: 'tickets', label: 'Tickets' },
          { value: 'changes', label: 'Changes' },
        ]}
      />
      <ul className="mt-3 flex flex-col">
        {rows.slice(0, 40).map((n) => (
          <li key={n.id} className="border-b border-line py-2.5">
            <p className={cx('text-md', n.read ? 'text-ink-2' : 'text-ink')}>
              {!n.read && <span className="mr-2 inline-block h-2 w-2 rounded-full bg-conflict align-middle" aria-label="unread" />}
              {n.title}
            </p>
            <p className="text-sm text-ink-3">{dayTime(n.created_at, tz)} · in-app</p>
          </li>
        ))}
        {rows.length === 0 && <li className="py-2 text-md text-ink-3">Nothing here.</li>}
      </ul>
    </section>
  )
}

function Calm({ text }: { text: string }) {
  return (
    <div className="flex flex-1 items-center justify-center p-8">
      <p className="max-w-md text-md text-ink-2">{text}</p>
    </div>
  )
}
