// Drone flights through Project Alpha, rendered frame by frame (see render-flight.mjs).
// Every nameplate and sign matches data/projects/alpha/planned/*.csv; CRAH-101-03 sits in Data Hall 102
// (the wrong-room scenario) and the TX-2 plate reads 2500 kVA (the spec mismatch already in truth).
import * as THREE from './three.module.js'

const W = 1280, H = 720
const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true })
renderer.setSize(W, H)
renderer.setPixelRatio(1)
renderer.shadowMap.enabled = true
renderer.shadowMap.type = THREE.PCFSoftShadowMap
renderer.toneMapping = THREE.ACESFilmicToneMapping
renderer.toneMappingExposure = 1.05
document.body.appendChild(renderer.domElement)
const scene = new THREE.Scene()
scene.background = new THREE.Color(0xc4ccd6)
scene.fog = new THREE.Fog(0xc4ccd6, 60, 220)
const camera = new THREE.PerspectiveCamera(58, W / H, 0.1, 400)
scene.add(new THREE.HemisphereLight(0xeaf2ff, 0x5a5850, 1.3))
const sun = new THREE.DirectionalLight(0xfff1dc, 2.2)
sun.position.set(40, 70, 50)
sun.castShadow = true
sun.shadow.mapSize.set(4096, 4096)
Object.assign(sun.shadow.camera, { left: -80, right: 80, top: 80, bottom: -80, far: 260 })
sun.shadow.bias = -0.0006
sun.shadow.normalBias = 0.04
sun.target.position.set(40, 0, 0)
scene.add(sun, sun.target)

const lam = (c) => new THREE.MeshLambertMaterial({ color: c })
function box(w, h, d, c, x, y, z) {
  const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), lam(c))
  m.position.set(x, y + h / 2, z)
  m.castShadow = m.receiveShadow = true
  scene.add(m)
  return m
}
function textPlane(lines, w, h, x, y, z, { bg = '#f4f1e8', fg = '#111', border = '#222', ry = 0 } = {}) {
  const cw = 1024, ch = Math.round((1024 * h) / w)
  const c = document.createElement('canvas')
  c.width = cw
  c.height = ch
  const g = c.getContext('2d')
  g.fillStyle = bg
  g.fillRect(0, 0, cw, ch)
  g.lineWidth = 14
  g.strokeStyle = border
  g.strokeRect(7, 7, cw - 14, ch - 14)
  g.fillStyle = fg
  g.textAlign = 'center'
  g.textBaseline = 'middle'
  const total = lines.reduce((s, l) => s + l.size * 1.18, 0)
  let yy = ch / 2 - total / 2
  for (const l of lines) {
    g.font = `${l.bold ? 800 : 600} ${l.size}px Helvetica, Arial, sans-serif`
    yy += (l.size * 1.18) / 2
    g.fillText(l.text, cw / 2, yy, cw - 60)
    yy += (l.size * 1.18) / 2
  }
  const tex = new THREE.CanvasTexture(c)
  tex.anisotropy = 8
  tex.colorSpace = THREE.SRGBColorSpace
  const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ map: tex }))
  m.position.set(x, y, z)
  m.rotation.y = ry
  scene.add(m)
  return m
}

// ------------------------------------------------------------------ building blocks
const TYPES = {
  generator: { w: 6, h: 2.6, d: 2.4, c: 0xd8b03a },
  transformer: { w: 2.8, h: 2.2, d: 2.6, c: 0x7d8a78 },
  switchboard: { w: 4.2, h: 2.3, d: 1.0, c: 0x9aa0a6 },
  switchgear: { w: 4.8, h: 2.4, d: 1.4, c: 0x8d969e },
  ats: { w: 1.8, h: 2.3, d: 1.0, c: 0x9aa0a6 },
  crah: { w: 2.6, h: 2.0, d: 1.0, c: 0xe6e6e2 },
  pdu: { w: 1.9, h: 2.0, d: 1.0, c: 0x3d4146 },
  pump: { w: 1.8, h: 1.1, d: 1.0, c: 0x2f62a8 },
  chiller: { w: 7, h: 2.8, d: 2.6, c: 0x8e9aa6 },
}
// unit on the north side of the flight line at x, back to the wall at zBack, plate facing +z
function unit(type, x, zFront, plate) {
  const t = TYPES[type]
  box(t.w, t.h, t.d, t.c, x, 0, zFront - t.d / 2)
  if (type === 'generator' || type === 'transformer' || type === 'chiller') box(t.w + 1, 0.25, t.d + 1, 0xa8a8a2, x, -0.2, zFront - t.d / 2)
  const py = Math.min(t.h - 0.55, 1.45)
  // the plate stands proud of short units on a post so it is at drone eye height
  textPlane(plate, 1.5, 0.95, x, Math.max(py, 1.0), zFront + 0.03)
  return { x, z: zFront, py: Math.max(py, 1.0) }
}
function sign(lines, x, y, z, ry = 0, w = 4.2, h = 1.5) {
  return textPlane(lines, w, h, x, y, z, { bg: '#1d4f91', fg: '#ffffff', border: '#ffffff', ry })
}
function roomShell(x0, x1, zN, zS, hgt, floorC = 0x9c9c98) {
  box(x1 - x0, 0.05, zS - zN, floorC, (x0 + x1) / 2, 0, (zN + zS) / 2)
  box(x1 - x0, hgt, 0.3, 0xcfcac0, (x0 + x1) / 2, 0, zN) // north wall
  box(x1 - x0, hgt, 0.3, 0xcfcac0, (x0 + x1) / 2, 0, zS) // south wall
  for (const xw of [x0, x1]) {
    // west/east walls with a 3.4 m wide, 3.2 m high doorway on the flight line (z = 0)
    const dz = 1.7
    box(0.3, hgt, (0 - dz) - zN, 0xcfcac0, xw, 0, (zN + (0 - dz)) / 2)
    box(0.3, hgt, zS - dz, 0xcfcac0, xw, 0, (zS + dz) / 2)
    box(0.3, hgt - 3.2, 2 * dz, 0xcfcac0, xw, 3.2, 0)
  }
  box(x1 - x0, 0.2, zS - zN, 0xe0ddd5, (x0 + x1) / 2, hgt, (zN + zS) / 2) // ceiling
  const l = new THREE.PointLight(0xffffff, 60, 30, 1.4)
  l.position.set((x0 + x1) / 2, hgt - 0.5, 0)
  scene.add(l)
}
function room(x0, name, id, units, { len = 24 } = {}) {
  const x1 = x0 + len
  roomShell(x0, x1, -6, 6, 4.6)
  // the room sign over the west doorway, facing the drone as it arrives (-x)
  sign([{ text: name, size: 150, bold: true }, { text: id, size: 110 }], x0 - 0.17, 3.9, 0, -Math.PI / 2, 4.6, 1.3)
  return units.map(([type, dx, plate]) => ({ ...unit(type, x0 + dx, -3.2, plate), x0 }))
}
const plate = (tag, l2, l3) => [{ text: tag, size: 170, bold: true }, { text: l2, size: 74 }, { text: l3, size: 74 }]

function shots(K) {
  return {
    look: (u, t, hold = 1.6) => {
      K.push({ t, p: [u.x - 0.2, u.py + 0.25, u.z + 2.7], l: [u.x, u.py, u.z] })
      K.push({ t: t + hold, p: [u.x + 0.2, u.py + 0.25, u.z + 2.6], l: [u.x, u.py, u.z] })
    },
    signShot: (x, y, z, t, dist = 5.2) => {
      K.push({ t, p: [x - dist, y - 0.4, z + 0.2], l: [x, y, z] })
      K.push({ t: t + 1.9, p: [x - dist + 1.2, y - 0.5, z + 0.2], l: [x, y, z] })
    },
    // transit: the drone turns away from the next door so its sign is only read up close
    away: (t, p, l) => K.push({ t, p, l }),
  }
}

// ------------------------------------------------------------------ the two flights
export const FLIGHTS = {
  A: () => {
    // yard (outdoor), generator pads, then L1: data hall 101, data hall 102
    box(400, 0.02, 200, 0x6e6e6a, 100, -0.03, 0)
    for (let x = -20; x < 34; x += 4) box(0.08, 1.8, 0.08, 0x444444, x, 0, -9)
    sign([{ text: 'GENERATOR YARD', size: 150, bold: true }, { text: 'SITE-YARD-GEN', size: 110 }], 0, 1.4, -4, 0, 4.4, 1.5)
    box(0.15, 0.7, 0.15, 0x333333, 0, 0, -4.05)
    const g1 = unit('generator', 10, -3.6, plate('GEN-01', 'CATERPILLAR 3516C', '2500 ekW STANDBY  480Y/277V'))
    const g2 = unit('generator', 20, -3.6, plate('GEN-02', 'CATERPILLAR 3516C', '2500 ekW STANDBY  480Y/277V'))
    box(80, 14, 0.4, 0xbdb8ad, 75, 0, -14) // building facade behind
    const h1 = room(40, 'DATA HALL 101', 'L1-DH-101', [
      ['crah', 6, plate('CRAH-101-01', 'VERTIV Liebert CW CW114', '132 kW  460V/3ph/60Hz')],
      ['crah', 12, plate('CRAH-101-02', 'VERTIV Liebert CW CW114', '132 kW  460V/3ph/60Hz')],
      ['pdu', 18, plate('PDU-1A', 'VERTIV Liebert PPC', '500 kVA  480V / 208-120V')],
    ])
    const h2 = room(72, 'DATA HALL 102', 'L1-DH-102', [
      ['pdu', 6, plate('PDU-2B', 'VERTIV Liebert PPC', '500 kVA  480V / 208-120V')],
      ['crah', 12, plate('CRAH-102-01', 'VERTIV Liebert CW CW114', '132 kW  460V/3ph/60Hz')],
      ['crah', 18, plate('CRAH-101-03', 'VERTIV Liebert CW CW114', '132 kW  460V/3ph/60Hz')],
    ])
    const K = []
    const { look, signShot, away } = shots(K)
    K.push({ t: 0, p: [-8, 7, 9], l: [0, 1.4, -4] })
    K.push({ t: 1.2, p: [-1, 2.2, 1.2], l: [0, 1.4, -4] })
    K.push({ t: 2.6, p: [0, 1.6, 0.6], l: [0, 1.4, -4] })
    look(g1, 3.4); look(g2, 6.0)
    away(9.4, [28, 2.6, 3.5], [29, 0.3, 14])
    signShot(40 - 0.17, 3.9, 0, 12.0)
    look(h1[0], 14.6); look(h1[1], 17.0); look(h1[2], 19.4)
    away(22.4, [60, 2.4, 1.5], [60.5, 0.3, 12])
    signShot(72 - 0.17, 3.9, 0, 25.0)
    look(h2[0], 27.6); look(h2[1], 30.0); look(h2[2], 32.4, 2.2)
    K.push({ t: 36.8, p: [93, 3.4, 4.5], l: [90, 1.2, -3.2] })
    return K
  },
  B: () => {
    // transformer yard (outdoor), then L1 MV switchgear 110, L3 pump room 301, L3 mechanical 302
    box(400, 0.02, 200, 0x707068, 100, -0.03, 0)
    for (let x = -20; x < 34; x += 4) box(0.08, 1.8, 0.08, 0x444444, x, 0, -9)
    sign([{ text: 'TRANSFORMER YARD', size: 140, bold: true }, { text: 'SITE-YARD-TX', size: 110 }], 0, 1.4, -4, 0, 4.4, 1.5)
    box(0.15, 0.7, 0.15, 0x333333, 0, 0, -4.05)
    const t1 = unit('transformer', 9, -3.4, plate('TX-1', 'EATON COOPER POWER', '3000 kVA  13800 Delta - 480Y/277'))
    const t2 = unit('transformer', 18, -3.4, plate('TX-2', 'EATON COOPER POWER', '2500 kVA  13800 Delta - 480Y/277'))
    box(80, 14, 0.4, 0xbdb8ad, 75, 0, -14)
    const mv = room(40, 'MV SWITCHGEAR ROOM 110', 'L1-ELEC-110', [
      ['switchgear', 10, plate('SWGR-MV-1', 'ABB SafeGear', '15 kV  2000 A  40 kA')],
    ], { len: 20 })
    const pr = room(68, 'PUMP ROOM 301', 'L3-MECH-301', [
      ['pump', 10, plate('P-CHW-1', 'BELL & GOSSETT Series e-1510', '1500 GPM  90 FT  50 HP  460V')],
    ], { len: 20 })
    const mr = room(96, 'MECHANICAL ROOM 302', 'L3-MECH-302', [
      ['chiller', 11, plate('CH-4B', 'TRANE CenTraVac CVHF', '1000 TONS  4160V/3ph/60Hz')],
    ])
    const K = []
    const { look, signShot, away } = shots(K)
    K.push({ t: 0, p: [-9, 7.5, 10], l: [0, 1.4, -4] })
    K.push({ t: 1.2, p: [-1, 2.2, 1.2], l: [0, 1.4, -4] })
    K.push({ t: 2.6, p: [0, 1.6, 0.6], l: [0, 1.4, -4] })
    look(t1, 3.4, 1.8); look(t2, 6.2, 2.2)
    away(10.0, [28, 2.6, 3.5], [29, 0.3, 14])
    signShot(40 - 0.17, 3.9, 0, 12.8)
    look(mv[0], 15.6, 2.0)
    away(18.8, [57, 2.4, 1.5], [57.5, 0.3, 12])
    signShot(68 - 0.17, 3.9, 0, 21.6)
    look(pr[0], 24.4, 2.0)
    away(27.6, [85, 2.4, 1.5], [85.5, 0.3, 12])
    signShot(96 - 0.17, 3.9, 0, 30.4)
    look(mr[0], 33.2, 2.6)
    K.push({ t: 37.4, p: [110, 4.4, 5], l: [107, 1.4, -3.2] })
    return K
  },
}

let KEYS = []
const v3 = (a) => new THREE.Vector3(...a)
export function setup(name) {
  KEYS = FLIGHTS[name]()
  return KEYS[KEYS.length - 1].t
}
// drone motion: smooth path plus a slow sway (position drift and a little roll)
const sway = (t, a, f, p) => a * Math.sin(t * f + p)
export function renderAt(t) {
  let i = 0
  while (i < KEYS.length - 2 && KEYS[i + 1].t <= t) i++
  const a = KEYS[i], b = KEYS[i + 1]
  let u = Math.min(1, Math.max(0, (t - a.t) / (b.t - a.t)))
  u = u * u * (3 - 2 * u)
  const p = v3(a.p).lerp(v3(b.p), u)
  const l = v3(a.l).lerp(v3(b.l), u)
  p.x += sway(t, 0.05, 0.9, 0.3) + sway(t, 0.02, 2.3, 1.1)
  p.y += sway(t, 0.04, 1.3, 0.7) + sway(t, 0.015, 3.1, 2.0)
  p.z += sway(t, 0.04, 0.7, 1.9)
  camera.position.copy(p)
  camera.up.set(sway(t, 0.012, 0.8, 0.5), 1, 0).normalize()
  camera.lookAt(l)
  renderer.render(scene, camera)
  hud(t, p.y)
}
// a small HUD like a drone feed: altitude and elapsed time, bottom left, never over a plate or sign
const out = document.createElement('canvas')
out.width = W
out.height = H
function hud(t, alt) {
  const g = out.getContext('2d')
  g.drawImage(renderer.domElement, 0, 0)
  g.font = '600 15px Menlo, monospace'
  g.fillStyle = 'rgba(0,0,0,0.45)'
  g.fillRect(16, H - 40, 236, 26)
  g.fillStyle = '#ffffff'
  const mm = String(Math.floor(t / 60)).padStart(2, '0'), ss = String(Math.floor(t % 60)).padStart(2, '0')
  g.fillText(`\u25CF REC  ALT ${alt.toFixed(1)} m  ${mm}:${ss}`, 26, H - 22)
}
window.flight = { setup, renderAt, frame: () => out.toDataURL('image/jpeg', 0.92) }
