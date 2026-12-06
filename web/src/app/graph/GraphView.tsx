// The knowledge graph itself: every record, capture, decision and finding Strata holds for the
// project, as of the time on the scrubber. Pick anything to see its neighbourhood and the facts
// behind it; everything else steps back.
import { MagnifyingGlass, X } from '@phosphor-icons/react'
import { useEffect, useMemo, useRef, useState } from 'react'
import Sigma from 'sigma'
import { sdfCircle, sdfDiamond, sdfSquare, sdfTriangle } from 'sigma/rendering'
import { api } from '../../api/client'
import { cx, IconButton } from '../../design/primitives'
import { useResolvedTheme } from '../../design/theme'
import { DUR, mix, prefersReducedMotion, readColors, type Colors } from '../../design/tokens'
import type { Envelope } from '../../types'
import { useConsole } from '../store'
import TimeScrubber from '../Timeline'
import { buildKGraph, KIND_LABEL, KIND_SHAPE, neighbourhood, type KGraph, type Kind } from './build'
import Facts from './Facts'

const levelName = (id: string) => (/^L\d+$/.test(id) ? `Level ${id.slice(1)}` : id === 'SITE' ? 'Site' : id === 'WH' ? 'Warehouse' : id)

let fullCache: { pid: string; env: Envelope } | null = null

const DEFAULT_HIDDEN: Kind[] = ['activity']

export default function GraphView() {
  const project = useConsole((s) => s.project)
  const end = useConsole((s) => s.end)
  const nodesAt = useConsole((s) => s.nodes)
  const edgesAt = useConsole((s) => s.edges)
  const findingsAt = useConsole((s) => s.findings)
  const focus = useConsole((s) => s.graphFocus)
  const theme = useResolvedTheme()
  const colors = useMemo<Colors>(() => readColors(), [theme]) // eslint-disable-line react-hooks/exhaustive-deps

  const [full, setFull] = useState<Envelope | null>(fullCache?.env ?? null)
  const [hidden, setHidden] = useState<Set<Kind>>(new Set(DEFAULT_HIDDEN))
  const [hover, setHover] = useState<string | null>(null)
  const hostRef = useRef<HTMLDivElement>(null)
  const sig = useRef<Sigma | null>(null)
  const overlayRef = useRef<SVGSVGElement>(null)
  // superseded edges are drawn dashed in an overlay; sigma draws the rest
  const dashed = useRef<{ src: string; dst: string; color: string; opacity: number }[]>([])
  const paintDashed = () => {
    const s = sig.current
    const ov = overlayRef.current
    if (!s || !ov || !kg) return
    const g = kg.graph
    ov.innerHTML = dashed.current
      .map((d) => {
        const a = s.graphToViewport({ x: g.getNodeAttribute(d.src, 'x'), y: g.getNodeAttribute(d.src, 'y') })
        const b = s.graphToViewport({ x: g.getNodeAttribute(d.dst, 'x'), y: g.getNodeAttribute(d.dst, 'y') })
        return `<line x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}" stroke="${d.color}" stroke-opacity="${d.opacity}" stroke-width="1.5" stroke-dasharray="5 4" />`
      })
      .join('')
  }
  const paintRef = useRef(paintDashed)
  paintRef.current = paintDashed

  // the latest snapshot gives the layout; the scrubbed snapshot gives what exists at that moment
  useEffect(() => {
    if (!project || !end || (fullCache && fullCache.pid === project.id)) return
    void api.snapshot(project.id, end).then((env) => {
      fullCache = { pid: project.id, env }
      setFull(env)
    })
  }, [project, end])

  const kg = useMemo<KGraph | null>(() => (full?.snapshot ? buildKGraph(full.snapshot.nodes, full.snapshot.edges, full.findings) : null), [full])

  const at = useMemo(() => {
    const nodeIds = new Set(nodesAt.map((n) => n.id))
    const edgeIds = new Set(edgesAt.map((e) => e.id))
    const findingIds = new Set(findingsAt.filter((f) => !f.resolved).map((f) => `finding:${f.id}`))
    const superseded = new Set<string>()
    for (const e of edgesAt) {
      if (e.type === 'SUPERSEDES') superseded.add(e.dst)
      if (e.invalidated_by || e.valid_to) superseded.add(e.id)
    }
    return { nodeIds, edgeIds, findingIds, superseded }
  }, [nodesAt, edgesAt, findingsAt])

  const nodeVisible = (id: string, kind: Kind) => !hidden.has(kind) && (kind === 'finding' ? at.findingIds.has(id) : at.nodeIds.has(id))

  const hood = useMemo(() => (kg && focus && kg.nodes.has(focus) ? neighbourhood(kg, focus) : null), [kg, focus])

  // ---------------------------------------------------------------- sigma
  useEffect(() => {
    if (!kg || !hostRef.current) return
    const s = new Sigma(kg.graph, hostRef.current, {
      primitives: {
        nodes: { shapes: [sdfCircle(), sdfSquare(), sdfDiamond(), sdfTriangle()] },
      },
      settings: {
        renderEdgeLabels: false,
        enableCameraRotation: false,
        enableCameraMouseRotation: false,
        itemSizesReference: 'screen',
        zoomDuration: 220,
        minCameraRatio: 0.05,
        maxCameraRatio: 3,
        labelDensity: 1,
        labelGridCellSize: 120,
        labelRenderedSizeThreshold: 0,
        stagePadding: 40,
        gestureTarget: 'graph',
        nodePickingPadding: 6,
        zoomToSizeRatioFunction: () => 1,
      },
      styles: {
        nodes: {
          x: { attribute: 'x' },
          y: { attribute: 'y' },
          shape: { attribute: 'shape', defaultValue: 'circle' },
          size: { attribute: 'size', defaultValue: 5 },
          color: { attribute: 'color', defaultValue: '#888888' },
          opacity: { attribute: 'opacity', defaultValue: 1 },
          zIndex: { attribute: 'z', defaultValue: 0 },
          visibility: { attribute: 'vis', defaultValue: 'visible' },
          label: { attribute: 'label' },
          labelVisibility: { whenState: 'isHovered', then: 'visible', else: { attribute: 'labelVis', defaultValue: 'hidden' } },
          labelColor: { attribute: 'labelColor', defaultValue: '#888888' },
          labelSize: { attribute: 'labelSize', defaultValue: 12 },
          labelFont: 'IBM Plex Mono',
          labelPosition: { attribute: 'labelPos', defaultValue: 'right' },
          backdropVisibility: 'hidden',
          cursor: 'pointer',
        },
        edges: {
          size: { attribute: 'size', defaultValue: 1 },
          color: { attribute: 'color', defaultValue: '#888888' },
          opacity: { attribute: 'opacity', defaultValue: 1 },
          visibility: { attribute: 'vis', defaultValue: 'visible' },
          zIndex: { attribute: 'z', defaultValue: 0 },
        },
        stage: { background: 'transparent' },
      },
    } as never)
    s.on('afterRender', () => paintRef.current())
    s.on('clickNode', ({ node }) => useConsole.getState().setGraphFocus(node))
    s.on('clickStage', () => useConsole.getState().setGraphFocus(null))
    s.on('enterNode', ({ node }) => setHover(node))
    s.on('leaveNode', () => setHover(null))
    sig.current = s
    const ro = new ResizeObserver(() => s.resize(true))
    ro.observe(hostRef.current)
    return () => {
      ro.disconnect()
      s.kill()
      sig.current = null
    }
  }, [kg])

  // ---------------------------------------------------------------- styling per state
  useEffect(() => {
    const s = sig.current
    if (!kg || !s) return
    const c = colors
    const dimNode = mix(c.bg, c['ink-3'], 0.35)
    const g = kg.graph
    const lit = hood ?? (hover ? neighbourhood(kg, hover) : null)
    for (const k of kg.nodes.values()) {
      const vis = nodeVisible(k.id, k.kind)
      const inFocus = !lit || lit.has(k.id)
      const conflictEq = k.kind === 'equipment' && [...(g.hasNode(k.id) ? g.inNeighbors(k.id) : [])].some((n) => kg.nodes.get(n)?.finding && kg.nodes.get(n)?.attention && at.findingIds.has(n))
      let color =
        k.kind === 'level' || k.kind === 'room'
          ? c['ink-2']
          : k.kind === 'capture'
            ? c.ink
            : k.kind === 'decision'
              ? c.decision
              : k.kind === 'finding'
                ? k.attention
                  ? c.conflict
                  : c['ink-3']
                : k.kind === 'equipment'
                  ? conflictEq
                    ? c.conflict
                    : c.planned
                  : mix(c.bg, c.planned, 0.7)
      if (!inFocus) color = dimNode
      const always = k.kind === 'level' || conflictEq
      g.mergeNodeAttributes(k.id, {
        shape: KIND_SHAPE[k.kind],
        color,
        vis: vis ? 'visible' : 'hidden',
        opacity: inFocus ? 1 : 0.3,
        z: inFocus ? (k.kind === 'finding' ? 3 : 2) : 0,
        label: k.kind === 'level' ? levelName(k.label) : k.label,
        labelVis: lit ? (inFocus ? 'visible' : 'hidden') : always ? 'auto' : 'hidden',
        labelColor: k.kind === 'finding' && k.attention ? c.conflict : k.kind === 'level' ? c.ink : inFocus ? c['ink'] : c['ink-3'],
        labelSize: k.kind === 'level' ? 14 : 12,
      })
    }
    dashed.current = []
    for (const e of kg.edges.values()) {
      const vis =
        nodeVisible(e.src, kg.nodes.get(e.src)!.kind) &&
        nodeVisible(e.dst, kg.nodes.get(e.dst)!.kind) &&
        (e.layer === 'conflict' || e.sourceIds.some((id) => at.edgeIds.has(id)))
      const superseded = e.sourceIds.some((id) => at.superseded.has(id))
      const inFocus = !lit || (lit.has(e.src) && lit.has(e.dst))
      const base =
        e.layer === 'conflict' ? c.conflict : e.layer === 'decision' ? c.decision : e.layer === 'observed' ? c['ink-2'] : superseded ? c.planned : c.planned
      if (vis && superseded) dashed.current.push({ src: e.src, dst: e.dst, color: inFocus ? c.decision : c['ink-3'], opacity: lit && !inFocus ? 0.15 : 0.9 })
      g.mergeEdgeAttributes(e.id, {
        vis: vis && !superseded ? 'visible' : 'hidden',
        color: inFocus ? base : mix(c.bg, c['ink-3'], 0.25),
        opacity: lit ? (inFocus ? 0.9 : 0.12) : e.layer === 'conflict' || e.layer === 'decision' ? 0.7 : 0.28,
        size: lit && inFocus ? 1.5 : 1,
        z: inFocus ? 1 : 0,
      })
    }
    s.refresh()
    paintDashed()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [kg, colors, hood, hover, at, hidden])

  // focus: lay the neighbourhood out in two readable columns (records on the left, what the site
  // and people said on the right) around the picked node, then frame it. Clearing puts everything back.
  const home = useMemo(() => {
    const m = new Map<string, { x: number; y: number }>()
    if (kg) kg.graph.forEachNode((id, a) => m.set(id, { x: a.x as number, y: a.y as number }))
    return m
  }, [kg])
  useEffect(() => {
    const s = sig.current
    if (!s || !kg) return
    const g = kg.graph
    const target = new Map(home)
    g.forEachNode((id) => g.setNodeAttribute(id, 'labelPos', 'right'))
    if (hood && focus) {
      const c = home.get(focus)!
      const xs = [...home.values()].map((p) => p.x)
      const unit = (Math.max(...xs) - Math.min(...xs)) / 70
      const left: string[] = []
      const right: string[] = []
      const order: Kind[] = ['finding', 'decision', 'capture', 'level', 'room', 'equipment', 'po', 'submittal', 'delivery', 'activity']
      const sorted = [...hood].filter((id) => id !== focus).sort((a, b) => order.indexOf(kg.nodes.get(a)!.kind) - order.indexOf(kg.nodes.get(b)!.kind))
      for (const id of sorted) (['finding', 'decision', 'capture'].includes(kg.nodes.get(id)!.kind) ? right : left).push(id)
      const place = (ids: string[], x: number) =>
        ids.forEach((id, i) => target.set(id, { x, y: c.y + (i - (ids.length - 1) / 2) * unit * 1.6 }))
      place(left, c.x - unit * 9)
      for (const id of left) g.setNodeAttribute(id, 'labelPos', 'left')
      place(right, c.x + unit * 6)
      target.set(focus, c)
    }
    const from = new Map<string, { x: number; y: number }>()
    g.forEachNode((id, a) => from.set(id, { x: a.x as number, y: a.y as number }))
    const dur = prefersReducedMotion() ? 0 : DUR.panel * 1000 * 1.4
    const t0 = performance.now()
    let raf = 0
    const ease = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2)
    const frame = (now: number) => {
      const k = dur ? Math.min(1, (now - t0) / dur) : 1
      const e = ease(k)
      for (const [id, p] of target) {
        const f = from.get(id)!
        if (f.x === p.x && f.y === p.y) continue
        g.mergeNodeAttributes(id, { x: f.x + (p.x - f.x) * e, y: f.y + (p.y - f.y) * e })
      }
      if (k < 1) raf = requestAnimationFrame(frame)
    }
    raf = requestAnimationFrame(frame)
    // frame the result
    const cam = s.getCamera()
    if (!hood) void cam.animate({ x: 0.5, y: 0.5, ratio: 1, angle: 0 }, { duration: dur, easing: 'cubicInOut' })
    else {
      const pts = [...hood].map((id) => s.graphToFramedGraph(target.get(id)!))
      const px = pts.map((p) => p.x)
      const py = pts.map((p) => p.y)
      const span = Math.max(Math.max(...px) - Math.min(...px) + 0.3, Math.max(...py) - Math.min(...py) + 0.05, 0.08)
      void cam.animate({ x: (Math.max(...px) + Math.min(...px)) / 2 + 0.01, y: (Math.max(...py) + Math.min(...py)) / 2, ratio: Math.min(1, span * 1.45), angle: 0 }, { duration: dur, easing: 'cubicInOut' })
    }
    return () => cancelAnimationFrame(raf)
  }, [hood, kg, focus, home])

  const counts = useMemo(() => {
    const m = {} as Record<Kind, number>
    if (kg) for (const k of kg.nodes.values()) if (k.kind === 'finding' ? at.findingIds.has(k.id) : at.nodeIds.has(k.id)) m[k.kind] = (m[k.kind] ?? 0) + 1
    return m
  }, [kg, at])

  return (
    <div className="flex h-full min-w-0 flex-1">
      <aside className="flex w-[232px] shrink-0 flex-col gap-4 overflow-y-auto border-r border-line p-3">
        <GraphSearch kg={kg} hidden={hidden} />
        <Legend counts={counts} hidden={hidden} onToggle={(k) => setHidden((h) => { const n = new Set(h); if (n.has(k)) n.delete(k); else n.add(k); return n })} />
        <p className="mt-auto px-2 text-xs text-ink-3">Click anything to focus. Esc to reset.</p>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="relative min-h-0 flex-1">
          <div ref={hostRef} className="absolute inset-0" role="img" aria-label="Knowledge graph of the project" />
          <svg ref={overlayRef} className="pointer-events-none absolute inset-0 h-full w-full" aria-hidden />
          {!kg && <div className="absolute inset-0 flex items-center justify-center text-sm text-ink-3">Laying out the graph</div>}
        </div>
        <TimeScrubber />
      </div>
      {kg && focus && kg.nodes.has(focus) && (
        <aside className="flex w-[400px] shrink-0 flex-col border-l border-line bg-surface">
          <Facts kg={kg} id={focus} visible={(id) => { const k = kg.nodes.get(id); return !!k && nodeVisible(id, k.kind) }} superseded={at.superseded} edgeIds={at.edgeIds} />
        </aside>
      )}
    </div>
  )
}

function Legend({ counts, hidden, onToggle }: { counts: Record<Kind, number>; hidden: Set<Kind>; onToggle: (k: Kind) => void }) {
  const kinds: Kind[] = ['level', 'room', 'equipment', 'po', 'submittal', 'delivery', 'activity', 'capture', 'decision', 'finding']
  return (
    <div>
      <ul className="flex flex-col">
        {kinds.map((k) => (
          <li key={k}>
            <button
              aria-pressed={!hidden.has(k)}
              onClick={() => onToggle(k)}
              className={cx('flex h-7 w-full items-center gap-2 rounded-tag px-2 text-sm transition-colors duration-1 ease-out hover:bg-raised', hidden.has(k) ? 'text-ink-3' : 'text-ink')}
            >
              <KindGlyph kind={k} off={hidden.has(k)} />
              <span className="flex-1 text-left">{KIND_LABEL[k]}</span>
              <span className="font-mono text-xs tnum text-ink-3">{counts[k] ?? 0}</span>
            </button>
          </li>
        ))}
      </ul>
      <div className="mt-3 flex flex-col gap-1.5 border-t border-line px-2 pt-3 text-xs text-ink-2">
        <EdgeKey color="var(--planned)" label="Records" />
        <EdgeKey color="var(--ink-2)" label="Seen on site" />
        <EdgeKey color="var(--decision)" label="Decided out loud" />
        <EdgeKey color="var(--decision)" label="Record overridden by a decision" dashed />
      </div>
    </div>
  )
}

function EdgeKey({ color, label, dashed }: { color: string; label: string; dashed?: boolean }) {
  return (
    <span className="flex items-center gap-2">
      <svg width="20" height="6" aria-hidden>
        <line x1="1" y1="3" x2="19" y2="3" stroke={color} strokeWidth="1.5" strokeDasharray={dashed ? '3 2.5' : undefined} />
      </svg>
      {label}
    </span>
  )
}

export function KindGlyph({ kind, off }: { kind: Kind; off?: boolean }) {
  const fill = off
    ? 'none'
    : kind === 'level' || kind === 'room'
      ? 'var(--ink-2)'
      : kind === 'capture'
        ? 'var(--ink)'
        : kind === 'decision'
          ? 'var(--decision)'
          : kind === 'finding'
            ? 'var(--conflict)'
            : 'var(--planned)'
  const stroke = off ? 'var(--ink-3)' : 'none'
  const shape = KIND_SHAPE[kind]
  return (
    <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden>
      {shape === 'circle' && <circle cx="6" cy="6" r={['po', 'submittal', 'delivery', 'activity'].includes(kind) ? 3 : 4.5} fill={fill} stroke={stroke} />}
      {shape === 'square' && <rect x="1.5" y="1.5" width="9" height="9" fill={fill} stroke={stroke} />}
      {shape === 'diamond' && <path d="M6 0.8 11.2 6 6 11.2 0.8 6z" fill={fill} stroke={stroke} />}
      {shape === 'triangle' && <path d="M6 1 11 10.5H1z" fill={fill} stroke={stroke} />}
    </svg>
  )
}

function GraphSearch({ kg, hidden }: { kg: KGraph | null; hidden: Set<Kind> }) {
  const [q, setQ] = useState('')
  const [open, setOpen] = useState(false)
  const [idx, setIdx] = useState(0)
  const focus = useConsole((s) => s.graphFocus)
  const results = useMemo(() => {
    if (!kg || !q.trim()) return []
    const n = q.trim().toLowerCase()
    const rank = (k: { kind: Kind; label: string }) =>
      (k.label.toLowerCase() === n ? 0 : k.label.toLowerCase().startsWith(n) ? 1 : 2) * 10 + (k.kind === 'equipment' ? 0 : k.kind === 'room' ? 1 : k.kind === 'finding' ? 2 : 5)
    return [...kg.nodes.values()]
      .filter((k) => !hidden.has(k.kind) && (k.label.toLowerCase().includes(n) || k.sub.toLowerCase().includes(n)))
      .sort((a, b) => rank(a) - rank(b))
      .slice(0, 8)
  }, [kg, q, hidden])
  const pick = (id: string) => {
    useConsole.getState().setGraphFocus(id)
    setQ('')
    setOpen(false)
  }
  return (
    <div className="relative">
      <div className="flex h-8 w-full items-center gap-2 rounded-control border border-line bg-surface px-2">
        <MagnifyingGlass size={16} className="text-ink-3" aria-hidden />
        <input
          value={q}
          onChange={(e) => {
            setQ(e.target.value)
            setOpen(true)
            setIdx(0)
          }}
          onKeyDown={(e) => {
            if (e.key === 'ArrowDown') setIdx((i) => Math.min(results.length - 1, i + 1))
            else if (e.key === 'ArrowUp') setIdx((i) => Math.max(0, i - 1))
            else if (e.key === 'Enter' && results[idx]) pick(results[idx].id)
            else if (e.key === 'Escape') setOpen(false)
          }}
          placeholder="Find a tag, room or file"
          aria-label="Find in the graph"
          className="h-full flex-1 bg-transparent text-sm text-ink outline-none placeholder:text-ink-3 focus-visible:outline-none"
        />
        {focus && (
          <IconButton label="Show the whole graph" className="h-6 w-6" onClick={() => useConsole.getState().setGraphFocus(null)}>
            <X size={14} />
          </IconButton>
        )}
      </div>
      {open && results.length > 0 && (
        <ul role="listbox" className="absolute left-0 top-10 z-30 w-80 rounded-card border border-line bg-surface p-1 shadow-float">
          {results.map((r, i) => (
            <li key={r.id} role="option" aria-selected={i === idx}>
              <button onMouseMove={() => setIdx(i)} onClick={() => pick(r.id)} className={cx('flex w-full items-center gap-3 rounded-control px-2 py-1.5 text-left', i === idx && 'bg-raised')}>
                <KindGlyph kind={r.kind} />
                <span className="min-w-0 flex-1 truncate font-mono text-sm text-ink">{r.label}</span>
                <span className="max-w-40 shrink-0 truncate text-xs text-ink-3">{r.sub}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
