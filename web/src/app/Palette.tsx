// ⌘K: jump to a finding, an item by tag, or a room.
import * as Dialog from '@radix-ui/react-dialog'
import { MagnifyingGlass } from '@phosphor-icons/react'
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { cx, Keycap } from '../design/primitives'
import { CODE_LABEL } from './model'
import { useConsole } from './store'

type Result = { id: string; kind: 'Finding' | 'Item' | 'Room'; title: string; meta: string; conflict: boolean; run: () => void }

export default function Palette() {
  const open = useConsole((s) => s.paletteOpen)
  const model = useConsole((s) => s.model)
  const navigate = useNavigate()
  const [q, setQ] = useState('')
  const [idx, setIdx] = useState(0)

  const results = useMemo<Result[]>(() => {
    const s = useConsole.getState()
    const needle = q.trim().toLowerCase()
    const match = (...xs: (string | null | undefined)[]) => !needle || xs.some((x) => x?.toLowerCase().includes(needle))
    const out: Result[] = []
    for (const g of [...model.byBucket.attention, ...model.byBucket.review, ...model.byBucket.verified])
      if (match(g.lead.title, g.lead.subject?.tag, g.roomId, CODE_LABEL[g.lead.code]))
        out.push({ id: `f:${g.key}`, kind: 'Finding', title: g.lead.title, meta: CODE_LABEL[g.lead.code], conflict: g.bucket === 'attention', run: () => {
          s.selectGroup(g.key)
          navigate('/app')
        } })
    for (const it of model.items.values())
      if (match(it.tag, it.planned.roomId))
        out.push({ id: `i:${it.id}`, kind: 'Item', title: it.tag, meta: it.displaced ? `${it.planned.roomId}, seen in ${it.observed!.roomId}` : it.planned.roomId, conflict: it.state === 'conflict', run: () => {
          s.selectItem(it.id)
          navigate('/app/site')
        } })
    for (const r of model.rooms.values())
      if (match(r.roomId, r.name))
        out.push({
          id: `r:${r.roomId}`,
          kind: 'Room',
          title: r.name,
          meta: r.roomId,
          conflict: r.attention > 0,
          run: () => {
            s.selectGroup(null)
            s.setLevel(r.levelId)
            navigate('/app/site')
          },
        })
    return needle ? out.slice(0, 40) : out.filter((r) => r.kind === 'Finding').slice(0, 12)
  }, [q, model, navigate])

  const close = () => {
    useConsole.getState().setPalette(false)
    setQ('')
    setIdx(0)
  }
  const go = (r?: Result) => {
    if (!r) return
    close()
    r.run()
  }

  return (
    <Dialog.Root open={open} onOpenChange={(o) => (o ? useConsole.getState().setPalette(true) : close())}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-black/30 data-[state=open]:animate-[fadeRise_160ms_cubic-bezier(0.22,1,0.36,1)]" />
        <Dialog.Content
          aria-describedby={undefined}
          className="fixed left-1/2 top-[14vh] z-50 w-[640px] max-w-[calc(100vw-32px)] -translate-x-1/2 overflow-hidden rounded-panel border border-line bg-surface shadow-float"
        >
          <Dialog.Title className="sr-only">Search findings, items and rooms</Dialog.Title>
          <div className="flex h-12 items-center gap-3 border-b border-line px-4">
            <MagnifyingGlass size={16} className="text-ink-3" aria-hidden />
            <input
              autoFocus
              value={q}
              onChange={(e) => {
                setQ(e.target.value)
                setIdx(0)
              }}
              onKeyDown={(e) => {
                if (e.key === 'ArrowDown') {
                  e.preventDefault()
                  setIdx((i) => Math.min(results.length - 1, i + 1))
                } else if (e.key === 'ArrowUp') {
                  e.preventDefault()
                  setIdx((i) => Math.max(0, i - 1))
                } else if (e.key === 'Enter') go(results[idx])
              }}
              placeholder="Tag, room or finding"
              aria-label="Search"
              className="h-full flex-1 bg-transparent text-md text-ink outline-none placeholder:text-ink-3 focus-visible:outline-none"
            />
            <Keycap>esc</Keycap>
          </div>
          <ul role="listbox" className="max-h-[420px] overflow-y-auto p-1">
            {results.length === 0 && <li className="px-3 py-6 text-center text-sm text-ink-3">Nothing on this project matches</li>}
            {results.map((r, i) => (
              <li key={r.id} role="option" aria-selected={i === idx}>
                <button
                  onMouseMove={() => setIdx(i)}
                  onClick={() => go(r)}
                  className={cx('flex w-full items-center gap-3 rounded-control px-3 py-2 text-left', i === idx ? 'bg-raised' : '')}
                >
                  <span className={cx('min-w-0 flex-1 truncate', r.kind === 'Item' ? 'font-mono text-sm' : 'text-base', r.conflict ? 'text-ink' : 'text-ink-2')}>{r.title}</span>
                  <span className="shrink-0 truncate text-xs text-ink-3">{r.meta}</span>
                  <span className="w-12 shrink-0 text-right text-xs text-ink-3">{r.kind}</span>
                </button>
              </li>
            ))}
          </ul>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
