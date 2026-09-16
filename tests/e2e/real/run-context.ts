import { randomBytes } from 'node:crypto'
import { chmodSync, existsSync, mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { makeRedactor } from './redact'
import { base32Encode } from './totp'

/**
 * 运行上下文：一次运行一个文件、一个所有者，且所有者可被验证。
 *
 * 此前是单个共享的 `.current-run.json` 同时承担"指针"和"上下文"两个角色
 * （含口令与 TOTP 密钥），三种失败都踩得到：
 *
 * 1. 两个运行并发（真实套件与跨浏览器冒烟同时起，或上一次中断后残留文件）时，
 *    后写者覆盖前者：先启动的运行会读到别人的 runId 与凭据，账号、清理都错位；
 * 2. 本次 globalSetup 失败（后端不可达）时，globalTeardown 仍会看到残留文件并
 *    按它清理——删掉的是**上一次**运行的数据；
 * 3. 清理失败时 `finally` 仍删除上下文，恢复线索随之丢失。
 *
 * 现在的结构把三件事分开：
 *
 * - 上下文按运行分文件：`.runs/<runId>.json`，凭据只存在这里（0600，目录 0700，
 *   已 gitignore）；runId 与地址前缀一致（见 `runPrefix`）。
 * - `.current-run.json` 降级为**指针**：只有 runId、ownerPid、startedAt，不含凭据；
 *   读取时校验 ownerPid 是否属于当前进程（`process.pid` 或 `process.ppid`），
 *   别人的指针会被**拒绝并报错**，不会退化成"用别人的上下文继续跑"。
 * - globalSetup 另外把 runId 写进环境变量，worker 直接拿到本次运行。已实测：
 *   Playwright 的 globalSetup 与 globalTeardown 都在主进程执行，其 process.env
 *   变更会被 worker 继承，且 worker 的 process.ppid 就是主进程 pid——所以
 *   环境变量优先，指针只作后备，两者都要过所有权校验。
 *
 * 清理失败不删上下文：改写脱敏恢复记录 `.runs/<runId>.recovery.json`（只有 runId、
 * 前缀、时间、固定类别与脱敏后的失败文本，外加重跑命令；不含口令/密钥），原上下文文件
 * 保留供人工处置。失败文本**不原样落盘**：见 `classifyCleanupFailure`。
 */

/** 状态文件格式版本。读到别的版本一律报错，不做兼容猜测。 */
export const STATE_VERSION = 1

/**
 * runId 的字符集与后端一致：字母、数字、连字符，首字符为字母或数字，最长 64。
 * 与 `api/campus_market_api/users/management/commands/e2e_cleanup.py` 的
 * `RUN_ID_PATTERN` 是同一份约定——前缀是唯一的归属凭据，两边不能各写一套。
 */
export const RUN_ID_PATTERN = /^[a-z0-9][a-z0-9-]{0,63}$/

/** 凭据文件与目录的权限：只有属主可读写/进入。 */
const SECRET_FILE_MODE = 0o600
const RUN_DIR_MODE = 0o700

export const TOTP_PERIOD_MS = 30_000
/** 提交时距窗口两端各留出的余量，避免"生成在 N、校验在 N+1"。 */
export const TOTP_MIN_SLACK_MS = 3_000

export interface RunState {
  version: number
  runId: string
  /** 写这个文件的进程（Playwright 主进程）；用来判断"是不是我的运行"。 */
  ownerPid: number
  startedAt: string
  opsEmail: string
  opsPassword: string
  opsTotpSecret: string
  /** 本运行已提交过的最后一个 TOTP 时间步，见 `nextUsableStep`。 */
  lastTotpStep: number | null
}

/** 指针：不含凭据，只回答"当前这次运行是谁"。 */
export interface RunPointer {
  version: number
  runId: string
  ownerPid: number
  startedAt: string
}

export interface RunPaths {
  dir: string
  state: (runId: string) => string
  recovery: (runId: string) => string
  pointer: string
}

/** 运行上下文相关的错误；与断言失败区分开，便于读出"是所有权问题"。 */
export class RunContextError extends Error {}

/**
 * 后端把 runId 编码进地址：`-` 换成 `_`。
 *
 * 这里是同一份约定的前端副本。原样使用连字符会让 run `a` 的前缀 `e2e-a-` 命中
 * run `a-b` 的账号（`e2e-a-b-...`），"精确归属"就不成立；编码后 runId 段内不再
 * 出现连字符，前缀里那个 `-` 因此是唯一的，前缀匹配等价于 runId 相等。
 * 后端侧有对应的显式证明与碰撞回归（`test_two_runs_prefixes_never_overlap`）。
 */
export function encodeRunId(runId: string): string {
  return runId.replace(/-/g, '_')
}

/** 本运行创建的所有账号邮箱的公共前缀，也是清理的唯一归属凭据。 */
export function runPrefix(runId: string): string {
  return `e2e-${encodeRunId(runId)}-`
}

/** 生成 runId：UTC 时间戳（小写）+ 随机后缀，形如 `20260914t201530-a1b2`。 */
export function newRunId(now: Date = new Date(), random: () => number = Math.random): string {
  const stamp = now.toISOString().replace(/[-:]/g, '').slice(0, 15).toLowerCase()
  const suffix = random().toString(36).slice(2, 6).padEnd(4, '0')
  return `${stamp}-${suffix}`
}

export function validateRunId(runId: string): string {
  if (!RUN_ID_PATTERN.test(runId)) {
    throw new RunContextError(
      `runId ${JSON.stringify(runId)} 不符合约定（小写字母/数字/连字符，首字符为字母或数字，最长 64）。`,
    )
  }
  return runId
}

export function runPaths(root: string): RunPaths {
  const dir = join(root, '.runs')
  return {
    dir,
    state: (runId: string) => join(dir, `${runId}.json`),
    recovery: (runId: string) => join(dir, `${runId}.recovery.json`),
    pointer: join(root, '.current-run.json'),
  }
}

/** 凭据文件一律 0600 落盘：`mode` 只对新建文件生效，所以再 chmod 一次。 */
function writeSecretFile(path: string, text: string): void {
  writeFileSync(path, text, { mode: SECRET_FILE_MODE })
  chmodSync(path, SECRET_FILE_MODE)
}

function readJson(path: string): unknown {
  try {
    return JSON.parse(readFileSync(path, 'utf-8'))
  } catch (error) {
    throw new RunContextError(`${path} 不是合法 JSON：${(error as Error).message}`)
  }
}

function asRecord(value: unknown, path: string): Record<string, unknown> {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) {
    throw new RunContextError(`${path} 的内容不是对象。`)
  }
  return value as Record<string, unknown>
}

/** 读并校验一份运行状态：版本、runId 约定、地址前缀一致性都要对得上。 */
export function readState(path: string): RunState {
  const raw = asRecord(readJson(path), path)
  if (raw.version !== STATE_VERSION) {
    throw new RunContextError(
      `${path} 的 version 是 ${String(raw.version)}，本工具只认 ${STATE_VERSION}。`,
    )
  }
  const state = raw as unknown as RunState
  validateRunId(state.runId)
  if (typeof state.ownerPid !== 'number' || !Number.isInteger(state.ownerPid)) {
    throw new RunContextError(`${path} 缺少 ownerPid，无法判断归属。`)
  }
  if (typeof state.opsEmail !== 'string' || !state.opsEmail.startsWith(runPrefix(state.runId))) {
    throw new RunContextError(
      `${path} 的运营账号地址与本运行前缀 ${runPrefix(state.runId)} 不一致。`,
    )
  }
  return state
}

export function readPointer(path: string): RunPointer | null {
  if (!existsSync(path)) {
    return null
  }
  const raw = asRecord(readJson(path), path)
  if (raw.version !== STATE_VERSION || typeof raw.runId !== 'string' || typeof raw.ownerPid !== 'number') {
    throw new RunContextError(`${path} 不是本工具写的指针（结构不符）。`)
  }
  return raw as unknown as RunPointer
}

/**
 * 这个进程是否有权处置某次运行。
 *
 * `process.pid` 覆盖 globalSetup/globalTeardown（都在主进程）；`process.ppid`
 * 覆盖 worker 里的测试文件（worker 由主进程 fork，见模块顶部实测）。两条都不满足
 * 说明这份上下文是别的进程写的。
 *
 * 残留风险如实记录：pid 被复用且恰好等于某个陈旧指针的 ownerPid 时，这里会误判为
 * 自己的运行。触发条件是"旧运行中断 + pid 回绕到同一个值 + 指针还在"，且处置动作
 * 仅限于删除该 runId 自己的前缀数据，因此按可接受风险处理，而不是加一层不可验证的
 * 猜测。
 */
export function isOwnedBy(ownerPid: number, pids: readonly number[]): boolean {
  return pids.includes(ownerPid)
}

export function selfPids(): number[] {
  return [process.pid, process.ppid]
}

function assertOwned(ownerPid: number, what: string): void {
  if (!isOwnedBy(ownerPid, selfPids())) {
    throw new RunContextError(
      `${what} 属于进程 ${ownerPid}，不是本进程（pid=${process.pid} ppid=${process.ppid}）。` +
        '拒绝在别人的运行上下文里继续操作：请等那个运行结束，或删掉 .runs/ 下属于它的文件后重跑。',
    )
  }
}

/** 开一次新运行：写上下文与指针，并把 runId 交给 worker（经环境变量）。 */
export function startRun(root: string, options: { now?: Date; random?: () => number } = {}): RunState {
  const paths = runPaths(root)
  mkdirSync(paths.dir, { recursive: true, mode: RUN_DIR_MODE })
  chmodSync(paths.dir, RUN_DIR_MODE)

  const runId = newRunId(options.now, options.random)
  validateRunId(runId)
  const state: RunState = {
    version: STATE_VERSION,
    runId,
    ownerPid: process.pid,
    startedAt: new Date().toISOString(),
    opsEmail: `${runPrefix(runId)}ops@example.invalid`,
    opsPassword: `E2e-Ops-${randomBytes(6).toString('hex')}!`,
    // 20 字节 → 恰好 32 个 base32 字符、无填充，与后端 `decode_secret` 接受的形状一致。
    opsTotpSecret: base32Encode(randomBytes(20)),
    lastTotpStep: null,
  }
  writeSecretFile(paths.state(runId), JSON.stringify(state, null, 2))
  writeSecretFile(paths.pointer, JSON.stringify(pointerOf(state), null, 2))
  process.env.E2E_RUN_ID = runId
  return state
}

export function pointerOf(state: RunState): RunPointer {
  return {
    version: state.version,
    runId: state.runId,
    ownerPid: state.ownerPid,
    startedAt: state.startedAt,
  }
}

export interface OwnedRun {
  state: RunState
  path: string
  /** 上下文从哪里找到的：环境变量（首选）还是指针（后备）。 */
  source: 'env' | 'pointer'
}

/**
 * 遇到不属于本进程的运行上下文时怎么办。
 *
 * - `throw`（默认）：用于测试与清理路径——在别人的运行里继续操作是错误，必须喊出来，
 *   绝不能退化成"拿别人的凭据跑"。
 * - `skip`：用于收尾路径（globalTeardown）。上一次中断的运行留下指针是正常现象，
 *   这时正确的动作是"什么都不做"，而不是把一个已经失败的启动再裹上一层所有权报错。
 */
export type ForeignPolicy = 'throw' | 'skip'

/**
 * 解析"本次运行"，并证明它属于本进程。
 *
 * 环境变量优先：worker 由 globalSetup 间接设置，拿到的就是自己那次运行，
 * 不依赖指针这个共享文件。环境变量缺失时才看指针，且必须通过所有权校验——
 * 别人的指针是错误，不是后备。
 */
export function ownedRun(root: string, options: { foreign?: ForeignPolicy } = {}): OwnedRun | null {
  const foreign = options.foreign ?? 'throw'
  const paths = runPaths(root)

  const foreignRun = (ownerPid: number, what: string): null => {
    if (foreign === 'skip') {
      return null
    }
    assertOwned(ownerPid, what)
    return null // assertOwned 不会返回；这里只是让类型完整。
  }

  const fromEnv = process.env.E2E_RUN_ID
  if (fromEnv) {
    const path = paths.state(fromEnv)
    if (!existsSync(path)) {
      throw new RunContextError(
        `环境变量 E2E_RUN_ID=${fromEnv} 指向 ${path}，但该文件不存在：` +
          '运行上下文不完整，拒绝在未知上下文里操作真实后端。',
      )
    }
    const state = readState(path)
    if (!isOwnedBy(state.ownerPid, selfPids())) {
      return foreignRun(state.ownerPid, `上下文 ${path}`)
    }
    return { state, path, source: 'env' }
  }

  const pointer = readPointer(paths.pointer)
  if (!pointer) {
    return null
  }
  if (!isOwnedBy(pointer.ownerPid, selfPids())) {
    return foreignRun(pointer.ownerPid, `指针 ${paths.pointer}`)
  }
  const path = paths.state(pointer.runId)
  if (!existsSync(path)) {
    throw new RunContextError(
      `指针指向 ${pointer.runId}，但 ${path} 不存在：上下文已被清理或写入不完整。`,
    )
  }
  return { state: readState(path), path, source: 'pointer' }
}

/** 本次运行（不存在即报错）。测试与清理都经这里取上下文，不各自读文件。 */
export function currentState(root: string): RunState {
  const owned = ownedRun(root)
  if (!owned) {
    throw new RunContextError(
      '缺少运行上下文：globalSetup 未运行或未留下 .current-run.json。' +
        '拒绝在未知运行上下文中操作真实后端。',
    )
  }
  return owned.state
}

/** 就地更新本次运行的上下文（例如记账已用时间步）。 */
export function updateState(root: string, patch: Partial<RunState>): RunState {
  const owned = ownedRun(root)
  if (!owned) {
    throw new RunContextError('缺少运行上下文，无法更新。')
  }
  const next = { ...owned.state, ...patch }
  const text = JSON.stringify(next, null, 2)
  const tmp = `${owned.path}.tmp`
  writeSecretFile(tmp, text)
  renameSync(tmp, owned.path)
  return next
}

/** 记下这一步已提交，返回更新后的上下文。 */
export function markTotpStepUsed(root: string, step: number): RunState {
  return updateState(root, { lastTotpStep: step })
}

export function lastTotpStep(root: string): number | null {
  return currentState(root).lastTotpStep
}

/**
 * 运行正常结束：清掉上下文与指针。只有本进程的运行能被释放。
 *
 * 别人的上下文按"没什么可释放的"处理（`foreign: 'skip'`）：收尾动作不应该因为一个
 * 残留指针而报错——删掉不属于自己的东西才是真的错。
 */
export function releaseRun(root: string): void {
  const owned = ownedRun(root, { foreign: 'skip' })
  if (!owned) {
    return
  }
  rmSync(owned.path, { force: true })
  const paths = runPaths(root)
  const pointer = readPointer(paths.pointer)
  if (pointer && pointer.runId === owned.state.runId) {
    rmSync(paths.pointer, { force: true })
  }
  // 环境变量也要收回：留着它会让下一次 ownedRun() 指向一个已被删除的文件，
  // 把"运行已结束"误报成"上下文不完整"。
  delete process.env.E2E_RUN_ID
}

/**
 * 清理失败：保留脱敏恢复线索，并**不**删除上下文。
 *
 * 恢复记录里只有 runId、前缀、数据库名与重跑命令——没有口令、没有 TOTP 密钥、
 * 没有邮件 token。清理失败时上下文文件本身仍留在 0600 的 `.runs/` 下，
 * 但报告与终端的可见部分只引用恢复记录，避免把凭据带进日志。
 */
export function recordCleanupFailure(
  root: string,
  runId: string,
  detail: { failure: CleanupFailure; database?: string },
): string {
  const paths = runPaths(root)
  mkdirSync(paths.dir, { recursive: true, mode: RUN_DIR_MODE })
  const path = paths.recovery(runId)
  const record = {
    version: STATE_VERSION,
    runId,
    prefix: runPrefix(runId),
    failedAt: new Date().toISOString(),
    failure: {
      category: detail.failure.category,
      // 第二道：即便调用方忘了先脱敏，通用形状（链接参数、base32、DSN 口令、cookie、
      // 口令赋值）在这里也过一遍，并且截断——落盘的东西不接受任意长度的上游文本。
      message: makeRedactor()(detail.failure.message).slice(0, CLEANUP_FAILURE_MESSAGE_MAX),
    },
    database: detail.database ?? 'unknown',
    recovery: `E2E_RUN_ID=${runId} ./ops/e2e-backend.sh cleanup`,
    note:
      '本记录不含凭据：failure.category 来自固定集合，failure.message 已按规则脱敏并截断；' +
      '上下文文件 .runs/<runId>.json 保留，人工确认后可删除。',
  }
  writeSecretFile(path, JSON.stringify(record, null, 2))
  return path
}

/** `failure.message` 的长度上界。 */
export const CLEANUP_FAILURE_MESSAGE_MAX = 400

/**
 * 清理失败的固定类别。
 *
 * 类别是要被机器读的字段，所以它**只可能**取这几个值：上游随手写的字符串（甚至错误
 * 对象的 `name`）都不直接落盘。未知错误一律 `other`。
 */
export type CleanupFailureCategory = 'run-context' | 'backend-script' | 'timeout' | 'other'

/** 归类结果：固定类别 + 脱敏截断后的文本。 */
export interface CleanupFailure {
  category: CleanupFailureCategory
  message: string
}

/**
 * 把任意抛出物归成"固定类别 + 脱敏文本"。
 *
 * 这里**不能**原样落 `error.message`（ACCEPTANCE_SAMPLE_04 #2）：清理走的是
 * `ops/e2e-backend.sh cleanup`，它失败时的 stderr 里可能出现连接串（含口令）、
 * 账号地址或邮件链接的 `key`。所以文本先按本次运行的真实凭据精确替换，再套通用形状，
 * 最后截断；类别只从固定集合里取。
 *
 * 脱敏是**按规则**的，不是"证明无秘密"——真正有保证的是类别这一半：
 * 它不承载任何上游文本。
 */
export function classifyCleanupFailure(
  error: unknown,
  secrets: readonly string[] = [],
): CleanupFailure {
  const raw = error instanceof Error ? error.message : String(error)
  return {
    category: cleanupFailureCategory(error),
    message: makeRedactor(secrets)(raw).slice(0, CLEANUP_FAILURE_MESSAGE_MAX),
  }
}

function cleanupFailureCategory(error: unknown): CleanupFailureCategory {
  if (error instanceof RunContextError) return 'run-context'
  if (error && typeof error === 'object') {
    const { code, signal, status } = error as { code?: unknown; signal?: unknown; status?: unknown }
    // execFileSync 超时的形状：SIGTERM 且 code 为 ETIMEDOUT
    if (code === 'ETIMEDOUT' || signal === 'SIGTERM') return 'timeout'
    // 子进程非零退出：Node 在错误对象上带 status
    if (typeof status === 'number') return 'backend-script'
  }
  return 'other'
}

export interface StepPlan {
  /** 应当使用的时间步。 */
  step: number
  /** 提交前需要等待的毫秒数（0 表示现在就在合适位置）。 */
  waitMs: number
}

/**
 * 选一个"没用过、且提交时间充裕"的时间步。
 *
 * 三条约束都来自服务端，不是保守估计：
 *
 * - **重放保护**（allauth `TOTP._mark_code_used`）：一个码在同一 30s 窗口内第二次
 *   提交必被拒，所以本运行绝不能重复使用同一个时间步——`lastUsedStep` 记账就是为
 *   此，且写在运行上下文里，跨测试文件、跨 worker 重启都有效（不依赖模块状态）。
 * - **窗口下沿**：`MFA_TOTP_TOLERANCE=0`，码只落在服务端"当前"窗口才有效。生成后
 *   到服务端校验之间可能跨窗，所以要求距窗口起点至少 `TOTP_MIN_SLACK_MS`。
 * - **窗口上沿**：同理，距窗口终点不足 `TOTP_MIN_SLACK_MS` 时不再提交，直接改用下一
 *   个时间步——否则"生成在 N、校验在 N+1"必被拒，而这一次拒绝会记进账号的失败预算。
 *
 * 于是每一次提交都是"服务端此刻应当接受的码"：可避免的失败被消除，剩下的失败才是
 * 真的失败。重试上限保持有界（见 admin.ts），不放宽任何校验。
 */
export function nextUsableStep(
  nowMs: number,
  lastUsedStep: number | null,
  options: { slackMs?: number } = {},
): StepPlan {
  const slack = options.slackMs ?? TOTP_MIN_SLACK_MS
  if (slack * 2 >= TOTP_PERIOD_MS) {
    throw new RunContextError(
      `slack ${slack}ms 不小于半个周期（${TOTP_PERIOD_MS / 2}ms），任何时间步都不安全。`,
    )
  }
  const currentStep = Math.floor(nowMs / TOTP_PERIOD_MS)
  // 下一个可用步：既不能是已经用过的，也不能早于当前步。
  const firstStep = lastUsedStep === null ? currentStep : Math.max(currentStep, lastUsedStep + 1)

  let step = firstStep
  for (let attempt = 0; attempt < 2; attempt++) {
    const start = step * TOTP_PERIOD_MS
    const earliest = Math.max(nowMs, start + slack)
    const latest = start + TOTP_PERIOD_MS - slack
    if (earliest <= latest) {
      return { step, waitMs: earliest - nowMs }
    }
    // 只有一种情况会走到这里：当前步已经离终点不足 slack。改用下一步。
    step += 1
  }
  throw new RunContextError(`无法为 ${nowMs} 找到可用的 TOTP 时间步。`)
}
