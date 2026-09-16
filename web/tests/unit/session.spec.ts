import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { registerPrivateCleanup, useSession } from '@/stores/session'
import { ApiError } from '@/api/types'

/**
 * 会话存储行为（QA-02 / QA-04）：
 * - allauth 的“流程性 401”（注册成功待验证/验证成功/重置成功/登出）不视为失败；
 * - email_verified 只信 GET /api/v1/session/ 的真实字段，不从登录推断；
 * - 登出/换账号触发清理，且晚到的旧响应不得回写状态。
 */

interface Route {
  status: number
  body: unknown
}

function mockRouter(routes: Record<string, Route>) {
  const calls: Array<{ url: string; init?: RequestInit }> = []
  const fn = vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    const u = String(url)
    calls.push({ url: u, init })
    const key = Object.keys(routes).find((k) => u.startsWith(k))
    const route = key ? routes[key] : undefined
    const status = route?.status ?? 404
    const body = route?.body ?? { status: 404 }
    return {
      ok: status >= 200 && status < 300,
      status,
      text: async () => JSON.stringify(body),
    } as Response
  })
  vi.stubGlobal('fetch', fn)
  return calls
}

const VERIFIED_USER = {
  id: 7,
  email: 'a@example.com',
  nickname: '小明',
  is_staff: false,
  state: 'ACTIVE',
  email_verified: true,
}

beforeEach(() => {
  document.cookie = 'csrftoken=test-csrf; Path=/'
})

afterEach(() => {
  vi.unstubAllGlobals()
  useSession().clear()
  document.cookie = 'csrftoken=; expires=Thu, 01 Jan 1970 00:00:00 GMT'
})

describe('session store', () => {
  it('refresh 未认证：user 为 null，状态 unauthenticated', async () => {
    mockRouter({ '/api/v1/session/': { status: 200, body: { user: null, csrfToken: 'x' } } })
    const s = useSession()
    await s.refresh()
    expect(s.state.status).toBe('unauthenticated')
    expect(s.state.user).toBeNull()
    expect(s.emailVerified.value).toBe(false)
  })

  it('refresh 已认证但未验证：emailVerified 来自真实字段而非登录推断', async () => {
    mockRouter({
      '/api/v1/session/': {
        status: 200,
        body: { user: { ...VERIFIED_USER, email_verified: false }, csrfToken: 'x' },
      },
    })
    const s = useSession()
    await s.refresh()
    expect(s.state.status).toBe('authenticated')
    expect(s.emailVerified.value).toBe(false)
    expect(s.canTrade.value).toBe(false)
  })

  it('refresh 已认证已验证：canTrade 为真', async () => {
    mockRouter({ '/api/v1/session/': { status: 200, body: { user: VERIFIED_USER, csrfToken: 'x' } } })
    const s = useSession()
    await s.refresh()
    expect(s.state.status).toBe('authenticated')
    expect(s.emailVerified.value).toBe(true)
    expect(s.canTrade.value).toBe(true)
  })

  it('signup 返回 401 pending 不算失败：状态 pending-verify', async () => {
    mockRouter({
      '/_allauth/browser/v1/auth/signup': {
        status: 401,
        body: { status: 401, data: { flows: [{ id: 'verify_email', is_pending: true }] }, meta: { is_authenticated: false } },
      },
    })
    const s = useSession()
    await s.signup('new@example.com', 'pw-12345678')
    expect(s.state.status).toBe('pending-verify')
    expect(s.state.user).toBeNull()
  })

  it('signup 字段错误（400）仍抛 ApiError 并带字段消息', async () => {
    mockRouter({
      '/_allauth/browser/v1/auth/signup': {
        status: 400,
        body: { status: 400, errors: [{ code: 'email_taken', param: 'email', message: '该邮箱已被注册。' }] },
      },
    })
    const s = useSession()
    await expect(s.signup('dup@example.com', 'pw-12345678')).rejects.toMatchObject({
      kind: 'allauth',
      httpStatus: 400,
    })
  })

  it('login 成功（200）后拉取真实会话', async () => {
    mockRouter({
      '/_allauth/browser/v1/auth/login': {
        status: 200,
        body: { status: 200, data: { user: { id: 7, email: 'a@example.com' } }, meta: { is_authenticated: true } },
      },
      '/api/v1/session/': { status: 200, body: { user: VERIFIED_USER, csrfToken: 'x' } },
    })
    const s = useSession()
    await s.login('a@example.com', 'pw-12345678')
    expect(s.state.status).toBe('authenticated')
    expect(s.state.user?.nickname).toBe('小明')
    expect(s.emailVerified.value).toBe(true)
  })

  it('submitEmailVerification 成功（401 不登录）不抛错', async () => {
    mockRouter({
      '/_allauth/browser/v1/auth/email/verify': {
        status: 401,
        body: { status: 401, data: {}, meta: { is_authenticated: false } },
      },
    })
    const s = useSession()
    await expect(s.submitEmailVerification('some-key')).resolves.toBeUndefined()
    expect(s.state.status).toBe('unauthenticated')
  })

  it('logout 的 401 属预期，不抛错且清空状态', async () => {
    mockRouter({
      '/api/v1/session/': { status: 200, body: { user: VERIFIED_USER, csrfToken: 'x' } },
      '/_allauth/browser/v1/auth/session': { status: 401, body: { status: 401, data: {}, meta: { is_authenticated: false } } },
    })
    const s = useSession()
    await s.refresh()
    expect(s.state.status).toBe('authenticated')
    await s.logout()
    expect(s.state.status).toBe('unauthenticated')
    expect(s.state.user).toBeNull()
  })

  it('登出后晚到的 refresh 旧响应不得回写已清理的状态', async () => {
    let release!: (v: Response) => void
    const pending = new Promise<Response>((r) => (release = r))
    vi.stubGlobal(
      'fetch',
      vi.fn(() => pending),
    )
    const s = useSession()
    const p = s.refresh()
    s.clear() // 用户在响应返回前登出
    release({
      ok: true,
      status: 200,
      text: async () => JSON.stringify({ user: VERIFIED_USER, csrfToken: 'x' }),
    } as Response)
    await p
    expect(s.state.status).toBe('unauthenticated')
    expect(s.state.user).toBeNull()
  })

  it('换账号时触发已注册的私有清理', async () => {
    const cleanup = vi.fn()
    const unregister = registerPrivateCleanup(cleanup)
    const otherUser = { ...VERIFIED_USER, id: 9, email: 'b@example.com' }
    let current: unknown = VERIFIED_USER
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => ({
        ok: true,
        status: 200,
        text: async () => JSON.stringify({ user: current, csrfToken: 'x' }),
      })),
    )
    const s = useSession()
    await s.refresh()
    expect(s.state.user?.id).toBe(7)
    current = otherUser
    await s.refresh()
    expect(s.state.user?.id).toBe(9)
    expect(cleanup).toHaveBeenCalledTimes(1)
    unregister()
  })

  it('clear 触发清理回调', () => {
    const cleanup = vi.fn()
    const unregister = registerPrivateCleanup(cleanup)
    useSession().clear()
    expect(cleanup).toHaveBeenCalledTimes(1)
    unregister()
  })

  it('refresh 网络异常保持 unknown 并抛错，不臆断为已登出', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        throw new TypeError('network down')
      }),
    )
    const s = useSession()
    await expect(s.refresh()).rejects.toBeInstanceOf(ApiError)
    expect(s.state.status).toBe('unknown')
  })

  it('在途 login 于 logout 之后返回：不得恢复旧用户（发起时身份已失效）', async () => {
    let releaseLogin!: (v: Response) => void
    const loginPending = new Promise<Response>((r) => (releaseLogin = r))
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: RequestInfo | URL) => {
        if (String(url).includes('/auth/login')) return loginPending
        return {
          ok: true,
          status: 200,
          text: async () => JSON.stringify({ user: VERIFIED_USER, csrfToken: 'x' }),
        } as Response
      }),
    )
    const s = useSession()
    const p = s.login('a@example.com', 'pw-12345678')
    s.clear() // 用户在登录响应返回前登出/换号
    releaseLogin({
      ok: true,
      status: 200,
      text: async () =>
        JSON.stringify({ status: 200, data: { user: { id: 7, email: 'a@example.com' } }, meta: { is_authenticated: true } }),
    } as Response)
    await p
    expect(s.state.status).toBe('unauthenticated')
    expect(s.state.user).toBeNull()
  })

  it('logout 服务端失败：本地仍清理，但必须抛出错误诚实反馈', async () => {
    mockRouter({
      '/api/v1/session/': { status: 200, body: { user: VERIFIED_USER, csrfToken: 'x' } },
      '/_allauth/browser/v1/auth/session': { status: 500, body: { status: 500 } },
    })
    const s = useSession()
    await s.refresh()
    expect(s.state.status).toBe('authenticated')
    await expect(s.logout()).rejects.toBeInstanceOf(ApiError)
    // 本地私有状态已清理（不保留），但调用方拿到了失败信号
    expect(s.state.status).toBe('unauthenticated')
    expect(s.state.user).toBeNull()
  })

  it('staff 身份不免除邮箱验证：canTrade 只看 email_verified 与 state', async () => {
    mockRouter({
      '/api/v1/session/': {
        status: 200,
        body: { user: { ...VERIFIED_USER, is_staff: true, email_verified: false }, csrfToken: 'x' },
      },
    })
    const s = useSession()
    await s.refresh()
    expect(s.state.status).toBe('authenticated')
    expect(s.canTrade.value).toBe(false)
  })
})
