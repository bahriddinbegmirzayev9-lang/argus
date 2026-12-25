import react from '@vitejs/plugin-react'
import { loadEnv, type Plugin, type ProxyOptions } from 'vite'
import { defineConfig } from 'vitest/config'

const server: ProxyOptions = {
  // The Python server. It checks the address and origin of the page, so both are passed on unchanged.
  target: `http://127.0.0.1:${process.env.ARGUS_PORT ?? 8765}`,
  changeOrigin: false,
  // If the server ends in the middle of an answer, the page has to see that, as it does without a proxy.
  configure: (proxy) =>
    proxy.on('proxyRes', (answer, _request, page) => {
      answer.on('close', () => {
        if (!answer.complete) page.destroy()
      })
    }),
}
/** What the Python server writes into the page, for the development server. */
const extras: Plugin = {
  name: 'argus-extras',
  apply: 'serve',
  transformIndexHtml: (html) => (loadEnv('', '..', 'ARGUS_').ARGUS_EXTRAS === 'on' ? html.replace('<html ', '<html data-extras="on" ') : html),
}
const proxy = { '/api': server }

export default defineConfig({
  plugins: [react(), extras],
  // Loopback only: nothing on the network can reach the development server.
  server: { host: '127.0.0.1', port: 5273, strictPort: true, proxy },
  preview: { host: '127.0.0.1', port: 5274, strictPort: true, proxy },
  // The largest part is the 3D core. It is loaded on its own, after the page.
  build: { target: 'es2022', chunkSizeWarningLimit: 1100 },
  worker: { format: 'es' },
  test: {
    environment: 'jsdom',
    setupFiles: './src/test-setup.ts',
    css: false,
    globals: true,
  },
})
