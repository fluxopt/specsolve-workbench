import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// The build lands inside the Python package, which serves it over the project, and over each draft below /drafts/<name>/.
// In development, `workbench serve` answers what either asks.
export default defineConfig({
  base: './',
  plugins: [react()],
  build: { outDir: '../src/workbench/page', emptyOutDir: true },
  server: { proxy: { '^(/drafts/[^/]+)?/api/': 'http://localhost:8000' } },
})
