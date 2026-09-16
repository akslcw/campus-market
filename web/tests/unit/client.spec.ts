import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { apiFetch, getCookie } from '@/api/client'
import { ApiError } from '@/api/types'

function mockFetch(status: number, body: unknown) {
  const res = {
    ok: status >= 200 && status < 300,
    status,
    text: async () => JSON.stringify(body),
  } as Response
  const fn = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) => res)
  vi.stubGlobal('fetch', fn)
  return fn
}

describe('apiFetch 错误规范化', () => {
  beforeEach(() => {
    document.cookie = 'csrftoken=abc123; Path=/'
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    document.cookie = 'csrftoken=; expires=Thu, 01 Jan 1970 00:00:00 GMT'
  })

  it('业务 404 归为 business 错误并携带 code/detail', async () => {
    mockFetch(404, { code: 'not_found', detail: '商品不存在或不可见。' })
    const p = apiFetch('/api/v1/listings/x/')
    await expect(p).rejects.toMatchObject({ kind: 'business', httpStatus: 404, businessCode: 'not_found' })
  })

  it('allauth 400 解析 errors[] 并可取字段错误', async () => {
    mockFetch(400, { status: 400, errors: [{ code: 'email_password_mismatch', param: 'password', message: '邮箱或密码不正确。' }] })
    try {
      await apiFetch('/_allauth/browser/v1/auth/login', { method: 'POST', body: {} })
      throw new Error('should reject')
    } catch (err) {
      const e = err as ApiError
      expect(e.kind).toBe('allauth')
      expect(e.fieldMessage('password')).toBe('邮箱或密码不正确。')
    }
  })

  it('allauth 401 pending verify_email 被识别', async () => {
    mockFetch(401, { status: 401, data: { flows: [{ id: 'verify_email', is_pending: true }] }, meta: { is_authenticated: false } })
    try {
      await apiFetch('/_allauth/browser/v1/auth/login', { method: 'POST', body: { email: 'a@b.c', password: 'x' } })
      throw new Error('should reject')
    } catch (err) {
      const e = err as ApiError
      expect(e.pendingVerifyEmail).toBe(true)
    }
  })

  it('写操作附带 X-CSRFToken 头', async () => {
    const fn = mockFetch(200, { ok: true })
    await apiFetch('/api/v1/favorites/', { method: 'POST', body: {} })
    const init = fn.mock.calls[0]?.[1] as { headers: Record<string, string> }
    expect(init.headers['X-CSRFToken']).toBe('abc123')
  })
})

describe('getCookie', () => {
  it('读取存在的 cookie', () => {
    document.cookie = 'csrftoken=token-x; Path=/'
    expect(getCookie('csrftoken')).toBe('token-x')
  })
  it('不存在返回 null', () => {
    expect(getCookie('not-exist-xyz')).toBeNull()
  })
})