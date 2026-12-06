// Microphone capture for hold-to-talk: MediaRecorder for the clip, an AnalyserNode for the
// live level. The stream is released as soon as recording stops, so the mic light goes off.
import { useCallback, useEffect, useRef, useState } from 'react'

export type RecState = 'idle' | 'starting' | 'recording' | 'denied' | 'unsupported'

export const MAX_SECONDS = 60

function pickMime() {
  if (typeof MediaRecorder === 'undefined') return ''
  for (const t of ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus', 'audio/mp4'])
    if (MediaRecorder.isTypeSupported?.(t)) return t
  return ''
}

export function useRecorder(onClip: (clip: Blob, seconds: number) => void) {
  const [state, setState] = useState<RecState>(() =>
    typeof navigator !== 'undefined' && typeof navigator.mediaDevices?.getUserMedia === 'function' && typeof MediaRecorder !== 'undefined' ? 'idle' : 'unsupported',
  )
  const [level, setLevel] = useState(0)
  const [elapsed, setElapsed] = useState(0)
  const rec = useRef<MediaRecorder | null>(null)
  const stream = useRef<MediaStream | null>(null)
  const ctx = useRef<AudioContext | null>(null)
  const raf = useRef(0)
  const chunks = useRef<Blob[]>([])
  const started = useRef(0)
  const cancelled = useRef(false)
  const wantStop = useRef<null | 'send' | 'cancel'>(null)
  const onClipRef = useRef(onClip)
  onClipRef.current = onClip

  const release = useCallback(() => {
    cancelAnimationFrame(raf.current)
    stream.current?.getTracks().forEach((t) => t.stop())
    stream.current = null
    void ctx.current?.close().catch(() => {})
    ctx.current = null
    setLevel(0)
  }, [])

  useEffect(() => release, [release])

  const stop = useCallback(
    (how: 'send' | 'cancel' = 'send') => {
      const r = rec.current
      if (!r) {
        // still waiting for permission: remember what to do once it starts
        wantStop.current = how
        return
      }
      cancelled.current = how === 'cancel'
      if (r.state !== 'inactive') r.stop()
    },
    [],
  )

  const start = useCallback(async () => {
    if (rec.current || state === 'starting' || state === 'unsupported') return
    wantStop.current = null
    setState('starting')
    try {
      const s = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } })
      stream.current = s
      const mime = pickMime()
      const r = new MediaRecorder(s, mime ? { mimeType: mime } : undefined)
      chunks.current = []
      cancelled.current = false
      r.ondataavailable = (e) => e.data.size && chunks.current.push(e.data)
      r.onstop = () => {
        const secs = (performance.now() - started.current) / 1000
        const blob = new Blob(chunks.current, { type: r.mimeType || 'audio/webm' })
        rec.current = null
        release()
        setElapsed(0)
        setState('idle')
        if (!cancelled.current && secs >= 0.4 && blob.size > 0) onClipRef.current(blob, secs)
      }
      // live level meter
      const AC = window.AudioContext ?? (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext
      const ac = new AC()
      ctx.current = ac
      const an = ac.createAnalyser()
      an.fftSize = 512
      ac.createMediaStreamSource(s).connect(an)
      const buf = new Float32Array(an.fftSize)
      const tick = () => {
        an.getFloatTimeDomainData(buf)
        let sum = 0
        for (const v of buf) sum += v * v
        const rms = Math.sqrt(sum / buf.length)
        setLevel((l) => Math.max(rms * 4.5 > 1 ? 1 : rms * 4.5, l * 0.82))
        const t = (performance.now() - started.current) / 1000
        setElapsed(t)
        if (t >= MAX_SECONDS && r.state === 'recording') r.stop()
        raf.current = requestAnimationFrame(tick)
      }
      rec.current = r
      started.current = performance.now()
      r.start(250)
      setState('recording')
      raf.current = requestAnimationFrame(tick)
      if (wantStop.current) {
        // released before the mic opened: a tap, not a hold
        const how = wantStop.current
        wantStop.current = null
        if (how === 'cancel') stop('cancel')
      }
    } catch (e) {
      release()
      rec.current = null
      setState((e as DOMException)?.name === 'NotAllowedError' || (e as DOMException)?.name === 'SecurityError' ? 'denied' : 'idle')
    }
  }, [release, state, stop])

  return { state, level, elapsed, start, stop, recording: state === 'recording' }
}
