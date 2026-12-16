import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

// The four apps are one static SPA, a route each (src/App.tsx). In development every /api/*
// call is proxied to the FastAPI backend; in production FastAPI serves the built app itself.
const API = process.env.BOWLING_API_URL || 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [react()],
  server: { host: '0.0.0.0', port: Number(process.env.GUI_PORT || 8080), proxy: { '/api': API } },
  test: { environment: 'jsdom', globals: true },
})
