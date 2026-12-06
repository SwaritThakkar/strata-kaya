// Hold to talk. Press and hold (pointer, touch, Space or Enter) to record; let go to send.
// A quick tap latches instead, for gloves: tap to start, tap again to send. Slide off the
// button and release to cancel; Escape cancels too.
import { Microphone, MicrophoneSlash, X } from '@phosphor-icons/react'
import { useEffect, useRef, useState } from 'react'
import { cx } from '../design/primitives'
import { MAX_SECONDS, useRecorder } from './recorder'

const TAP_MS = 350
const BARS = 22

export default function TalkButton({ onClip, onStart, disabled, idleHint = 'Or tap once to start, tap again to send' }: { onClip: (b: Blob, seconds: number) => void; onStart?: () => void; disabled?: boolean; idleHint?: string }) {
  const { state, level, elapsed, start, stop, recording } = useRecorder(onClip)
  const [latched, setLatched] = useState(false)
  const [away, setAway] = useState(false)
  const downAt = useRef(0)
  const held = useRef(false)
  const btn = useRef<HTMLButtonElement>(null)
  const [hist, setHist] = useState<number[]>(() => Array(BARS).fill(0))

  useEffect(() => {
    if (!recording) return
    setHist((h) => [...h.slice(1), level])
  }, [level, recording])

  // the recorder can stop on its own (time limit); reset local state when it does
  useEffect(() => {
    if (state !== 'recording' && state !== 'starting') {
      setLatched(false)
      setAway(false)
      held.current = false
      setHist(Array(BARS).fill(0))
    }
  }, [state])

  const press = () => {
    if (disabled) return
    if (latched || recording) {
      // second tap of a latched recording sends it
      held.current = false
      setLatched(false)
      stop('send')
      return
    }
    held.current = true
    downAt.current = performance.now()
    onStart?.()
    void start()
  }

  const release = (cancel: boolean) => {
    if (!held.current) return
    held.current = false
    if (cancel) {
      stop('cancel')
      return
    }
    if (performance.now() - downAt.current < TAP_MS || !recording) setLatched(true)
    else stop('send')
  }

  useEffect(() => {
    if (!recording && state !== 'starting') return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        held.current = false
        setLatched(false)
        stop('cancel')
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [recording, state, stop])

  const live = recording || state === 'starting'
  const label =
    state === 'denied'
      ? 'Microphone blocked'
      : state === 'unsupported'
        ? 'Voice not available here'
        : state === 'starting'
          ? 'Opening the mic'
          : recording
            ? away
              ? 'Release to cancel'
              : latched
                ? 'Tap to send'
                : 'Release to send'
            : 'Hold to talk'
  const hint =
    state === 'denied'
      ? 'Allow the microphone in the browser settings, or type below'
      : state === 'unsupported'
        ? 'Type the question or attach a photo'
        : recording
          ? latched
            ? 'Cancel above'
            : 'Slide off cancels'
          : idleHint

  const off = state === 'denied' || state === 'unsupported'
  return (
    <div className="relative">
      <button
        ref={btn}
        type="button"
        disabled={disabled || off}
        aria-label={recording ? `${label}, recording ${Math.floor(elapsed)} seconds` : 'Hold to talk. Tap once to start, tap again to send.'}
        aria-pressed={live}
        onPointerDown={(e) => {
          if (e.button !== 0) return
          e.currentTarget.setPointerCapture(e.pointerId)
          press()
        }}
        onPointerMove={(e) => {
          if (!held.current) return
          const r = e.currentTarget.getBoundingClientRect()
          const out = e.clientX < r.left - 24 || e.clientX > r.right + 24 || e.clientY < r.top - 56 || e.clientY > r.bottom + 24
          setAway(out)
        }}
        onPointerUp={() => {
          const cancel = away
          setAway(false)
          release(cancel)
        }}
        onPointerCancel={() => {
          setAway(false)
          release(true)
        }}
        onKeyDown={(e) => {
          if ((e.key === ' ' || e.key === 'Enter') && !e.repeat) {
            e.preventDefault()
            press()
          }
        }}
        onKeyUp={(e) => {
          if (e.key === ' ' || e.key === 'Enter') {
            e.preventDefault()
            release(false)
          }
        }}
        onContextMenu={(e) => e.preventDefault()}
        className={cx(
          'ask-talk relative flex h-[76px] w-full touch-none select-none items-center gap-4 overflow-hidden rounded-panel px-5 text-left',
          'transition-[background-color,color,transform] duration-1 ease-out active:scale-[0.99] disabled:cursor-not-allowed',
          off ? 'border border-line bg-raised text-ink-2' : live ? (away ? 'border border-line-strong bg-raised text-conflict' : 'bg-ink text-bg') : 'bg-ink text-bg hover:bg-ink/90',
        )}
      >
        <span className="relative flex h-11 w-11 shrink-0 items-center justify-center">
          {off ? <MicrophoneSlash size={28} /> : <Microphone size={28} weight={live ? 'fill' : 'regular'} />}
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-lg font-medium">{label}</span>
          {recording ? (
            <span className={cx('flex items-center gap-2 text-sm', away ? '' : 'text-bg/70')}>
              <span className="h-2 w-2 shrink-0 rounded-full bg-conflict" aria-hidden />
              <span className="font-mono tnum">
                {Math.floor(elapsed / 60)}:{String(Math.floor(elapsed % 60)).padStart(2, '0')}
              </span>
              <span className="truncate">{hint}</span>
            </span>
          ) : (
            <span className="block truncate text-sm opacity-70">{hint}</span>
          )}
        </span>
        {recording && (
          <span className="flex h-11 w-[88px] shrink-0 items-center justify-end gap-[3px] overflow-hidden sm:w-[160px]" aria-hidden>
            {hist.map((v, i) => (
              <span key={i} className="w-[3px] shrink-0 rounded-full bg-current" style={{ height: `${Math.max(4, Math.round(Math.min(1, v * 1.6) * 44))}px`, opacity: 0.4 + v * 0.6 }} />
            ))}
          </span>
        )}
      </button>
      {recording && latched && (
        <button
          type="button"
          onClick={() => {
            setLatched(false)
            stop('cancel')
          }}
          aria-label="Cancel recording"
          className="absolute -top-14 right-0 inline-flex h-12 items-center gap-2 rounded-control border border-line bg-surface px-4 text-base text-ink shadow-float"
        >
          <X size={18} /> Cancel
        </button>
      )}
      {recording && elapsed > MAX_SECONDS - 10 && <p className="mt-2 text-sm text-ink-2">Stops at {MAX_SECONDS} seconds</p>}
    </div>
  )
}
