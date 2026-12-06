// Records the live API into public/fixtures/<pid>/ so the console can render offline.
// Usage: node scripts/record-fixtures.mjs [pid] [--media]   (API must be running)
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const API = (process.env.VITE_API_URL ?? 'http://localhost:8000').replace(/\/$/, '')
const pid = process.argv.find((a, i) => i > 1 && !a.startsWith('--')) ?? 'alpha'
const media = process.argv.includes('--media')
const out = path.join(ROOT, 'public/fixtures', pid)
fs.mkdirSync(path.join(out, 'drawings'), { recursive: true })
fs.mkdirSync(path.join(ROOT, 'public/fixtures/_'), { recursive: true })

const get = async (p) => {
  const r = await fetch(API + p)
  if (!r.ok) throw new Error(`${r.status} on ${p}`)
  return r
}
const projects = await (await get('/api/projects')).json()
fs.writeFileSync(path.join(ROOT, 'public/fixtures/_/projects.json'), JSON.stringify(projects))
const proj = projects.timeline.find((p) => p.id === pid)
const end = new Date(Date.parse(proj.sim_end) + 86_400_000).toISOString()
fs.writeFileSync(path.join(out, 'snapshot.json'), JSON.stringify(await (await get(`/api/projects/${pid}/snapshot?as_of=${encodeURIComponent(end)}`)).json()))
fs.writeFileSync(path.join(out, 'timeline.json'), JSON.stringify(await (await get(`/api/projects/${pid}/timeline`)).json()))
for (const l of proj.levels) {
  const sheet = l.drawing.split('/').pop().replace(/\.svg$/, '')
  fs.writeFileSync(path.join(out, 'drawings', `${sheet}.svg`), await (await get(`/api/projects/${pid}/drawings/${sheet}.svg`)).text())
}
if (media) {
  const snap = JSON.parse(fs.readFileSync(path.join(out, 'snapshot.json'), 'utf8'))
  const seen = new Set()
  for (const e of snap.evidence) {
    if (seen.has(e.source) || !['image', 'audio', 'video'].includes(e.source_kind)) continue
    seen.add(e.source)
    const dest = path.join(out, e.source)
    fs.mkdirSync(path.dirname(dest), { recursive: true })
    fs.writeFileSync(dest, Buffer.from(await (await get(`/api/projects/${pid}/evidence/${e.id}/file`)).arrayBuffer()))
  }
}
console.log(`recorded ${pid} into ${path.relative(ROOT, out)}`)
