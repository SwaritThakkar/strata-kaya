// Records: every tagged item, what the records say against what the site shows.
import { MagnifyingGlass } from '@phosphor-icons/react'
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { cx, Segmented } from '../../design/primitives'
import type { Item } from '../model'
import { useConsole } from '../store'
import { flightLink, useFlightSightings } from './FlyView'

type Filter = 'all' | 'attention' | 'unseen'

const status = (it: Item) =>
  it.state === 'conflict'
    ? { text: 'Needs attention', tone: 'text-conflict' }
    : !it.observed
      ? { text: 'Not seen yet', tone: 'text-ink-3' }
      : it.state === 'review'
        ? { text: 'To review', tone: 'text-ink-2' }
        : { text: 'Matches the records', tone: 'text-ink-2' }

export default function RecordsView() {
  const items = useConsole((s) => s.model.items)
  const nodes = useConsole((s) => s.nodes)
  const navigate = useNavigate()
  const flights = useFlightSightings(useConsole((s) => s.project?.id))
  const [filter, setFilter] = useState<Filter>('all')
  const [q, setQ] = useState('')

  const rows = useMemo(() => {
    const props = new Map(nodes.map((n) => [n.id, n.props]))
    const needle = q.trim().toLowerCase()
    return [...items.values()]
      .filter((it) => (filter === 'attention' ? it.state === 'conflict' : filter === 'unseen' ? !it.observed : true))
      .map((it) => ({ it, p: props.get(it.id) ?? {} }))
      .filter(({ it, p }) => !needle || [it.tag, it.planned.roomId, it.observed?.roomId, p.manufacturer, p.model, p.type].some((x) => String(x ?? '').toLowerCase().includes(needle)))
      .sort((a, b) => Number(b.it.state === 'conflict') - Number(a.it.state === 'conflict') || a.it.tag.localeCompare(b.it.tag))
  }, [items, nodes, filter, q])

  const counts = useMemo(() => {
    const all = [...items.values()]
    return { attention: all.filter((i) => i.state === 'conflict').length, unseen: all.filter((i) => !i.observed).length, all: all.length }
  }, [items])

  return (
    <div className="min-w-0 flex-1 overflow-y-auto">
      <div className="mx-auto max-w-[1100px] px-6 py-6">
        <h1 className="text-xl font-medium">Records</h1>
        <div className="mt-5 flex flex-wrap items-center gap-3">
          <Segmented<Filter>
            label="Show"
            value={filter}
            onChange={setFilter}
            options={[
              { value: 'all', label: `All ${counts.all}` },
              { value: 'attention', label: `Needs attention ${counts.attention}` },
              { value: 'unseen', label: `Not seen yet ${counts.unseen}` },
            ]}
          />
          <div className="ml-auto flex h-8 w-64 items-center gap-2 rounded-control border border-line bg-surface px-2">
            <MagnifyingGlass size={16} className="text-ink-3" aria-hidden />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Tag, room or model" aria-label="Filter records" className="h-full flex-1 bg-transparent text-sm outline-none placeholder:text-ink-3 focus-visible:outline-none" />
          </div>
        </div>
        <table className="mt-4 w-full border-collapse text-sm">
          <thead>
            <tr className="text-left text-ink-3">
              <th className="py-2 pr-4 font-normal">Tag</th>
              <th className="py-2 pr-4 font-normal">Item</th>
              <th className="py-2 pr-4 font-normal">Records say</th>
              <th className="py-2 pr-4 font-normal">Site shows</th>
              <th className="py-2 font-normal">Status</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(({ it, p }) => {
              const st = status(it)
              return (
                <tr
                  key={it.id}
                  tabIndex={0}
                  onClick={() => {
                    useConsole.getState().selectItem(it.id)
                    navigate('/app/site')
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      useConsole.getState().selectItem(it.id)
                      navigate('/app/site')
                    }
                  }}
                  className="cursor-pointer border-t border-line transition-colors duration-1 ease-out hover:bg-raised/60"
                >
                  <td className="py-2.5 pr-4 font-mono text-ink">{it.tag}</td>
                  <td className="py-2.5 pr-4 text-ink-2">{[p.manufacturer, p.model].filter(Boolean).join(' ') || String(p.type ?? '')}</td>
                  <td className="py-2.5 pr-4 font-mono text-xs text-ink">{it.planned.roomId}</td>
                  <td className={cx('py-2.5 pr-4 font-mono text-xs', it.displaced ? 'text-conflict' : 'text-ink')}>
                    {it.observed ? it.observed.roomId : '—'}
                    {flights.get(it.id) && (
                      <button
                        className="ml-2 font-sans text-xs text-ink-2 underline decoration-line-strong underline-offset-2 hover:text-ink"
                        title="Open the drone flight at this sighting"
                        onClick={(e) => {
                          e.stopPropagation()
                          const f = flights.get(it.id)!
                          navigate(flightLink(f.flight, f.t))
                        }}
                      >
                        Flight {Math.floor(flights.get(it.id)!.t / 60)}:{String(Math.floor(flights.get(it.id)!.t % 60)).padStart(2, '0')}
                      </button>
                    )}
                  </td>
                  <td className={cx('py-2.5', st.tone)}>{st.text}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}
