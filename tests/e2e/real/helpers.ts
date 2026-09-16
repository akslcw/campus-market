import { execFileSync } from 'node:child_process'
import { expect, type Page } from '@playwright/test'
import { currentState, runPrefix as prefixOf } from './run-context'
import { totpCode } from './totp'

/**
 * 真实联调 e2e 的共享工具。
 *
 * 隔离约定（ACCEPTANCE_SAMPLE_02 #2，LT-F2 #2；后端环境见 ops/README.md
 * 「e2e-backend.sh 与 compose.e2e.yml」）：
 * - 运行对象是**隔离 E2E 栈**：后端 8001（config.settings.e2e）、Postgres 55433、
 *   Valkey 56380、Mailpit 51026/58026；不再触碰开发栈（8000/55432/…）。
 * - 每次运行由 globalSetup 生成唯一 runId 并写入**本运行自己的**上下文文件；
 *   本运行创建的所有账号邮箱均以 `e2e-<编码后的 runId>-` 开头（编码规则与原因见
 *   run-context.ts：runId 里的连字符换成下划线，前缀才等价于"这一次运行"）。
 * - 运行上下文的存放与所有权校验也集中在 run-context.ts；这里只按本运行的上下文
 *   组装请求，不自己读写文件。
 * - 运营账号与清理由 ./ops/e2e-backend.sh 的 admin/cleanup 完成（口令与 TOTP
 *   密钥只走环境变量；清理按前缀精确删除并断言零残留）。
 * - 错误信息永不包含邮件正文/token。
 */

export const BACKEND_URL = 'http://127.0.0.1:8001'
export const MAILPIT_API = 'http://127.0.0.1:58026/api/v1'
const E2E_SCRIPT = `${__dirname}/../../../ops/e2e-backend.sh`

/** 本运行上下文的所在目录；运行状态文件的读写都以它为根。 */
export const RUN_ROOT = __dirname

export interface RunContext {
  runId: string
  opsEmail: string
  opsPassword: string
  opsTotpSecret: string
}

/** 本运行的上下文（缺失或不属于本进程时抛错，绝不退回"用别人的运行"）。 */
export function currentRun(): RunContext {
  return currentState(RUN_ROOT)
}

/** 本运行所有账号邮箱的公共前缀。 */
export function runPrefix(): string {
  return prefixOf(currentRun().runId)
}

export function uniqueEmail(tag: string): string {
  const rand = Math.random().toString(36).slice(2, 8)
  return `${runPrefix()}${tag}-${rand}@example.com`
}

export const E2E_PASSWORD = 'E2e-Smoke-Passw0rd!'

/** 1x1 PNG（真实文件字节，供上传端点重编码/校验）。 */
export const PNG_1PX = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==',
  'base64',
)

interface MailpitMessage {
  ID: string
  To: Array<{ Address: string }>
  Subject: string
}

/** 轮询 Mailpit，取发给某邮箱且主题含关键字的最新的邮件正文。错误不含正文。 */
export async function waitForMailText(toEmail: string, subjectIncludes: string, timeoutMs = 15_000): Promise<string> {
  const deadline = Date.now() + timeoutMs
  for (;;) {
    const res = await fetch(`${MAILPIT_API}/messages?limit=50`)
    if (!res.ok) throw new Error(`Mailpit messages: HTTP ${res.status}`)
    const data = (await res.json()) as { messages: MailpitMessage[] }
    const hit = data.messages.filter(
      (m) => m.To.some((t) => t.Address.toLowerCase() === toEmail.toLowerCase()) && m.Subject.includes(subjectIncludes),
    )[0]
    if (hit) {
      const full = await fetch(`${MAILPIT_API}/message/${hit.ID}`)
      if (!full.ok) throw new Error(`Mailpit message: HTTP ${full.status}`)
      const body = (await full.json()) as { Text?: string }
      if (body.Text) return body.Text
    }
    if (Date.now() > deadline) {
      throw new Error(`等待邮件超时：收件人/主题不匹配（${subjectIncludes}）。不输出邮件正文以防泄露 token。`)
    }
    await new Promise((r) => setTimeout(r, 500))
  }
}

/** 从邮件正文提取前端回跳链接。失败信息不含正文（防止 token 进入日志）。 */
export function extractFlowLink(mailText: string, path: '/verify-email' | '/reset-password'): string {
  const re = new RegExp(`https?://[^\\s]+${path}\\?key=[^\\s]+`, 'i')
  const m = mailText.match(re)
  if (!m) throw new Error(`邮件中未找到 ${path} 链接（正文已按安全约定省略）`)
  return m[0].replace(/[.\r\n]+$/, '')
}

/**
 * 在 E2E 栈的 Django shell 中执行一段 Python（仅测试数据准备/断言）。
 * config.settings.e2e 的默认 DSN 即隔离栈，与开发库无变量名重叠。
 */
export function djangoShell(python: string): string {
  return execFileSync('uv', ['run', 'python', 'manage.py', 'shell', '-c', python], {
    cwd: `${__dirname}/../../../api`,
    env: { ...process.env, DJANGO_SETTINGS_MODULE: 'config.settings.e2e' },
    encoding: 'utf-8',
    timeout: 60_000,
  })
}

/**
 * 创建本运行专属的运营账号：staff+superuser+已验证邮箱+预置 TOTP 密钥。
 * 凭据只经环境变量传给 ./ops/e2e-backend.sh admin（不出现在命令行参数/ps 中）。
 */
export function createRunOpsUser(): void {
  const ctx = currentRun()
  execFileSync(E2E_SCRIPT, ['admin'], {
    env: {
      ...process.env,
      E2E_RUN_ID: ctx.runId,
      E2E_ADMIN_EMAIL: ctx.opsEmail,
      E2E_ADMIN_PASSWORD: ctx.opsPassword,
      E2E_ADMIN_TOTP_SECRET: ctx.opsTotpSecret,
    },
    encoding: 'utf-8',
    timeout: 60_000,
    stdio: ['ignore', 'pipe', 'pipe'],
  })
}

/**
 * 清理本运行数据：./ops/e2e-backend.sh cleanup 按 `e2e-<编码后的 runId>-` 前缀精确
 * 删除并自行断言零残留（非零退出即失败）。缺失运行上下文时拒绝执行——宁可少删，
 * 绝不误删。
 *
 * 传的是**原始 runId**（可含连字符），编码由后端按同一份约定完成。
 */
export function cleanupRunData(): void {
  const ctx = currentRun() // 上下文缺失/不属于本进程会在这里抛出，不会继续删除
  execFileSync(E2E_SCRIPT, ['cleanup'], {
    env: { ...process.env, E2E_RUN_ID: ctx.runId },
    encoding: 'utf-8',
    timeout: 60_000,
  })
}

/** 浏览器内完整走通：注册 → Mailpit 验证 → 登录。 */
export async function registerVerifyLogin(page: Page, email: string, nicknameCheck = true): Promise<void> {
  await page.goto('/register')
  await page.getByLabel('邮箱').fill(email)
  await page.getByLabel('密码').fill(E2E_PASSWORD)
  await page.getByRole('button', { name: '注册' }).click()
  await expect(page).toHaveURL(/\/verify-email/)

  const mail = await waitForMailText(email, 'Confirm')
  const link = extractFlowLink(mail, '/verify-email')
  await page.goto(link)
  // 链接 key 已被页面读取并从地址栏清除
  await expect(page).toHaveURL(/\/verify-email$/)
  await expect(page.getByText('确认验证邮箱')).toBeVisible()
  await page.getByRole('button', { name: '确认验证' }).click()
  // 验证成功不自动登录，前端引导去登录页
  await expect(page).toHaveURL(/\/login/)

  await page.getByLabel('邮箱').fill(email)
  await page.getByLabel('密码').fill(E2E_PASSWORD)
  await page.getByRole('button', { name: '登录' }).click()
  await expect(page).toHaveURL('/')
  if (nicknameCheck) {
    // 已登录：头部显示昵称而不是“登录”入口
    await expect(page.getByRole('link', { name: '登录' })).not.toBeVisible()
  }
}
