<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useSession } from '@/stores/session'
import { allauthApi } from '@/api/allauth'
import { ApiError } from '@/api/types'
import BaseInput from '@/components/ui/BaseInput.vue'
import BaseButton from '@/components/ui/BaseButton.vue'

const route = useRoute()
const router = useRouter()
const session = useSession()

const key = ref('')
const phase = ref<'checking' | 'form' | 'invalid'>('checking')
const password = ref('')
const password2 = ref('')
const fieldError = ref('')
const generalError = ref('')
const loading = ref(false)

async function checkKey(k: string) {
  loading.value = true
  try {
    await allauthApi.checkPasswordResetKey(k)
    phase.value = 'form'
  } catch (err) {
    phase.value = 'invalid'
    generalError.value = err instanceof ApiError ? err.displayMessage : '重置链接无效或已过期。'
  } finally {
    loading.value = false
  }
}

async function onSubmit() {
  fieldError.value = ''
  generalError.value = ''
  if (password.value !== password2.value) {
    fieldError.value = '两次输入的密码不一致。'
    return
  }
  loading.value = true
  try {
    await session.submitPasswordReset(key.value, password.value)
    await router.replace('/login')
  } catch (err) {
    if (err instanceof ApiError) {
      fieldError.value = err.fieldMessage('password') ?? err.fieldMessage('key') ?? ''
      generalError.value = err.displayMessage
    } else {
      generalError.value = '重置失败，请重试。'
    }
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  // 邮件链接一次性 key：读取后立即从地址栏清除。
  const linkKey = typeof route.query.key === 'string' ? route.query.key : undefined
  if (linkKey) {
    key.value = linkKey
    if (history.replaceState) history.replaceState(history.state, '', '/reset-password')
    void checkKey(linkKey)
  } else {
    phase.value = 'form' // 备用：允许用户手动粘贴 key（同一接口，GET 校验在 check 时完成）
  }
})
</script>

<template>
  <section class="card">
    <h1 class="form-title">重置密码</h1>

    <div v-if="phase === 'checking'">
      <p class="form-sub">正在校验重置链接…</p>
      <p class="muted"><BaseButton variant="outline" block :loading="loading" @click="checkKey(key)">重新校验</BaseButton></p>
    </div>

    <div v-else-if="phase === 'invalid'">
      <div class="notice" role="alert">{{ generalError }}</div>
      <RouterLink to="/forgot-password">重新申请重置链接</RouterLink>
    </div>

    <form v-else @submit.prevent="onSubmit">
      <BaseInput v-model="key" label="重置码" placeholder="邮件中的重置码" />
      <BaseInput v-model="password" label="新密码" type="password" autocomplete="new-password" :error="fieldError" />
      <BaseInput v-model="password2" label="确认新密码" type="password" autocomplete="new-password" />
      <div v-if="generalError" class="notice" role="alert">{{ generalError }}</div>
      <BaseButton type="submit" block :loading="loading">提交重置</BaseButton>
    </form>
  </section>
</template>