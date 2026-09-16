import { cleanupRunData } from './helpers'
import {
  type CleanupFailure,
  classifyCleanupFailure,
  ownedRun,
  recordCleanupFailure,
  releaseRun,
} from './run-context'

/**
 * 收尾逻辑本身（不含 Playwright 钩子），单独一个文件是为了能被直接测到：
 * `global-teardown.ts` 只是把 `RUN_ROOT` 传进来，别无逻辑。
 */

export interface TeardownDeps {
  /** 清理本次运行的数据；默认走 `./ops/e2e-backend.sh cleanup`（按前缀精确删除）。 */
  cleanup?: () => void
  /** 记录清理失败；默认写脱敏恢复记录。注入点只为测试。 */
  recordFailure?: (runId: string, failure: CleanupFailure) => string
  release?: (root: string) => void
}

/**
 * 只清理**本次运行**精确归属的数据（`e2e-<编码后的 runId>-` 前缀）。
 *
 * 三种情况分别处理（ACCEPTANCE_SAMPLE_03 #3）：
 *
 * 1. 本进程没有自己的运行（globalSetup 在写状态前就失败，例如后端不可达）——直接返回。
 *    这里**不会**把残留的 `.current-run.json` 当作自己的：`foreign: 'skip'` 让别人的
 *    指针变成"没什么可清理的"，而不是"按它清理"或"报一个所有权错误"。这正是此前
 *    "启动失败却删掉上一次运行数据"的入口。
 * 2. 清理成功——释放上下文与指针（只释放本进程的那一份）。
 * 3. 清理失败——**不删上下文**，改写一份脱敏恢复记录（固定类别 + 脱敏截断后的失败文本 +
 *    重跑命令，没有口令与 TOTP 密钥），把线索留在 `.runs/` 下而不是随 `finally` 一起丢掉；
 *    失败照原样抛出，让 CI 看到非零退出。
 *
 * 第 3 条的失败文本**不原样落 `error.message`**（ACCEPTANCE_SAMPLE_04 #2）：清理跑的是
 * `ops/e2e-backend.sh cleanup`，它的 stderr 里可能出现连接串、账号地址或邮件链接的
 * `key`。所以先归类（固定集合）再脱敏（本次运行的真实凭据 + 通用形状）再截断，见
 * `classifyCleanupFailure`。
 */
export function teardownRun(root: string, deps: TeardownDeps = {}): void {
  const cleanup = deps.cleanup ?? cleanupRunData
  const recordFailure =
    deps.recordFailure ??
    ((runId: string, failure: CleanupFailure) => recordCleanupFailure(root, runId, { failure }))
  const release = deps.release ?? releaseRun

  const owned = ownedRun(root, { foreign: 'skip' })
  if (!owned) {
    return
  }
  try {
    cleanup()
  } catch (error) {
    const { opsPassword, opsTotpSecret, opsEmail, runId } = owned.state
    const failure = classifyCleanupFailure(error, [opsPassword, opsTotpSecret, opsEmail, runId])
    const path = recordFailure(runId, failure)
    throw new Error(
      `本运行数据清理失败（类别：${failure.category}），未删除运行上下文。恢复线索：${path}；` +
        `重跑：E2E_RUN_ID=${runId} ./ops/e2e-backend.sh cleanup`,
    )
  }
  release(root)
}
