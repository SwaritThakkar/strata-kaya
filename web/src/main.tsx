import { StrictMode, Suspense, lazy } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { Analytics } from '@vercel/analytics/react'
import { initTheme } from './design/theme'
import './index.css'

const Story = lazy(() => import('./story/Story'))
const Console = lazy(() => import('./app/Console'))
const Ask = lazy(() => import('./ask/Ask'))

initTheme()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <Suspense fallback={<div className="h-full bg-bg" />}>
        <Routes>
          <Route path="/" element={<Story />} />
          <Route path="/app/*" element={<Console />} />
          <Route path="/ask/*" element={<Ask />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
    </BrowserRouter>
    <Analytics />
  </StrictMode>,
)
