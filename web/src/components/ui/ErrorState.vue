<script setup lang="ts">
withDefaults(defineProps<{ message: string; retryable?: boolean }>(), { retryable: false })
defineEmits<{ (e: 'retry'): void }>()
</script>

<template>
  <div class="error" role="alert">
    <div class="error__icon" aria-hidden="true">!</div>
    <p class="error__msg">{{ message }}</p>
    <button v-if="retryable" class="error__retry" @click="$emit('retry')">重试</button>
  </div>
</template>

<style scoped>
.error {
  text-align: center;
  padding: 40px 24px;
  color: var(--ink-soft);
}
.error__icon {
  width: 36px;
  height: 36px;
  margin: 0 auto 12px;
  border: 2px solid var(--brand);
  color: var(--brand);
  border-radius: 50%;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
}
.error__msg {
  font-size: 15px;
  margin: 0 0 16px;
}
.error__retry {
  min-height: 40px;
  padding: 0 20px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--paper);
  color: var(--brand);
  font-weight: 600;
}
</style>