// The console (/app) for project managers. Five places, one rail:
// Today (what needs attention), Site (floor plans), Graph (the knowledge graph), Timeline, Records, Steps (the
// instruction book), Checklist, Crew, Site Fly.
// Ask is always one keystroke away in a side drawer.
import { BracketsCurly, ChatCircleText, ClockCounterClockwise, Graph, ListChecks, MagnifyingGlass, MapTrifold, Moon, Sun, Table, CheckSquare, UsersThree } from '@phosphor-icons/react'
import { AnimatePresence, motion } from 'motion/react'
import { lazy, Suspense, useEffect } from 'react'
import { NavLink, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { AirplaneInFlight, Stack } from '@phosphor-icons/react'
import { API_URL } from '../api/client'
import { cx, IconButton, Keycap } from '../design/primitives'
import { setTheme, useResolvedTheme } from '../design/theme'
import { DUR, EASE_TUPLE, prefersReducedMotion } from '../design/tokens'
import TopNav from '../design/TopNav'
import './console.css'
import EnvelopeView from './EnvelopeView'
import Palette from './Palette'
import { selectedGroupOf, useConsole } from './store'
import RoleSwitch from './tickets/RoleSwitch'
import { useWork } from './tickets/work'
import { simLabel } from './time'
import RecordsView from './views/RecordsView'
import ChecklistView from './checklist/ChecklistView'
import CrewView from './checklist/CrewView'
import SiteView from './views/SiteView'
import TimelineView from './views/TimelineView'
import Today from './views/Today'
import FlyView from './views/FlyView'
import StepsView from './steps/StepsView'

const GraphView = lazy(() => import('./graph/GraphView'))
const AskPanel = lazy(() => import('../ask/AskPanel'))

const PLACES = [
  { to: '/app', end: true, label: 'Today', icon: ListChecks, key: '1' },
  { to: '/app/site', label: 'Site', icon: MapTrifold, key: '2' },
  { to: '/app/graph', label: 'Graph', icon: Graph, key: '3' },
  { to: '/app/timeline', label: 'Timeline', icon: ClockCounterClockwise, key: '4' },
  { to: '/app/records', label: 'Records', icon: Table, key: '5' },
  { to: '/app/steps', label: 'Steps', icon: Stack, key: '6' },
  { to: '/app/checklist', label: 'Checklist', icon: CheckSquare, key: '7' },
  { to: '/app/crew', label: 'Crew', icon: UsersThree, key: '9' },
  { to: '/app/fly', label: 'Site Fly', icon: AirplaneInFlight, key: '8' },
]

export default function Console() {
  const status = useConsole((s) => s.status)
  const error = useConsole((s) => s.error)
  const panel = useConsole((s) => s.panel)
  const askOpen = useConsole((s) => s.askOpen)
  const navigate = useNavigate()
  const location = useLocation()
  const reduce = prefersReducedMotion()

  useEffect(() => {
    document.title = 'Strata console'
    if (useConsole.getState().status === 'booting') void useConsole.getState().init()
  }, [])

  // tickets for the chosen role, live from the same API (none in the offline copy)
  const project = useConsole((s) => s.project)
  const mode = useConsole((s) => s.mode)
  useEffect(() => {
    if (status === 'ready' && mode === 'live' && project) useWork.getState().start(project.id, project.timezone)
  }, [status, mode, project])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const s = useConsole.getState()
      const tgt = e.target as HTMLElement | null
      const typing = !!tgt && (tgt.tagName === 'INPUT' || tgt.tagName === 'TEXTAREA' || tgt.isContentEditable)
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        s.setPalette(!s.paletteOpen)
        return
      }
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'j') {
        e.preventDefault()
        s.setAsk(!s.askOpen)
        return
      }
      if (typing || s.paletteOpen || e.metaKey || e.ctrlKey || e.altKey) return
      if (e.key === '/') {
        e.preventDefault()
        s.setAsk(true)
      } else if (e.key === 'ArrowRight') {
        e.preventDefault()
        s.setPlaying(false)
        s.step(1)
      } else if (e.key === 'ArrowLeft') {
        e.preventDefault()
        s.setPlaying(false)
        s.step(-1)
      } else if (e.key === ' ' && tgt?.tagName !== 'BUTTON') {
        e.preventDefault()
        s.setPlaying(!s.playing)
      } else if (e.key.toLowerCase() === 'j') {
        s.setPanel(s.panel === 'json' ? null : 'json')
      } else if (e.key === 'Escape') {
        if (s.askOpen) s.setAsk(false)
        else if (s.panel === 'json') s.setPanel(null)
        else if (s.graphFocus) s.setGraphFocus(null)
        else s.selectGroup(null)
      } else if (/^[1-9]$/.test(e.key) && PLACES.some((p) => p.key === e.key)) {
        navigate(PLACES.find((p) => p.key === e.key)!.to)
      } else if (e.key.toLowerCase() === 'c' && location.pathname.startsWith('/app/site')) {
        s.setView(s.view === 'compare' ? 'overlay' : 'compare')
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [navigate, location.pathname])

  return (
    <div className="flex h-full flex-col bg-bg text-ink">
      <TopNav>
        <ConsoleActions />
      </TopNav>
      <div className="flex min-h-0 flex-1">
        <Rail />
        <main className="flex min-w-0 flex-1">
          {status === 'ready' || status === 'booting' ? (
            <Routes>
              <Route index element={<Today />} />
              <Route path="site" element={<SiteView />} />
              <Route
                path="graph"
                element={
                  <Suspense fallback={<div className="flex-1" />}>
                    <GraphView />
                  </Suspense>
                }
              />
              <Route path="timeline" element={<TimelineView />} />
              <Route path="records" element={<RecordsView />} />
              <Route path="checklist" element={<ChecklistView />} />
              <Route path="crew" element={<CrewView />} />
              <Route path="fly" element={<FlyView />} />
              <Route path="steps" element={<StepsView />} />
            </Routes>
          ) : status === 'waking' ? (
            <Waking />
          ) : (
            <Calm title="The site data did not load" body={`${error ?? ''} Start the API with uv run strata serve from the repo root, then reload.`} />
          )}
        </main>
        <AnimatePresence initial={false}>
          {(panel === 'json' || askOpen) && (
            <motion.aside
              key={askOpen ? 'ask' : 'json'}
              initial={reduce ? { opacity: 0 } : { opacity: 0, x: 12 }}
              animate={{ opacity: 1, x: 0 }}
              exit={reduce ? { opacity: 0 } : { opacity: 0, x: 12 }}
              transition={{ duration: DUR.menu, ease: EASE_TUPLE }}
              className="flex w-[420px] shrink-0 flex-col border-l border-line bg-surface 2xl:w-[460px]"
            >
              {askOpen ? <AskDrawer /> : <EnvelopeView />}
            </motion.aside>
          )}
        </AnimatePresence>
      </div>
      <Palette />
    </div>
  )
}

function ConsoleActions() {
  const panel = useConsole((s) => s.panel)
  const askOpen = useConsole((s) => s.askOpen)
  const theme = useResolvedTheme()
  return (
    <>
      <RoleSwitch />
      <button
        onClick={() => useConsole.getState().setPalette(true)}
        className="hidden h-8 w-48 items-center gap-2 rounded-control border border-line bg-surface px-2 text-sm text-ink-3 transition-colors duration-1 ease-out hover:border-line-strong hover:text-ink-2 md:flex"
      >
        <MagnifyingGlass size={16} aria-hidden />
        <span>Search</span>
        <Keycap className="ml-auto">⌘K</Keycap>
      </button>
      <button
        onClick={() => useConsole.getState().setAsk(!askOpen)}
        aria-pressed={askOpen}
        title="Ask about the site (/ or ⌘J)"
        className={cx(
          'hidden h-8 items-center gap-2 rounded-control px-3 text-sm font-medium transition-colors duration-1 ease-out md:flex',
          askOpen ? 'bg-raised text-ink shadow-hl' : 'bg-ink text-bg hover:bg-ink/90',
        )}
      >
        <ChatCircleText size={16} aria-hidden />
        Ask
        <Keycap className={askOpen ? '' : 'border-transparent bg-bg/15 text-bg'}>/</Keycap>
      </button>
      <IconButton
        className="hidden md:inline-flex"
        label="What Amber sees (J)"
        active={panel === 'json'}
        onClick={() => {
          const s = useConsole.getState()
          s.setAsk(false)
          s.setPanel(s.panel === 'json' ? null : 'json')
        }}
      >
        <BracketsCurly size={16} />
      </IconButton>
      <IconButton label={theme === 'dark' ? 'Light appearance' : 'Dark appearance'} onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>
        {theme === 'dark' ? <Sun size={16} /> : <Moon size={16} />}
      </IconButton>
    </>
  )
}

function Rail() {
  const attention = useConsole((s) => s.model.byBucket.attention.length)
  const status = useConsole((s) => s.status)
  const mode = useConsole((s) => s.mode)
  const asOf = useConsole((s) => s.asOf)
  const end = useConsole((s) => s.end)
  const project = useConsole((s) => s.project)
  const latest = asOf && end && Date.parse(asOf) >= Date.parse(end) - 60_000
  return (
    <nav aria-label="Console" className="hidden w-[200px] shrink-0 flex-col border-r border-line bg-bg-deep md:flex">
      <ul className="flex flex-col gap-0.5 p-2">
        {PLACES.map((p) => (
          <li key={p.to}>
            <NavLink
              to={p.to}
              end={p.end}
              title={`${p.label} (${p.key})`}
              className={({ isActive }) =>
                cx(
                  'flex h-9 items-center gap-3 rounded-control px-3 text-base transition-colors duration-1 ease-out',
                  isActive ? 'bg-raised text-ink shadow-hl' : 'text-ink-2 hover:bg-raised/60 hover:text-ink',
                )
              }
            >
              <p.icon size={18} aria-hidden />
              <span className="flex-1">{p.label}</span>
              {p.label === 'Today' && status === 'ready' && attention > 0 && <span className="font-mono text-xs tnum text-conflict">{attention}</span>}
            </NavLink>
          </li>
        ))}
      </ul>
      <div className="mt-auto flex flex-col gap-1 border-t border-line px-4 py-3 text-xs text-ink-3">
        {project && asOf && (
          <button onClick={() => useConsole.getState().setAsOf(end)} disabled={!!latest} className="text-left" title={latest ? undefined : 'Back to the latest'}>
            <span className="block text-ink-2">{latest ? 'Now' : 'Viewing'}</span>
            <span className="font-mono tnum">{simLabel(asOf, project.sim_start, project.timezone ?? 'UTC')}</span>
          </button>
        )}
        {mode === 'offline' && <span>Offline copy</span>}
      </div>
    </nav>
  )
}

function AskDrawer() {
  const group = useConsole(selectedGroupOf)
  const item = useConsole((s) => (s.selectedItem ? s.model.items.get(s.selectedItem) : undefined))
  const graphFocus = useConsole((s) => s.graphFocus)
  const navigate = useNavigate()
  const location = useLocation()
  const focusTag = graphFocus?.startsWith('eq:') ? graphFocus.slice(3) : undefined
  const focusRoom = graphFocus?.startsWith('room:') ? graphFocus.slice(5) : undefined
  return (
    <Suspense fallback={<div className="p-5 text-sm text-ink-3">Opening Ask</div>}>
      <AskPanel
        roomHint={focusRoom ?? group?.roomId ?? item?.observed?.roomId ?? item?.planned.roomId ?? undefined}
        entityHint={focusTag ?? item?.tag ?? group?.lead.subject?.tag ?? undefined}
        onClose={() => useConsole.getState().setAsk(false)}
        onFocusEntity={(id) => {
          const s = useConsole.getState()
          if (location.pathname.startsWith('/app/graph')) {
            s.setGraphFocus(id)
            return
          }
          if (id.startsWith('eq:') && s.model.items.has(id)) {
            s.selectItem(id)
            if (!location.pathname.startsWith('/app/site') && location.pathname !== '/app') navigate('/app/site')
          } else if (id.startsWith('room:')) {
            const r = s.model.rooms.get(id.slice(5))
            if (r) s.setLevel(r.levelId)
            navigate('/app/site')
          } else {
            s.setGraphFocus(id)
            navigate('/app/graph')
          }
        }}
      />
    </Suspense>
  )
}

function Waking() {
  const ms = useConsole((s) => s.wakingMs)
  return (
    <Calm
      title="Waking up…"
      body={`The server sleeps when idle and can take a minute to start. ${Math.round(ms / 1000)} s`}
      hint={API_URL}
    />
  )
}

function Calm({ title, body, hint }: { title: string; body: string; hint?: string }) {
  return (
    <div className="flex flex-1 items-center justify-center p-8">
      <div className="max-w-md">
        <h2 className="text-lg font-medium">{title}</h2>
        <p className="mt-2 text-ink-2">{body}</p>
        {hint && <p className="mt-3 font-mono text-xs text-ink-3">{hint}</p>}
      </div>
    </div>
  )
}
