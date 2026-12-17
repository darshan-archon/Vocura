import { readFileSync } from 'node:fs'
import { defineConfig } from 'vite'

const tls = process.env.VOCURA_TLS === '1'
export default defineConfig({
  // The container serves the built site (`vite preview`); it reuses the proxy and TLS settings below.
  preview: {port: tls ? 5443 : 5173, strictPort: true},
  server: {
    port: tls ? 5443 : 5173,
    strictPort: true,
    https: tls ? {
      cert: readFileSync('/run/tls/cert.pem'),
      key: readFileSync('/run/tls/key.pem'),
    } : undefined,
    // API_TARGET / MEDIA_TARGET let a local `npm start` reach a stack whose ports are published on the host.
    proxy: {
      '/api': process.env.API_TARGET || 'http://api:8000',
      '/media': {
        target: process.env.MEDIA_TARGET || 'ws://livekit:7880',
        ws: true,
        rewrite: path => path.replace(/^\/media/, ''),
      },
    },
  },
})
