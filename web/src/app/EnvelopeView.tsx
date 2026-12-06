// "What Amber sees": the raw Envelope behind the current view, exactly as the API returned it.
import { Copy, X } from '@phosphor-icons/react'
import { useMemo, useState } from 'react'
import { IconButton, Keycap } from '../design/primitives'
import type { Envelope } from '../types'
import { useConsole } from './store'

const MAX_ROWS = 40

/** Long graph arrays make the JSON unreadable; keep the first rows and say how many were left out. */
function trimmed(env: Envelope) {
  const cut = <T,>(xs: T[] | undefined | null) => (xs && xs.length > MAX_ROWS ? [...xs.slice(0, MAX_ROWS), `… ${xs.length - MAX_ROWS} more`] : xs)
  return {
    ...env,
    evidence: cut(env.evidence),
    findings: cut(env.findings),
    actions: cut(env.actions),
    timeline: cut(env.timeline),
    snapshot: env.snapshot ? { as_of: env.snapshot.as_of, nodes: cut(env.snapshot.nodes), edges: cut(env.snapshot.edges) } : env.snapshot,
  }
}

export default function EnvelopeView() {
  const detail = useConsole((s) => s.detail)
  const last = useConsole((s) => s.lastEnvelope)
  const env = detail ?? last
  const [copied, setCopied] = useState(false)
  const text = useMemo(() => (env ? JSON.stringify(trimmed(env), null, 2) : ''), [env])

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex items-start gap-3 px-5 pb-3 pt-4">
        <div className="min-w-0 flex-1">
          <h2 className="text-lg font-medium">What Amber sees</h2>
          <p className="mt-1 text-sm text-ink-2">
            The <span className="font-mono">{env?.tool ?? 'envelope'}</span> response behind this view, as the MCP tools return it
          </p>
        </div>
        <IconButton
          label={copied ? 'Copied' : 'Copy JSON'}
          onClick={() => {
            if (!env) return
            void navigator.clipboard.writeText(JSON.stringify(env, null, 2)).then(() => {
              setCopied(true)
              window.setTimeout(() => setCopied(false), 1200)
            })
          }}
        >
          <Copy size={16} />
        </IconButton>
        <IconButton label="Close (J)" onClick={() => useConsole.getState().setPanel(useConsole.getState().selectedGroup ? 'detail' : null)}>
          <X size={16} />
        </IconButton>
      </div>
      {env && (
        <dl className="mx-5 mb-3 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
          <dt className="text-ink-3">Status</dt>
          <dd className="font-mono text-ink">{env.status}</dd>
          <dt className="text-ink-3">Confidence</dt>
          <dd className="font-mono tnum text-ink">{env.confidence.toFixed(2)}</dd>
          <dt className="text-ink-3">Cited sources</dt>
          <dd className="font-mono tnum text-ink">{env.evidence.length}</dd>
          <dt className="text-ink-3">Latency</dt>
          <dd className="font-mono tnum text-ink">{env.telemetry.latency_ms} ms</dd>
        </dl>
      )}
      <pre className="mx-5 mb-5 min-h-0 flex-1 overflow-auto rounded-card border border-line bg-bg-deep p-4 font-mono text-xs leading-5 text-ink-2">
        <Json text={text} />
      </pre>
      <div className="flex items-center gap-2 border-t border-line px-5 py-2 text-xs text-ink-3">
        <Keycap>J</Keycap> toggles this view
      </div>
    </div>
  )
}

function Json({ text }: { text: string }) {
  // keys in ink, strings in secondary, numbers and literals in muted
  const re = /("(?:\\.|[^"\\])*")(\s*:)|("(?:\\.|[^"\\])*")|(-?\b\d+(?:\.\d+)?(?:e[+-]?\d+)?\b|\btrue\b|\bfalse\b|\bnull\b)/g
  const out: React.ReactNode[] = []
  let last = 0
  let i = 0
  for (const m of text.matchAll(re)) {
    if (m.index! > last) out.push(text.slice(last, m.index))
    if (m[1])
      out.push(
        <span key={i++} className="text-ink">
          {m[1]}
        </span>,
        m[2],
      )
    else if (m[3])
      out.push(
        <span key={i++} className="text-ink-2">
          {m[3]}
        </span>,
      )
    else
      out.push(
        <span key={i++} className="text-ink-3">
          {m[4]}
        </span>,
      )
    last = m.index! + m[0].length
  }
  out.push(text.slice(last))
  return <code>{out}</code>
}
