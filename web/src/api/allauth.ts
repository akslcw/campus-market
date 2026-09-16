import { apiFetch, isAllauthPath } from './client'
import type { AllauthBody, AllauthFlow, AllauthUser, SessionData } from './types'

/**
 * allauth headless (browser) 适配。依据 docs/AUTH_API_REVIEW.md 与
 * api/ 实测响应语义（BACKEND_LONG_TASK_REPORT §5.1）映射。
 *
 * 关键约定（不要凭常识改回）：
 * - 重置密码：GET 用 X-Password-Reset-Key header 仅校验；POST body 才提交 {key,password}。
 * - 验证邮箱：GET header x-email-verification-key 仅校验；POST body {key} 提交。
 * - **401 不等于失败**：注册（验证强制）、验证成功、重置成功都返回 401 且
 *   不建立会话（LOGIN_ON_EMAIL_CONFIRMATION=False）；登出时未认证也是 401。
 *   这些用 toleratedStatuses 放行，由 meta.is_authenticated / data.flows 判状态。
 * - **400 才是输入错误**：字段/密码问题走 ApiError.allauthErrors（fieldMessage）。
 */

const BASE = '/_allauth/browser/v1'

export interface SessionResult {
  authenticated: boolean
  user: AllauthUser | null
  flows: AllauthFlow[]
}

function normalizeAuth(body: AllauthBody<SessionData & Record<string, unknown>>): SessionResult {
  const data = body.data ?? ({} as SessionData & Record<string, unknown>)
  const user = (data.user as AllauthUser | undefined) ?? null
  const flows = Array.isArray((data as { flows?: AllauthFlow[] }).flows) ? (data as { flows?: AllauthFlow[] }).flows! : []
  return { authenticated: body.meta?.is_authenticated === true, user, flows }
}

/** 会返回“流程性 401”的端点统一容忍该状态码；400 等仍抛 ApiError。 */
const FLOW_401 = [401]

export const allauthApi = {
  async getConfig() {
    return apiFetch<AllauthBody<{ account: Record<string, unknown> }>>(`${BASE}/config`)
  },

  async getSession(): Promise<SessionResult> {
    const body = await apiFetch<AllauthBody<SessionData & Record<string, unknown>>>(`${BASE}/auth/session`)
    return normalizeAuth(body)
  },

  async signup(email: string, password: string): Promise<SessionResult> {
    const body = await apiFetch<AllauthBody<SessionData & Record<string, unknown>>>(`${BASE}/auth/signup`, {
      method: 'POST',
      body: { email, password },
      // 注册成功且验证强制时为 401 + flows[verify_email pending]，不是失败。
      toleratedStatuses: FLOW_401,
    })
    return normalizeAuth(body)
  },

  async login(email: string, password: string): Promise<SessionResult> {
    const body = await apiFetch<AllauthBody<SessionData & Record<string, unknown>>>(`${BASE}/auth/login`, {
      method: 'POST',
      body: { email, password },
      // 401 = 未认证（如邮箱未验证待办 flow），由调用方按 flows 分支。
      toleratedStatuses: FLOW_401,
    })
    return normalizeAuth(body)
  },

  async verifyEmailKey(key: string): Promise<AllauthBody<{ email: string; user: AllauthUser }>> {
    return apiFetch(`${BASE}/auth/email/verify`, {
      headers: { 'x-email-verification-key': key },
    })
  },

  async submitEmailVerification(key: string): Promise<SessionResult> {
    const body = await apiFetch<AllauthBody<SessionData & Record<string, unknown>>>(`${BASE}/auth/email/verify`, {
      method: 'POST',
      body: { key },
      // 验证成功仍返回 401（不自动登录）；key 无效为 400 并照常抛出。
      toleratedStatuses: FLOW_401,
    })
    return normalizeAuth(body)
  },

  async resendEmailVerification(email: string): Promise<void> {
    // 登录状态下重发未验证邮箱：PUT account/email（link 模式）。
    // 注意：匿名/流程态下是否有 resend 取决于后端是否开启 email-verification-by-code。
    await apiFetch(`${BASE}/account/email`, {
      method: 'PUT',
      body: { email },
    })
  },

  async requestPasswordReset(email: string): Promise<void> {
    await apiFetch(`${BASE}/auth/password/request`, {
      method: 'POST',
      body: { email },
    })
  },

  async checkPasswordResetKey(key: string): Promise<AllauthBody<{ user: AllauthUser }>> {
    return apiFetch(`${BASE}/auth/password/reset`, {
      headers: { 'X-Password-Reset-Key': key },
    })
  },

  async submitPasswordReset(key: string, password: string): Promise<SessionResult> {
    const body = await apiFetch<AllauthBody<SessionData & Record<string, unknown>>>(`${BASE}/auth/password/reset`, {
      method: 'POST',
      body: { key, password },
      // 重置成功仍返回 401（不自动登录）；key/密码问题为 400 并照常抛出。
      toleratedStatuses: FLOW_401,
    })
    return normalizeAuth(body)
  },

  async logout(): Promise<void> {
    // 已登出/无会话时返回 401，属预期而非错误。
    await apiFetch(`${BASE}/auth/session`, { method: 'DELETE', toleratedStatuses: FLOW_401 })
  },
}

/** 供测试/调试：判断某路径是否 allauth 前缀。 */
export { isAllauthPath }
