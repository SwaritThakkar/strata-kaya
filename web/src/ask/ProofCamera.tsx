// "Done with photo": the camera (or file picker), a full-screen preview with where to frame the proof,
// then the pre-check line from the server. A pre-check never verifies; a person does.
import { Camera, X } from '@phosphor-icons/react'
import { useEffect, useRef, useState } from 'react'
import { cx } from '../design/primitives'
import { proofVerdict, useWork, who } from '../app/tickets/work'
import type { Ticket } from '../types'

export default function ProofCamera({ ticket, label = 'Done with photo', size = 'touch', variant = 'primary' }: { ticket: Ticket; label?: string; size?: 'sm' | 'touch'; variant?: 'primary' | 'secondary' }) {
  const input = useRef<HTMLInputElement>(null)
  const [shot, setShot] = useState<{ file: File; url: string } | null>(null)
  const [verdict, setVerdict] = useState<{ ok: boolean; text: string } | null>(null)
  const busy = useWork((s) => s.busy === ticket.id)
  const error = useWork((s) => s.error)

  useEffect(
    () => () => {
      if (shot) URL.revokeObjectURL(shot.url)
    },
    [shot],
  )

  const send = async () => {
    if (!shot) return
    const t = await useWork.getState().proof(ticket, shot.file)
    setShot(null)
    setVerdict(t ? proofVerdict(t) ?? { ok: true, text: `Proof received. Waiting for the ${who(ticket.verifier_role)} to accept.` } : null)
  }

  const needs = ticket.proof.kind === 'photo_serial_room' ? 'nameplate + serial here · room sign here' : 'room sign here'
  return (
    <>
      <label
        className={cx(
          'inline-flex cursor-pointer select-none items-center justify-center gap-2 whitespace-nowrap rounded-control font-medium transition-[background-color,border-color] duration-1 ease-out focus-within:outline focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-[var(--focus)]',
          size === 'touch' ? 'h-11 px-4 text-md' : 'h-9 px-4 text-base',
          variant === 'primary' ? 'bg-ink text-bg hover:bg-ink/90' : 'border border-line bg-raised text-ink shadow-hl hover:border-line-strong',
          busy && 'pointer-events-none opacity-40',
        )}
      >
        <Camera size={size === 'touch' ? 20 : 16} aria-hidden />
        {busy ? 'Checking the photo…' : label}
        <input
          ref={input}
          type="file"
          accept="image/*"
          capture="environment"
          className="sr-only"
          data-testid="proof-input"
          onChange={(e) => {
            const f = e.target.files?.[0]
            e.target.value = ''
            if (f) {
              setVerdict(null)
              setShot({ file: f, url: URL.createObjectURL(f) })
            }
          }}
        />
      </label>
      {verdict && (
        <p role="status" className={cx('mt-2 text-md', verdict.ok ? 'text-ink' : 'text-conflict')}>
          {verdict.text}
        </p>
      )}
      {!verdict && error && !busy && <p className="mt-2 text-md text-conflict">{error}</p>}
      {shot && (
        <div role="dialog" aria-modal="true" aria-label="Proof photo" className="fixed inset-0 z-50 flex flex-col bg-bg-deep">
          <div className="relative min-h-0 flex-1">
            <img src={shot.url} alt="Proof photo preview" className="h-full w-full object-contain" />
            <p className="pointer-events-none absolute inset-x-4 top-[max(16px,env(safe-area-inset-top))] rounded-control bg-bg/80 px-3 py-2 text-center text-md text-ink">{needs}</p>
          </div>
          <div className="flex gap-3 border-t border-line bg-bg p-4 pb-[max(16px,env(safe-area-inset-bottom))]">
            <button type="button" onClick={() => setShot(null)} className="inline-flex h-11 items-center gap-2 rounded-control border border-line bg-raised px-4 text-md text-ink shadow-hl">
              <X size={18} aria-hidden />
              Retake
            </button>
            <button type="button" onClick={() => void send()} disabled={busy} className="inline-flex h-11 flex-1 items-center justify-center rounded-control bg-ink px-4 text-md font-medium text-bg disabled:opacity-40">
              Use this photo as proof
            </button>
          </div>
        </div>
      )}
    </>
  )
}
