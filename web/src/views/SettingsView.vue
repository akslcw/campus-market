<script setup lang="ts">
import { reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { listingsApi } from '@/api/listings'
import { ApiError } from '@/api/types'
import { useSession } from '@/stores/session'
import { useAsync } from '@/composables/useAsync'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseInput from '@/components/ui/BaseInput.vue'
import BaseDialog from '@/components/ui/BaseDialog.vue'

const router = useRouter()
const session = useSession()

const profile = useAsync((ctx) => listingsApi.getProfile(ctx))
void profile.run()

const nickname = reactive({ value: '' })
const saving = ref(false)
const savedMsg = ref('')
const confirmLogout = ref(false)

watch(
  () => profile.data.value,
  (d) => {
    if (d) nickname.value = d.nickname
  },
)

async function save() {
  if (!nickname.value.trim()) {
    savedMsg.value = '昵称不能为空。'
    return
  }
  saving.value = true
  savedMsg.value = ''
  try {
    await listingsApi.updateProfile(nickname.value.trim())
    savedMsg.value = '已保存。'
  } catch (err) {
    savedMsg.value = err instanceof ApiError ? err.displayMessage : '保存失败。'
  } finally {
    saving.value = false
  }
}

const logoutError = ref('')

async function logout() {
  confirmLogout.value = false
  logoutError.value = ''
  try {
    await session.logout()
  } catch {
    // 服务端注销请求失败：本地状态已清理，但必须诚实告知，不假称服务端已注销。
    logoutError.value = '本地已退出并清理数据，但服务端注销请求失败（可能网络异常）；服务端会话会在过期后失效。'
    return
  }
  await router.replace('/login')
}
</script>

<template>
  <div class="settings">
    <section class="card">
      <h1 class="form-title">设置</h1>
      <p class="muted">邮箱：{{ session.state.user?.email || '—' }}</p>
      <BaseInput v-model="nickname.value" label="昵称" autocomplete="nickname" />
      <p v-if="savedMsg" class="muted" role="status">{{ savedMsg }}</p>
      <BaseButton :loading="saving" block @click="save">保存昵称</BaseButton>
    </section>

    <section class="card stack" style="margin-top: 16px">
      <RouterLink to="/terms">交易说明</RouterLink>
      <RouterLink to="/privacy">隐私说明</RouterLink>
      <span class="muted">账号注销入口待后端（O05）冻结后开放，本批不做假入口。</span>
    </section>

    <div style="margin-top: 16px">
      <div v-if="logoutError" class="notice" role="alert">{{ logoutError }}</div>
      <BaseButton variant="danger" block @click="confirmLogout = true">退出登录</BaseButton>
    </div>

    <BaseDialog :open="confirmLogout" title="退出登录" @close="confirmLogout = false">
      <p>确定退出当前账号吗？退出后将清空本地私有状态。</p>
      <div class="row" style="margin-top: 12px">
        <BaseButton variant="outline" block @click="confirmLogout = false">取消</BaseButton>
        <BaseButton variant="danger" block @click="logout">退出</BaseButton>
      </div>
    </BaseDialog>
  </div>
</template>

<style scoped>
.settings {
  padding: 0 16px;
}
</style>