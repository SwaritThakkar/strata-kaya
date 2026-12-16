import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, strictPort: true, forwardConsole: false },
  build: {
    chunkSizeWarningLimit: 1600,
    rollupOptions: {
      output: {
        // same named chunks as before, plus react on its own (highest priority) so a page that
        // never uses framer-motion does not download it just to get react
        codeSplitting: {
          groups: [
            // (vite's preload helper rides along, otherwise it lands in whichever chunk is first)
            { name: 'react', test: /\/node_modules\/(react|react-dom|scheduler)\/|vite\/preload-helper/, priority: 30 },
            { name: 'graph', test: /\/node_modules\/(sigma|graphology)/, priority: 20 },
            { name: 'motion', test: /\/node_modules\/framer-motion/, priority: 20 },
            { name: 'wavesurfer', test: /\/node_modules\/wavesurfer\.js/, priority: 20 },
          ],
        },
      },
    },
  },
})
