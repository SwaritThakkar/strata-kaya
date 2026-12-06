import { Moon, Sun } from '@phosphor-icons/react'
import { setTheme, useResolvedTheme } from './theme'

/** Sun/moon switch shared by every page. Persists via theme.ts and follows the system by default. */
export default function ThemeToggle({ className = '' }: { className?: string }) {
  const theme = useResolvedTheme()
  const dark = theme === 'dark'
  return (
    <button
      type="button"
      onClick={() => setTheme(dark ? 'light' : 'dark')}
      aria-label={dark ? 'Switch to light theme' : 'Switch to dark theme'}
      title={dark ? 'Light theme' : 'Dark theme'}
      className={`inline-flex h-11 w-11 items-center justify-center rounded-control text-ink-2 transition-[background-color,color] duration-1 ease-out hover:bg-raised hover:text-ink ${className}`}
    >
      {dark ? <Sun size={20} /> : <Moon size={20} />}
    </button>
  )
}
