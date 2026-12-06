// Screenshots every view at 1440x900 and 1920x1080 against the dev server in fixtures mode.
// Usage: node scripts/shoot.mjs [--only name1,name2] [--sizes 1440]   (starts vite if needed)
import { spawn } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const OUT = path.join(ROOT, 'screenshots')
const BASE = process.env.SHOOT_URL ?? 'http://localhost:5173'
const DATA = process.env.SHOOT_DATA ?? 'fixtures'
fs.mkdirSync(OUT, { recursive: true })

const arg = (k) => {
  const i = process.argv.indexOf(k)
  return i > -1 ? process.argv[i + 1] : null
}
const only = arg('--only')?.split(',')
const sizes = (arg('--sizes') ?? '1440,1920').split(',').map(Number)
const VIEWPORTS = { 1440: { width: 1440, height: 900 }, 1920: { width: 1920, height: 1080 } }

const up = async () => {
  try {
    return (await fetch(BASE)).ok
  } catch {
    return false
  }
}

let server = null
if (!(await up())) {
  server = spawn('npx', ['vite', '--port', '5173', '--strictPort'], { cwd: ROOT, stdio: 'ignore', detached: true })
  for (let i = 0; i < 60 && !(await up()); i++) await new Promise((r) => setTimeout(r, 500))
}

const DAY4 = '2026-11-19T10:30:00-06:00'
const shots = [
  { name: '01-site', q: 'view=site', wait: 2600 },
  { name: '02-site-decision', q: 'view=site&finding=DECISION_NOT_IN_SYSTEM', wait: 2600 },
  { name: '03-twin', q: 'view=twin&node=eq:CH-4B', wait: 3800 },
  { name: '04-twin-diff', q: 'view=twin&diff=1&finding=DECISION_NOT_IN_SYSTEM', wait: 3800 },
  { name: '05-time-day4', q: `view=twin&at=${encodeURIComponent(DAY4)}`, wait: 3800 },
  { name: '06-walk', q: 'view=walk', wait: 2600, act: async (p) => p.evaluate(() => window.__walkSeek?.(24)) },
  { name: '07-ingest', q: 'view=ingest', wait: 1500 },
  { name: '08-evidence-audio', q: 'view=site&finding=AMBIGUOUS_IDENTITY', wait: 2600 },
  { name: '09-json', q: 'view=site&finding=SHORT_SHIPMENT&json=1', wait: 2600 },
  { name: '10-site-light', q: 'view=site&theme=light&finding=WRONG_LOCATION', wait: 2600, theme: 'light' },
  { name: '11-site-l1', q: 'view=site&finding=SPEC_MISMATCH', wait: 2600 },
]

const browser = await chromium.launch()
for (const size of sizes) {
  const ctx = await browser.newContext({ viewport: VIEWPORTS[size], deviceScaleFactor: 1 })
  for (const s of shots) {
    if (only && !only.includes(s.name)) continue
    const page = await ctx.newPage()
    page.on('pageerror', (e) => console.error(`[${s.name}] pageerror:`, e.message))
    page.on('console', (m) => m.type() === 'error' && console.error(`[${s.name}] console:`, m.text()))
    await page.addInitScript((t) => {
      try {
        localStorage.setItem('strata.theme', t)
      } catch {
        /* ignore */
      }
    }, s.theme ?? 'dark')
    await page.goto(`${BASE}/?data=${encodeURIComponent(DATA)}&${s.q}`)
    await page.waitForTimeout(s.wait)
    if (s.act) {
      await s.act(page)
      await page.waitForTimeout(1500)
    }
    const file = path.join(OUT, `${s.name}-${size}.png`)
    await page.screenshot({ path: file })
    console.log('shot', path.relative(ROOT, file))
    await page.close()
  }
  await ctx.close()
}
await browser.close()
if (server) process.kill(-server.pid)
