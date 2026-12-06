// Shared top bar for the two product destinations, Console (/app) and Ask (/ask).
// Usage: <TopNav>{right-side controls for this page}</TopNav>. Works from 360px wide.
import type { ReactNode } from 'react'
import { Link, NavLink } from 'react-router-dom'
import { cx } from './primitives'

/** Planned ghost, observed mark, and the leader between them. */
export function Mark({ size = 18 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 18 18" aria-hidden>
      <circle cx="5.5" cy="12.5" r="3.6" fill="none" stroke="var(--planned)" strokeWidth="1.5" />
      <path d="M8.3 9.7l2.6-2.6" stroke="var(--conflict)" strokeWidth="1.4" strokeLinecap="round" strokeDasharray="1.6 1.6" />
      <circle cx="13" cy="5" r="2.8" fill="var(--ink)" />
    </svg>
  )
}

const DESTINATIONS = [
  { to: '/app', label: 'Console', hint: 'Site, findings and the knowledge graph' },
  { to: '/ask', label: 'Ask', hint: 'Ask the site a question' },
]

export default function TopNav({ children, className }: { children?: ReactNode; className?: string }) {
  return (
    <header className={cx('flex h-12 shrink-0 items-center gap-3 border-b border-line bg-bg-deep px-3 sm:gap-5 sm:px-4', className)}>
      <Link to="/" className="flex items-center gap-2 rounded-tag text-[16px] font-medium leading-none" aria-label="Strata, home">
        <Mark />
        <span className="hidden sm:inline">Strata</span>
      </Link>
      <nav aria-label="Primary" className="flex items-center gap-1">
        {DESTINATIONS.map((d) => (
          <NavLink
            key={d.to}
            to={d.to}
            title={d.hint}
            className={({ isActive }) =>
              cx(
                'flex h-8 items-center rounded-control px-3 text-sm transition-colors duration-1 ease-out',
                isActive ? 'bg-raised text-ink shadow-hl' : 'text-ink-2 hover:bg-raised/60 hover:text-ink',
              )
            }
          >
            {d.label}
          </NavLink>
        ))}
      </nav>
      <div className="ml-auto flex min-w-0 items-center gap-2">{children}</div>
    </header>
  )
}
