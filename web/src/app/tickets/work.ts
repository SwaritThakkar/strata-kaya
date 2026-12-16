// Tickets for the current role, shared by /app (TicketStrip, TicketSheet) and /ask (Tasks).
// State comes from REST; the SSE stream's `ticket` / `notification` events trigger a refresh, with a
// slow poll as the fallback. Nothing here sends anything outside the app: every notice is in-app.
import { create } from 'zustand'
import { API_URL, openStream, parseProjects } from '../../api/client'
import { notificationsOf, ticketsApi, ticketsOf, type TicketActionName } from '../../api/tickets'
import type { Envelope, Notification, Ticket } from '../../types'

export const ROLE_OPTIONS = [
  'project_manager',
  'superintendent',
  'rigging_crew',
  'mechanical_foreman',
  'electrical_foreman',
  'commissioning_agent',
  'receiving_clerk',
  'civil_foreman',
  'concrete_foreman',
  'steel_foreman',
  'drywall_foreman',
  'special_inspector',
] as const
export const who = (role: string) => role.replace(/_/g, ' ')
export const roleLabel = (role: string) => who(role).replace(/^./, (c) => c.toUpperCase())

const ROLE_KEY = 'strata.role'
function initialRole(): string {
  try {
    const r = localStorage.getItem(ROLE_KEY)
    if (r && (ROLE_OPTIONS as readonly string[]).includes(r)) return r
  } catch {
    /* storage blocked */
  }
  return 'project_manager'
}

const SEV: Record<string, number> = { critical: 0, high: 1, medium: 2, info: 3 }
/** The person's own work first, then by severity and need-by (same order as Ask "what's on me"). */
export function rank(rows: Ticket[], role: string) {
  const mine = (t: Ticket) => t.doer.role === role || (t.verifier_role === role && t.state === 'proof_submitted')
  return [...rows].sort(
    (a, b) =>
      (SEV[a.severity] ?? 9) - (SEV[b.severity] ?? 9) ||
      Number(!mine(a)) - Number(!mine(b)) ||
      Number(!a.interrupt) - Number(!b.interrupt) ||
      (a.need_by ?? '9999').localeCompare(b.need_by ?? '9999'),
  )
}

// ---------------------------------------------------------------- copy

/** "Wed 10 Mar 7 am" in the project's time zone. */
export function dayTime(iso: string, tz: string) {
  const d = new Date(iso)
  const part = (o: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat('en-GB', { timeZone: tz, ...o }).format(d)
  const h = Number(part({ hour: 'numeric', hour12: false }))
  const m = Number(part({ minute: 'numeric' }))
  const hh = h % 12 || 12
  return `${part({ weekday: 'short' })} ${part({ day: 'numeric' })} ${part({ month: 'short' })} ${m ? `${hh}:${String(m).padStart(2, '0')}` : hh} ${h < 12 ? 'am' : 'pm'}`
}

const STEP_WORD: Record<string, string> = { connected: 'connect', inspected: 'inspection', tested: 'test', set: 'set', anchored: 'anchor' }
/** "Needed by Wed 10 Mar 7 am because connect starts" */
export function needByLine(t: Ticket, tz: string) {
  if (!t.need_by) return null
  const basis = t.need_by_basis ?? ''
  const step = /\b(connected|inspected|tested|set|anchored|on site)\b/.exec(basis)?.[1]
  const because = step ? (step === 'on site' ? 'delivery is due' : `${STEP_WORD[step] ?? step} starts`) : null
  return `Needed by ${dayTime(t.need_by, tz)}${because ? ` because ${because}` : ''}`
}

export const STATE_WORD: Record<string, string> = {
  draft: 'Waiting for the project manager',
  assigned: 'Assigned',
  acknowledged: 'Acknowledged',
  in_progress: 'In progress',
  proof_submitted: 'Proof to check',
  verified: 'Verified',
  closed: 'Closed',
  superseded: 'No longer needed',
}

export const isWrongRoom = (t: Ticket) => t.kind === 'fix' && t.options.some((o) => o.id === 'move')
/** Two decisions that disagree, waiting for one pick by the role with authority (B6). */
export const isPick = (t: Ticket) => t.kind === 'pick' && t.source === 'conflict'
const FINAL = ['A', 'B']
/** A pick that is settled: one side kept, the other superseded history. */
export const pickedSide = (t: Ticket) => (isPick(t) && t.chosen_option && FINAL.includes(t.chosen_option) ? t.chosen_option : null)
export const photoProof = (t: Ticket) => t.proof.kind === 'photo_serial_room' || t.proof.kind === 'photo_room'

/** The one primary thing this role can do on this ticket now, if any. */
export type Primary =
  | { kind: 'approve_move'; label: string }
  | { kind: 'assign'; label: string }
  | { kind: 'proof'; label: string }
  | { kind: 'verify'; label: string }
  | { kind: 'ack'; label: string }
export function primaryFor(t: Ticket, role: string): Primary | null {
  const pm = role === 'project_manager'
  if (isPick(t)) return null // the pick card carries its own one-tap choices
  if (t.state === 'draft' && pm) return isWrongRoom(t) ? { kind: 'approve_move', label: 'Approve the move' } : { kind: 'assign', label: `Assign to the ${who(t.doer.role)}` }
  if (t.state === 'proof_submitted' && role === t.verifier_role && role !== t.doer.role) return { kind: 'verify', label: 'Verify' }
  if (['assigned', 'acknowledged', 'in_progress'].includes(t.state) && (role === t.doer.role || pm) && photoProof(t)) return { kind: 'proof', label: 'Done with photo' }
  if (t.state === 'assigned' && role === t.doer.role) return { kind: 'ack', label: 'Acknowledge' }
  return null
}

/** The one sentence on a pick: what waits, or what was kept. */
export function pickLine(t: Ticket, tz: string) {
  const side = pickedSide(t)
  const o = side ? t.options.find((x) => x.id === side) : null
  const what = o?.source?.summary ?? o?.label
  if (what) return `Decided: ${what.charAt(0).toLowerCase()}${what.slice(1)}. The other decision stays on record as superseded history.`
  if (t.chosen_option === 'need_engineer') return 'Waiting for the engineer. The hold on setting it stays.'
  const nb = needByLine(t, tz)
  return `Two decisions disagree and the later one doesn't say it replaces the earlier one. Keep one${nb ? `; ${nb.charAt(0).toLowerCase()}${nb.slice(1)}` : ''}.`
}

/** The pre-check line after a proof photo: what was read, and who accepts it. */
export function proofVerdict(t: Ticket) {
  const pc = t.precheck
  if (!pc) return null
  if (pc.passed === true) {
    const bits = [t.proof.tag, t.proof.serial ? `S/N ${t.proof.serial}` : null, t.proof.room_id].filter(Boolean).join(', ')
    return { ok: true, text: `Pre-check passed: ${bits}. Waiting for the ${who(t.verifier_role)} to accept.` }
  }
  if (pc.passed === false) return { ok: false, text: `Pre-check did not match: ${pc.reasons.join(' ')}` }
  return { ok: true, text: `Proof received. Waiting for the ${who(t.verifier_role)} to read it.` }
}

// ---------------------------------------------------------------- store

interface WorkState {
  role: string
  pid: string
  tz: string
  status: 'idle' | 'loading' | 'ready' | 'offline'
  tickets: Ticket[]
  /** drafts that wait for the project manager (approve the move, accept as built), and picks between
   * conflicting decisions for the role with authority. Picks made this session stay, settled, until reload. */
  decide: Ticket[]
  picked: Record<string, Ticket>
  inbox: Notification[]
  busy: string | null
  error: string | null
  selected: string | null
  setRole: (r: string) => void
  start: (pid: string, tz?: string) => void
  refresh: () => Promise<void>
  select: (id: string | null) => void
  act: (t: Ticket, action: TicketActionName, extra?: { option_id?: string; note?: string }) => Promise<Envelope | null>
  approveMove: (t: Ticket) => Promise<void>
  pick: (t: Ticket, keep: string) => Promise<Ticket | null>
  proof: (t: Ticket, file: File) => Promise<Ticket | null>
  markRead: () => Promise<void>
}

let stop: (() => void) | null = null
let poll = 0
let timer = 0

export const useWork = create<WorkState>((set, get) => ({
  role: initialRole(),
  pid: 'alpha',
  tz: 'UTC',
  status: 'idle',
  tickets: [],
  decide: [],
  picked: {},
  inbox: [],
  busy: null,
  error: null,
  selected: null,

  setRole: (r) => {
    try {
      localStorage.setItem(ROLE_KEY, r)
    } catch {
      /* storage blocked */
    }
    set({ role: r, tickets: [], decide: [], inbox: [], picked: {} })
    void get().refresh()
  },

  start: (pid, tz) => {
    const first = get().status === 'idle' || get().pid !== pid
    set({ pid, ...(tz ? { tz } : {}) })
    if (!first) return
    set({ status: 'loading' })
    if (!tz)
      void fetch(`${API_URL}/api/projects`)
        .then((r) => r.json())
        .then((env: Envelope) => {
          const p = parseProjects(env).find((x) => x.id === pid)
          if (p?.timezone) set({ tz: p.timezone })
        })
        .catch(() => {})
    void get().refresh()
    stop?.()
    const kick = () => {
      window.clearTimeout(timer)
      timer = window.setTimeout(() => void get().refresh(), 250)
    }
    stop = openStream(
      pid,
      (event) => {
        if (event === 'ticket' || event === 'notification' || event === 'envelope') kick()
      },
      () => {
        // the stream dropped: fall back to a slow poll until it comes back
        if (!poll) poll = window.setInterval(() => void get().refresh(), 5000)
      },
    )
  },

  refresh: async () => {
    const { pid, role } = get()
    try {
      const pm = role === 'project_manager'
      const [tl, ib, everyone, flat] = await Promise.all([
        ticketsApi.list(pid, { role }),
        ticketsApi.inbox(pid, role),
        pm ? ticketsApi.list(pid, { state: 'draft' }) : Promise.resolve(null),
        ticketsApi.list(pid, { role, flat: true }),
      ])
      if (get().role !== role) return
      if (tl.status === 'error') throw new Error(tl.summary)
      const drafts = everyone ? ticketsOf(everyone).filter((t) => !isPick(t) && t.state === 'draft' && (t.options.length > 0 || t.drafts.some((d) => d.requires_approval))) : []
      // picks for the role with authority: open ones, plus the ones settled this session (shown greyed)
      const open = flat.status === 'error' ? [] : ticketsOf(flat).filter((t) => isPick(t) && t.doer.role === role && !pickedSide(t))
      const settled = Object.values(get().picked).filter((t) => t.doer.role === role && !open.some((o) => o.id === t.id))
      const decide = [...open, ...drafts]
      const ids = new Set([...decide, ...settled].map((t) => t.id))
      set({
        decide: [...settled, ...rank(decide, role)],
        tickets: rank(ticketsOf(tl).filter((t) => !ids.has(t.id)), role),
        inbox: ib.status === 'error' ? [] : notificationsOf(ib),
        status: 'ready',
        error: null,
      })
    } catch {
      set({ status: get().tickets.length ? 'ready' : 'offline' })
    }
  },

  select: (id) => set({ selected: id }),

  act: async (t, action, extra) => {
    const { pid, role } = get()
    set({ busy: t.id, error: null })
    try {
      const env = await ticketsApi.action(pid, t.id, action, { by_role: role, ...extra })
      if (env.status === 'error') set({ error: env.summary })
      await get().refresh()
      return env
    } catch (e) {
      set({ error: String((e as Error).message ?? e) })
      return null
    } finally {
      set({ busy: null })
    }
  },

  approveMove: async (t) => {
    const env = await get().act(t, 'choose_option', { option_id: 'move' })
    if (env && env.status !== 'error') await get().act(t, 'assign')
  },

  pick: async (t, keep) => {
    const { pid, role } = get()
    set({ busy: t.id, error: null })
    try {
      const env = await ticketsApi.pick(pid, t.id, { keep, by_role: role })
      if (env.status === 'error' || env.status === 'no_match') {
        set({ error: env.summary })
        return null
      }
      const done = ticketsOf(env)[0] ?? null
      if (done && pickedSide(done)) set({ picked: { ...get().picked, [done.id]: done } })
      await get().refresh()
      return done
    } catch (e) {
      set({ error: String((e as Error).message ?? e) })
      return null
    } finally {
      set({ busy: null })
    }
  },

  proof: async (t, file) => {
    const { pid, role } = get()
    set({ busy: t.id, error: null })
    try {
      const env = await ticketsApi.proof(pid, t.id, file, role)
      if (env.status === 'error') {
        set({ error: env.summary })
        return null
      }
      await get().refresh()
      return ticketsOf(env)[0] ?? null
    } catch (e) {
      set({ error: String((e as Error).message ?? e) })
      return null
    } finally {
      set({ busy: null })
    }
  },

  markRead: async () => {
    const { pid, role, inbox } = get()
    if (!inbox.some((n) => !n.read)) return
    set({ inbox: inbox.map((n) => ({ ...n, read: true })) })
    await ticketsApi.markRead(pid, role).catch(() => {})
  },
}))
