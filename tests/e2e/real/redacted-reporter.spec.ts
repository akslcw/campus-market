import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'
import type { FullConfig, FullResult, TestCase, TestResult } from '@playwright/test/reporter'
import { PNG_1PX } from './helpers'
import RedactedReporter from './redacted-reporter'

/**
 * 诊断产物策略的定向证据（ACCEPTANCE_SAMPLE_03 #4、ACCEPTANCE_SAMPLE_04 #1，
 * 不需要后端、不需要浏览器）：
 *
 * - 失败用例的错误文本先脱敏再落盘（`password=…`、邮件链接里的 `?key=…`）；
 * - **白名单目录里有且只有 `diagnostics.json`**：`error-context.md` 这类页面快照不进，
 *   原样截图也不进（即便现场确实存在一张 PNG，也不被搬进来）；
 * - `diagnostics.json` 自己声明了"没收集什么"与原因——工作流上传的就是这个目录。
 *
 * 直接驱动 reporter（而不是跑一个真会失败的用例）：失败现场要靠真实后端才造得出来，
 * 而这里要证的是"拿到失败现场之后怎么处理"，与后端无关。
 */

let work: string

test.beforeAll(() => {
  work = mkdtempSync(join(tmpdir(), 'campus-market-reporter-'))
})

test.afterAll(() => {
  rmSync(work, { recursive: true, force: true })
})

/** 造一个假用例/假结果：只要 reporter 用到的字段。 */
function fakeTest(title: string): TestCase {
  return {
    title,
    location: { file: '/repo/tests/e2e/real/lifecycle.spec.ts', line: 12, column: 3 },
    parent: { project: () => ({ name: 'chromium' }) },
  } as unknown as TestCase
}

test('失败现场：脱敏 + 只留 diagnostics.json（不搬截图、不搬页面快照）', () => {
  const dir = mkdtempSync(join(work, 'case-'))
  const shot = join(dir, 'test-failed-1.png')
  const snapshot = join(dir, 'error-context.md')
  writeFileSync(shot, PNG_1PX)
  writeFileSync(snapshot, '<html>…页面快照，可能含 token…</html>')

  const upload = join(dir, 'out')
  const reporter = new RedactedReporter({ uploadDir: upload })
  reporter.onBegin({
    rootDir: dir,
    workers: 1,
    projects: [{ outputDir: dir, name: 'chromium', retries: 0 }],
  } as unknown as FullConfig)

  reporter.onTestEnd(
    fakeTest('真实后端：某个会失败的用例'),
    {
      status: 'failed',
      duration: 4321,
      retry: 0,
      error: {
        message:
          'login failed with password=hunter2 while following https://127.0.0.1:5273/verify-email?key=9f8a7b6c5d4e3f2a1b0c',
      },
      attachments: [
        { name: 'screenshot', contentType: 'image/png', path: shot },
        { name: 'error-context', contentType: 'text/markdown', path: snapshot },
      ],
    } as unknown as TestResult,
  )
  reporter.onEnd({ status: 'failed' } as unknown as FullResult)

  const diagnostics = JSON.parse(readFileSync(join(upload, 'diagnostics.json'), 'utf-8'))
  expect(diagnostics.status).toBe('failed')
  expect(diagnostics.total).toBe(1)
  expect(diagnostics.failures).toHaveLength(1)

  const entry = diagnostics.failures[0]
  expect(entry.title).toBe('真实后端：某个会失败的用例')
  expect(entry.project).toBe('chromium')
  expect(entry.durationMs).toBe(4321)
  // 附件名看得见（"现场有什么"是透明的），内容不搬
  expect(entry.attachments).toEqual(['screenshot (image/png)', 'error-context (text/markdown)'])
  expect(entry.screenshots).toBeUndefined()

  // 脱敏：口令与邮件 key 的值都不能出现在产物里
  expect(entry.error).not.toContain('hunter2')
  expect(entry.error).not.toContain('9f8a7b6c5d4e3f2a1b0c')
  expect(entry.error).toContain('password=«redacted»')
  expect(entry.error).toContain('key=«redacted»')

  // 白名单目录里有且只有 diagnostics.json：现场那张 PNG 与页面快照都留在原地，
  // 一个字节都没被搬进来（ACCEPTANCE_SAMPLE_04 #1）
  const files = readdirSync(upload).sort()
  expect(files).toEqual(['diagnostics.json'])
  expect(existsSync(join(upload, 'error-context.md'))).toBe(false)
  expect(readdirSync(upload).some((f) => f.endsWith('.png'))).toBe(false)
  // 现场文件本身仍在（没被删）：取消的是上传，不是让人失去本地排查能力
  expect(existsSync(shot)).toBe(true)

  // 产物自己说明"没收集什么"，这正是工作流那句"上传 trace"原来的缺口
  const notCollected = diagnostics.notCollected.map((x: { what: string }) => x.what)
  expect(notCollected).toContain('playwright trace')
  expect(notCollected).toContain('error-context.md')
  expect(notCollected).toContain('失败截图 (image/png)')
  expect(diagnostics.config.trace).toBe('off')
  expect(diagnostics.artifacts).toEqual(['diagnostics.json'])
  // 产物里不再出现"截图已脱敏"这种没做到的说法
  expect(JSON.stringify(diagnostics)).not.toContain('截图已脱敏')
})

test('通过的用例不进产物', () => {
  const dir = mkdtempSync(join(work, 'case-'))
  const upload = join(dir, 'out')
  mkdirSync(upload, { recursive: true })
  const reporter = new RedactedReporter({ uploadDir: upload })
  reporter.onBegin({ rootDir: dir, workers: 1, projects: [{ outputDir: dir, name: 'chromium' }] } as unknown as FullConfig)
  reporter.onTestEnd(fakeTest('通过的用例'), {
    status: 'passed',
    duration: 10,
    retry: 0,
    attachments: [],
  } as unknown as TestResult)
  reporter.onEnd({ status: 'passed' } as unknown as FullResult)

  const diagnostics = JSON.parse(readFileSync(join(upload, 'diagnostics.json'), 'utf-8'))
  expect(diagnostics.total).toBe(1)
  expect(diagnostics.failures).toEqual([])
  expect(readdirSync(upload)).toEqual(['diagnostics.json'])
})

test('解析不出产物目录时明确报错，而不是写到不确定的位置', () => {
  const reporter = new RedactedReporter()
  expect(() =>
    reporter.onBegin({ rootDir: '', workers: 1, projects: [] } as unknown as FullConfig),
  ).toThrow(/绝对路径/)
})
