import { computed, reactive, readonly } from 'vue'
import { allauthApi } from '@/api/allauth'
import { sessionApi } from '@/api/session'
import { ApiError } from '@/api/types'
import type { AllauthFlow, SessionUser } from '@/api/types'

/**
 * 会话状态中心（无 Pinia，用模块级单例 + composable）。
 * 关键安全边界（对齐 FRONTEND_DESIGN 6.1 与 ACCEPTANCE_SAMPLE_01 QA-04）：
 * - 进入私有页面前先确认会话，避免渲染上一个账号的残留数据。
 * - email_verified / state 只信自有端点 GET /api/v1/session/ 的真实字段，
 *   绝不从“已登录”推断（验证可被事后撤销；运营会话无需终端用户邮箱）。
 * - 登出/换账号：清空内存私有状态、触发已注册清理、代数递增使旧响应失效。
 * - refresh/login 检测用户身份变化，变化时同样执行私有清理。
 */

export type SessionStatus = 'unknown' | 'refreshing' | 'authenticated' | 'unauthenticated' | 'pending-verify'

interface SessionState {
  status: SessionStatus
  /** 自有端点的真实用户记录；未认证为 null。 */
  user: SessionUser | null
  /** allauth 流程信息（注册/登录返回的 pending flows）。 */
  flows: AllauthFlow[]
}

const state = reactive<SessionState>({
  status: 'unknown',
  user: null,
  flows: [],
})

/** 各模块注册的“登出/换账号清理”回调：关闭缓存、WS、轮询等。 */
const cleanupFns: Array<() => void> = []

export function registerPrivateCleanup(fn: () => void): () => void {
  cleanupFns.push(fn)
  return () => {
    const i = cleanupFns.indexOf(fn)
    if (i >= 0) cleanupFns.splice(i, 1)
  }
}

function runCleanup() {
  for (const fn of cleanupFns.slice()) {
    try {
      fn()
    } catch {
      /* 清理函数不应打断登出流程 */
    }
  }
}

/**
 * 会话代数：clear() 与身份变化时递增。异步操作开始前取快照，
 * 返回时若代数已变则丢弃结果，防止旧账号/旧会话的晚响应回写新状态。
 */
let generation = 0

export function sessionGeneration(): number {
  return generation
}

function detectPendingVerify(flows: AllauthFlow[]): boolean {
  return flows.some((f) => f.id === 'verify_email' && f.is_pending === true)
}

/** 以自有端点为准应用会话；身份变化时先执行私有清理。 */
function applyAppSession(user: SessionUser | null) {
  const prevId = state.user?.id ?? null
  const nextId = user?.id ?? null
  if (prevId !== null && nextId !== prevId) {
    // 换账号：清除旧账号的私有缓存/订阅，再应用新身份。
    runCleanup()
  }
  state.user = user
  state.flows = []
  state.status = user ? 'authenticated' : 'unauthenticated'
}

export function useSession() {
  /** 在途 refresh 去重：守卫与启动引导并发时共享同一次请求。 */
  let inflight: Promise<void> | null = null

  /** 实际拉取并应用自有端点会话；gen 变化时丢弃晚到响应。 */
  async function fetchAndApply(gen: number): Promise<void> {
    try {
      const r = await sessionApi.getSession()
      if (gen !== generation) return // 期间发生了登出/换号，丢弃晚到的旧响应
      applyAppSession(r.user)
    } catch (err) {
      if (gen !== generation) return
      // 网络/服务异常：保持 unknown，交由页面级错误态展示，不臆断为已登出。
      state.status = 'unknown'
      throw err
    }
  }

  /** 从自有端点拉取真实会话（含 email_verified/state/csrfToken）。 */
  async function refresh(): Promise<void> {
    if (inflight) return inflight
    state.status = 'refreshing'
    inflight = fetchAndApply(generation).finally(() => {
      inflight = null
    })
    return inflight
  }

  /**
   * allauth 流程返回后同步：已认证则拉真实会话，否则按 flows 标记待验证。
   * gen 在**发起请求时**捕获（不是响应返回时）：若期间发生登出/换号/清理，
   * 晚到的响应整体丢弃，不得把旧身份写回状态。
   */
  async function applyAuthResult(gen: number, r: { authenticated: boolean; flows: AllauthFlow[] }): Promise<void> {
    if (gen !== generation) return
    if (r.authenticated) {
      // 不复用可能在途的“登录前”refresh：那会拿回旧的匿名会话覆盖新登录态。
      await fetchAndApply(gen)
      return
    }
    if (gen !== generation) return
    state.user = null
    state.flows = r.flows
    state.status = detectPendingVerify(r.flows) ? 'pending-verify' : 'unauthenticated'
  }

  async function login(email: string, password: string): Promise<void> {
    const gen = generation
    const r = await allauthApi.login(email, password)
    await applyAuthResult(gen, r)
  }

  async function signup(email: string, password: string): Promise<void> {
    const gen = generation
    const r = await allauthApi.signup(email, password)
    await applyAuthResult(gen, r)
  }

  /**
   * 提交邮箱验证。成功响应是 401（不自动登录），仅表示验证完成；
   * 调用方据此展示成功并引导去登录。key 无效等错误仍抛 ApiError。
   */
  async function submitEmailVerification(key: string): Promise<void> {
    const gen = generation
    const r = await allauthApi.submitEmailVerification(key)
    await applyAuthResult(gen, r)
  }

  /** 提交密码重置。成功响应是 401（不自动登录）；错误仍抛 ApiError。 */
  async function submitPasswordReset(key: string, password: string): Promise<void> {
    const gen = generation
    const r = await allauthApi.submitPasswordReset(key, password)
    await applyAuthResult(gen, r)
  }

  /**
   * 登出。服务端请求失败时本地私有状态仍清理（安全优先），
   * 但错误必须抛给调用方：不得假称服务端会话已注销。
   */
  async function logout(): Promise<void> {
    let failure: ApiError | null = null
    try {
      await allauthApi.logout()
    } catch (err) {
      failure = err instanceof ApiError ? err : new ApiError({ kind: 'network', httpStatus: 0, message: String(err) })
    }
    clear()
    if (failure) throw failure
  }

  function clear(): void {
    generation++
    runCleanup()
    state.user = null
    state.flows = []
    state.status = 'unauthenticated'
  }

  const emailVerified = computed(() => state.user?.email_verified === true)
  /**
   * 交易资格：已认证 + 已验证邮箱 + 账号 ACTIVE。
   * staff 身份**不免除**邮箱验证（ACCEPTANCE_SAMPLE_02 #1）；管理员 MFA 引导是独立路径。
   */
  const canTrade = computed(
    () =>
      state.status === 'authenticated' &&
      state.user !== null &&
      state.user.state === 'ACTIVE' &&
      state.user.email_verified === true,
  )

  return {
    state: readonly(state) as Readonly<SessionState>,
    emailVerified,
    canTrade,
    refresh,
    login,
    signup,
    submitEmailVerification,
    submitPasswordReset,
    logout,
    clear,
  }
}
