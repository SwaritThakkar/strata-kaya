import { create } from 'zustand'
import { api, getMode, openStream, parseProjects, setMode, waitForApi, type DataMode } from '../api/client'
import type { DraftAction, Envelope, Evidence, Finding, GraphEdge, GraphNode, ProjectInfo } from '../types'
import { buildModel, type SiteModel } from './model'

export type ViewMode = 'overlay' | 'compare' | 'diff'
export type Panel = 'detail' | 'json' | null
export interface Layers {
  planned: boolean
  observed: boolean
  decision: boolean
}

export interface TickEvent {
  t: number
  kind: 'capture' | 'finding'
  strong: boolean
  label: string
  ref: string
}

interface State {
  mode: DataMode
  status: 'booting' | 'waking' | 'ready' | 'error'
  wakingMs: number
  error: string | null
  project: ProjectInfo | null
  asOf: string
  end: string
  loading: boolean
  nodes: GraphNode[]
  edges: GraphEdge[]
  findings: Finding[]
  evidence: Record<string, Evidence>
  actions: Record<string, DraftAction>
  model: SiteModel
  lastEnvelope: Envelope | null
  ticks: TickEvent[]
  log: Record<string, unknown>[]
  level: string
  view: ViewMode
  layers: Layers
  selectedGroup: string | null
  selectedItem: string | null
  hoverItem: string | null
  detail: Envelope | null
  panel: Panel
  paletteOpen: boolean
  playing: boolean
  replay: { running: boolean; step: number; total: number } | null
  focusNonce: number
  resolving: string | null
  graphFocus: string | null
  askOpen: boolean

  init: () => Promise<void>
  setAsOf: (iso: string) => void
  step: (dir: 1 | -1) => void
  setPlaying: (p: boolean) => void
  setLevel: (l: string) => void
  setView: (v: ViewMode) => void
  toggleLayer: (k: keyof Layers) => void
  selectGroup: (key: string | null) => void
  selectItem: (id: string | null) => void
  setHover: (id: string | null) => void
  setPanel: (p: Panel) => void
  setPalette: (o: boolean) => void
  resolve: (fid: string, resolution: string) => Promise<void>
  startReplay: () => Promise<void>
  stopReplay: () => void
  setGraphFocus: (id: string | null) => void
  setAsk: (o: boolean) => void
}

const EMPTY = buildModel([], [], [])
let snapTimer = 0
let snapToken = 0
let playTimer = 0
let stopStream: (() => void) | null = null

const capKinds = new Set(['photo', 'nameplate', 'slip', 'voice', 'meeting', 'video', 'whiteboard', 'document'])
const quietCodes = new Set(['UNMATCHED_ITEM', 'AMBIGUOUS_IDENTITY', 'VERIFIED_MATCH', 'LOCATED'])

export const useConsole = create<State>((set, get) => {
  async function fetchSnapshot(asOf: string) {
    const { project } = get()
    if (!project) return
    const token = ++snapToken
    set({ loading: true })
    try {
      const env = await api.snapshot(project.id, asOf)
      if (token !== snapToken) return
      const nodes = env.snapshot?.nodes ?? []
      const edges = env.snapshot?.edges ?? []
      set({
        nodes,
        edges,
        findings: env.findings,
        evidence: Object.fromEntries(env.evidence.map((e) => [e.id, e])),
        actions: Object.fromEntries(env.actions.map((a) => [a.id, a])),
        model: buildModel(nodes, edges, env.findings),
        lastEnvelope: env,
        loading: false,
        error: env.status === 'error' ? env.summary : null,
      })
    } catch (e) {
      if (token === snapToken) set({ loading: false, error: String(e) })
    }
  }

  async function loadDetail(fid: string) {
    const { project } = get()
    if (!project) return
    try {
      const env = await api.finding(project.id, fid)
      if (get().selectedGroup && get().model.findingToGroup.get(fid)?.key === get().selectedGroup) set({ detail: env })
    } catch {
      /* keep the snapshot copy */
    }
  }

  return {
    mode: 'live',
    status: 'booting',
    wakingMs: 0,
    error: null,
    project: null,
    asOf: '',
    end: '',
    loading: false,
    nodes: [],
    edges: [],
    findings: [],
    evidence: {},
    actions: {},
    model: EMPTY,
    lastEnvelope: null,
    ticks: [],
    log: [],
    level: 'L1',
    view: 'overlay',
    layers: { planned: false, observed: false, decision: false },
    selectedGroup: null,
    selectedItem: null,
    hoverItem: null,
    detail: null,
    panel: null,
    paletteOpen: false,
    playing: false,
    replay: null,
    focusNonce: 0,
    resolving: null,
    graphFocus: null,
    askOpen: false,

    init: async () => {
      // a hosted API may be asleep: wait for it calmly rather than dropping to the offline copy
      const up = await waitForApi((ms) => set({ status: 'waking', wakingMs: ms }))
      setMode(up ? 'live' : 'offline')
      set({ mode: getMode() })
      try {
        const projects = parseProjects(await api.projects())
        const want = new URLSearchParams(location.search).get('project')
        const project = projects.find((p) => p.id === want) ?? projects[0]
        if (!project) throw new Error('No projects found')
        const tl = await api.timeline(project.id)
        const ticks: TickEvent[] = []
        for (const r of tl.timeline ?? []) {
          const kind = String(r.kind)
          const t = Date.parse(String(r.sim_time))
          if (capKinds.has(kind)) ticks.push({ t, kind: 'capture', strong: false, label: String(r.file ?? kind).split('/').pop()!, ref: String(r.ref_id) })
          else if (kind === 'finding_added') ticks.push({ t, kind: 'finding', strong: !quietCodes.has(String(r.code)), label: String(r.title ?? ''), ref: String(r.ref_id) })
        }
        ticks.sort((a, b) => a.t - b.t)
        const lastCapture = [...ticks].reverse().find((t) => t.kind === 'capture')
        const end = new Date(Math.max(Date.parse(project.sim_end), lastCapture?.t ?? 0)).toISOString()
        const p = new URLSearchParams(location.search)
        const asOf = p.get('as_of') ?? end
        const level = p.get('level') ?? project.levels[0]?.id ?? 'L1'
        const view = (p.get('view') as ViewMode | null) ?? 'overlay'
        const log = (tl.timeline ?? []).filter((r) => capKinds.has(String(r.kind)) || String(r.kind) === 'finding_added')
        set({ project, ticks, log, end, asOf, level, view, status: 'ready' })
        await fetchSnapshot(asOf)
        const g = p.get('finding')
        if (g) {
          const grp = get().model.findingToGroup.get(g) ?? get().model.groups.find((x) => x.lead.subject?.tag === g || x.lead.code === g)
          if (grp) get().selectGroup(grp.key)
        }
        if (p.get('panel') === 'json') set({ panel: 'json' })
      } catch (e) {
        set({ status: 'error', error: String(e) })
      }
    },

    setAsOf: (iso) => {
      set({ asOf: iso })
      window.clearTimeout(snapTimer)
      snapTimer = window.setTimeout(() => void fetchSnapshot(iso), 90)
    },

    step: (dir) => {
      const { ticks, asOf, project, end } = get()
      if (!project) return
      const t = Date.parse(asOf)
      const caps = ticks.filter((x) => x.kind === 'capture')
      const next = dir > 0 ? caps.find((x) => x.t > t + 1000) : [...caps].reverse().find((x) => x.t < t - 1000)
      if (next) get().setAsOf(new Date(next.t).toISOString())
      else if (dir > 0) get().setAsOf(end)
      else get().setAsOf(project.sim_start)
    },

    setPlaying: (p) => {
      window.clearInterval(playTimer)
      if (p) {
        const { asOf, end, project } = get()
        if (project && Date.parse(asOf) >= Date.parse(end) - 1000) get().setAsOf(project.sim_start)
        playTimer = window.setInterval(() => {
          const s = get()
          if (Date.parse(s.asOf) >= Date.parse(s.end) - 1000) {
            window.clearInterval(playTimer)
            set({ playing: false })
            return
          }
          s.step(1)
        }, 1100)
      }
      set({ playing: p })
    },

    setLevel: (l) => set({ level: l, hoverItem: null }),
    setView: (v) => set({ view: v }),
    toggleLayer: (k) => set((s) => ({ layers: { ...s.layers, [k]: !s.layers[k] } })),

    selectGroup: (key) => {
      if (!key) return set({ selectedGroup: null, selectedItem: null, detail: null, panel: get().panel === 'detail' ? null : get().panel })
      const g = get().model.groups.find((x) => x.key === key)
      if (!g) return
      const item = g.subjectId ? get().model.items.get(g.subjectId) : undefined
      const level = item?.levelId || g.levelId || get().level
      set((s) => ({
        selectedGroup: key,
        selectedItem: item?.id ?? null,
        level,
        detail: null,
        panel: s.panel === 'json' ? 'json' : 'detail',
        focusNonce: s.focusNonce + 1,
      }))
      void loadDetail(g.lead.id)
    },

    selectItem: (id) => {
      if (!id) return get().selectGroup(null)
      const item = get().model.items.get(id)
      const g = item?.groups.find((x) => x.bucket === 'attention') ?? item?.groups.find((x) => x.bucket !== 'resolved') ?? item?.groups[0]
      if (g) return get().selectGroup(g.key)
      set((s) => ({ selectedItem: id, selectedGroup: null, detail: null, level: item?.levelId ?? s.level, focusNonce: s.focusNonce + 1, panel: s.panel === 'detail' ? null : s.panel }))
    },

    setHover: (id) => set({ hoverItem: id }),
    setPanel: (p) => set({ panel: p }),
    setPalette: (o) => set({ paletteOpen: o }),

    resolve: async (fid, resolution) => {
      const { project } = get()
      if (!project) return
      set({ resolving: fid })
      try {
        const env = await api.resolve(project.id, fid, resolution, 'project_engineer')
        set({ detail: env })
        await fetchSnapshot(get().asOf)
      } catch (e) {
        set({ error: String(e) })
      } finally {
        set({ resolving: null })
      }
    },

    startReplay: async () => {
      const { project } = get()
      if (!project || getMode() !== 'live') return
      get().setPlaying(false)
      stopStream?.()
      stopStream = openStream(project.id, (event, data) => {
        if (event === 'replay_started') set({ replay: { running: true, step: 0, total: Number(data.total ?? 0) } })
        else if (event === 'replay_progress') {
          set({ replay: { running: true, step: Number(data.step), total: Number(data.total) } })
          if (data.sim_time) get().setAsOf(new Date(String(data.sim_time)).toISOString())
        } else if (event === 'replay_done') {
          set((s) => ({ replay: s.replay ? { ...s.replay, running: false } : null }))
          get().setAsOf(get().end)
          stopStream?.()
          stopStream = null
          window.setTimeout(() => set({ replay: null }), 2400)
        }
      })
      get().setAsOf(project.sim_start)
      const env = await api.replay(project.id, 1400).catch(() => null)
      if (env && env.status === 'error') set({ error: env.summary })
    },

    setGraphFocus: (id) => set({ graphFocus: id }),
    setAsk: (o) => set({ askOpen: o }),

    stopReplay: () => {
      stopStream?.()
      stopStream = null
      set({ replay: null })
    },
  }
})

export const selectedGroupOf = (s: State) => (s.selectedGroup ? s.model.groups.find((g) => g.key === s.selectedGroup) ?? null : null)
