import { expect, test } from '@playwright/test'
import { registerVerifyLogin, uniqueEmail } from './helpers'

/**
 * LT-F2 #5：移动布局 / 键盘导航 / Reka 弹层焦点与错误恢复。
 * 跑在真实后端；不依赖 TOTP/admin。
 */
test.describe('移动布局与可访问性', () => {
  test('360px 视图下关键页无横向溢出', async ({ page }) => {
    // 用 test 内 viewport 覆盖到 360
    await page.setViewportSize({ width: 360, height: 800 })
    const pages = ['/', '/login', '/register', '/forgot-password']
    for (const p of pages) {
      await page.goto(p)
      await expect(page.locator('body')).toBeVisible()
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
      expect(overflow, `${p} 横向溢出 ${overflow}px`).toBeLessThanOrEqual(1)
    }
  })

  test('键盘可完成登录（Tab 聚焦 + Enter 提交 + 回车触发）', async ({ page }) => {
    const email = uniqueEmail('kbd')
    await registerVerifyLogin(page, email)
    // 退出，再纯键盘登录
    await page.goto('/settings')
    await page.getByRole('button', { name: '退出登录' }).click()
    await page.getByRole('dialog').getByRole('button', { name: '退出', exact: true }).click()
    await expect(page).toHaveURL(/\/login/)

    await page.getByLabel('邮箱').focus()
    await page.keyboard.type(email)
    await page.keyboard.press('Tab')
    await page.keyboard.type('E2e-Smoke-Passw0rd!')
    await page.keyboard.press('Enter') // 表单提交
    await expect(page).toHaveURL('/')
  })

  test('退出对话框 Escape 关闭、焦点返回触发按钮', async ({ page }) => {
    const email = uniqueEmail('focus')
    await registerVerifyLogin(page, email)
    await page.goto('/settings')
    const trigger = page.getByRole('button', { name: '退出登录' })
    await trigger.click()
    const dialog = page.getByRole('dialog')
    await expect(dialog).toBeVisible()
    // 焦点进入对话框内部
    const focusedInDialog = await page.evaluate(() => {
      const d = document.querySelector('[role="dialog"]')
      return d ? d.contains(document.activeElement) : false
    })
    expect(focusedInDialog).toBe(true)

    await page.keyboard.press('Escape')
    await expect(dialog).not.toBeVisible()
    await expect(trigger).toBeFocused()
  })

  test('错误表单恢复后可重新提交（校验失败 → 修正 → 成功）', async ({ page }) => {
    const email = uniqueEmail('retry')
    await page.goto('/register')
    await page.getByLabel('邮箱').fill(email)
    await page.getByLabel('密码').fill('short')
    await page.getByRole('button', { name: '注册' }).click()
    // 密码过短 → 字段错误可见，表单仍可用（能修正重提）
    await expect(page.locator('[role="alert"]').first()).toBeVisible()
    await page.getByLabel('密码').fill('E2e-Smoke-Passw0rd!')
    await page.getByRole('button', { name: '注册' }).click()
    await expect(page).toHaveURL(/\/verify-email/)
  })
})