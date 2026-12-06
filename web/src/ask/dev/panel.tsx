// Dev-only harness for AskPanel (open /src/ask/dev/panel.html on the Vite dev server). Not part of the build.
import { createRoot } from 'react-dom/client'
import { MemoryRouter } from 'react-router-dom'
import { initTheme } from '../../design/theme'
import '../../index.css'
import AskPanel from '../AskPanel'

initTheme()
const p = new URLSearchParams(location.search)
createRoot(document.getElementById('root')!).render(
  <MemoryRouter>
    <div style={{ display: 'flex', height: '100dvh', justifyContent: 'flex-end', background: 'var(--bg-deep)' }}>
      <div style={{ width: 400, borderLeft: '1px solid var(--line)' }}>
        <AskPanel roomHint={p.get('room') ?? undefined} entityHint={p.get('tag') ?? undefined} onClose={() => {}} onFocusEntity={(id) => console.log('focus', id)} />
      </div>
    </div>
  </MemoryRouter>,
)
