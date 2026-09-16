import { mkdirSync, statSync, writeFileSync } from 'node:fs'
import { isAbsolute, join, resolve } from 'node:path'
import type {
  FullConfig,
  FullResult,
  Reporter,
  TestCase,
  TestResult,
} from '@playwright/test/reporter'
import { RUN_ROOT } from './helpers'
import { makeRedactor } from './redact'
import { ownedRun } from './run-context'

/**
 * 真实联调诊断产物：**白名单采集**，只写"经过处理、可以公开"的东西。
 *
 * 起因（ACCEPTANCE_SAMPLE_03 #4）：CI 工作流声称"失败时上传 trace"，但配置里 trace
 * 从未开启，等于没有诊断产物；而真正打开 trace 又会把网络正文（含验证邮件链接里的
 * `key`，等同一次登录能力）与页面快照一起传上去。所以这里的做法是：
 *
 * - **收集**：失败/不稳定用例的标题、状态、耗时、重试次数、**脱敏后的错误文本**，
 *   以及**附件的名字与类型**（"现场有什么"是透明的，内容不搬）。
 * - **不收集**：trace、video、`error-context.md`（页面 HTML 快照）、worker 的
 *   stdout/stderr（可能被应用日志带出凭据）。清单与原因写进 `diagnostics.json`，
 *   让"产物里有什么/没什么"是可查的，而不是靠工作流里的一句承诺。
 * - **失败截图也不再自动上传**（ACCEPTANCE_SAMPLE_04 #1）：此前这里原样
 *   `copyFileSync` 了 `image/png`，却在报告里写成"截图已脱敏"——那是**说错了**：PNG 的
 *   像素没有任何处理，而失败页面完全可能把邮件链接/`token` 渲染在正文里（reporter 能
 *   按规则改写文本，但没有任何办法**证明**一张位图不含凭据）。既不能证明，就不上传：
 *   截图仍由 Playwright 写在 `web/test-results/` 下供本地排查，但它**不出机器**——
 *   CI 只上传 `<outputDir>/upload/`，而这个目录里只有 `diagnostics.json`。
 *
 * 产物落在 `<outputDir>/upload/`，CI 只上传这个目录。
 *
 * 产物里**只有**运行的 runId/前缀（不是凭据）与上面的清单；每次 MFA 登录用掉的时间步由
 * `admin.ts` 打一行 `[totp] …用掉时间步 N…` 到日志（实测两次登录为两个不同的步）。这里
 * 刻意不重复记录它：`onBegin` 在读上下文时测试还没跑，字段只会是 null，与其留一个读起来
 * 像"这次没用过时间步"的空值，不如不写。
 */
export default class RedactedReporter implements Reporter {
  private readonly uploadDir: string
  /** 落盘目录，`onBegin` 时按 `config.outputDir` 解析出来。 */
  private resolvedUploadDir = ''
  private readonly failures: Array<Record<string, unknown>> = []
  private total = 0
  private startedAt = new Date().toISOString()
  private runInfo: Record<string, unknown> | null = null
  private configInfo: Record<string, unknown> = {}
  private redactor = makeRedactor()

  constructor(options: { uploadDir?: string } = {}) {
    this.uploadDir = options.uploadDir ? resolve(options.uploadDir) : ''
  }

  onBegin(config: FullConfig): void {
    this.startedAt = new Date().toISOString()
    // `FullConfig` 上没有 `outputDir`（实测 undefined，写到 undefined 会抛
    // TypeError 并且把 diagnostics.json 落到 cwd）；目录挂在项目上。
    const projectDir = config.projects[0]?.outputDir ?? join(config.rootDir, 'test-results')
    const dir = this.uploadDir || join(projectDir, 'upload')
    // 相对路径会落到 cwd（实测 `outputDir` 缺失时就是如此），产物位置必须可预期。
    if (!isAbsolute(dir)) {
      throw new Error(`诊断产物目录不是绝对路径（${dir}），拒绝写到不确定的位置。`)
    }
    mkdirSync(dir, { recursive: true })
    this.resolvedUploadDir = dir

    this.configInfo = {
      workers: config.workers,
      retries: config.projects[0]?.retries ?? 0,
      projects: config.projects.map((p) => p.name || 'default'),
      // 与 playwright.real.config.ts 里显式关闭 trace/video 的取值对齐：写进产物，
      // 免得报告与配置各说各话。
      trace: 'off',
      video: 'off',
      // 截图仍然拍，但只落在本机 web/test-results/ 下供人工排查，**不进产物、不上传**。
      // 写成一句话而不是 `only-on-failure`，是因为后者读起来像"产物里有截图"。
      screenshot: 'only-on-failure（仅本地，不上传）',
    }

    // 运行上下文可能已不可读（例如收尾已被人工清理）：读不到就不写 runId，
    // 但绝不因此让报告失败——诊断产物是辅助，不是门禁。
    try {
      const owned = ownedRun(RUN_ROOT, { foreign: 'skip' })
      if (owned) {
        const { runId, opsEmail, opsPassword, opsTotpSecret } = owned.state
        this.redactor = makeRedactor([opsPassword, opsTotpSecret, opsEmail, runId])
        this.runInfo = { runId, prefix: `e2e-${runId.replace(/-/g, '_')}-` }
      }
    } catch {
      this.runInfo = null
    }
  }

  onTestEnd(test: TestCase, result: TestResult): void {
    this.total += 1
    if (result.status === 'passed' || result.status === 'skipped') {
      return
    }
    const entry: Record<string, unknown> = {
      title: test.title,
      file: test.location.file.split('/').slice(-2).join('/'),
      project: test.parent.project()?.name ?? '',
      status: result.status,
      durationMs: result.duration,
      retries: result.retry,
      error: result.error?.message ? this.redactor(result.error.message).slice(0, 4000) : null,
      // 附件的**名字与类型**列出来（"现场有什么"透明），内容一律不进白名单目录：
      // 唯一被搬过的是原样 PNG，而它已被取消（见文件头说明）。
      attachments: result.attachments.map((a) => `${a.name} (${a.contentType})`),
    }
    this.failures.push(entry)
  }

  onEnd(result: FullResult): void {
    const diagnostics = {
      tool: 'tests/e2e/real/redacted-reporter.ts',
      version: 1,
      startedAt: this.startedAt,
      finishedAt: new Date().toISOString(),
      status: result.status,
      run: this.runInfo,
      config: this.configInfo,
      total: this.total,
      failures: this.failures,
      artifacts: ['diagnostics.json'],
      notCollected: [
        { what: 'playwright trace', why: 'trace 含完整网络正文（含验证邮件 key），可重放登录' },
        { what: 'video', why: '录屏等于把整段会话内容带出环境' },
        { what: 'error-context.md', why: '页面 HTML 快照，可能含 token 与表单值' },
        { what: 'worker stdout/stderr', why: '应用日志可能带出凭据，未做逐行审计前不采集' },
        {
          what: '失败截图 (image/png)',
          why:
            '原样像素无法证明不含凭据（失败页面可能把邮件链接/token 渲染在正文里），' +
            '所以不自动上传；截图仍在本地 web/test-results/ 下，供人在本机排查',
        },
      ],
      note:
        '错误文本按规则脱敏后落盘；本目录是白名单产物，可直接作为 CI artifact 上传。' +
        '目录里只有本文件——没有任何截图。未收集项见 notCollected。',
    }
    const path = join(this.resolvedUploadDir, 'diagnostics.json')
    writeFileSync(path, JSON.stringify(diagnostics, null, 2), 'utf-8')
    const size = statSync(path).size
    // 只打印一行结论：终端的可见输出同样不承载凭据。
    process.stdout.write(
      `[redacted-reporter] 诊断产物：${this.resolvedUploadDir}（仅 diagnostics.json，${size} 字节）；` +
        'trace/video/页面快照/失败截图均未采集。\n',
    )
  }
}
