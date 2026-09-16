import { expect, test } from '@playwright/test'
import { approveListingInAdmin, loginOpsWithTotp } from './admin'
import { PNG_1PX, djangoShell, registerVerifyLogin, uniqueEmail } from './helpers'

/**
 * 真实后端生命周期链路（LT-F2 #4）：
 * 编辑重审、私有附件越权拒绝、账号状态限制、退出后私有数据清理。
 * 全部使用本运行隔离数据；管理员动作走真实管理页面。
 */

async function publishSubmitGetId(page: import('@playwright/test').Page, title: string): Promise<string> {
  await page.goto('/publish')
  await page.locator('input[type="file"]').setInputFiles({ name: 'photo.png', mimeType: 'image/png', buffer: PNG_1PX })
  await expect(page.locator('.uploader__item img')).toHaveCount(1)
  await page.getByLabel('标题').fill(title)
  await page.getByLabel('描述').fill('生命周期测试商品。')
  await page.getByLabel('价格（元）').fill('8.80')
  await page.getByLabel('分类').selectOption({ index: 1 })
  await page.getByLabel('成色').selectOption('FAIR')
  await page.getByRole('button', { name: '保存草稿' }).click()
  await expect(page).toHaveURL(/\/mine/)
  await page.getByRole('button', { name: '提交审核' }).click()
  await expect(page.getByText('待审').first()).toBeVisible()
  const href = await page.getByRole('link', { name: new RegExp(title) }).getAttribute('href')
  const id = href?.match(/\/goods\/([^/]+)\/edit/)?.[1]
  if (!id) throw new Error('无法解析商品 id')
  return id
}

test.describe('真实后端：生命周期', () => {
  test('已通过商品编辑后回到待审并再次经管理页面审核可见', async ({ browser }) => {
    const title = `E2E重审商品 ${Date.now()}`
    const emailA = uniqueEmail('reedit')

    const ctxA = await browser.newContext()
    const pageA = await ctxA.newPage()
    await registerVerifyLogin(pageA, emailA)
    const listingId = await publishSubmitGetId(pageA, title)

    const ctxOps = await browser.newContext({ viewport: { width: 1280, height: 800 } })
    const pageOps = await ctxOps.newPage()
    await loginOpsWithTotp(pageOps)
    await approveListingInAdmin(pageOps, listingId)

    // 已通过后编辑 → 回到待审（公开可见性被撤下）
    await pageA.goto(`/goods/${listingId}/edit`)
    await pageA.getByLabel('标题').fill(`${title}（改）`)
    await pageA.getByRole('button', { name: '保存' }).click()
    await expect(pageA.getByText('PENDING').first()).toBeVisible({ timeout: 10_000 })

    // 匿名直达链接此时不可见
    const ctxAnon = await browser.newContext()
    const pageAnon = await ctxAnon.newPage()
    await pageAnon.goto(`/goods/${listingId}`)
    await expect(pageAnon.getByText('商品不存在或不可见')).toBeVisible()
    await ctxAnon.close()

    // 再次管理页面审批 → 恢复可见（新标题）
    await approveListingInAdmin(pageOps, listingId)
    await ctxOps.close()
    await pageA.goto(`/goods/${listingId}`)
    await expect(pageA.getByRole('heading', { name: `${title}（改）` })).toBeVisible()
    await ctxA.close()
  })

  test('私有附件越权读取被拒', async ({ browser }) => {
    const emailA = uniqueEmail('owner')
    const emailB = uniqueEmail('stranger')

    const ctxA = await browser.newContext()
    const pageA = await ctxA.newPage()
    await registerVerifyLogin(pageA, emailA)
    const listingId = await publishSubmitGetId(pageA, `E2E附件商品 ${Date.now()}`)

    // 从 A 自己的“我的商品”接口取上传 id
    const uploadId = await pageA.evaluate(async () => {
      const r = await fetch('/api/v1/mine/listings/')
      const data = await r.json()
      return data.results[0]?.images?.[0]?.id as string | undefined
    })
    expect(uploadId).toBeTruthy()

    // B（已验证的无关用户）读 A 的上传字节 → 非 200
    const ctxB = await browser.newContext()
    const pageB = await ctxB.newPage()
    await registerVerifyLogin(pageB, emailB)
    const statusB = await pageB.evaluate(async (id) => (await fetch(`/api/v1/uploads/${id}/content/`)).status, uploadId)
    expect(statusB).toBeGreaterThanOrEqual(400)
    expect(statusB).not.toBe(200)

    // 匿名同样被拒（先落到 SPA 再发请求，避免 about:blank 的相对 URL 解析失败）
    const ctxAnon = await browser.newContext()
    const pageAnon = await ctxAnon.newPage()
    await pageAnon.goto('/login')
    const statusAnon = await pageAnon.evaluate(async (id) => (await fetch(`/api/v1/uploads/${id}/content/`)).status, uploadId)
    expect(statusAnon).not.toBe(200)

    // 物主自己可读
    const statusA = await pageA.evaluate(async (id) => (await fetch(`/api/v1/uploads/${id}/content/`)).status, uploadId)
    expect(statusA).toBe(200)

    await ctxA.close()
    await ctxB.close()
    await ctxAnon.close()
  })

  test('账号被封禁后交易动作被后端拒绝', async ({ browser }) => {
    const emailA = uniqueEmail('seller')
    const emailB = uniqueEmail('banned')

    const ctxA = await browser.newContext()
    const pageA = await ctxA.newPage()
    await registerVerifyLogin(pageA, emailA)
    const listingId = await publishSubmitGetId(pageA, `E2E封禁测试商品 ${Date.now()}`)

    const ctxB = await browser.newContext()
    const pageB = await ctxB.newPage()
    await registerVerifyLogin(pageB, emailB)

    // 运营封禁 B（隔离数据的状态变更，经 shell 直接落库）
    djangoShell(
      `from campus_market_api.users.models import User; ` +
        `User.objects.filter(email=${JSON.stringify(emailB)}).update(state='BANNED')`,
    )

    // B 的写动作被后端拒绝（account_not_active）；界面不显示假成功。
    // 带上 csrftoken cookie（CSRF_COOKIE_HTTPONLY=False，同源可读），否则先撞 CSRF。
    const result = await pageB.evaluate(async (id) => {
      const csrf = (document.cookie.match(/(?:^|;\s*)csrftoken=([^;]*)/) ?? [])[1] ?? ''
      const r = await fetch(`/api/v1/listings/${id}/favorite/`, {
        method: 'POST',
        headers: { 'X-CSRFToken': csrf },
      })
      return { status: r.status, body: await r.json().catch(() => ({})) }
    }, listingId)
    expect(result.status).toBe(403)
    expect(result.body.code).toBe('account_not_active')

    await ctxA.close()
    await ctxB.close()
  })

  test('退出后私有页面不可达且无旧数据残留', async ({ page }) => {
    const email = uniqueEmail('logout')
    await registerVerifyLogin(page, email)
    await publishSubmitGetId(page, `E2E退出商品 ${Date.now()}`)

    // 私有数据已渲染
    await page.goto('/mine')
    await expect(page.getByText('E2E退出商品').first()).toBeVisible()

    await page.goto('/settings')
    await page.getByRole('button', { name: '退出登录' }).click()
    await page.getByRole('dialog').getByRole('button', { name: '退出', exact: true }).click()
    await expect(page).toHaveURL(/\/login/)

    // 退出后：私有页被守卫拦截，界面不再渲染旧数据
    await page.goto('/mine')
    await expect(page).toHaveURL(/\/login/)
    await expect(page.getByText('E2E退出商品')).not.toBeVisible()
    await page.goto('/favorites')
    await expect(page).toHaveURL(/\/login/)
  })
})
