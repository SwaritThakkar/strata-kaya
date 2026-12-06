// Side panel for the graph's focus mode: the facts around one entity, grouped by where they
// come from, each with its source one click away.
import { X } from '@phosphor-icons/react'
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, cx, Details, IconButton } from '../../design/primitives'
import type { Evidence } from '../../types'
import EvidenceView from '../Evidence'
import { useConsole } from '../store'
import { simLabel } from '../time'
import { KIND_LABEL, type KEdge, type KGraph } from './build'
import { KindGlyph } from './GraphView'

type Group = 'planned' | 'observed' | 'decision' | 'conflict'
const GROUP_TITLE: Record<Group, string> = {
  conflict: 'Problems',
  decision: 'Decided',
  observed: 'Seen on site',
  planned: 'Records',
}

export default function Facts({
  kg,
  id,
  visible,
  superseded,
  edgeIds,
}: {
  kg: KGraph
  id: string
  visible: (id: string) => boolean
  superseded: Set<string>
  edgeIds: Set<string>
}) {
  const k = kg.nodes.get(id)!
  const evidence = useConsole((s) => s.evidence)
  const project = useConsole((s) => s.project)
  const navigate = useNavigate()
  const [open, setOpen] = useState<string | null>(null)

  const groups = useMemo(() => {
    const out: Record<Group, { e: KEdge; other: string; text: string; over: boolean }[]> = { conflict: [], decision: [], observed: [], planned: [] }
    for (const e of kg.edges.values()) {
      if (e.src !== id && e.dst !== id) continue
      const other = e.src === id ? e.dst : e.src
      if (!visible(other)) continue
      if (e.layer !== 'conflict' && !e.sourceIds.some((x) => edgeIds.has(x))) continue
      const a = kg.nodes.get(e.src)!
      const b = kg.nodes.get(e.dst)!
      const over = e.sourceIds.some((x) => superseded.has(x))
      const text = a.kind === 'finding' ? a.finding!.title : `${a.label} ${e.rel} ${b.label}`
      out[e.layer as Group].push({ e, other, text, over })
    }
    return out
  }, [kg, id, visible, superseded, edgeIds])

  const props = k.node?.props ?? {}
  const spec =
    k.kind === 'equipment'
      ? ([
          ['Type', props.type],
          ['Make', props.manufacturer],
          ['Model', props.model],
          ...Object.entries((props.attributes as Record<string, unknown>) ?? {}).slice(0, 5),
        ].filter(([, v]) => v !== undefined && v !== null && v !== '') as [string, unknown][])
      : []

  const sources = useMemo(() => {
    const m = new Map<string, Evidence[]>()
    for (const g of Object.values(groups))
      for (const { e } of g)
        for (const x of e.evidence) {
          const ev = evidence[x]
          if (ev) m.set(ev.source, [...(m.get(ev.source) ?? []), ev])
        }
    return [...m.entries()]
  }, [groups, evidence])

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex items-start gap-3 px-5 pb-3 pt-4">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2 text-sm text-ink-2">
            <KindGlyph kind={k.kind} />
            {KIND_LABEL[k.kind].replace(/s$/, '')}
          </div>
          <h2 className="mt-1 break-words font-mono text-lg font-medium">{k.kind === 'finding' ? k.finding!.title : k.label}</h2>
          {k.sub && k.kind !== 'finding' && <p className="mt-1 text-sm text-ink-2">{k.sub}</p>}
        </div>
        <IconButton label="Show the whole graph" onClick={() => useConsole.getState().setGraphFocus(null)}>
          <X size={16} />
        </IconButton>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-5 pb-6">
        {k.kind === 'finding' && (
          <div className="mb-4">
            <p className="text-base text-ink-2">{k.finding!.explanation}</p>
            <Button
              className="mt-3"
              size="sm"
              variant="primary"
              onClick={() => {
                const g = useConsole.getState().model.findingToGroup.get(k.finding!.id)
                if (g) useConsole.getState().selectGroup(g.key)
                navigate('/app')
              }}
            >
              Open the finding
            </Button>
          </div>
        )}
        {(['conflict', 'decision', 'observed', 'planned'] as Group[]).map((g) =>
          groups[g].length ? (
            <section key={g} className="mt-4">
              <h3 className={cx('text-sm font-medium', g === 'conflict' ? 'text-conflict' : 'text-ink')}>{GROUP_TITLE[g]}</h3>
              <ul className="mt-1 flex flex-col">
                {groups[g].map(({ e, other, text, over }) => {
                  return (
                    <li key={e.id} className="border-t border-line py-2">
                      <button onClick={() => useConsole.getState().setGraphFocus(other)} className="w-full text-left text-sm text-ink hover:underline">
                        <span className={over ? 'text-ink-3 line-through decoration-[var(--decision)]' : ''}>{text}</span>
                      </button>
                      {over && <div className="text-xs text-decision">Changed by a decision</div>}
                      {g === 'decision' && kg.nodes.get(other)?.node?.valid_from && project && (
                        <div className="font-mono text-xs text-ink-3">{simLabel(kg.nodes.get(other)!.node!.valid_from!, project.sim_start, project.timezone ?? 'UTC')}</div>
                      )}
                    </li>
                  )
                })}
              </ul>
            </section>
          ) : null,
        )}
        <Details className="mt-6">
            {spec.length > 0 && (
          <table className="mb-4 w-full text-sm">
            <tbody>
              {spec.map(([kk, v]) => (
                <tr key={kk} className="border-t border-line">
                  <td className="w-32 py-1.5 text-ink-3">{kk.replace(/_/g, ' ')}</td>
                  <td className="py-1.5 font-mono text-xs text-ink">{String(v)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
          <h3 className="mt-4 text-sm font-medium text-ink">Sources</h3>
          <ul className="mt-1 flex flex-col">
            {sources.map(([src, evs]) => (
              <li key={src} className="border-t border-line py-2">
                <button onClick={() => setOpen(open === src ? null : src)} className="w-full truncate text-left font-mono text-xs text-ink-2 hover:text-ink" title={src}>
                  {src}
                </button>
                {open === src && project && (
                  <div className="mt-2">
                    <EvidenceView pid={project.id} evidence={evs} />
                  </div>
                )}
              </li>
            ))}
          </ul>
          <p className="mt-3 font-mono text-xs text-ink-3">{id}</p>
        </Details>
      </div>
    </div>
  )
}
