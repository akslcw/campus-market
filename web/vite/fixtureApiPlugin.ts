import type { Plugin } from 'vite'
import type { IncomingMessage, ServerResponse } from 'node:http'

/**
 * 仅测试/开发用的受控 fixture API（VITE_FIXTURES=1 时挂载）。
 * 覆盖 allauth 账号 + 商品业务的最小闭环，用于组件与浏览器测试；不是真实后端，不参与生产构建。
 * 每个响应带有 X-Fixture-Api: 1 与 csrftoken cookie，便于前端 CSRF 逻辑可测。
 */

interface FixtureUser {
  id: number
  email: string
  password: string
  nickname: string
  verified: boolean
}

interface FixtureListing {
  id: string
  title: string
  description: string
  price_cents: number
  category: number
  condition: string
  imageUrls: string[]
  ownerId: number
  moderation: 'DRAFT' | 'PENDING' | 'APPROVED' | 'REJECTED'
  rejection_reason: string | null
  created_at: string
  sale_status: 'OFF_SHELF' | 'ON_SALE' | 'RESERVED' | 'SOLD'
}

const PLACEHOLDER =
  'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+M8AAAMBAQDJ/pLvAAAAAElFTkSuQmCC'

const categories = [
  { id: 1, name: '教材' },
  { id: 2, name: '数码' },
  { id: 3, name: '生活' },
]

const siteConfig = {
  site_name: '校园集市',
  campus_name: '示例校区',
  contact: '',
  terms: '本平台为同校二手交易集市，采用线下面交，平台不收款、不担保货款。',
  privacy: '公开资料不含邮箱等隐私；私有内容仅授权成员可见。',
  trade_rules: '线下自行交付，平台不收款。',
}

const users: FixtureUser[] = []
const listings: FixtureListing[] = []
const favorites = new Set<string>()

let seq = 1

/** 按浏览器上下文隔离会话：登录态写入 fixture_uid cookie（非 HttpOnly 仅测试用）。 */
function cookieOf(req: IncomingMessage, name: string): string | null {
  const m = (req.headers.cookie ?? '').match(new RegExp('(?:^|;\\s*)' + name + '=([^;]*)'))
  return m ? decodeURIComponent(m[1]) : null
}

function uidOf(req: IncomingMessage): number | null {
  const v = cookieOf(req, 'fixture_uid')
  const n = v ? Number(v) : NaN
  return Number.isFinite(n) ? n : null
}

function pendingUidOf(req: IncomingMessage): number | null {
  const v = cookieOf(req, 'fixture_pending_uid')
  const n = v ? Number(v) : NaN
  return Number.isFinite(n) ? n : null
}

function serializeUser(u: FixtureUser) {
  return { id: u.id, email: u.email, display: u.nickname, has_usable_password: true }
}

function seed() {
  users.push({ id: 1, email: 'seller@example.com', password: 'password123', nickname: '示例卖家', verified: true })
  const now = new Date().toISOString()
  const base = {
    description: '线下面交，平台不收款。',
    condition: 'GOOD',
    imageUrls: [PLACEHOLDER],
    ownerId: 1,
    rejection_reason: null,
    created_at: now,
    sale_status: 'ON_SALE' as const,
  }
  listings.push(
    { ...base, id: 'l-1', title: '高等数学教材（上册）', price_cents: 1500, category: 1, moderation: 'APPROVED' },
    { ...base, id: 'l-2', title: '九成新蓝牙耳机', price_cents: 8900, category: 2, moderation: 'APPROVED' },
    { ...base, id: 'l-3', title: '宿舍台灯', price_cents: 3000, category: 3, moderation: 'APPROVED' },
  )
}
seed()

function send(res: ServerResponse, status: number, body: unknown, extraCookies: string[] = []) {
  res.statusCode = status
  res.setHeader('Content-Type', 'application/json; charset=utf-8')
  res.setHeader('X-Fixture-Api', '1')
  res.setHeader('Set-Cookie', ['csrftoken=fixture-csrf-token; Path=/; SameSite=Lax', ...extraCookies])
  res.end(JSON.stringify(body))
}

function readBody(req: IncomingMessage): Promise<Record<string, unknown>> {
  return new Promise((resolve) => {
    const chunks: Buffer[] = []
    req.on('data', (c: Buffer) => chunks.push(c))
    req.on('end', () => {
      try {
        resolve(JSON.parse(Buffer.concat(chunks).toString('utf8') || '{}'))
      } catch {
        resolve({})
      }
    })
  })
}

function toDetail(l: FixtureListing): Record<string, unknown> {
  return {
    id: l.id,
    title: l.title,
    description: l.description,
    price_cents: l.price_cents,
    category: l.category,
    category_name: categories.find((c) => c.id === l.category)?.name ?? '',
    condition: l.condition,
    images: l.imageUrls.map((url, i) => ({ id: `${l.id}-img-${i}`, url })),
    seller: { id: l.ownerId, nickname: users.find((u) => u.id === l.ownerId)?.nickname ?? '' },
    sale_status: l.sale_status,
    moderation_status: l.moderation,
    rejection_reason: l.rejection_reason,
    created_at: l.created_at,
    is_favorite: favorites.has(l.id),
  }
}

function toSummary(l: FixtureListing): Record<string, unknown> {
  return {
    id: l.id,
    title: l.title,
    price_cents: l.price_cents,
    images: l.imageUrls.map((url, i) => ({ id: `${l.id}-img-${i}`, url })),
    category_name: categories.find((c) => c.id === l.category)?.name ?? '',
    moderation_status: l.moderation,
    sale_status: l.sale_status,
    created_at: l.created_at,
    is_favorite: favorites.has(l.id),
  }
}

function parseId(path: string, prefix: string): string | null {
  const m = path.match(new RegExp(`^${prefix}([^/]+)/?$`))
  return m ? decodeURIComponent(m[1]) : null
}

export function fixtureApiPlugin(): Plugin {
  return {
    name: 'fixture-api',
    configureServer(server) {
      server.middlewares.use(async (req, res, next) => {
        const url = (req.url || '').split('?')[0]
        const method = req.method || 'GET'

        if (url.startsWith('/_allauth')) {
          await handleAllauth(method, url, req, res)
          return
        }
        if (url.startsWith('/api')) {
          await handleBusiness(method, url, req, res)
          return
        }
        next()
      })
    },
  }
}

async function handleAllauth(method: string, url: string, req: IncomingMessage, res: ServerResponse) {
  const unauth = { status: 401, data: { flows: [{ id: 'login' }, { id: 'signup' }] }, meta: { is_authenticated: false } }
  const me = () => users.find((x) => x.id === uidOf(req)) ?? null

  if (url === '/_allauth/browser/v1/config') {
    return send(res, 200, {
      status: 200,
      data: {
        account: {
          login_methods: ['email'],
          authentication_method: 'email',
          is_open_for_signup: true,
          email_verification_by_code_enabled: false,
          login_by_code_enabled: false,
          password_reset_by_code_enabled: false,
        },
      },
    })
  }

  if (url === '/_allauth/browser/v1/auth/session') {
    const u = me()
    if (method === 'DELETE') {
      const cookies = uidOf(req) != null ? ['fixture_uid=; Path=/; Max-Age=0'] : []
      return send(res, uidOf(req) != null ? 200 : 401, { status: 200, data: {}, meta: { is_authenticated: false } }, cookies)
    }
    if (u) return send(res, 200, { status: 200, data: { user: serializeUser(u), methods: [{ method: 'password' }] }, meta: { is_authenticated: true } })
    return send(res, 401, unauth)
  }

  if (url === '/_allauth/browser/v1/auth/signup' && method === 'POST') {
    const b = await readBody(req)
    const email = String(b.email ?? '').trim()
    const password = String(b.password ?? '')
    if (users.some((x) => x.email === email)) {
      return send(res, 400, { status: 400, errors: [{ code: 'email_already_exists', param: 'email', message: '该邮箱已被注册。' }] })
    }
    const u: FixtureUser = { id: seq++, email, password, nickname: email.split('@')[0], verified: false }
    users.push(u)
    return send(res, 401, { status: 401, data: { flows: [{ id: 'verify_email', is_pending: true }] }, meta: { is_authenticated: false } }, [`fixture_pending_uid=${u.id}; Path=/; SameSite=Lax`])
  }

  if (url === '/_allauth/browser/v1/auth/login' && method === 'POST') {
    const b = await readBody(req)
    const email = String(b.email ?? '').trim()
    const password = String(b.password ?? '')
    const u = users.find((x) => x.email === email)
    if (!u || u.password !== password) {
      return send(res, 400, { status: 400, errors: [{ code: 'email_password_mismatch', param: 'password', message: '邮箱或密码不正确。' }] })
    }
    if (!u.verified) {
      return send(res, 401, { status: 401, data: { flows: [{ id: 'verify_email', is_pending: true }] }, meta: { is_authenticated: false } }, [`fixture_pending_uid=${u.id}; Path=/; SameSite=Lax`])
    }
    return send(res, 200, { status: 200, data: { user: serializeUser(u), methods: [{ method: 'password' }] }, meta: { is_authenticated: true } }, [`fixture_uid=${u.id}; Path=/; SameSite=Lax`])
  }

  if (url === '/_allauth/browser/v1/auth/email/verify') {
    const key = typeof req.headers['x-email-verification-key'] === 'string' ? req.headers['x-email-verification-key'] : (await readBody(req)).key
    const pendingUid = pendingUidOf(req)
    const u = pendingUid != null ? users.find((x) => x.id === pendingUid) : null
    if (key === 'valid-key' && u) {
      if (method === 'GET') return send(res, 200, { status: 200, data: { email: u.email, user: serializeUser(u) } })
      u.verified = true
      // 与真实后端一致：验证成功仍 401、不建立会话，需显式登录。
      return send(res, 401, { status: 401, data: { user: serializeUser(u) }, meta: { is_authenticated: false } }, ['fixture_pending_uid=; Path=/; Max-Age=0'])
    }
    return send(res, 400, { status: 400, errors: [{ code: 'invalid_or_expired_key', param: 'key', message: '验证链接无效或已过期。' }] })
  }

  if (url === '/_allauth/browser/v1/auth/email/verify/resend') {
    // 默认 link 模式无匿名 resend：按源码返回 409。
    return send(res, 409, { status: 409 })
  }

  if (url === '/_allauth/browser/v1/account/email' && method === 'PUT') {
    if (!me()) return send(res, 401, unauth)
    return send(res, 200, { status: 200 })
  }

  if (url === '/_allauth/browser/v1/auth/password/request' && method === 'POST') {
    return send(res, 200, { status: 200 })
  }

  if (url === '/_allauth/browser/v1/auth/password/reset') {
    const keyHeader = typeof req.headers['x-password-reset-key'] === 'string' ? req.headers['x-password-reset-key'] : ''
    if (method === 'GET') {
      if (keyHeader === 'reset-key') {
        const u = users.find((x) => x.verified) ?? null
        return send(res, 200, { status: 200, data: { user: u ? serializeUser(u) : null } })
      }
      return send(res, 400, { status: 400, errors: [{ code: 'token_invalid', param: 'key', message: '重置链接无效或已过期。' }] })
    }
    if (method === 'POST') {
      const b = await readBody(req)
      if (b.key === 'reset-key') {
        const u = users[0]
        if (u) u.password = String(b.password ?? '')
        // 与真实后端一致：重置成功仍 401、不建立会话，需用新密码显式登录。
        return send(res, 401, { status: 401, data: {}, meta: { is_authenticated: false } })
      }
      return send(res, 400, { status: 400, errors: [{ code: 'token_invalid', param: 'key', message: '重置码无效。' }] })
    }
  }

  return send(res, 404, { status: 404 })
}

async function handleBusiness(method: string, url: string, req: IncomingMessage, res: ServerResponse) {
  const me = () => users.find((x) => x.id === uidOf(req))
  const requireAuth = (): FixtureUser | null => {
    const u = me()
    if (!u) {
      send(res, 401, { code: 'unauthenticated', detail: '请先登录。' })
      return null
    }
    return u
  }

  const currentUid = () => uidOf(req)

  if (url === '/api/v1/session/') {
    const u = me()
    return send(res, 200, {
      user: u
        ? { id: u.id, email: u.email, nickname: u.nickname, is_staff: false, state: 'ACTIVE', email_verified: u.verified }
        : null,
      csrfToken: 'fixture-csrf-token',
    })
  }

  if (url === '/api/v1/config/') return send(res, 200, siteConfig)
  if (url === '/api/v1/categories/') return send(res, 200, categories)

  if (url === '/api/v1/listings/') {
    if (method === 'GET') {
      const q = new URL(req.url || '', 'http://localhost').searchParams
      const query = (q.get('q') ?? '').toLowerCase()
      const cat = q.get('category')
      const sort = q.get('sort')
      const page = Number(q.get('page') ?? '1') || 1
      let rows = listings.filter((l) => l.moderation === 'APPROVED' && l.sale_status === 'ON_SALE')
      if (query) rows = rows.filter((l) => l.title.toLowerCase().includes(query))
      if (cat) rows = rows.filter((l) => l.category === Number(cat))
      if (sort === 'price_asc') rows = rows.slice().sort((a, b) => a.price_cents - b.price_cents)
      else if (sort === 'price_desc') rows = rows.slice().sort((a, b) => b.price_cents - a.price_cents)
      else rows = rows.slice().sort((a, b) => (a.created_at < b.created_at ? 1 : -1))
      const size = 10
      const start = (page - 1) * size
      const result = rows.slice(start, start + size)
      return send(res, 200, { count: rows.length, next: start + size < rows.length ? `?page=${page + 1}` : null, previous: page > 1 ? `?page=${page - 1}` : null, results: result.map(toSummary) })
    }
    if (method === 'POST') {
      const u = requireAuth()
      if (!u) return
      const b = await readBody(req)
      const l: FixtureListing = {
        id: `l-${seq++}`,
        title: String(b.title ?? ''),
        description: String(b.description ?? ''),
        price_cents: Number(b.price_cents ?? 0),
        category: Number(b.category ?? 1),
        condition: String(b.condition ?? 'GOOD'),
        imageUrls: Array.isArray(b.images) ? (b.images as string[]).map(() => PLACEHOLDER) : [],
        ownerId: u.id,
        moderation: 'DRAFT',
        rejection_reason: null,
        created_at: new Date().toISOString(),
        sale_status: 'OFF_SHELF',
      }
      listings.push(l)
      return send(res, 201, toDetail(l))
    }
  }

  const id = parseId(url, '/api/v1/listings/')
  if (id) {
    const l = listings.find((x) => x.id === id)
    if (l && url.endsWith('/favorite/')) {
      const u = requireAuth()
      if (!u) return
      if (method === 'POST') favorites.add(l.id)
      if (method === 'DELETE') favorites.delete(l.id)
      return send(res, 200, { is_favorite: favorites.has(l.id) })
    }
    if (l && url.endsWith('/submit/') && method === 'POST') {
      if (!requireAuth() || l.ownerId !== currentUid()) return send(res, 403, { code: 'forbidden', detail: '无权操作。' })
      l.moderation = 'PENDING'
      return send(res, 200, toDetail(l))
    }
    if (l && url.endsWith('/withdraw/') && method === 'POST') {
      if (!requireAuth() || l.ownerId !== currentUid()) return send(res, 403, { code: 'forbidden', detail: '无权操作。' })
      l.moderation = 'DRAFT' // 撤回送审：PENDING → DRAFT（与真实后端一致）
      return send(res, 200, toDetail(l))
    }
    if (l && url.endsWith('/off-shelf/') && method === 'POST') {
      if (!requireAuth() || l.ownerId !== currentUid()) return send(res, 403, { code: 'forbidden', detail: '无权操作。' })
      l.sale_status = 'OFF_SHELF'
      return send(res, 200, toDetail(l))
    }
    if (l && method === 'PATCH') {
      const u = requireAuth()
      if (!u || l.ownerId !== u.id) return send(res, 403, { code: 'forbidden', detail: '无权操作。' })
      const b = await readBody(req)
      if (b.title != null) l.title = String(b.title)
      if (b.description != null) l.description = String(b.description)
      if (b.price_cents != null) l.price_cents = Number(b.price_cents)
      if (b.category != null) l.category = Number(b.category)
      if (b.condition != null) l.condition = String(b.condition)
      if (l.moderation === 'APPROVED') l.moderation = 'PENDING' // 已通过编辑 → 重新审核
      return send(res, 200, toDetail(l))
    }
    if (method === 'GET') {
      if (!l) return send(res, 404, { code: 'not_found', detail: '商品不存在或不可见。' })
      const u = me()
      if (l.moderation !== 'APPROVED' && !(u && u.id === l.ownerId)) {
        return send(res, 404, { code: 'not_found', detail: '商品不存在或不可见。' })
      }
      return send(res, 200, toDetail(l))
    }
  }

  if (url === '/api/v1/mine/listings/') {
    const u = requireAuth()
    if (!u) return
    const rows = listings.filter((l) => l.ownerId === u.id).map(toSummary)
    return send(res, 200, { count: rows.length, next: null, previous: null, results: rows })
  }

  if (url === '/api/v1/favorites/') {
    const u = requireAuth()
    if (!u) return
    const rows = listings.filter((l) => favorites.has(l.id)).map(toSummary)
    return send(res, 200, { count: rows.length, next: null, previous: null, results: rows })
  }

  if (url === '/api/v1/profile/') {
    const u = requireAuth()
    if (!u) return
    if (method === 'PATCH') {
      const b = await readBody(req)
      if (b.nickname != null) u.nickname = String(b.nickname)
      return send(res, 200, { nickname: u.nickname })
    }
    return send(res, 200, { nickname: u.nickname })
  }

  if (url === '/api/v1/uploads/' && method === 'POST') {
    const u = requireAuth()
    if (!u) return
    return send(res, 201, { id: `up-${seq++}`, kind: 'LISTING', mime: 'image/png', bytes: 68, width: 1, height: 1, created_at: new Date().toISOString() })
  }

  const uploadContent = url.match(/^\/api\/v1\/uploads\/([^/]+)\/content\/$/)
  if (uploadContent && method === 'GET') {
    res.statusCode = 200
    res.setHeader('Content-Type', 'image/png')
    res.setHeader('X-Fixture-Api', '1')
    res.end(Buffer.from(PLACEHOLDER.split(',')[1], 'base64'))
    return
  }

  return send(res, 404, { code: 'not_found', detail: '暂无此接口。' })
}