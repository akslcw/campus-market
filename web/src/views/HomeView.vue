<script setup lang="ts">
import { reactive, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { listingsApi } from '@/api/listings'
import type { Category, ListingSummary, Paginated } from '@/api/types'
import { ApiError } from '@/api/types'
import ListingCard from '@/components/listings/ListingCard.vue'
import EmptyState from '@/components/ui/EmptyState.vue'
import ErrorState from '@/components/ui/ErrorState.vue'
import SkeletonBlock from '@/components/ui/SkeletonBlock.vue'

const route = useRoute()
const router = useRouter()

const state = reactive({
  q: '',
  category: '',
  sort: 'newest',
  page: 1,
})

const categories = reactive<{ items: Category[] }>({ items: [] })
const listings = reactive<{ data: Paginated<ListingSummary> | null }>({ data: null })
const loading = reactive({ listings: false, categories: false })
const error = reactive({ listings: '', categories: '' })

const SORTS = [
  { value: 'newest', label: '最新' },
  { value: 'price_asc', label: '价格从低到高' },
  { value: 'price_desc', label: '价格从高到低' },
]

function readQuery() {
  const q = route.query
  state.q = typeof q.q === 'string' ? q.q : ''
  state.category = typeof q.category === 'string' ? q.category : ''
  state.sort = q.sort === 'price_asc' || q.sort === 'price_desc' ? q.sort : 'newest'
  state.page = Number(q.page) > 0 ? Number(q.page) : 1
}

async function writeQuery() {
  const query: Record<string, string> = {}
  if (state.q) query.q = state.q
  if (state.category) query.category = state.category
  if (state.sort !== 'newest') query.sort = state.sort
  if (state.page > 1) query.page = String(state.page)
  await router.replace({ query })
}

async function loadListings() {
  loading.listings = true
  error.listings = ''
  try {
    listings.data = await listingsApi.list({
      q: state.q || undefined,
      category: state.category || undefined,
      sort: state.sort as 'newest' | 'price_asc' | 'price_desc',
      page: state.page,
    })
  } catch (err) {
    error.listings = err instanceof ApiError ? err.displayMessage : '加载失败。'
  } finally {
    loading.listings = false
  }
}

async function loadCategories() {
  loading.categories = true
  try {
    categories.items = await listingsApi.getCategories()
  } catch {
    error.categories = '分类加载失败'
  } finally {
    loading.categories = false
  }
}

readQuery()
loadCategories()
loadListings()

watch(
  () => [state.q, state.category, state.sort, state.page],
  () => {
    void writeQuery().then(loadListings)
  },
)
</script>

<template>
  <div class="home">
    <input
      v-model="state.q"
      class="search"
      type="search"
      placeholder="搜索商品"
      aria-label="搜索商品"
      @keyup.enter="state.page = 1"
    />
    <div class="filters">
      <div class="chips">
        <button
          :class="['chip', !state.category ? 'chip--active' : '']"
          @click="state.category = ''"
        >
          全部
        </button>
        <button
          v-for="c in categories.items"
          :key="c.id"
          :class="['chip', state.category === String(c.id) ? 'chip--active' : '']"
          @click="state.category = String(c.id)"
        >
          {{ c.name }}
        </button>
      </div>
      <select v-model="state.sort" class="sort" aria-label="排序">
        <option v-for="s in SORTS" :key="s.value" :value="s.value">{{ s.label }}</option>
      </select>
    </div>

    <ErrorState v-if="error.listings" :message="error.listings" retryable @retry="loadListings" />
    <div v-else-if="loading.listings" class="grid">
      <div v-for="i in 6" :key="i" class="skeleton-card">
        <SkeletonBlock height="120px" />
        <SkeletonBlock :lines="2" />
      </div>
    </div>
    <EmptyState
      v-else-if="!listings.data || listings.data.results.length === 0"
      title="暂无商品"
      description="换个关键词或分类试试。"
    />
    <template v-else>
      <div class="grid">
        <ListingCard v-for="l in listings.data.results" :key="l.id" :listing="l" />
      </div>
      <div class="pager">
        <button :disabled="!listings.data.previous" @click="state.page--">上一页</button>
        <span class="muted">第 {{ state.page }} 页 / 共 {{ listings.data.count }} 件</span>
        <button :disabled="!listings.data.next" @click="state.page++">下一页</button>
      </div>
    </template>
  </div>
</template>

<style scoped>
.home {
  padding: 0 16px;
}
.search {
  width: 100%;
  min-height: 44px;
  padding: 0 14px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  font-size: 15px;
  margin-bottom: 12px;
  background: var(--paper);
}
.filters {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}
.chips {
  display: flex;
  gap: 8px;
  overflow-x: auto;
  flex: 1;
}
.chip {
  white-space: nowrap;
  min-height: 36px;
  padding: 0 14px;
  border: 1px solid var(--line);
  border-radius: 18px;
  background: var(--paper);
  color: var(--ink-soft);
}
.chip--active {
  background: var(--brand);
  border-color: var(--brand);
  color: #fff;
}
.sort {
  min-height: 40px;
  padding: 0 8px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--paper);
  flex-shrink: 0;
}
.grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 12px;
}
.skeleton-card {
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  padding: 8px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.pager {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin: 16px 0;
}
.pager button {
  min-height: 40px;
  padding: 0 14px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--paper);
}
.pager button:disabled {
  opacity: 0.4;
}
</style>