/**
 * 安全的 next 路径校验（对齐 FRONTEND_DESIGN 8.1）：
 * - 仅允许站内相对路径；
 * - 必须单个 '/' 开头，禁止 '//'、'/'，禁止协议（含 ':'）、反斜杠。
 * 返回安全路径或 null。
 */
export function safeNextPath(value: unknown): string | null {
  if (typeof value !== 'string') return null
  const s = value.trim()
  if (!s.startsWith('/')) return null
  if (s.startsWith('//') || s.startsWith('/\\')) return null
  if (s.includes('\\')) return null
  // 协议/主机：在首个 '/' 之前不允许出现 ':'（如 "https://"）。
  const firstSlash = s.indexOf('/')
  const before = firstSlash === 0 ? '' : s.slice(0, firstSlash)
  if (before.includes(':')) return null
  return s
}

export type PriceFmt = (cents: number) => string

/** 分转元展示；不做任何交易金额计算。 */
export function formatPrice(cents: number): string {
  const yuan = cents / 100
  return '¥' + yuan.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

/** ISO 时间显示为本地字符串；无效值返回 '—'。 */
export function formatDateTime(iso?: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '—'
  return d.toLocaleString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}