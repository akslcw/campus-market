import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'
import { teardownRun } from './run-teardown'
import {
  RunContextError,
  TOTP_MIN_SLACK_MS,
  TOTP_PERIOD_MS,
  currentState,
  encodeRunId,
  isOwnedBy,
  lastTotpStep,
  markTotpStepUsed,
  newRunId,
  nextUsableStep,
  ownedRun,
  readState,
  runPaths,
  runPrefix,
  startRun,
  validateRunId,
} from './run-context'
import { base32Decode, base32Encode, totpCode } from './totp'

/**
 * 运行上下文的定向证据（ACCEPTANCE_SAMPLE_03 #2/#3，不需要后端）：
 *
 * - 前缀归属：编码后 runId 段内不再有连字符，`e2e-a-` 命中不了 `e2e-a-b-`；
 * - 所有权：别人的上下文是错误（测试路径）或"无事可做"（收尾路径），唯独不是"接着用"；
 * - 启动失败不清理旧运行；清理失败保留脱敏恢复线索（固定类别 + 脱敏文本，假凭据回归）、
 *   不删上下文；
 * - TOTP：生成端对得上 RFC 6238 官方向量，时间步挑选对得上服务端的重放保护与零容差。
 *
 * 全程只动 `mkdtemp` 出来的临时目录，不触碰 tests/e2e/real/.runs/ 与真实栈的数据。
 */

let base: string
let originalEnv: string | undefined

/** 每个用例一个空根目录，互不干扰。 */
function freshRoot(): string {
  return mkdtempSync(join(base, 'case-'))
}

/** 手写一份"别人的运行"：状态 + 指针都归 ownerPid，而不是本进程。 */
function writeForeignRun(root: string, runId: string, ownerPid = 0): void {
  const paths = runPaths(root)
  mkdirSync(paths.dir, { recursive: true, mode: 0o700 })
  const state = {
    version: 1,
    runId,
    ownerPid,
    startedAt: new Date().toISOString(),
    opsEmail: `${runPrefix(runId)}ops@example.invalid`,
    opsPassword: 'E2e-Foreign-Passw0rd!',
    opsTotpSecret: base32Encode(Buffer.from('foreign-secret-20byt')),
    lastTotpStep: null,
  }
  writeFileSync(paths.state(runId), JSON.stringify(state, null, 2))
  writeFileSync(
    paths.pointer,
    JSON.stringify({ version: 1, runId, ownerPid, startedAt: state.startedAt }, null, 2),
  )
}

test.beforeAll(() => {
  base = mkdtempSync(join(tmpdir(), 'campus-market-run-context-'))
})

test.afterAll(() => {
  rmSync(base, { recursive: true, force: true })
})

test.beforeEach(() => {
  originalEnv = process.env.E2E_RUN_ID
  delete process.env.E2E_RUN_ID
})

test.afterEach(() => {
  if (originalEnv === undefined) {
    delete process.env.E2E_RUN_ID
  } else {
    process.env.E2E_RUN_ID = originalEnv
  }
})

test.describe('前缀归属', () => {
  test('两个运行的前缀永不互相命中', () => {
    const runIds = ['a', 'a-b', 'a-b-c', 'ab', 'a1', 'b', '20260913t101500-8f3a']
    const addresses: Record<string, string> = {}
    for (const runId of runIds) addresses[runId] = `${runPrefix(runId)}ops@example.invalid`

    for (const owner of runIds) {
      expect(addresses[owner].startsWith(runPrefix(owner))).toBe(true)
      for (const other of runIds) {
        if (other !== owner) {
          expect(
            addresses[other].startsWith(runPrefix(owner)),
            `${other} 的地址不应落在 ${owner} 的前缀里`,
          ).toBe(false)
        }
      }
    }
  })

  test('未编码的旧形式正是碰撞的那一种', () => {
    // 旧行为：runId 原样进地址，于是 run a 的前缀 `e2e-a-` 命中 run a-b 的账号
    expect('e2e-a-b-ops@example.invalid'.startsWith('e2e-a-')).toBe(true)
    // 新行为：run a-b 的账号是编码后的地址，不落在 run a 的前缀里
    expect(runPrefix('a-b')).toBe('e2e-a_b-')
    expect(`${runPrefix('a-b')}ops@example.invalid`).toBe('e2e-a_b-ops@example.invalid')
    expect(`${runPrefix('a-b')}ops@example.invalid`.startsWith(runPrefix('a'))).toBe(false)
    // runId 不含 `_`，所以编码是单射：编码后的段之间不可能互为前缀
    expect(encodeRunId('a-b-c')).toBe('a_b_c')
    for (const runId of ['a', 'a-b', 'b-c', 'ab']) {
      expect(encodeRunId(runId).includes('-')).toBe(false)
    }
  })

  test('runId 约定与本进程身份判断的边界', () => {
    expect(newRunId(new Date('2026-09-14T20:15:30Z'), () => 0.5)).toMatch(/^20260914t201530-[a-z0-9]{1,4}$/)
    expect(validateRunId('a-b')).toBe('a-b')
    for (const bad of ['', '-a', 'A', 'a_b', 'a.b', 'a b', 'x'.repeat(65)]) {
      expect(() => validateRunId(bad), `${JSON.stringify(bad)} 应被拒绝`).toThrow(RunContextError)
    }
    // 0 不是任何进程的 pid：用来表示"别人的运行"
    expect(isOwnedBy(0, [process.pid, process.ppid])).toBe(false)
  })
})

test.describe('运行上下文与所有权', () => {
  test('上下文按运行分文件、权限收紧、指针不含凭据', () => {
    const root = freshRoot()
    const state = startRun(root)
    const paths = runPaths(root)

    expect(process.env.E2E_RUN_ID).toBe(state.runId)
    expect(statSync(paths.state(state.runId)).mode & 0o777).toBe(0o600)
    expect(statSync(paths.pointer).mode & 0o777).toBe(0o600)
    expect(statSync(paths.dir).mode & 0o777).toBe(0o700)

    const pointerText = readFileSync(paths.pointer, 'utf-8')
    expect(pointerText).not.toContain(state.opsPassword)
    expect(pointerText).not.toContain(state.opsTotpSecret)
    expect(JSON.parse(pointerText)).toEqual({
      version: 1,
      runId: state.runId,
      ownerPid: process.pid,
      startedAt: state.startedAt,
    })

    expect(readState(paths.state(state.runId)).runId).toBe(state.runId)
    expect(currentState(root).opsEmail).toBe(`${runPrefix(state.runId)}ops@example.invalid`)
    expect(ownedRun(root)?.source).toBe('env')
  })

  test('别人的指针：测试路径报错，收尾路径什么都不做', () => {
    const root = freshRoot()
    writeForeignRun(root, '20260913t101500-8f3a')
    delete process.env.E2E_RUN_ID

    expect(() => ownedRun(root)).toThrow(RunContextError)
    expect(() => currentState(root)).toThrow(/属于进程/)
    // 收尾路径：上一次中断的运行留下指针是正常现象，不是"按它清理"的理由
    expect(ownedRun(root, { foreign: 'skip' })).toBeNull()
  })

  test('环境变量指向别人的上下文同样被拒绝', () => {
    const root = freshRoot()
    writeForeignRun(root, '20260913t101500-8f3a')
    process.env.E2E_RUN_ID = '20260913t101500-8f3a'

    expect(() => ownedRun(root)).toThrow(RunContextError)
    expect(ownedRun(root, { foreign: 'skip' })).toBeNull()

    // 环境变量指向一个不存在的文件：上下文不完整，明确失败而不是当没有
    process.env.E2E_RUN_ID = '20260914t000000-dead'
    expect(() => ownedRun(root)).toThrow(/不存在/)
  })

  test('记账的时间步跨进程可见（写在上下文里，不靠模块状态）', () => {
    const root = freshRoot()
    startRun(root)
    expect(lastTotpStep(root)).toBeNull()
    markTotpStepUsed(root, 57750000)
    expect(lastTotpStep(root)).toBe(57750000)
    expect(JSON.parse(readFileSync(runPaths(root).pointer, 'utf-8')).runId).toBe(
      process.env.E2E_RUN_ID,
    )
    // 指针始终不含凭据（记账更新走的是上下文文件）
    expect(readFileSync(runPaths(root).pointer, 'utf-8')).not.toContain('opsTotpSecret')
  })
})

test.describe('收尾：启动失败与清理失败', () => {
  test('启动失败不清理旧运行：别人的上下文原封不动', () => {
    const root = freshRoot()
    writeForeignRun(root, '20260913t101500-8f3a')
    const paths = runPaths(root)
    let cleanupCalls = 0

    // globalSetup 在写状态前就失败时，收尾看到的只有上一次残留的指针
    teardownRun(root, {
      cleanup: () => {
        cleanupCalls += 1
      },
    })

    expect(cleanupCalls).toBe(0)
    expect(existsSync(paths.state('20260913t101500-8f3a'))).toBe(true)
    expect(existsSync(paths.pointer)).toBe(true)
  })

  test('正常收尾：先按前缀清理，再释放本进程的上下文与指针', () => {
    const root = freshRoot()
    const state = startRun(root)
    const paths = runPaths(root)
    const calls: string[] = []

    teardownRun(root, {
      cleanup: () => calls.push('cleanup'),
      release: (r) => calls.push(`release:${r}`),
    })

    expect(calls).toEqual(['cleanup', `release:${root}`])
    expect(existsSync(paths.state(state.runId))).toBe(true) // 注入的 release 是替身，不动文件
  })

  test('清理失败：不删上下文，留下脱敏恢复线索，并照原样失败', () => {
    const root = freshRoot()
    const state = startRun(root)
    const paths = runPaths(root)

    let thrown: Error | null = null
    try {
      teardownRun(root, {
        cleanup: () => {
          throw new Error('数据库连接被拒绝')
        },
      })
    } catch (error) {
      thrown = error as Error
    }

    expect(thrown).not.toBeNull()
    const recovery = paths.recovery(state.runId)
    expect(thrown?.message).toContain(recovery)
    expect(thrown?.message).toContain(`E2E_RUN_ID=${state.runId} ./ops/e2e-backend.sh cleanup`)
    // 上下文必须还在：否则人工恢复的唯一凭据就随 finally 一起没了
    expect(existsSync(paths.state(state.runId))).toBe(true)

    const record = JSON.parse(readFileSync(recovery, 'utf-8'))
    expect(record.runId).toBe(state.runId)
    expect(record.prefix).toBe(runPrefix(state.runId))
    // 类别来自固定集合；识别不出的错误归 other，而不是把上游字符串当类别
    expect(record.failure.category).toBe('other')
    expect(record.failure.message).toBe('数据库连接被拒绝')
    expect(record.recovery).toBe(`E2E_RUN_ID=${state.runId} ./ops/e2e-backend.sh cleanup`)
    // 恢复记录是给日志和 CI 看的：里面不能有口令、TOTP 密钥
    const text = readFileSync(recovery, 'utf-8')
    expect(text).not.toContain(state.opsPassword)
    expect(text).not.toContain(state.opsTotpSecret)
    expect(text).not.toContain('example.invalid')
  })

  test('清理失败的文本不原样落盘：假凭据、邮件 key 与 DSN 口令都不进恢复记录', () => {
    const root = freshRoot()
    const state = startRun(root)
    const paths = runPaths(root)

    // 假凭据回归：让清理错误把本次运行的口令、TOTP 密钥、账号地址、邮件链接 key 与一条
    // 带口令的连接串全带出来——真实现场（ops/e2e-backend.sh cleanup 失败）里这些正是
    // 可能出现的东西。原样落 error.message 会把它们全写进恢复记录。
    const fakeKey = 'a1b2c3d4e5f60718293a4b5c6d7e8f90'
    const failure = new Error(
      'Command failed: ops/e2e-backend.sh cleanup\n' +
        `psql postgres://campus:${state.opsPassword}@127.0.0.1:55433/campus_e2e\n` +
        `operator ${state.opsEmail} device ${state.opsTotpSecret}\n` +
        `link https://127.0.0.1:5273/verify-email?key=${fakeKey}`,
    )
    // 子进程非零退出的形状（Node 在错误对象上带 status）
    Object.assign(failure, { status: 2 })

    let thrown: Error | null = null
    try {
      teardownRun(root, {
        cleanup: () => {
          throw failure
        },
      })
    } catch (error) {
      thrown = error as Error
    }

    // 抛出的信息里也只有固定类别，不带上游文本
    expect(thrown?.message).toContain('类别：backend-script')
    expect(thrown?.message).not.toContain(state.opsPassword)

    const text = readFileSync(paths.recovery(state.runId), 'utf-8')
    for (const secret of [state.opsPassword, state.opsTotpSecret, state.opsEmail, fakeKey]) {
      expect(text).not.toContain(secret)
    }
    const record = JSON.parse(text)
    expect(record.failure.category).toBe('backend-script')
    // 脱敏没有把诊断价值抹掉：剩下的文本仍看得懂是哪一步失败
    expect(record.failure.message).toContain('Command failed: ops/e2e-backend.sh cleanup')
    expect(record.failure.message).toContain('«redacted»')
    // 通用形状各自生效：链接 key 与 DSN 口令都被替换，但参数名与用户名保留
    expect(record.failure.message).toContain('key=«redacted»')
    expect(record.failure.message).toContain('postgres://campus:«redacted»@')
  })
})

test.describe('TOTP 生成端（RFC 6238 附录 B）', () => {
  const SEED_B32 = 'GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ'
  const VECTORS: Array<[number, string]> = [
    [59, '94287082'],
    [1111111109, '07081804'],
    [1111111111, '14050471'],
    [1234567890, '89005924'],
    [2000000000, '69279037'],
    [20000000000, '65353130'],
  ]

  test('base32 与官方向量的种子一致', () => {
    expect(base32Encode(Buffer.from('12345678901234567890'))).toBe(SEED_B32)
    expect(base32Decode(SEED_B32).toString()).toBe('12345678901234567890')
  })

  for (const [seconds, expected] of VECTORS) {
    test(`T=${seconds} → ${expected}`, () => {
      expect(totpCode(SEED_B32, seconds * 1000, 8)).toBe(expected)
    })
  }

  test('六位码是八位码的后六位（与服务端 6 位约定同一算法）', () => {
    for (const [seconds] of VECTORS) {
      const eight = totpCode(SEED_B32, seconds * 1000, 8)
      expect(eight.slice(-6)).toBe(totpCode(SEED_B32, seconds * 1000, 6))
    }
  })
})

test.describe('时间步挑选（重放保护 + 零容差）', () => {
  test('挑出的步既没用过、也不会在提交时越界', () => {
    const slack = TOTP_MIN_SLACK_MS
    for (let i = 0; i < 500; i++) {
      const now = 1_700_000_000_000 + i * 997 // 覆盖窗口内各个位置
      const plan = nextUsableStep(now, null, { slackMs: slack })
      const arrival = now + plan.waitMs
      const start = plan.step * TOTP_PERIOD_MS
      expect(arrival).toBeGreaterThanOrEqual(start + slack)
      expect(arrival).toBeLessThanOrEqual(start + TOTP_PERIOD_MS - slack)
      expect(plan.waitMs).toBeGreaterThanOrEqual(0)
    }
  })

  test('永远不会复用上一次用过的时间步', () => {
    let last: number | null = null
    let now = 1_700_000_000_000
    for (let i = 0; i < 50; i++) {
      const plan = nextUsableStep(now, last)
      if (last !== null) expect(plan.step).toBeGreaterThan(last)
      last = plan.step
      now += plan.waitMs + 1000
    }
  })

  test('贴到窗口上沿时改用下一步（而不是提交一个必被拒的码）', () => {
    const start = 1000 * TOTP_PERIOD_MS
    // `start + period - slack` 是最后可接受的提交时刻（边界含在内），再晚一步就换窗
    const boundary = start + TOTP_PERIOD_MS - TOTP_MIN_SLACK_MS
    expect(nextUsableStep(boundary, null).step).toBe(start / TOTP_PERIOD_MS)

    const plan = nextUsableStep(boundary + 1, null)
    expect(plan.step).toBe(start / TOTP_PERIOD_MS + 1)
    // 等到下一步起点之后留出一个 slack 的位置
    expect(boundary + 1 + plan.waitMs).toBe(start + TOTP_PERIOD_MS + TOTP_MIN_SLACK_MS)
  })

  test('贴到窗口下沿时先等到安全位置', () => {
    const start = 1000 * TOTP_PERIOD_MS
    const plan = nextUsableStep(start + 10, null)
    expect(plan.step).toBe(start / TOTP_PERIOD_MS)
    expect(plan.waitMs).toBe(TOTP_MIN_SLACK_MS - 10)
  })

  test('余量配置不合理时直接报错，而不是挑一个不安全的步', () => {
    expect(() => nextUsableStep(0, null, { slackMs: TOTP_PERIOD_MS / 2 })).toThrow(RunContextError)
  })
})
