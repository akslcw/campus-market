import { ApiError, type AllauthBody, type BusinessErrorBody } from './types'

/**
 * 集中 fetch 封装：
 * - 同源 Cookie 会话；不安全方法自动附 X-CSRFToken（读 csrftoken cookie）。
 * - allauth（/_allauth/...）与业务（/api/...）错误分别规范化为 ApiError。
 * - 离线快速失败；网络错误归一。
 * 逻辑分支只允许使用 httpStatus / kind / code / flows，禁止依赖文案。
 */

export function getCookie(name: string): string | null {
  if (typeof document === 'undefined') return null
  const match = document.cookie.match(new RegExp('(?:^|;\\s*)' + name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '=([^;]*)'))
  return match ? decodeURIComponent(match[1]) : null
}

const UNSAFE_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE'])

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  /** JSON body；与 formData 互斥。 */
  body?: unknown
  formData?: FormData
  /** 额外 header（如 X-Password-Reset-Key / x-email-verification-key）。 */
  headers?: Record<string, string>
  signal?: AbortSignal
  /**
   * 这些非 2xx 状态码不抛错、直接返回响应体。
   * 仅用于 allauth 这类把 401 当“流程状态”（成功但未登录/未认证）的端点；
   * 业务 API 不得使用，以免掩盖真实错误。
   */
  toleratedStatuses?: number[]
}

export function isAllauthPath(path: string): boolean {
  return path.startsWith('/_allauth/')
}

async function parseJson(res: Response): Promise<unknown> {
  const text = await res.text()
  if (!text) return null
  try {
    return JSON.parse(text)
  } catch {
    return null
  }
}

function toApiError(path: string, res: Response, raw: unknown): ApiError {
  const allauth = isAllauthPath(path)
  if (allauth) {
    const body = (raw ?? {}) as AllauthBody<Record<string, unknown>>
    const data = (body.data ?? {}) as { flows?: AllauthBody['data'] extends never ? never : Array<{ id: string; is_pending?: boolean }> }
    return new ApiError({
      kind: 'allauth',
      httpStatus: res.status,
      message: `allauth ${res.status}`,
      allauthErrors: body.errors ?? [],
      flows: Array.isArray(data.flows) ? data.flows : [],
    })
  }
  const body = (raw ?? {}) as BusinessErrorBody
  return new ApiError({
    kind: res.status === 401 || res.status === 403 || res.status === 404 || res.status === 409 || res.status === 422 || res.status === 429 ? 'business' : 'http',
    httpStatus: res.status,
    message: body.detail ?? `HTTP ${res.status}`,
    businessCode: body.code,
    detail: body.detail,
    fields: body.fields ?? {},
  })
}

export async function apiFetch<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = options.method ?? 'GET'
  if (typeof navigator !== 'undefined' && navigator.onLine === false) {
    throw new ApiError({ kind: 'offline', httpStatus: 0, message: 'offline', offline: true })
  }
  const headers: Record<string, string> = { ...(options.headers ?? {}) }
  if (options.body !== undefined) headers['Content-Type'] = 'application/json'
  if (UNSAFE_METHODS.has(method)) {
    const token = getCookie('csrftoken')
    if (token) headers['X-CSRFToken'] = token
  }
  let res: Response
  try {
    res = await fetch(path, {
      method,
      credentials: 'include',
      headers,
      body: options.formData ?? (options.body !== undefined ? JSON.stringify(options.body) : undefined),
      signal: options.signal,
    })
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') throw err
    throw new ApiError({ kind: 'network', httpStatus: 0, message: 'network error' })
  }
  const raw = await parseJson(res)
  if (!res.ok && !options.toleratedStatuses?.includes(res.status)) throw toApiError(path, res, raw)
  return raw as T
}
