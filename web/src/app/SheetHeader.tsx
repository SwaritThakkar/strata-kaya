import * as Popover from '@radix-ui/react-popover'
import { Check, StackSimple } from '@phosphor-icons/react'
import { cx, Segmented } from '../design/primitives'
import { useConsole, type Layers, type ViewMode } from './store'

export const levelShort = (id: string, name: string) => {
  const m = /^L(\d+)$/.exec(id)
  if (m) return `Level ${m[1]}`
  if (id === 'SITE') return 'Site'
  if (id === 'WH') return 'Warehouse'
  return name.split(' - ')[0]
}

export default function SheetHeader() {
  const project = useConsole((s) => s.project)
  const level = useConsole((s) => s.level)
  const counts = useConsole((s) => s.model.levelAttention)

  return (
    <div className="flex h-12 shrink-0 items-center gap-3 overflow-x-auto border-b border-line px-4">
      <div role="tablist" aria-label="Level" className="flex items-center gap-1">
        {project?.levels.map((l) => {
          const on = l.id === level
          const n = counts[l.id] ?? 0
          return (
            <button
              key={l.id}
              role="tab"
              aria-selected={on}
              title={l.name}
              onClick={() => useConsole.getState().setLevel(l.id)}
              className={cx(
                'flex h-8 items-center gap-2 whitespace-nowrap rounded-control px-3 text-sm transition-colors duration-1 ease-out',
                on ? 'bg-raised text-ink shadow-hl' : 'text-ink-2 hover:bg-raised/60 hover:text-ink',
              )}
            >
              {levelShort(l.id, l.name)}
              {n > 0 && (
                <span className="font-mono text-xs tnum text-conflict" aria-label={`${n} to act on`}>
                  {n}
                </span>
              )}
            </button>
          )
        })}
      </div>
      <div className="ml-auto flex items-center gap-2">
        <ViewSwitch />
        <LayersMenu />
      </div>
    </div>
  )
}

export function ViewSwitch() {
  const view = useConsole((s) => s.view)
  return (
    <Segmented<ViewMode>
      label="View"
      value={view}
      onChange={(v) => useConsole.getState().setView(v)}
      options={[
        { value: 'overlay', label: 'One sheet', title: 'Records and site on one sheet' },
        { value: 'compare', label: 'Records and site', title: 'Records above, site below, moving together (C)' },
      ]}
    />
  )
}

export function LayersMenu() {
  const layers = useConsole((s) => s.layers)
  const any = layers.planned || layers.observed || layers.decision
  const rows: { k: keyof Layers; label: string; hint: string; glyph: React.ReactNode }[] = [
    { k: 'planned', label: 'Planned', hint: 'Where the records put each item', glyph: <Glyph kind="planned" /> },
    { k: 'observed', label: 'Observed', hint: 'Where the site shows it', glyph: <Glyph kind="observed" /> },
    { k: 'decision', label: 'Decisions', hint: 'What was said on site', glyph: <Glyph kind="decision" /> },
  ]
  return (
    <Popover.Root>
      <Popover.Trigger asChild>
        <button
          className={cx(
            'flex h-8 items-center gap-2 rounded-control border border-line px-3 text-sm transition-colors duration-1 ease-out hover:border-line-strong',
            any ? 'bg-raised text-ink' : 'bg-surface text-ink-2',
          )}
        >
          <StackSimple size={16} aria-hidden />
          Layers
        </button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          align="end"
          sideOffset={6}
          className="z-50 w-72 rounded-card border border-line bg-surface p-1 shadow-float data-[state=open]:animate-[fadeRise_200ms_cubic-bezier(0.22,1,0.36,1)]"
        >
          <p className="px-3 pb-1 pt-2 text-sm text-ink-3">Items with open findings always show</p>
          {rows.map((r) => (
            <button
              key={r.k}
              role="menuitemcheckbox"
              aria-checked={layers[r.k]}
              onClick={() => useConsole.getState().toggleLayer(r.k)}
              className="flex w-full items-center gap-3 rounded-control px-3 py-2 text-left transition-colors duration-1 ease-out hover:bg-raised"
            >
              <span className="flex w-4 justify-center">{r.glyph}</span>
              <span className="flex-1">
                <span className="block text-base text-ink">{r.label}</span>
                <span className="block text-sm text-ink-3">{r.hint}</span>
              </span>
              <Check size={16} className={layers[r.k] ? 'text-ink' : 'opacity-0'} aria-hidden />
            </button>
          ))}
          <div className="mx-3 my-1 border-t border-line" />
          <div className="flex items-center gap-3 px-3 py-2 text-sm text-ink-2">
            <svg width="16" height="8" aria-hidden>
              <line x1="1" y1="4" x2="15" y2="4" stroke="var(--conflict)" strokeWidth="1.25" strokeDasharray="3 2.5" />
            </svg>
            Moved from where the records put it
          </div>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  )
}

export function Glyph({ kind, className }: { kind: 'planned' | 'observed' | 'decision' | 'conflict'; className?: string }) {
  return (
    <svg width="12" height="12" viewBox="0 0 12 12" className={className} aria-hidden>
      {kind === 'planned' && <circle cx="6" cy="6" r="4.5" fill="none" stroke="var(--planned)" strokeWidth="1.5" />}
      {kind === 'observed' && <circle cx="6" cy="6" r="4" fill="var(--observed)" />}
      {kind === 'conflict' && <circle cx="6" cy="6" r="4" fill="var(--conflict)" />}
      {kind === 'decision' && <circle cx="6" cy="6" r="3.5" fill="var(--decision)" />}
    </svg>
  )
}
