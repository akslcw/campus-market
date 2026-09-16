<script setup lang="ts">
import { onBeforeUnmount, reactive } from 'vue'
import { messagingApi } from '@/api/messaging'
import { subscribeRealtime } from '@/composables/useRealtime'
import type { Conversation } from '@/api/types'
import { ApiError } from '@/api/types'
import { registerPrivateCleanup } from '@/stores/session'
import { formatDateTime } from '@/composables/utils'
import EmptyState from '@/components/ui/EmptyState.vue'
import ErrorState from '@/components/ui/ErrorState.vue'
import SkeletonBlock from '@/components/ui/SkeletonBlock.vue'

const state = reactive({ items: [] as Conversation[], loading: false, error: '' })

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
const unregister = registerPrivateCleanup(invalidate)
const unsubRealtime = subscribeRealtime((ev) => {
  // 新会话(conversation) / 重连(connected) / 新消息(message)都刷新列表；代际守卫防回写。
  if (ev.type === 'conversation' || ev.type === 'connected' || ev.type === 'message') {
    void load()
  }
})
onBeforeUnmount(() => {
  unsubRealtime()
  unregister()
  invalidate()
})

async function load() {
  const my = ++loadToken
  controller?.abort()
  controller = new AbortController()
  state.loading = true
  state.error = ''
  try {
    const page = await messagingApi.listConversations({ signal: controller.signal })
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
</script>

<template>
  <div class="conversations">
    <ErrorState v-if="state.error" :message="state.error" retryable @retry="load" />
    <EmptyState v-else-if="!state.loading && state.items.length === 0" title="暂无会话" description="在商品详情页点击「发消息」开始沟通。" />
    <div v-else-if="state.loading" class="list">
      <SkeletonBlock v-for="i in 3" :key="i" height="72px" />
    </div>
    <ul v-else class="list">
      <li v-for="c in state.items" :key="c.id">
        <RouterLink :to="`/messages/${c.id}`" class="item">
          <img v-if="c.listing.cover" :src="c.listing.cover" class="item__cover" :alt="c.listing.title" />
          <span v-else class="item__cover item__cover--empty" aria-hidden="true" />
          <div class="item__main">
            <div class="item__top">
              <span class="item__name">{{ c.other_user.nickname }}</span>
              <span class="item__time">{{ formatDateTime(c.last_message?.created_at) }}</span>
            </div>
            <div class="item__title">{{ c.listing.title }}</div>
            <div class="item__preview">{{ c.last_message?.text || '（暂无消息）' }}</div>
          </div>
          <span v-if="c.unread_count > 0" class="badge">{{ c.unread_count }}</span>
        </RouterLink>
      </li>
    </ul>
  </div>
</template>

<style scoped>
.conversations {
  padding: 0 16px;
}
.list {
  list-style: none;
  margin: 0;
  padding: 0;
}
.item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px;
  margin-bottom: 10px;
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  color: var(--ink);
}
.item__cover {
  width: 56px;
  height: 56px;
  border-radius: 8px;
  object-fit: cover;
  flex-shrink: 0;
  background: var(--paper-soft);
}
.item__cover--empty {
  border: 1px solid var(--line);
}
.item__main {
  flex: 1;
  min-width: 0;
}
.item__top {
  display: flex;
  justify-content: space-between;
  gap: 8px;
}
.item__name {
  font-weight: 700;
}
.item__time {
  color: var(--ink-faint);
  font-size: 12px;
  flex-shrink: 0;
}
.item__title {
  color: var(--ink-soft);
  font-size: 13px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.item__preview {
  color: var(--ink-faint);
  font-size: 13px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.badge {
  background: var(--brand);
  color: #fff;
  font-size: 12px;
  min-width: 18px;
  height: 18px;
  border-radius: 9px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 0 5px;
  flex-shrink: 0;
}
</style>