// Renders the film to video by stepping a deterministic progress and screenshotting each frame.
// Usage (dev server on :5173): node src/story/film/tools/render.mjs [--clean] [--seconds 32] [--fps 30] [--out public/story/film]
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../../..')
const arg = (k, d) => {
  const i = process.argv.indexOf(k)
  return i > -1 ? process.argv[i + 1] : d
}
const clean = process.argv.includes('--clean')
const SECONDS = Number(arg('--seconds', 32))
const FPS = Number(arg('--fps', 30))
const OUT = path.resolve(ROOT, arg('--out', clean ? 'public/story/film' : 'screenshots/film-titled'))
const W = 1920
const H = 1080
const BASE = process.env.FILM_URL ?? 'http://localhost:5173'
const dir = fs.mkdtempSync(path.join(process.env.FRAMES_DIR ?? os.tmpdir(), 'film-frames-'))

const browser = await chromium.launch({ headless: true, args: ['--use-angle=metal', '--enable-gpu', '--ignore-gpu-blocklist'] })
const page = await browser.newPage({ viewport: { width: W, height: H }, deviceScaleFactor: 1 })
await page.goto(`${BASE}/?capture=1${clean ? '&clean=1' : ''}`, { waitUntil: 'networkidle' })
await page.waitForFunction(() => window.__film?.ready?.(), null, { timeout: 90000 })
const N = Math.round(SECONDS * FPS)
for (let i = 0; i < N; i++) {
  const p = i / (N - 1)
  await page.evaluate((p) => window.__film.seek(p), p)
  await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(r)))))
  await page.screenshot({ path: path.join(dir, `f${String(i).padStart(4, '0')}.jpg`), type: 'jpeg', quality: 93 })
  if (i % 60 === 0) process.stdout.write(`${i}/${N} `)
  if (clean && Math.abs(p - 0.345) < 0.5 / N) fs.copyFileSync(path.join(dir, `f${String(i).padStart(4, '0')}.jpg`), path.join(path.dirname(OUT), 'film-poster.jpg'))
}
await browser.close()
const ff = (args) => execFileSync('ffmpeg', ['-y', '-loglevel', 'error', ...args], { stdio: 'inherit' })
ff(['-framerate', String(FPS), '-i', path.join(dir, 'f%04d.jpg'), '-c:v', 'libx264', '-preset', 'slow', '-crf', '21', '-g', String(FPS / 2), '-pix_fmt', 'yuv420p', '-movflags', '+faststart', `${OUT}.mp4`])
if (clean) ff(['-framerate', String(FPS), '-i', path.join(dir, 'f%04d.jpg'), '-c:v', 'libvpx-vp9', '-b:v', '0', '-crf', '36', '-row-mt', '1', '-g', String(FPS / 2), '-deadline', 'good', '-cpu-used', '4', `${OUT}.webm`])
fs.rmSync(dir, { recursive: true, force: true })
console.log(`\nwrote ${OUT}.mp4${clean ? ' and .webm' : ''}`)
