import type { Config } from 'tailwindcss'

// Colours come from src/design/tokens.css (RGB triplets) so alpha modifiers work.
const v = (name: string) => `rgb(var(--c-${name}) / <alpha-value>)`

export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  darkMode: ['selector', '[data-theme="dark"]'],
  theme: {
    extend: {
      colors: {
        'bg-deep': v('bg-deep'),
        bg: v('bg'),
        surface: v('surface'),
        raised: v('raised'),
        ink: { DEFAULT: v('ink'), 2: v('ink-2'), 3: v('ink-3') },
        planned: v('planned'),
        observed: v('observed'),
        decision: v('decision'),
        conflict: v('conflict'),
        positive: v('positive'),
      },
      borderColor: {
        line: 'rgb(var(--c-ink) / var(--line-a))',
        'line-strong': 'rgb(var(--c-ink) / var(--line-strong-a))',
      },
      fontFamily: {
        sans: ['"IBM Plex Sans"', 'ui-sans-serif', 'system-ui', '-apple-system', 'sans-serif'],
        mono: ['"IBM Plex Mono"', 'ui-monospace', '"SF Mono"', 'Menlo', 'monospace'],
      },
      fontSize: {
        xs: ['12px', { lineHeight: '16px' }],
        sm: ['13px', { lineHeight: '20px' }],
        base: ['14px', { lineHeight: '20px' }],
        md: ['16px', { lineHeight: '24px' }],
        lg: ['18px', { lineHeight: '24px' }],
        xl: ['24px', { lineHeight: '30px' }],
        '2xl': ['32px', { lineHeight: '36px' }],
      },
      borderRadius: { tag: '4px', control: '8px', card: '12px', panel: '16px' },
      boxShadow: { sm: 'var(--shadow-sm)', float: 'var(--shadow-float)', hl: 'var(--highlight)' },
      transitionTimingFunction: { out: 'cubic-bezier(0.22, 1, 0.36, 1)' },
      transitionDuration: { 1: '140ms', 2: '200ms', 3: '360ms', 4: '640ms' },
    },
  },
  plugins: [],
} satisfies Config
