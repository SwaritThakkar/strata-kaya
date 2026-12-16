// REST client for docs/CONTRACT.md §9. Every JSON call returns an Envelope.
// Live API first (VITE_API_URL, default http://localhost:8000). If it does not answer, the
// read-only calls fall back to a recorded snapshot in public/fixtures/<pid>/ so the UI still
// renders offline. Fixtures are a fallback, never the default.
import type { CaptureKind, Envelope, Evidence, Finding, GraphSnapshot, ProjectInfo } from '../types'

export const API_URL = ((import.meta.env.VITE_API_URL as string | undefined) ?? 'http://localhost:8000').replace(/\/$/, '')

export type DataMode = 'live' | 'offline'
let mode: DataMode = 'live'
export const getMode = () => mode
export const setMode = (m: DataMode) => {
  mode = m
}

async function req(path: string, init?: RequestInit, timeoutMs = 120000): Promise<Envelope> {
  const ctl = new AbortController()
  const t = window.setTimeout(() => ctl.abort(), timeoutMs)
  try {
    const r = await fetch(`${API_URL}${path}`, { ...init, signal: ctl.signal })
    const body = (await r.json().catch(() => null)) as Envelope | null
    if (!body) throw new Error(`${r.status} ${r.statusText} on ${path}`)
    return body
  } finally {
    window.clearTimeout(t)
  }
}

/** True if the API answers within the timeout. */
export async function probe(timeoutMs = 1500): Promise<boolean> {
  try {
    const r = await fetch(`${API_URL}/api/health`, { signal: AbortSignal.timeout(timeoutMs) })
    return r.ok
  } catch {
    return false
  }
}

/** A local API is either up or not; a hosted one may be asleep and take up to a minute to wake. */
export const isLocalApi = /\/\/(localhost|127\.0\.0\.1)(:|\/|$)/.test(API_URL)

/**
 * Wait for the API to answer /api/health, retrying for up to `maxMs`. `onWait` is called with the
 * elapsed milliseconds while it is still waking. Resolves true when it answers, false at the deadline.
 */
export async function waitForApi(onWait?: (elapsedMs: number) => void, maxMs = isLocalApi ? 4000 : 120000): Promise<boolean> {
  const t0 = Date.now()
  let delay = 800
  for (;;) {
    if (await probe(isLocalApi ? 1500 : 8000)) return true
    const elapsed = Date.now() - t0
    if (elapsed >= maxMs) return false
    onWait?.(elapsed)
    await new Promise((r) => setTimeout(r, delay))
    delay = Math.min(delay * 1.5, 3000)
  }
}

const q = (o: Record<string, string | number | null | undefined>) => {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(o)) if (v !== null && v !== undefined && v !== '') p.set(k, String(v))
  const s = p.toString()
  return s ? `?${s}` : ''
}

// ---------------------------------------------------------------- offline fallback

const fixtureCache = new Map<string, Promise<Envelope>>()
const fixture = (pid: string, name: string) => {
  const key = `${pid}/${name}`
  if (!fixtureCache.has(key))
    fixtureCache.set(
      key,
      fetch(`/fixtures/${pid}/${name}.json`).then((r) => {
        if (!r.ok) throw new Error(`No offline data for ${pid}`)
        return r.json() as Promise<Envelope>
      }),
    )
  return fixtureCache.get(key)!
}

const before = (iso: string | null | undefined, t: number) => !iso || Date.parse(iso) <= t

/** Bi-temporal cut of the recorded final snapshot, close enough for offline browsing. */
async function offlineSnapshot(pid: string, asOf: string): Promise<Envelope> {
  const env = await fixture(pid, 'snapshot')
  const t = Date.parse(asOf)
  const snap = env.snapshot as GraphSnapshot
  const nodes = snap.nodes.filter((n) => before(n.recorded_at, t) && before(n.valid_from, t))
  const ids = new Set(nodes.map((n) => n.id))
  const edges = snap.edges.filter((e) => before(e.recorded_at, t) && (ids.has(e.src) || e.type === 'SUPERSEDES'))
  const findings = env.findings.filter((f: Finding) => before(f.detected_at, t))
  return { ...env, as_of: asOf, findings, snapshot: { as_of: asOf, nodes, edges }, summary: `Offline copy as of ${asOf}` }
}

const offline = () => mode === 'offline'

export const api = {
  projects: () => (offline() ? fixture('_', 'projects') : req('/api/projects')),
  load: (pid: string) => req(`/api/projects/${pid}/load`, { method: 'POST' }),
  snapshot: (pid: string, asOf: string, layer?: string | null, roomId?: string | null) =>
    offline() ? offlineSnapshot(pid, asOf) : req(`/api/projects/${pid}/snapshot${q({ as_of: asOf, layer, room_id: roomId })}`),
  timeline: (pid: string) => (offline() ? fixture(pid, 'timeline') : req(`/api/projects/${pid}/timeline`)),
  changes: (pid: string, cursor?: string | null) => req(`/api/projects/${pid}/changes${q({ cursor })}`),
  finding: async (pid: string, fid: string): Promise<Envelope> => {
    if (!offline()) return req(`/api/projects/${pid}/findings/${encodeURIComponent(fid)}`)
    const env = await fixture(pid, 'snapshot')
    const f = env.findings.find((x) => x.id === fid)
    const ev = new Set([...(f?.expected?.evidence_ids ?? []), ...(f?.observed?.evidence_ids ?? []), ...(f?.decision?.evidence_ids ?? [])])
    return {
      ...env,
      tool: 'explain_finding',
      summary: f ? `${f.title}. ${f.explanation}` : 'Not in the offline copy',
      findings: f ? [f] : [],
      evidence: env.evidence.filter((e) => ev.has(e.id)),
      actions: env.actions.filter((a) => f?.action_ids.includes(a.id)),
      snapshot: null,
    }
  },
  resolve: (pid: string, fid: string, resolution: string, byRole: string) =>
    req(`/api/projects/${pid}/findings/${encodeURIComponent(fid)}/resolve`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ resolution, by_role: byRole }),
    }),
  evidence: (pid: string, eid: string) => req(`/api/projects/${pid}/evidence/${encodeURIComponent(eid)}`),
  where: (pid: string, query: string, asOf?: string) => req(`/api/projects/${pid}/where${q({ q: query, as_of: asOf })}`),
  verify: (pid: string, roomId: string, asOf?: string) => req(`/api/projects/${pid}/rooms/${encodeURIComponent(roomId)}/verify${q({ as_of: asOf })}`),
  decisions: (pid: string, topic?: string, roomId?: string) => req(`/api/projects/${pid}/decisions${q({ topic, room_id: roomId })}`),
  /** pace_ms > 0 starts a background replay that streams to /stream and returns 202 at once. */
  replay: (pid: string, paceMs = 0, until?: string) => req(`/api/projects/${pid}/replay${q({ pace_ms: paceMs || null, until })}`, { method: 'POST' }, 600000),
  upload: (pid: string, file: File, kind: CaptureKind, simTime: string, hint?: string) => {
    const fd = new FormData()
    fd.set('file', file)
    fd.set('kind', kind)
    fd.set('sim_time', simTime)
    if (hint) fd.set('location_hint', hint)
    return req(`/api/projects/${pid}/captures`, { method: 'POST', body: fd }, 180000)
  },
}

export const drawingUrl = (pid: string, sheet: string) =>
  offline() ? `/fixtures/${pid}/drawings/${sheet}.svg` : `${API_URL}/api/projects/${pid}/drawings/${encodeURIComponent(sheet)}.svg`

export const evidenceFileUrl = (pid: string, ev: Pick<Evidence, 'id' | 'source'>) =>
  offline() ? `/fixtures/${pid}/${ev.source}` : `${API_URL}/api/projects/${pid}/evidence/${encodeURIComponent(ev.id)}/file`

export type StreamEvent =
  | 'hello'
  | 'finding'
  | 'graph_delta'
  | 'envelope'
  | 'replay_started'
  | 'replay_progress'
  | 'replay_done'
  | 'ticket'
  | 'notification'

/** Subscribe to the SSE stream. Returns an unsubscribe function. */
export function openStream(pid: string, on: (event: StreamEvent, data: Record<string, unknown>) => void, onError?: () => void): () => void {
  const es = new EventSource(`${API_URL}/api/projects/${pid}/stream`)
  const names: StreamEvent[] = ['hello', 'finding', 'graph_delta', 'envelope', 'replay_started', 'replay_progress', 'replay_done', 'ticket', 'notification']
  for (const name of names)
    es.addEventListener(name, (msg) => {
      try {
        on(name, JSON.parse((msg as MessageEvent).data as string) as Record<string, unknown>)
      } catch {
        /* keepalive */
      }
    })
  es.onerror = () => onError?.()
  return () => es.close()
}

/** /api/projects lists projects as rows in `timeline`. */
export function parseProjects(env: Envelope): ProjectInfo[] {
  const rows = (env.timeline ?? []).filter((r) => r && typeof r === 'object' && 'id' in r)
  return rows.map((r) => ({
    id: String(r.id),
    name: String(r.name ?? r.id),
    site_address: r.site_address as string | undefined,
    timezone: (r.timezone as string | undefined) ?? 'UTC',
    sim_start: String(r.sim_start ?? env.as_of),
    sim_end: String(r.sim_end ?? env.as_of),
    levels: Array.isArray(r.levels)
      ? (r.levels as Record<string, unknown>[]).map((l) => ({
          id: String(l.id),
          name: String(l.name ?? l.id),
          drawing: String(l.drawing ?? l.id).split('/').pop()!.replace(/\.svg$/, ''),
        }))
      : [],
  }))
}
