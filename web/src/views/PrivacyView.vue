<script setup lang="ts">
import { useState } from './useConfigText'

const { text, state } = useState('privacy')
</script>

<template>
  <div class="legal">
    <section class="card">
      <h1 class="form-title">隐私说明</h1>
      <p v-if="state === 'loading'" class="muted">加载中…</p>
      <p v-else-if="state === 'unconfigured'" class="muted">本校区尚未配置，展示默认说明。</p>
      <p v-else-if="state === 'unavailable'" class="muted">配置加载失败，展示默认说明。</p>
      <div class="legal__body">{{ text }}</div>
    </section>
  </div>
</template>

<style scoped>
.legal {
  padding: 0 16px;
}
.legal__body {
  white-space: pre-wrap;
  line-height: 1.7;
  font-size: 14px;
}
</style>