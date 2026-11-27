import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// The API runs on :8000 (uvicorn). Proxying keeps the app same-origin, so the session
// cookie can be httpOnly + SameSite=Strict and no CORS is needed.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  // Never inline assets as data: URIs, so the strict Content-Security-Policy (font-src 'self') holds.
  build: { assetsInlineLimit: 0 },
  server: {
    port: 5173,
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
})
