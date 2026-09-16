<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(
  defineProps<{
    variant?: 'primary' | 'danger' | 'ghost' | 'outline'
    type?: 'button' | 'submit'
    loading?: boolean
    disabled?: boolean
    block?: boolean
  }>(),
  { variant: 'primary', type: 'button', loading: false, disabled: false, block: false },
)

defineEmits<{ (e: 'click', ev: MouseEvent): void }>()

const classes = computed(() => [
  'btn',
  `btn--${props.variant}`,
  props.block ? 'btn--block' : '',
].join(' '))
</script>

<template>
  <button :type="type" :class="classes" :disabled="disabled || loading" :aria-busy="loading" @click="$emit('click', $event)">
    <span v-if="loading" class="btn__spinner" aria-hidden="true" />
    <slot />
  </button>
</template>

<style scoped>
.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 44px;
  padding: 0 18px;
  border-radius: var(--radius);
  border: 1px solid transparent;
  font-size: 15px;
  font-weight: 600;
  transition: opacity 0.15s, background 0.15s;
}
.btn:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
.btn--block {
  width: 100%;
}
.btn--primary {
  background: var(--brand);
  color: #fff;
}
.btn--primary:not(:disabled):hover {
  background: var(--brand-strong);
}
.btn--danger {
  background: var(--brand-strong);
  color: #fff;
}
.btn--ghost {
  background: transparent;
  color: var(--brand);
}
.btn--outline {
  background: var(--paper);
  border-color: var(--line);
  color: var(--ink);
}
.btn__spinner {
  width: 16px;
  height: 16px;
  border: 2px solid currentColor;
  border-top-color: transparent;
  border-radius: 50%;
  animation: spin 0.7s linear infinite;
}
@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}
</style>