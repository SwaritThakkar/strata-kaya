// REST twins of the MCP `checklist` and `crew_scores` tools (strata/api.py). Live API only.
import type { Envelope } from '../types'
import { API_URL } from './client'

async function req(path: string, init?: RequestInit): Promise<Envelope> {
  const r = await fetch(`${API_URL}${path}`, { ...init, signal: AbortSignal.timeout(60000) })
  const body = (await r.json().catch(() => null)) as Envelope | null
  if (!body) throw new Error(`${r.status} ${r.statusText} on ${path}`)
  return body
}

export interface ChecklistItem {
  kind: 'item'
  ticket_id: string
  role: string
  title: string
  status: 'told' | 'acked' | 'late' | 'never_acked' | 'cant_do' | 'to_check' | 'done' | 'superseded'
  state: string
  note: string | null
  late_hours: number | null
  need_by: string | null
  need_by_basis: string | null
  proof: { kind: string; text?: string }
  verifier_role: string
  tag: string | null
}

export interface ChangeRow {
  kind: 'change'
  change_id: string
  title: string
  answered_at: string
  total: number
  done: number
  late: string[]
  never_acked: string[]
  cant_do: { role: string; note: string }[]
  closed: boolean
  children: ChecklistItem[]
}

export interface EventRef {
  ticket_id: string
  title: string
  status: string
  at: string | null
}

export interface CrewRow {
  kind: 'crew'
  role: string
  assigned: number
  done_on_time: number
  done_late: number
  late: number
  acked_in_window: number
  missed_ack: number
  first_pass: number
  reopened: number
  open_now: number
  median_ack_h: number | null
  points: number
  weeks: { week: string; points: number }[]
  rank: number | null
  enough: boolean
  note: string | null
  events: Record<string, EventRef[]>
}

const json = (body: unknown): RequestInit => ({ method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })

export const checklistApi = {
  list: (pid: string, role: string) => req(`/api/projects/${pid}/checklist?role=${encodeURIComponent(role)}`),
  act: (pid: string, tid: string, action: 'ack' | 'submit_proof' | 'cant_do' | 'verify', byRole: string, note?: string) =>
    req(`/api/projects/${pid}/tickets/${encodeURIComponent(tid)}/${action}`, json({ by_role: byRole, note })),
  crew: (pid: string, period: string) => req(`/api/projects/${pid}/crew?period=${encodeURIComponent(period)}`),
}
