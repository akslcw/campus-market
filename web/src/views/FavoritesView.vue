<script setup lang="ts">
import { onBeforeUnmount, reactive, ref } from 'vue'
import { listingsApi } from '@/api/listings'
import { registerPrivateCleanup } from '@/stores/session'
import type { ListingSummary, Paginated } from '@/api/types'
import { ApiError } from '@/api/types'
import ListingCard from '@/components/listings/ListingCard.vue'
import EmptyState from '@/components/ui/EmptyState.vue'
import ErrorState from '@/components/ui/ErrorState.vue'

const state = reactive({ data: null as Paginated<ListingSummary> | null, loading: false, error: '' })
const busy = ref('')

// 登出/换账号与卸载安全（QA-04）：中止在途请求，晚到的旧响应不得写入本页状态。
let loadToken = 0
let controller: AbortController | null = null

function invalidate() {
  loadToken++
  controller?.abort()
  controller = null
  state.data = null
  state.error = ''
  state.loading = false
}
const unregisterCleanup = registerPrivateCleanup(invalidate)
onBeforeUnmount(() => {
  unregisterCleanup()
  invalidate()
})

async function load() {
  const my = ++loadToken
  controller?.abort()
  controller = new AbortController()
  state.loading = true
  state.error = ''
  try {
    const data = await listingsApi.favorites({ signal: controller.signal })
    if (my !== loadToken) return
    state.data = data
  } catch (err) {
    if (my !== loadToken) return
    if (err instanceof DOMException && err.name === 'AbortError') return
    state.error = err instanceof ApiError ? err.displayMessage : '加载失败。'
  } finally {
    if (my === loadToken) state.loading = false
  }
}
void load()

async function remove(id: string) {
  busy.value = id
  try {
    await listingsApi.removeFavorite(id)
    await load()
  } catch {
    /* 保持原状 */
  } finally {
    busy.value = ''
  }
}
</script>

<template>
  <div class="fav">
    <ErrorState v-if="state.error" :message="state.error" retryable @retry="load" />
    <EmptyState v-else-if="!state.loading && (!state.data || state.data.results.length === 0)" title="暂无收藏" description="去逛逛收藏喜欢的商品吧。" action="去逛逛" @action="$router.push('/')" />
    <div v-else class="grid">
      <div v-for="l in state.data?.results ?? []" :key="l.id" class="cell">
        <ListingCard :listing="l" />
        <button class="unfav" :disabled="busy === l.id" @click="remove(l.id)">取消收藏</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.fav {
  padding: 0 16px;
}
.grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 12px;
}
.cell {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.unfav {
  min-height: 36px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--paper);
  color: var(--ink-soft);
  font-size: 13px;
}
</style>