<script setup lang="ts">
import { ref } from 'vue'
import { listingsApi } from '@/api/listings'
import type { UploadRef } from '@/api/types'
import { uploadContentUrl } from '@/api/types'
import { ApiError } from '@/api/types'

const props = defineProps<{ modelValue: UploadRef[]; max?: number }>()
const emit = defineEmits<{ (e: 'update:modelValue', v: UploadRef[]): void }>()

const error = ref('')
const uploading = ref(false)

const ALLOWED = new Set(['image/jpeg', 'image/png', 'image/webp'])
const MAX_BYTES = 5 * 1024 * 1024

async function onFiles(ev: Event) {
  error.value = ''
  const input = ev.target as HTMLInputElement
  const files = input.files ? Array.from(input.files) : []
  input.value = ''
  if (files.length === 0) return

  const max = props.max ?? 9
  if (props.modelValue.length + files.length > max) {
    error.value = `最多 ${max} 张图片。`
    return
  }

  const results: UploadRef[] = []
  for (const f of files) {
    if (!ALLOWED.has(f.type)) {
      error.value = '仅支持 JPEG / PNG / WebP 图片。'
      break
    }
    if (f.size > MAX_BYTES) {
      error.value = '单张图片不能超过 5MB。'
      break
    }
    uploading.value = true
    try {
      const r = await listingsApi.uploadImage(f, 'LISTING')
      results.push(r)
    } catch (err) {
      error.value = err instanceof ApiError ? err.displayMessage : '上传失败，请重试。'
      break
    } finally {
      uploading.value = false
    }
  }
  if (results.length) emit('update:modelValue', [...props.modelValue, ...results])
}

function remove(idx: number) {
  const next = props.modelValue.slice()
  next.splice(idx, 1)
  emit('update:modelValue', next)
}
</script>

<template>
  <div class="uploader">
    <div class="uploader__grid">
      <div v-for="(img, i) in modelValue" :key="img.id" class="uploader__item">
        <img :src="uploadContentUrl(img.id)" alt="" />
        <button type="button" class="uploader__remove" aria-label="移除图片" @click="remove(i)">×</button>
      </div>
      <label v-if="modelValue.length < (max ?? 9)" class="uploader__add">
        <input type="file" accept="image/jpeg,image/png,image/webp" multiple class="visually-hidden" :disabled="uploading" @change="onFiles" />
        <span class="uploader__add-label">{{ uploading ? '上传中…' : '+' }}</span>
      </label>
    </div>
    <div class="uploader__hint">最多 {{ max ?? 9 }} 张，单张 ≤ 5MB；后端会重编码并清除 EXIF。</div>
    <p v-if="error" class="uploader__error" role="alert">{{ error }}</p>
  </div>
</template>

<style scoped>
.uploader__grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
}
.uploader__item {
  position: relative;
  aspect-ratio: 1;
  border: 1px solid var(--line);
  border-radius: 8px;
  overflow: hidden;
}
.uploader__item img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.uploader__remove {
  position: absolute;
  top: 4px;
  right: 4px;
  width: 28px;
  height: 28px;
  border-radius: 50%;
  border: none;
  background: rgba(0, 0, 0, 0.6);
  color: #fff;
  font-size: 16px;
  line-height: 1;
}
.uploader__add {
  aspect-ratio: 1;
  border: 1px dashed var(--line);
  border-radius: 8px;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}
.uploader__add-label {
  font-size: 28px;
  color: var(--ink-faint);
}
.uploader__hint {
  font-size: 12px;
  color: var(--ink-faint);
  margin-top: 8px;
}
.uploader__error {
  color: var(--brand-strong);
  font-size: 13px;
  margin-top: 6px;
}
</style>