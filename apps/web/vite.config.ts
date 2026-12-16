import { fileURLToPath, URL } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, type ProxyOptions } from 'vite'

const target = 'http://127.0.0.1:8000'

// POC: the local dev server signs in on the browser's behalf, so the token never reaches the page.
// Requests that other sites trigger in the same browser are left unauthenticated.
const api: ProxyOptions = {
  target,
  configure(proxy) {
    proxy.on('proxyReq', (outgoing, incoming) => {
      const token = process.env.UNICARE_LOCAL_TOKEN_ADMIN
      const { authorization, host, origin } = incoming.headers
      const site = incoming.headers['sec-fetch-site']
      const ownPage = (!origin || origin === `http://${host}`) && (!site || site === 'same-origin' || site === 'none')
      if (token && !authorization && ownPage) outgoing.setHeader('Authorization', `Bearer ${token}`)
    })
  },
}
const proxy = { '/api/v1': api, '/healthz': target, '/readyz': target }

export default defineConfig({ plugins: [react(), tailwindcss()], resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } }, server: { proxy }, preview: { proxy } })
