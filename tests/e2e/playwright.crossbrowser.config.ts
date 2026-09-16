import { defineConfig } from '@playwright/test'

/**
 * 跨浏览器冒烟配置：只跑 smoke.spec.ts，目标 engines 为 chromium + firefox + webkit。
 *
 * WebKit 在本机（Arch/Omarchy）起不来：webkit-2359 的 WPE MiniBrowser 需要 jammy 时代的
 * 宿主库（libicu*.so.74、libxml2.so.2、libflite*.so.1、libjxl.so.0.8、libbacktrace.so.0、
 * libWPEWebKit-2.0.so.1），本地既没有也无法用不改动用户系统的办法补上。所以 WebKit 的
 * 通过证据来自 CI（.github/workflows/e2e.yml 的 webkit-smoke job，`playwright install
 * --with-deps webkit` 在 runner 上装齐依赖）；本机只跑 chromium + firefox。
 * 见 docs/FRONTEND_STAGE12_REPORT.md。
 *
 * 诊断产物与真实套件同一套白名单策略（trace/video 关闭，只传脱敏目录）。
 */
export default defineConfig({
  testDir: './real',
  testMatch: /smoke\.spec\.ts/,
  timeout: 90_000,
  fullyParallel: false,
  workers: 1,
  globalSetup: './real/global-setup',
  globalTeardown: './real/global-teardown',
  reporter: [['list'], ['./real/redacted-reporter.ts']],
  use: {
    baseURL: 'http://127.0.0.1:5273',
    viewport: { width: 390, height: 844 },
    screenshot: 'only-on-failure',
    // 与真实套件同因：trace 会带出验证邮件链接里的 key，不采集。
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
  projects: [
    { name: 'chromium', use: { browserName: 'chromium' } },
    { name: 'firefox', use: { browserName: 'firefox' } },
    { name: 'webkit', use: { browserName: 'webkit' } },
  ],
})
