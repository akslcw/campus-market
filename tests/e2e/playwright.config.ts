import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: '.',
  // real/ 是真实后端联调（playwright.real.config.ts），不在 fixture 配置内运行。
  testIgnore: ['real/**'],
  timeout: 30_000,
  fullyParallel: false,
  workers: 1,
  use: {
    baseURL: 'http://127.0.0.1:5173',
    viewport: { width: 390, height: 844 },
  },
  webServer: {
    command: 'npm run --prefix web dev:fixtures',
    cwd: '../..',
    url: 'http://127.0.0.1:5173',
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
  },
})