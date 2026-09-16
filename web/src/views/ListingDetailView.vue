<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { listingsApi } from '@/api/listings'
import type { ListingDetail } from '@/api/types'
import { ApiError } from '@/api/types'
import { useSession } from '@/stores/session'
import { formatDateTime, formatPrice } from '@/composables/utils'
import { useAsync } from '@/composables/useAsync'
import { messagingApi } from '@/api/messaging'
import BaseButton from '@/components/ui/BaseButton.vue'
import EmptyState from '@/components/ui/EmptyState.vue'
import ErrorState from '@/components/ui/ErrorState.vue'
import SkeletonBlock from '@/components/ui/SkeletonBlock.vue'

const route = useRoute()
const router = useRouter()
const session = useSession()
const id = String(route.params.id)

const favoriteBusy = ref(false)
const chatBusy = ref(false)
const chatError = ref('')

const listing = useAsync<ListingDetail>((ctx) => listingsApi.get(id, ctx))
void listing.run()

const galleryIndex = ref(0)
const cover = computed(() => listing.data.value?.images[galleryIndex.value]?.url ?? null)

const isOwner = computed(() => {
  const l = listing.data.value
  if (!l || session.state.user?.id == null) return false
  return l.seller.id === session.state.user.id
})

const notFound = computed(() => listing.error.value instanceof ApiError && listing.error.value.httpStatus === 404)

async function toggleFavorite() {
  const l = listing.data.value
  if (!l) return
  if (session.state.status !== 'authenticated') {
    await router.push({ path: '/login', query: { next: route.fullPath } })
    return
  }
  favoriteBusy.value = true
  try {
    if (l.is_favorite) await listingsApi.removeFavorite(l.id)
    else await listingsApi.addFavorite(l.id)
    await listing.run()
  } catch {
    /* 收藏失败保持原状，可重试 */
  } finally {
    favoriteBusy.value = false
  }
}

async function startChat() {
  const l = listing.data.value
  if (!l) return
  if (session.state.status !== 'authenticated') {
    await router.push({ path: '/login', query: { next: route.fullPath } })
    return
  }
  if (!session.canTrade.value) {
    await router.push({ path: '/verify-email', state: { next: route.fullPath } })
    return
  }
  chatBusy.value = true
  chatError.value = ''
  try {
    const conversation = await messagingApi.openConversation(l.id)
    await router.push(`/messages/${conversation.id}`)
  } catch (err) {
    // 拉黑等原因不向对方暴露具体原因（后端统一 interaction_unavailable）。
    chatError.value = '暂时无法发起会话。'
  } finally {
    chatBusy.value = false
  }
}
</script>

<template>
  <div class="detail">
    <template v-if="notFound">
      <EmptyState title="商品不存在或不可见" description="该商品可能已下架或无权查看。" />
    </template>
    <ErrorState v-else-if="listing.error.value" :message="listing.error.value instanceof ApiError ? listing.error.value.displayMessage : '加载失败'" retryable @retry="listing.run" />
    <div v-else-if="listing.loading.value" class="card">
      <SkeletonBlock height="200px" />
      <SkeletonBlock :lines="4" />
    </div>
    <template v-else-if="listing.data.value">
      <div class="gallery">
        <img v-if="cover" :src="cover" :alt="listing.data.value.title" />
        <div v-else class="gallery__empty">无图</div>
        <div v-if="listing.data.value.images.length > 1" class="gallery__dots">
          <button
            v-for="(img, i) in listing.data.value.images"
            :key="img.id"
            :class="['dot', i === galleryIndex ? 'dot--active' : '']"
            :aria-label="`查看第 ${i + 1} 张`"
            @click="galleryIndex = i"
          />
        </div>
      </div>

      <div class="card">
        <div class="price">{{ formatPrice(listing.data.value.price_cents) }}</div>
        <h1 class="title">{{ listing.data.value.title }}</h1>
        <div class="meta">
          <span class="tag">{{ listing.data.value.category_name }}</span>
          <span class="muted">{{ formatDateTime(listing.data.value.created_at) }}</span>
        </div>
        <p class="desc">{{ listing.data.value.description }}</p>
        <div class="seller">卖家：{{ listing.data.value.seller.nickname }}</div>
      </div>

      <div class="actions">
        <BaseButton :loading="favoriteBusy" variant="outline" block @click="toggleFavorite">
          {{ listing.data.value.is_favorite ? '取消收藏' : '收藏' }}
        </BaseButton>
        <BaseButton v-if="isOwner" block @click="router.push(`/goods/${listing.data.value.id}/edit`)">编辑</BaseButton>
        <template v-else>
          <BaseButton variant="primary" block :loading="chatBusy" @click="startChat">发消息</BaseButton>
          <BaseButton block disabled>预约面交（本批次未开放）</BaseButton>
        </template>
      </div>
      <p v-if="chatError" class="muted" style="padding: 0 16px; color: var(--brand-strong)">{{ chatError }}</p>
      <p class="muted" style="padding: 0 16px">平台不介入线下收款；交易风险请自重。</p>
    </template>
  </div>
</template>

<style scoped>
.detail {
  padding-bottom: 16px;
}
.gallery {
  position: relative;
  aspect-ratio: 1;
  background: var(--paper);
}
.gallery img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.gallery__empty {
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--ink-faint);
}
.gallery__dots {
  position: absolute;
  bottom: 12px;
  left: 0;
  right: 0;
  display: flex;
  justify-content: center;
  gap: 6px;
}
.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  border: none;
  background: rgba(255, 255, 255, 0.6);
  padding: 0;
}
.dot--active {
  background: var(--brand);
}
.card {
  margin: 12px 16px 0;
}
.price {
  font-size: 26px;
  font-weight: 800;
  color: var(--brand);
}
.title {
  font-size: 19px;
  margin: 8px 0;
}
.meta {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 12px;
}
.tag {
  background: var(--paper-soft);
  border: 1px solid var(--line);
  border-radius: 6px;
  padding: 2px 10px;
  font-size: 13px;
}
.desc {
  white-space: pre-wrap;
  margin: 0 0 12px;
  color: var(--ink-soft);
  line-height: 1.6;
}
.seller {
  font-size: 14px;
  color: var(--ink-soft);
}
.actions {
  display: flex;
  gap: 12px;
  padding: 16px;
}
</style>