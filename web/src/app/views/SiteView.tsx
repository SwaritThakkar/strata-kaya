// Site: the floor plans with what the records say and what the site shows, over time.
import { AnimatePresence, motion } from 'motion/react'
import { DUR, EASE_TUPLE, prefersReducedMotion } from '../../design/tokens'
import FindingPanel from '../FindingPanel'
import Sheet from '../Sheet'
import SheetHeader from '../SheetHeader'
import { useConsole } from '../store'
import TimeScrubber from '../Timeline'

export default function SiteView() {
  const view = useConsole((s) => s.view)
  const selected = useConsole((s) => s.selectedGroup)
  const reduce = prefersReducedMotion()
  return (
    <div className="flex h-full min-w-0 flex-1">
      <div className="flex min-w-0 flex-1 flex-col">
        <SheetHeader />
        <div className="relative min-h-0 flex-1">
          {view === 'compare' ? (
            <div className="grid h-full grid-rows-2">
              <Sheet key="planned" pane="planned" linked caption="Records" />
              <div className="border-t border-line">
                <Sheet key="observed" pane="observed" linked caption="Site" />
              </div>
            </div>
          ) : (
            <Sheet key="overlay" pane="overlay" />
          )}
        </div>
        <TimeScrubber />
      </div>
      <AnimatePresence initial={false}>
        {selected && (
          <motion.aside
            key="detail"
            initial={reduce ? { opacity: 0 } : { opacity: 0, x: 12 }}
            animate={{ opacity: 1, x: 0 }}
            exit={reduce ? { opacity: 0 } : { opacity: 0, x: 12 }}
            transition={{ duration: DUR.menu, ease: EASE_TUPLE }}
            className="flex w-[420px] shrink-0 flex-col border-l border-line bg-surface 2xl:w-[460px]"
          >
            <FindingPanel />
          </motion.aside>
        )}
      </AnimatePresence>
    </div>
  )
}
