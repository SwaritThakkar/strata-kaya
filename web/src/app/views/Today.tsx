// Today: what needs attention now. The ranked list on the left, the top item open on the right
// with the plan framed on it. Hovering a row shows that item on the plan.
import { useEffect } from 'react'
import AttentionList from '../AttentionList'
import FindingPanel from '../FindingPanel'
import Sheet from '../Sheet'
import { selectedGroupOf, useConsole } from '../store'

export default function Today() {
  const status = useConsole((s) => s.status)
  const group = useConsole(selectedGroupOf)
  const attention = useConsole((s) => s.model.byBucket.attention)
  const hover = useConsole((s) => s.hoverItem)
  const selectedItem = useConsole((s) => s.selectedItem)
  const items = useConsole((s) => s.model.items)

  // open on the most urgent item, so the screen always has one thing to act on
  useEffect(() => {
    if (status === 'ready' && !useConsole.getState().selectedGroup && attention[0]) useConsole.getState().selectGroup(attention[0].key)
  }, [status, attention])

  const follow = (hover && items.has(hover) ? hover : selectedItem) ?? null
  const level = (follow && items.get(follow)?.planned.levelId) || group?.levelId || undefined

  return (
    <div className="flex h-full min-w-0 flex-1">
      <AttentionList />
      <section className="min-w-0 flex-1 overflow-hidden">
        {group ? (
          <div className="mx-auto h-full max-w-[880px]">
            <FindingPanel closable={false} preview={level ? <Sheet key="preview" pane="overlay" compact follow={follow} level={level} /> : undefined} />
          </div>
        ) : (
          status === 'ready' && (
            <div className="flex h-full items-center justify-center p-8 text-center">
              <div className="max-w-sm">
                <h2 className="text-lg font-medium">Nothing needs attention right now</h2>
                <p className="mt-2 text-ink-2">Pick a finding on the left, or move the time back to see what was open then.</p>
              </div>
            </div>
          )
        )}
      </section>
    </div>
  )
}
