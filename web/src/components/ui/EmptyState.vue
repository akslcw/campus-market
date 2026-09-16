<script setup lang="ts">
withDefaults(
  defineProps<{ title: string; description?: string; action?: string }>(),
  { description: '', action: '' },
)
defineEmits<{ (e: 'action'): void }>()
</script>

<template>
  <div class="empty">
    <div class="empty__icon" aria-hidden="true">◌</div>
    <h2 class="empty__title">{{ title }}</h2>
    <p v-if="description" class="empty__desc">{{ description }}</p>
    <button v-if="action" class="empty__action" @click="$emit('action')">{{ action }}</button>
  </div>
</template>

<style scoped>
.empty {
  text-align: center;
  padding: 48px 24px;
  color: var(--ink-soft);
}
.empty__icon {
  font-size: 40px;
  color: var(--ink-faint);
}
.empty__title {
  font-size: 17px;
  margin: 12px 0 8px;
  color: var(--ink);
}
.empty__desc {
  font-size: 14px;
  margin: 0 0 16px;
}
.empty__action {
  min-height: 40px;
  padding: 0 18px;
  border-radius: var(--radius);
  border: 1px solid var(--line);
  background: var(--paper);
  color: var(--brand);
  font-weight: 600;
}
</style>