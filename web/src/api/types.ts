/**
 * API 层共享类型。
 * 区分两套错误形状（依据 docs/AUTH_API_REVIEW.md 与 IMPLEMENTATION_CONTRACT.md 草案）：
 * - allauth headless：顶层 {status, data?, meta?, errors?: [{code,message,param?}]}
 * - 业务 API 草案：HTTP 状态码 + {code, detail, fields?}
 */

export interface AllauthErrorItem {
  code: string
  message: string
  param?: string
}

export interface AllauthFlow {
  id: string
  is_pending?: boolean
  [key: string]: unknown
}

export interface AllauthUser {
  id: number | string | null
  display: string
  email: string | null
  has_usable_password?: boolean
  username?: string
}

export interface AllauthMeta {
  is_authenticated?: boolean
  is_authenticating?: boolean
  [key: string]: unknown
}

export interface AllauthBody<T = unknown> {
  status: number
  data?: T
  meta?: AllauthMeta
  errors?: AllauthErrorItem[]
}

export interface SessionData {
  user: AllauthUser
  methods?: unknown[]
}

export interface BusinessErrorBody {
  code?: string
  detail?: string
  fields?: Record<string, string[]>
}

export type ApiErrorKind = 'allauth' | 'business' | 'network' | 'http' | 'offline'

/** 统一的前端错误对象；调用方按 kind 与字段分支，绝不按文案分支。 */
export class ApiError extends Error {
  readonly kind: ApiErrorKind
  readonly httpStatus: number
  /** allauth 输入错误（400） */
  readonly allauthErrors: AllauthErrorItem[]
  /** allauth 401 附带的流程信息（pending verify_email 等） */
  readonly flows: AllauthFlow[]
  /** 业务错误码（草案 {code}） */
  readonly businessCode?: string
  readonly detail?: string
  readonly fields: Record<string, string[]>
  readonly offline: boolean

  constructor(opts: {
    kind: ApiErrorKind
    httpStatus: number
    message: string
    allauthErrors?: AllauthErrorItem[]
    flows?: AllauthFlow[]
    businessCode?: string
    detail?: string
    fields?: Record<string, string[]>
    offline?: boolean
  }) {
    super(opts.message)
    this.name = 'ApiError'
    this.kind = opts.kind
    this.httpStatus = opts.httpStatus
    this.allauthErrors = opts.allauthErrors ?? []
    this.flows = opts.flows ?? []
    this.businessCode = opts.businessCode
    this.detail = opts.detail
    this.fields = opts.fields ?? {}
    this.offline = opts.offline ?? false
  }

  /** 是否存在待验证邮箱流程（401 pending）。 */
  get pendingVerifyEmail(): boolean {
    return this.flows.some((f) => f.id === 'verify_email' && f.is_pending === true)
  }

  /** 取某字段的第一个错误消息（表单展示）。 */
  fieldMessage(param: string): string | undefined {
    const a = this.allauthErrors.find((e) => e.param === param)
    if (a) return a.message
    const f = this.fields[param]
    if (f && f.length > 0) return f[0]
    return undefined
  }

  /** 供 UI 兜底展示的一句话；不用于逻辑分支。 */
  get displayMessage(): string {
    if (this.offline) return '当前处于离线状态，请恢复网络后重试。'
    if (this.kind === 'network') return '网络异常，请稍后重试。'
    if (this.allauthErrors.length > 0) return this.allauthErrors[0].message
    if (this.detail) return this.detail
    if (this.httpStatus === 401) return '请先登录。'
    if (this.httpStatus === 403) return '无权执行该操作。'
    if (this.httpStatus === 404) return '内容不存在或不可见。'
    if (this.httpStatus === 409) return '状态已变化，请刷新后重试。'
    if (this.httpStatus === 429) return '操作过于频繁，请稍后再试。'
    if (this.httpStatus >= 500) return '服务暂时不可用，请稍后重试。'
    return this.message || '请求失败。'
  }
}

/** 业务分页外壳（契约草案）。 */
export interface Paginated<T> {
  count: number
  next: string | null
  previous: string | null
  results: T[]
}

export interface Category {
  id: number
  name: string
}

export interface SiteConfig {
  site_name: string
  campus_name: string
  contact: string
  terms: string
  privacy: string
  trade_rules: string
  /** 单商品图片数量上限（后端权威值；未配置时前端回退默认值）。 */
  max_images_per_listing?: number
}

/** 与后端 listings.models 两轴状态一致（DOMAIN_DESIGN v3）。 */
export type ModerationStatus = 'DRAFT' | 'PENDING' | 'APPROVED' | 'REJECTED'
export type SaleStatus = 'OFF_SHELF' | 'ON_SALE' | 'RESERVED' | 'SOLD'

export interface ListingImage {
  id: string
  url: string
}

/** 列表/详情共用后端 ListingDetailSerializer 的形状。 */
export interface ListingSummary {
  id: string
  title: string
  price_cents: number
  images?: ListingImage[]
  category_name?: string
  moderation_status?: ModerationStatus
  sale_status?: SaleStatus
  created_at?: string
  is_favorite?: boolean
}

export interface ListingDetail {
  id: string
  title: string
  description: string
  price_cents: number
  category: number
  category_name: string
  condition: string
  images: ListingImage[]
  seller: { id: number; nickname: string }
  sale_status: SaleStatus
  moderation_status: ModerationStatus
  rejection_reason?: string | null
  created_at: string
  is_favorite: boolean
}

export interface ListingPayload {
  title: string
  description: string
  price_cents: number
  category: number
  condition: string
  images: string[]
}

export interface Profile {
  id?: number
  email?: string
  nickname: string
}

/**
 * 上传结果：后端 POST /api/v1/uploads/ 不返回 url（上传是私有的），
 * 取图统一走 uploadContentUrl(id)。
 */
export interface UploadResult {
  id: string
  kind: string
  mime: string
  bytes: number
  width: number
  height: number
  created_at: string
}

export function uploadContentUrl(id: string): string {
  return `/api/v1/uploads/${id}/content/`
}

/** 图片上传组件的最小模型：只依赖 id，预览经 uploadContentUrl。 */
export interface UploadRef {
  id: string
}

/** 自有会话引导端点 GET /api/v1/session/ 的用户记录。 */
export interface SessionUser {
  id: number
  email: string
  nickname: string
  is_staff: boolean
  state: string
  email_verified: boolean
}

export interface AppSession {
  user: SessionUser | null
  csrfToken: string
}

// --- 聊天（S3-01） -----------------------------------------------------------

export interface ChatAttachment {
  id: string
  url: string
}

export interface ChatMessage {
  id: string
  seq: number
  client_id: string
  sender_id: number
  text: string
  attachment: ChatAttachment | null
  created_at: string
}

export interface MessagePage {
  items: ChatMessage[]
  has_more: boolean
  first_seq: number | null
  last_seq: number | null
}

export interface ConversationListing {
  id: string
  title: string
  cover: string | null
}

export interface Conversation {
  id: string
  listing: ConversationListing
  other_user: { id: number; nickname: string }
  unread_count: number
  last_message: { seq: number; sender_id: number; text: string; created_at: string } | null
  last_seq: number
}

/** WebSocket 提示帧（仅 id/seq，无正文；正文以 REST 为准）。 */
export interface WsMessageEvent {
  type: 'message'
  conversation_id: string
  seq: number
  sender_id: number
}

/** 实时通道的全部入站事件（提示 + 连接状态）。 */
export type RealtimeEvent =
  | WsMessageEvent
  | { type: 'conversation'; conversation_id: string }
  | { type: 'connected' }
