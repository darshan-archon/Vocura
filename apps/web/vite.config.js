import { readFileSync } from 'node:fs'
import { defineConfig } from 'vite'

const tls = process.env.VOCURA_TLS === '1'
export default defineConfig({
  server: {
    port: tls ? 5443 : 5173,
    strictPort: true,
    https: tls ? {
      cert: readFileSync('/run/tls/cert.pem'),
      key: readFileSync('/run/tls/key.pem'),
    } : undefined,
    proxy: {
      '/api': 'http://api:8000',
      '/media': {
        target: 'ws://livekit:7880',
        ws: true,
        rewrite: path => path.replace(/^\/media/, ''),
      },
    },
  },
})
