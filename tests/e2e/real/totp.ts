import { createHmac } from 'node:crypto'

/**
 * TOTP（RFC 6238，SHA-1 / 30s / 6 位）：只为**本运行专属**的测试运营账号生成验证码，
 * 密钥不输出、不落日志。
 *
 * 单独一个文件是为了让"谁来生成码"与"这一次运行是谁"分开：`run-context.ts` 需要
 * base32 编码来造密钥，`admin.ts` 需要生成码，两者都不必依赖 `helpers.ts` 里那一大堆
 * 浏览器工具，也就没有循环依赖。
 *
 * 实现本身有 RFC 6238 附录 B 的官方测试向量做定向证据（见
 * `run-context.spec.ts` 的 `TestTotpMatchesRfc6238`）：一个"偶发失败"的 TOTP 不能靠
 * 猜——先证明生成端算得对，再去查服务端那两条约束（重放与失败预算）。
 */

const B32_ALPHABET = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'

export function base32Encode(buf: Buffer): string {
  let bits = 0
  let value = 0
  let out = ''
  for (const b of buf) {
    value = (value << 8) | b
    bits += 8
    while (bits >= 5) {
      out += B32_ALPHABET[(value >>> (bits - 5)) & 31]
      bits -= 5
    }
  }
  if (bits > 0) out += B32_ALPHABET[(value << (5 - bits)) & 31]
  return out
}

export function base32Decode(input: string): Buffer {
  const clean = input.toUpperCase().replace(/=+$/, '').replace(/\s+/g, '')
  let bits = 0
  let value = 0
  const out: number[] = []
  for (const ch of clean) {
    const idx = B32_ALPHABET.indexOf(ch)
    if (idx < 0) throw new Error('非法 base32 字符')
    value = (value << 5) | idx
    bits += 5
    if (bits >= 8) {
      out.push((value >>> (bits - 8)) & 0xff)
      bits -= 8
    }
  }
  return Buffer.from(out)
}

/**
 * `atMs` 所在时间步的验证码。
 *
 * 取时刻而不是取"现在"，是为了让调用方能用 `step * 30_000` 明确指定时间步：
 * `nextUsableStep` 选中的那一步与提交所用的码必须是同一个步，否则记账就没有意义。
 * `digits` 只给 RFC 向量测试用（官方向量是 8 位），生产调用一律 6 位。
 */
export function totpCode(secretBase32: string, atMs: number = Date.now(), digits = 6): string {
  const key = base32Decode(secretBase32)
  const counter = Math.floor(atMs / 1000 / 30)
  const msg = Buffer.alloc(8)
  msg.writeBigUInt64BE(BigInt(counter))
  const h = createHmac('sha1', key).update(msg).digest()
  const offset = h[h.length - 1] & 0x0f
  const code = ((h.readUInt32BE(offset) & 0x7fffffff) % 10 ** digits).toString()
  return code.padStart(digits, '0')
}
