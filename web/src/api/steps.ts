// REST twins of the MCP `build_steps` tool and ingest_capture(step_id) (strata/api.py). Live API only.
import type { Envelope } from '../types'
import { API_URL } from './client'

async function req(path: string, init?: RequestInit): Promise<Envelope> {
  const r = await fetch(`${API_URL}${path}`, { ...init, signal: AbortSignal.timeout(60000) })
  const body = (await r.json().catch(() => null)) as Envelope | null
  if (!body) throw new Error(`${r.status} ${r.statusText} on ${path}`)
  return body
}

export type StepState = 'done' | 'ready' | 'curing' | 'waiting' | 'caught'
export interface StepRow {
  kind: 'step'
  id: string
  element: string
  element_name: string
  label: string
  trade: string
  owner: string
  date: string | null
  itp: string | null
  state: StepState
  reason: string
  rule: string | null
  cite: string | null
  proof: { kind: string; text?: string } | null
  n: number
  of: number
}
export interface ElementRow {
  kind: 'element'
  id: string
  name: string
  trade: string
  area: string
  sheet: string
  box: [number, number, number, number] | null
  status: 'done' | 'caught' | 'started' | 'not_started'
  current: string | null
}
export interface CatchRow {
  kind: 'catch' | 'risk'
  catch: string
  word: string
  step: string
  element: string
  sentence: string
  rule: string | null
  cite?: string | null
  ticket_id: string | null
  fixed?: boolean
  capture_id?: string
}
export interface CrewNext {
  kind: 'crew'
  role: string
  next: string
  sentence: string
  later: number
}
export interface RuleRow {
  kind: 'rule'
  id: string
  plain: string
  cite: string
}
export interface AreaRow {
  kind: 'area'
  id: string
  name: string
  sheet: string
}
export interface ProgressRow {
  kind: 'progress'
  done: number
  total: number
  current: number | null
  by_trade: Record<string, { done: number; total: number }>
}
export type BookRow = StepRow | ElementRow | CatchRow | CrewNext | RuleRow | AreaRow | ProgressRow

const q = (o: Record<string, string | undefined>) =>
  new URLSearchParams(Object.entries(o).filter((kv): kv is [string, string] => !!kv[1])).toString()

export const stepsApi = {
  list: (pid: string, o: { area?: string; crew?: string }) => req(`/api/projects/${pid}/steps?${q({ action: 'list', ...o })}`),
  next: (pid: string, o: { area?: string; crew?: string }) => req(`/api/projects/${pid}/steps?${q({ action: 'next', ...o })}`),
  prove: (pid: string, stepId: string, by_role: string, note: string) =>
    req(`/api/projects/${pid}/steps/${encodeURIComponent(stepId)}/proof`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ by_role, note }),
    }),
}
