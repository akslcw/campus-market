import { defineConfig } from '@playwright/test'

/**
 * 运行上下文的定向测试配置：**不需要后端、不需要浏览器**。
 *
 * 被测对象是文件系统与纯函数（运行上下文的所有权、前缀编码、TOTP 时间步），所以这里
 * 没有 globalSetup / globalTeardown / webServer——既跑得快，也不可能碰到真实 E2E 栈的
 * 数据。真实套件（playwright.real.config.ts）显式忽略本文件。
 */
export default defineConfig({
  testDir: './real',
  testMatch: /(run-context|redacted-reporter)\.spec\.ts/,
  timeout: 30_000,
  fullyParallel: false,
  workers: 1,
  reporter: [['list']],
})
