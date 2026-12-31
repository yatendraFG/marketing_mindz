import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const backend = env.BACKEND_URL || 'http://127.0.0.1:8000'
  // Pages call the backend through this same address. The login cookie
  // would not work if the browser saw two different addresses.
  const server = {
    // The backend only accepts this address (FRONTEND_URL in the root .env),
    // so fail clearly instead of moving to another port.
    port: Number(env.FRONTEND_PORT) || 5173,
    strictPort: true,
    proxy: { '/api': backend, '/health': backend },
  }
  return { plugins: [react()], server, preview: server }
})
