<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { listingsApi } from '@/api/listings'
import type { Category, SiteConfig, UploadRef } from '@/api/types'
import { ApiError } from '@/api/types'
import { CONDITION_OPTIONS } from '@/constants'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseInput from '@/components/ui/BaseInput.vue'
import BaseTextarea from '@/components/ui/BaseTextarea.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import ImageUploader from '@/components/listings/ImageUploader.vue'
import { useAsync } from '@/composables/useAsync'

const router = useRouter()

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
const saving = ref(false)
const submitting = ref(false)

const cats = useAsync<Category[]>((ctx) => listingsApi.getCategories(ctx))
void cats.run()

// 图片数量上限以后端配置为准（GET /api/v1/config/ 的 max_images_per_listing）。
const cfg = useAsync<SiteConfig>((ctx) => listingsApi.getSiteConfig(ctx))
void cfg.run()
const maxImages = computed(() => cfg.data.value?.max_images_per_listing ?? 9)

function parseYuanToCents(v: string): number {
  const n = Number(v)
  if (!Number.isFinite(n) || n < 0) return NaN
  return Math.round(n * 100)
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

async function saveDraft() {
  if (!validate()) return
  saving.value = true
  generalError.value = ''
  try {
    const item = await listingsApi.create(payload())
    await router.replace('/mine')
    void item
  } catch (err) {
    generalError.value = err instanceof ApiError ? err.displayMessage : '保存失败。'
  } finally {
    saving.value = false
  }
}

async function saveAndSubmit() {
  if (!validate()) return
  submitting.value = true
  generalError.value = ''
  try {
    const item = await listingsApi.create(payload())
    await listingsApi.submit(item.id)
    await router.replace('/mine')
  } catch (err) {
    generalError.value = err instanceof ApiError ? err.displayMessage : '提交失败。'
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="publish">
    <section class="card">
      <h1 class="form-title">发布商品</h1>
      <BaseInput v-model="form.title" label="标题" placeholder="商品标题" :error="errors.title" />
      <BaseTextarea v-model="form.description" label="描述" placeholder="商品描述" />
      <BaseInput v-model="form.priceYuan" label="价格（元）" type="number" inputmode="decimal" placeholder="0.00" :error="errors.priceYuan" />
      <BaseSelect v-model="form.category" label="分类" :options="cats.data.value?.map((c) => ({ value: c.id, label: c.name })) ?? []" :error="errors.category" />
      <BaseSelect v-model="form.condition" label="成色" :options="CONDITION_OPTIONS.map((c) => ({ value: c.value, label: c.label }))" :error="errors.condition" />
      <div class="field-label">图片</div>
      <ImageUploader v-model="images" :max="maxImages" />
      <div v-if="generalError" class="notice" role="alert">{{ generalError }}</div>
    </section>
    <div class="actions">
      <BaseButton variant="outline" :loading="saving" :disabled="submitting" @click="saveDraft">保存草稿</BaseButton>
      <BaseButton :loading="submitting" :disabled="saving" block @click="saveAndSubmit">提交审核</BaseButton>
    </div>
  </div>
</template>

<style scoped>
.publish {
  padding: 0 16px;
}
.field-label {
  font-size: 14px;
  font-weight: 600;
  margin-bottom: 6px;
}
.actions {
  display: flex;
  gap: 12px;
  margin: 16px 0;
}
</style>