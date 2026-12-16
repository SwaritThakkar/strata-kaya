// The ordered steps for one item, left to right, with the one sentence saying who is blocking whom.
// State is a word and a weight, never a new hue: done reads positive, blocked reads conflict.
import { Check, LockSimple } from '@phosphor-icons/react'
import { useEffect, useState } from 'react'
import { chainOf, ticketsApi } from '../../api/tickets'
import { cx } from '../../design/primitives'
import type { ChainRow, StepRow } from '../../types'
import './tickets.css'
import { who } from './work'

const BAD = new Set(['blocked', 'contradicted', 'not_ready'])
const WORD: Record<string, string> = {
  done: 'Done',
  in_progress: 'In progress',
  not_started: 'Not started',
  blocked: 'Blocked',
  contradicted: 'Contradicted',
  unknown: 'Not seen',
  not_ready: 'Not ready',
  ready_for_signoff: 'Ready to sign',
}

export function useChain(pid: string, tag: string | null | undefined, stamp: unknown) {
  const [chain, setChain] = useState<ChainRow | null>(null)
  useEffect(() => {
    if (!tag) return setChain(null)
    let live = true
    ticketsApi
      .dependencies(pid, { tag })
      .then((env) => live && setChain(env.status === 'ok' ? chainOf(env) ?? null : null))
      .catch(() => live && setChain(null))
    return () => {
      live = false
    }
  }, [pid, tag, stamp])
  return chain
}

export default function StepRibbon({ chain, caption = true }: { chain: ChainRow; caption?: boolean }) {
  const blocker = chain.steps.find((s) => s.state === 'blocked' || s.state === 'contradicted')?.id
  return (
    <section aria-label={`Steps for ${chain.tag}`} className="min-w-0">
      <ol className="ribbon flex min-w-0 gap-1.5 overflow-x-auto pb-1">
        {chain.steps.map((s, i) => (
          <Chip key={s.id} s={s} first={i === 0} blocker={s.id === blocker} />
        ))}
      </ol>
      {caption && <p className="mt-2 text-md text-ink-2">{plainSentence(chain.sentence)}</p>}
    </section>
  )
}

/** The engine sentence, short: the dated step waits on the real blocker (steps merely "not observed" between
 * them are dropped); codes and capture ids go. The full chain is in the ribbon above. */
const plainSentence = (s: string) => {
  const clean = (x: string) => x.replace(/\s*\((cap|obs)_[^)]*\)/g, '').replace(/\b[A-Z_]{6,}:\s*/g, '').trim()
  const parts = s.split(/\s*←\s*/).map(clean)
  if (parts.length <= 2) return parts.join(' waits on ')
  return `${parts[0]} waits on ${parts[parts.length - 1]}`
}

function Chip({ s, blocker }: { s: StepRow; first: boolean; blocker: boolean }) {
  const gate = s.itp === 'gate'
  const done = s.state === 'done'
  const bad = BAD.has(s.state)
  const name = s.label.replace(/^\S+\s/, '')
  const when = s.start ? new Date(`${s.start}T12:00:00Z`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' }) : null
  const sub = [s.cx, s.itp && s.itp !== 'gate' ? (s.itp === 'hold' ? 'Hold point' : 'Witness') : null].filter(Boolean).join(' · ')
  return (
    <li
      title={s.reason ?? undefined}
      className={cx(
        'flex min-w-[112px] shrink-0 flex-col rounded-control border px-2.5 py-2',
        s.state === 'unknown' ? 'border-dashed border-line-strong' : 'border-line',
        done ? 'bg-surface' : 'bg-raised/50',
        blocker && 'ribbon-blocker border-conflict',
      )}
    >
      <span className="flex items-center gap-1.5 text-sm text-ink">
        {gate && <LockSimple size={13} aria-label="Gate: a person signs it off" />}
        {done && <Check size={13} className="text-positive" aria-hidden />}
        <span className="truncate">{name}</span>
      </span>
      <span className={cx('text-xs', bad ? 'text-conflict' : done ? 'text-positive' : 'text-ink-3')}>
        {WORD[s.state] ?? s.state.replace(/_/g, ' ')}
        {when && !done ? ` · ${when}` : ''}
      </span>
      {blocker && <span className="text-xs text-ink-2">{who(s.owner)}</span>}
      {sub && <span className="text-xs text-ink-3">{sub}</span>}
    </li>
  )
}
