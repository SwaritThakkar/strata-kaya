// One sheet pane: the level's floor plan, with sigma (WebGL) drawing the marks on top and a
// screen-space overlay for leaders and labels. Positions are drawing coordinates (node.xy).
import Graph from 'graphology'
import { useEffect, useMemo, useRef, useState } from 'react'
import Sigma from 'sigma'
import { DUR, prefersReducedMotion, readColors, type Colors } from '../design/tokens'
import { useResolvedTheme } from '../design/theme'
import { drawingVars, loadDrawing, prepareDrawing } from './drawing'
import { buildScene, type Pane, type Scene, type VNode } from './scene'
import { useConsole } from './store'

const W = 1600
const H = 1100

type Box = { x: number; y: number; width: number; height: number }
type Cam = { x: number; y: number; ratio: number; angle: number }

// camera link between compare panes
const linkSubs = new Set<(state: Cam, from: string) => void>()
let lastLink: Cam | null = null
const broadcast = (state: Cam, from: string) => {
  lastLink = state
  linkSubs.forEach((f) => f(state, from))
}

const easeOut = (t: number) => 1 - Math.pow(1 - t, 3)

export default function Sheet({
  pane,
  linked = false,
  caption,
  compact = false,
  follow,
  level: levelProp,
}: {
  pane: Pane
  linked?: boolean
  caption?: string
  /** a small preview: no zoom controls, interaction off */
  compact?: boolean
  /** show and frame this item instead of the store selection */
  follow?: string | null
  level?: string
}) {
  const project = useConsole((s) => s.project)
  const storeLevel = useConsole((s) => s.level)
  const level = levelProp ?? storeLevel
  const model = useConsole((s) => s.model)
  const layers = useConsole((s) => s.layers)
  const storeSelected = useConsole((s) => s.selectedItem)
  const selected = follow !== undefined ? follow : storeSelected
  const hover = useConsole((s) => s.hoverItem)
  const focusNonce = useConsole((s) => s.focusNonce)
  const theme = useResolvedTheme()

  const hostRef = useRef<HTMLDivElement>(null)
  const compactRef = useRef(compact)
  compactRef.current = compact
  const drawRef = useRef<HTMLDivElement>(null)
  const sigmaRef = useRef<HTMLDivElement>(null)
  const overlayRef = useRef<SVGSVGElement>(null)
  const sig = useRef<Sigma | null>(null)
  const graph = useRef(new Graph())
  const flip = useRef(1)
  const fitRatio = useRef(1)
  const planBox = useRef<Box>({ x: 0, y: 0, width: W, height: H })
  const sceneRef = useRef<Scene | null>(null)
  const idRef = useRef(Math.random().toString(36).slice(2))
  const [zoom, setZoom] = useState<'overview' | 'level' | 'detail'>('level')
  const [drawingReady, setDrawingReady] = useState(0)
  const colors = useMemo<Colors>(() => readColors(), [theme]) // eslint-disable-line react-hooks/exhaustive-deps

  const sheet = project?.levels.find((l) => l.id === level)?.drawing

  // ---------------------------------------------------------------- sigma lifecycle
  useEffect(() => {
    const el = sigmaRef.current!
    const s = new Sigma(graph.current, el, {
      settings: {
        renderLabels: false,
        renderEdgeLabels: false,
        enableCameraRotation: false,
        enableCameraMouseRotation: false,
        itemSizesReference: 'screen',
        autoRescale: false,
        stagePadding: 0,
        zoomDuration: 220,
        minCameraRatio: 0.08,
        maxCameraRatio: 3,
        hideEdgesOnMove: false,
        gestureTarget: 'graph',
        nodePickingPadding: 6,
      },
      styles: {
        nodes: {
          x: { attribute: 'x' },
          y: { attribute: 'y' },
          size: { attribute: 'size', defaultValue: 6 },
          color: { attribute: 'color', defaultValue: '#888888' },
          opacity: { attribute: 'opacity', defaultValue: 1 },
          zIndex: { attribute: 'z', defaultValue: 0 },
          visibility: 'visible',
          labelVisibility: 'hidden',
          backdropVisibility: 'hidden',
          cursor: { when: (a: Record<string, unknown>) => !!a.item, then: 'pointer', else: 'default' },
        },
        stage: { background: 'transparent' },
      },
    } as never)
    s.setCustomBBox({ x: [0, W], y: [0, H] })
    // which way does sigma's y run? store y so the sheet is never upside down
    const a = s.graphToViewport({ x: 0, y: 0 })
    const b = s.graphToViewport({ x: 0, y: 100 })
    flip.current = b.y < a.y ? -1 : 1
    if (flip.current < 0) s.setCustomBBox({ x: [0, W], y: [-H, 0] })
    sig.current = s

    const cam = s.getCamera()
    const onCam = () => {
      paint()
      const r = cam.ratio / fitRatio.current
      setZoom(r > 1.45 ? 'overview' : r < 0.5 ? 'detail' : 'level')
      if (linked && !applyingLink) broadcast(cam.getState() as Cam, idRef.current)
    }
    let applyingLink = false
    const onLink = (state: Cam, from: string) => {
      if (from === idRef.current) return
      applyingLink = true
      cam.setState(state)
      applyingLink = false
    }
    if (linked) linkSubs.add(onLink)
    cam.on('updated', onCam)
    s.on('afterRender', paint)

    s.on('enterNode', ({ node }) => {
      const item = graph.current.getNodeAttribute(node, 'item') as string | null
      if (item) useConsole.getState().setHover(item)
    })
    s.on('leaveNode', () => useConsole.getState().setHover(null))
    s.on('clickNode', ({ node }) => {
      const item = graph.current.getNodeAttribute(node, 'item') as string | null
      if (item) useConsole.getState().selectItem(item)
      else if (node.startsWith('r:')) zoomToRoom(node.slice(2))
    })
    s.on('clickStage', () => {
      if (!compactRef.current) useConsole.getState().selectGroup(null)
    })

    let rt = 0
    const ro = new ResizeObserver(() => {
      s.resize(true)
      s.refresh()
      paint()
      window.clearTimeout(rt)
      rt = window.setTimeout(() => refitRef.current(), 140)
    })
    ro.observe(hostRef.current!)
    return () => {
      ro.disconnect()
      linkSubs.delete(onLink)
      s.kill()
      sig.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const G = (x: number, y: number) => ({ x, y: y * flip.current })

  // ---------------------------------------------------------------- drawing
  useEffect(() => {
    if (!project || !sheet || !drawRef.current) return
    let dead = false
    loadDrawing(project.id, sheet)
      .then((txt) => {
        if (dead || !drawRef.current) return
        const res = prepareDrawing(drawRef.current, txt)
        if (!res) return
        planBox.current = res.box
        fit(false)
        setDrawingReady((n) => n + 1)
      })
      .catch(() => {
        if (drawRef.current) drawRef.current.innerHTML = ''
      })
    return () => {
      dead = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [project?.id, sheet])

  function fitState(box: Box, padPx: number): Cam | null {
    const s = sig.current
    if (!s) return null
    const { width, height } = s.getDimensions()
    if (!width || !height) return null
    const cam = s.getCamera()
    const prev = cam.getState()
    const center = s.graphToFramedGraph(G(box.x + box.width / 2, box.y + box.height / 2))
    const atOne = { x: center.x, y: center.y, ratio: 1, angle: 0 }
    const p0 = s.graphToViewport(G(box.x, box.y), { cameraState: atOne })
    const p1 = s.graphToViewport(G(box.x + box.width, box.y + box.height), { cameraState: atOne })
    const bw = Math.abs(p1.x - p0.x)
    const bh = Math.abs(p1.y - p0.y)
    const ratio = Math.max(bw / Math.max(1, width - padPx * 2), bh / Math.max(1, height - padPx * 2))
    void prev
    return { x: center.x, y: center.y, ratio, angle: 0 }
  }

  function fit(animate: boolean) {
    const st = fitState(planBox.current, 48)
    if (!st || !sig.current) return
    fitRatio.current = st.ratio
    if (linked && pane === 'observed') {
      if (lastLink) sig.current.getCamera().setState(lastLink)
      return
    }
    const cam = sig.current.getCamera()
    if (animate && !prefersReducedMotion()) void cam.animate(st, { duration: DUR.panel * 1000, easing: 'cubicOut' })
    else cam.setState(st)
  }

  function zoomToRoom(roomId: string) {
    const r = useConsole.getState().model.rooms.get(roomId)
    if (!r || !sig.current) return
    const st = fitState({ x: r.x - 180, y: r.y - 160, width: 360, height: 320 }, 40)
    if (st) void sig.current.getCamera().animate(st, { duration: prefersReducedMotion() ? 0 : DUR.panel * 1000, easing: 'cubicOut' })
  }

  // ---------------------------------------------------------------- overlay painting (every camera frame)
  function paint() {
    const s = sig.current
    const ov = overlayRef.current
    const dr = drawRef.current
    if (!s || !ov || !dr) return
    const p0 = s.graphToViewport(G(0, 0))
    const p1 = s.graphToViewport(G(W, H))
    const sx = (p1.x - p0.x) / W
    const sy = (p1.y - p0.y) / H
    dr.style.transform = `matrix(${sx},0,0,${sy},${p0.x},${p0.y})`

    const sc = sceneRef.current
    const gr = graph.current
    const pos = (key: string) => {
      if (!gr.hasNode(key)) return null
      const a = gr.getNodeAttributes(key)
      return s.graphToViewport({ x: a.x as number, y: a.y as number })
    }
    const alpha = (key: string) => (gr.hasNode(key) ? (gr.getNodeAttribute(key, 'opacity') as number) : 0)
    // leaders
    const lg = ov.querySelector('[data-leaders]')!
    const lgHtml: string[] = []
    for (const l of sc?.leaders ?? []) {
      const a = pos(l.from)
      const b = pos(l.to)
      if (!a || !b) continue
      const dx = b.x - a.x
      const dy = b.y - a.y
      const len = Math.hypot(dx, dy)
      if (len < l.fromR + l.toR + 4) continue
      const ux = dx / len
      const uy = dy / len
      const ax = a.x + ux * l.fromR
      const ay = a.y + uy * l.fromR
      const bx = b.x - ux * l.toR
      const by = b.y - uy * l.toR
      const op = Math.min(alpha(l.from), alpha(l.to))
      const tick = l.tone === 'decision' ? 0 : 5
      const px = -uy * tick
      const py = ux * tick
      lgHtml.push(
        `<g class="ldr ldr-${l.tone}" opacity="${op.toFixed(3)}"><line x1="${ax}" y1="${ay}" x2="${bx}" y2="${by}" />` +
          (tick ? `<line class="tk" x1="${ax - px}" y1="${ay - py}" x2="${ax + px}" y2="${ay + py}" /><line class="tk" x1="${bx - px}" y1="${by - py}" x2="${bx + px}" y2="${by + py}" />` : '') +
          `</g>`,
      )
    }
    for (const st of sc?.stubs ?? []) {
      const a = pos(st.at)
      if (!a) continue
      const op = alpha(st.at)
      const x0 = a.x + st.r * 0.7
      const y0 = a.y + st.r * 0.7
      const x1 = x0 + 18
      const y1 = y0 + 18
      lgHtml.push(
        `<g class="ldr ldr-${st.tone}" opacity="${op.toFixed(3)}"><line x1="${x0}" y1="${y0}" x2="${x1}" y2="${y1}" /><line x1="${x1}" y1="${y1}" x2="${x1 + 8}" y2="${y1}" />` +
          `<text class="stub stub-${st.tone}" x="${x1 + 12}" y="${y1}" dy="0.35em">${esc(st.text)}</text></g>`,
      )
    }
    lg.innerHTML = lgHtml.join('')
    // labels
    const tg = ov.querySelector('[data-labels]')!
    const tHtml: string[] = []
    for (const l of sc?.labels ?? []) {
      const a = pos(l.at)
      if (!a) continue
      const size = gr.hasNode(l.at) ? (gr.getNodeAttribute(l.at, 'size') as number) : 6
      const op = alpha(l.at)
      const x = a.x + size + 6
      tHtml.push(
        `<g opacity="${op.toFixed(3)}"><text class="lbl lbl-${l.tone}" x="${x}" y="${a.y}" dy="${l.sub ? '-0.1em' : '0.35em'}">${esc(l.text)}</text>` +
          (l.sub ? `<text class="lbl-sub" x="${x}" y="${a.y}" dy="1.15em">${esc(l.sub)}</text>` : '') +
          `</g>`,
      )
    }
    tg.innerHTML = tHtml.join('')
  }

  // ---------------------------------------------------------------- scene → graph, with tweens
  useEffect(() => {
    const s = sig.current
    if (!s) return
    const scene = buildScene(model, { level, pane, layers, selected, hover, zoom, colors })
    sceneRef.current = scene
    const gr = graph.current
    const target = new Map<string, VNode>(scene.nodes.map((n) => [n.key, n]))
    type T = { key: string; from: Record<string, number>; to: Record<string, number>; drop: boolean }
    const tweens: T[] = []
    const yv = (y: number) => y * flip.current
    for (const n of scene.nodes) {
      const to = { x: n.x, y: yv(n.y), size: n.size, opacity: n.opacity }
      if (gr.hasNode(n.key)) {
        const a = gr.getNodeAttributes(n.key)
        gr.mergeNodeAttributes(n.key, { color: n.color, z: n.z, item: n.item })
        tweens.push({ key: n.key, from: { x: a.x, y: a.y, size: a.size, opacity: a.opacity }, to, drop: false })
      } else {
        gr.addNode(n.key, { ...to, opacity: 0, color: n.color, z: n.z, item: n.item })
        tweens.push({ key: n.key, from: { ...to, opacity: 0 }, to, drop: false })
      }
    }
    gr.forEachNode((key, a) => {
      if (!target.has(key)) tweens.push({ key, from: { x: a.x, y: a.y, size: a.size, opacity: a.opacity }, to: { x: a.x, y: a.y, size: a.size, opacity: 0 }, drop: true })
    })
    // lit rooms on the drawing
    const svg = drawRef.current?.querySelector('svg')
    if (svg) {
      svg.querySelectorAll('.is-lit').forEach((el) => el.classList.remove('is-lit'))
      for (const r of scene.litRooms) {
        const info = model.rooms.get(r)
        svg.querySelector(`#${CSS.escape(info?.svgId ?? `rm-${r}`)}`)?.classList.add('is-lit')
      }
    }
    const dur = prefersReducedMotion() ? 0 : DUR.panel * 1000
    let raf = 0
    const t0 = performance.now()
    const frame = (now: number) => {
      const k = dur ? Math.min(1, (now - t0) / dur) : 1
      const e = easeOut(k)
      for (const t of tweens) {
        if (!gr.hasNode(t.key)) continue
        const v: Record<string, number> = {}
        for (const p in t.to) v[p] = t.from[p] + (t.to[p] - t.from[p]) * e
        gr.mergeNodeAttributes(t.key, v)
      }
      if (k < 1) raf = requestAnimationFrame(frame)
      else for (const t of tweens) if (t.drop && gr.hasNode(t.key)) gr.dropNode(t.key)
      paint()
    }
    raf = requestAnimationFrame(frame)
    return () => {
      cancelAnimationFrame(raf)
      for (const t of tweens) {
        if (!gr.hasNode(t.key)) continue
        if (t.drop) gr.dropNode(t.key)
        else gr.mergeNodeAttributes(t.key, t.to)
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [model, level, pane, layers, selected, hover, zoom, colors, drawingReady])

  // focus the camera on the selection (or fit the sheet when nothing is selected)
  function focusSelection(animate: boolean) {
    const s = sig.current
    const sc = sceneRef.current
    if (!s || !sc) return
    const fitSt = fitState(planBox.current, 48)
    if (fitSt) fitRatio.current = fitSt.ratio
    const pts = sc.focus
    let st = fitSt
    if (pts.length) {
      const xs = pts.map((p) => p.x)
      const ys = pts.map((p) => p.y)
      // keep the room around the item in view, never just the item
      const w = Math.max(Math.max(...xs) - Math.min(...xs) + 280, 640)
      const h = Math.max(Math.max(...ys) - Math.min(...ys) + 240, 460)
      const cx = (Math.max(...xs) + Math.min(...xs)) / 2
      const cy = (Math.max(...ys) + Math.min(...ys)) / 2
      const box = { x: cx - w / 2, y: cy - h / 2, width: w, height: h }
      st = fitState(box, 48)
      if (st) st.ratio = Math.min(Math.max(st.ratio, fitRatio.current * 0.72), fitRatio.current)
    }
    if (!st) return
    if (linked && pane === 'observed') {
      if (lastLink) s.getCamera().setState(lastLink)
      return
    }
    const cam = s.getCamera()
    if (animate && !prefersReducedMotion()) void cam.animate(st, { duration: DUR.panel * 1000 * 1.4, easing: 'cubicInOut' })
    else cam.setState(st)
  }
  const refitRef = useRef(() => {})
  refitRef.current = () => focusSelection(true)

  useEffect(() => {
    if (focusNonce || follow !== undefined) focusSelection(true)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focusNonce, drawingReady, follow])

  // level change → fit
  useEffect(() => {
    if (drawingReady) fit(false)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [level])

  const vars = useMemo(() => drawingVars(colors), [colors])

  return (
    <div ref={hostRef} className="sheet relative h-full w-full overflow-hidden">
      <div ref={drawRef} className="sheet-drawing pointer-events-none absolute left-0 top-0 origin-top-left" style={{ width: W, height: H, ...(vars as React.CSSProperties) }} />
      <div ref={sigmaRef} className="absolute inset-0" aria-label={`Site graph, ${caption ?? 'sheet'}`} role="img" />
      <svg ref={overlayRef} className="sheet-overlay pointer-events-none absolute inset-0 h-full w-full" aria-hidden="true">
        <g data-leaders="" />
        <g data-labels="" />
      </svg>
      {caption && <div className="pointer-events-none absolute left-4 top-3 text-sm text-ink-2">{caption}</div>}
      <div className={compact ? 'hidden' : 'absolute bottom-3 right-3 flex flex-col gap-1'}>
        <ZoomButton label="Zoom in" onClick={() => void sig.current?.getCamera().zoomIn({ duration: 200 })}>+</ZoomButton>
        <ZoomButton label="Zoom out" onClick={() => void sig.current?.getCamera().zoomOut({ duration: 200 })}>−</ZoomButton>
        <ZoomButton label="Fit sheet" onClick={() => fit(true)}>
          <svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="1.5">
            <path d="M1 4V1h3M8 1h3v3M11 8v3H8M4 11H1V8" />
          </svg>
        </ZoomButton>
      </div>
    </div>
  )
}

function ZoomButton({ label, onClick, children }: { label: string; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      aria-label={label}
      title={label}
      onClick={onClick}
      className="flex h-8 w-8 items-center justify-center rounded-control border border-line bg-surface text-md text-ink-2 shadow-sm transition-colors duration-1 ease-out hover:text-ink"
    >
      {children}
    </button>
  )
}

const esc = (s: string) => s.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]!)
