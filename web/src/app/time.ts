// Sim-time helpers. Days count from the project's sim_start in the project time zone.

const DAY = 86_400_000

export function dayIndex(iso: string, simStart: string, tz: string) {
  return Math.floor((localMidnight(iso, tz) - localMidnight(simStart, tz)) / DAY) + 1
}

function localMidnight(iso: string, tz: string) {
  const parts = new Intl.DateTimeFormat('en-CA', { timeZone: tz, year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date(iso))
  return Date.parse(`${parts}T00:00:00Z`)
}

export function clock(iso: string, tz: string) {
  return new Intl.DateTimeFormat('en-GB', { timeZone: tz, hour: '2-digit', minute: '2-digit', hour12: false }).format(new Date(iso))
}

/** "Day 4, 10:15" */
export function simLabel(iso: string, simStart: string, tz: string) {
  return `Day ${dayIndex(iso, simStart, tz)}, ${clock(iso, tz)}`
}

/** Start of each sim day (local 00:00 → we use 07:00 site start for nicer ticks). */
export function dayStarts(simStart: string, simEnd: string, tz: string) {
  const n = dayIndex(simEnd, simStart, tz)
  const start = Date.parse(simStart)
  return Array.from({ length: n }, (_, i) => ({ day: i + 1, t: start + i * DAY }))
}

export const iso = (t: number) => new Date(t).toISOString()
