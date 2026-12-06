import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, strictPort: true, forwardConsole: false },
  build: {
    chunkSizeWarningLimit: 1600,
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes('/node_modules/sigma') || id.includes('/node_modules/graphology')) return 'graph'
          if (id.includes('/node_modules/framer-motion')) return 'motion'
          if (id.includes('/node_modules/wavesurfer.js')) return 'wavesurfer'
        },
      },
    },
  },
})
