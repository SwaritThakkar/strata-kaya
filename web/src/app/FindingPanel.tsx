// Finding detail: records vs site vs decision as one comparison, the evidence itself, and drafts.
import { X } from '@phosphor-icons/react'
import { useMemo, useState } from 'react'
import { Button, cx, Details, IconButton } from '../design/primitives'
import type { Claim, DraftAction, Evidence, Finding } from '../types'
import EvidenceView from './Evidence'
import { CODE_LABEL } from './model'
import { Glyph } from './SheetHeader'
import { selectedGroupOf, useConsole } from './store'
import { simLabel } from './time'

const HIDDEN_KEYS = new Set(['t_start', 't_end', 'state', 'frame_ts'])

export default function FindingPanel({ preview, closable = true }: { preview?: React.ReactNode; closable?: boolean }) {
  const group = useConsole(selectedGroupOf)
  const detail = useConsole((s) => s.detail)
  const snapEvidence = useConsole((s) => s.evidence)
  const snapActions = useConsole((s) => s.actions)
  const project = useConsole((s) => s.project)
  const resolving = useConsole((s) => s.resolving)

  const f: Finding | null = (detail?.findings[0] && detail.findings[0].id === group?.lead.id ? detail.findings[0] : null) ?? group?.lead ?? null
  const evidence = useMemo(() => {
    const m: Record<string, Evidence> = { ...snapEvidence }
    for (const e of detail?.evidence ?? []) m[e.id] = e
    return m
  }, [snapEvidence, detail])
  const actions: DraftAction[] = useMemo(() => {
    if (!f) return []
    const m: Record<string, DraftAction> = { ...snapActions }
    for (const a of detail?.actions ?? []) m[a.id] = a
    return f.action_ids.map((id) => m[id]).filter(Boolean)
  }, [f, snapActions, detail])

  if (!f || !project) return null
  const tz = project.timezone ?? 'UTC'

  const plain = firstSentence(f.explanation)
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex items-start gap-3 px-5 pb-3 pt-4">
        <div className="min-w-0 flex-1">
          {(f.resolved || (f.severity === 'critical' && !f.resolved)) && (
            <div className={cx('text-sm', f.resolved ? 'text-positive' : 'text-conflict')}>{f.resolved ? 'Resolved' : 'Critical'}</div>
          )}
          <h2 className="mt-0.5 text-lg font-medium">{f.title}</h2>
          {plain !== f.title && <p className="mt-1 text-base text-ink-2">{plain}</p>}
        </div>
        {closable && (
          <IconButton label="Close (Esc)" onClick={() => useConsole.getState().selectGroup(null)}>
            <X size={16} />
          </IconButton>
        )}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-5 pb-8">
        {f.needs_human && f.human_question && (
          <div className="mb-4 rounded-card border border-line bg-raised px-4 py-3">
            <div className="text-sm font-medium text-ink">Question for you</div>
            <p className="mt-1 text-sm text-ink-2">{f.human_question}</p>
          </div>
        )}

        {preview && <div className="h-64 overflow-hidden rounded-card border border-line">{preview}</div>}

        <Comparison f={f} />

        <EvidenceSection f={f} evidence={evidence} pid={project.id} tabs={false} />

        {actions.length > 0 && !f.resolved && (
          <section className="mt-6">
            <h3 className="text-sm font-medium text-ink">Next step</h3>
            <p className="mt-0.5 text-sm text-ink-3">Nothing is sent until you approve</p>
            <ul className="mt-3 flex flex-col gap-3">
              {actions.map((a, i) => (
                <li key={a.id} className="rounded-card border border-line p-4">
                  <div className="text-base text-ink">{a.title}</div>
                  <p className="mt-1 text-sm text-ink-2">{a.body}</p>
                  <div className="mt-3 flex gap-2">
                    <Button size="sm" variant={i === 0 ? 'primary' : 'secondary'} disabled={resolving === f.id} onClick={() => void useConsole.getState().resolve(f.id, `approved:${a.kind}`)}>
                      Approve
                    </Button>
                    <Button size="sm" variant="ghost" disabled={resolving === f.id} onClick={() => void useConsole.getState().resolve(f.id, `dismissed:${a.kind}`)}>
                      Dismiss
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          </section>
        )}

        <Details className="mt-6">
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
            <dt className="text-ink-3">Type</dt>
            <dd className="text-ink">{CODE_LABEL[f.code]}</dd>
            <dt className="text-ink-3">Confidence</dt>
            <dd className="font-mono tnum text-ink">{Math.round(f.confidence * 100)}%</dd>
            <dt className="text-ink-3">Found</dt>
            <dd className="font-mono tnum text-ink">{simLabel(f.detected_at, project.sim_start, tz)}</dd>
            {group && group.all.length > 1 && (
              <>
                <dt className="text-ink-3">Readings</dt>
                <dd className="font-mono tnum text-ink">{group.all.length}</dd>
              </>
            )}
            <dt className="text-ink-3">Id</dt>
            <dd className="font-mono text-xs text-ink-2">{f.id}</dd>
          </dl>
          {plain !== f.explanation && <p className="mt-3 text-sm text-ink-2">{f.explanation}</p>}
          <ClaimSummaries f={f} />
          <SpecTable f={f} evidence={evidence} />
          {f.candidates.length > 0 && (
            <section className="mt-5">
              <h3 className="text-sm font-medium text-ink">Could be</h3>
              <ul className="mt-2 flex flex-col gap-2">
                {f.candidates.slice(0, 4).map((c) => (
                  <li key={c.entity.id} className="flex items-center gap-3 text-sm">
                    <span className="w-28 shrink-0 font-mono text-ink">{c.entity.tag ?? c.entity.label}</span>
                    <span className="h-1 flex-1 rounded-full bg-raised">
                      <span className="block h-1 rounded-full bg-ink-3" style={{ width: `${Math.round(c.score * 100)}%` }} />
                    </span>
                    <span className="w-10 text-right font-mono text-xs tnum text-ink-3">{c.score.toFixed(2)}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}
          <EvidenceSection f={f} evidence={evidence} pid={project.id} tabs title="All sources" />
          <Button className="mt-5" size="sm" variant="secondary" onClick={() => useConsole.getState().setPanel('json')}>
            Show the raw answer Amber gets
          </Button>
        </Details>
      </div>
    </div>
  )
}

const firstSentence = (t: string) => {
  const s = t.replace(/\s*\([^)]*\)/g, '').split(/(?<=\.)\s/)[0]
  return s.length > 160 ? `${s.slice(0, 157)}…` : s
}

function ClaimSummaries({ f }: { f: Finding }) {
  const cols = ([
    ['planned', f.expected],
    ['observed', f.observed],
    ['decision', f.decision],
  ] as const).filter(([, c]) => !!c)
  return (
    <ul className="mt-3 flex flex-col gap-2">
      {cols.map(([kind, c]) => (
        <li key={kind} className="flex gap-3 text-sm text-ink-2">
          <Glyph kind={kind} className="mt-1 shrink-0" />
          <span>{c!.summary}</span>
        </li>
      ))}
    </ul>
  )
}

const fmt = (v: unknown) => (v === null || v === undefined || v === '' ? null : typeof v === 'object' ? JSON.stringify(v) : String(v))

function Comparison({ f }: { f: Finding }) {
  const cols = ([
    ['Records', 'planned', f.expected],
    ['Site', 'observed', f.observed],
    ['Decision', 'decision', f.decision],
  ] as const).filter(([, , c]) => !!c) as [string, 'planned' | 'observed' | 'decision', Claim][]
  if (!cols.length) return null
  const keys = [...new Set(cols.flatMap(([, , c]) => Object.keys(c.values)))].filter((k) => !HIDDEN_KEYS.has(k))
  const rec = f.expected?.values ?? {}
  return (
    <section className="mt-5">
      {keys.length > 0 && (
        <table className="w-full table-fixed border-collapse text-sm">
          <thead>
            <tr className="text-left text-ink-2">
              <th className="w-24 pb-2 font-normal" />
              {cols.map(([name, kind]) => (
                <th key={name} className="pb-2 font-normal">
                  <span className="flex items-center gap-2">
                    <Glyph kind={kind} />
                    {name}
                  </span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {keys.map((k) => (
              <tr key={k} className="border-t border-line align-top">
                <td className="py-2 pr-2 text-ink-3">{k.replace(/_/g, ' ')}</td>
                {cols.map(([name, kind, c]) => {
                  const v = fmt(c.values[k])
                  const differs = kind !== 'planned' && v !== null && fmt(rec[k]) !== null && fmt(rec[k]) !== v
                  return (
                    <td key={name} className={cx('break-words py-2 pr-2 font-mono text-xs', v === null ? 'text-ink-3' : differs && kind === 'observed' ? 'text-conflict' : 'text-ink')}>
                      {v ?? '—'}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}

function EvidenceSection({ f, evidence, pid, tabs, title = 'Evidence' }: { f: Finding; evidence: Record<string, Evidence>; pid: string; tabs: boolean; title?: string }) {
  // one entry per source file; the cited regions on that file travel with it
  const sources = useMemo(() => {
    const ids = [...(f.observed?.evidence_ids ?? []), ...(f.decision?.evidence_ids ?? []), ...(f.expected?.evidence_ids ?? [])]
    const bySource = new Map<string, Evidence[]>()
    for (const id of ids) {
      const e = evidence[id]
      if (!e) continue
      bySource.set(e.source, [...(bySource.get(e.source) ?? []), e])
    }
    const all = [...bySource.entries()].map(([source, evs]) => ({ source, evs }))
    // the summary shows the one source a person can look at; Details has the rest
    return tabs ? all : all.filter((x) => ['image', 'audio', 'video'].includes(x.evs[0].source_kind)).slice(0, 1)
  }, [f, evidence, tabs])
  const [pick, setPick] = useState<string | null>(null)
  const current = sources.find((s) => s.source === pick) ?? sources[0]
  if (!current) return null
  return (
    <section className="mt-6">
      <h3 className="text-sm font-medium text-ink">{title}</h3>
      {sources.length > 1 && (
        <div role="tablist" aria-label="Evidence source" className="mt-2 flex flex-wrap gap-1">
          {sources.map((s) => (
            <button
              key={s.source}
              role="tab"
              aria-selected={s === current}
              onClick={() => setPick(s.source)}
              className={cx(
                'h-7 max-w-full truncate rounded-tag px-2 font-mono text-xs transition-colors duration-1 ease-out',
                s === current ? 'bg-raised text-ink shadow-hl' : 'text-ink-3 hover:text-ink',
              )}
              title={s.source}
            >
              {s.source.split('/').pop()}
            </button>
          ))}
        </div>
      )}
      <div className="mt-3">
        <EvidenceView key={current.source} pid={pid} evidence={current.evs} excerpts={tabs} />
      </div>
    </section>
  )
}

const norm = (v: unknown) => String(v ?? '').toLowerCase().replace(/[^a-z0-9.]/g, '')

/** What the records say about the item next to what was read on site, one row per field. */
function SpecTable({ f, evidence }: { f: Finding; evidence: Record<string, Evidence> }) {
  const nodes = useConsole((s) => s.nodes)
  const subject = f.subject?.id ? nodes.find((n) => n.id === f.subject!.id) : undefined
  const rows = useMemo(() => {
    const read = new Map<string, string>()
    for (const id of [...(f.observed?.evidence_ids ?? [])]) {
      const ex = evidence[id]?.excerpt
      const m = ex ? /^([a-z_ ]{2,24}):\s*(.+)$/i.exec(ex) : null
      if (m && !read.has(m[1].toLowerCase())) read.set(m[1].toLowerCase().trim(), m[2].trim())
    }
    if (!read.size) return []
    const p = (subject?.props ?? {}) as Record<string, unknown>
    const attrs = (p.attributes ?? {}) as Record<string, unknown>
    const rec = (k: string): unknown => {
      if (k === 'tag') return p.tag
      if (k === 'manufacturer' || k === 'make') return p.manufacturer
      if (k === 'model') return p.model
      if (k === 'equipment_type' || k === 'type') return p.type
      const hit = Object.entries(attrs).find(([ak]) => ak.toLowerCase().startsWith(k) || k.startsWith(ak.toLowerCase()))
      return hit?.[1]
    }
    return [...read.entries()].map(([k, site]) => {
      const r = rec(k)
      const records = r === undefined || r === null ? null : String(r)
      const differs = records !== null && !norm(site).includes(norm(records)) && !norm(records).includes(norm(site))
      return { k, records, site, differs }
    })
  }, [f, evidence, subject])
  if (!rows.length) return null
  return (
    <section className="mt-6">
      <h3 className="text-sm font-medium text-ink">Records against the nameplate</h3>
      <table className="mt-2 w-full table-fixed border-collapse text-sm">
        <thead>
          <tr className="text-left text-ink-3">
            <th className="w-28 pb-1 font-normal" />
            <th className="pb-1 font-normal">Records</th>
            <th className="pb-1 font-normal">Read on site</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.k} className="border-t border-line align-top">
              <td className="py-1.5 pr-2 text-ink-3">{r.k.replace(/_/g, ' ')}</td>
              <td className="break-words py-1.5 pr-2 font-mono text-xs text-ink">{r.records ?? '—'}</td>
              <td className={cx('break-words py-1.5 font-mono text-xs', r.differs ? 'text-conflict' : 'text-ink')}>{r.site}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}
