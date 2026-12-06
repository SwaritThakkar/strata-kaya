import { useSyncExternalStore } from 'react'

export type ThemePref = 'system' | 'light' | 'dark'
const KEY = 'strata.theme'

const listeners = new Set<() => void>()
const emit = () => listeners.forEach((l) => l())

function read(): ThemePref {
  try {
    const v = localStorage.getItem(KEY)
    if (v === 'light' || v === 'dark') return v
  } catch {
    /* storage blocked */
  }
  return 'system'
}

function apply(p: ThemePref) {
  const root = document.documentElement
  if (p === 'system') delete root.dataset.theme
  else root.dataset.theme = p
}

export function initTheme() {
  apply(read())
  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', emit)
}

export function setTheme(p: ThemePref) {
  try {
    if (p === 'system') localStorage.removeItem(KEY)
    else localStorage.setItem(KEY, p)
  } catch {
    /* storage blocked */
  }
  apply(p)
  emit()
}

/** The theme actually showing. */
export function resolvedTheme(): 'light' | 'dark' {
  const p = read()
  if (p !== 'system') return p
  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

const subscribe = (l: () => void) => {
  listeners.add(l)
  return () => listeners.delete(l)
}

/** Re-renders when the resolved theme changes. */
export function useResolvedTheme() {
  return useSyncExternalStore(subscribe, resolvedTheme, () => 'dark' as const)
}
