import { apiFetch } from './client'
import type { AppSession } from './types'

/**
 * 自有会话引导端点：GET /api/v1/session/
 * 始终 200（匿名返回 {user: null, csrfToken}），并下发 csrftoken cookie。
 * email_verified / state 以此端点的真实字段为准，不得从“已登录”推断。
 */
export const sessionApi = {
  getSession() {
    return apiFetch<AppSession>('/api/v1/session/')
  },
}
