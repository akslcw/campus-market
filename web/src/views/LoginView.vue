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
    await session.login(email.value, password.value)
    if (session.state.status === 'pending-verify') {
      await router.replace({ path: '/verify-email', state: { next: safeNextPath(route.query.next) } })
      return
    }
    await goNext()
  } catch (err) {
    if (err instanceof ApiError) {
      const fe = { email: err.fieldMessage('email') ?? '', password: err.fieldMessage('password') ?? '' }
      fieldErrors.value = fe
      generalError.value = fe.email || fe.password ? '' : err.displayMessage
      if (err.pendingVerifyEmail) {
        await router.replace({ path: '/verify-email', state: { next: safeNextPath(route.query.next) } })
      }
    } else {
      generalError.value = '登录失败，请稍后重试。'
    }
  } finally {
    loading.value = false
  }
}

async function goNext() {
  const next = safeNextPath(route.query.next) ?? '/'
  await router.replace(next)
}
</script>

<template>
  <section class="card">
    <h1 class="form-title">登录</h1>
    <p class="form-sub">使用邮箱与密码登录校园集市。</p>
    <form @submit.prevent="onSubmit">
      <BaseInput v-model="email" label="邮箱" type="email" autocomplete="email" placeholder="you@example.com" :error="fieldErrors.email" />
      <BaseInput v-model="password" label="密码" type="password" autocomplete="current-password" :error="fieldErrors.password" />
      <div v-if="generalError" class="notice" role="alert">{{ generalError }}</div>
      <BaseButton type="submit" block :loading="loading">登录</BaseButton>
    </form>
    <div class="stack" style="margin-top: 16px">
      <RouterLink to="/forgot-password" class="muted">忘记密码？</RouterLink>
      <RouterLink to="/register">没有账号？去注册</RouterLink>
    </div>
  </section>
</template>