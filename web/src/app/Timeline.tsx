// Slim time scrubber over the project's sim days. Drag, ←/→ to step through captures, space to play.
import { Pause, Play } from '@phosphor-icons/react'
import { useMemo, useRef, useState } from 'react'
import { Button, IconButton } from '../design/primitives'
import { useConsole } from './store'
import { dayStarts, simLabel } from './time'

export default function Timeline() {
  const project = useConsole((s) => s.project)
  const asOf = useConsole((s) => s.asOf)
  const end = useConsole((s) => s.end)
  const ticks = useConsole((s) => s.ticks)
  const playing = useConsole((s) => s.playing)
  const replay = useConsole((s) => s.replay)
  const mode = useConsole((s) => s.mode)
  const trackRef = useRef<HTMLDivElement | null>(null)
  const roRef = useRef<ResizeObserver | null>(null)
  const [w, setW] = useState(800)

  const t0 = project ? Date.parse(project.sim_start) : 0
  const t1 = end ? Date.parse(end) : t0 + 1
  const tz = project?.timezone ?? 'UTC'
  const x = (t: number) => ((t - t0) / Math.max(1, t1 - t0)) * w
  const days = useMemo(() => (project ? dayStarts(project.sim_start, end || project.sim_end, tz) : []), [project, end, tz])
  const now = asOf ? Date.parse(asOf) : t1
  const atEnd = now >= t1 - 60_000

  const fromPointer = (clientX: number) => {
    const r = trackRef.current!.getBoundingClientRect()
    const k = Math.min(1, Math.max(0, (clientX - r.left) / r.width))
    return new Date(t0 + k * (t1 - t0)).toISOString()
  }

  const setRef = (el: HTMLDivElement | null) => {
    trackRef.current = el
    roRef.current?.disconnect()
    if (!el) return
    roRef.current = new ResizeObserver(() => setW(el.clientWidth))
    roRef.current.observe(el)
  }

  if (!project) return <div className="h-16 shrink-0 border-t border-line" />

  return (
    <div className="flex h-16 shrink-0 items-center gap-4 border-t border-line px-4">
      <IconButton label={playing ? 'Pause (Space)' : 'Play through the days (Space)'} onClick={() => useConsole.getState().setPlaying(!playing)}>
        {playing ? <Pause size={16} weight="fill" /> : <Play size={16} weight="fill" />}
      </IconButton>
      <div className="w-28 shrink-0">
        <div className="font-mono text-sm tnum text-ink">{asOf ? simLabel(asOf, project.sim_start, tz) : ''}</div>
        <div className="text-xs text-ink-3">{atEnd ? 'Latest' : 'Looking back'}</div>
      </div>
      <div
        ref={setRef}
        role="slider"
        tabIndex={0}
        aria-label="Point in time"
        aria-valuemin={t0}
        aria-valuemax={t1}
        aria-valuenow={now}
        aria-valuetext={asOf ? simLabel(asOf, project.sim_start, tz) : ''}
        className="relative h-10 min-w-0 flex-1 cursor-pointer touch-none select-none"
        onPointerDown={(e) => {
          ;(e.target as HTMLElement).setPointerCapture(e.pointerId)
          useConsole.getState().setPlaying(false)
          useConsole.getState().setAsOf(fromPointer(e.clientX))
        }}
        onPointerMove={(e) => {
          if (e.buttons & 1) useConsole.getState().setAsOf(fromPointer(e.clientX))
        }}
      >
        <svg width={w} height={40} className="absolute inset-0 overflow-visible" aria-hidden>
          <line x1={0} x2={w} y1={22} y2={22} stroke="var(--line-strong)" strokeWidth={1} />
          <line x1={0} x2={x(now)} y1={22} y2={22} stroke="var(--ink-3)" strokeWidth={1.5} />
          {days.map((d) => (
            <g key={d.day} transform={`translate(${x(d.t)},0)`}>
              <line y1={18} y2={26} stroke="var(--line-strong)" />
              <text x={4} y={38} className="fill-[var(--ink-3)] font-mono text-[11px]">
                {d.day}
              </text>
            </g>
          ))}
          {ticks.map((t, i) =>
            t.kind === 'capture' ? (
              <line key={i} x1={x(t.t)} x2={x(t.t)} y1={14} y2={20} stroke="var(--ink-3)" strokeOpacity={t.t <= now ? 0.8 : 0.35} />
            ) : t.strong ? (
              <line key={i} x1={x(t.t)} x2={x(t.t)} y1={6} y2={13} stroke="var(--conflict)" strokeWidth={1.5} strokeOpacity={t.t <= now ? 1 : 0.35} />
            ) : null,
          )}
          <g transform={`translate(${x(now)},0)`} className="transition-transform duration-3 ease-out">
            <line y1={4} y2={30} stroke="var(--ink)" strokeWidth={1.5} />
            <circle cy={22} r={4} fill="var(--ink)" />
          </g>
        </svg>
      </div>
      {replay ? (
        <div className="flex shrink-0 items-center gap-3">
          <span className="font-mono text-xs tnum text-ink-2">
            {replay.running ? `Replaying ${replay.step} of ${replay.total}` : 'Replay finished'}
          </span>
          {replay.running && (
            <Button size="sm" variant="ghost" onClick={() => useConsole.getState().stopReplay()}>
              Stop following
            </Button>
          )}
        </div>
      ) : (
        <Button size="sm" variant="ghost" disabled={mode !== 'live'} title="Replays every capture through the API and follows the live stream" onClick={() => void useConsole.getState().startReplay()}>
          Replay live
        </Button>
      )}
    </div>
  )
}
