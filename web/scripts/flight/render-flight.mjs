// Render a Site Fly drone flight (A or B) to a 1280x720 mp4, frame by frame (deterministic, no screen recording).
// usage: node scripts/flight/render-flight.mjs A out.mp4 [fps] [--still t1,t2,...]
import { spawn } from 'node:child_process'
import { mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const here = dirname(fileURLToPath(import.meta.url))
const [name = 'A', out = `flight_${name}.mp4`, fpsArg = '25'] = process.argv.slice(2)
const stillIdx = process.argv.indexOf('--still')
const stills = stillIdx > 0 ? process.argv[stillIdx + 1].split(',').map(Number) : null
const fps = Number(fpsArg)
const files = {
  'index.html': ['text/html', '<!doctype html><html><body style="margin:0"><script type="module">import "./scene.js"; window.ready = true</script></body></html>'],
  'scene.js': ['text/javascript', readFileSync(join(here, 'scene.js'))],
  'three.module.js': ['text/javascript', readFileSync(join(here, '../../node_modules/three/build/three.module.js'))],
  'three.core.js': ['text/javascript', readFileSync(join(here, '../../node_modules/three/build/three.core.js'))],
}
const browser = await chromium.launch({ args: ['--use-angle=metal', '--enable-gpu'] })
const page = await browser.newPage({ viewport: { width: 1280, height: 720 } })
await page.route('http://flight.local/**', (r) => {
  const f = files[new URL(r.request().url()).pathname.slice(1)]
  return f ? r.fulfill({ contentType: f[0], body: f[1] }) : r.fulfill({ status: 404 })
})
page.on('console', (m) => console.log('page:', m.text()))
await page.goto('http://flight.local/index.html')
await page.waitForFunction(() => window.ready && window.flight)
const dur = await page.evaluate((n) => window.flight.setup(n), name)
const tmp = join(here, `.frames_${name}`)
rmSync(tmp, { recursive: true, force: true })
mkdirSync(tmp, { recursive: true })
const times = stills ?? Array.from({ length: Math.floor(dur * fps) }, (_, i) => i / fps)
for (let i = 0; i < times.length; i++) {
  const url = await page.evaluate((t) => { window.flight.renderAt(t); return window.flight.frame() }, times[i])
  writeFileSync(join(tmp, stills ? `still_${times[i]}.jpg` : `f_${String(i).padStart(5, '0')}.jpg`), Buffer.from(url.split(',')[1], 'base64'))
}
await browser.close()
if (stills) {
  console.log('stills in', tmp)
} else {
  await new Promise((res, rej) => {
    const p = spawn('ffmpeg', ['-y', '-loglevel', 'error', '-framerate', String(fps), '-i', join(tmp, 'f_%05d.jpg'),
      '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '20', '-preset', 'medium', '-threads', '1',
      '-movflags', '+faststart', '-metadata', 'title=Strata Site Fly ' + name, out], { stdio: 'inherit' })
    p.on('exit', (c) => (c === 0 ? res() : rej(new Error('ffmpeg ' + c))))
  })
  rmSync(tmp, { recursive: true, force: true })
  console.log('wrote', out, dur.toFixed(1), 's')
}
