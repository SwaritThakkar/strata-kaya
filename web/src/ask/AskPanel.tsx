/**
 * AskPanel: Ask from inside the console (/app).
 *
 * Usage:
 *   import AskPanel from '../ask/AskPanel'
 *   <AskPanel roomHint="L3-MECH-302" entityHint="CH-4B" onClose={…} onFocusEntity={(id) => …} />
 *
 * Props (all optional):
 *   roomHint       Room id of what the console has selected, e.g. "L3-MECH-302". Sent as `room_hint`.
 *   entityHint     Tag of the selected item, e.g. "CH-4B". Shown as a removable "About CH-4B" chip; while it is
 *                  on it is sent as `entity_hint`.
 *   onClose        Shows a close button in the panel header when given.
 *   onFocusEntity  Called with an entity id (e.g. "eq:CH-4B", "room:L3-MECH-302") when the user clicks a tag
 *                  in an answer, so the console can show it on the plan or graph.
 *
 * The panel shares its conversation with /ask (same session_id, same thread, kept in sessionStorage for
 * the tab), so "Open in Ask" continues where the panel left off. It sizes to its container: give it a
 * height (it fills it, composer at the bottom) and a width from about 320px up.
 */
import { ArrowSquareOut, NotePencil, X } from '@phosphor-icons/react'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { cx } from '../design/primitives'
import Composer from './Composer'
import { speakNow, stopSpeaking, useSpeakingKey } from './speak'
import { PID, useThread } from './thread'
import TurnView, { setFocusHandler } from './Turn'
import './ask.css'

export interface AskPanelProps {
  roomHint?: string
  entityHint?: string
  onClose?: () => void
  onFocusEntity?: (id: string) => void
}


export default function AskPanel({ roomHint, entityHint, onClose, onFocusEntity }: AskPanelProps) {
  const { turns, wake, ensureAwake, send, retry, feedback, draft, reset } = useThread()
  const speaking = useSpeakingKey()
  const [useHint, setUseHint] = useState(true)
  const [focusSignal, setFocusSignal] = useState(0)
  const lastRef = useRef<HTMLLIElement>(null)

  useEffect(() => {
    void ensureAwake()
  }, [ensureAwake])

  useEffect(() => {
    setUseHint(true)
  }, [entityHint])

  useEffect(() => {
    setFocusHandler(onFocusEntity ?? null)
    return () => setFocusHandler(null)
  }, [onFocusEntity])

  const lastKey = turns.length ? `${turns[turns.length - 1].id}:${turns[turns.length - 1].state}` : ''
  useEffect(() => {
    if (lastKey) lastRef.current?.scrollIntoView({ block: 'start', behavior: 'smooth' })
  }, [lastKey])

  const hint = useHint ? entityHint : undefined
  
  return (
    <section aria-label="Ask" className="ask flex h-full min-h-0 flex-col bg-surface text-ink">
      <header className="flex h-12 shrink-0 items-center gap-1 border-b border-line px-3">
        <h2 className="text-base font-medium">Ask</h2>
        {wake === 'waking' && <span className="ml-2 text-xs text-ink-3">Waking up…</span>}
        <span className="ml-auto flex items-center">
          {turns.length > 0 && (
            <button type="button" onClick={() => { stopSpeaking(); reset() }} aria-label="New conversation" title="New conversation" className="inline-flex h-9 w-9 items-center justify-center rounded-control text-ink-3 hover:bg-raised hover:text-ink">
              <NotePencil size={18} />
            </button>
          )}
          <Link to="/ask" className="inline-flex h-9 items-center gap-1.5 rounded-control px-2 text-sm text-ink-2 hover:bg-raised hover:text-ink">
            Open in Ask <ArrowSquareOut size={14} />
          </Link>
          {onClose && (
            <button type="button" onClick={onClose} aria-label="Close Ask" className="inline-flex h-9 w-9 items-center justify-center rounded-control text-ink-3 hover:bg-raised hover:text-ink">
              <X size={18} />
            </button>
          )}
        </span>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-4">
        {turns.length === 0 ? (
          <p className="text-sm text-ink-2">
            {wake === 'down' ? 'The site memory is not answering yet.' : `Ask about ${entityHint ?? roomHint ?? 'the job'}.`}
          </p>
        ) : (
          <ol className="flex flex-col gap-6">
            {turns.map((t, i) => (
              <li key={t.id} ref={i === turns.length - 1 ? lastRef : undefined} className={cx('scroll-mt-2', i > 0 && 'border-t border-line pt-5')}>
                <TurnView
                  compact
                  focusable={!!onFocusEntity}
                  turn={t}
                  pid={PID}
                  latest={i === turns.length - 1}
                  speaking={speaking === t.id}
                  onSpeak={() => t.env?.answer && speakNow(t.id, t.env.answer.spoken, true)}
                  onStop={stopSpeaking}
                  onRetry={() => retry(t.id)}
                  onFollow={(q) => send({ text: q, room_hint: roomHint, entity_hint: hint ?? null })}
                  onDraft={(yes) => draft(t.id, yes)}
                  onFeedback={(f) => {
                    feedback(t.id, f)
                    if (f === 'wrong') setFocusSignal((n) => n + 1)
                  }}
                />
              </li>
            ))}
          </ol>
        )}
      </div>

      <div className="shrink-0 border-t border-line p-3">
        <Composer
          variant="slim"
          focusSignal={focusSignal}
          onSend={(i) => send({ ...i, room_hint: roomHint, entity_hint: hint ?? null })}
          before={
            entityHint && useHint ? (
              <div className="flex">
                <button type="button" onClick={() => setUseHint(false)} className="inline-flex h-8 items-center gap-1.5 rounded-tag border border-line px-2 text-xs text-ink-2 hover:text-ink" aria-label={`Stop asking about ${entityHint}`}>
                  About <span className="font-mono">{entityHint}</span>
                  <X size={12} />
                </button>
              </div>
            ) : null
          }
        />
      </div>
    </section>
  )
}
