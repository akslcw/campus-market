import { test, expect } from '@playwright/test'

test.describe('认证流程', () => {
  test('未登录访问私有页跳转登录', async ({ page }) => {
    await page.goto('/mine')
    await expect(page).toHaveURL(/\/login/)
  })

  test('注册后进入验证邮箱页', async ({ page }) => {
    await page.goto('/register')
    await page.getByLabel('邮箱').fill('newuser@example.com')
    await page.getByLabel('密码').fill('password123')
    await page.getByRole('button', { name: '注册' }).click()
    await expect(page).toHaveURL(/\/verify-email/)
    await expect(page.getByRole('heading', { name: '验证邮箱' })).toBeVisible()
  })

  test('登录失败提示错误、不进入系统', async ({ page }) => {
    await page.goto('/login')
    await page.getByLabel('邮箱').fill('nobody@example.com')
    await page.getByLabel('密码').fill('wrong-pass')
    await page.getByRole('button', { name: '登录' }).click()
    await expect(page.getByText('邮箱或密码不正确。')).toBeVisible()
  })

  test('登录成功进入首页并显示昵称', async ({ page }) => {
    await page.goto('/login')
    await page.getByLabel('邮箱').fill('seller@example.com')
    await page.getByLabel('密码').fill('password123')
    await page.getByRole('button', { name: '登录' }).click()
    await expect(page).toHaveURL('/')
    await expect(page.getByText('示例卖家')).toBeVisible()
  })

  test('重置密码页加载后展示提交表单', async ({ page }) => {
    await page.goto('/reset-password?key=reset-key')
    await expect(page.getByRole('heading', { name: '重置密码' })).toBeVisible()
    await expect(page.getByRole('button', { name: '提交重置' })).toBeVisible()
  })
})