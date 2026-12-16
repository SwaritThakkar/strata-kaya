// "I am": which role is looking. One native select (compact, accessible), shared by /app and /ask.
import { cx } from '../../design/primitives'
import { ROLE_OPTIONS, roleLabel, useWork } from './work'

export default function RoleSwitch({ size = 'sm', className }: { size?: 'sm' | 'touch'; className?: string }) {
  const role = useWork((s) => s.role)
  return (
    <label className={cx('flex min-w-0 items-center gap-2 text-sm text-ink-3', className)}>
      <span className="hidden shrink-0 sm:inline">I am</span>
      <select
        aria-label="I am"
        value={role}
        onChange={(e) => useWork.getState().setRole(e.target.value)}
        className={cx(
          'min-w-0 max-w-[10rem] truncate sm:max-w-[13rem] rounded-control border border-line bg-surface pl-2 pr-7 text-ink transition-[border-color] duration-1 ease-out hover:border-line-strong',
          size === 'touch' ? 'h-11 text-md' : 'h-8 text-sm',
        )}
      >
        {ROLE_OPTIONS.map((r) => (
          <option key={r} value={r}>
            {roleLabel(r)}
          </option>
        ))}
      </select>
    </label>
  )
}
