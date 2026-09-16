import { expect, test } from '@playwright/test'
import { approveListingInAdmin, loginOpsWithTotp } from './admin'
import { PNG_1PX, registerVerifyLogin, uniqueEmail } from './helpers'

/**
 * 真实后端：审核与第二用户可见性。
 * A 用户发布并提交审核 → B 用户（第二账号）不可见（列表/直达均不可见）→
 * 运营账号经真实管理页面（allauth 登录 + 强制 TOTP 注册 + admin 审核动作）审批 →
 * B 用户可见并可收藏。全程真实浏览器页面，不以 service 调用代替管理员链路。
 */

async function publishAndSubmit(page: import('@playwright/test').Page, title: string): Promise<string> {
  await page.goto('/publish')
  await page.locator('input[type="file"]').setInputFiles({ name: 'photo.png', mimeType: 'image/png', buffer: PNG_1PX })
  await expect(page.locator('.uploader__item img')).toHaveCount(1)
  await page.getByLabel('标题').fill(title)
  await page.getByLabel('描述').fill('可见性测试商品。')
  await page.getByLabel('价格（元）').fill('9.90')
  await page.getByLabel('分类').selectOption({ index: 1 })
  await page.getByLabel('成色').selectOption('LIKE_NEW')
  await page.getByRole('button', { name: '保存草稿' }).click()
  await expect(page).toHaveURL(/\/mine/)
  await page.getByRole('button', { name: '提交审核' }).click()
  await expect(page.getByText('待审').first()).toBeVisible()
  // 从“我的商品”条目的编辑链接取真实商品 ID
  const href = await page.getByRole('link', { name: new RegExp(title) }).getAttribute('href')
  const id = href?.match(/\/goods\/([^/]+)\/edit/)?.[1]
  if (!id) throw new Error(`无法从编辑链接解析商品 id：${href}`)
  return id
}

test.describe('真实后端：审核与可见性', () => {
  test('待审商品对第二用户不可见，审批后可见', async ({ browser }) => {
    const title = `E2E可见性商品 ${Date.now()}`
    const emailA = uniqueEmail('seller')
    const emailB = uniqueEmail('buyer')

    // A：注册→验证→登录→发布→提交审核
    const ctxA = await browser.newContext()
    const pageA = await ctxA.newPage()
    await registerVerifyLogin(pageA, emailA)
    const listingId = await publishAndSubmit(pageA, title)

    // B：注册→验证→登录；待审商品在列表与直达链接均不可见
    const ctxB = await browser.newContext()
    const pageB = await ctxB.newPage()
    await registerVerifyLogin(pageB, emailB)
    await pageB.goto('/')
    await expect(pageB.getByText(title)).not.toBeVisible()
    await pageB.goto(`/goods/${listingId}`)
    await expect(pageB.getByText('商品不存在或不可见')).toBeVisible()

    // 运营审批：真实管理页面链路（登录 → 强制 TOTP 注册 → admin 审核动作）
    // 后台是桌面端 UI（Unfold 在小视口把动作折叠进菜单），用桌面视口。
    const ctxOps = await browser.newContext({ viewport: { width: 1280, height: 800 } })
    const pageOps = await ctxOps.newPage()
    await loginOpsWithTotp(pageOps)
    await approveListingInAdmin(pageOps, listingId)
    await ctxOps.close()

    // 审批后：B 在首页列表可见、直达详情可见、可收藏
    await pageB.goto('/')
    await expect(pageB.getByText(title)).toBeVisible()
    await pageB.goto(`/goods/${listingId}`)
    await expect(pageB.getByRole('heading', { name: title })).toBeVisible()
    await pageB.getByRole('button', { name: '收藏' }).click()
    await expect(pageB.getByRole('button', { name: '取消收藏' })).toBeVisible()
    await pageB.goto('/favorites')
    await expect(pageB.getByText(title)).toBeVisible()

    await ctxA.close()
    await ctxB.close()
  })
})
