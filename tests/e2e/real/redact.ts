/**
 * 诊断产物的脱敏。
 *
 * 真实联调里"能用的秘密"有三类，都会自然地出现在失败现场：本次运行的运营账号口令与
 * TOTP 密钥（运行上下文），以及验证/重置邮件链接里的 `key`——后者等同于一次登录能力。
 * 因此对外留存的任何文本都先过这里，而不是指望"不会有"。
 *
 * 两道防线：
 *
 * 1. 结构性：白名单式采集（见 `redacted-reporter.ts`）。Playwright 的 trace、video 与
 *    `error-context.md` 会带上完整网络正文/页面快照，**根本不收集**，脱敏只是第二层。
 * 2. 文本式：本文件。先按本次运行的真实凭据做精确替换，再匹配与运行无关的通用形状
 *    （流程链接参数、base32 密钥、会话 cookie）。
 *
 * 脱敏是"尽力而为"的文本处理，不是安全边界——所以秘密的**存在**必须靠第一道防线避免。
 */

/** 把值替换成占位符，保留长度线索但没有内容。 */
const PLACEHOLDER = '«redacted»'

/** 与具体运行无关、但一看就是凭据的形状。 */
const GENERIC_RULES: ReadonlyArray<readonly [RegExp, string]> = [
  // 邮件流程链接：?key=… / &token=… / ?code=…（值到空白或分隔符为止）
  [/([?&](?:key|token|code)=)[^\s&"'<>)\],]+/gi, `$1${PLACEHOLDER}`],
  // TOTP 密钥形状：连续 16 位以上的 base32（A–Z 与 2–7）
  [/\b[A-Z2-7]{16,}={0,6}\b/g, PLACEHOLDER],
  // 连接串里的口令：scheme://user:password@host（清理脚本的 stderr 里可能出现 DSN）
  [/(\b[a-z][a-z0-9+.-]*:\/\/[^\s/:@]+:)[^\s/@]+(@)/gi, `$1${PLACEHOLDER}$2`],
  // 会话/CSRF cookie 与 Authorization 头
  [/\b(sessionid|csrftoken|authorization|bearer|apikey|api_key)\b\s*[=:]\s*[^\s;,)\]}"']+/gi, `$1=${PLACEHOLDER}`],
  // 用户名/口令形态的赋值（口令只在运行上下文里出现过，这里是兜底）
  [/\b(password|passwd|pwd|secret)\b\s*[=:]\s*[^\s;,)\]}"']+/gi, `$1=${PLACEHOLDER}`],
]

/** 邮箱地址保留域名，本地部分打码：既能看到"是本运行的账号"，又不留完整地址。 */
function redactEmail(address: string): string {
  const at = address.lastIndexOf('@')
  if (at <= 0) return address
  const local = address.slice(0, at)
  const kept = local.slice(0, Math.min(4, local.length))
  return `${kept}${'*'.repeat(Math.max(1, local.length - kept.length))}${address.slice(at)}`
}

/**
 * 造一个针对本次运行的脱敏函数。
 *
 * `secrets` 是本次运行的真实凭据（口令、TOTP 密钥、运营账号地址）。精确替换它们，
 * 是因为通用形状未必覆盖得了每一个出现位置（例如被拼进 URL 或 JSON 转义后）。
 */
export function makeRedactor(secrets: readonly string[] = []): (text: string) => string {
  // 长的先替换：避免短口令先命中、把长密钥切碎后留下残余片段。
  const literals = secrets.filter((s) => s.length >= 4).sort((a, b) => b.length - a.length)
  return (text: string): string => {
    let out = text
    for (const secret of literals) {
      out = out.split(secret).join(PLACEHOLDER)
      // JSON/URL 转义后的同一份值也要覆盖
      const json = JSON.stringify(secret).slice(1, -1)
      if (json !== secret) out = out.split(json).join(PLACEHOLDER)
    }
    for (const [pattern, replacement] of GENERIC_RULES) {
      out = out.replace(pattern, replacement)
    }
    out = out.replace(/[\w.+-]+@[\w-]+\.[\w.-]+/g, (m) => redactEmail(m))
    return out
  }
}

/** 脱敏后的 URL：丢掉的不是参数名，而是参数值（`key=` 的值正是能力本身）。 */
export function redactUrl(url: string): string {
  return makeRedactor()(url).replace(/([?&](?:key|token|code)=)[^&\s]*/gi, `$1${PLACEHOLDER}`)
}

/** 默认脱敏器（无运行凭据，只有通用规则）：用于不该知道任何秘密的调用点。 */
export const redact = makeRedactor()
