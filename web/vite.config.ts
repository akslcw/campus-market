import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vitest/config'
import vue from '@vitejs/plugin-vue'
import { fixtureApiPlugin } from './vite/fixtureApiPlugin'

const useFixtures = process.env.VITE_FIXTURES === '1'

export default defineConfig({
  plugins: [vue(), ...(useFixtures ? [fixtureApiPlugin()] : [])],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    // 开发联调时将同源请求代理到本地 Django 后端；真实 E2E 经 E2E_BACKEND_URL
    // 指向隔离栈（默认 8000 开发后端）。fixture 模式下由 fixtureApiPlugin 接管。
    proxy: useFixtures
      ? undefined
      : (() => {
          const target = process.env.E2E_BACKEND_URL ?? 'http://127.0.0.1:8000'
          return {
            '/_allauth': { target, changeOrigin: true },
            '/api': { target, changeOrigin: true },
            '/media': { target, changeOrigin: true },
            // WebSocket 提示通道同源代理到后端（daphne 的 config.asgi）。
            // ws:true 让 vite 把升级请求也转发给 http-proxy，否则浏览器握手 404。
            '/ws': { target, changeOrigin: true, ws: true },
          }
        })(),
  },
  build: {
    outDir: 'dist',
    sourcemap: false,
  },
  test: {
    environment: 'jsdom',
    include: ['tests/unit/**/*.spec.ts'],
  },
})
