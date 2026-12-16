// REST twins of the MCP tickets / dependencies / inbox tools (strata/api.py). Live API only: tickets are work,
// so there is no offline copy; callers hide the ticket UI when the API is not up.
import type { ChainRow, Envelope, Notification, Ticket } from '../types'
import { API_URL } from './client'

async function req(path: string, init?: RequestInit, timeoutMs = 60000): Promise<Envelope> {
  const r = await fetch(`${API_URL}${path}`, { ...init, signal: AbortSignal.timeout(timeoutMs) })
  const body = (await r.json().catch(() => null)) as Envelope | null
  if (!body) throw new Error(`${r.status} ${r.statusText} on ${path}`)
  return body
}

const q = (o: Record<string, string | number | boolean | null | undefined>) => {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(o)) if (v !== null && v !== undefined && v !== '') p.set(k, String(v))
  const s = p.toString()
  return s ? `?${s}` : ''
}
const json = (body: unknown): RequestInit => ({ method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })

export const ticketsOf = (env: Envelope) => (env.timeline ?? []).filter((r) => r && 'doer' in r) as unknown as Ticket[]
export const chainOf = (env: Envelope) => (env.timeline ?? []).find((r) => r.kind === 'chain') as unknown as ChainRow | undefined
export const notificationsOf = (env: Envelope) => (env.timeline ?? []) as unknown as Notification[]

export type TicketActionName = 'assign' | 'ack' | 'start' | 'verify' | 'reject_proof' | 'choose_option' | 'escalate'

export const ticketsApi = {
  list: (pid: string, o: { role?: string; state?: string; asOf?: string | null; flat?: boolean } = {}) =>
    req(`/api/projects/${pid}/tickets${q({ role: o.role, state: o.state, as_of: o.asOf, flat: o.flat })}`),
  get: (pid: string, tid: string) => req(`/api/projects/${pid}/tickets/${encodeURIComponent(tid)}`),
  action: (pid: string, tid: string, action: TicketActionName, body: { by_role: string; note?: string; option_id?: string }) =>
    req(`/api/projects/${pid}/tickets/${encodeURIComponent(tid)}/${action}`, json(body)),
  proof: (pid: string, tid: string, file: File | Blob, byRole: string) => {
    const fd = new FormData()
    fd.set('file', file, (file as File).name || 'proof.jpg')
    fd.set('by_role', byRole)
    return req(`/api/projects/${pid}/tickets/${encodeURIComponent(tid)}/proof`, { method: 'POST', body: fd }, 180000)
  },
  dependencies: (pid: string, o: { tag?: string; days?: number; role?: string; asOf?: string | null } = {}) =>
    req(`/api/projects/${pid}/dependencies${q({ tag: o.tag, days: o.days, role: o.role, as_of: o.asOf })}`),
  inbox: (pid: string, role: string, unreadOnly = false) => req(`/api/projects/${pid}/inbox${q({ role, unread_only: unreadOnly || null })}`),
  markRead: (pid: string, role: string, ids?: string[]) => req(`/api/projects/${pid}/inbox/read`, json({ role, ids })),
  /** What waits on the project manager: pick tickets first, then changes heard on site. */
  changes: (pid: string, o: { includeAnswered?: boolean; asOf?: string | null } = {}) =>
    req(`/api/projects/${pid}/changes${q({ view: 'approvals', include_answered: o.includeAnswered || null, as_of: o.asOf })}`),
  answerChange: (pid: string, cid: string, verdict: 'approve' | 'reject', body: { by_role: string; note?: string }) =>
    req(`/api/projects/${pid}/changes/${encodeURIComponent(cid)}/${verdict}`, json(body)),
  /** Keep one of two conflicting decisions: keep = 'A' | 'B' | 'need_engineer'. `ref` is a finding id or the pick ticket id. */
  pick: (pid: string, ref: string, body: { keep: string; by_role: string; note?: string }) =>
    req(`/api/projects/${pid}/conflicts/${encodeURIComponent(ref)}/pick`, json(body)),
}
