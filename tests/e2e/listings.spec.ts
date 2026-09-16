import { test, expect } from '@playwright/test'

test.describe('商品流程', () => {
  test('首页展示已审核商品', async ({ page }) => {
    await page.goto('/')
    await expect(page.getByText('高等数学教材（上册）')).toBeVisible()
  })

  test('搜索过滤商品', async ({ page }) => {
    await page.goto('/')
    const search = page.getByLabel('搜索商品')
    await search.fill('耳机')
    await search.press('Enter')
    await expect(page.getByText('九成新蓝牙耳机')).toBeVisible()
    await expect(page.getByText('高等数学教材（上册）')).not.toBeVisible()
  })

  test('详情页展示价格与卖家', async ({ page }) => {
    await page.goto('/goods/l-1')
    await expect(page.getByRole('heading', { name: '高等数学教材（上册）' })).toBeVisible()
    await expect(page.getByText('示例卖家')).toBeVisible()
    await expect(page.getByText('¥15.00')).toBeVisible()
  })

  test('非公开商品对游客返回“不存在或不可见”', async ({ page }) => {
    // l-999 不存在 → 统一 404，不泄露存在性。
    await page.goto('/goods/l-999')
    await expect(page.getByText('商品不存在或不可见')).toBeVisible()
  })

  test('登录后发布草稿并在“我的商品”可见', async ({ page }) => {
    await page.goto('/login')
    await page.getByLabel('邮箱').fill('seller@example.com')
    await page.getByLabel('密码').fill('password123')
    await page.getByRole('button', { name: '登录' }).click()
    await expect(page).toHaveURL('/')

    await page.goto('/publish')
    await page.getByLabel('标题').fill('测试商品标题XYZ')
    await page.getByLabel('描述').fill('这条是端到端测试用草稿。')
    await page.getByLabel('价格（元）').fill('12.34')
    await page.getByLabel('分类').selectOption('1')
    await page.getByLabel('成色').selectOption('GOOD')
    await page.getByRole('button', { name: '保存草稿' }).click()

    await expect(page).toHaveURL(/\/mine/)
    await expect(page.getByText('测试商品标题XYZ')).toBeVisible()
  })
})