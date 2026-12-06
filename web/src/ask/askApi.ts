// POST /api/projects/{pid}/ask (multipart: text, audio, image, session_id, room_hint, role).
// When a backend is configured (VITE_API_URL, or any dev build) every question goes to it, and a
// sleeping free-tier backend is woken first. The demo stand-in in mock.ts is used only when no
// backend is configured at all, and those answers are labelled as demo answers.
import { API_URL } from '../api/client'
import type { AskAnswer, Envelope } from '../types'
import { mockAsk, type AskInput } from './mock'

export type AskSource = 'live' | 'demo'

/** Fields the backend adds to AskAnswer for conversations (strata/schema.py). */
export interface DraftCapture {
  kind?: string
  note?: string
  location_hint?: string | null
  interpretation?: { entities?: string[]; room?: string | null; [k: string]: unknown }
  [k: string]: unknown
}
export type ConvAnswer = AskAnswer & { session_id?: string | null; follow_ups?: string[]; draft_capture?: DraftCapture | null }
export type ConvEnvelope = Omit<Envelope, 'answer'> & { answer?: ConvAnswer | null }

export const LIVE_CONFIGURED = !!import.meta.env.VITE_API_URL || import.meta.env.DEV

export type Wake = 'waking' | 'ready' | 'down'

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms))

/** Pings /api/health until it answers or ~60 s pass. Free hosting sleeps and takes a while to start. */
export async function wake(onTry?: (n: number) => void, budgetMs = 60000): Promise<boolean> {
  const t0 = Date.now()
  for (let n = 1; Date.now() - t0 < budgetMs; n++) {
    onTry?.(n)
    try {
      const r = await fetch(`${API_URL}/api/health`, { signal: AbortSignal.timeout(8000), cache: 'no-store' })
      if (r.ok) return true
    } catch {
      /* asleep or starting */
    }
    await sleep(Math.min(1000 * n, 4000))
  }
  return false
}

function extFor(type: string) {
  if (type.includes('ogg')) return 'ogg'
  if (type.includes('mp4')) return 'm4a'
  if (type.includes('wav')) return 'wav'
  return 'webm'
}

export async function ask(pid: string, input: AskInput & { session_id?: string | null }, signal: AbortSignal): Promise<{ env: ConvEnvelope; source: AskSource }> {
  if (!LIVE_CONFIGURED) {
    const env = (await mockAsk(pid, input)) as ConvEnvelope
    if (signal.aborted) throw new DOMException('Aborted', 'AbortError')
    return { env, source: 'demo' }
  }
  const fd = new FormData()
  if (input.text?.trim()) fd.set('text', input.text.trim())
  if (input.audio) fd.set('audio', input.audio, `question.${extFor(input.audio.type)}`)
  if (input.image) fd.set('image', input.image, input.image.name || 'photo.jpg')
  if (input.session_id) fd.set('session_id', input.session_id)
  if (input.room_hint) fd.set('room_hint', input.room_hint)
  if (input.entity_hint) fd.set('entity_hint', input.entity_hint)
  if (input.role) fd.set('role', input.role)
  const timeout = AbortSignal.timeout(120000)
  const r = await fetch(`${API_URL}/api/projects/${encodeURIComponent(pid)}/ask`, { method: 'POST', body: fd, signal: AbortSignal.any ? AbortSignal.any([signal, timeout]) : signal })
  const body = (await r.json().catch(() => null)) as ConvEnvelope | null
  if (!body || !('status' in body)) throw new Error(r.ok ? 'The site memory answered without an envelope.' : `The site memory answered ${r.status}.`)
  return { env: body, source: 'live' }
}
