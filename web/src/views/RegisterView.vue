<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useSession } from '@/stores/session'
import { ApiError } from '@/api/types'
import { safeNextPath } from '@/composables/utils'
import BaseInput from '@/components/ui/BaseInput.vue'
import BaseButton from '@/components/ui/BaseButton.vue'

const route = useRoute()
const router = useRouter()
const session = useSession()

const email = ref('')
const password = ref('')
const fieldErrors = ref<Record<string, string>>({})
const generalError = ref('')
const loading = ref(false)

async function onSubmit() {
  fieldErrors.value = {}
  generalError.value = ''
  loading.value = true
  try {
    await session.signup(email.value, password.value)
    // 注册后通常进入邮箱验证流程（401 pending verify_email）。
    await router.replace({ path: '/verify-email', state: { next: safeNextPath(route.query.next) } })
  } catch (err) {
    if (err instanceof ApiError) {
      const fe = { email: err.fieldMessage('email') ?? '', password: err.fieldMessage('password') ?? '' }
      fieldErrors.value = fe
      generalError.value = fe.email || fe.password ? '' : err.displayMessage
      if (err.pendingVerifyEmail) {
        await router.replace({ path: '/verify-email', state: { next: safeNextPath(route.query.next) } })
      }
    } else {
      generalError.value = '注册失败，请稍后重试。'
    }
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <section class="card">
    <h1 class="form-title">注册</h1>
    <p class="form-sub">注册后需验证邮箱方可交易。</p>
    <form @submit.prevent="onSubmit">
      <BaseInput v-model="email" label="邮箱" type="email" autocomplete="email" placeholder="you@example.com" :error="fieldErrors.email" />
      <BaseInput v-model="password" label="密码" type="password" autocomplete="new-password" :error="fieldErrors.password" />
      <div v-if="generalError" class="notice" role="alert">{{ generalError }}</div>
      <BaseButton type="submit" block :loading="loading">注册</BaseButton>
    </form>
    <div class="stack" style="margin-top: 16px">
      <RouterLink to="/login">已有账号？去登录</RouterLink>
      <p class="muted">注册即表示同意<a href="/terms">交易说明</a>与<a href="/privacy">隐私说明</a>。</p>
    </div>
  </section>
</template>