// Story data: a static export of real engine output (web/src/story/data/export.py),
// so the page works without the API running.

export type Level = { id: string; name: string; drawing: string }
export type Room = { id: string; label: string; level: string | null; xy: [number, number] | null; kind: string | null }
export type Equip = { tag: string; level: string | null; room: string | null; xy: [number, number] | null; type: string | null }
export type CapEvidence = {
  id: string
  source: string
  kind: string
  bbox: [number, number, number, number] | null
  t: [number | null, number | null]
  frame_ts: number | null
  excerpt: string | null
  by: string | null
  node: string
}
export type Capture = {
  id: string
  label: string
  room: string | null
  tags: string[]
  decided: string[]
  decided_rooms: string[]
  obs: number
  evidence: CapEvidence[]
  t: string
  kind: string
  file: string
  hint: string | null
}
export type Day = {
  day: number
  as_of: string
  nodes: number
  edges: number
  layers: Record<string, number>
  findings: Record<string, number>
}
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Envelope = Record<string, any>

export type StoryData = {
  exported_at: string
  replay_summary: string
  days: Day[]
  levels: Level[]
  rooms: Room[]
  equipment: Equip[]
  captures: Capture[]
  star: Envelope | null
  where_ch4b: Envelope
}

export type Waveforms = Record<string, { duration: number; peaks: number[] }>

export type EvalCode = { expected: number; predicted: number; matched: number; precision: number; recall: number; f1: number }
export type EvalReport = {
  project_id: string
  label?: string
  provider: string
  extraction_coverage: { captures: number; with_extraction: number; complete: boolean }
  findings: { expected: number; predicted: number; matched: number; precision: number; recall: number; f1: number; per_code: Record<string, EvalCode> }
  links: { correct?: number; total?: number; accuracy?: number } & Record<string, unknown>
  queries: { passed?: number; total?: number } & Record<string, unknown>
  hallucination_audit: { violations?: number; references?: number; checked?: number } & Record<string, unknown>
  telemetry: Record<string, unknown>
}

const BASE = '/story/'

async function getJSON<T>(name: string): Promise<T | null> {
  try {
    const r = await fetch(BASE + name)
    if (!r.ok) return null
    return (await r.json()) as T
  } catch {
    return null
  }
}

export type Bundle = { data: StoryData; waves: Waveforms; evals: EvalReport[] }

export async function loadBundle(): Promise<Bundle | null> {
  const [data, waves, alpha, bravo, bravoFixed] = await Promise.all([
    getJSON<StoryData>('story.json'),
    getJSON<Waveforms>('waveforms.json'),
    getJSON<EvalReport>('eval-alpha.json'),
    getJSON<EvalReport>('eval-bravo.json'),
    getJSON<EvalReport>('eval-bravo_after_fixes.json'),
  ])
  if (!data) return null
  return { data, waves: waves ?? {}, evals: [alpha, bravo, bravoFixed].filter(Boolean) as EvalReport[] }
}

export const media = (source: string) => {
  const base = source.split('/').pop()!.replace(/\.(jpg|jpeg|png)$/i, '')
  return `${BASE}media/${base}.webp`
}

export const drawing = (sheetPath: string) => `${BASE}drawings/${sheetPath.split('/').pop()}`

const DOW = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** Site-local wall clock from an ISO string with offset ("2027-03-07T09:12:00-05:00"). */
export function siteTime(iso: string) {
  const m = iso.match(/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/)
  if (!m) return { day: '', time: '', date: new Date(iso) }
  const [, y, mo, d, h, mi] = m
  const date = new Date(Date.UTC(+y, +mo - 1, +d))
  return { day: `${DOW[date.getUTCDay()]} ${+d} ${MON[+mo - 1]}`, time: `${h}:${mi}`, date }
}

/** mm:ss for a seconds value. */
export const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`
