import { expect, test } from '@playwright/test'
import { registerVerifyLogin, uniqueEmail } from './helpers'

/**
 * 跨浏览器核心冒烟（Firefox/WebKit）：只用真实后端+真实 Mailpit 的普通用户链路，
 * 不涉及 TOTP/admin（管理员链路在 Chromium 全链里）。证明 SPA 在非 Chromium 引擎上
 * 可用，并为每个引擎记录真实覆盖或环境限制。
 */
test.describe('跨浏览器核心冒烟', () => {
  test('注册→验证→登录→首页可见', async ({ page }) => {
    const email = uniqueEmail('smoke')
    // 先确认首页与登录页可渲染（无数据依赖）
    await page.goto('/login')
    await expect(page.getByRole('heading', { name: '登录' })).toBeVisible()
    await page.getByRole('link', { name: '没有账号？去注册' }).click()
    await expect(page.getByRole('heading', { name: '注册' })).toBeVisible()

    await registerVerifyLogin(page, email)
    await expect(page).toHaveURL('/')
    await expect(page.getByRole('link', { name: '登录' })).not.toBeVisible()
  })

  test('首页搜索与分类在非 Chromium 引擎可用', async ({ page }) => {
    await page.goto('/')
    await expect(page.getByLabel('搜索商品')).toBeVisible()
    await expect(page.getByRole('link', { name: '校园集市' })).toBeVisible()
  })
})