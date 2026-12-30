import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  // The backend only accepts this address (FRONTEND_URL in the root .env),
  // so fail clearly instead of moving to another port.
  server: { port: 5173, strictPort: true },
})
