// Screenshots of every shot of the film at a fixed progress.
// Usage (dev server on :5173): node src/story/film/tools/shoot.mjs [--w 1440 --h 900] [--only hero,turn] [--fps]
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../../..')
const OUT = path.join(ROOT, 'screenshots')
fs.mkdirSync(OUT, { recursive: true })
const arg = (k, d) => {
  const i = process.argv.indexOf(k)
  return i > -1 ? process.argv[i + 1] : d
}
const W = Number(arg('--w', 1440))
const H = Number(arg('--h', 900))
const only = arg('--only', '')?.split(',').filter(Boolean)
const BASE = process.env.FILM_URL ?? 'http://localhost:5173'
const suffix = W < 800 ? `-${W}` : ''

export const SHOTS = [
  ['01-hero', 0.0],
  ['02-turn', 0.1],
  ['03-rise', 0.17],
  ['04-built', 0.255],
  ['05-explode', 0.345],
  ['06-layers', 0.45],
  ['07-moment-seen', 0.55],
  ['08-moment-leader', 0.61],
  ['09-moment-decision', 0.65],
  ['10-moment-finding', 0.685],
  ['11-walk-yard', 0.755],
  ['12-walk-tx', 0.8],
  ['13-walk-dock', 0.868],
  ['14-walk-rise', 0.9],
  ['15-resolve', 0.99],
]

export async function launch() {
  return chromium.launch({
    headless: true,
    args: ['--use-angle=metal', '--enable-gpu', '--ignore-gpu-blocklist', '--enable-webgl', '--disable-gpu-sandbox'],
  })
}

export async function openFilm(browser, w, h, mobile = false) {
  const page = await browser.newPage({ viewport: { width: w, height: h }, deviceScaleFactor: Number(process.env.DSF ?? 1), isMobile: mobile, hasTouch: mobile })
  const errors = []
  page.on('pageerror', (e) => errors.push(String(e)))
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))
  await page.goto(`${BASE}/?capture=1`, { waitUntil: 'networkidle' })
  await page.waitForFunction(() => window.__film?.ready?.(), null, { timeout: 90000 })
  return { page, errors }
}

export async function seek(page, p, settle = 3) {
  await page.evaluate((p) => window.__film.seek(p), p)
  // let the scene draw a few frames at this progress
  await page.evaluate((n) => new Promise((r) => {
    let k = 0
    const f = () => (++k >= n ? r() : requestAnimationFrame(f))
    requestAnimationFrame(f)
  }), settle)
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const browser = await launch()
  const { page, errors } = await openFilm(browser, W, H, W < 800)
  await page.mouse.move(W * 0.56, H * 0.76)
  for (const [name, p] of SHOTS) {
    if (only?.length && !only.some((o) => name.includes(o))) continue
    await seek(page, p, 6)
    await page.screenshot({ path: path.join(OUT, `film-${name}${suffix}.png`) })
    process.stdout.write(`${name} `)
  }
  if (!only?.length || only.includes('proof')) {
    await page.evaluate(() => document.querySelector('.fm-proof')?.scrollIntoView())
    await page.waitForTimeout(800)
    await page.screenshot({ path: path.join(OUT, `film-16-proof${suffix}.png`) })
  }
  if (process.argv.includes('--fps')) {
    const fps = await page.evaluate(async () => {
      const out = {}
      for (const p of [0, 0.2, 0.35, 0.45, 0.6, 0.78, 0.86, 0.98]) {
        window.__film.seek(p)
        await new Promise((r) => setTimeout(r, 300))
        const t0 = performance.now()
        let n = 0
        await new Promise((r) => {
          const f = () => (performance.now() - t0 > 1500 ? r() : (n++, requestAnimationFrame(f)))
          requestAnimationFrame(f)
        })
        out[p] = Math.round((n / (performance.now() - t0)) * 1000)
      }
      return out
    })
    console.log('\nfps', JSON.stringify(fps))
  }
  console.log('\nerrors:', errors.length ? errors.slice(0, 8).join('\n') : 'none')
  await browser.close()
}
