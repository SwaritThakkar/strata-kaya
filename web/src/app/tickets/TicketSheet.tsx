// One ticket: what is wrong, by when, the steps it blocks, and the one thing this role can do now.
// Owners, the proof spec, drafts, events and evidence sit behind Details.
import { useMemo } from 'react'
import ProofCamera from '../../ask/ProofCamera'
import { Button, cx, Details } from '../../design/primitives'
import type { Evidence, Ticket } from '../../types'
import EvidenceView from '../Evidence'
import { useConsole } from '../store'
import CourtCard from './CourtCard'
import StepRibbon, { useChain } from './StepRibbon'
import { isPick, isWrongRoom, needByLine, pickedSide, pickLine, primaryFor, proofVerdict, STATE_WORD, useWork, who } from './work'

const HOLD_ROLES = ['mechanical_foreman', 'electrical_foreman']

export default function TicketSheet({ ticket: t, preview }: { ticket: Ticket; preview?: React.ReactNode }) {
  const role = useWork((s) => s.role)
  const tz = useWork((s) => s.tz)
  const pid = useWork((s) => s.pid)
  const busy = useWork((s) => s.busy === t.id)
  const error = useWork((s) => s.error)
  const snapEvidence = useConsole((s) => s.evidence)
  const chain = useChain(pid, t.subject?.tag, `${t.id}:${t.state}:${t.updated_at}`)
  const open = !['verified', 'closed', 'superseded'].includes(t.state)
  const pm = role === 'project_manager'
  const primary = primaryFor(t, role)
  const verdict = t.state === 'proof_submitted' ? proofVerdict(t) : null
  const pick = isPick(t)
  const sentence = (pick && pickLine(t, tz)) || (open && needByLine(t, tz)) || STATE_WORD[t.state]
  const wr = isWrongRoom(t)
  const evidence = useMemo(
    () => [...t.evidence_ids, ...t.proof_evidence_ids].map((id) => snapEvidence[id]).filter(Boolean) as Evidence[],
    [t, snapEvidence],
  )
  const act = useWork.getState()

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="px-5 pb-3 pt-4">
        {(t.state === 'verified' || (t.severity === 'critical' && open)) && (
          <div className={cx('text-sm', t.state === 'verified' ? 'text-positive' : 'text-conflict')}>{t.state === 'verified' ? (pickedSide(t) ? 'Decided' : 'Verified') : 'Critical'}</div>
        )}
        <h2 className="mt-0.5 text-lg font-medium">{t.title}</h2>
        <p className="mt-1 text-md text-ink-2">{verdict?.text ?? sentence}</p>
        {wr && open && t.room_id && (
          <p className="mt-1 text-md text-ink-2">
            Do not connect {t.proof.tag} in {t.room_id}. Told in-app: {HOLD_ROLES.map(who).join(', ')}.
          </p>
        )}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-5 pb-8">
        {pick && (
          <div className="mb-5">
            <CourtCard t={t} />
          </div>
        )}
        {open && !pick && (
          <div className="mb-5 flex flex-wrap items-center gap-2">
            {wr && t.state === 'draft' ? (
              <>
                <Button variant="primary" disabled={!pm || busy} onClick={() => void act.approveMove(t)}>
                  Approve the move
                </Button>
                <Button disabled={!pm || busy} onClick={() => void act.act(t, 'choose_option', { option_id: 'accept_as_built' })}>
                  Accept as built
                </Button>
                {!pm && <span className="text-sm text-ink-3">The project manager decides</span>}
              </>
            ) : primary?.kind === 'proof' ? (
              <ProofCamera ticket={t} size="sm" />
            ) : primary?.kind === 'verify' ? (
              <>
                <Button variant="primary" disabled={busy} onClick={() => void act.act(t, 'verify')}>
                  Verify
                </Button>
                <Button disabled={busy} onClick={() => void act.act(t, 'reject_proof', { note: 'The photo does not prove it.' })}>
                  Reject proof
                </Button>
              </>
            ) : primary ? (
              <Button variant="primary" disabled={busy} onClick={() => void act.act(t, primary.kind === 'assign' ? 'assign' : 'ack')}>
                {primary.label}
              </Button>
            ) : null}
          </div>
        )}
        {error && !busy && !pick && <p className="-mt-3 mb-4 text-md text-conflict">{error}</p>}

        {chain && chain.steps.length > 0 && (
          <div className="mb-5">
            <StepRibbon chain={chain} />
          </div>
        )}

        {preview && <div className="h-64 overflow-hidden rounded-card border border-line">{preview}</div>}

        <Details className="mt-6">
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
            <dt className="text-ink-3">Doer</dt>
            <dd className="text-ink">{who(t.doer.role)}</dd>
            <dt className="text-ink-3">Accountable</dt>
            <dd className="text-ink">{who(t.accountable)}</dd>
            <dt className="text-ink-3">Accepts the proof</dt>
            <dd className="text-ink">{who(t.verifier_role)}</dd>
            {t.waiting_roles.length > 0 && (
              <>
                <dt className="text-ink-3">Waiting</dt>
                <dd className="text-ink">{t.waiting_roles.map(who).join(', ')}</dd>
              </>
            )}
            <dt className="text-ink-3">State</dt>
            <dd className="text-ink">{STATE_WORD[t.state]}</dd>
            <dt className="text-ink-3">Proof</dt>
            <dd className="text-ink">{t.proof.text}</dd>
            <dt className="text-ink-3">Id</dt>
            <dd className="font-mono text-xs text-ink-2">{t.id}</dd>
          </dl>
          {t.body && <p className="mt-3 text-sm text-ink-2">{t.body}</p>}
          {t.close_reason && <p className="mt-3 text-sm text-ink-2">{t.close_reason}</p>}
          {t.options.length > 0 && !pick && (
            <section className="mt-5">
              <h3 className="text-sm font-medium text-ink">Options</h3>
              <ul className="mt-2 flex flex-col gap-2 text-sm">
                {t.options.map((o) => (
                  <li key={o.id}>
                    <span className="text-ink">{o.label}</span>
                    {t.chosen_option === o.id && <span className="text-positive"> (chosen)</span>}
                    <span className="block text-ink-2">{o.effect}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {t.drafts.length > 0 && (
            <section className="mt-5">
              <h3 className="text-sm font-medium text-ink">Drafts, waiting for approval</h3>
              <ul className="mt-2 flex flex-col gap-2 text-sm">
                {t.drafts.map((d) => (
                  <li key={d.id}>
                    <span className="text-ink">{d.title}</span>
                    <span className="block text-ink-2">{d.body}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {t.events.length > 0 && (
            <section className="mt-5">
              <h3 className="text-sm font-medium text-ink">History</h3>
              <ul className="mt-2 flex flex-col gap-1 text-sm text-ink-2">
                {t.events.map((e, i) => (
                  <li key={i}>
                    <span className="font-mono text-xs tnum text-ink-3">{new Date(e.at).toLocaleString('en-GB', { timeZone: tz, day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}</span>{' '}
                    {e.status.replace(/_/g, ' ')}
                    {e.by_role ? ` by the ${who(e.by_role)}` : ''}
                    {e.note ? `: ${e.note}` : ''}
                  </li>
                ))}
              </ul>
            </section>
          )}
          {t.children.length > 0 && <p className="mt-5 text-sm text-ink-2">{t.children.length} linked ticket(s) share this root cause.</p>}
          {evidence.length > 0 && (
            <section className="mt-5">
              <h3 className="text-sm font-medium text-ink">Evidence</h3>
              <div className="mt-2">
                <EvidenceView key={evidence[0].source} pid={pid} evidence={evidence.filter((e) => e.source === evidence[0].source)} excerpts={false} />
              </div>
            </section>
          )}
        </Details>
      </div>
    </div>
  )
}
