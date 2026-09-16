import { expect, test } from '@playwright/test'
import { BACKEND_URL, MAILPIT_API } from './helpers'

/**
 * 环境识别：真实联调必须命中真实后端与真实前端 dev server。
 * 若 5173 上复用到的是 fixture 服务（响应带 X-Fixture-Api），立即失败，
 * 禁止 fixture 冒充真实联调。
 */
test.describe('环境识别', () => {
  test('5173 的 API 响应不带 fixture 标记', async ({ page }) => {
    const res = await page.request.get('/api/v1/session/')
    expect(res.ok()).toBe(true)
    expect(res.headers()['x-fixture-api']).toBeUndefined()
    const body = (await res.json()) as { user: unknown; csrfToken?: string }
    expect(typeof body.csrfToken).toBe('string')
  })

  test('后端与 Mailpit 真实可达', async () => {
    const health = await fetch(`${BACKEND_URL}/health/ready/`)
    expect(health.ok).toBe(true)
    const mail = await fetch(`${MAILPIT_API}/messages?limit=1`)
    expect(mail.ok).toBe(true)
  })
})
