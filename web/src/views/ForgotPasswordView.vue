<script setup lang="ts">
import { ref } from 'vue'
import { allauthApi } from '@/api/allauth'
import { ApiError } from '@/api/types'
import BaseInput from '@/components/ui/BaseInput.vue'
import BaseButton from '@/components/ui/BaseButton.vue'

const email = ref('')
const loading = ref(false)
const sent = ref(false)
const error = ref('')

async function onSubmit() {
  error.value = ''
  loading.value = true
  try {
    await allauthApi.requestPasswordReset(email.value)
    // 防枚举：提交成功与否都用中性口径。
    sent.value = true
  } catch (err) {
    error.value = err instanceof ApiError ? err.displayMessage : '请求失败，请稍后重试。'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <section class="card">
    <h1 class="form-title">忘记密码</h1>
    <p v-if="!sent" class="form-sub">输入注册邮箱，我们将发送重置链接。</p>
    <form v-if="!sent" @submit.prevent="onSubmit">
      <BaseInput v-model="email" label="邮箱" type="email" autocomplete="email" :error="error" />
      <BaseButton type="submit" block :loading="loading">发送重置链接</BaseButton>
    </form>
    <div v-else class="notice" role="status">
      若该邮箱存在，重置链接已发送，请查收邮件。 <a href="/login">返回登录</a>
    </div>
  </section>
</template>