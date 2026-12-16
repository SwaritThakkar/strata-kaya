// The conversation, shared by /ask and the console's AskPanel. One session per browser tab:
// session_id and the finished turns live in sessionStorage, so "Open in Ask" continues it.
import { create } from 'zustand'
import { ask, LIVE_CONFIGURED, wake, type AskSource, type Wake } from './askApi'
import type { AskInput } from './mock'
import { speakNow } from './speak'
import { useWork } from '../app/tickets/work'
import type { Turn } from './Turn'

export const PID = 'alpha'
const KEY = 'strata.ask.thread'

export interface SendInput {
  text?: string
  audio?: Blob | null
  audioSeconds?: number
  image?: File | null
  imageUrl?: string | null
  room_hint?: string | null
  entity_hint?: string | null
  /** shown smaller in the thread: chip taps and draft replies */
  quiet?: boolean
}

interface Saved {
  sessionId: string | null
  turns: Turn[]
}

function load(): Saved {
  try {
    const v = sessionStorage.getItem(KEY)
    if (v) {
      const s = JSON.parse(v) as Saved
      return { sessionId: s.sessionId, turns: s.turns.filter((t) => t.state === 'done').map((t) => ({ ...t, input: { ...t.input, imageUrl: null } })) }
    }
  } catch {
    /* blocked or corrupt */
  }
  return { sessionId: null, turns: [] }
}

function save(s: Saved) {
  try {
    sessionStorage.setItem(
      KEY,
      JSON.stringify({
        sessionId: s.sessionId,
        turns: s.turns
          .filter((t) => t.state === 'done')
          .slice(-16)
          .map((t) => ({ ...t, input: { ...t.input, imageUrl: null, hadImage: !!t.input.imageUrl || t.input.hadImage } })),
      }),
    )
  } catch {
    /* storage full or blocked */
  }
}

const inputs = new Map<string, AskInput>()
let wakePromise: Promise<boolean> | null = null

interface ThreadState extends Saved {
  wake: Wake
  wakeTries: number
  lastSource: AskSource | null
  ensureAwake: () => Promise<boolean>
  send: (i: SendInput) => void
  retry: (id: string) => void
  feedback: (id: string, f: 'right' | 'wrong') => void
  draft: (id: string, yes: boolean) => void
  reset: () => void
}

export const useThread = create<ThreadState>((set, get) => {
  const patch = (id: string, p: Partial<Turn>) => set((s) => ({ turns: s.turns.map((t) => (t.id === id ? { ...t, ...p } : t)) }))

  async function run(id: string) {
    const input = inputs.get(id)
    if (!input) return
    if (LIVE_CONFIGURED && get().wake !== 'ready') {
      const up = await get().ensureAwake()
      if (!up) {
        patch(id, { state: 'error', error: 'Can’t reach the site memory. Try again in a moment.' })
        return
      }
    }
    try {
      const { env, source } = await ask(PID, { ...input, session_id: get().sessionId }, new AbortController().signal)
      const sid = env.answer?.session_id ?? get().sessionId
      set({ sessionId: sid ?? null, lastSource: source })
      patch(id, { state: 'done', env, source })
      const t = get().turns.find((x) => x.id === id)
      if (t?.input.audioSeconds && env.answer?.spoken) speakNow(id, env.answer.spoken)
    } catch (e) {
      patch(id, { state: 'error', error: navigator.onLine === false ? 'No connection. Check signal and try again.' : (e as Error).message || 'The site memory did not answer.' })
    }
  }

  return {
    ...load(),
    wake: LIVE_CONFIGURED ? 'waking' : 'ready',
    wakeTries: 0,
    lastSource: null,

    ensureAwake: () => {
      if (!LIVE_CONFIGURED || get().wake === 'ready') return Promise.resolve(true)
      if (!wakePromise) {
        set({ wake: 'waking' })
        wakePromise = wake((n) => set({ wakeTries: n })).then((up) => {
          set({ wake: up ? 'ready' : 'down' })
          wakePromise = null
          return up
        })
      }
      return wakePromise
    },

    send: (i) => {
      const text = i.text?.trim()
      if (!text && !i.audio && !i.image) return
      const id = `t${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}`
      inputs.set(id, { text: text || undefined, audio: i.audio ?? null, image: i.image ?? null, room_hint: i.room_hint ?? null, entity_hint: i.entity_hint ?? null, role: useWork.getState().role })
      const turn: Turn = { id, at: Date.now(), state: 'pending', input: { text: text ?? '', imageUrl: i.imageUrl ?? null, audioSeconds: i.audioSeconds ?? null, quiet: i.quiet } }
      set((s) => ({ turns: [...s.turns, turn].slice(-24) }))
      void run(id)
    },

    retry: (id) => {
      if (!inputs.has(id)) return
      patch(id, { state: 'pending', error: undefined })
      void run(id)
    },

    feedback: (id, f) => patch(id, { feedback: f }),

    draft: (id, yes) => {
      patch(id, { draftDone: yes ? 'confirmed' : 'cancelled' })
      get().send({ text: yes ? 'confirm' : 'cancel', quiet: true })
    },

    reset: () => {
      inputs.clear()
      set({ sessionId: null, turns: [] })
    },
  }
})

useThread.subscribe((s) => save({ sessionId: s.sessionId, turns: s.turns }))
