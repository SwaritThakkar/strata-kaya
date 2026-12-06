// Screenshot of the reduced-motion layout. Usage: node src/story/film/tools/reduced.mjs
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../../..')
const b = await chromium.launch()
const p = await b.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' })
await p.goto(process.env.FILM_URL ?? 'http://localhost:5173', { waitUntil: 'networkidle' })
await p.waitForTimeout(1200)
await p.screenshot({ path: path.join(ROOT, 'screenshots', 'film-reduced-motion.png') })
await b.close()
