import * as THREE from 'three'
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js'
import { Line2 } from 'three/examples/jsm/lines/Line2.js'
import { LineGeometry } from 'three/examples/jsm/lines/LineGeometry.js'
import { LineMaterial } from 'three/examples/jsm/lines/LineMaterial.js'
import type { StoryData } from '../data'
import { buildEquipment } from './equipment'
import { ditherMaterial, floorMaterial, groundMaterial, skyMaterial, threadMaterial, wallMaterials, type FloorUniforms, type GroundUniforms, type WallUniforms } from './materials'
import { BUILDING, FLOOR, FOOT, S, SLAB, WALL_H, siteToSheet, toWorld, type LevelId, type Plans } from './sheets'

// Builds the whole film set once: four levels, the site, the layer strata, the graph
// threads and the CH-4B moment. Returns plain THREE objects plus handles the director animates.

export const COL = {
  bg: new THREE.Color('#0d0e0f'),
  ink: new THREE.Color('#ececea'),
  cyan: new THREE.Color('#62c3d9'),
  planned: new THREE.Color('#8ea3bb'),
  decision: new THREE.Color('#e5b04e'),
  conflict: new THREE.Color('#f2553f'),
  wall: '#d4d1cb',
  slab: '#bdbab4',
  body: '#d9d7d1',
  dark: '#2a2c30',
}

export type EqRun = { tag: string; type: string; level: LevelId; group: THREE.Group; delay: number; x: number; z: number; h: number }
export type Level = { id: LevelId; group: THREE.Group; wallU: WallUniforms; floorU: FloorUniforms; eq: EqRun[]; slab: THREE.Mesh; slabU: { value: number }; walls: THREE.InstancedMesh }
export type Mark = { capIdx: number; x: number; z: number; y: number; level: LevelId; day: number }
export type Leader = { line: Line2; ticks: Line2[]; mat: LineMaterial; a: THREE.Vector3; b: THREE.Vector3 }

export type Built = {
  root: THREE.Group
  levels: Level[]
  site: { group: THREE.Group; eq: EqRun[]; groundU: GroundUniforms; extras: THREE.Group; shadow: THREE.Mesh }
  sky: THREE.Mesh
  strata: { group: THREE.Group; obs: THREE.Group; dec: THREE.Group; obsPlate: THREE.Material[]; decPlate: THREE.Material[]; obsMarks: THREE.InstancedMesh; decMarks: THREE.InstancedMesh }
  threads: { mesh: THREE.Mesh; mat: THREE.ShaderMaterial }
  star: { ghost: THREE.Group; ghostMats: THREE.Material[]; real: THREE.Group; halo: Line2; planned: EqRun | undefined; leader: Leader; amber: Line2; amberMat: LineMaterial; amberFrom: THREE.Vector3; ring: THREE.Mesh; realPos: THREE.Vector3; ghostPos: THREE.Vector3 }
  xray: { group: THREE.Group; leader: Leader }
  pings: { group: THREE.Group; items: { ring: THREE.Mesh; beam: THREE.Mesh; mark: Mark }[] }
  marks: Mark[]
  layout: { gapLayers: number; yObs: number; yDec: number; top: number }
}

const tmpM = new THREE.Matrix4()
const tmpQ = new THREE.Quaternion()
const UP = new THREE.Vector3(0, 1, 0)

function lineMat(color: THREE.Color, k: number, width: number, dashed: boolean) {
  const m = new LineMaterial({ linewidth: width, dashed, dashSize: 0.7, gapSize: 0.42, transparent: true, depthWrite: false, depthTest: false, toneMapped: true })
  m.color.copy(color).multiplyScalar(k)
  return m
}

function makeLeader(color: THREE.Color, k: number): Leader {
  const mat = lineMat(color, k, 2.4, true)
  const tickMat = lineMat(color, k, 2.4, false)
  const g = new LineGeometry()
  g.setPositions([0, 0, 0, 0, 0.01, 0])
  const line = new Line2(g, mat)
  line.frustumCulled = false
  line.renderOrder = 20
  const ticks = [0, 1].map(() => {
    const tg = new LineGeometry()
    tg.setPositions([0, 0, 0, 0.01, 0, 0])
    const t = new Line2(tg, tickMat)
    t.frustumCulled = false
    t.renderOrder = 20
    return t
  })
  return { line, ticks, mat, a: new THREE.Vector3(), b: new THREE.Vector3() }
}

/** draws the displacement leader from a to b, `t` of the way, with dimension ticks */
export function setLeader(L: Leader, a: THREE.Vector3, b: THREE.Vector3, t: number, opacity: number, w: number, h: number) {
  const e = new THREE.Vector3().lerpVectors(a, b, Math.max(0.001, t))
  ;(L.line.geometry as LineGeometry).setPositions([a.x, a.y, a.z, e.x, e.y, e.z])
  L.line.computeLineDistances()
  L.mat.opacity = opacity
  L.mat.resolution.set(w, h)
  const dir = new THREE.Vector3().subVectors(b, a).normalize()
  const side = new THREE.Vector3().crossVectors(dir, UP)
  if (side.lengthSq() < 1e-4) side.set(1, 0, 0)
  side.normalize().multiplyScalar(0.7)
  const ends = [a, e]
  L.ticks.forEach((tk, i) => {
    const c = ends[i]
    ;(tk.geometry as LineGeometry).setPositions([c.x - side.x, c.y - side.y, c.z - side.z, c.x + side.x, c.y + side.y, c.z + side.z])
    const m = tk.material as LineMaterial
    m.opacity = i === 0 ? opacity : opacity * (t > 0.98 ? 1 : 0)
    m.resolution.set(w, h)
  })
}

function slabGeometry(id: LevelId) {
  const [x0, z0] = toWorld(FOOT.x0, FOOT.y0)
  const [x1, z1] = toWorld(FOOT.x1, FOOT.y1)
  const shape = new THREE.Shape()
  shape.moveTo(x0, -z0)
  shape.lineTo(x1, -z0)
  shape.lineTo(x1, -z1)
  shape.lineTo(x0, -z1)
  shape.closePath()
  if (id === 'L2') {
    // E-201: "open to below" over the loading dock, a double-height space
    const [hx0, hz0] = toWorld(896, 126)
    const [hx1, hz1] = toWorld(1184, 444)
    const hole = new THREE.Path()
    hole.moveTo(hx0, -hz0)
    hole.lineTo(hx0, -hz1)
    hole.lineTo(hx1, -hz1)
    hole.lineTo(hx1, -hz0)
    hole.closePath()
    shape.holes.push(hole)
  }
  const g = new THREE.ExtrudeGeometry(shape, { depth: SLAB, bevelEnabled: false })
  // shape is in x / -z, extruded along +z: rotate so it lies flat, top at y = 0
  g.rotateX(-Math.PI / 2)
  g.translate(0, -SLAB, 0)
  return g
}

function buildWalls(plans: Plans, id: LevelId) {
  const list = plans[id].walls
  const geo = new THREE.BoxGeometry(1, 1, 1)
  geo.translate(0, 0.5, 0)
  const { mat, depth, uniforms } = wallMaterials(COL.wall)
  const mesh = new THREE.InstancedMesh(geo, mat, list.length)
  const delay = new Float32Array(list.length)
  const ext = new Float32Array(list.length)
  const dirSign = BUILDING.indexOf(id) % 2 === 0 ? 1 : -1
  list.forEach((w, i) => {
    tmpQ.setFromAxisAngle(UP, w.rotY)
    tmpM.compose(new THREE.Vector3(w.x, w.base, w.z), tmpQ, new THREE.Vector3(w.len, w.h, w.thick))
    mesh.setMatrixAt(i, tmpM)
    const sweep = (dirSign * w.x + 34) / 68
    delay[i] = Math.min(1, Math.max(0, sweep * 0.85 + ((w.z + 21) / 42) * 0.15))
    ext[i] = w.ext ? 1 : 0
  })
  geo.setAttribute('aDelay', new THREE.InstancedBufferAttribute(delay, 1))
  geo.setAttribute('aExt', new THREE.InstancedBufferAttribute(ext, 1))
  mesh.customDepthMaterial = depth
  mesh.castShadow = true
  mesh.receiveShadow = true
  mesh.frustumCulled = false
  return { mesh, uniforms }
}

const shared = {
  body: new THREE.MeshStandardMaterial({ color: COL.body, roughness: 0.48, metalness: 0.12 }),
  dark: new THREE.MeshStandardMaterial({ color: COL.dark, roughness: 0.55, metalness: 0.35 }),
  edge: new THREE.LineBasicMaterial({ color: '#1b1d21', transparent: true, opacity: 0.42 }),
}

function equipmentGroup(e: { tag: string; type: string; level: LevelId; x: number; z: number; w: number; d: number; poly?: [number, number][] }, delay: number): EqRun {
  const b = buildEquipment(e)
  const g = new THREE.Group()
  const body = new THREE.Mesh(b.body, shared.body)
  const dark = new THREE.Mesh(b.dark, shared.dark)
  const edges = new THREE.LineSegments(b.edges, shared.edge)
  for (const m of [body, dark]) {
    m.castShadow = true
    m.receiveShadow = true
  }
  g.add(body, dark, edges)
  g.position.set(e.x, 0, e.z)
  g.userData.parts = { body, dark, edges, built: b }
  return { tag: e.tag, type: e.type, level: e.level, group: g, delay, x: e.x, z: e.z, h: b.h }
}

/** capture → a mark in world space (sheet coords for building rooms, C-101 coords for site rooms) */
function placeMarks(data: StoryData): Mark[] {
  const rooms = new Map(data.rooms.map((r) => [r.id, r]))
  const perRoom = new Map<string, number>()
  const marks: Mark[] = []
  const t0 = Date.parse(data.captures[0]?.t ?? '2027-03-01T07:00:00-05:00')
  data.captures.forEach((c, i) => {
    const r = c.room ? rooms.get(c.room) : undefined
    if (!r?.xy || !r.level || r.level === 'WH') return
    const level = r.level as LevelId
    const k = perRoom.get(r.id) ?? 0
    perRoom.set(r.id, k + 1)
    const [sx, sy] = level === 'SITE' ? siteToSheet(r.xy[0], r.xy[1]) : r.xy
    const [x, z] = toWorld(sx, sy)
    const a = k * 2.39996
    const rr = k === 0 ? 0 : 1.6 * Math.sqrt(k)
    marks.push({ capIdx: i, x: x + Math.cos(a) * rr, z: z + Math.sin(a) * rr, y: 0, level, day: (Date.parse(c.t) - t0) / 86400000 })
  })
  return marks
}

export function buildWorld(plans: Plans, masks: Record<LevelId, THREE.Texture>, data: StoryData): Built {
  const root = new THREE.Group()

  // ---- levels
  const levels: Level[] = BUILDING.map((id, li) => {
    const group = new THREE.Group()
    const { mat: slabMat, u: slabU } = ditherMaterial({ color: COL.slab, roughness: 0.9 })
    const slab = new THREE.Mesh(slabGeometry(id), slabMat)
    slab.castShadow = true
    slab.receiveShadow = true
    const { mat: fm, uniforms: floorU } = floorMaterial(id === 'L1')
    floorU.uMask.value = masks[id]
    if (id === 'L2') {
      floorU.uHole.value.set(896, 126, 1184, 444)
    }
    // L1 floor is the whole sheet (the hero), the rest are the footprint
    const fw = id === 'L1' ? 1600 * S : (FOOT.x1 - FOOT.x0) * S
    const fd = id === 'L1' ? 1100 * S : (FOOT.y1 - FOOT.y0) * S
    const fGeo = new THREE.PlaneGeometry(fw, fd, 1, 1).rotateX(-Math.PI / 2)
    const [fcx, fcz] = id === 'L1' ? toWorld(800, 550) : toWorld((FOOT.x0 + FOOT.x1) / 2, (FOOT.y0 + FOOT.y1) / 2)
    const floor = new THREE.Mesh(fGeo, fm)
    floor.position.set(fcx, 0.012, fcz)
    floor.receiveShadow = true
    floor.renderOrder = id === 'L1' ? 1 : 0
    const { mesh: walls, uniforms: wallU } = buildWalls(plans, id)
    group.add(slab, floor, walls)
    const eq = plans[id].equipment.map((e) => {
      const run = equipmentGroup(e, Math.min(1, Math.max(0, (e.x + 32) / 64)))
      group.add(run.group)
      return run
    })
    group.position.y = li * FLOOR
    root.add(group)
    return { id, group, wallU, floorU, eq, slab, slabU, walls }
  })

  // ---- site: ground, pads, fences, yard equipment
  const siteGroup = new THREE.Group()
  const { mat: gm, uniforms: groundU } = groundMaterial()
  groundU.uMask.value = masks.SITE
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(5000, 5000).rotateX(-Math.PI / 2), gm)
  ground.position.y = -0.06
  ground.receiveShadow = true
  siteGroup.add(ground)
  // soft contact shadow under the hero sheet
  const shadow = new THREE.Mesh(
    new THREE.PlaneGeometry(1600 * S * 1.12, 1100 * S * 1.16).rotateX(-Math.PI / 2),
    new THREE.ShaderMaterial({
      transparent: true,
      depthWrite: false,
      uniforms: { uO: { value: 0.6 } },
      vertexShader: 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }',
      fragmentShader:
        'uniform float uO; varying vec2 vUv; void main(){ vec2 q = abs(vUv - 0.5) * 2.0; vec2 d = smoothstep(vec2(0.86), vec2(1.0), q); float a = (1.0 - d.x) * (1.0 - d.y); gl_FragColor = vec4(0.0, 0.0, 0.0, a * uO); }',
    }),
  )
  const [scx, scz] = toWorld(800, 550)
  shadow.position.set(scx + 0.6, -0.04, scz + 0.9)
  siteGroup.add(shadow)
  const extras = new THREE.Group()
  const padMat = new THREE.MeshStandardMaterial({ color: '#8f8c86', roughness: 0.95 })
  const siteEq = plans.SITE.equipment.map((e) => {
    const run = equipmentGroup(e, Math.min(1, Math.max(0, (e.x + 120) / 100)))
    run.group.position.y = 0.3
    const pad = new THREE.Mesh(new THREE.BoxGeometry(Math.max(e.w, e.d) + 1.6, 0.3, Math.min(e.w, e.d) + 1.6), padMat)
    if (e.d > e.w) pad.rotation.y = Math.PI / 2
    pad.position.set(e.x, 0.15 - 0.06, e.z)
    pad.castShadow = pad.receiveShadow = true
    extras.add(pad)
    siteGroup.add(run.group)
    return run
  })
  // fence posts and rails along the yard outlines (dashed on C-101)
  const postGeo = new THREE.CylinderGeometry(0.05, 0.05, 2.4, 6)
  postGeo.translate(0, 1.2, 0)
  const posts: THREE.Vector3[] = []
  const rails: THREE.BufferGeometry[] = []
  for (const f of plans.SITE.fences) {
    const [ax, az] = f.a
    const [bx, bz] = f.b
    const len = Math.hypot(bx - ax, bz - az)
    const n = Math.max(1, Math.round(len / 3.2))
    for (let k = 0; k < n; k++) posts.push(new THREE.Vector3(ax + ((bx - ax) * k) / n, 0, az + ((bz - az) * k) / n))
    for (const y of [2.3, 0.25]) {
      const r = new THREE.BoxGeometry(len, 0.05, 0.05)
      r.rotateY(-Math.atan2(bz - az, bx - ax))
      r.translate((ax + bx) / 2, y, (az + bz) / 2)
      rails.push(r)
    }
  }
  const postMesh = new THREE.InstancedMesh(postGeo, shared.dark, posts.length)
  posts.forEach((p, i) => postMesh.setMatrixAt(i, tmpM.makeTranslation(p.x, -0.06, p.z)))
  postMesh.castShadow = true
  extras.add(postMesh)
  if (rails.length) {
    const rm = new THREE.Mesh(mergeGeometries(rails), shared.dark)
    rm.castShadow = true
    extras.add(rm)
  }
  siteGroup.add(extras)
  root.add(siteGroup)

  // ---- sky
  const sky = new THREE.Mesh(new THREE.SphereGeometry(1400, 48, 24), skyMaterial())
  sky.frustumCulled = false
  sky.renderOrder = -10
  root.add(sky)

  // ---- layout used while the strata are up: exploded gap, plates above the roof
  const gapLayers = FLOOR + 9
  const top = 3 * gapLayers + WALL_H
  const yObs = top + 11
  const yDec = top + 22
  const levelYAt = (lv: LevelId) => (lv === 'SITE' ? 0 : BUILDING.indexOf(lv) * gapLayers)

  // ---- capture marks and the strata
  const marks = placeMarks(data)
  const strata = new THREE.Group()
  const mkPlate = (color: THREE.Color, y: number) => {
    const g = new THREE.Group()
    const w = (FOOT.x1 - FOOT.x0) * S + 8
    const d = (FOOT.y1 - FOOT.y0) * S + 8
    const fill = new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.05, depthWrite: false, side: THREE.DoubleSide })
    const plate = new THREE.Mesh(new THREE.PlaneGeometry(w, d).rotateX(-Math.PI / 2), fill)
    const edgeMat = new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.6 })
    const pts = [
      [-w / 2, -d / 2],
      [w / 2, -d / 2],
      [w / 2, d / 2],
      [-w / 2, d / 2],
      [-w / 2, -d / 2],
    ].map(([x, z]) => new THREE.Vector3(x, 0, z))
    const edge = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), edgeMat)
    const [cx, cz] = toWorld((FOOT.x0 + FOOT.x1) / 2, (FOOT.y0 + FOOT.y1) / 2)
    g.position.set(cx, y, cz)
    g.add(plate, edge)
    return { g, mats: [fill, edgeMat] as THREE.Material[] }
  }
  const obsP = mkPlate(COL.cyan, 0)
  const decP = mkPlate(COL.decision, 0)
  const obsGroup = new THREE.Group()
  const decGroup = new THREE.Group()
  obsGroup.add(obsP.g)
  decGroup.add(decP.g)
  const obsMarks = new THREE.InstancedMesh(new THREE.CylinderGeometry(1.0, 1.0, 0.14, 32), new THREE.MeshBasicMaterial({ color: COL.cyan, transparent: true }), marks.length)
  marks.forEach((m, i) => obsMarks.setMatrixAt(i, tmpM.makeTranslation(m.x, 0, m.z)))
  obsMarks.frustumCulled = false
  obsGroup.add(obsMarks)
  const decList: { x: number; z: number; tags: string[]; capIdx: number }[] = []
  data.captures.forEach((c, i) => {
    if (!c.decided.length) return
    const rid = c.decided_rooms[0] ?? c.room
    const r = data.rooms.find((x) => x.id === rid)
    if (!r?.xy || r.level === 'WH') return
    const [sx, sy] = r.level === 'SITE' ? siteToSheet(r.xy[0], r.xy[1]) : r.xy
    const [x, z] = toWorld(sx, sy)
    decList.push({ x: x + 1.4, z: z - 1.4, tags: c.decided, capIdx: i })
  })
  const decMarks = new THREE.InstancedMesh(new THREE.OctahedronGeometry(0.95, 0).scale(1, 0.5, 1), new THREE.MeshBasicMaterial({ color: COL.decision, transparent: true }), Math.max(1, decList.length))
  decList.forEach((d, i) => decMarks.setMatrixAt(i, tmpM.makeTranslation(d.x, 0.4, d.z)))
  decMarks.frustumCulled = false
  decGroup.add(decMarks)
  strata.add(obsGroup, decGroup)
  strata.visible = false
  root.add(strata)

  // ---- graph threads: observed mark → the equipment it saw; decision → the equipment it moved
  const eqAll = [...levels.flatMap((l) => l.eq), ...siteEq]
  const eqByTag = new Map(eqAll.map((e) => [e.tag, e]))
  const tubes: THREE.BufferGeometry[] = []
  const nCaps = data.captures.length
  const addThread = (from: THREE.Vector3, to: THREE.Vector3, color: THREE.Color, start: number) => {
    const mid = from.clone().lerp(to, 0.5)
    const c1 = new THREE.Vector3(from.x, from.y - (from.y - to.y) * 0.45, from.z)
    const c2 = new THREE.Vector3(to.x, to.y + (from.y - to.y) * 0.35, to.z)
    c1.lerp(mid, 0.15)
    const curve = new THREE.CubicBezierCurve3(from, c1, c2, to)
    const len = curve.getLength()
    const g = new THREE.TubeGeometry(curve, 48, 0.11, 6, false)
    const n = g.getAttribute('position').count
    const st = new Float32Array(n).fill(start)
    const col = new Float32Array(n * 3)
    for (let i = 0; i < n; i++) color.toArray(col, i * 3)
    g.setAttribute('aStart', new THREE.BufferAttribute(st, 1))
    g.setAttribute('aColor', new THREE.BufferAttribute(col, 3))
    g.setAttribute('aLen', new THREE.BufferAttribute(new Float32Array(n).fill(len), 1))
    tubes.push(g)
  }
  for (const m of marks) {
    const cap = data.captures[m.capIdx]
    for (const t of cap.tags) {
      const e = eqByTag.get(t)
      if (!e) continue
      addThread(new THREE.Vector3(m.x, yObs, m.z), new THREE.Vector3(e.x, levelYAt(e.level) + e.h * 0.6, e.z), COL.cyan.clone(), (m.capIdx / nCaps) * 0.88)
    }
  }
  for (const d of decList) {
    for (const t of d.tags) {
      const e = eqByTag.get(t)
      if (!e) continue
      addThread(new THREE.Vector3(d.x, yDec, d.z), new THREE.Vector3(e.x, levelYAt(e.level) + e.h * 0.6, e.z), COL.decision.clone(), (d.capIdx / nCaps) * 0.88)
    }
  }
  const tmat = threadMaterial()
  const threadMesh = new THREE.Mesh(tubes.length ? mergeGeometries(tubes) : new THREE.BufferGeometry(), tmat)
  threadMesh.frustumCulled = false
  threadMesh.renderOrder = 10
  threadMesh.visible = false
  root.add(threadMesh)

  // ---- the CH-4B moment
  const L4 = levels[3]
  const L3 = levels[2]
  const planned = L4.eq.find((e) => e.tag === 'CH-4B')
  const ghost = new THREE.Group()
  const ghostMats: THREE.Material[] = []
  const realGroup = new THREE.Group()
  const seenRoom = data.rooms.find((r) => r.id === 'L3-MECH-302')
  const [rx, rz] = seenRoom?.xy ? toWorld(seenRoom.xy[0], seenRoom.xy[1] - 30) : [9, -8]
  if (planned) {
    const parts = planned.group.userData.parts as { built: { body: THREE.BufferGeometry; dark: THREE.BufferGeometry; edges: THREE.BufferGeometry } }
    const gf = new THREE.MeshBasicMaterial({ color: COL.planned, transparent: true, opacity: 0.07, depthWrite: false })
    const ge = new THREE.LineBasicMaterial({ color: COL.planned, transparent: true, opacity: 1 })
    ghostMats.push(gf, ge)
    ghost.add(new THREE.Mesh(parts.built.body, gf), new THREE.LineSegments(parts.built.edges, ge))
    ghost.position.copy(planned.group.position)
    ghost.visible = false
    L4.group.add(ghost)
    const body = new THREE.Mesh(parts.built.body, shared.body)
    const dark = new THREE.Mesh(parts.built.dark, shared.dark)
    body.castShadow = dark.castShadow = true
    body.receiveShadow = dark.receiveShadow = true
    realGroup.add(body, dark, new THREE.LineSegments(parts.built.edges, shared.edge))
    realGroup.position.set(rx, 0, rz)
    realGroup.visible = false
    L3.group.add(realGroup)
  }
  const ring = new THREE.Mesh(new THREE.RingGeometry(6.2, 6.5, 96).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ color: COL.conflict.clone().multiplyScalar(1.6), transparent: true, depthWrite: false }))
  ring.position.set(planned?.x ?? 0, 0.08, planned?.z ?? 0)
  ring.visible = false
  L4.group.add(ring)
  const leader = makeLeader(COL.conflict, 2.4)
  // a soft halo under the redline, instead of a bloom pass that would also catch sunlit walls
  const haloMat = new LineMaterial({ linewidth: 9, transparent: true, opacity: 0.16, depthWrite: false, depthTest: false })
  const hg = new LineGeometry()
  hg.setPositions([0, 0, 0, 0, 0.01, 0])
  const halo = new Line2(hg, haloMat)
  halo.frustumCulled = false
  halo.renderOrder = 18
  root.add(leader.line, ...leader.ticks, halo)
  const amberMat = lineMat(COL.decision, 1.4, 2.2, false)
  const ag = new LineGeometry()
  ag.setPositions([0, 0, 0, 0, 1, 0])
  const amber = new Line2(ag, amberMat)
  amber.frustumCulled = false
  amber.renderOrder = 19
  root.add(amber)

  // ---- x-ray content for the hero loupe: what Strata knows on L1
  const xray = new THREE.Group()
  const discGeo = new THREE.CylinderGeometry(0.62, 0.62, 0.1, 28)
  const discMat = new THREE.MeshBasicMaterial({ color: COL.ink })
  for (const m of marks.filter((m) => m.level === 'L1')) {
    const d = new THREE.Mesh(discGeo, discMat)
    d.position.set(m.x, 0.1, m.z)
    xray.add(d)
  }
  const ringGeo = new THREE.RingGeometry(0.75, 0.95, 40).rotateX(-Math.PI / 2)
  const ringMat = new THREE.MeshBasicMaterial({ color: COL.planned, side: THREE.DoubleSide })
  for (const e of levels[0].eq) {
    const r = new THREE.Mesh(ringGeo, ringMat)
    r.position.set(e.x, 0.08, e.z)
    xray.add(r)
  }
  const xLeader = makeLeader(COL.conflict, 2.4)
  xray.add(xLeader.line, ...xLeader.ticks)
  const crah = levels[0].eq.find((e) => e.tag === 'CRAH-101-03')
  const crahSeen = marks.find((m) => data.captures[m.capIdx].id === 'cap_029')
  if (crah && crahSeen) {
    xLeader.a.set(crah.x, 0.3, crah.z)
    xLeader.b.set(crahSeen.x, 0.3, crahSeen.z)
  }
  xray.visible = false
  root.add(xray)

  // ---- walk pings
  const pings = new THREE.Group()
  const pRing = new THREE.RingGeometry(0.9, 1.05, 48).rotateX(-Math.PI / 2)
  const pBeam = new THREE.CylinderGeometry(0.06, 0.06, 1, 8)
  pBeam.translate(0, 0.5, 0)
  const items = marks.map((m) => {
    const ringM = new THREE.Mesh(pRing, new THREE.MeshBasicMaterial({ color: COL.cyan, transparent: true, depthWrite: false }))
    const beam = new THREE.Mesh(pBeam, new THREE.MeshBasicMaterial({ color: COL.cyan, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending }))
    ringM.visible = beam.visible = false
    pings.add(ringM, beam)
    return { ring: ringM, beam, mark: m }
  })
  root.add(pings)

  return {
    root,
    levels,
    site: { group: siteGroup, eq: siteEq, groundU, extras, shadow },
    sky,
    strata: { group: strata, obs: obsGroup, dec: decGroup, obsPlate: obsP.mats, decPlate: decP.mats, obsMarks, decMarks },
    threads: { mesh: threadMesh, mat: tmat },
    star: {
      ghost,
      ghostMats,
      real: realGroup,
      halo,
      planned,
      leader,
      amber,
      amberMat,
      amberFrom: new THREE.Vector3(),
      ring,
      realPos: new THREE.Vector3(rx, 0, rz),
      ghostPos: new THREE.Vector3(planned?.x ?? 0, 0, planned?.z ?? 0),
    },
    xray: { group: xray, leader: xLeader },
    pings: { group: pings, items },
    marks,
    layout: { gapLayers, yObs, yDec, top },
  }
}
