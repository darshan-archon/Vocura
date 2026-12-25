import { readFileSync } from 'node:fs'
import { defineConfig } from 'vite'

const tls = process.env.VOCURA_TLS === '1'

// Pages must be checked on every load, or a browser keeps the old page after an update and loads the old bundle.
// Files under /assets/ carry a content hash in their name, so they can be cached for good.
const freshPages = {
  name: 'fresh-pages',
  configurePreviewServer(server) {
    server.middlewares.use((req, res, next) => {
      res.setHeader('Cache-Control', req.url?.startsWith('/assets/') ? 'public, max-age=31536000, immutable' : 'no-cache')
      next()
    })
  },
}

export default defineConfig({
  plugins: [freshPages],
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
      // xfwd appends the browser's address to X-Forwarded-For for the API's per-caller limits.
      '/api': {target: process.env.API_TARGET || 'http://api:8000', changeOrigin: true, xfwd: true},
      '/media': {
        target: process.env.MEDIA_TARGET || 'ws://livekit:7880',
        ws: true,
        rewrite: path => path.replace(/^\/media/, ''),
      },
    },
  },
})
