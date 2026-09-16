import { BACKEND_URL, MAILPIT_API, RUN_ROOT, createRunOpsUser } from './helpers'
import { startRun } from './run-context'

/**
 * 真实联调前置：先确认隔离 E2E 栈真的可用，再开一次新运行并预置它的运营账号。
 *
 * 顺序是刻意的（ACCEPTANCE_SAMPLE_03 #3）：**依赖校验在写任何运行状态之前**。
 * 后端不可达时这里直接抛出，`.runs/` 下不会留下本次运行的任何东西，globalTeardown
 * 因此找不到属于本进程的运行，什么都不会清理——尤其不会去清理上一次中断运行留下的
 * 数据（那正是把"启动失败"变成"删错数据"的路径）。
 *
 * 缺依赖明确失败，不静默跳过、不退回 fixture。
 */
export default async function globalSetup() {
  const checks: Array<[string, string]> = [
    ['e2e backend /health/ready/', `${BACKEND_URL}/health/ready/`],
    ['e2e mailpit api', `${MAILPIT_API}/messages?limit=1`],
  ]
  for (const [name, url] of checks) {
    let res: Response
    try {
      res = await fetch(url)
    } catch (err) {
      throw new Error(`真实联调前置校验失败：${name} 不可达（${url}）：${String(err)}`)
    }
    if (!res.ok) throw new Error(`真实联调前置校验失败：${name} 返回 HTTP ${res.status}（${url}）`)
  }

  startRun(RUN_ROOT)
  createRunOpsUser()
}
