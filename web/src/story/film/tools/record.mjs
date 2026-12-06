// Records a real scroll through the landing page (Lenis on, mouse wheel, pointer moving),
// plus a reduced-motion check. Usage (dev server on :5173): node src/story/film/tools/record.mjs
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../../..')
const OUT = path.join(ROOT, 'screenshots')
const BASE = process.env.FILM_URL ?? 'http://localhost:5173'
const browser = await chromium.launch({ headless: true, args: ['--use-angle=metal', '--enable-gpu', '--ignore-gpu-blocklist'] })

const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, recordVideo: { dir: OUT, size: { width: 1440, height: 900 } } })
const page = await ctx.newPage()
const errors = []
page.on('pageerror', (e) => errors.push(String(e)))
await page.goto(BASE, { waitUntil: 'networkidle' })
await page.waitForFunction(() => document.documentElement.dataset.film === 'ready', null, { timeout: 90000 })
// hero: sweep the loupe across the sheet
for (let i = 0; i <= 60; i++) {
  const t = i / 60
  await page.mouse.move(900 + Math.sin(t * Math.PI * 2) * 260, 430 + Math.sin(t * Math.PI * 4) * 140)
  await page.waitForTimeout(40)
}
// scroll the film with the wheel; Lenis smooths it
const total = await page.evaluate(() => document.querySelector('.fm').offsetHeight - innerHeight)
const steps = 340
const fpsSamples = []
for (let i = 0; i < steps; i++) {
  await page.mouse.wheel(0, total / steps)
  await page.waitForTimeout(90)
  if (i % 40 === 0)
    fpsSamples.push(
      await page.evaluate(
        () =>
          new Promise((r) => {
            let n = 0
            const t0 = performance.now()
            const f = () => (performance.now() - t0 > 500 ? r(Math.round((n * 1000) / (performance.now() - t0))) : (n++, requestAnimationFrame(f)))
            requestAnimationFrame(f)
          }),
      ),
    )
}
await page.waitForTimeout(1500)
const video = page.video()
await ctx.close()
const src = await video.path()
fs.renameSync(src, path.join(OUT, 'film-scroll.webm'))
console.log('scroll fps samples', fpsSamples.join(' '), 'errors', errors.length ? errors : 'none')

// reduced motion renders the still layout
const rm = await browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' })
const rmErr = []
rm.on('pageerror', (e) => rmErr.push(String(e)))
await rm.goto(BASE, { waitUntil: 'networkidle' })
await rm.waitForTimeout(1500)
await rm.screenshot({ path: path.join(OUT, 'film-reduced-motion.png') })
console.log('reduced motion errors', rmErr.length ? rmErr : 'none')
await browser.close()
