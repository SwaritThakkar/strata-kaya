// Stand-in for POST /api/projects/{pid}/ask until the service ships it. It returns Envelopes
// with the exact AskAnswer shape. Where it can, it runs the real deterministic tools
// (where_is, what_was_decided) on the live API and phrases their result; for photo questions
// it replays recorded examples whose citations are real evidence ids from project alpha.
// Every turn it produces is flagged as a demo answer in the UI.
import { api } from '../api/client'
import type { AskAnswer, AskStep, DraftAction, Envelope, EntityRef, Evidence, Finding, Status } from '../types'
import recorded from './mockEvidence.json'
import { speakable } from './speak'

export interface AskInput {
  text?: string
  audio?: Blob | null
  image?: File | null
  room_hint?: string | null
  entity_hint?: string | null
  role?: string | null
}

const EVIDENCE = new Map((recorded as Evidence[]).map((e) => [e.id, e]))
const ev = (...ids: string[]) => ids.map((id) => EVIDENCE.get(id)).filter((e): e is Evidence => !!e)

let seq = 0
const rid = () => `req_demo_${Date.now().toString(36)}${(seq++).toString(36)}`
const SIM_NOW = '2027-03-10T18:00:00-05:00'

const eq = (tag: string): EntityRef => ({ id: `eq:${tag}`, type: 'Equipment', label: tag, tag })
const room = (id: string): EntityRef => ({ id: `room:${id}`, type: 'Room', label: id, tag: null })

function words(s: string, max = 40) {
  const w = s.split(/\s+/).filter(Boolean)
  return w.length <= max ? s : w.slice(0, max).join(' ').replace(/[,;:]$/, '') + '.'
}

interface Draft {
  question: string
  source: AskAnswer['question_source']
  text: string
  spoken?: string
  status: Status
  confidence: number
  human_question?: string | null
  evidence: Evidence[]
  steps: AskStep[]
  findings?: Finding[]
  entities?: EntityRef[]
  actions?: DraftAction[]
  grounded?: boolean
}

function envelope(d: Draft, latency: number): Envelope {
  const answer: AskAnswer = {
    question: d.question,
    question_source: d.source,
    transcript_evidence_id: null,
    image_evidence_id: null,
    text: d.text,
    spoken: words(speakable(d.spoken ?? d.text)),
    citations: d.evidence.map((e) => e.id),
    steps: d.steps,
    grounded: d.grounded ?? true,
    ...{ session_id: 'demo', follow_ups: d.status === 'no_match' ? ['Where is CH-4B?', 'What needs attention today?'] : ['Why?', 'What should I do?'] },
  }
  return {
    schema: 'strata/1.0',
    tool: 'ask_site',
    request_id: rid(),
    project_id: 'alpha',
    as_of: SIM_NOW,
    status: d.status,
    summary: d.text.split(/(?<=\.)\s/)[0],
    confidence: d.confidence,
    needs_human: d.status === 'needs_human',
    human_question: d.human_question ?? null,
    findings: d.findings ?? [],
    entities: d.entities ?? [],
    actions: d.actions ?? [],
    evidence: d.evidence,
    answer,
    telemetry: { latency_ms: latency, models: [] },
    provenance_hash: 'demo',
  }
}

// ---------------------------------------------------------------- recorded examples

function nameplateCH4B(question: string, source: AskAnswer['question_source']): Draft {
  return {
    question,
    source,
    status: 'ok',
    confidence: 0.9,
    text:
      'Yes, for now. The plate reads CH-4B, Trane CenTraVac CVHF, 1000 tons, serial L27C01452. The drawing still puts CH-4B in L4-MECH-402, but the Thursday 4 Mar coordination walk moved it to L3-MECH-302. The drawing, schedule A-1820 and submittal have not caught up, so an RFI is drafted.',
    spoken:
      'Yes. This is C H four B. The drawing says room four oh two, but Thursday’s walk moved it to mechanical three oh two. The records are out of date, so an RFI is drafted.',
    evidence: ev('ev_066fa5c98d60', 'ev_9aebc00abd07', 'ev_4bf740651ea4', 'ev_a5be516a54d6', 'ev_9b32eec7ffc7', 'ev_04354511d530', 'ev_ae7617d1af5b', 'ev_1593209def86'),
    steps: [
      { tool: 'extract_photo', args: { kind: 'nameplate' }, status: 'ok', summary: 'Read tag CH-4B, Trane CenTraVac CVHF, 1000 tons, serial L27C01452' },
      { tool: 'where_is', args: { query: 'CH-4B' }, status: 'ok', summary: 'CH-4B was last seen in L3-MECH-302. Specified for L4-MECH-402.' },
      { tool: 'what_was_decided', args: { topic: 'CH-4B' }, status: 'ok', summary: 'Thu 4 Mar: "CH-4B sets in mechanical 302, level three, instead of 402." Not reflected in records.' },
    ],
    entities: [eq('CH-4B'), room('L3-MECH-302'), room('L4-MECH-402')],
    actions: [
      {
        id: 'act_demo_rfi_ch4b',
        kind: 'rfi',
        title: 'RFI: CH-4B relocated from L4-MECH-402 to L3-MECH-302',
        to_role: 'project_engineer',
        body: 'Decision at the 4 Mar coordination walk set CH-4B in L3-MECH-302. Update M-401 / M-301, schedule A-1820 and submittal SUB-236416-002.',
        status: 'draft',
        requires_approval: true,
      },
    ],
  }
}

function slipPO30119(question: string, source: AskAnswer['question_source']): Draft {
  return {
    question,
    source,
    status: 'ok',
    confidence: 0.82,
    text:
      'Yes, one short. This is the Vertiv bill of lading for PO-30119 line 1, Liebert CW CW114 CRAH units. The order is for 6. The receiver’s note says 5 came off the truck. Hold the sign-off and open an OS&D claim for one unit.',
    spoken: 'Yes, one unit short. The order is for six Liebert units and five arrived. Hold the sign off and open a shortage claim.',
    evidence: ev('ev_f0377f2eadc7', 'ev_14e2a5362cec', 'ev_7ce6eedf06f5', 'ev_f49e59dfacd4'),
    steps: [
      { tool: 'extract_photo', args: { kind: 'slip' }, status: 'ok', summary: 'Read PO-30119, line 1 Liebert CW CW114, receiver note: 5 received' },
      { tool: 'po_line', args: { po: 'PO-30119', line: 1 }, status: 'ok', summary: 'PO-30119 line 1 orders 6 ea, delivery DEL-0408 expected 2 Mar' },
    ],
    entities: [{ id: 'po:PO-30119#1', type: 'POLine', label: 'PO-30119 line 1', tag: null }],
    actions: [
      {
        id: 'act_demo_osd_30119',
        kind: 'osd_claim',
        title: 'OS&D claim: PO-30119 line 1, 1 of 6 short',
        to_role: 'project_engineer',
        body: 'Bill of lading lists 6 shipped; receiver counted 5 at Gate 1 on 2 Mar.',
        status: 'draft',
        requires_approval: true,
      },
    ],
  }
}

function decisionChiller(question: string, source: AskAnswer['question_source']): Draft {
  return {
    question,
    source,
    status: 'ok',
    confidence: 0.9,
    text:
      'Nothing about the chillers was decided on Tuesday 2 Mar. The chiller decision came on Thursday 4 Mar at the coordination walk: CH-4B sets in L3-MECH-302 on level three instead of L4-MECH-402. The trailer whiteboard repeats it. The decision on Tuesday was about PDU-2B, and Thursday reversed it.',
    spoken:
      'Nothing on Tuesday. On Thursday the superintendent moved chiller C H four B to mechanical three oh two instead of four oh two. Tuesday’s call was about a P D U, and it was reversed.',
    evidence: ev('ev_a5be516a54d6', 'ev_243b1ae957e2', 'ev_4adcbfe9b3f6', 'ev_0b1fa41bda01'),
    steps: [
      { tool: 'what_was_decided', args: { topic: 'chiller', since: '2027-03-02', until: '2027-03-02T23:59' }, status: 'no_match', summary: '0 decisions about chillers on 2 Mar' },
      { tool: 'what_was_decided', args: { topic: 'CH-4B' }, status: 'ok', summary: '1 decision: "CH-4B sets in mechanical 302, level three, instead of 402." (4 Mar)' },
    ],
    entities: [eq('CH-4B'), room('L3-MECH-302')],
  }
}

function conflictCRAH(question: string, source: AskAnswer['question_source']): Draft {
  return {
    question,
    source,
    status: 'needs_human',
    confidence: 0.42,
    text:
      'Two decisions disagree on CRAH-102-02, the unit damaged on arrival. On Thursday 4 Mar the MEP coordinator said to send it back on an RMA and not set it. On Friday 5 Mar the mechanical foreman said to keep it, swap the side panel on site and set it in L1-DH-102. Neither cancels the other.',
    spoken: 'Two calls disagree. Thursday, the M E P coordinator said send it back. Friday, the mechanical foreman said keep it and set it Monday. Someone has to decide.',
    human_question: 'Return CRAH-102-02 on the RMA (MEP coordinator, 4 Mar) or keep it and set it in L1-DH-102 (mechanical foreman, 5 Mar)? Who has the call?',
    evidence: ev('ev_ed3960b55115', 'ev_f4e1a13046b6', 'ev_478804802b6a', 'ev_bf5f4a2dd4a7', 'ev_772d1928443a', 'ev_67d5c4c1e01f'),
    steps: [
      { tool: 'what_was_decided', args: { topic: 'CRAH-102-02' }, status: 'needs_human', summary: '2 decisions by different roles contradict each other' },
      { tool: 'where_is', args: { query: 'CRAH-102-02' }, status: 'ok', summary: 'Last seen at L1-DOCK-120 with a damage hold tag (2 Mar)' },
    ],
    entities: [eq('CRAH-102-02'), room('L1-DH-102')],
  }
}

function whereGEN02Offline(question: string, source: AskAnswer['question_source']): Draft {
  return {
    question,
    source,
    status: 'needs_human',
    confidence: 0.5,
    text: 'GEN-02 has not been seen on site yet. The plan puts it in SITE-YARD-GEN, the generator yard, on drawing C-101. Schedule A-1020 sets GEN-01 and GEN-02 on their pads.',
    spoken: 'Nobody has photographed generator two yet. The plan puts it in the generator yard.',
    human_question: 'Can someone at the generator yard confirm GEN-02 is on its pad and send a nameplate photo?',
    evidence: ev('ev_04ca1b2293c5', 'ev_3e910e380f49', 'ev_6cacb5b20cf9'),
    steps: [{ tool: 'where_is', args: { query: 'GEN-02' }, status: 'needs_human', summary: 'GEN-02 has not been seen on site yet. Specified for SITE-YARD-GEN.' }],
    entities: [eq('GEN-02')],
  }
}

// ---------------------------------------------------------------- understanding the question

const TAG = /\b(CH-4[ABC]|GEN-0[123]|TX-[12]|SWGR-MV-1|SWBD-1[AB]|ATS-[12]|CRAH-10[12]-0[123]|PDU-[12][AB]|UPS-2[AB]|BATT-2[AB]|BUS-1[AB]|P-CHW-[12]|P-CW-[12])\b/i
const ORD: Record<string, number> = { first: 1, '1st': 1, one: 1, second: 2, '2nd': 2, two: 2, third: 3, '3rd': 3, three: 3 }
const FAMILY: [RegExp, (n: number) => string | null][] = [
  [/generator|genset/, (n) => (n <= 3 ? `GEN-0${n}` : null)],
  [/chiller/, (n) => (n <= 3 ? `CH-4${'ABC'[n - 1]}` : null)],
  [/transformer/, (n) => (n <= 2 ? `TX-${n}` : null)],
  [/\bups\b/, (n) => (n <= 2 ? `UPS-2${'AB'[n - 1]}` : null)],
  [/switchboard/, (n) => (n <= 2 ? `SWBD-1${'AB'[n - 1]}` : null)],
]

export function resolveTag(q: string): string | null {
  const m = q.match(TAG)
  if (m) return m[1].toUpperCase()
  const s = q.toLowerCase()
  if (/\b102[- ]?0?2\b/.test(s)) return 'CRAH-102-02'
  const o = s.match(/\b(first|1st|one|second|2nd|two|third|3rd|three)\b/)
  for (const [re, f] of FAMILY) if (re.test(s)) return o ? f(ORD[o[1]]) : null
  return null
}

const AUDIO_DEMO = [
  'Where is the second generator right now?',
  'What did we decide about the chiller on Tuesday?',
  'Are we sending 102-02 back or keeping it?',
]
let audioTurn = 0

async function live<T>(p: Promise<T>): Promise<T | null> {
  try {
    return await p
  } catch {
    return null
  }
}

function fromTool(question: string, source: AskAnswer['question_source'], tool: string, args: Record<string, unknown>, env: Envelope): Draft {
  const cited = new Set<string>()
  for (const f of env.findings) for (const c of [f.expected, f.observed, f.decision]) c?.evidence_ids.forEach((i) => cited.add(i))
  const evidence = env.evidence.filter((e) => cited.size === 0 || cited.has(e.id)).slice(0, 8)
  return {
    question,
    source,
    status: env.status,
    confidence: env.confidence,
    human_question: env.human_question,
    text: env.summary,
    evidence,
    steps: [{ tool, args, status: env.status, summary: env.summary }],
    findings: env.findings,
    entities: env.entities,
    actions: env.actions,
  }
}

/** Answers like the real endpoint would, from recorded examples and the live deterministic tools. */
export async function mockAsk(pid: string, input: AskInput): Promise<Envelope> {
  const t0 = performance.now()
  const hasImage = !!input.image
  const hasAudio = !!input.audio
  let q = (input.text ?? '').trim()
  if (!q && hasAudio) q = AUDIO_DEMO[audioTurn++ % AUDIO_DEMO.length]
  if (!q && hasImage) q = 'What is this?'
  const source: AskAnswer['question_source'] = [!!input.text?.trim(), hasAudio, hasImage].filter(Boolean).length > 1 ? 'mixed' : hasAudio ? 'audio' : hasImage ? 'image' : 'text'
  const s = q.toLowerCase()
  const tag = resolveTag(q)

  await new Promise((r) => setTimeout(r, 650 + Math.random() * 500))
  let d: Draft

  if (hasImage && /short|missing|deliver|slip|count|received|bol|bill of lading/.test(s)) d = slipPO30119(q, source)
  else if (hasImage) d = nameplateCH4B(q, source)
  else if (tag === 'CRAH-102-02' || /\brma\b|send (it )?back|keep(ing)? it/.test(s)) d = conflictCRAH(q, source)
  else if (/decid|decision|agreed|said|call on/.test(s) && (/chiller|trane/.test(s) || tag?.startsWith('CH-'))) d = decisionChiller(q, source)
  else if (/decid|decision|agreed|said/.test(s) && tag) {
    const env = await live(api.decisions(pid, tag))
    d = env ? fromTool(q, source, 'what_was_decided', { topic: tag }, env) : noMatch(q, source, `No decisions about ${tag} are available offline.`)
  } else if (tag) {
    const env = await live(api.where(pid, tag))
    if (env && env.tool !== 'error') d = fromTool(q.includes(tag) ? q : `${q} (${tag})`, source, 'where_is', { query: tag }, env)
    else if (tag === 'GEN-02') d = whereGEN02Offline(q, source)
    else d = noMatch(q, source, `Strata can't reach the project records to look up ${tag}.`)
  } else d = noMatch(q, source)

  return envelope(d, Math.round(performance.now() - t0))
}

function noMatch(q: string, source: AskAnswer['question_source'], why?: string): Draft {
  return {
    question: q,
    source,
    status: 'no_match',
    confidence: 0,
    text: why ?? 'Nothing in the project records matches that, so Strata will not guess. Name a tag like CH-4B or GEN-02, a room like L3-MECH-302, or attach a photo of the nameplate or slip.',
    spoken: why ?? 'I couldn’t match that to anything in the records. Try a tag or a room number, or send a photo of the nameplate.',
    evidence: [],
    steps: [{ tool: 'resolve', args: { query: q }, status: 'no_match', summary: 'No tag, room or photo to resolve' }],
    grounded: true,
  }
}
