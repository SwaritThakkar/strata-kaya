// Two decisions about one item that disagree: both sources side by side (quote, when, where it was said, the
// cited seconds of the recording) and one tap to keep one. The other stays on record, greyed, as superseded
// history. What each choice changes shows for the side being pointed at or tapped. Used by /app and /ask.
import { Pause, Play } from '@phosphor-icons/react'
import { useEffect, useRef, useState } from 'react'
import { API_URL } from '../../api/client'
import { Button, cx } from '../../design/primitives'
import type { Ticket, TicketOption } from '../../types'
import { dayTime, pickedSide, useWork, who } from './work'

const KIND: Record<string, string> = { meeting: 'Meeting', voice: 'Voice note', video: 'Site walk', whiteboard: 'Whiteboard' }
const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`
const day = (iso: string, tz: string) =>
  new Intl.DateTimeFormat('en-GB', { timeZone: tz, weekday: 'short', day: 'numeric', month: 'short' }).format(new Date(iso))

export default function CourtCard({ t, touch = false }: { t: Ticket; touch?: boolean }) {
  const role = useWork((s) => s.role)
  const busy = useWork((s) => s.busy === t.id)
  const error = useWork((s) => s.error)
  const [focus, setFocus] = useState<string | null>(null)
  const can = role === t.accountable
  const kept = pickedSide(t)
  const sides = t.options.filter((o) => o.source)
  const eng = t.options.find((o) => o.id === 'need_engineer')
  const asked = t.chosen_option === 'need_engineer'
  const preview = t.options.find((o) => o.id === focus) ?? null
  const text = touch ? 'text-md' : 'text-sm'

  return (
    <div>
      <div className={cx('grid gap-3', touch ? 'grid-cols-1' : 'md:grid-cols-2')}>
        {sides.map((o) => (
          <Side
            key={o.id}
            o={o}
            t={t}
            touch={touch}
            state={kept ? (kept === o.id ? 'kept' : 'lost') : 'open'}
            can={can}
            busy={busy}
            focused={focus === o.id}
            onFocus={() => setFocus(o.id)}
          />
        ))}
      </div>

      {!kept && (
        <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-2">
          {eng && !asked && (
            <Button
              disabled={!can || busy}
              onMouseEnter={() => setFocus(eng.id)}
              onFocus={() => setFocus(eng.id)}
              onClick={() => void useWork.getState().pick(t, eng.id)}
              className={touch ? '!h-11 px-4 !text-md' : undefined}
            >
              Need the engineer
            </Button>
          )}
          {asked && <p className={cx(text, 'text-ink-2')}>Waiting for the engineer: the RFI is with the project engineer. Keep one side when the answer is in.</p>}
          {!can && <p className={cx(text, 'text-ink-3')}>The {who(t.accountable)} picks.</p>}
        </div>
      )}
      {error && !busy && <p className={cx('mt-2 text-conflict', text)}>{error}</p>}

      {preview ? (
        <Impact o={preview} t={t} touch={touch} />
      ) : (
        !kept && <p className={cx('mt-3 text-ink-3', text)}>{touch ? 'Tap' : 'Point at'} a side to see what keeping it changes.</p>
      )}
    </div>
  )
}

function Side({
  o,
  t,
  touch,
  state,
  can,
  busy,
  focused,
  onFocus,
}: {
  o: TicketOption
  t: Ticket
  touch: boolean
  state: 'open' | 'kept' | 'lost'
  can: boolean
  busy: boolean
  focused: boolean
  onFocus: () => void
}) {
  const tz = useWork((s) => s.tz)
  const src = o.source!
  const text = touch ? 'text-md' : 'text-sm'
  const settledAt = t.verified_at ?? t.updated_at
  return (
    <article
      tabIndex={-1}
      onMouseEnter={onFocus}
      onFocus={onFocus}
      onClick={onFocus}
      aria-label={`${KIND[src.source_kind ?? ''] ?? 'Decision'}, ${day(src.said_at, tz)}`}
      className={cx(
        'flex min-w-0 flex-col rounded-card border bg-surface p-4 transition-[border-color,opacity] duration-1 ease-out',
        focused && state === 'open' ? 'border-line-strong' : 'border-line',
        state === 'lost' && 'opacity-50',
      )}
    >
      <p className={cx(text, 'text-ink-3')}>
        {KIND[src.source_kind ?? ''] ?? 'On site'}, {dayTime(src.said_at, tz)}
      </p>
      <blockquote className="mt-2 flex-1 text-md text-ink">
        {src.quotes.map((q, i) => (
          <span key={i} className="block">
            &ldquo;{q}&rdquo;
          </span>
        ))}
      </blockquote>
      <div className={cx('mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-ink-3', text)}>
        <span>{src.speaker_role ? who(src.speaker_role) : 'Role not stated'}</span>
        {src.evidence_id && src.t_start != null && <Clip evidenceId={src.evidence_id} t0={src.t_start} t1={src.t_end ?? src.t_start + 4} touch={touch} />}
      </div>
      <div className="mt-3">
        {state === 'open' ? (
          <Button
            variant="primary"
            disabled={!can || busy}
            onClick={() => void useWork.getState().pick(t, o.id)}
            className={touch ? '!h-11 w-full px-4 !text-md' : undefined}
          >
            Keep this
          </Button>
        ) : state === 'kept' ? (
          <p className={cx(text, 'text-positive')}>Kept</p>
        ) : (
          <p className={cx(text, 'text-ink-2')}>
            Superseded {day(settledAt, tz)} by {who(t.accountable)}
          </p>
        )}
      </div>
    </article>
  )
}

/** Plays only the cited seconds of the recording; no clip control when the evidence has no audio. */
function Clip({ evidenceId, t0, t1, touch }: { evidenceId: string; t0: number; t1: number; touch: boolean }) {
  const pid = useWork((s) => s.pid)
  const audio = useRef<HTMLAudioElement | null>(null)
  const [playing, setPlaying] = useState(false)
  const [failed, setFailed] = useState(false)
  useEffect(() => () => audio.current?.pause(), [])
  if (failed) return <span className="font-mono tnum">at {mmss(t0)}</span>
  const toggle = (e: React.MouseEvent) => {
    e.stopPropagation()
    let a = audio.current
    if (!a) {
      a = new Audio(`${API_URL}/api/projects/${pid}/evidence/${encodeURIComponent(evidenceId)}/file`)
      a.preload = 'auto'
      a.addEventListener('timeupdate', () => {
        if (a!.currentTime >= t1 + 0.3) a!.pause()
      })
      a.addEventListener('pause', () => setPlaying(false))
      a.addEventListener('play', () => setPlaying(true))
      a.addEventListener('error', () => setFailed(true))
      audio.current = a
    }
    if (!a.paused) {
      a.pause()
      return
    }
    a.currentTime = t0
    void a.play().catch(() => setFailed(true))
  }
  return (
    <button
      type="button"
      onClick={toggle}
      aria-label={playing ? 'Pause' : `Play from ${mmss(t0)}`}
      className={cx(
        'inline-flex items-center gap-1.5 rounded-control text-ink-2 transition-colors duration-1 ease-out hover:text-ink',
        touch ? '-mx-2 h-11 px-2' : '-mx-1 h-7 px-1',
      )}
    >
      {playing ? <Pause size={14} weight="fill" aria-hidden /> : <Play size={14} weight="fill" aria-hidden />}
      <span className="font-mono tnum">{mmss(t0)}</span>
    </button>
  )
}

function Impact({ o, t, touch }: { o: TicketOption; t: Ticket; touch: boolean }) {
  const im = o.impact
  const text = touch ? 'text-md' : 'text-sm'
  const kept = pickedSide(t)
  if (o.id === 'need_engineer')
    return (
      <section className={cx('mt-4 border-t border-line pt-3 text-ink-2', text)}>
        <h3 className="font-medium text-ink">If you need the engineer</h3>
        <p className="mt-1">{o.effect}</p>
      </section>
    )
  if (!im) return null
  const recs = im.records.slice(0, 3)
  return (
    <section className={cx('mt-4 border-t border-line pt-3 text-ink-2', text)}>
      <h3 className="font-medium text-ink">{kept === o.id ? 'What keeping it changed' : kept ? 'Superseded' : `If you keep the ${o.source?.source_kind === 'meeting' ? 'meeting' : o.source?.source_kind === 'voice' ? 'voice note' : 'this side'}`}</h3>
      <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
        <dt className="text-ink-3">Records</dt>
        <dd className="min-w-0">
          {recs.length ? recs.map((r, i) => <span key={i} className="block">{r.text}</span>) : 'No change: the records already say this.'}
        </dd>
        <dt className="text-ink-3">Work done</dt>
        <dd className="min-w-0">{im.work_done || 'None recorded.'}</dd>
        {im.told.length > 0 && (
          <>
            <dt className="text-ink-3">Told in-app</dt>
            <dd className="min-w-0">
              {im.told.map(who).join(', ')} <span className="text-ink-3">(listed roles; attendance isn't recorded)</span>
            </dd>
          </>
        )}
        {im.supersedes.length > 0 && (
          <>
            <dt className="text-ink-3">Closes</dt>
            <dd className="min-w-0">{im.supersedes.length} ticket(s) built on the other decision</dd>
          </>
        )}
      </dl>
    </section>
  )
}
