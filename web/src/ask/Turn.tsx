// One turn of the thread: what was asked, the answer, one compact proof row, follow-ups.
// Everything else (confidence, steps, feedback) sits behind a single Details toggle.
import { ArrowCounterClockwise, CaretDown, Microphone, SpeakerHigh, Stop } from '@phosphor-icons/react'
import { Fragment, useState } from 'react'
import { evidenceFileUrl } from '../api/client'
import { cx } from '../design/primitives'
import type { Status } from '../types'
import ProofStrip, { groupEvidence, type Group } from './Proof'
import type { AskSource, ConvEnvelope } from './askApi'

export interface TurnInput {
  text?: string
  imageUrl?: string | null
  hadImage?: boolean
  audioSeconds?: number | null
  /** a reply to a draft card or a chip, shown smaller */
  quiet?: boolean
}

export interface Turn {
  id: string
  at: number
  input: TurnInput
  state: 'pending' | 'done' | 'error'
  env?: ConvEnvelope
  source?: AskSource
  error?: string
  feedback?: 'right' | 'wrong'
  draftDone?: 'confirmed' | 'cancelled'
}

let focusHandler: ((id: string) => void) | null = null
/** Set by AskPanel so cited tags can focus the console's plan or graph. */
export const setFocusHandler = (f: ((id: string) => void) | null) => {
  focusHandler = f
}
const focusEntity = (id: string) => focusHandler?.(id)

const ID = /\b((?:CH|GEN|TX|SWGR|SWBD|ATS|CRAH|PDU|UPS|BATT|BUS|P|PO|DEL|SUB|A|L\d|SITE|WH|RFI)-[A-Z0-9][A-Z0-9-]*)\b/g

/** Tags, rooms and record ids in mono, the way they appear on drawings and tags. */
export function Ids({ text, onEntity }: { text: string; onEntity?: (tag: string) => string | null }) {
  const parts = text.split(ID)
  return (
    <>
      {parts.map((p, i) =>
        i % 2 && onEntity?.(p) ? (
          <button
            key={i}
            type="button"
            onClick={() => onEntity(p) && focusEntity(onEntity(p)!)}
            className="whitespace-nowrap rounded-tag font-mono text-[0.88em] underline decoration-[var(--line-strong)] underline-offset-4 hover:decoration-[var(--ink)]"
            title={`Show ${p} in the console`}
          >
            {p}
          </button>
        ) : i % 2 ? (
          <span key={i} className="whitespace-nowrap font-mono text-[0.88em]">
            {p}
          </span>
        ) : (
          <Fragment key={i}>{p}</Fragment>
        ),
      )}
    </>
  )
}

const VERDICT: Record<Status, string> = {
  ok: 'Checked',
  needs_human: 'Needs a person',
  no_match: 'Not found',
  error: 'Failed',
}

export default function TurnView({
  turn,
  pid,
  latest,
  speaking,
  onSpeak,
  onStop,
  onRetry,
  onFollow,
  onDraft,
  onFeedback,
  focusable = false,
  compact = false,
}: {
  focusable?: boolean
  compact?: boolean
  turn: Turn
  pid: string
  latest: boolean
  speaking: boolean
  onSpeak: () => void
  onStop: () => void
  onRetry: () => void
  onFollow: (q: string) => void
  onDraft: (yes: boolean) => void
  onFeedback: (f: 'right' | 'wrong') => void
}) {
  const env = turn.env
  const a = env?.answer
  const [details, setDetails] = useState(false)
  const groups = a && env ? groupEvidence(a.citations, env.evidence) : []
  const text = a?.text ?? env?.summary ?? ''
  const resolve = focusable && env ? (tag: string) => env.entities.find((e) => e.tag === tag || e.label === tag || e.id.endsWith(`:${tag}`))?.id ?? null : undefined
  const [lead, rest] = splitLead(text)
  const hq = env?.needs_human && env.human_question && !a?.draft_capture && !norm(text).includes(norm(env.human_question)) ? env.human_question : null

  return (
    <article className="ask-rise flex flex-col gap-4" aria-busy={turn.state === 'pending'}>
      <Asked turn={turn} />

      {turn.state === 'pending' && (
        <div className="flex flex-col gap-3" role="status">
          <p className="text-md text-ink-2">{turn.input.audioSeconds ? 'Listening…' : turn.input.imageUrl ? 'Reading the photo…' : 'Checking…'}</p>
          <div className="ask-working h-0.5 w-full max-w-[240px] overflow-hidden rounded-full bg-raised" aria-hidden>
            <span className="block h-full w-1/3 rounded-full bg-ink-3" />
          </div>
        </div>
      )}

      {turn.state === 'error' && (
        <div className="flex flex-col items-start gap-3" role="alert">
          <p className="text-md text-ink">{turn.error ?? 'No answer came back.'}</p>
          <button type="button" onClick={onRetry} className="inline-flex h-11 items-center gap-2 rounded-control border border-line bg-raised px-4 text-base text-ink shadow-hl">
            <ArrowCounterClockwise size={18} /> Try again
          </button>
        </div>
      )}

      {turn.state === 'done' && env && (
        <>
          {!a?.draft_capture && <Lead text={lead} big={latest && !compact} onEntity={resolve} />}

          {hq && (
            <p className="text-md text-ink" role="note">
              <span className="text-conflict">Check with a person: </span>
              <Ids text={hq} />
            </p>
          )}

          {a?.draft_capture && <DraftCard draft={a.draft_capture} done={turn.draftDone} live={latest} onDraft={onDraft} />}

          <div className="-ml-2 flex min-h-11 items-center gap-1">
            <button
              type="button"
              onClick={() => setDetails((d) => !d)}
              aria-expanded={details}
              className="inline-flex h-11 items-center gap-2 rounded-control px-2 text-sm text-ink-2 transition-[background-color,color] duration-1 ease-out hover:bg-raised hover:text-ink"
            >
              {groups.length > 0 && <Thumbs pid={pid} groups={groups} />}
              Details
              <CaretDown size={14} className={cx('transition-transform duration-2 ease-out', details && 'rotate-180')} />
            </button>
            {a?.spoken && (
              <button
                type="button"
                onClick={speaking ? onStop : onSpeak}
                aria-label={speaking ? 'Stop reading' : 'Read aloud'}
                className="inline-flex h-11 w-11 items-center justify-center rounded-control text-ink-2 transition-[background-color,color] duration-1 ease-out hover:bg-raised hover:text-ink"
              >
                {speaking ? <Stop size={18} weight="fill" /> : <SpeakerHigh size={20} />}
              </button>
            )}
          </div>

          {details && (
            <div className="flex flex-col gap-4">
              {rest && (
                <p className="max-w-[68ch] text-md text-ink-2">
                  <Ids text={rest} onEntity={resolve} />
                </p>
              )}
              {groups.length > 0 && (
                <div className="flex flex-col gap-2">
                  <p className="text-sm text-ink-3">{sourceSummary(groups)}</p>
                  <ProofStrip pid={pid} groups={groups} label="Sources" narrow={compact} />
                </div>
              )}
              <Details env={env} source={turn.source} feedback={turn.feedback} onFeedback={onFeedback} />
            </div>
          )}

          {latest && a?.follow_ups && a.follow_ups.length > 0 && !a.draft_capture && (
            <ul className="flex flex-wrap gap-2" aria-label="Suggested follow-ups">
              {a.follow_ups.slice(0, 3).map((f) => (
                <li key={f}>
                  <button
                    type="button"
                    onClick={() => onFollow(f)}
                    className="inline-flex h-11 items-center rounded-control border border-line bg-surface px-4 text-base text-ink shadow-sm transition-[border-color,background-color] duration-1 ease-out hover:border-line-strong active:scale-[0.98]"
                  >
                    <span>
                      <Ids text={f} />
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </article>
  )
}

const norm = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim()

function Asked({ turn }: { turn: Turn }) {
  const q = turn.env?.answer?.question || turn.input.text || ''
  const heard = !!turn.input.audioSeconds
  return (
    <div className="flex items-start gap-3">
      {turn.input.imageUrl && <img src={turn.input.imageUrl} alt="Your photo" className="h-12 w-12 shrink-0 rounded-control border border-line object-cover" />}
      <p className={cx('min-w-0 flex-1 text-ink-2', turn.input.quiet ? 'text-sm' : 'text-md')}>
        {heard && <Microphone size={16} className="-mt-0.5 mr-1.5 inline text-ink-3" aria-label="Asked by voice" />}
        {q ? <Ids text={q} /> : heard ? 'Voice question' : turn.input.hadImage || turn.input.imageUrl ? 'Photo' : ''}
      </p>
    </div>
  )
}

function splitLead(text: string): [string, string] {
  const m = text.match(/^(.+?[.?!])(\s+)(.*)$/s)
  return m && m[1].length <= 200 ? [m[1], m[3]] : [text, '']
}

/** The answer you can read at arm's length. Everything else is under Details. */
function Lead({ text, big, onEntity }: { text: string; big: boolean; onEntity?: (tag: string) => string | null }) {
  return (
    <p className={cx('text-ink', big && text.length <= 90 ? 'text-[24px] font-medium leading-[30px] sm:text-[28px] sm:leading-[34px]' : big ? 'text-[20px] font-medium leading-[28px] sm:text-[22px] sm:leading-[30px]' : 'text-lg font-medium')}>
      <Ids text={text} onEntity={onEntity} />
    </p>
  )
}

const KIND: Record<string, [string, string]> = {
  csv: ['record', 'records'],
  image: ['photo', 'photos'],
  video: ['video frame', 'video frames'],
  audio: ['voice note', 'voice notes'],
  svg: ['drawing', 'drawings'],
}

function sourceSummary(groups: Group[]) {
  const counts = new Map<string, number>()
  for (const g of groups) counts.set(g.kind, (counts.get(g.kind) ?? 0) + 1)
  const order = ['image', 'audio', 'video', 'csv', 'svg']
  return [...counts.entries()]
    .sort((a, b) => order.indexOf(a[0]) - order.indexOf(b[0]))
    .map(([k, n]) => `${n} ${(KIND[k] ?? ['source', 'sources'])[n === 1 ? 0 : 1]}`)
    .join(', ')
}

function Thumbs({ pid, groups }: { pid: string; groups: Group[] }) {
  const imgs = groups.filter((g) => g.kind === 'image').slice(0, 3)
  if (!imgs.length) return null
  return (
    <span className="flex shrink-0 -space-x-2" aria-hidden>
      {imgs.map((g) => (
        <img key={g.key} src={evidenceFileUrl(pid, g.items[0])} alt="" className="h-7 w-7 rounded-tag border-2 border-[var(--bg)] object-cover" loading="lazy" />
      ))}
    </span>
  )
}

function DraftCard({ draft, done, live, onDraft }: { draft: NonNullable<NonNullable<ConvEnvelope['answer']>['draft_capture']>; done?: 'confirmed' | 'cancelled'; live: boolean; onDraft: (yes: boolean) => void }) {
  return (
    <section className="rounded-card border border-line-strong bg-surface p-4 shadow-sm" aria-label="Capture to confirm">
      <p className="text-lg font-medium text-ink">Log this?</p>
      <p className="mt-2 text-md text-ink-2">
        <Ids text={draft.note ?? ''} />
      </p>
      {done ? (
        <p className="mt-3 text-sm text-ink-2">{done === 'confirmed' ? 'Logged' : 'Not logged'}</p>
      ) : (
        <div className="mt-4 flex gap-2">
          <button type="button" disabled={!live} onClick={() => onDraft(true)} className="inline-flex h-12 flex-1 items-center justify-center rounded-control bg-ink px-4 text-base font-medium text-bg disabled:opacity-40 sm:flex-none">
            Confirm
          </button>
          <button type="button" disabled={!live} onClick={() => onDraft(false)} className="inline-flex h-12 flex-1 items-center justify-center rounded-control border border-line px-4 text-base text-ink disabled:opacity-40 sm:flex-none">
            Cancel
          </button>
        </div>
      )}
    </section>
  )
}

function Details({ env, source, feedback, onFeedback }: { env: ConvEnvelope; source?: AskSource; feedback?: 'right' | 'wrong'; onFeedback: (f: 'right' | 'wrong') => void }) {
  const a = env.answer
  const b = 'inline-flex h-11 items-center rounded-control border border-line px-4 text-sm text-ink hover:border-line-strong transition-[border-color] duration-1 ease-out'
  return (
    <div className="flex flex-col gap-3 rounded-card border border-line p-4 text-sm">
      <p className="text-ink-2">
        <span className={env.status === 'ok' ? 'text-positive' : env.status === 'no_match' ? 'text-ink-2' : 'text-conflict'}>{VERDICT[env.status]}</span>
        <span className="font-mono tnum text-ink-3">
          {'  '}
          {Math.round(env.confidence * 100)}% sure, {(env.telemetry.latency_ms / 1000).toFixed(1)} s
        </span>
      </p>
      {a && a.steps.length > 0 && (
        <ol className="flex flex-col gap-2">
          {a.steps.map((s, i) => (
            <li key={i}>
              <span className="font-mono text-ink">{s.tool}</span>
              <span className="ml-2 text-xs text-ink-3">{s.status.replace('_', ' ')}</span>
              <p className="text-ink-2">
                <Ids text={s.summary} />
              </p>
            </li>
          ))}
        </ol>
      )}
      <p className="text-xs text-ink-3">
        {a?.grounded ? 'Every fact above is in the records.' : 'Some facts could not be matched to a record.'}
        {source === 'demo' && ' Demo answer.'}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        {feedback ? (
          <span className="text-ink-2">{feedback === 'right' ? 'Thanks' : 'Thanks. Say what is wrong and ask again.'}</span>
        ) : (
          <>
            <span className="mr-1 text-ink-3">Right?</span>
            <button type="button" className={b} onClick={() => onFeedback('right')}>
              Yes
            </button>
            <button type="button" className={b} onClick={() => onFeedback('wrong')}>
              No
            </button>
          </>
        )}
      </div>
    </div>
  )
}
