import { expect, test } from '@playwright/test'
import { E2E_PASSWORD, PNG_1PX, registerVerifyLogin, uniqueEmail } from './helpers'

/**
 * 真实后端闭环：注册 → Mailpit 验证邮件 → 验证 → 登录 → 上传图片 →
 * 发布草稿 → 提交审核 → 退出。
 * 全程真实服务（PostgreSQL/Valkey/Mailpit/daphne/vite），无 fixture。
 */

test.describe('真实后端：账号与发布闭环', () => {
  test('注册→验证→登录→上传→草稿→提交审核→退出', async ({ page }) => {
    const email = uniqueEmail('flow')
    await registerVerifyLogin(page, email)

    // 上传图片 + 发布
    await page.goto('/publish')
    await expect(page.getByRole('heading', { name: '发布商品' })).toBeVisible()
    await page.locator('input[type="file"]').setInputFiles({
      name: 'photo.png',
      mimeType: 'image/png',
      buffer: PNG_1PX,
    })
    await expect(page.locator('.uploader__item img')).toHaveCount(1)

    const title = `E2E真实联调商品 ${Date.now()}`
    await page.getByLabel('标题').fill(title)
    await page.getByLabel('描述').fill('真实后端端到端测试草稿。')
    await page.getByLabel('价格（元）').fill('12.34')
    await page.getByLabel('分类').selectOption({ index: 1 })
    await page.getByLabel('成色').selectOption('GOOD')
    await page.getByRole('button', { name: '保存草稿' }).click()

    // 草稿出现在“我的商品”
    await expect(page).toHaveURL(/\/mine/)
    await expect(page.getByText(title)).toBeVisible()
    await expect(page.getByText('草稿').first()).toBeVisible()

    // 提交审核 → 待审
    await page.getByRole('button', { name: '提交审核' }).click()
    await expect(page.getByText('待审').first()).toBeVisible()

    // 退出登录（Reka 对话框确认）
    await page.goto('/settings')
    await page.getByRole('button', { name: '退出登录' }).click()
    const dialog = page.getByRole('dialog')
    await expect(dialog).toBeVisible()
    await dialog.getByRole('button', { name: '退出', exact: true }).click()
    await expect(page).toHaveURL(/\/login/)

    // 退出后私有页不可达：访问 /mine 被守卫送回登录
    await page.goto('/mine')
    await expect(page).toHaveURL(/\/login/)
  })

  test('忘记密码→Mailpit 重置链接→设置新密码→新密码可登录', async ({ page }) => {
    const email = uniqueEmail('reset')
    await registerVerifyLogin(page, email)

    // 退出后走忘记密码
    await page.goto('/settings')
    await page.getByRole('button', { name: '退出登录' }).click()
    await page.getByRole('dialog').getByRole('button', { name: '退出', exact: true }).click()
    await expect(page).toHaveURL(/\/login/)

    await page.goto('/forgot-password')
    await page.getByLabel('邮箱').fill(email)
    await page.getByRole('button', { name: '发送重置链接' }).click()
    await expect(page.getByText('若该邮箱存在，重置链接已发送')).toBeVisible()

    const { waitForMailText, extractFlowLink } = await import('./helpers')
    const mail = await waitForMailText(email, 'Password Reset')
    const link = extractFlowLink(mail, '/reset-password')
    await page.goto(link)
    await expect(page).toHaveURL(/\/reset-password$/)

    const newPassword = 'E2e-Reset-Passw0rd!'
    await page.getByLabel('新密码', { exact: true }).fill(newPassword)
    await page.getByLabel('确认新密码').fill(newPassword)
    await page.getByRole('button', { name: '提交重置' }).click()
    // 重置成功不自动登录
    await expect(page).toHaveURL(/\/login/)

    // 旧密码失效、新密码可登录
    await page.getByLabel('邮箱').fill(email)
    await page.getByLabel('密码').fill(E2E_PASSWORD)
    await page.getByRole('button', { name: '登录' }).click()
    // 旧密码已被重置：登录失败并展示错误（不断言具体文案，属后端输出）
    await expect(page.locator('[role="alert"]')).toBeVisible()
    await expect(page).toHaveURL(/\/login/)

    await page.getByLabel('密码').fill(newPassword)
    await page.getByRole('button', { name: '登录' }).click()
    await expect(page).toHaveURL('/')
  })
})
