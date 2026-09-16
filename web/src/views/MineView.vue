<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref } from 'vue'
import { listingsApi } from '@/api/listings'
import { registerPrivateCleanup } from '@/stores/session'
import type { ListingSummary } from '@/api/types'
import { ApiError } from '@/api/types'
import { formatPrice } from '@/composables/utils'
import BaseButton from '@/components/ui/BaseButton.vue'
import EmptyState from '@/components/ui/EmptyState.vue'
import ErrorState from '@/components/ui/ErrorState.vue'

const state = reactive({ items: [] as ListingSummary[], loading: false, error: '' })
const busy = ref('')
const tab = ref('全部')

// 审核轴（moderation_status）：DRAFT/PENDING/APPROVED/REJECTED
const TABS = ['全部', '草稿', '待审', '已通过', '已驳回'] as const
const TAB_TO_MODERATION: Record<(typeof TABS)[number], string | null> = {
  全部: null,
  草稿: 'DRAFT',
  待审: 'PENDING',
  已通过: 'APPROVED',
  已驳回: 'REJECTED',
}

function matches(item: ListingSummary): boolean {
  const want = TAB_TO_MODERATION[tab.value as (typeof TABS)[number]]
  if (!want) return true
  return item.moderation_status === want
}

const filtered = computed(() => state.items.filter(matches))

// 登出/换账号与卸载安全（QA-04）：中止在途请求，晚到的旧响应不得写入本页状态。
let loadToken = 0
let controller: AbortController | null = null

function invalidate() {
  loadToken++
  controller?.abort()
  controller = null
  state.items = []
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
    const page = await listingsApi.mine({ signal: controller.signal })
    if (my !== loadToken) return
    state.items = page.results
  } catch (err) {
    if (my !== loadToken) return
    if (err instanceof DOMException && err.name === 'AbortError') return
    state.error = err instanceof ApiError ? err.displayMessage : '加载失败。'
  } finally {
    if (my === loadToken) state.loading = false
  }
}
void load()

async function act(id: string, action: () => Promise<unknown>) {
  busy.value = id
  try {
    await action()
    await load()
  } catch {
    /* 失败刷新列表保持原状 */
  } finally {
    busy.value = ''
  }
}

const moderationLabel: Record<string, string> = {
  DRAFT: '草稿',
  PENDING: '待审',
  APPROVED: '已通过',
  REJECTED: '已驳回',
}

// 上架轴（sale_status）：OFF_SHELF/ON_SALE/RESERVED/SOLD
const saleLabel: Record<string, string> = {
  OFF_SHELF: '未上架',
  ON_SALE: '在售',
  RESERVED: '已预约',
  SOLD: '已售',
}
</script>

<template>
  <div class="mine">
    <div class="tabs">
      <button v-for="t in TABS" :key="t" :class="['tab', tab === t ? 'tab--active' : '']" @click="tab = t">{{ t }}</button>
    </div>

    <ErrorState v-if="state.error" :message="state.error" retryable @retry="load" />
    <EmptyState v-else-if="!state.loading && filtered.length === 0" title="暂无商品" description="去发布你的第一件商品吧。" action="发布" @action="$router.push('/publish')" />
    <ul v-else class="list">
      <li v-for="item in filtered" :key="item.id" class="item">
        <RouterLink :to="`/goods/${item.id}/edit`" class="item__main">
          <div class="item__title">{{ item.title }}</div>
          <div class="item__meta">
            <span class="price">{{ formatPrice(item.price_cents) }}</span>
            <span class="tag">{{ moderationLabel[item.moderation_status ?? ''] ?? item.moderation_status }}</span>
            <span class="tag">{{ saleLabel[item.sale_status ?? ''] ?? item.sale_status }}</span>
          </div>
        </RouterLink>
        <div class="item__actions">
          <BaseButton
            v-if="['DRAFT', 'REJECTED'].includes(item.moderation_status ?? '')"
            variant="outline"
            :loading="busy === item.id"
            @click="act(item.id, () => listingsApi.submit(item.id))"
          >
            提交审核
          </BaseButton>
          <BaseButton
            v-if="item.moderation_status === 'PENDING'"
            variant="outline"
            :loading="busy === item.id"
            @click="act(item.id, () => listingsApi.withdraw(item.id))"
          >
            撤回送审
          </BaseButton>
          <BaseButton
            v-if="item.moderation_status === 'APPROVED' && item.sale_status === 'ON_SALE'"
            variant="danger"
            :loading="busy === item.id"
            @click="act(item.id, () => listingsApi.takeOffShelf(item.id))"
          >
            下架
          </BaseButton>
        </div>
      </li>
    </ul>
  </div>
</template>

<style scoped>
.mine {
  padding: 0 16px;
}
.tabs {
  display: flex;
  gap: 8px;
  overflow-x: auto;
  margin-bottom: 12px;
}
.tab {
  white-space: nowrap;
  min-height: 36px;
  padding: 0 14px;
  border: 1px solid var(--line);
  border-radius: 18px;
  background: var(--paper);
  color: var(--ink-soft);
}
.tab--active {
  background: var(--brand);
  color: #fff;
  border-color: var(--brand);
}
.list {
  list-style: none;
  margin: 0;
  padding: 0;
}
.item {
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  padding: 12px;
  margin-bottom: 12px;
}
.item__main {
  display: block;
  color: var(--ink);
}
.item__title {
  font-weight: 600;
  margin-bottom: 6px;
}
.item__meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.price {
  color: var(--brand);
  font-weight: 700;
}
.tag {
  background: var(--paper-soft);
  border: 1px solid var(--line);
  border-radius: 6px;
  padding: 2px 8px;
  font-size: 12px;
}
.item__actions {
  display: flex;
  gap: 8px;
  margin-top: 10px;
}
</style>