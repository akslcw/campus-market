import { test, expect } from '@playwright/test'
import { E2E_PASSWORD, djangoShell, uniqueEmail } from './helpers'

/**
 * 真实聊天链路（S3-01 返工第 6 项）。
 *
 * 用真实 Celery worker/beat 支撑 outbox：消息 POST → on_commit wake → worker 从
 * broker 取 → 投递到 Valkey 组 → 对端 WS 收提示 → REST 补取。不在测试里直接调用
 * dispatcher。三身份：卖家、买家（双方）、陌生人（第三方越权）。
 *
 * 账号与商品用 shell 直接落库（.e2e 库），但**交互与消息链路全走真实浏览器**。
 */

interface Seed {
  seller: string
  buyer: string
  stranger: string
  listing: string
}

function seedChat(): Seed {
  const seller = uniqueEmail('seller')
  const buyer = uniqueEmail('buyer')
  const stranger = uniqueEmail('stranger')
  const py = `
import json
from allauth.account.models import EmailAddress
from campus_market_api.users.models import User
from campus_market_api.listings.models import Listing, Category, SaleStatus, ModerationStatus, ListingCondition

PW = ${JSON.stringify(E2E_PASSWORD)}
def make(email, nick):
    u, _ = User.objects.get_or_create(email=email, defaults={"nickname": nick, "is_active": True})
    u.set_password(PW)
    u.save()
    EmailAddress.objects.update_or_create(user=u, email=email, defaults={"verified": True, "primary": True})
    return u
seller = make(${JSON.stringify(seller)}, "seller")
buyer = make(${JSON.stringify(buyer)}, "buyer")
stranger = make(${JSON.stringify(stranger)}, "stranger")
listing = Listing.objects.create(
    seller=seller, category=Category.objects.first(), title="Chat listing",
    description="for chat", price_cents=100, condition=ListingCondition.GOOD,
    moderation_status=ModerationStatus.APPROVED, sale_status=SaleStatus.ON_SALE,
)
print(json.dumps({"listing": str(listing.pk)}))
`
  const out = djangoShell(py)
  const parsed = JSON.parse(out.trim().split('\n').slice(-1)[0])
  return { seller, buyer, stranger, listing: parsed.listing }
}

function seedMessages(buyerEmail: string, count: number): void {
  const py = `
import uuid
from campus_market_api.messaging.models import Conversation
from campus_market_api.messaging import services
from campus_market_api.users.models import User
buyer = User.objects.get(email=${JSON.stringify(buyerEmail)})
conv = Conversation.objects.get(buyer=buyer)
seller = conv.seller
for i in range(1, ${count} + 1):
    services.send_message(conversation=conv, sender=seller, client_id=uuid.uuid4(), text=f"m{i}", attachment_id=None)
print("seeded")
`
  djangoShell(py)
}

async function login(page: import('@playwright/test').Page, email: string): Promise<void> {
  await page.goto('/login')
  await page.getByLabel('邮箱').fill(email)
  await page.getByLabel('密码').fill(E2E_PASSWORD)
  await page.getByRole('button', { name: '登录' }).click()
  await expect(page).toHaveURL('/')
}

test('两个成员通过 WebSocket 实时收发文字与首条提示', async ({ browser }) => {
  const seed = seedChat()

  const sellerCtx = await browser.newContext({ viewport: { width: 390, height: 844 } })
  const buyerCtx = await browser.newContext({ viewport: { width: 390, height: 844 } })
  const seller = await sellerCtx.newPage()
  const buyer = await buyerCtx.newPage()

  try {
    // 卖家先上线到消息页（WS 已连接）。
    await login(seller, seed.seller)
    await seller.goto('/messages')
    await expect(seller.getByText('暂无会话')).toBeVisible()

    // 买家登录后从商品详情发起会话并发送消息。
    await login(buyer, seed.buyer)
    await buyer.goto(`/goods/${seed.listing}`)
    await buyer.getByRole('button', { name: '发消息' }).click()
    await expect(buyer).toHaveURL(/\/messages\/[0-9a-f-]+/)
    await buyer.getByPlaceholder('输入消息…').fill('你好，还有货吗？')
    await buyer.getByRole('button', { name: '发送' }).click()
    await expect(buyer.getByText('你好，还有货吗？')).toBeVisible()

    // 卖家消息列表应即时出现该会话（conversation.new + message.new 提示），
    // 点进会话看到买家发来的首条消息。
    await expect(seller.getByText('你好，还有货吗？').first()).toBeVisible({ timeout: 15_000 })
    await seller.getByText('你好，还有货吗？').first().click()
    await expect(seller.getByText('你好，还有货吗？').first()).toBeVisible()
  } finally {
    await sellerCtx.close()
    await buyerCtx.close()
  }
})

test('图片消息：卖方在线接收图片、第三方越权读不到', async ({ browser }) => {
  const seed = seedChat()

  const buyerCtx = await browser.newContext({ viewport: { width: 390, height: 844 } })
  const sellerCtx = await browser.newContext({ viewport: { width: 390, height: 844 } })
  const strangerCtx = await browser.newContext({ viewport: { width: 390, height: 844 } })
  const buyer = await buyerCtx.newPage()
  const seller = await sellerCtx.newPage()
  const stranger = await strangerCtx.newPage()

  try {
    // 卖方先上线到消息页（WS 已连接，等待图片提示）。
    await login(seller, seed.seller)
    await seller.goto('/messages')
    await expect(seller.getByText('暂无会话')).toBeVisible()

    await login(buyer, seed.buyer)
    await buyer.goto(`/goods/${seed.listing}`)
    await buyer.getByRole('button', { name: '发消息' }).click()
    await expect(buyer).toHaveURL(/\/messages\/[0-9a-f-]+/)
    const conversationUrl = buyer.url()
    const conversationId = conversationUrl.match(/\/messages\/([0-9a-f-]+)/)?.[1] ?? ''

    // 发送图片：点击“图片”→ 选择文件 → 发送（附件以 CHAT 上传）。
    const png = Buffer.from(
      'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==',
      'base64',
    )
    await buyer.locator('input[type=file]').setInputFiles({ name: 'p.png', mimeType: 'image/png', buffer: png })
    await expect(buyer.locator('img.msg__image')).toBeVisible({ timeout: 15_000 })

    // 卖方消息列表实时出现该会话，点进后能看到图片并成功取到内容（200）。
    await expect(seller.getByRole('link', { name: /buyer/ })).toBeVisible({ timeout: 15_000 })
    await seller.getByRole('link', { name: /buyer/ }).click()
    await expect(seller).toHaveURL(/\/messages\/[0-9a-f-]+/)
    await expect(seller.locator('img.msg__image')).toBeVisible({ timeout: 15_000 })

    const uploadId = await buyer
      .locator('img.msg__image')
      .getAttribute('src')
      .then((s) => s?.match(/uploads\/([0-9a-f-]+)\/content/)?.[1] ?? '')
    const sellerStatus = await seller.evaluate(async (id) => {
      const r = await fetch(`/api/v1/uploads/${id}/content/`)
      return r.status
    }, uploadId)
    expect(sellerStatus).toBe(200)

    // 第三方（已登录）越权读该会话 → 404，附件内容 → 404。
    await login(stranger, seed.stranger)
    const detailStatus = await stranger.evaluate(async (id) => {
      const r = await fetch(`/api/v1/conversations/${id}/`)
      return r.status
    }, conversationId)
    expect(detailStatus).toBe(404)
    const strangerStatus = await stranger.evaluate(async (id) => {
      const r = await fetch(`/api/v1/uploads/${id}/content/`)
      return r.status
    }, uploadId)
    expect(strangerStatus).toBe(404)
  } finally {
    await buyerCtx.close()
    await sellerCtx.close()
    await strangerCtx.close()
  }
})

test('拉黑后不得再发新消息，但历史仍在', async ({ browser }) => {
  const seed = seedChat()

  // 建立会话并发送一条历史消息。
  const buyerCtx = await browser.newContext({ viewport: { width: 390, height: 844 } })
  const buyer = await buyerCtx.newPage()
  try {
    await login(buyer, seed.buyer)
    await buyer.goto(`/goods/${seed.listing}`)
    await buyer.getByRole('button', { name: '发消息' }).click()
    await expect(buyer).toHaveURL(/\/messages\/[0-9a-f-]+/)
    await buyer.getByPlaceholder('输入消息…').fill('历史消息')
    await buyer.getByRole('button', { name: '发送' }).click()
    await expect(buyer.getByText('历史消息')).toBeVisible()

    // 卖家拉黑买家（服务层，无 UI —— O04 尚未实现）。
    const conversationId = buyer.url().match(/\/messages\/([0-9a-f-]+)/)![1]
    const blockPy = `
from campus_market_api.messaging.models import Conversation
from campus_market_api.users.services import block
conv = Conversation.objects.get(pk=${JSON.stringify(conversationId)})
block(conv.seller, conv.buyer)
print("blocked")
`
    djangoShell(blockPy)

    // 买家再发新消息 → interaction_unavailable，不揭晓原因。
    await buyer.getByPlaceholder('输入消息…').fill('还能发货吗')
    await buyer.getByRole('button', { name: '发送' }).click()
    await expect(buyer.getByText('This conversation is not available right now.')).toBeVisible({ timeout: 10_000 })

    // 历史消息仍在可读。
    await expect(buyer.getByText('历史消息')).toBeVisible()
  } finally {
    await buyerCtx.close()
  }
})

test('退出登录后无旧内容（消息页被守卫拦截）', async ({ browser }) => {
  const seed = seedChat()

  const buyerCtx = await browser.newContext({ viewport: { width: 390, height: 844 } })
  const buyer = await buyerCtx.newPage()
  try {
    await login(buyer, seed.buyer)
    await buyer.goto(`/goods/${seed.listing}`)
    await buyer.getByRole('button', { name: '发消息' }).click()
    await expect(buyer).toHaveURL(/\/messages\/[0-9a-f-]+/)
    await buyer.getByPlaceholder('输入消息…').fill('退出前消息')
    await buyer.getByRole('button', { name: '发送' }).click()
    await expect(buyer.getByText('退出前消息')).toBeVisible()

    // 退出登录：清空本地私有状态，跳回登录页。
    await buyer.goto('/settings')
    await buyer.getByRole('button', { name: '退出登录' }).click()
    await buyer.getByRole('button', { name: '退出', exact: true }).click()
    await expect(buyer).toHaveURL(/\/login/)

    // 不渲染旧会话内容。
    await expect(buyer.getByText('退出前消息')).not.toBeVisible()
  } finally {
    await buyerCtx.close()
  }
})

test('历史分页补齐且不重复（种入 50 条后刷新分页）', async ({ browser }) => {
  const seed = seedChat()

  const buyerCtx = await browser.newContext({ viewport: { width: 390, height: 844 } })
  const buyer = await buyerCtx.newPage()
  try {
    await login(buyer, seed.buyer)
    // 先建立会话并发一条我方消息，锚定 seq=1。
    await buyer.goto(`/goods/${seed.listing}`)
    await buyer.getByRole('button', { name: '发消息' }).click()
    await expect(buyer).toHaveURL(/\/messages\/[0-9a-f-]+/)
    await buyer.getByPlaceholder('输入消息…').fill('m0')
    await buyer.getByRole('button', { name: '发送' }).click()
    await expect(buyer.getByText('m0', { exact: true })).toBeVisible()

    // 对方离线期间积累 50 条（seq 2..51）。
    seedMessages(seed.buyer, 50)

    // 刷新：先到最近 30 条（最新为 m50，seq=51），再点“加载更早”补齐；总条数 51 且无重复。
    await buyer.reload()
    await expect(buyer.getByText('m50', { exact: true })).toBeVisible()
    await buyer.getByRole('button', { name: '加载更早' }).click()
    // 最早的 m0（我方首条）在补齐后存在。
    await expect(buyer.getByText('m0', { exact: true })).toBeVisible()

    const count = await buyer.locator('.msg__text').count()
    expect(count).toBe(51)
  } finally {
    await buyerCtx.close()
  }
})

test('断网后对端连发 51 条并恢复网络自动补齐（不刷新）', async ({ browser }) => {
  const seed = seedChat()

  const sellerCtx = await browser.newContext({ viewport: { width: 390, height: 844 } })
  const buyerCtx = await browser.newContext({ viewport: { width: 390, height: 844 } })
  const seller = await sellerCtx.newPage()
  const buyer = await buyerCtx.newPage()

  try {
    await login(buyer, seed.buyer)
    // 建立会话并发一条我方消息，锚定 seq=1。
    await buyer.goto(`/goods/${seed.listing}`)
    await buyer.getByRole('button', { name: '发消息' }).click()
    await expect(buyer).toHaveURL(/\/messages\/[0-9a-f-]+/)
    const conversationId = buyer.url().match(/\/messages\/([0-9a-f-]+)/)![1]
    await buyer.getByPlaceholder('输入消息…').fill('m0')
    await buyer.getByRole('button', { name: '发送' }).click()
    await expect(buyer.getByText('m0', { exact: true })).toBeVisible()

    // 卖家登录（会话成员），作为“对端”通过 HTTP 真发消息。
    await login(seller, seed.seller)

    // 买家断网。
    await buyerCtx.setOffline(true)

    // 对端通过 HTTP 连发 51 条（m1..m51），买家离线收不到任何提示。
    await seller.evaluate(async (id) => {
      const csrf = (document.cookie.match(/(?:^|;\s*)csrftoken=([^;]*)/) ?? [])[1] ?? ''
      for (let i = 1; i <= 51; i++) {
        const r = await fetch(`/api/v1/conversations/${id}/messages/`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
          body: JSON.stringify({ client_id: crypto.randomUUID(), text: `m${i}` }),
        })
        if (r.status !== 201) throw new Error(`send m${i} -> HTTP ${r.status}`)
      }
      return true
    }, conversationId)

    // 恢复网络：不刷新、不点击，WS 重连自动从 lastSeq 补齐全部（52 = 1 + 51）且不重复。
    await buyerCtx.setOffline(false)
    await expect(buyer.getByText('m51', { exact: true })).toBeVisible({ timeout: 20_000 })
    const count = await buyer.locator('.msg__text').count()
    expect(count).toBe(52)
  } finally {
    await sellerCtx.close()
    await buyerCtx.close()
  }
})