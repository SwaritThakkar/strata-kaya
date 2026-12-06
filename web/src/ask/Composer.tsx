// The one place to ask. Full: a Talk | Type | Photo segmented control over one big control.
// Slim (console panel): a single row with photo, text, mic and send.
import { ArrowUp, Camera, Keyboard, Microphone, Stop, X } from '@phosphor-icons/react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { cx } from '../design/primitives'
import { useRecorder } from './recorder'
import { stopSpeaking } from './speak'
import TalkButton from './TalkButton'
import type { SendInput } from './thread'

type Mode = 'talk' | 'type' | 'photo'
const MODE_KEY = 'strata.ask.mode'

function initialMode(): Mode {
  try {
    const m = localStorage.getItem(MODE_KEY)
    if (m === 'talk' || m === 'type' || m === 'photo') return m
  } catch {
    /* storage blocked */
  }
  return window.matchMedia?.('(pointer: coarse)').matches ? 'talk' : 'type'
}

export interface ComposerHandle {
  focusText: () => void
}

export default function Composer({ onSend, variant = 'full', focusSignal, before }: { onSend: (i: SendInput) => void; variant?: 'full' | 'slim'; focusSignal?: number; before?: ReactNode }) {
  const [mode, setModeState] = useState<Mode>(initialMode)
  const [text, setText] = useState('')
  const [photo, setPhoto] = useState<{ file: File; url: string } | null>(null)
  const textRef = useRef<HTMLInputElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)

  const setMode = (m: Mode) => {
    setModeState(m)
    try {
      localStorage.setItem(MODE_KEY, m)
    } catch {
      /* storage blocked */
    }
    if (m === 'type') requestAnimationFrame(() => textRef.current?.focus())
  }

  // "No, correct it" asks the composer to take the keyboard
  useEffect(() => {
    if (!focusSignal) return
    if (variant === 'full') setModeState('type')
    requestAnimationFrame(() => textRef.current?.focus())
  }, [focusSignal, variant])

  const pick = (f?: File) => {
    if (!f) return
    if (photo) URL.revokeObjectURL(photo.url)
    setPhoto({ file: f, url: URL.createObjectURL(f) })
  }

  const send = (extra?: Partial<SendInput>) => {
    const t = text.trim()
    if (!t && !photo && !extra?.audio) return
    stopSpeaking()
    onSend({ text: t, image: photo?.file ?? null, imageUrl: photo?.url ?? null, ...extra })
    setText('')
    setPhoto(null)
  }

  const fileInput = (
    <input
      ref={fileRef}
      type="file"
      accept="image/*"
      capture="environment"
      className="sr-only"
      data-testid="photo-input"
      tabIndex={-1}
      onChange={(e) => {
        pick(e.target.files?.[0])
        e.target.value = ''
      }}
    />
  )

  const textRow = (placeholder: string, size: 'lg' | 'md') => (
    <form
      className="flex min-w-0 flex-1 items-center gap-2"
      onSubmit={(e) => {
        e.preventDefault()
        send()
      }}
    >
      <label htmlFor={`ask-text-${variant}`} className="sr-only">
        Question
      </label>
      <input
        id={`ask-text-${variant}`}
        ref={textRef}
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder={placeholder}
        autoComplete="off"
        enterKeyHint="send"
        className={cx(
          'min-w-0 flex-1 rounded-control border border-line bg-surface px-4 text-ink shadow-sm placeholder:text-ink-3 focus:border-line-strong',
          size === 'lg' ? 'h-14 text-md' : 'h-11 text-base',
        )}
      />
      <button
        type="submit"
        aria-label="Send"
        disabled={!text.trim() && !photo}
        className={cx(
          'inline-flex shrink-0 items-center justify-center rounded-control bg-ink text-bg transition-[background-color,color,transform] duration-1 ease-out active:scale-[0.97] disabled:border disabled:border-line disabled:bg-surface disabled:text-ink-3',
          size === 'lg' ? 'h-14 w-14' : 'h-11 w-11',
        )}
      >
        <ArrowUp size={size === 'lg' ? 24 : 20} weight="bold" />
      </button>
    </form>
  )

  const attached = photo && (
    <div className="flex items-center gap-3">
      <img src={photo.url} alt="Attached photo" className="h-11 w-11 rounded-control border border-line object-cover" />
      <span className="min-w-0 flex-1 truncate text-sm text-ink-2">Photo attached</span>
      <button type="button" onClick={() => setPhoto(null)} aria-label="Remove photo" className="inline-flex h-11 w-11 items-center justify-center rounded-control text-ink-2 hover:bg-raised">
        <X size={18} />
      </button>
    </div>
  )

  if (variant === 'slim')
    return (
      <div className="flex flex-col gap-2">
        {before}
        {attached}
        <div className="flex items-center gap-2">
          <label className="inline-flex h-11 w-11 shrink-0 cursor-pointer items-center justify-center rounded-control border border-line bg-surface text-ink-2 hover:text-ink" title="Attach a photo">
            <Camera size={20} />
            <span className="sr-only">Attach a photo</span>
            {fileInput}
          </label>
          <SlimMic onClip={(audio, secs) => send({ audio, audioSeconds: secs })}>{textRow(photo ? 'Add a question' : 'Ask a question', 'md')}</SlimMic>
        </div>
      </div>
    )

  return (
    <div className="flex flex-col gap-3">
      {before}
      <div role="tablist" aria-label="How to ask" className="grid grid-cols-3 rounded-control bg-bg-deep p-1">
        {(
          [
            ['talk', 'Talk', Microphone],
            ['type', 'Type', Keyboard],
            ['photo', 'Photo', Camera],
          ] as const
        ).map(([m, label, Icon]) => (
          <button
            key={m}
            role="tab"
            aria-selected={mode === m}
            onClick={() => setMode(m)}
            className={cx(
              'inline-flex h-10 items-center justify-center gap-2 rounded-[6px] text-base transition-[background-color,color] duration-1 ease-out',
              mode === m ? 'bg-surface text-ink shadow-sm shadow-hl' : 'text-ink-3 hover:text-ink',
            )}
          >
            <Icon size={18} weight={mode === m ? 'fill' : 'regular'} />
            {label}
          </button>
        ))}
      </div>

      {mode === 'talk' && <TalkButton onStart={stopSpeaking} idleHint="Voice is used once, then dropped" onClip={(audio, secs) => send({ audio, audioSeconds: secs })} />}

      {mode === 'type' && textRow('Ask a question', 'lg')}

      {mode === 'photo' &&
        (photo ? (
          <div className="flex flex-col gap-2">
            {attached}
            {textRow('Add a question, or just send', 'lg')}
          </div>
        ) : (
          <label className="flex h-[76px] cursor-pointer items-center gap-4 rounded-panel bg-ink px-5 text-bg transition-[background-color] duration-1 ease-out hover:bg-ink/90 focus-within:outline focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-[var(--focus)]">
            <Camera size={28} />
            <span>
              <span className="block text-lg font-medium">Take a photo</span>
              <span className="block text-sm text-bg/70">Nameplate, slip or room</span>
            </span>
            {fileInput}
          </label>
        ))}
    </div>
  )
}

/** Mic for the slim composer: hold to talk, or tap to start and tap to send. The text row is replaced while recording. */
function SlimMic({ onClip, children }: { onClip: (b: Blob, secs: number) => void; children: ReactNode }) {
  const { state, elapsed, level, start, stop, recording } = useRecorder(onClip)
  const down = useRef(0)
  const live = recording || state === 'starting'
  return (
    <>
      {live ? (
        <div className="flex h-11 min-w-0 flex-1 items-center gap-3 rounded-control border border-line-strong bg-surface px-4 text-sm text-ink" role="status">
          <span className="h-2 w-2 rounded-full bg-conflict" aria-hidden />
          <span className="font-mono tnum">
            {Math.floor(elapsed / 60)}:{String(Math.floor(elapsed % 60)).padStart(2, '0')}
          </span>
          <span className="h-0.5 flex-1 overflow-hidden rounded-full bg-raised" aria-hidden>
            <span className="block h-full origin-left bg-ink transition-transform duration-1" style={{ transform: `scaleX(${Math.min(1, level * 1.6)})` }} />
          </span>
          <button type="button" onClick={() => stop('cancel')} className="text-ink-3 hover:text-ink">
            Cancel
          </button>
        </div>
      ) : (
        children
      )}
      <button
        type="button"
        aria-label={live ? 'Send voice question' : 'Talk. Hold, or tap to start and tap to send'}
        aria-pressed={live}
        disabled={state === 'denied' || state === 'unsupported'}
        title={state === 'denied' ? 'Microphone blocked' : undefined}
        onPointerDown={(e) => {
          if (e.button !== 0) return
          e.currentTarget.setPointerCapture(e.pointerId)
          if (live) {
            stop('send')
            down.current = 0
            return
          }
          stopSpeaking()
          down.current = performance.now()
          void start()
        }}
        onPointerUp={() => {
          if (down.current && performance.now() - down.current > 350) stop('send')
          down.current = 0
        }}
        className={cx(
          'inline-flex h-11 w-11 shrink-0 touch-none select-none items-center justify-center rounded-control transition-[background-color,color] duration-1 ease-out disabled:opacity-40',
          live ? 'bg-ink text-bg' : 'border border-line bg-surface text-ink-2 hover:text-ink',
        )}
      >
        {live ? <Stop size={18} weight="fill" /> : <Microphone size={20} />}
      </button>
    </>
  )
}
