<script setup lang="ts">
import { computed } from 'vue'
import type { ListingSummary } from '@/api/types'
import { formatPrice } from '@/composables/utils'

const props = defineProps<{ listing: ListingSummary }>()

const cover = computed(() => props.listing.images?.[0]?.url ?? null)
</script>

<template>
  <RouterLink :to="`/goods/${listing.id}`" class="card">
    <div class="card__cover">
      <img v-if="cover" :src="cover" :alt="listing.title" loading="lazy" />
      <div v-else class="card__cover-empty" aria-hidden="true">无图</div>
    </div>
    <div class="card__body">
      <h3 class="card__title">{{ listing.title }}</h3>
      <div class="card__meta">
        <span class="card__price">{{ formatPrice(listing.price_cents) }}</span>
        <span v-if="listing.category_name" class="card__cat">{{ listing.category_name }}</span>
      </div>
    </div>
  </RouterLink>
</template>

<style scoped>
.card {
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  overflow: hidden;
  display: block;
  color: var(--ink);
}
.card__cover {
  aspect-ratio: 4 / 3;
  background: var(--paper-soft);
  display: flex;
  align-items: center;
  justify-content: center;
}
.card__cover img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.card__cover-empty {
  color: var(--ink-faint);
  font-size: 13px;
}
.card__body {
  padding: 10px 12px;
}
.card__title {
  margin: 0 0 6px;
  font-size: 15px;
  font-weight: 600;
  line-height: 1.3;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.card__meta {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
}
.card__price {
  color: var(--brand);
  font-weight: 700;
  font-size: 16px;
}
.card__cat {
  color: var(--ink-faint);
  font-size: 12px;
}
</style>