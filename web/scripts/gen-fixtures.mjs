// Generates the offline fixture bundle used when the Strata API is not reachable:
//   public/fixtures/drawings/<sheet>.svg     floor plans (rooms carry data-room, symbols data-tag)
//   public/fixtures/captures/...             synthetic site photos, voice notes, a site-walk video
//   src/fixtures/generated.json              layout + media metadata (bboxes, transcript timings)
// Synthetic only: no real people, voices are macOS `say`. Run: node scripts/gen-fixtures.mjs
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const PUB = path.join(ROOT, 'public/fixtures')
const TMP = path.join(ROOT, 'node_modules/.tmp/fixtures')
fs.mkdirSync(PUB, { recursive: true })
fs.mkdirSync(TMP, { recursive: true })
const SKIP_MEDIA = process.argv.includes('--no-media')

// ------------------------------------------------------------------ layout
const VIEW = { w: 1600, h: 1000 }

const LEVELS = [
  {
    id: 'L1',
    name: 'Level 1, yard and power',
    drawing: 'E-101',
    rooms: [
      ['L1-GATE-G1', 'Gate G1', 'gate', [40, 420, 100, 140]],
      ['L1-YARD-A', 'Laydown Yard A', 'laydown', [140, 100, 480, 380]],
      ['L1-GEN-YARD', 'Generator Yard', 'yard', [620, 100, 480, 380]],
      ['L1-SWGR-1S', 'Switchgear 1S', 'room', [1100, 100, 420, 320]],
      ['L1-WH-W1', 'Warehouse W1', 'warehouse', [140, 480, 480, 380]],
      ['L1-DOCK', 'Loading Dock', 'room', [620, 480, 280, 380]],
      ['L1-ELEC-1E', 'UPS Room 1E', 'room', [900, 480, 350, 380]],
      ['L1-FP-1F', 'Fire Pump 1F', 'room', [1250, 420, 270, 440]],
    ],
  },
  {
    id: 'L4',
    name: 'Level 4, data halls and mech',
    drawing: 'M-401',
    rooms: [
      ['L4-DH-4A', 'Data Hall 4A', 'room', [80, 100, 820, 480]],
      ['L4-MECH-401', 'Mech 401', 'room', [900, 100, 310, 330]],
      ['L4-MECH-402', 'Mech 402', 'room', [1210, 100, 310, 330]],
      ['L4-ELEC-4E', 'Electrical 4E', 'room', [900, 430, 310, 230]],
      ['L4-BATT-4F', 'Battery 4F', 'room', [1210, 430, 310, 230]],
      ['L4-CORR-4C', 'Corridor 4C', 'room', [80, 580, 820, 80]],
      ['L4-DH-4B', 'Data Hall 4B', 'room', [80, 660, 820, 200]],
      ['L4-PUMP-403', 'Pump 403', 'room', [900, 660, 310, 200]],
      ['L4-FRT-4', 'Freight Lobby 4', 'room', [1210, 660, 310, 200]],
    ],
  },
]

// [tag, type, manufacturer, model, attrs, room, x, y]
const EQUIPMENT = []
const eq = (tag, type, mfr, model, attrs, room, x, y) => EQUIPMENT.push({ tag, type, manufacturer: mfr, model, attrs, room, xy: [x, y] })
// L4
for (let i = 0; i < 8; i++) {
  const top = i < 4
  eq(`CRAH-4A-0${i + 1}`, 'CRAH', 'Vertiv', 'Liebert PDX PX070', { kw: 70 }, 'L4-DH-4A', 190 + (i % 4) * 200, top ? 145 : 535)
}
for (let i = 0; i < 12; i++) {
  eq(`PDU-4A-${String(i + 1).padStart(2, '0')}`, 'PDU', 'Vertiv', 'Liebert RX 300', { kva: 300 }, 'L4-DH-4A', 165 + (i % 6) * 130, i < 6 ? 285 : 400)
}
eq('CH-4A', 'Chiller', 'Trane', 'CVHF 400', { tons: 400, volts: 4160 }, 'L4-MECH-401', 985, 225)
eq('CH-4B', 'Chiller', 'Trane', 'CVHF 400', { tons: 400, volts: 4160 }, 'L4-MECH-401', 1125, 225)
eq('CH-4C', 'Chiller', 'Trane', 'CVHF 400', { tons: 400, volts: 4160 }, 'L4-MECH-402', 1300, 225)
eq('AHU-4-01', 'AHU', 'Daikin', 'Vision CAH035', { cfm: 14000 }, 'L4-MECH-402', 1440, 345)
eq('PNL-4E-01', 'Panelboard', 'Schneider', 'NQ 225A', { amps: 225 }, 'L4-ELEC-4E', 975, 500)
eq('PNL-4E-02', 'Panelboard', 'Schneider', 'NQ 225A', { amps: 225 }, 'L4-ELEC-4E', 1135, 500)
eq('XFMR-4E-01', 'Transformer', 'Schneider', 'EX 225kVA', { kva: 225 }, 'L4-ELEC-4E', 1055, 600)
for (let i = 0; i < 3; i++) eq(`BATT-4F-0${i + 1}`, 'Battery Cabinet', 'Eaton', 'VRLA 550', { kwh: 550 }, 'L4-BATT-4F', 1275 + i * 90, 500)
eq('UPS-4F-01', 'UPS', 'Eaton', '93PM 500', { kva: 500 }, 'L4-BATT-4F', 1365, 605)
for (let i = 0; i < 4; i++) eq(`CRAH-4B-0${i + 1}`, 'CRAH', 'Vertiv', 'Liebert PDX PX070', { kw: 70 }, 'L4-DH-4B', 190 + i * 200, 705)
for (let i = 0; i < 6; i++) eq(`PDU-4B-0${i + 1}`, 'PDU', 'Vertiv', 'Liebert RX 300', { kva: 300 }, 'L4-DH-4B', 165 + i * 130, 810)
eq('PMP-4-01', 'Pump', 'Armstrong', '4300 VIL', { hp: 75 }, 'L4-PUMP-403', 990, 720)
eq('PMP-4-02', 'Pump', 'Armstrong', '4300 VIL', { hp: 75 }, 'L4-PUMP-403', 1120, 720)
eq('PMP-4-03', 'Pump', 'Armstrong', '4300 VIL', { hp: 75 }, 'L4-PUMP-403', 990, 805)
eq('PMP-4-04', 'Pump', 'Armstrong', '4300 VIL', { hp: 75 }, 'L4-PUMP-403', 1120, 805)
// L1
eq('GEN-01', 'Generator', 'Caterpillar', 'C175-20 3MW', { kw: 3000 }, 'L1-GEN-YARD', 735, 200)
eq('GEN-02', 'Generator', 'Caterpillar', 'C175-20 3MW', { kw: 3000 }, 'L1-GEN-YARD', 985, 200)
eq('GEN-03', 'Generator', 'Caterpillar', 'C175-20 3MW', { kw: 3000 }, 'L1-GEN-YARD', 735, 380)
eq('GEN-04', 'Generator', 'Caterpillar', 'C175-20 3MW', { kw: 3000 }, 'L1-GEN-YARD', 985, 380)
eq('SWGR-1A', 'Switchgear', 'Square D', 'QED-2 4000A', { amps: 4000, volts: 480 }, 'L1-SWGR-1S', 1200, 180)
eq('SWGR-1B', 'Switchgear', 'Square D', 'QED-2 4000A', { amps: 4000, volts: 480 }, 'L1-SWGR-1S', 1420, 180)
eq('XFMR-1A', 'Transformer', 'Schneider', 'Power-Dry 2500kVA', { kva: 2500 }, 'L1-SWGR-1S', 1310, 260)
eq('ATS-1A', 'ATS', 'ASCO', '7000 Series 4000A', { amps: 4000 }, 'L1-SWGR-1S', 1200, 345)
eq('ATS-1B', 'ATS', 'ASCO', '7000 Series 4000A', { amps: 4000 }, 'L1-SWGR-1S', 1420, 345)
eq('UPS-1A', 'UPS', 'Eaton', '93PM 500', { kva: 500 }, 'L1-ELEC-1E', 990, 590)
eq('UPS-1B', 'UPS', 'Eaton', '93PM 500', { kva: 500 }, 'L1-ELEC-1E', 1160, 590)
eq('BATT-1E-01', 'Battery Cabinet', 'Eaton', 'VRLA 550', { kwh: 550 }, 'L1-ELEC-1E', 990, 760)
eq('BATT-1E-02', 'Battery Cabinet', 'Eaton', 'VRLA 550', { kwh: 550 }, 'L1-ELEC-1E', 1160, 760)
eq('FP-1', 'Fire Pump', 'Aurora', '481 1500gpm', { gpm: 1500 }, 'L1-FP-1F', 1385, 560)
eq('JP-1', 'Jockey Pump', 'Grundfos', 'CR 3-15', { gpm: 15 }, 'L1-FP-1F', 1385, 720)

// ------------------------------------------------------------------ drawings
const symbolFor = (type) => {
  if (/Chiller|AHU|CRAH|Pump/.test(type)) return 'circle'
  if (/Generator/.test(type)) return 'hex'
  return 'rect'
}

function drawingSvg(level) {
  const sheet = level.drawing
  const out = []
  out.push(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${VIEW.w} ${VIEW.h}" data-sheet="${sheet}" font-family="Helvetica, Arial, sans-serif">`)
  out.push(`<g id="grid" class="grid">`)
  const cols = 'ABCDEFGH'.split('')
  cols.forEach((c, i) => {
    const x = 80 + i * (1440 / 7)
    out.push(`<line x1="${x}" y1="60" x2="${x}" y2="900" class="grid-line"/>`)
    out.push(`<circle cx="${x}" cy="40" r="14" class="grid-bubble"/><text x="${x}" y="45" text-anchor="middle" font-size="13" class="grid-label">${c}</text>`)
  })
  for (let j = 0; j < 6; j++) {
    const y = 100 + j * 152
    out.push(`<line x1="20" y1="${y}" x2="1560" y2="${y}" class="grid-line"/>`)
    out.push(`<circle cx="1580" cy="${y}" r="14" class="grid-bubble"/><text x="1580" y="${y + 5}" text-anchor="middle" font-size="13" class="grid-label">${j + 1}</text>`)
  }
  out.push(`</g>`)
  out.push(`<g id="rooms">`)
  for (const [id, , kind, [x, y, w, h]] of level.rooms) {
    const sid = `rm-${id}`
    out.push(`<rect id="${sid}" data-room="${id}" data-kind="${kind}" x="${x}" y="${y}" width="${w}" height="${h}" class="room room-${kind}"/>`)
  }
  out.push(`</g><g id="walls" class="walls">`)
  const xs = level.rooms.map((r) => r[3])
  const minX = Math.min(...xs.map((r) => r[0]))
  const minY = Math.min(...xs.map((r) => r[1]))
  const maxX = Math.max(...xs.map((r) => r[0] + r[2]))
  const maxY = Math.max(...xs.map((r) => r[1] + r[3]))
  out.push(`<rect x="${minX}" y="${minY}" width="${maxX - minX}" height="${maxY - minY}" class="wall-outer" fill="none" stroke-width="6"/>`)
  // doors: small arcs on each room's bottom-left
  for (const [, , kind, [x, y, , h]] of level.rooms) {
    if (kind === 'gate' || kind === 'yard' || kind === 'laydown') continue
    const dx = x + 24
    const dy = y + h
    out.push(`<path d="M ${dx} ${dy} L ${dx} ${dy - 34} A 34 34 0 0 1 ${dx + 34} ${dy}" class="door" fill="none"/>`)
  }
  out.push(`</g><g id="labels">`)
  for (const [id, name, , [x, y, w, h]] of level.rooms) {
    const small = w < 140 || h < 100
    const lx = x + w / 2
    const ly = h < 120 ? y + h / 2 + 5 : y + h - 18
    out.push(`<text x="${lx}" y="${ly}" text-anchor="middle" font-size="${small ? 12 : 15}" class="room-label">${name.toUpperCase()}</text>`)
    if (!small) out.push(`<text x="${lx}" y="${ly + 15}" text-anchor="middle" font-size="10" class="room-id">${id}</text>`)
  }
  out.push(`</g><g id="equipment">`)
  for (const e of EQUIPMENT) {
    const room = level.rooms.find((r) => r[0] === e.room)
    if (!room) continue
    const [x, y] = e.xy
    const s = symbolFor(e.type)
    const r = e.type === 'Chiller' || e.type === 'Generator' ? 30 : 16
    if (s === 'circle') out.push(`<circle id="sym-${e.tag}" data-tag="${e.tag}" cx="${x}" cy="${y}" r="${r}" class="sym"/>`)
    else if (s === 'hex') {
      const pts = Array.from({ length: 6 }, (_, k) => {
        const a = (Math.PI / 3) * k
        return `${(x + r * Math.cos(a)).toFixed(1)},${(y + r * Math.sin(a)).toFixed(1)}`
      }).join(' ')
      out.push(`<polygon id="sym-${e.tag}" data-tag="${e.tag}" points="${pts}" class="sym"/>`)
    } else out.push(`<rect id="sym-${e.tag}" data-tag="${e.tag}" x="${x - r}" y="${y - r * 0.7}" width="${r * 2}" height="${r * 1.4}" class="sym"/>`)
  }
  out.push(`</g>`)
  // title block
  out.push(`<g id="titleblock"><rect x="1190" y="905" width="390" height="80" class="tb" fill="none"/><text x="1205" y="932" font-size="16" class="tb-title">HALCYON DC-1 · ${sheet}</text><text x="1205" y="955" font-size="11" class="tb-sub">${level.name.toUpperCase()} · FLOOR PLAN · REV 3</text><text x="1205" y="973" font-size="10" class="tb-sub">SCALE 1:100 · ISSUED FOR CONSTRUCTION</text></g>`)
  out.push(`<g id="north"><circle cx="70" cy="940" r="22" class="north" fill="none"/><path d="M70 922 L78 948 L70 942 L62 948 Z" class="north-arrow"/><text x="70" y="985" text-anchor="middle" font-size="11">N</text></g>`)
  out.push(`</svg>`)
  return out.join('\n')
}

fs.mkdirSync(path.join(PUB, 'drawings'), { recursive: true })
for (const level of LEVELS) fs.writeFileSync(path.join(PUB, 'drawings', `${level.drawing}.svg`), drawingSvg(level))

// ------------------------------------------------------------------ scenes (synthetic photos)
const W = 1280
const H = 960
const bboxOf = (x, y, w, h) => [x / W, y / H, (x + w) / W, (y + h) / H].map((v) => +v.toFixed(4))

const defs = `
<defs>
  <filter id="grain"><feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="2" stitchTiles="stitch"/><feColorMatrix values="0 0 0 0 0.5  0 0 0 0 0.5  0 0 0 0 0.5  0 0 0 0.22 0"/></filter>
  <radialGradient id="vig" cx="50%" cy="45%" r="75%"><stop offset="55%" stop-color="#000" stop-opacity="0"/><stop offset="100%" stop-color="#000" stop-opacity="0.65"/></radialGradient>
  <linearGradient id="wall" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#9aa1a8"/><stop offset="1" stop-color="#6f767d"/></linearGradient>
  <linearGradient id="floor" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#7d7f80"/><stop offset="1" stop-color="#4b4d4f"/></linearGradient>
  <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#9fb6c9"/><stop offset="1" stop-color="#d9dfe2"/></linearGradient>
  <linearGradient id="gravel" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#8d8577"/><stop offset="1" stop-color="#5e584f"/></linearGradient>
  <linearGradient id="metal" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#dfe3e6"/><stop offset="1" stop-color="#9ba3aa"/></linearGradient>
  <linearGradient id="cardboard" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#c7a575"/><stop offset="1" stop-color="#9a7a4c"/></linearGradient>
  <linearGradient id="wood" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#b8935a"/><stop offset="1" stop-color="#8c6b3c"/></linearGradient>
</defs>`
const finish = `<rect width="${W}" height="${H}" filter="url(#grain)"/><rect width="${W}" height="${H}" fill="url(#vig)"/>`
const interior = (extra = '') => `<rect width="${W}" height="560" fill="url(#wall)"/><polygon points="0,560 ${W},560 ${W},${H} 0,${H}" fill="url(#floor)"/>
<g stroke="#ffffff22" stroke-width="2">${Array.from({ length: 12 }, (_, i) => `<line x1="${i * 120 - 300}" y1="${H}" x2="${640 + (i - 6) * 30}" y2="560"/>`).join('')}</g>
<rect x="0" y="0" width="${W}" height="70" fill="#5b6168"/>${Array.from({ length: 6 }, (_, i) => `<rect x="${80 + i * 210}" y="18" width="120" height="16" fill="#f4f6f0" opacity="0.85"/>`).join('')}${extra}`
const box = (x, y, w, h, fill = 'url(#metal)', depth = 40) => `<g><polygon points="${x},${y} ${x + depth},${y - depth * 0.6} ${x + w + depth},${y - depth * 0.6} ${x + w},${y}" fill="#ffffff" opacity="0.25"/><polygon points="${x + w},${y} ${x + w + depth},${y - depth * 0.6} ${x + w + depth},${y + h - depth * 0.6} ${x + w},${y + h}" fill="#000" opacity="0.28"/><rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${fill}"/><rect x="${x}" y="${y}" width="${w}" height="${h}" fill="none" stroke="#00000055" stroke-width="2"/></g>`
const vents = (x, y, w, n = 8) => Array.from({ length: n }, (_, i) => `<rect x="${x}" y="${y + i * 12}" width="${w}" height="5" fill="#00000033"/>`).join('')
const label = (x, y, w, h, text, fs = 34, bg = '#f6f3e6', fg = '#111') => `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${bg}" stroke="#222" stroke-width="2"/><text x="${x + w / 2}" y="${y + h / 2 + fs * 0.35}" text-anchor="middle" font-family="Helvetica, Arial" font-weight="700" font-size="${fs}" fill="${fg}">${text}</text>`
const sign = (x, y, text) => label(x, y, 260, 70, text, 30, '#1f4e8c', '#fff')

const scenes = {}
const scene = (name, body, boxes = {}) => {
  scenes[name] = { svg: `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">${defs}${body}${finish}</svg>`, boxes }
}

// chiller set in Mech 402 (CH-4B)
scene(
  'chiller_402',
  interior(sign(940, 110, 'MECH 402')) +
    box(180, 330, 760, 380, 'url(#metal)', 60) +
    `<circle cx="330" cy="520" r="110" fill="#8c959c" stroke="#555" stroke-width="6"/><circle cx="330" cy="520" r="70" fill="#7a838a"/>` +
    vents(520, 380, 360, 10) +
    `<rect x="160" y="700" width="820" height="30" fill="#44484c"/>` +
    label(560, 610, 300, 70, 'CH-4B', 46) +
    box(1010, 400, 200, 300, '#8a9096', 30) +
    label(1040, 600, 140, 50, 'CH-4C', 28),
  { tag: bboxOf(560, 610, 300, 70), unit: bboxOf(180, 330, 760, 380), sign: bboxOf(940, 110, 260, 70), neighbor: bboxOf(1010, 400, 200, 300) },
)
// chiller nameplate close-up
scene(
  'chiller_nameplate',
  `<rect width="${W}" height="${H}" fill="#7f878d"/>` +
    `<rect x="170" y="150" width="940" height="660" rx="16" fill="#e8e4d4" stroke="#333" stroke-width="5"/>` +
    `<text x="640" y="250" text-anchor="middle" font-family="Helvetica" font-weight="800" font-size="72" fill="#1d1d1d">TRANE</text>` +
    [
      ['MODEL', 'CVHF 400'],
      ['SERIAL', 'L25K0412B'],
      ['CAPACITY', '400 TONS'],
      ['VOLTS', '4160 / 3 / 60'],
      ['EQUIP TAG', 'CH-4B'],
    ]
      .map(([k, v], i) => `<text x="230" y="${350 + i * 90}" font-family="Courier New" font-size="40" fill="#333">${k}</text><text x="620" y="${350 + i * 90}" font-family="Courier New" font-weight="700" font-size="44" fill="#111">${v}</text>`)
      .join('') +
    `<circle cx="200" cy="180" r="10" fill="#666"/><circle cx="1080" cy="180" r="10" fill="#666"/><circle cx="200" cy="780" r="10" fill="#666"/><circle cx="1080" cy="780" r="10" fill="#666"/>`,
  { model: bboxOf(600, 310, 420, 56), serial: bboxOf(600, 400, 420, 56), tag: bboxOf(600, 670, 420, 56), plate: bboxOf(170, 150, 940, 660) },
)
// packing slip (PDU short shipment)
scene(
  'slip_pdu',
  `<rect width="${W}" height="${H}" fill="#5b5550"/>` +
    `<g transform="rotate(-2 640 480)"><rect x="200" y="60" width="880" height="850" fill="#fbfaf5"/>` +
    `<text x="250" y="140" font-family="Helvetica" font-weight="800" font-size="44" fill="#111">PACKING LIST</text><text x="250" y="180" font-family="Helvetica" font-size="24" fill="#444">VERTIV · Ship ref SR-88210 · 17 NOV</text>` +
    `<text x="250" y="240" font-family="Courier New" font-size="26" fill="#222">PO NUMBER: PO-4471    DELIVERY: D-0204</text>` +
    `<line x1="250" y1="270" x2="1030" y2="270" stroke="#222" stroke-width="2"/>` +
    `<text x="250" y="310" font-family="Courier New" font-weight="700" font-size="24" fill="#222">LN  DESCRIPTION            ORD   SHIP</text>` +
    [
      ['1', 'RPP PANEL 225A', '4', '4'],
      ['2', 'PDU LIEBERT RX 300KVA', '12', '10'],
      ['3', 'PDU MOUNT KIT', '12', '12'],
    ]
      .map(([a, b, c, d], i) => `<text x="250" y="${360 + i * 56}" font-family="Courier New" font-size="24" fill="#222">${a.padEnd(4)}${b.padEnd(23)}${c.padStart(3)}   ${d.padStart(3)}</text>`)
      .join('') +
    `<ellipse cx="985" cy="408" rx="52" ry="30" fill="none" stroke="#c0392b" stroke-width="4"/>` +
    `<text x="250" y="720" font-family="Helvetica" font-style="italic" font-size="30" fill="#1a3c8c">2 PDU backordered, ETA 24 Nov</text>` +
    `<text x="250" y="820" font-family="Courier New" font-size="22" fill="#444">RECEIVED BY: GATE-G1 / ROLE warehouse_lead</text></g>`,
  { line2: bboxOf(240, 382, 800, 50), note: bboxOf(240, 685, 560, 50), header: bboxOf(240, 210, 800, 40) },
)
// PDU damaged crate
scene(
  'pdu_damaged',
  interior(sign(80, 110, 'DOCK L1')) +
    box(330, 300, 560, 440, 'url(#wood)', 70) +
    `<polygon points="820,300 890,300 960,258 960,420 890,470" fill="#5d4426"/><path d="M820 300 L870 360 L840 420 L890 470" stroke="#2b1d0f" stroke-width="8" fill="none"/>` +
    label(420, 520, 300, 70, 'PDU-4A-07', 38) +
    `<text x="420" y="640" font-family="Helvetica" font-weight="700" font-size="30" fill="#7a1d12">FRAGILE · THIS SIDE UP</text>` +
    `<rect x="300" y="740" width="640" height="26" fill="#3d3022"/>`,
  { damage: bboxOf(800, 250, 170, 230), tag: bboxOf(420, 520, 300, 70) },
)
// switchgear nameplate (spec mismatch: 3000A)
scene(
  'swgr_nameplate',
  `<rect width="${W}" height="${H}" fill="#2f3a44"/><rect x="0" y="0" width="${W}" height="${H}" fill="#4c5a66"/>` +
    `<rect x="230" y="190" width="820" height="580" rx="10" fill="#d7d9d6" stroke="#111" stroke-width="4"/>` +
    `<text x="640" y="280" text-anchor="middle" font-family="Helvetica" font-weight="800" font-size="56" fill="#0b5f2a">SQUARE D</text>` +
    [
      ['TYPE', 'QED-2 SWITCHBOARD'],
      ['DESIGNATION', 'SWGR-1A'],
      ['MAIN BUS', '3000 A'],
      ['VOLTAGE', '480Y/277 V'],
      ['SCCR', '100 kA'],
    ]
      .map(([k, v], i) => `<text x="290" y="${370 + i * 78}" font-family="Courier New" font-size="34" fill="#333">${k}</text><text x="640" y="${370 + i * 78}" font-family="Courier New" font-weight="700" font-size="38" fill="#111">${v}</text>`)
      .join(''),
  { bus: bboxOf(630, 500, 300, 52), tag: bboxOf(630, 422, 300, 52) },
)
// generator yard
scene(
  'gen_yard',
  `<rect width="${W}" height="520" fill="url(#sky)"/><polygon points="0,520 ${W},520 ${W},${H} 0,${H}" fill="url(#gravel)"/>` +
    box(80, 420, 500, 260, '#e0c23a', 70) +
    box(690, 440, 480, 240, '#e0c23a', 70) +
    vents(120, 460, 200, 9) +
    vents(730, 480, 200, 8) +
    label(360, 560, 180, 56, 'GEN-01', 30) +
    label(960, 570, 180, 56, 'GEN-02', 30) +
    `<rect x="60" y="680" width="560" height="30" fill="#77736b"/><rect x="670" y="680" width="520" height="30" fill="#77736b"/>`,
  { gen01: bboxOf(80, 420, 500, 260), gen02: bboxOf(690, 440, 480, 240) },
)
// CRAH installed in Data Hall 4A
scene(
  'crah_installed',
  interior(sign(920, 110, 'DATA HALL 4A')) +
    box(200, 260, 300, 480, '#e9ecee', 40) +
    vents(230, 300, 240, 14) +
    label(240, 640, 220, 56, 'CRAH-4A-03', 28) +
    box(620, 300, 260, 440, '#e9ecee', 36) +
    vents(645, 330, 210, 12) +
    label(650, 640, 200, 50, 'CRAH-4A-04', 24),
  { tag: bboxOf(240, 640, 220, 56), unit: bboxOf(200, 260, 300, 480) },
)
// unmatched crate
scene(
  'crate_unmatched',
  interior(sign(80, 110, 'WAREHOUSE W1')) +
    box(380, 330, 520, 400, 'url(#wood)', 70) +
    `<text x="640" y="470" text-anchor="middle" font-family="Courier New" font-weight="800" font-size="54" fill="#1b1b1b">UPS-BATT-07</text>` +
    `<text x="640" y="540" text-anchor="middle" font-family="Courier New" font-weight="700" font-size="40" fill="#1b1b1b">EATON · 48V STRING</text>` +
    `<text x="640" y="620" text-anchor="middle" font-family="Courier New" font-size="30" fill="#333">SHIP TO: HALCYON DC-1</text>`,
  { stencil: bboxOf(420, 420, 440, 140) },
)
// UPS still crated in warehouse (stale record)
scene(
  'ups_warehouse',
  interior(sign(980, 110, 'WAREHOUSE W1')) +
    box(150, 300, 520, 440, 'url(#cardboard)', 60) +
    label(250, 470, 320, 70, 'UPS-1B', 44) +
    `<text x="410" y="600" text-anchor="middle" font-family="Helvetica" font-size="28" fill="#3a2a10">EATON 93PM · 500 kVA</text>` +
    box(760, 380, 340, 360, 'url(#cardboard)', 50) +
    `<rect x="120" y="740" width="1040" height="24" fill="#3f3a33"/>`,
  { tag: bboxOf(250, 470, 320, 70), crate: bboxOf(150, 300, 520, 440) },
)
// AHU in wrong room (Mech 401)
scene(
  'ahu_401',
  interior(sign(80, 110, 'MECH 401')) +
    box(360, 320, 640, 380, '#cfd6da', 60) +
    vents(400, 360, 260, 12) +
    `<rect x="720" y="380" width="240" height="220" fill="#9aa3a9" stroke="#555" stroke-width="3"/>` +
    label(420, 610, 260, 60, 'AHU-4-01', 34),
  { tag: bboxOf(420, 610, 260, 60), unit: bboxOf(360, 320, 640, 380), sign: bboxOf(80, 110, 260, 70) },
)
// battery room not ready (no ceiling, open walls)
scene(
  'battery_room',
  `<rect width="${W}" height="560" fill="#8e8a82"/>` +
    Array.from({ length: 14 }, (_, i) => `<rect x="${i * 95}" y="0" width="12" height="560" fill="#b7b9bb"/>`).join('') +
    `<polygon points="0,560 ${W},560 ${W},${H} 0,${H}" fill="#6a6560"/>` +
    sign(80, 110, 'BATTERY 4F') +
    box(300, 420, 220, 300, '#2f3439', 30) +
    box(560, 420, 220, 300, '#2f3439', 30) +
    box(820, 420, 220, 300, '#2f3439', 30) +
    label(330, 560, 160, 44, 'BATT-4F-01', 22) +
    `<rect x="250" y="250" width="160" height="110" fill="#d9d3c4" opacity="0.7"/><text x="330" y="315" text-anchor="middle" font-family="Helvetica" font-weight="700" font-size="22" fill="#7a1d12">NO HVAC</text>`,
  { cabinets: bboxOf(300, 420, 740, 300), studs: bboxOf(0, 0, W, 360) },
)
// site walk frames
scene('walk_dh4a', interior(sign(940, 110, 'DATA HALL 4A')) + box(140, 280, 260, 460, '#e9ecee', 40) + box(470, 300, 240, 420, '#e9ecee', 36) + box(770, 320, 220, 380, '#e9ecee', 32) + vents(165, 320, 210, 14) + label(170, 650, 200, 50, 'CRAH-4A-01', 24) + label(490, 640, 200, 48, 'CRAH-4A-02', 22), { crah1: bboxOf(140, 280, 260, 460), crah2: bboxOf(470, 300, 240, 420) })
scene('walk_pdu', interior(sign(940, 110, 'DATA HALL 4A')) + Array.from({ length: 5 }, (_, i) => box(120 + i * 210, 380, 170, 330, '#3b4045', 24) + label(130 + i * 210, 560, 150, 40, `PDU-4A-0${i + 3}`, 20)).join(''), { row: bboxOf(120, 380, 1040, 330), pdu7: bboxOf(960, 380, 170, 330) })
scene(
  'walk_mech401',
  interior(sign(80, 110, 'MECH 401')) +
    `<rect x="0" y="170" width="${W}" height="120" fill="#a8b0b6" stroke="#555" stroke-width="3"/><text x="640" y="245" text-anchor="middle" font-family="Helvetica" font-weight="700" font-size="34" fill="#333">DUCT BANK 48x24</text>` +
    `<rect x="520" y="560" width="520" height="260" fill="none" stroke="#e8c33a" stroke-width="6" stroke-dasharray="24 14"/><text x="780" y="700" text-anchor="middle" font-family="Helvetica" font-weight="800" font-size="40" fill="#e8c33a">CH-4B PAD</text>` +
    box(100, 380, 340, 330, 'url(#metal)', 44) +
    label(150, 600, 220, 52, 'CH-4A', 32),
  { duct: bboxOf(0, 170, W, 120), pad: bboxOf(520, 560, 520, 260) },
)
scene('walk_mech402', interior(sign(940, 110, 'MECH 402')) + box(120, 360, 480, 340, 'url(#metal)', 50) + label(220, 600, 200, 56, 'CH-4C', 34) + `<rect x="700" y="560" width="460" height="240" fill="none" stroke="#e8c33a" stroke-width="5" stroke-dasharray="20 12"/><text x="930" y="690" text-anchor="middle" font-family="Helvetica" font-weight="700" font-size="34" fill="#f3f0e0">OPEN BAY</text>`, { bay: bboxOf(700, 560, 460, 240), ch4c: bboxOf(120, 360, 480, 340) })
scene('walk_pump', interior(sign(80, 110, 'PUMP 403')) + box(200, 470, 260, 240, '#2f5f9e', 30) + box(560, 470, 260, 240, '#2f5f9e', 30) + `<rect x="0" y="380" width="${W}" height="40" fill="#556" />` + label(240, 620, 180, 46, 'PMP-4-01', 26) + label(600, 620, 180, 46, 'PMP-4-02', 26), { p1: bboxOf(200, 470, 260, 240), p2: bboxOf(560, 470, 260, 240) })

// ------------------------------------------------------------------ audio scripts
const VOICE = { superintendent: 'Ralph', mep_coordinator: 'Samantha', warehouse_lead: 'Daniel', project_manager: 'Karen' }
const audioScripts = {
  voice_d5: [['warehouse_lead', "Warehouse here. The big Trane unit is on the dock, came in on the afternoon truck."], ['warehouse_lead', "Tag's covered by the shrink wrap, so I can't tell which chiller it is. Where do you want it?"]],
  meeting_d9: [
    ['project_manager', 'Quick one on CH-4B. Hold it. Do not set it in four oh two until structural signs off on the slab load.'],
    ['superintendent', 'We already set it Tuesday. That was the call on the walk.'],
    ['project_manager', 'Then we need the RFI out today, and nobody bolts it down until we hear back.'],
  ],
  walk_d4: [
    ['superintendent', 'Starting the level four walk. Data hall 4A, CRAH units one and two are set on the north wall.', 'walk_dh4a'],
    ['superintendent', 'PDU row A is in. Number seven has a crushed corner on the crate, already flagged.', 'walk_pdu'],
    ['mep_coordinator', 'Now mechanical four oh one. Look at this, the duct bank runs right over the CH-4B pad.', 'walk_mech401'],
    ['superintendent', "The header won't clear. We agreed, CH-4B goes in four oh two instead, next to CH-4C.", 'walk_mech402'],
    ['mep_coordinator', "I'll get the engineer to write it up. Moving on to the pump room.", 'walk_pump'],
  ],
}

const media = { images: {}, audio: {}, video: {} }

function dur(file) {
  return parseFloat(execFileSync('ffprobe', ['-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', file]).toString().trim())
}

async function renderScenes() {
  const browser = await chromium.launch()
  const page = await browser.newPage({ viewport: { width: W, height: H } })
  for (const [name, { svg, boxes }] of Object.entries(scenes)) {
    await page.setContent(`<html><body style="margin:0">${svg}</body></html>`)
    const out = path.join(TMP, `${name}.png`)
    await page.screenshot({ path: out, type: 'png' })
    media.images[name] = { boxes, w: W, h: H }
  }
  await browser.close()
}

function synthAudio(name, segs) {
  let t = 0
  const parts = []
  const out = []
  segs.forEach(([role, text, frame], i) => {
    const aiff = path.join(TMP, `${name}_${i}.aiff`)
    execFileSync('say', ['-v', VOICE[role], '-r', '178', '-o', aiff, text])
    const wav = path.join(TMP, `${name}_${i}.wav`)
    execFileSync('ffmpeg', ['-y', '-loglevel', 'error', '-i', aiff, '-ar', '44100', '-ac', '1', '-af', 'apad=pad_dur=0.6', wav])
    const d = dur(wav)
    out.push({ role, text, t_start: +t.toFixed(2), t_end: +(t + d - 0.6).toFixed(2), frame })
    parts.push(wav)
    t += d
  })
  const list = path.join(TMP, `${name}.txt`)
  fs.writeFileSync(list, parts.map((p) => `file '${p}'`).join('\n'))
  const joined = path.join(TMP, `${name}.wav`)
  execFileSync('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', list, '-c', 'copy', joined])
  return { segments: out, duration: +t.toFixed(2), wav: joined }
}

const copyImg = (name, dest) => {
  const target = path.join(PUB, dest)
  fs.mkdirSync(path.dirname(target), { recursive: true })
  execFileSync('ffmpeg', ['-y', '-loglevel', 'error', '-i', path.join(TMP, `${name}.png`), '-q:v', '3', target])
  media.images[name].file = dest
}

if (!SKIP_MEDIA) {
  await renderScenes()
  const placements = {
    gen_yard: 'captures/day1/IMG_0101.jpg',
    slip_pdu: 'captures/day2/SLIP_0204.jpg',
    pdu_damaged: 'captures/day2/IMG_0212.jpg',
    swgr_nameplate: 'captures/day3/NP_0307.jpg',
    chiller_402: 'captures/day6/IMG_0611.jpg',
    chiller_nameplate: 'captures/day6/NP_0612.jpg',
    crah_installed: 'captures/day7/IMG_0703.jpg',
    crate_unmatched: 'captures/day7/IMG_0719.jpg',
    ups_warehouse: 'captures/day8/IMG_0804.jpg',
    ahu_401: 'captures/day9/IMG_0902.jpg',
    battery_room: 'captures/day10/IMG_1001.jpg',
  }
  for (const [n, dest] of Object.entries(placements)) copyImg(n, dest)
  for (const n of ['walk_dh4a', 'walk_pdu', 'walk_mech401', 'walk_mech402', 'walk_pump']) copyImg(n, `captures/day4/frames/${n}.jpg`)

  for (const [name, segs] of Object.entries(audioScripts)) {
    const res = synthAudio(name, segs)
    if (name === 'walk_d4') {
      // video: each narration segment shows its frame with a slow push-in
      const inputs = []
      const filters = []
      res.segments.forEach((s, i) => {
        const len = (i < res.segments.length - 1 ? res.segments[i + 1].t_start : res.duration) - s.t_start
        s.frame_ts = +(s.t_start + Math.min(1.2, len / 2)).toFixed(2)
        inputs.push('-loop', '1', '-t', len.toFixed(3), '-i', path.join(TMP, `${s.frame}.png`))
        filters.push(`[${i}:v]scale=1280:960,zoompan=z='min(zoom+0.0008,1.12)':d=${Math.ceil(len * 25)}:s=1280x960:fps=25,setsar=1[v${i}]`)
      })
      const concat = res.segments.map((_, i) => `[v${i}]`).join('') + `concat=n=${res.segments.length}:v=1:a=0[v]`
      const outVid = path.join(PUB, 'captures/day4/WALK_L4.webm')
      fs.mkdirSync(path.dirname(outVid), { recursive: true })
      execFileSync('ffmpeg', ['-y', '-loglevel', 'error', ...inputs, '-i', res.wav, '-filter_complex', `${filters.join(';')};${concat}`, '-map', '[v]', '-map', `${res.segments.length}:a`, '-c:v', 'libvpx-vp9', '-b:v', '1400k', '-deadline', 'good', '-cpu-used', '4', '-c:a', 'libopus', '-b:a', '64k', '-shortest', outVid])
      media.video[name] = { file: 'captures/day4/WALK_L4.webm', duration: res.duration, segments: res.segments }
    } else {
      const dest = name === 'voice_d5' ? 'captures/day5/VN_0507.mp3' : 'captures/day9/MTG_0915.mp3'
      const target = path.join(PUB, dest)
      fs.mkdirSync(path.dirname(target), { recursive: true })
      execFileSync('ffmpeg', ['-y', '-loglevel', 'error', '-i', res.wav, '-c:a', 'libmp3lame', '-b:a', '96k', target])
      media.audio[name] = { file: dest, duration: res.duration, segments: res.segments }
    }
  }
}

const genPath = path.join(ROOT, 'src/fixtures/generated.json')
const prev = SKIP_MEDIA && fs.existsSync(genPath) ? JSON.parse(fs.readFileSync(genPath, 'utf8')).media : media
const layout = {
  view: VIEW,
  levels: LEVELS.map((l) => ({ id: l.id, name: l.name, drawing: l.drawing, rooms: l.rooms.map(([id, name, kind, rect]) => ({ id, name, kind, rect, svg_element_id: `rm-${id}` })) })),
  equipment: EQUIPMENT,
  media: prev,
}
fs.writeFileSync(genPath, JSON.stringify(layout, null, 1))
console.log('fixtures written:', Object.keys(scenes).length, 'scenes,', EQUIPMENT.length, 'equipment')
