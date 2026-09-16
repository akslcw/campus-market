<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useSession } from '@/stores/session'
import { allauthApi } from '@/api/allauth'
import { ApiError } from '@/api/types'
import { safeNextPath } from '@/composables/utils'
import BaseInput from '@/components/ui/BaseInput.vue'
import BaseButton from '@/components/ui/BaseButton.vue'

const route = useRoute()
const router = useRouter()
const session = useSession()

const key = ref('')
const keyFromLink = ref(false)
const checking = ref(false)
const submitting = ref(false)
const error = ref('')
const emailPreview = ref('')
const verified = ref(false)

const next = safeNextPath((history.state && (history.state as { next?: unknown }).next) ?? route.query.next)

async function checkKey(k?: string) {
  const target = k || key.value.trim()
  if (!target) return
  checking.value = true
  error.value = ''
  try {
    const res = await allauthApi.verifyEmailKey(target)
    emailPreview.value = res.data?.email ?? ''
    keyFromLink.value = true
    // 已在 GET 侧校验通过；是否自动完成取决于后端合约，这里保持由用户确认提交。
  } catch (err) {
    error.value = err instanceof ApiError ? err.displayMessage : '验证链接无效。'
  } finally {
    checking.value = false
  }
}

async function submitVerify() {
  if (!key.value.trim()) {
    error.value = '请先输入验证码。'
    return
  }
  submitting.value = true
  error.value = ''
  try {
    await session.submitEmailVerification(key.value.trim())
    // 验证成功不会自动登录（后端 LOGIN_ON_EMAIL_CONFIRMATION=False），引导去登录。
    verified.value = true
    await router.replace({ path: '/login', query: next ? { next } : {} })
  } catch (err) {
    error.value = err instanceof ApiError ? err.displayMessage : '验证失败，请重试。'
  } finally {
    submitting.value = false
  }
}

onMounted(async () => {
  // 邮件链接一次性 key：读取后立即从地址栏清除，不写入日志/缓存。
  const linkKey = typeof route.query.key === 'string' ? route.query.key : undefined
  if (linkKey) {
    key.value = linkKey
    if (history.replaceState) {
      history.replaceState(history.state, '', '/verify-email')
    }
    await checkKey(linkKey)
  }
})
</script>

<template>
  <section class="card">
    <h1 class="form-title">验证邮箱</h1>

    <div v-if="verified" class="notice">邮箱已验证，正在跳转…</div>

    <template v-else-if="keyFromLink && emailPreview">
      <p class="form-sub">确认验证邮箱 <strong>{{ emailPreview }}</strong> 吗？</p>
      <div v-if="error" class="notice" role="alert">{{ error }}</div>
      <BaseButton block :loading="submitting" @click="submitVerify">确认验证</BaseButton>
    </template>

    <template v-else>
      <p class="form-sub">请输入邮件中的验证码/链接，或从验证邮件直接进入。</p>
      <BaseInput v-model="key" label="验证码" placeholder="邮件中的验证码" :error="error" />
      <BaseButton block :loading="checking" @click="checkKey()">校验</BaseButton>
      <div class="stack" style="margin-top: 16px">
        <BaseButton variant="outline" block :loading="submitting" @click="submitVerify">提交验证</BaseButton>
        <p class="muted">未收到邮件？本批次仅支持登录态下重发（后端是否支持匿名重发取决于 P05 冻结的验证模式）。</p>
      </div>
    </template>
  </section>
</template>