<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { listingsApi } from '@/api/listings'
import type { Category, ListingDetail, SiteConfig, UploadRef } from '@/api/types'
import { ApiError } from '@/api/types'
import { CONDITION_OPTIONS } from '@/constants'
import { useAsync } from '@/composables/useAsync'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseInput from '@/components/ui/BaseInput.vue'
import BaseTextarea from '@/components/ui/BaseTextarea.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import ImageUploader from '@/components/listings/ImageUploader.vue'
import EmptyState from '@/components/ui/EmptyState.vue'
import ErrorState from '@/components/ui/ErrorState.vue'

const route = useRoute()
const id = String(route.params.id)

const listing = useAsync<ListingDetail>((ctx) => listingsApi.get(id, ctx))
void listing.run()

const form = reactive({
  title: '',
  description: '',
  priceYuan: '',
  category: '' as string | number,
  condition: '',
})
const images = ref<UploadRef[]>([])
const errors = reactive<Record<string, string>>({})
const generalError = ref('')
const busy = ref(false)

const cats = useAsync<Category[]>((ctx) => listingsApi.getCategories(ctx))
void cats.run()

// 图片数量上限以后端配置为准（GET /api/v1/config/ 的 max_images_per_listing）。
const cfg = useAsync<SiteConfig>((ctx) => listingsApi.getSiteConfig(ctx))
void cfg.run()
const maxImages = computed(() => cfg.data.value?.max_images_per_listing ?? 9)

watch(
  () => listing.data.value,
  (d) => {
    if (!d) return
    form.title = d.title
    form.description = d.description
    form.priceYuan = (d.price_cents / 100).toFixed(2)
    form.category = d.category
    form.condition = d.condition
    images.value = d.images.map((i) => ({ id: i.id }))
  },
  { immediate: true },
)

const notFound = computed(() => listing.error.value instanceof ApiError && listing.error.value.httpStatus === 404)
// 已被有效预约（RESERVED）/售出（SOLD）的商品禁止编辑（后端仍为最终防线）。
const canEdit = computed(() => {
  const s = listing.data.value?.sale_status
  return s != null && s !== 'RESERVED' && s !== 'SOLD'
})

const canSubmit = computed(() => ['DRAFT', 'REJECTED'].includes(listing.data.value?.moderation_status ?? ''))
const canWithdraw = computed(() => listing.data.value?.moderation_status === 'PENDING')
const canTakeOffShelf = computed(
  () => listing.data.value?.moderation_status === 'APPROVED' && listing.data.value?.sale_status === 'ON_SALE',
)

function parseYuanToCents(v: string): number {
  const n = Number(v)
  return Number.isFinite(n) && n >= 0 ? Math.round(n * 100) : NaN
}

function validate(): boolean {
  errors.title = ''
  errors.priceYuan = ''
  errors.category = ''
  errors.condition = ''
  let ok = true
  if (!form.title.trim()) {
    errors.title = '标题不能为空。'
    ok = false
  }
  const cents = parseYuanToCents(form.priceYuan)
  if (!Number.isFinite(cents) || cents <= 0) {
    errors.priceYuan = '请输入有效的价格。'
    ok = false
  }
  if (form.category === '' || form.category == null) {
    errors.category = '请选择分类。'
    ok = false
  }
  if (!form.condition) {
    errors.condition = '请选择成色。'
    ok = false
  }
  return ok
}

function payload() {
  return {
    title: form.title.trim(),
    description: form.description,
    price_cents: parseYuanToCents(form.priceYuan),
    category: Number(form.category),
    condition: form.condition,
    images: images.value.map((i) => i.id),
  }
}

async function save() {
  if (!validate()) return
  busy.value = true
  generalError.value = ''
  try {
    await listingsApi.patch(id, payload())
    await listing.run()
  } catch (err) {
    generalError.value = err instanceof ApiError ? err.displayMessage : '保存失败。'
  } finally {
    busy.value = false
  }
}

async function runAction(action: () => Promise<unknown>) {
  busy.value = true
  generalError.value = ''
  try {
    await action()
    await listing.run()
  } catch (err) {
    generalError.value = err instanceof ApiError ? err.displayMessage : '操作失败。'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="edit">
    <EmptyState v-if="notFound" title="商品不存在或不可见" description="该商品可能已下架或你无权编辑。" />
    <ErrorState v-else-if="listing.error.value" :message="listing.error.value instanceof ApiError ? listing.error.value.displayMessage : '加载失败'" retryable @retry="listing.run" />
    <template v-else-if="listing.data.value">
      <div class="status-bar">
        <span class="tag">审核：{{ listing.data.value.moderation_status }}</span>
        <span class="tag">销售：{{ listing.data.value.sale_status }}</span>
      </div>
      <div v-if="listing.data.value.rejection_reason" class="notice" role="alert">
        驳回原因：{{ listing.data.value.rejection_reason }}
      </div>
      <div v-if="!canEdit" class="notice" role="status">
        该商品当前不可编辑（已被有效预约/售出）。
      </div>

      <section class="card">
        <BaseInput v-model="form.title" label="标题" :error="errors.title" :disabled="!canEdit" />
        <BaseTextarea v-model="form.description" label="描述" :disabled="!canEdit" />
        <BaseInput v-model="form.priceYuan" label="价格（元）" type="number" inputmode="decimal" :error="errors.priceYuan" :disabled="!canEdit" />
        <BaseSelect v-model="form.category" label="分类" :options="cats.data.value?.map((c) => ({ value: c.id, label: c.name })) ?? []" :error="errors.category" :disabled="!canEdit" />
        <BaseSelect v-model="form.condition" label="成色" :options="CONDITION_OPTIONS.map((c) => ({ value: c.value, label: c.label }))" :error="errors.condition" :disabled="!canEdit" />
        <div class="field-label">图片</div>
        <ImageUploader v-model="images" :max="maxImages" />
        <div v-if="generalError" class="notice" role="alert">{{ generalError }}</div>
      </section>

      <div class="actions">
        <BaseButton variant="outline" :loading="busy" :disabled="!canEdit" @click="save">保存</BaseButton>
        <BaseButton v-if="canSubmit" :loading="busy" :disabled="!canEdit" @click="runAction(() => listingsApi.submit(id))">提交审核</BaseButton>
        <BaseButton v-if="canWithdraw" variant="outline" :loading="busy" @click="runAction(() => listingsApi.withdraw(id))">撤回送审</BaseButton>
        <BaseButton v-if="canTakeOffShelf" variant="danger" :loading="busy" @click="runAction(() => listingsApi.takeOffShelf(id))">下架</BaseButton>
      </div>
      <p class="muted" style="padding: 0 16px">已通过的编辑会撤下公开并重新审核。</p>
      <div class="back"><RouterLink :to="`/goods/${id}`">返回商品</RouterLink> · <RouterLink to="/mine">我的商品</RouterLink></div>
    </template>
  </div>
</template>

<style scoped>
.edit {
  padding-bottom: 16px;
}
.status-bar {
  display: flex;
  gap: 10px;
  padding: 12px 16px;
  flex-wrap: wrap;
}
.tag {
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: 6px;
  padding: 2px 10px;
  font-size: 13px;
}
.card {
  margin: 0 16px;
}
.field-label {
  font-size: 14px;
  font-weight: 600;
  margin-bottom: 6px;
}
.actions {
  display: flex;
  gap: 12px;
  padding: 16px;
}
.back {
  padding: 0 16px;
  font-size: 14px;
}
</style>