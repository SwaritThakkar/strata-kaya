// Screenshots of the console against the running dev server (and the live API).
// Usage: node scripts/shoot-console.mjs [--only name,name] [--sizes 1440,1920]
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const OUT = path.join(ROOT, 'screenshots')
const BASE = process.env.SHOOT_URL ?? 'http://localhost:5173'
fs.mkdirSync(OUT, { recursive: true })
const arg = (k) => {
  const i = process.argv.indexOf(k)
  return i > -1 ? process.argv[i + 1] : null
}
const only = arg('--only')?.split(',')
const sizes = (arg('--sizes') ?? '1440,1920').split(',').map(Number)
const VP = { 1440: { width: 1440, height: 900 }, 1920: { width: 1920, height: 1080 } }
const click = (name) => async (p) => {
  await p.getByRole('button', { name }).first().click()
  await p.waitForTimeout(900)
}

const shots = [
  { name: 'today', url: '/app' },
  { name: 'today-hover', url: '/app', after: async (p) => { await p.locator('nav[aria-label="Findings"] li button').nth(2).hover(); await p.waitForTimeout(900) } },
  { name: 'site', url: '/app/site' },
  { name: 'site-finding', url: '/app/site?finding=WRONG_LOCATION' },
  { name: 'site-compare', url: '/app/site?view=compare&finding=WRONG_LOCATION' },
  { name: 'graph', url: '/app/graph', wait: 3500 },
  { name: 'graph-focus', url: '/app/graph', wait: 3000, after: async (p) => { await p.getByLabel('Find in the graph').fill('CH-4B'); await p.keyboard.press('Enter'); await p.waitForTimeout(1400) } },
  { name: 'graph-past', url: '/app/graph?as_of=2027-03-04T21:00:00Z', wait: 3500 },
  { name: 'timeline', url: '/app/timeline?as_of=2027-03-04T21:00:00Z' },
  { name: 'records', url: '/app/records' },
  { name: 'ask', url: '/app?finding=DECISION_NOT_IN_SYSTEM', after: async (p) => { await p.keyboard.press('/'); await p.waitForTimeout(1200) } },
  { name: 'json', url: '/app?finding=WRONG_LOCATION&panel=json' },
  { name: 'palette', url: '/app', after: async (p) => { await p.keyboard.press('Meta+k'); await p.keyboard.type('CH-4'); await p.waitForTimeout(300) } },
  { name: 'light', url: '/app/graph', theme: 'light', wait: 3500 },
  { name: 'light-today', url: '/app', theme: 'light' },
  { name: 'offline', url: '/app/site?finding=DECISION_NOT_IN_SYSTEM', offline: true },
]
void click

const browser = await chromium.launch()
for (const size of sizes) {
  for (const s of shots) {
    if (only && !only.includes(s.name)) continue
    const ctx = await browser.newContext({ viewport: VP[size], deviceScaleFactor: 1, colorScheme: s.theme ?? 'dark' })
    const page = await ctx.newPage()
    if (s.offline) await page.route(/localhost:8000/, (r) => r.abort())
    page.on('console', (m) => m.type() === 'error' && !s.offline && console.log(`[${s.name}] console:`, m.text().slice(0, 200)))
    page.on('pageerror', (e) => console.log(`[${s.name}] pageerror:`, e.message.slice(0, 300)))
    await page.goto(BASE + s.url, { waitUntil: 'networkidle' })
    await page.waitForTimeout(s.wait ?? 1800)
    if (s.after) await s.after(page)
    const file = path.join(OUT, `console-${s.name}-${size}.png`)
    await page.screenshot({ path: file })
    console.log('wrote', path.relative(ROOT, file))
    await ctx.close()
  }
}
await browser.close()
