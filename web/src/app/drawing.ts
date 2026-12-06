// Fetches the level's floor-plan SVG once and restyles it as quiet linework.
import { drawingUrl } from '../api/client'
import { mix, type Colors } from '../design/tokens'

const cache = new Map<string, Promise<string>>()

export function loadDrawing(pid: string, sheet: string) {
  const url = drawingUrl(pid, sheet)
  if (!cache.has(url))
    cache.set(
      url,
      fetch(url).then((r) => {
        if (!r.ok) throw new Error(`Drawing ${sheet} not found`)
        return r.text()
      }),
    )
  return cache.get(url)!
}

/** CSS variables the drawing's own <style> reads. Opaque colours so shared walls don't double up. */
export function drawingVars(c: Colors): Record<string, string> {
  return {
    '--paper': c.bg,
    '--ink': mix(c.bg, c.ink, c.isDark ? 0.24 : 0.3),
    '--ink-faint': mix(c.bg, c.ink, c.isDark ? 0.1 : 0.12),
    '--room-fill': 'transparent',
    '--equip-fill': 'transparent',
  }
}

/** Removes the bits that compete with the data (title block, scale bar, frame, background). */
export function prepareDrawing(host: HTMLElement, markup: string) {
  host.innerHTML = markup
  const svg = host.querySelector('svg')
  if (!svg) return null
  svg.removeAttribute('width')
  svg.removeAttribute('height')
  svg.setAttribute('width', '1600')
  svg.setAttribute('height', '1100')
  svg.setAttribute('aria-hidden', 'true')
  svg.querySelectorAll('#titleblock, #scale, .frame, .paper, title').forEach((el) => el.remove())
  const rooms = svg.querySelector<SVGGElement>('#rooms')
  const eq = svg.querySelector<SVGGElement>('#equipment')
  let box = { x: 0, y: 0, width: 1600, height: 1100 }
  try {
    const a = rooms?.getBBox()
    const b = eq?.getBBox()
    if (a && a.width) {
      const x0 = Math.min(a.x, b?.width ? b.x : a.x)
      const y0 = Math.min(a.y, b?.height ? b.y : a.y)
      const x1 = Math.max(a.x + a.width, b?.width ? b.x + b.width : 0)
      const y1 = Math.max(a.y + a.height, b?.height ? b.y + b.height : 0)
      box = { x: x0, y: y0, width: x1 - x0, height: y1 - y0 }
    }
  } catch {
    /* not rendered yet */
  }
  return { svg, box }
}
