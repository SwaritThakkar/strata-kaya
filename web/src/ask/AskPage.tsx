// /ask, the front door: one prompt, one composer, and the conversation as a plain stacked thread.
// The thread and session are shared with the console's AskPanel (thread.ts).
import { NotePencil, SpeakerHigh, SpeakerSlash } from '@phosphor-icons/react'
import { useEffect, useRef, useState } from 'react'
import { Link, NavLink } from 'react-router-dom'
import { probe, setMode } from '../api/client'
import { cx } from '../design/primitives'
import ThemeToggle from '../design/ThemeToggle'
import { LIVE_CONFIGURED } from './askApi'
import Composer from './Composer'
import { canSpeak, setVoiceOn, speakNow, stopSpeaking, useSpeakingKey, useVoiceOn } from './speak'
import { PID, useThread } from './thread'
import TurnView from './Turn'
import { useWork } from '../app/tickets/work'
import { WorkRow } from './Tasks'
import './ask.css'

const STARTERS = ['What needs my attention today?', 'Where is CH-4B right now?', 'What did we decide about the chiller?']

export default function AskPage() {
  const { turns, wake, wakeTries, lastSource, ensureAwake, send, retry, feedback, draft, reset } = useThread()
  const voiceOn = useVoiceOn()
  const speaking = useSpeakingKey()
  const [focusSignal, setFocusSignal] = useState(0)
  const scroller = useRef<HTMLDivElement>(null)
  const lastRef = useRef<HTMLLIElement>(null)

  useEffect(() => {
    void ensureAwake().then((up) => {
      if (up)
        void probe().then((ok) => {
          setMode(ok ? 'live' : 'offline')
          if (ok) useWork.getState().start(PID)
        })
      else if (!LIVE_CONFIGURED) setMode('offline')
    })
  }, [ensureAwake])

  // keep the newest question at the top of the view while its answer arrives
  const lastKey = turns.length ? `${turns[turns.length - 1].id}:${turns[turns.length - 1].state}` : ''
  useEffect(() => {
    if (lastKey) lastRef.current?.scrollIntoView({ block: 'start', behavior: 'smooth' })
  }, [lastKey])

  const ask = (text: string) => send({ text })

  return (
    <div className="ask grid h-[100dvh] grid-rows-[auto_minmax(0,1fr)_auto] bg-bg text-ink">
      <header className="z-20 border-b border-line bg-bg pt-[env(safe-area-inset-top)]">
        <div className="mx-auto flex h-14 w-full max-w-[760px] items-center gap-3 px-4 pl-[max(16px,env(safe-area-inset-left))] pr-[max(16px,env(safe-area-inset-right))]">
          <Link to="/" className="flex items-center gap-2 rounded-tag text-[16px] font-medium leading-none" aria-label="Strata home">
            <Mark />
            <span className="hidden min-[400px]:inline">Strata</span>
          </Link>
          <nav aria-label="Destinations" className="flex rounded-control bg-bg-deep p-0.5">
            {[
              ['/ask', 'Ask'],
              ['/app', 'Console'],
            ].map(([to, label]) => (
              <NavLink
                key={to}
                to={to}
                className={({ isActive }) =>
                  cx('inline-flex h-9 items-center rounded-[6px] px-3 text-sm transition-[background-color,color] duration-1 ease-out', isActive ? 'bg-surface text-ink shadow-sm shadow-hl' : 'text-ink-3 hover:text-ink')
                }
              >
                {label}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex items-center">
            {turns.length > 0 && (
              <button
                type="button"
                onClick={() => {
                  stopSpeaking()
                  reset()
                }}
                className="inline-flex h-11 items-center gap-2 rounded-control px-2 text-sm text-ink-2 transition-[background-color,color] duration-1 ease-out hover:bg-raised hover:text-ink sm:px-3"
                aria-label="New conversation"
              >
                <NotePencil size={20} />
                <span className="hidden sm:inline">New conversation</span>
              </button>
            )}
            {canSpeak() && (
              <button
                type="button"
                onClick={() => setVoiceOn(!voiceOn)}
                aria-pressed={voiceOn}
                aria-label={voiceOn ? 'Read voice answers aloud: on' : 'Read voice answers aloud: off'}
                title={voiceOn ? 'Voice answers are read aloud' : 'Voice answers are silent'}
                className="inline-flex h-11 w-11 items-center justify-center rounded-control text-ink-2 transition-[background-color,color] duration-1 ease-out hover:bg-raised hover:text-ink"
              >
                {voiceOn ? <SpeakerHigh size={20} /> : <SpeakerSlash size={20} />}
              </button>
            )}
            <ThemeToggle />
          </div>
        </div>
      </header>

      <div ref={scroller} className="min-h-0 overflow-y-auto overscroll-contain">
        <div className="mx-auto flex min-h-full w-full max-w-[760px] flex-col px-4 pb-8 pt-6 sm:px-6 sm:pt-10">
          {turns.length === 0 ? (
            <Welcome wake={wake} tries={wakeTries} onRetry={() => void ensureAwake()} onPick={ask} />
          ) : (
            <ol className="flex flex-col gap-10" aria-label="Conversation">
              {turns.map((t, i) => (
                <li key={t.id} ref={i === turns.length - 1 ? lastRef : undefined} className={cx('scroll-mt-4', i > 0 && 'border-t border-line pt-8')}>
                  <TurnView
                    turn={t}
                    pid={PID}
                    latest={i === turns.length - 1}
                    speaking={speaking === t.id}
                    onSpeak={() => t.env?.answer && speakNow(t.id, t.env.answer.spoken, true)}
                    onStop={stopSpeaking}
                    onRetry={() => retry(t.id)}
                    onFollow={ask}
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
          {turns.length > 0 && wake === 'waking' && <p className="mt-6 text-sm text-ink-3">Waking up the site memory…</p>}
        </div>
      </div>

      <footer className="z-20 border-t border-line bg-bg px-4 pb-[max(12px,env(safe-area-inset-bottom))] pl-[max(16px,env(safe-area-inset-left))] pr-[max(16px,env(safe-area-inset-right))] pt-3">
        <div className="mx-auto w-full max-w-[760px]">
          <Composer onSend={send} focusSignal={focusSignal} before={<WorkRow />} />
          {lastSource === 'demo' && <p className="mt-2 text-center text-xs text-ink-3">Demo answers</p>}
        </div>
      </footer>
    </div>
  )
}

function Welcome({ wake, tries, onRetry, onPick }: { wake: string; tries: number; onRetry: () => void; onPick: (q: string) => void }) {
  return (
    <div className="ask-rise my-auto flex flex-col gap-6 py-6">
      <div>
        <h1 className="text-[28px] font-normal leading-[34px] text-ink sm:text-[32px] sm:leading-[38px]">Ask about the job</h1>
        <p className="mt-2 max-w-[52ch] text-md text-ink-2">Where things are, what was decided, what needs attention.</p>
      </div>
      {wake === 'waking' && (
        <div className="flex flex-col gap-2" role="status">
          <p className="text-md text-ink-2">Waking up the site memory…</p>
          <p className="text-sm text-ink-3">{tries > 2 ? 'The first start can take a minute.' : ''}</p>
          <div className="ask-working h-0.5 w-full max-w-[240px] overflow-hidden rounded-full bg-raised" aria-hidden>
            <span className="block h-full w-1/3 rounded-full bg-ink-3" />
          </div>
        </div>
      )}
      {wake === 'down' && (
        <div className="flex flex-col items-start gap-3" role="alert">
          <p className="text-md text-ink">Can’t reach the site memory.</p>
          <button type="button" onClick={onRetry} className="inline-flex h-11 items-center rounded-control border border-line bg-raised px-4 text-base text-ink shadow-hl">
            Try again
          </button>
        </div>
      )}
      {wake === 'ready' && (
        <ul className="flex flex-wrap gap-2" aria-label="Try asking">
          {STARTERS.map((q) => (
            <li key={q}>
              <button
                type="button"
                onClick={() => onPick(q)}
                className="inline-flex h-11 items-center rounded-control border border-line bg-surface px-4 text-left text-base text-ink shadow-sm transition-[border-color] duration-1 ease-out hover:border-line-strong active:scale-[0.98]"
              >
                {q}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

/** The Strata mark, same drawing as the console toolbar. */
export function Mark({ size = 18 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 18 18" aria-hidden>
      <circle cx="5.5" cy="12.5" r="3.6" fill="none" stroke="var(--planned)" strokeWidth="1.5" />
      <path d="M8.3 9.7l2.6-2.6" stroke="var(--conflict)" strokeWidth="1.4" strokeLinecap="round" strokeDasharray="1.6 1.6" />
      <circle cx="13" cy="5" r="2.8" fill="var(--ink)" />
    </svg>
  )
}
