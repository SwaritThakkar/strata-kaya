import { PerformanceMonitor } from '@react-three/drei'
import { Canvas, useFrame, useThree } from '@react-three/fiber'
import { Bloom, EffectComposer, Noise, Vignette } from '@react-three/postprocessing'
import { N8AOPostPass } from 'n8ao'
import { easing } from 'maath'
import { BlendFunction } from 'postprocessing'
import { useEffect, useMemo, useRef, useState } from 'react'
import * as THREE from 'three'
import type { LineGeometry } from 'three/examples/jsm/lines/LineGeometry.js'
import type { LineMaterial } from 'three/examples/jsm/lines/LineMaterial.js'
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js'
import type { StoryData } from '../data'
import { buildWorld, setLeader, type Built } from './build'
import { buildKeys, CameraPath } from './camera'
import { ease, film, lerp, smoother, span, win } from './clock'
import { portraitCam, quadMatrix, SHEET_CORNERS, SHEET_Y, type Pt } from './sheetQuad'
import { BUILDING, FLOOR, loadPlans, sheetMask, S, CX, CY, type LevelId, type Plans } from './sheets'

export type FilmLabels = Record<string, HTMLElement | null>

type Props = {
  data: StoryData
  labels: React.MutableRefObject<FilmLabels>
  onReady: () => void
  onLoad?: (n: number) => void
  quality: 'high' | 'low'
}

// ---------------------------------------------------------------- choreography

type State = {
  lvY: number[]
  lvShow: number[]
  rise: number[]
  solid: number[]
  eq: number[]
  eqSite: number
  paper: number
  site: number
  lineA: number
  strata: number
  threads: number
  threadsA: number
  ghost: number
  real: number
  leader: number
  amber: number
  stale: number
  xray: number
  lamp: number
  key: number
  env: number
  exposure: number
  sky: number
  warm: number
  sunDir: THREE.Vector3
  fogNear: number
  fogFar: number
  loupe: number
  fade4: number
  moment: number
}

const STUDIO = new THREE.Vector3(-0.62, 1.0, 0.42).normalize()

function compute(p: number, s: State, L: Built['layout']) {
  // hero → turn: the vellum crops down to the L1 slab, the desk becomes the site
  s.paper = 1 - ease(p, 0.06, 0.115)
  s.site = ease(p, 0.1, 0.2)
  s.lineA = 0.5
  s.loupe = 1 - ease(p, 0.022, 0.05)
  s.lamp = 1 - ease(p, 0.035, 0.08)
  // rise: L1 extrudes out of its own linework, then each level drops in and extrudes
  const R: [number, number, number][] = [
    [0.07, 0.15, 0.115],
    [0.14, 0.165, 0.185],
    [0.165, 0.19, 0.21],
    [0.19, 0.215, 0.235],
  ]
  const ext = 9 * ease(p, 0.28, 0.325) * (1 - ease(p, 0.5, 0.54)) + 2.5 * ease(p, 0.5, 0.54) * (1 - ease(p, 0.695, 0.725))
  const lift4 = 7 * ease(p, 0.515, 0.55) * (1 - ease(p, 0.695, 0.725))
  const roof = 52 * ease(p, 0.846, 0.878) * (1 - ease(p, 0.93, 0.975))
  for (let i = 0; i < 4; i++) {
    const [a, b, c] = R[i]
    const show = i === 0 ? 1 : ease(p, a - 0.025, a + 0.005)
    s.lvShow[i] = show
    s.rise[i] = i === 0 ? ease(p, a, b) : ease(p, a, b + 0.01)
    s.solid[i] = i === 0 ? ease(p, c, c + 0.07) : ease(p, b - 0.01, c + 0.02)
    s.lvY[i] = i * (FLOOR + ext) + (i === 3 ? lift4 : 0) + (i >= 1 ? roof : 0) + (1 - show) * 26
    s.eq[i] = ease(p, 0.282 + i * 0.012, 0.31 + i * 0.012)
  }
  s.eqSite = ease(p, 0.3, 0.335)
  // layers: strata lift off the roof, threads draw in capture order
  s.strata = ease(p, 0.38, 0.425) * (1 - ease(p, 0.495, 0.525))
  s.threads = span(p, 0.425, 0.488)
  s.threadsA = 1 - ease(p, 0.495, 0.52)
  // the moment
  const out = 1 - ease(p, 0.7, 0.725)
  s.ghost = ease(p, 0.53, 0.552) * out
  s.real = ease(p, 0.54, 0.565)
  s.leader = ease(p, 0.565, 0.598) * out
  s.amber = ease(p, 0.636, 0.664) * out
  s.stale = ease(p, 0.664, 0.684) * out
  // light: desk lamp in the hero, studio key for the model, a moving sun for the walk
  const walkW = ease(p, 0.705, 0.74)
  const t = span(p, 0.72, 0.92)
  const az = lerp(-0.15, Math.PI + 0.15, t)
  const el = 0.22 + 0.72 * Math.sin(Math.PI * t)
  const sun = new THREE.Vector3(Math.cos(az) * Math.cos(el), Math.sin(el), Math.sin(az) * Math.cos(el))
  const res = ease(p, 0.925, 0.975)
  const resolveDir = new THREE.Vector3(-0.5, 0.42, 0.75).normalize()
  s.sunDir.copy(STUDIO).lerp(sun, walkW).lerp(resolveDir, res).normalize()
  const hero = 1 - ease(p, 0.05, 0.11)
  s.key = lerp(lerp(2.4, 3.7, walkW), 0.9, hero)
  s.env = lerp(lerp(0.42, 0.36, walkW), 0.16, hero)
  s.exposure = lerp(1.0, 0.95, walkW)
  s.sky = walkW
  s.warm = Math.max(1 - Math.sin(Math.PI * t), 0) * walkW * (1 - res) + res * 0.75
  s.fogNear = lerp(lerp(420, 220, ease(p, 0.05, 0.12)), 50, walkW)
  s.fogFar = lerp(lerp(1100, 700, ease(p, 0.05, 0.12)), 520, walkW)
  s.xray = 0
  // in the moment the drawing's level turns into a ghost so the real level shows through it
  s.moment = win(p, 0.52, 0.7, 0.015)
  s.fade4 = ease(p, 0.515, 0.545) * (1 - ease(p, 0.695, 0.72))
  s.solid[3] *= 1 - s.fade4
  s.env *= 1 - 0.35 * s.moment
  s.key *= 1 - 0.2 * s.moment
  s.exposure *= 1 - 0.06 * s.moment
  s.site = Math.min(s.site, 1 - 0.55 * walkW)
  void L
}

function newState(): State {
  return {
    lvY: [0, 0, 0, 0],
    lvShow: [1, 0, 0, 0],
    rise: [0, 0, 0, 0],
    solid: [0, 0, 0, 0],
    eq: [0, 0, 0, 0],
    eqSite: 0,
    paper: 1,
    site: 0,
    lineA: 0.5,
    strata: 0,
    threads: 0,
    threadsA: 0,
    ghost: 0,
    real: 0,
    leader: 0,
    amber: 0,
    stale: 0,
    xray: 0,
    lamp: 1,
    key: 0.5,
    env: 0.1,
    exposure: 1,
    sky: 0,
    warm: 0,
    sunDir: STUDIO.clone(),
    fogNear: 400,
    fogFar: 1000,
    loupe: 1,
    fade4: 1,
    moment: 0,
  }
}

const grow = (v: number, delay: number) => {
  const t = Math.min(1, Math.max(0, v * 1.5 - delay * 0.5))
  return t * t * (3 - 2 * t)
}

function apply(B: Built, s: State, w: number, h: number) {
  B.levels.forEach((L, i) => {
    L.group.position.y = s.lvY[i]
    L.group.visible = s.lvShow[i] > 0.002
    L.wallU.uRise.value = s.rise[i]
    L.wallU.uSolid.value = s.solid[i]
    const ghost = i === 3 ? s.fade4 : 0
    L.floorU.uGhost.value = ghost
    L.floorU.uShow.value = s.lvShow[i]
    L.floorU.uLineA.value = s.lineA
    if (i === 0) L.floorU.uPaper.value = s.paper
    L.slab.visible = i > 0 || s.paper < 0.999
    L.slabU.value = s.lvShow[i]
    if (ghost > 0.5) L.slab.visible = false
    for (const e of L.eq) {
      const g = grow(s.eq[i], e.delay)
      e.group.visible = g > 0.001 && !(e.tag === 'CH-4B' && s.ghost > 0.5)
      e.group.scale.set(1, Math.max(0.001, g), 1)
    }
  })
  B.site.groundU.uSite.value = s.site
  ;(B.site.shadow.material as THREE.ShaderMaterial).uniforms.uO.value = 0.55 * s.paper
  B.site.extras.visible = s.site > 0.01
  B.site.extras.scale.y = Math.max(0.001, s.site)
  for (const e of B.site.eq) {
    const g = grow(s.eqSite, e.delay)
    e.group.visible = g > 0.001
    e.group.scale.set(1, Math.max(0.001, g), 1)
  }
  const skyU = (B.sky.material as THREE.ShaderMaterial).uniforms
  skyU.uDay.value = s.sky
  skyU.uWarm.value = s.warm
  skyU.uSun.value.copy(s.sunDir)
  // strata
  const L = B.layout
  B.strata.group.visible = s.strata > 0.002
  B.strata.obs.position.y = lerp(L.top, L.yObs, s.strata)
  B.strata.dec.position.y = lerp(L.top, L.yDec, s.strata)
  B.strata.obsPlate[0].opacity = 0.05 * s.strata
  B.strata.obsPlate[1].opacity = 0.55 * s.strata
  B.strata.decPlate[0].opacity = 0.05 * s.strata
  B.strata.decPlate[1].opacity = 0.65 * s.strata
  ;(B.strata.obsMarks.material as THREE.MeshBasicMaterial).opacity = s.strata
  ;(B.strata.decMarks.material as THREE.MeshBasicMaterial).opacity = s.strata
  B.threads.mesh.visible = s.threads > 0.001 && s.threadsA > 0.01
  B.threads.mat.uniforms.uDraw.value = s.threads * 1.12
  B.threads.mat.uniforms.uOpacity.value = s.threadsA
  B.threads.mat.uniforms.uTime.value = film.time
  // the moment
  const st = B.star
  st.ghost.visible = s.ghost > 0.01
  st.ghostMats[0].opacity = 0.08 * s.ghost
  st.ghostMats[1].opacity = s.ghost
  st.real.visible = s.real > 0.001
  st.real.scale.set(1, Math.max(0.001, s.real), 1)
  const y3 = s.lvY[2]
  const y4 = s.lvY[3]
  const a = new THREE.Vector3(st.ghostPos.x, y4 + 1.6, st.ghostPos.z)
  const b = new THREE.Vector3(st.realPos.x, y3 + 1.6, st.realPos.z)
  st.leader.line.visible = st.leader.ticks[0].visible = st.leader.ticks[1].visible = s.leader > 0.001
  if (s.leader > 0.001) setLeader(st.leader, a, b, s.leader, 1, w, h)
  st.leader.mat.color.copy(new THREE.Color('#f2553f').lerp(new THREE.Color('#e5b04e'), s.amber)).multiplyScalar(2.4)
  st.halo.visible = st.leader.line.visible
  if (st.halo.visible) {
    ;(st.halo.geometry as LineGeometry).setPositions([a.x, a.y, a.z, a.x + (b.x - a.x) * s.leader, a.y + (b.y - a.y) * s.leader, a.z + (b.z - a.z) * s.leader])
    const hm = st.halo.material as LineMaterial
    hm.resolution.set(w, h)
    hm.color.copy(st.leader.mat.color).multiplyScalar(0.8)
  }
  st.amber.visible = s.amber > 0.001
  if (st.amber.visible) {
    const from = new THREE.Vector3(st.realPos.x - 16, y3 + 15, st.realPos.z + 9)
    st.amberFrom.copy(from)
    const to = new THREE.Vector3(st.realPos.x, y3 + 3.4, st.realPos.z)
    const curve = new THREE.QuadraticBezierCurve3(from, new THREE.Vector3(to.x - 6, from.y + 2, to.z + 3), to)
    const pts = curve.getPoints(40)
    const n = Math.max(2, Math.round(40 * s.amber) + 1)
    const arr: number[] = []
    for (let i = 0; i < n; i++) arr.push(pts[i].x, pts[i].y, pts[i].z)
    if (n < 2) arr.push(from.x, from.y + 0.01, from.z)
    ;(st.amber.geometry as LineGeometry).setPositions(arr)
    st.amberMat.resolution.set(w, h)
    st.amberMat.opacity = s.amber
  }
  st.ring.visible = s.stale > 0.01
  ;(st.ring.material as THREE.MeshBasicMaterial).opacity = s.stale
  st.ring.scale.setScalar(1.25 - 0.25 * s.stale)
  // loupe-only x-ray layer
  B.xray.group.visible = s.xray > 0.5
  if (s.xray > 0.5) setLeader(B.xray.leader, B.xray.leader.a, B.xray.leader.b, 1, 1, 768, 768)
}

// ---------------------------------------------------------------- scene

function useAssets(onLoad?: (n: number) => void) {
  const gl = useThree((s) => s.gl)
  const [assets, setAssets] = useState<{ plans: Plans; masks: Record<LevelId, THREE.Texture> } | null>(null)
  useEffect(() => {
    let live = true
    ;(async () => {
      const plans = await loadPlans((n) => onLoad?.(n))
      const aniso = Math.min(8, gl.capabilities.getMaxAnisotropy())
      const mobile = film.mobile
      const ids = Object.keys(plans) as LevelId[]
      const masks = {} as Record<LevelId, THREE.Texture>
      await Promise.all(
        ids.map(async (id) => {
          masks[id] = await sheetMask(plans[id].svg, id === 'L1' ? (mobile ? 2048 : 3584) : mobile ? 1536 : 2560, aniso)
        }),
      )
      if (live) setAssets({ plans, masks })
    })().catch(() => {})
    return () => {
      live = false
    }
  }, [gl, onLoad])
  return assets
}

// dust drifting through the desk lamp: thousands of motes over the sheet, only the ones in the beam show
function makeDust(n: number) {
  const pos = new Float32Array(n * 3)
  const seed = new Float32Array(n)
  for (let i = 0; i < n; i++) {
    // over the sheet only (it spans x -40.5..57, z -27.4..39.6), never over the bare desk
    pos[i * 3] = -38 + Math.random() * 93
    pos[i * 3 + 1] = Math.random() * 28
    pos[i * 3 + 2] = -25 + Math.random() * 63
    seed[i] = Math.random()
  }
  const g = new THREE.BufferGeometry()
  g.setAttribute('position', new THREE.BufferAttribute(pos, 3))
  g.setAttribute('aSeed', new THREE.BufferAttribute(seed, 1))
  const mat = new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    uniforms: { uTime: { value: 0 }, uI: { value: 0 }, uLamp: { value: new THREE.Vector3() }, uDir: { value: new THREE.Vector3(0, -1, 0) }, uPx: { value: 1 } },
    vertexShader: /* glsl */ `
      attribute float aSeed; uniform float uTime; uniform vec3 uLamp; uniform vec3 uDir; uniform float uPx;
      varying float vA;
      void main(){
        vec3 p = position; float s = aSeed;
        p.x += sin(uTime * 0.11 + s * 12.0) * 2.2 + sin(uTime * 0.047 + s * 31.0) * 3.0;
        p.z += cos(uTime * 0.09 + s * 17.0) * 2.2;
        p.y = mod(p.y + uTime * (0.18 + 0.3 * fract(s * 7.3)), 28.0) + 0.4;
        vec3 d = p - uLamp;
        float beam = smoothstep(0.915, 0.985, dot(normalize(d), uDir));
        // brighter near the paper where the pool of light is, gone at the very top
        float fall = smoothstep(28.0, 12.0, p.y) * smoothstep(0.2, 2.5, p.y);
        vA = beam * fall * (0.55 + 0.45 * sin(uTime * 0.9 + s * 40.0));
        vec4 mv = modelViewMatrix * vec4(p, 1.0);
        gl_PointSize = (2.0 + 2.4 * fract(s * 3.1)) * uPx * (260.0 / -mv.z);
        gl_Position = projectionMatrix * mv;
      }`,
    fragmentShader: /* glsl */ `
      uniform float uI; varying float vA;
      void main(){
        float r = length(gl_PointCoord - 0.5) * 2.0;
        float a = 1.0 - smoothstep(0.0, 1.0, r);
        gl_FragColor = vec4(vec3(1.0, 0.84, 0.62) * 1.25, a * a * vA * uI * 0.38);
      }`,
  })
  const pts = new THREE.Points(g, mat)
  pts.frustumCulled = false
  pts.renderOrder = 25
  return { pts, mat }
}

const LAMP_COOL = new THREE.Color(1, 0.6, 0.3)
const LAMP_WARM = new THREE.Color('#ffefd9')
const LAMP_FROM = new THREE.Vector3(-60, 0, 8)
/** over CRAH-101-03 and the note, sheet (300, 470) */
const LAMP_REST = new THREE.Vector3((300 - CX) * S, 0, (470 - CY) * S)

const LABEL_SPOTS: Record<string, [number, number, number]> = {
  'w-gen': [-87.8, 7.2, -37.1],
  'w-tx': [-33, 5.2, -41.1],
  'w-dock': [22.9, 6.4, -20.4],
  'w-dh': [-18, 7, -10],
}

function World({ data, labels, onReady, onLoad, quality }: Props) {
  const assets = useAssets(onLoad)
  const { gl, scene, camera, size } = useThree()
  const B = useMemo(() => (assets ? buildWorld(assets.plans, assets.masks, data) : null), [assets, data])
  const path = useMemo(() => new CameraPath(buildKeys()), [])
  const S0 = useRef(newState())
  const XR = useRef(newState())
  const key = useRef<THREE.DirectionalLight>(null)
  const lamp = useRef<THREE.SpotLight>(null)
  const cam = useRef({ pos: new THREE.Vector3(), tgt: new THREE.Vector3(), fov: 18, init: false })
  const ptr = useRef({ world: new THREE.Vector3(-8, 0, 4), init: false })
  const readyFrames = useRef(0)
  const loupeW = useRef(0)
  const lastRoom = useRef('')
  const sheetCss = useRef({ m: '', v: '' })
  const dust = useMemo(() => makeDust(film.mobile ? 900 : 2000), [])
  useEffect(() => () => dust.pts.geometry.dispose(), [dust])
  const hi = quality === 'high'

  // loupe: a second camera rendering the x-ray state into a texture
  const loupe = useMemo(() => {
    const target = new THREE.WebGLRenderTarget(hi ? 768 : 512, hi ? 768 : 512, { type: THREE.HalfFloatType, samples: hi ? 4 : 0 })
    const lcam = new THREE.PerspectiveCamera(36, 1, 0.5, 400)
    const mat = new THREE.ShaderMaterial({
      transparent: true,
      depthTest: false,
      depthWrite: false,
      uniforms: { uTex: { value: target.texture }, uO: { value: 1 }, uT: { value: 0 } },
      vertexShader: 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }',
      fragmentShader: /* glsl */ `
        uniform sampler2D uTex; uniform float uO; uniform float uT; varying vec2 vUv;
        void main(){
          vec2 q = vUv - 0.5; float r = length(q) * 2.0;
          if (r > 1.0) discard;
          // a little barrel distortion and chromatic split toward the rim, like a real loupe
          float k = 1.0 - 0.16 * r * r;
          vec2 uv = 0.5 + q * k;
          vec2 dir = normalize(q + 1e-5) * 0.004 * r * r;
          vec3 c = vec3(texture2D(uTex, uv + dir).r, texture2D(uTex, uv).g, texture2D(uTex, uv - dir).b);
          float rim = smoothstep(0.9, 0.93, r) * (1.0 - smoothstep(0.985, 1.0, r));
          float inner = 1.0 - smoothstep(0.86, 0.92, r);
          c *= 0.82 + 0.18 * (1.0 - r * r);
          vec3 rimCol = vec3(0.06, 0.065, 0.07) + 0.25 * smoothstep(0.2, 1.0, -q.x - q.y);
          vec3 col = mix(c, rimCol, rim + (1.0 - inner) * (1.0 - rim) * 0.6);
          col += vec3(1.0) * 0.08 * pow(max(0.0, 1.0 - length(q - vec2(-0.18, 0.2)) * 3.2), 3.0);
          gl_FragColor = vec4(col, uO * smoothstep(1.0, 0.985, r));
        }`,
    })
    const disc = new THREE.Mesh(new THREE.CircleGeometry(1, 96), mat)
    disc.renderOrder = 30
    disc.frustumCulled = false
    const shade = new THREE.Mesh(
      new THREE.CircleGeometry(1.18, 64),
      new THREE.ShaderMaterial({
        transparent: true,
        depthWrite: false,
        uniforms: { uO: { value: 1 } },
        vertexShader: 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }',
        fragmentShader: 'uniform float uO; varying vec2 vUv; void main(){ float r = length(vUv - 0.5) * 2.0; gl_FragColor = vec4(0.0,0.0,0.0, uO * 0.55 * (1.0 - smoothstep(0.7, 1.0, r))); }',
      }),
    )
    shade.renderOrder = 29
    return { target, lcam, disc, shade, mat }
  }, [hi])

  useEffect(() => () => loupe.target.dispose(), [loupe])

  // compile every material once up front, hidden ones included, so the first scroll never stalls
  useEffect(() => {
    if (!B) return
    const hidden: THREE.Object3D[] = []
    B.root.traverse((o) => {
      if (!o.visible) {
        hidden.push(o)
        o.visible = true
      }
    })
    try {
      gl.compile(scene, camera)
    } finally {
      hidden.forEach((o) => (o.visible = false))
    }
  }, [B, gl, scene, camera])

  useEffect(() => {
    scene.fog = new THREE.Fog('#0d0e0f', 400, 1000)
    // neutral studio environment for image-based light (no network, no HDR file)
    const pm = new THREE.PMREMGenerator(gl)
    const env = pm.fromScene(new RoomEnvironment(), 0.04).texture
    scene.environment = env
    pm.dispose()
    return () => {
      scene.fog = null
      scene.environment = null
      env.dispose()
    }
  }, [scene, gl])

  const ray = useMemo(() => ({ rc: new THREE.Raycaster(), plane: new THREE.Plane(new THREE.Vector3(0, 1, 0), 0), v: new THREE.Vector3(), n: new THREE.Vector2(), hitSheet: false }), [])
  const tmp = useMemo(() => ({ pos: new THREE.Vector3(), tgt: new THREE.Vector3(), v: new THREE.Vector3() }), [])

  useFrame((_, dtRaw) => {
    if (!B) return
    const dt = Math.min(dtRaw, 1 / 20)
    if (!film.capture) film.time += dt
    if (film.capture) film.intro = 99
    else if (film.lit) film.intro += dt
    const I = film.intro
    const p = film.p
    const s = S0.current
    compute(p, s, B.layout)
    const pc = camera as THREE.PerspectiveCamera
    const aspect = size.width / size.height

    // pointer (desk lamp + loupe); touch and idle drift along a slow figure
    const P = film.pointer
    if (!P.inside || film.mobile) {
      // a slow figure over the sheet itself, so the lamp keeps finding the drawing
      const tt = film.time * 0.22
      P.tx = 0.1 + Math.sin(tt) * 0.42
      P.ty = -0.5 + Math.sin(tt * 1.7) * 0.16
    }
    if (film.capture) {
      P.x = P.tx
      P.y = P.ty
    } else {
      P.x += (P.tx - P.x) * (1 - Math.exp(-dt * 9))
      P.y += (P.ty - P.y) * (1 - Math.exp(-dt * 9))
    }

    // camera
    const k = path.sample(p, tmp.pos, tmp.tgt)
    let fov = k.fov
    if (film.mobile && aspect < 1) {
      if (p < 0.06) {
        // portrait hero: opens on a close crop of the data halls and the redline, then eases
        // back to the whole sheet at the same angle before the first beat (p 0.015 to 0.05)
        const c = portraitCam(aspect, 1 - ease(p, 0.015, 0.05))
        tmp.pos.set(...c.pos)
        tmp.tgt.set(...c.tgt)
      } else if (p < 0.715 || p > 0.92) {
        const f = Math.pow(1.5 / aspect, 0.8)
        tmp.pos.sub(tmp.tgt).multiplyScalar(f).add(tmp.tgt)
      } else fov *= 1.45
    }
    // hero parallax tilt toward the pointer
    const heroW = 1 - ease(p, 0.04, 0.09)
    tmp.pos.x += P.x * 9 * heroW
    tmp.pos.z -= P.y * 7 * heroW
    const C = cam.current
    if (!C.init || film.capture) {
      C.pos.copy(tmp.pos)
      C.tgt.copy(tmp.tgt)
      C.fov = fov
      C.init = true
    } else {
      easing.damp3(C.pos, tmp.pos, 0.16, dt)
      easing.damp3(C.tgt, tmp.tgt, 0.16, dt)
      C.fov += (fov - C.fov) * (1 - Math.exp(-dt / 0.06))
    }
    pc.position.copy(C.pos)
    pc.fov = C.fov
    // the portrait hero camera stands far back: a deeper near plane keeps the paper off the desk
    pc.near = film.mobile && aspect < 1 && p < 0.06 ? 40 : 0.4
    // looking straight down, "up" is north (-z); blend to world up as the camera tilts
    tmp.v.subVectors(C.tgt, C.pos).normalize()
    const down = Math.max(0, -tmp.v.y)
    const tUp = 1 - Math.min(1, Math.max(0, (down - 0.82) / 0.17))
    pc.up.set(0, tUp, -(1 - tUp)).normalize()
    pc.lookAt(C.tgt)
    pc.rotateZ(k.roll)
    const shift = film.mobile ? 0 : k.shift
    if (shift !== 0) pc.setViewOffset(size.width, size.height, -size.width * shift, 0, size.width, size.height)
    else pc.clearViewOffset()
    pc.updateProjectionMatrix()

    // the HTML sheet layer (paper before the film, the redline after) lies on the WebGL paper
    const sheetEl = labels.current.sheet
    if (sheetEl && p < 0.06) {
      pc.updateMatrixWorld()
      const q = SHEET_CORNERS.map(([x, z]) => {
        tmp.v.set(x, SHEET_Y, z).project(pc)
        return [(tmp.v.x * 0.5 + 0.5) * size.width, (-tmp.v.y * 0.5 + 0.5) * size.height] as Pt
      }) as [Pt, Pt, Pt, Pt]
      const m = quadMatrix(q)
      if (m !== sheetCss.current.m) {
        sheetCss.current.m = m
        sheetEl.style.transform = m
      }
      const v = [span(I, 1.9, 2.9), span(I, 2.75, 3.25), span(I, 3.1, 3.8), 1 - ease(p, 0.012, 0.04)].map((n) => n.toFixed(3))
      const key = v.join()
      if (key !== sheetCss.current.v) {
        sheetCss.current.v = key
        ;['--rl', '--ra', '--rn', '--rs'].forEach((k, i) => sheetEl.style.setProperty(k, v[i]))
      }
    }

    // lights
    const kl = key.current
    if (kl) {
      kl.intensity = s.key
      const center = new THREE.Vector3(-40, 0, 0)
      kl.target.position.copy(center)
      kl.position.copy(center).addScaledVector(s.sunDir, 220)
      kl.target.updateMatrixWorld()
      kl.color.setRGB(1, 1 - 0.06 * s.warm, 1 - 0.14 * s.warm)
    }
    scene.environmentIntensity = s.env
    gl.toneMappingExposure = s.exposure
    if (scene.fog instanceof THREE.Fog) {
      // portrait pulls the camera back, so the fog has to move back with it
      const fk = film.mobile && aspect < 1 ? 2.6 : 1
      scene.fog.near = s.fogNear * fk
      scene.fog.far = s.fogFar * fk
      scene.fog.color.setRGB(0.051, 0.055, 0.059).lerp(new THREE.Color(0.55, 0.55, 0.56).lerp(new THREE.Color(0.7, 0.6, 0.5), s.warm * 0.6), s.sky)
    }

    // pointer on the sheet
    ray.n.set(P.x, P.y)
    ray.rc.setFromCamera(ray.n, pc)
    ray.hitSheet = !!ray.rc.ray.intersectPlane(ray.plane, ray.v)
    if (ray.hitSheet) {
      if (!ptr.current.init || film.capture) {
        ptr.current.world.copy(ray.v)
        ptr.current.init = true
      } else easing.damp3(ptr.current.world, ray.v, 0.08, dt)
    }
    const pw = ptr.current.world
    const lp = lamp.current
    // the lamp comes on once the film takes over: it warms from amber to white as it
    // rakes in from the left edge of the sheet to rest under the pointer
    // it holds over the redline while that is drawn, then follows the pointer
    const lampOn = smoother(span(I, 0.15, 1.9))
    const sweep = smoother(span(I, 0, 2.4))
    tmp.tgt.lerpVectors(LAMP_FROM, LAMP_REST, sweep).lerp(pw, ease(I, 4.2, 6.2))
    if (lp) {
      lp.intensity = 5200 * s.lamp * lampOn
      lp.visible = s.lamp * lampOn > 0.01
      lp.color.copy(LAMP_COOL).lerp(LAMP_WARM, Math.sqrt(lampOn))
      lp.position.set(tmp.tgt.x - 6, 46, tmp.tgt.z + 10)
      lp.target.position.copy(tmp.tgt)
      lp.target.updateMatrixWorld()
    }
    const du = dust.mat.uniforms
    du.uI.value = s.lamp * lampOn
    dust.pts.visible = du.uI.value > 0.01
    if (dust.pts.visible) {
      du.uTime.value = film.time
      du.uPx.value = gl.getPixelRatio()
      du.uLamp.value.set(tmp.tgt.x - 6, 46, tmp.tgt.z + 10)
      du.uDir.value.subVectors(tmp.tgt, du.uLamp.value).normalize()
    }

    apply(B, s, size.width, size.height)

    // loupe pass: same scene, x-ray state, 3x closer
    // only while the cursor is over the sheet itself
    const sx0 = pw.x / S + CX
    const sy0 = pw.z / S + CY
    const onSheet = P.inside && !film.mobile && sx0 > 0 && sx0 < 1600 && sy0 > 0 && sy0 < 1100 && ray.hitSheet
    const wantL = s.loupe * (onSheet ? 1 : 0)
    loupeW.current = film.capture ? wantL : loupeW.current + (wantL - loupeW.current) * (1 - Math.exp(-dt * 12))
    const lo = loupeW.current
    loupe.disc.visible = loupe.shade.visible = lo > 0.01
    if (lo > 0.01) {
      const R = 9.5
      // a lens that faces the camera, lifted off the paper toward the viewer
      tmp.v.subVectors(pc.position, pw).normalize()
      loupe.disc.position.copy(pw).addScaledVector(tmp.v, 6)
      loupe.disc.quaternion.copy(pc.quaternion)
      loupe.disc.scale.setScalar(R * (0.7 + 0.3 * lo))
      loupe.shade.quaternion.copy(pc.quaternion)
      loupe.shade.position.copy(pw).addScaledVector(tmp.v, 4)
      tmp.pos.setFromMatrixColumn(pc.matrixWorld, 0).multiplyScalar(1.6)
      loupe.shade.position.add(tmp.pos)
      tmp.pos.setFromMatrixColumn(pc.matrixWorld, 1).multiplyScalar(-2.4)
      loupe.shade.position.add(tmp.pos)
      loupe.shade.scale.setScalar(R * (0.7 + 0.3 * lo))
      loupe.mat.uniforms.uO.value = lo
      ;(loupe.shade.material as THREE.ShaderMaterial).uniforms.uO.value = lo
      const x = XR.current
      Object.assign(x, s, { lvY: [...s.lvY], lvShow: [...s.lvShow], rise: [...s.rise], solid: [...s.solid], eq: [...s.eq] })
      x.rise[0] = 1
      x.solid[0] = 1
      x.eq[0] = 1
      x.paper = 0
      x.lineA = 0.75
      x.xray = 1
      apply(B, x, 768, 768)
      loupe.disc.visible = loupe.shade.visible = false
      const lc = loupe.lcam
      lc.position.set(pw.x + 7, 17, pw.z + 15)
      lc.lookAt(pw.x, 0.8, pw.z)
      lc.updateMatrixWorld()
      const auto = gl.shadowMap.autoUpdate
      gl.shadowMap.autoUpdate = false
      const prevEnv = scene.environmentIntensity
      scene.environmentIntensity = 0.55
      const prevKey = kl?.intensity ?? 0
      if (kl) kl.intensity = 2.2
      gl.setRenderTarget(loupe.target)
      gl.clear()
      gl.render(scene, lc)
      gl.setRenderTarget(null)
      gl.shadowMap.autoUpdate = auto
      scene.environmentIntensity = prevEnv
      if (kl) kl.intensity = prevKey
      loupe.disc.visible = loupe.shade.visible = true
      apply(B, s, size.width, size.height)
    }

    // walk pings, in capture order
    const pingT = span(p, 0.725, 0.905) * data.captures.length
    const walk = win(p, 0.725, 0.915, 0.01)
    B.pings.group.visible = walk > 0.01
    if (walk > 0.01) {
      B.pings.items.forEach((it) => {
        const age = pingT - it.mark.capIdx
        const on = age > 0 && age < 7
        it.ring.visible = it.beam.visible = on
        if (!on) return
        const ly = it.mark.level === 'SITE' ? 0 : s.lvY[BUILDING.indexOf(it.mark.level)]
        const f = Math.min(1, age / 1.2)
        it.ring.position.set(it.mark.x, ly + 0.08, it.mark.z)
        it.ring.scale.setScalar(1 + f * 2.2)
        ;(it.ring.material as THREE.MeshBasicMaterial).opacity = (1 - f) * walk
        it.beam.position.set(it.mark.x, ly, it.mark.z)
        const near = span(Math.hypot(it.mark.x - pc.position.x, it.mark.z - pc.position.z), 12, 34)
        it.beam.scale.set(0.6, 3 + 16 * Math.min(1, age / 0.6), 0.6)
        ;(it.beam.material as THREE.MeshBasicMaterial).opacity = 0.45 * Math.max(0, 1 - age / 7) * walk * near
      })
    }

    // HTML labels that track the scene
    const Ls = labels.current
    const place = (id: string, v: THREE.Vector3, o: number) => {
      const el = Ls[id]
      if (!el) return
      tmp.v.copy(v).project(pc)
      const vis = o > 0.01 && tmp.v.z < 1 && Math.abs(tmp.v.x) < 0.92 && Math.abs(tmp.v.y) < 0.84
      el.style.opacity = vis ? o.toFixed(3) : '0'
      if (!vis) return
      el.style.transform = `translate3d(${((tmp.v.x * 0.5 + 0.5) * size.width).toFixed(1)}px, ${((-tmp.v.y * 0.5 + 0.5) * size.height).toFixed(1)}px, 0)`
    }
    const lvO = win(p, 0.3, 0.375, 0.012) * (film.mobile ? 0 : 1)
    BUILDING.forEach((id, i) => place(`lv-${id}`, tmp.pos.set(32.5, s.lvY[i] + 2.6, -20.6), lvO))
    const stO = s.strata * win(p, 0.4, 0.5, 0.01)
    place('st-planned', tmp.pos.set(32.5, B.layout.top - 2, -20.6), stO)
    place('st-observed', tmp.pos.set(36.5, lerp(B.layout.top, B.layout.yObs, s.strata), -24.6), stO)
    place('st-decision', tmp.pos.set(36.5, lerp(B.layout.top, B.layout.yDec, s.strata), -24.6), stO)
    place('m-planned', tmp.pos.set(B.star.ghostPos.x + 5.5, s.lvY[3] + 3.6, B.star.ghostPos.z), s.ghost * win(p, 0.53, 0.7))
    place('m-seen', tmp.pos.set(B.star.realPos.x + 5.5, s.lvY[2] + 3.6, B.star.realPos.z), s.real * win(p, 0.545, 0.7))
    place('m-decision', B.star.amberFrom, s.amber)
    const walkO = win(p, 0.73, 0.875, 0.008)
    for (const [id, v] of Object.entries(LABEL_SPOTS)) {
      tmp.pos.set(...v)
      const d = tmp.pos.distanceTo(pc.position)
      place(id, tmp.pos, walkO * (1 - span(d, 55, 80)) * span(d, 4, 9))
    }

    // the cursor readout: grid reference and the room under the lamp
    const cur = Ls.cursor
    if (cur) {
      const sx = pw.x / S + CX
      const sy = pw.z / S + CY
      const col = Math.round((sx - 140) / 150)
      const row = Math.round((sy - 120) / 110) + 1
      const inGrid = col >= 0 && col <= 7 && row >= 1 && row <= 8
      const room = assets?.plans.L1.rooms.find((r) => sx > r.pts[0][0] && sx < r.pts[2][0] && sy > r.pts[0][1] && sy < r.pts[2][1])
      const text = `${room ? room.id : inGrid ? 'A-101' : 'off the plan'}${inGrid ? ` · grid ${String.fromCharCode(65 + col)}-${row}` : ''}`
      if (text !== lastRoom.current) {
        lastRoom.current = text
        cur.textContent = text
      }
      tmp.v.copy(pw).project(pc)
      const o = loupeW.current
      cur.style.opacity = o.toFixed(3)
      cur.style.transform = `translate3d(${((tmp.v.x * 0.5 + 0.5) * size.width).toFixed(1)}px, ${((-tmp.v.y * 0.5 + 0.5) * size.height).toFixed(1)}px, 0)`
    }

    if (readyFrames.current < 3 && ++readyFrames.current === 3) onReady()
  })

  if (!B) return null
  return (
    <>
      <primitive object={B.root} />
      <primitive object={loupe.shade} />
      <primitive object={loupe.disc} />
      <primitive object={dust.pts} />
      <directionalLight
        ref={key}
        castShadow
        intensity={2.4}
        shadow-mapSize={hi ? [4096, 4096] : [2048, 2048]}
        shadow-bias={-0.0003}
        shadow-normalBias={hi ? 0.05 : 0.1}
        shadow-camera-left={-100}
        shadow-camera-right={100}
        shadow-camera-top={100}
        shadow-camera-bottom={-100}
        shadow-camera-near={10}
        shadow-camera-far={480}
      />
      <spotLight ref={lamp} angle={0.36} penumbra={1} decay={2} distance={0} color="#fff6ea" />
    </>
  )
}

function AO({ hi }: { hi: boolean }) {
  const { scene, camera, size } = useThree()
  const pass = useMemo(() => {
    const p = new N8AOPostPass(scene, camera, size.width, size.height)
    p.configuration.aoRadius = 2.6
    p.configuration.distanceFalloff = 1.2
    p.configuration.intensity = hi ? 2.4 : 1.8
    p.configuration.halfRes = true
    p.configuration.gammaCorrection = false
    p.setQualityMode(hi ? 'Medium' : 'Low')
    return p
    // size changes go through composer.setSize
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scene, camera, hi])
  return <primitive object={pass} />
}

function Post({ hi }: { hi: boolean }) {
  return (
    <EffectComposer multisampling={hi ? 4 : 0} enableNormalPass={false}>
      <AO hi={hi} />
      <Bloom luminanceThreshold={3.2} luminanceSmoothing={0.2} intensity={0.85} mipmapBlur radius={0.55} />
      <Vignette offset={0.32} darkness={0.58} />
      <Noise premultiply blendFunction={BlendFunction.OVERLAY} opacity={0.07} />
    </EffectComposer>
  )
}

export default function Film(props: Props) {
  const hi = props.quality === 'high'
  const [dpr, setDpr] = useState(hi ? 1.75 : 1.25)
  return (
    <Canvas
      shadows
      dpr={Math.min(dpr, typeof window !== 'undefined' ? window.devicePixelRatio || 1 : 1)}
      gl={{ antialias: false, alpha: false, powerPreference: 'high-performance', stencil: false, preserveDrawingBuffer: film.capture }}
      camera={{ fov: 18, near: 0.4, far: 3200, position: [-23, 318, 6] }}
      style={{ position: 'absolute', inset: 0 }}
      aria-hidden
    >
      <PerformanceMonitor onDecline={() => setDpr((d) => Math.max(1, d - 0.25))} onIncline={() => setDpr((d) => Math.min(hi ? 1.75 : 1.25, d + 0.25))} />
      <World {...props} />
      <Post hi={hi} />
    </Canvas>
  )
}
