import type { Envelope } from './data'

// A compact, real envelope (trimmed for the page, values untouched), tokenised so the
// scroll can type it out with a little syntax colour.

export type Tok = { text: string; cls: 'k' | 's' | 'n' | 'p' | 'b' | 'w' }

export function trimEnvelope(env: Envelope) {
  const f = env.findings?.[0] ?? {}
  const a = env.actions?.[0]
  const ev = (env.evidence ?? []).slice(0, 2).map((e: Envelope) => {
    const loc: Record<string, unknown> = {}
    for (const [k, v] of Object.entries(e.locator ?? {})) if (v != null) loc[k] = v
    return { id: e.id, source: e.source, locator: loc }
  })
  return {
    tool: env.tool,
    status: env.status,
    confidence: env.confidence,
    needs_human: env.needs_human,
    findings: [
      {
        code: f.code,
        severity: f.severity,
        subject: f.subject?.tag ?? f.subject?.label,
        expected: f.expected?.summary,
        decision: f.decision?.summary,
        evidence_ids: [...(f.expected?.evidence_ids ?? []), ...(f.decision?.evidence_ids ?? [])],
      },
    ],
    actions: a ? [{ kind: a.kind, to_role: a.to_role, status: a.status, requires_approval: a.requires_approval }] : [],
    evidence: ev,
    provenance_hash: typeof env.provenance_hash === 'string' ? env.provenance_hash.slice(0, 16) + '…' : undefined,
  }
}

export function envelopeTokens(env: Envelope): Tok[] {
  const out: Tok[] = []
  const push = (text: string, cls: Tok['cls']) => out.push({ text, cls })
  const walk = (v: unknown, ind: string) => {
    if (v === null || v === undefined) return push('null', 'b')
    if (typeof v === 'string') return push(JSON.stringify(v), 's')
    if (typeof v === 'number') return push(String(v), 'n')
    if (typeof v === 'boolean') return push(String(v), 'b')
    if (Array.isArray(v)) {
      if (!v.length) return push('[]', 'p')
      const flat = v.every((x) => typeof x !== 'object')
      push('[', 'p')
      v.forEach((x, i) => {
        if (!flat) push('\n' + ind + '  ', 'w')
        walk(x, ind + '  ')
        if (i < v.length - 1) push(flat ? ', ' : ',', 'p')
      })
      if (!flat) push('\n' + ind, 'w')
      return push(']', 'p')
    }
    const entries = Object.entries(v as Record<string, unknown>).filter(([, x]) => x !== undefined)
    push('{', 'p')
    entries.forEach(([k, x], i) => {
      push('\n' + ind + '  ', 'w')
      push(JSON.stringify(k), 'k')
      push(': ', 'p')
      walk(x, ind + '  ')
      if (i < entries.length - 1) push(',', 'p')
    })
    push('\n' + ind, 'w')
    push('}', 'p')
  }
  walk(trimEnvelope(env), '')
  return out
}

const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')

/** HTML for the first `n` characters, with a caret at the end while typing. */
export function renderTokens(tokens: Tok[], n: number) {
  let left = n
  let html = ''
  let total = 0
  for (const t of tokens) {
    total += t.text.length
    if (left <= 0) continue
    const part = t.text.slice(0, left)
    left -= part.length
    html += t.cls === 'w' ? esc(part) : `<span class="t-${t.cls}">${esc(part)}</span>`
  }
  if (n < total) html += '<span class="t-caret"></span>'
  return html
}
