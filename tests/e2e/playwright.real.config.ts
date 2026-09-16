import { defineConfig } from '@playwright/test'

/**
 * 真实后端联调配置（非 fixture）。
 * 目标是隔离 E2E 栈（ops/e2e-backend.sh，后端 127.0.0.1:8001，Mailpit 58026），
 * 与开发栈（8000 等）完全隔离、可同时运行。
 * 前端由 webServer 在 5273 启动（vite dev，E2E_BACKEND_URL 代理到 8001）；
 * 5273 与后端 e2e 设置的 FRONTEND_BASE_URL 一致，邮件回跳链接直接可达。
 * 依赖缺失由 globalSetup 显式失败，不退回 fixture。
 */
export default defineConfig({
  testDir: './real',
  // run-context.spec.ts / redacted-reporter.spec.ts 不需要后端，单独用
  // playwright.context.config.ts 跑，免得为了测纯函数把整个真实栈拉起来。
  testIgnore: ['**/run-context.spec.ts', '**/redacted-reporter.spec.ts'],
  timeout: 90_000,
  fullyParallel: false,
  workers: 1,
  globalSetup: './real/global-setup',
  globalTeardown: './real/global-teardown',
  // 白名单诊断产物：只有脱敏后的 diagnostics.json，落在 test-results/upload/。
  // 截图**不在其中**（见下方 screenshot 与 redacted-reporter.ts 头部说明）。
  reporter: [['list'], ['./real/redacted-reporter.ts']],
  use: {
    baseURL: 'http://127.0.0.1:5273',
    viewport: { width: 390, height: 844 },
    // 失败截图只写本地 web/test-results/，供人在本机排查；它**不会**离开机器——
    // 白名单上传目录里只有 diagnostics.json（见 redacted-reporter.ts 头部：
    // 原样 PNG 无法证明不含凭据，所以取消自动上传）。
    screenshot: 'only-on-failure',
    // trace 与 video 显式关闭，不是"忘了开"：trace 会连同网络正文一起记录验证邮件链接里
    // 的 key（等同一次登录能力），video 等于把整段会话带出环境。诊断能力改由
    // redacted-reporter.ts 提供——CI 只上传它写的白名单目录。
    trace: 'off',
    video: 'off',
  },
  webServer: {
    command: 'npm run --prefix web dev-e2e',
    cwd: '../..',
    url: 'http://127.0.0.1:5273',
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
  },
})
