import react from '@vitejs/plugin-react'
import { fileURLToPath } from 'node:url'
import path from 'node:path'
import { defineConfig } from 'vite'
import { khuntApiPlugin } from './server/apiPlugin'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const projectRoot = path.resolve(__dirname, '..')

// Default dev server binds to localhost. For the operator's tailnet launchpad, run
// `npm run dev:tailnet`, which overrides host/port to 0.0.0.0:4200 while
// keeping the same read-only /api/* surface (see server/apiPlugin.ts).
export default defineConfig({
  plugins: [react(), khuntApiPlugin(projectRoot)],
  server: {
    host: '127.0.0.1',
    port: 5173,
    allowedHosts: ['private-host.example.invalid'],
  },
})
