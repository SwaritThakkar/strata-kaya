// Shared building blocks. Quiet by default: neutral surfaces, one hairline, no hue.
import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from 'react'

const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(' ')
export { cx }

type Variant = 'primary' | 'secondary' | 'ghost' | 'danger'
const variants: Record<Variant, string> = {
  primary: 'bg-ink text-bg hover:bg-ink/90',
  secondary: 'bg-raised text-ink border border-line hover:border-line-strong shadow-hl',
  ghost: 'text-ink-2 hover:text-ink hover:bg-raised',
  danger: 'bg-raised text-conflict border border-line hover:border-line-strong',
}

export const Button = forwardRef<HTMLButtonElement, ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: 'sm' | 'md' }>(
  function Button({ variant = 'secondary', size = 'md', className, ...p }, ref) {
    return (
      <button
        ref={ref}
        className={cx(
          'inline-flex select-none items-center justify-center gap-2 whitespace-nowrap rounded-control font-medium',
          'transition-[background-color,color,border-color,transform] duration-1 ease-out active:scale-[0.98] disabled:pointer-events-none disabled:opacity-40',
          size === 'sm' ? 'h-8 px-3 text-sm' : 'h-9 px-4 text-base',
          variants[variant],
          className,
        )}
        {...p}
      />
    )
  },
)

export const IconButton = forwardRef<HTMLButtonElement, ButtonHTMLAttributes<HTMLButtonElement> & { label: string; active?: boolean }>(
  function IconButton({ label, active, className, children, ...p }, ref) {
    return (
      <button
        ref={ref}
        aria-label={label}
        title={label}
        aria-pressed={active}
        className={cx(
          'inline-flex h-8 w-8 items-center justify-center rounded-control transition-[background-color,color] duration-1 ease-out',
          active ? 'bg-raised text-ink shadow-hl' : 'text-ink-3 hover:bg-raised hover:text-ink',
          className,
        )}
        {...p}
      >
        {children}
      </button>
    )
  },
)

export function Keycap({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <kbd
      className={cx(
        'inline-flex h-5 min-w-5 items-center justify-center rounded-tag border border-line bg-surface px-1 font-mono text-[11px] leading-none text-ink-3',
        className,
      )}
    >
      {children}
    </kbd>
  )
}

export function Mono({ children, className }: { children: ReactNode; className?: string }) {
  return <span className={cx('font-mono tnum', className)}>{children}</span>
}

/** A drawing-tag style id, e.g. a room id or equipment tag. */
export function Tag({ children, className }: { children: ReactNode; className?: string }) {
  return <span className={cx('rounded-tag border border-line px-1.5 py-px font-mono text-xs text-ink-2', className)}>{children}</span>
}

export function Segmented<T extends string>({
  value,
  options,
  onChange,
  label,
  className,
}: {
  value: T
  options: { value: T; label: ReactNode; title?: string }[]
  onChange: (v: T) => void
  label: string
  className?: string
}) {
  return (
    <div role="radiogroup" aria-label={label} className={cx('inline-flex rounded-control bg-bg-deep p-0.5', className)}>
      {options.map((o) => (
        <button
          key={o.value}
          role="radio"
          aria-checked={value === o.value}
          title={o.title}
          onClick={() => onChange(o.value)}
          className={cx(
            'h-7 whitespace-nowrap rounded-[6px] px-3 text-sm transition-[background-color,color] duration-1 ease-out',
            value === o.value ? 'bg-surface text-ink shadow-sm shadow-hl' : 'text-ink-3 hover:text-ink',
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}

/**
 * The one disclosure for technical detail (codes, ids, confidence, sources, raw data).
 * Plain summaries stay visible; everything behind "Details" is on demand. Use it everywhere.
 */
export function Details({ children, className, label = 'Details' }: { children: ReactNode; className?: string; label?: string }) {
  return (
    <details className={cx('group', className)}>
      <summary className="inline-flex h-7 cursor-pointer list-none items-center gap-1.5 rounded-tag text-sm text-ink-3 transition-colors duration-1 ease-out hover:text-ink [&::-webkit-details-marker]:hidden">
        <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden className="transition-transform duration-2 ease-out group-open:rotate-90">
          <path d="M3.5 2l3 3-3 3" fill="none" stroke="currentColor" strokeWidth="1.5" />
        </svg>
        {label}
      </summary>
      <div className="mt-2">{children}</div>
    </details>
  )
}
