import * as THREE from 'three'
import { CX, CY, FOOT, S, WALL_H } from './sheets'

// Shader patches on top of MeshStandardMaterial, so walls, floors and ground keep
// physically based lighting, shadows and AO, and only add the drafting behaviour.

const NOISE = /* glsl */ `
float fh(vec2 p){ return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float fn(vec2 p){ vec2 i = floor(p), f = fract(p); f = f*f*(3.0-2.0*f);
  return mix(mix(fh(i), fh(i+vec2(1,0)), f.x), mix(fh(i+vec2(0,1)), fh(i+vec2(1,1)), f.x), f.y); }
float fbm(vec2 p){ float a = 0.5, s = 0.0; for (int i = 0; i < 4; i++){ s += a * fn(p); p *= 2.03; a *= 0.5; } return s; }
`

export type WallUniforms = {
  uRise: { value: number }
  uSolid: { value: number }
  uLine: { value: number }
  uInk: { value: THREE.Color }
  uFade: { value: number }
}

const WALL_VERT_HEAD = /* glsl */ `
attribute float aDelay;
attribute float aExt;
uniform float uRise;
varying vec3 vBox;
varying vec3 vSc;
varying float vExt;
varying float vTop;
varying float vY;
varying float vT;
varying vec3 vWP;
`

const WALL_PROJECT = /* glsl */ `
vec3 sc = vec3(length(instanceMatrix[0].xyz), length(instanceMatrix[1].xyz), length(instanceMatrix[2].xyz));
vBox = (transformed + vec3(0.5, 0.0, 0.5)) * sc;
vSc = sc;
vExt = aExt;
float tR = clamp((uRise - aDelay * 0.55) / 0.45, 0.0, 1.0);
tR = tR * tR * (3.0 - 2.0 * tR);
vT = tR;
float topY = tR * ${WALL_H.toFixed(2)} - (tR <= 0.0 ? 0.08 : 0.0);
vec4 ip = instanceMatrix * vec4(transformed, 1.0);
ip.y = min(ip.y, topY);
vTop = topY;
vY = ip.y;
vWP = (modelMatrix * ip).xyz;
vec4 mvPosition = modelViewMatrix * ip;
gl_Position = projectionMatrix * mvPosition;
`

const WALL_WORLDPOS = /* glsl */ `
vec4 worldPosition = modelMatrix * ip;
`

const WALL_FRAG_HEAD = /* glsl */ `
uniform float uSolid;
uniform float uFade;
uniform float uLine;
uniform vec3 uInk;
varying vec3 vBox;
varying vec3 vSc;
varying float vExt;
varying float vTop;
varying float vY;
varying float vT;
varying vec3 vWP;
${NOISE}
float wallLine(){
  vec3 e = min(vBox, vSc - vBox);
  float mn = min(e.x, min(e.y, e.z));
  float mx = max(e.x, max(e.y, e.z));
  float e2 = e.x + e.y + e.z - mn - mx;
  float w = fwidth(e2);
  float l = 1.0 - smoothstep(w * 0.6, w * 1.8, e2);
  // the scan front: a pencil line riding the top while the wall rises
  float scan = (1.0 - smoothstep(0.0, 0.05, vTop - vY)) * step(0.001, vT) * (1.0 - step(0.999, vT));
  return max(l, scan);
}
bool wallKeep(float line){
  if (fh(floor(gl_FragCoord.xy)) > uFade) return false;
  float n = fbm(vWP.xz * 0.9 + vWP.y * 0.7);
  float h = clamp(vBox.y / max(vSc.y, 0.001), 0.0, 1.0);
  float m = step(n * 0.4 + h * 0.6, uSolid * 1.4 - 0.02);
  return m > 0.5 || line > 0.35;
}
`

export function wallMaterials(color: string) {
  const uniforms: WallUniforms = { uRise: { value: 0 }, uSolid: { value: 0 }, uLine: { value: 0.75 }, uInk: { value: new THREE.Color('#26282c') }, uFade: { value: 1 } }
  const mat = new THREE.MeshStandardMaterial({ color, roughness: 0.86, metalness: 0 })
  mat.onBeforeCompile = (sh) => {
    Object.assign(sh.uniforms, uniforms)
    sh.vertexShader = WALL_VERT_HEAD + sh.vertexShader.replace('#include <project_vertex>', WALL_PROJECT).replace('#include <worldpos_vertex>', WALL_WORLDPOS)
    sh.fragmentShader =
      WALL_FRAG_HEAD +
      sh.fragmentShader.replace(
        '#include <color_fragment>',
        /* glsl */ `#include <color_fragment>
        float ln = wallLine();
        if (!wallKeep(ln)) discard;
        if (vExt > 0.5) {
          float j = abs(fract(vBox.x / 3.2 + 0.5) - 0.5) * 3.2;
          float fj = fwidth(j);
          float joint = 1.0 - smoothstep(fj * 0.5, fj * 1.6, j);
          float band = 1.0 - smoothstep(0.0, fwidth(vBox.y) * 1.5, abs(vBox.y - 4.2));
          diffuseColor.rgb *= 1.0 - 0.18 * max(joint, band) * uSolid;
          diffuseColor.rgb *= 0.94 + 0.08 * fbm(vWP.xz * 0.35 + vWP.y * 0.5);
        }
        diffuseColor.rgb = mix(diffuseColor.rgb, uInk, ln * uLine);`,
      )
  }
  const depth = new THREE.MeshDepthMaterial({ depthPacking: THREE.RGBADepthPacking })
  depth.onBeforeCompile = (sh) => {
    Object.assign(sh.uniforms, uniforms)
    sh.vertexShader = WALL_VERT_HEAD + sh.vertexShader.replace('#include <project_vertex>', WALL_PROJECT).replace('#include <worldpos_vertex>', WALL_WORLDPOS)
    sh.fragmentShader = WALL_FRAG_HEAD + sh.fragmentShader.replace('#include <clipping_planes_fragment>', `#include <clipping_planes_fragment>\n if (!wallKeep(0.0)) discard;`)
  }
  // the WALL_PROJECT chunk needs vWP even when worldpos is skipped
  mat.customProgramCacheKey = () => 'strata-wall'
  depth.customProgramCacheKey = () => 'strata-wall-depth'
  return { mat, depth, uniforms }
}

export type FloorUniforms = {
  uMask: { value: THREE.Texture | null }
  uPaper: { value: number }
  uLineA: { value: number }
  uShow: { value: number }
  uHole: { value: THREE.Vector4 }
  uLamp: { value: THREE.Vector3 }
  uLampI: { value: number }
  uGhost: { value: number }
}

/** Floor plate: the drawing sheet as vellum (hero) that becomes a concrete slab with pencil linework. */
export function floorMaterial(hero: boolean) {
  const uniforms: FloorUniforms = {
    uMask: { value: null },
    uPaper: { value: hero ? 1 : 0 },
    uLineA: { value: 0.5 },
    uShow: { value: 1 },
    uHole: { value: new THREE.Vector4(0, 0, 0, 0) },
    uLamp: { value: new THREE.Vector3() },
    uLampI: { value: 0 },
    uGhost: { value: 0 },
  }
  const mat = new THREE.MeshStandardMaterial({ color: '#cfccc6', roughness: 0.92, metalness: 0, transparent: true })
  mat.onBeforeCompile = (sh) => {
    Object.assign(sh.uniforms, uniforms)
    sh.vertexShader = 'varying vec3 vWP2;\n' + sh.vertexShader.replace('#include <worldpos_vertex>', '#include <worldpos_vertex>\n vWP2 = (modelMatrix * vec4(transformed, 1.0)).xyz;')
    sh.fragmentShader =
      /* glsl */ `
      uniform sampler2D uMask; uniform float uPaper; uniform float uLineA; uniform float uShow; uniform vec4 uHole;
      uniform vec3 uLamp; uniform float uLampI; uniform float uGhost;
      varying vec3 vWP2;
      ${NOISE}
      ` +
      sh.fragmentShader
        .replace(
          '#include <color_fragment>',
          /* glsl */ `#include <color_fragment>
          vec2 sh2 = vec2(vWP2.x / ${S.toFixed(6)} + ${CX.toFixed(1)}, vWP2.z / ${S.toFixed(6)} + ${CY.toFixed(1)});
          if (sh2.x > uHole.x && sh2.x < uHole.z && sh2.y > uHole.y && sh2.y < uHole.w) discard;
          vec2 suv = vec2(sh2.x / 1600.0, 1.0 - sh2.y / 1100.0);
          float ink = texture2D(uMask, suv).r;
          float fx = smoothstep(${FOOT.x0 - 4}.0, ${FOOT.x0 + 2}.0, sh2.x) * (1.0 - smoothstep(${FOOT.x1 - 2}.0, ${FOOT.x1 + 4}.0, sh2.x));
          float fy = smoothstep(${FOOT.y0 - 4}.0, ${FOOT.y0 + 2}.0, sh2.y) * (1.0 - smoothstep(${FOOT.y1 - 2}.0, ${FOOT.y1 + 4}.0, sh2.y));
          float inFoot = fx * fy;
          float sheet = step(0.0, sh2.x) * step(sh2.x, 1600.0) * step(0.0, sh2.y) * step(sh2.y, 1100.0);
          // vellum: warm white with long fibres and a little tooth
          float fib = fbm(vec2(sh2.x * 0.012, sh2.y * 0.11)) * 0.6 + fbm(sh2 * 0.05) * 0.4;
          vec3 paper = vec3(0.88, 0.85, 0.78) * (0.95 + 0.07 * fib);
          vec3 conc = vec3(0.62, 0.615, 0.6) * (0.9 + 0.14 * fbm(sh2 * 0.02)) ;
          vec3 base = mix(conc, paper, uPaper);
          vec3 lineCol = mix(vec3(0.16, 0.17, 0.19), vec3(0.03, 0.17, 0.3), uPaper);
          float la = mix(uLineA, 0.92, uPaper);
          diffuseColor.rgb = mix(base, lineCol, ink * la);
          if (fh(floor(gl_FragCoord.xy)) > uShow) discard;
          float a = mix(inFoot, sheet, uPaper);
          // ghost: only the drawing's linework stays, in the planned colour
          diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.27, 0.37, 0.5) * 2.2, uGhost * ink);
          a *= mix(1.0, clamp(ink * 1.1, 0.0, 1.0) * 0.95 + 0.03, uGhost);
          if (a < 0.01) discard;
          diffuseColor.a *= a;`,
        )
        .replace(
          '#include <roughnessmap_fragment>',
          `#include <roughnessmap_fragment>
          roughnessFactor = mix(roughnessFactor, 0.78, uPaper);`,
        )
  }
  mat.customProgramCacheKey = () => (hero ? 'strata-floor-hero' : 'strata-floor')
  return { mat, uniforms }
}

export type GroundUniforms = { uMask: { value: THREE.Texture | null }; uSite: { value: number }; uBase: { value: THREE.Color } }

/** Ground: the desk under the sheet, which becomes the site with C-101 painted on it. */
export function groundMaterial() {
  const uniforms: GroundUniforms = { uMask: { value: null }, uSite: { value: 0 }, uBase: { value: new THREE.Color('#141517') } }
  const mat = new THREE.MeshStandardMaterial({ color: '#ffffff', roughness: 0.96, metalness: 0 })
  mat.onBeforeCompile = (sh) => {
    Object.assign(sh.uniforms, uniforms)
    sh.vertexShader = 'varying vec3 vWP3;\n' + sh.vertexShader.replace('#include <worldpos_vertex>', '#include <worldpos_vertex>\n vWP3 = (modelMatrix * vec4(transformed, 1.0)).xyz;')
    sh.fragmentShader =
      /* glsl */ `
      uniform sampler2D uMask; uniform float uSite; uniform vec3 uBase;
      varying vec3 vWP3;
      ${NOISE}
      ` +
      sh.fragmentShader.replace(
        '#include <color_fragment>',
        /* glsl */ `#include <color_fragment>
        // world → building sheet units → C-101 sheet units
        vec2 b = vec2(vWP3.x / ${S.toFixed(6)} + ${CX.toFixed(1)}, vWP3.z / ${S.toFixed(6)} + ${CY.toFixed(1)});
        vec2 c = (b - vec2(${FOOT.x0}.0, ${FOOT.y0}.0)) / 2.4 + vec2(746.0, 346.0);
        float inside = step(100.0, c.x) * step(c.x, 1240.0) * step(70.0, c.y) * step(c.y, 930.0);
        float ink = texture2D(uMask, vec2(c.x / 1600.0, 1.0 - c.y / 1100.0)).r * inside;
        float g = fbm(vWP3.xz * 0.6) * 0.6 + fbm(vWP3.xz * 7.0) * 0.4;
        vec3 base = uBase * (0.85 + 0.3 * g);
        diffuseColor.rgb = mix(base, vec3(0.5, 0.5, 0.52), ink * uSite * 0.55);`,
      )
  }
  mat.customProgramCacheKey = () => 'strata-ground'
  return { mat, uniforms }
}

/** Sky dome: graphite studio that opens into a desaturated day sky during the walk. */
export function skyMaterial() {
  return new THREE.ShaderMaterial({
    side: THREE.BackSide,
    depthWrite: false,
    fog: false,
    uniforms: {
      uBg: { value: new THREE.Color('#0d0e0f') },
      uDay: { value: 0 },
      uSun: { value: new THREE.Vector3(0, 1, 0) },
      uWarm: { value: 0 },
    },
    vertexShader: /* glsl */ `varying vec3 vD; void main(){ vD = normalize(position); gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); gl_Position.z = gl_Position.w; }`,
    fragmentShader: /* glsl */ `
      uniform vec3 uBg; uniform float uDay; uniform vec3 uSun; uniform float uWarm; varying vec3 vD;
      void main(){
        float h = clamp(vD.y, -0.2, 1.0);
        vec3 zen = vec3(0.16, 0.24, 0.34);
        vec3 hor = mix(vec3(0.66, 0.66, 0.64), vec3(0.86, 0.64, 0.46), uWarm);
        vec3 day = mix(hor, zen, pow(clamp(h, 0.0, 1.0), 0.55));
        day = mix(day, vec3(0.2, 0.2, 0.21), smoothstep(0.0, -0.12, h));
        float sd = max(dot(normalize(vD), normalize(uSun)), 0.0);
        day += vec3(1.0, 0.9, 0.78) * (pow(sd, 900.0) * 8.0 + pow(sd, 10.0) * 0.28 * (0.5 + uWarm) + pow(sd, 3.0) * 0.08 * uWarm);
        gl_FragColor = vec4(mix(uBg, day, uDay), 1.0);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }`,
  })
}

/** Graph threads: tubes that draw on along their length. Colour per thread, one draw call. */
export function threadMaterial() {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    uniforms: { uDraw: { value: 0 }, uOpacity: { value: 1 }, uTime: { value: 0 } },
    vertexShader: /* glsl */ `
      attribute float aStart; attribute vec3 aColor; attribute float aLen;
      varying float vU; varying float vStart; varying vec3 vCol; varying float vLen;
      void main(){ vU = uv.x; vStart = aStart; vCol = aColor; vLen = aLen;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
    fragmentShader: /* glsl */ `
      uniform float uDraw; uniform float uOpacity; uniform float uTime;
      varying float vU; varying float vStart; varying vec3 vCol; varying float vLen;
      void main(){
        float d = clamp((uDraw - vStart) / 0.12, 0.0, 1.0);
        if (vU > d) discard;
        float head = smoothstep(d - 0.06, d, vU) * step(d, 0.999);
        float pulse = 0.5 + 0.5 * sin((vU * vLen * 0.6 - uTime * 2.0));
        vec3 c = vCol * (0.85 + 0.25 * pulse) + head * 0.6;
        gl_FragColor = vec4(c, uOpacity * (0.55 + 0.45 * head));
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }`,
  })
}

/** Plain standard material that dissolves in with a screen-space dither (no sorting issues). */
export function ditherMaterial(params: THREE.MeshStandardMaterialParameters) {
  const u = { value: 1 }
  const mat = new THREE.MeshStandardMaterial(params)
  mat.onBeforeCompile = (sh) => {
    sh.uniforms.uShow = u
    sh.fragmentShader =
      'uniform float uShow;\nfloat dh(vec2 p){ return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }\n' +
      sh.fragmentShader.replace('#include <clipping_planes_fragment>', '#include <clipping_planes_fragment>\n if (dh(floor(gl_FragCoord.xy)) > uShow) discard;')
  }
  mat.customProgramCacheKey = () => 'strata-dither'
  return { mat, u }
}
