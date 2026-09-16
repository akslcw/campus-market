import { expect, type Page } from '@playwright/test'
import { BACKEND_URL, RUN_ROOT, currentRun } from './helpers'
import { lastTotpStep, markTotpStepUsed, nextUsableStep } from './run-context'
import { totpCode } from './totp'

/**
 * 真实管理页面链路（LT-F2 #4）：本运行专属运营账号经 allauth 登录 →
 * TOTP 认证（密钥由 globalSetup 预置进 Authenticator，代码由测试生成，不输出）→
 * Django admin 执行审核动作。不以 service 调用代替管理页面。
 */

/** 一次登录最多提交几次验证码。有界是硬要求：失败预算用完会把账号锁住。 */
const MAX_TOTP_SUBMISSIONS = 3

/** 服务端在失败预算用尽时渲染的错误文案（allauth `too_many_login_attempts`）。 */
const RATE_LIMITED_TEXT = 'Too many failed login attempts. Try again later.'

const MFA_PATH = '/2fa/authenticate'

/**
 * 在 authenticate 页提交 TOTP 码。
 *
 * 后端 `MFA_TOTP_TOLERANCE=0`（没有 ±1 容差），allauth 另有两道会咬到测试的约束，
 * 都已在 `api/campus_market_api/core/tests/test_staff_mfa_enrollment.py` 的
 * `TestTheCodeBudgetTheHarnessMustRespect` 里被显式测过：
 *
 * 1. **重放保护**：同一 30s 窗口内，同一个码第二次提交必被拒——对合法用户也一样。
 * 2. **失败预算**：每次提交都先消耗该账号的 `login_failed` 额度（5 次 / 300s），只有
 *    成功才会清零。额度用尽后连**正确**的码也会被拒（`too_many_login_attempts`）。
 *
 * 旧的"算一个码 → 失败就重算 → 再试"循环正好踩中这两条：同一窗口里重放必被拒，被拒
 * 又继续吃预算，几次之后账号被锁——表现就是"TOTP 偶发失败"。现在的做法是：用
 * `nextUsableStep` 挑一个**没用过、且离窗口两端都留有余量**的时间步，提交那一步的码，
 * 并在提交前就把这一步记进运行上下文。代价是偶尔多等几秒，换来的是"每次提交都是服务端
 * 此刻应当接受的码"：可避免的失败被消除，剩下的失败才是真的失败。
 *
 * 校验强度没有放宽：容差仍是 0，重放保护仍在，重试仍有界（3 次）。
 * 成败判据是**页面是否离开认证页**（`form_valid` 会跳转，`form_invalid` 原地重渲染），
 * 页面上的文案只用来把诊断写清楚——文案匹配失败只会让错误信息少一句话，绝不会把失败
 * 判成通过。
 */
async function submitTotpCode(page: Page, secret: string): Promise<void> {
  for (let attempt = 0; attempt < MAX_TOTP_SUBMISSIONS; attempt++) {
    const { step, waitMs } = nextUsableStep(Date.now(), lastTotpStep(RUN_ROOT))
    if (waitMs > 0) await page.waitForTimeout(waitMs)
    // 先记账再提交：这一步无论结果如何都不再使用，重试只会用更新的步。
    markTotpStepUsed(RUN_ROOT, step)
    const code = totpCode(secret, step * 30_000)

    await Promise.all([
      page.waitForResponse((r) => r.url().includes(MFA_PATH), { timeout: 20_000 }),
      (async () => {
        await page.locator('input[name="code"]').fill(code)
        await page.locator('button[type="submit"]').first().click()
      })(),
    ])

    // 通过 → 离开认证页；未通过 → 原地重渲染（仍是认证页）。
    const accepted = await page
      .waitForURL((url) => !url.pathname.includes(MFA_PATH), { timeout: 20_000 })
      .then(() => true)
      .catch(() => false)
    if (accepted) {
      // 只报时间步号（不是凭据、也不是验证码）：CI 日志里因此能看出每次登录各自用掉了
      // 一个不同的步——重放保护下同一个步不可能提交两次，步号就是"没有靠重试撞校验"的证据。
      process.stdout.write(`[totp] 认证通过，用掉时间步 ${step}（第 ${attempt + 1} 次提交）\n`)
      return
    }

    const shown = await errorTexts(page)
    if (shown.some((text) => text.includes(RATE_LIMITED_TEXT))) {
      // 额度用尽是账号级的锁（300s），再试既无意义也会把后面的用例一起拖挂。
      throw new Error(
        'TOTP 失败预算已用尽（allauth 每账号 5 次 / 300s），本账号的 MFA 步骤已被锁定。' +
          '这是重复提交或测试顺序造成的，不是验证码算错；不要靠放宽 MFA 校验绕过。',
      )
    }
    // 其他拒绝（incorrect_code、窗口边界）才值得换一个更新的时间步再试一次。
  }
  const shown = await errorTexts(page)
  throw new Error(
    `TOTP 认证连续 ${MAX_TOTP_SUBMISSIONS} 次失败，已用尽重试上限，不继续尝试。` +
      `服务端提示：${shown.length > 0 ? shown.join(' | ') : '（页面未给出可读错误）'}`,
  )
}

/** 页面上渲染出来的表单错误文案（拿不到就返回空数组，不影响成败判定）。 */
async function errorTexts(page: Page): Promise<string[]> {
  return page
    .locator('.errorlist li')
    .allInnerTexts()
    .then((texts) => texts.map((t) => t.trim()).filter(Boolean))
    .catch(() => [])
}

/** 登录运营账号并完成 TOTP 挑战，最终确认可访问 /admin/。 */
export async function loginOpsWithTotp(page: Page): Promise<void> {
  const { opsEmail, opsPassword, opsTotpSecret } = currentRun()

  await page.goto(`${BACKEND_URL}/admin/`)
  // DJANGO_ADMIN_FORCE_ALLAUTH：admin 登录跳 allauth 登录页
  await expect(page).toHaveURL(/\/accounts\/login\//)
  await page.locator('input[name="login"]').fill(opsEmail)
  await page.locator('input[name="password"]').fill(opsPassword)
  await page.locator('button[type="submit"]').first().click()

  // 已预置 TOTP 设备 → 进入验证码挑战
  await expect(page).toHaveURL(/\/accounts\/2fa\/authenticate/, { timeout: 15_000 })
  await submitTotpCode(page, opsTotpSecret)

  // TOTP 通过后 allauth 可能落到 /admin/ 或一次性 recovery-codes 页；不依赖具体跳转，
  // 显式回到 admin 并确认未被再次送进 2fa（那次是真正的"未通过"信号）。
  await page.goto(`${BACKEND_URL}/admin/`)
  await expect(page).toHaveURL(/\/admin\//, { timeout: 15_000 })
  await expect(page).not.toHaveURL(/\/accounts\/2fa\//)
}

/** 在 admin 的商品详情页执行"Approve this listing"。 */
export async function approveListingInAdmin(page: Page, listingId: string): Promise<void> {
  await page.goto(`${BACKEND_URL}/admin/listings/listing/${listingId}/change/`)
  await expect(page).toHaveURL(new RegExp(`/admin/listings/listing/${listingId}/change/`))
  // Unfold detail action：非 dialog 动作是直接链接
  await page.getByRole('link', { name: 'Approve this listing' }).click()
  // 动作执行后回到详情/列表；以审批状态可见为准
  await expect(page.getByText('APPROVED').first()).toBeVisible({ timeout: 15_000 })
}
