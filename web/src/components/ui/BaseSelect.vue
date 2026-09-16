<script setup lang="ts">
withDefaults(
  defineProps<{
    label?: string
    modelValue: string | number
    options: Array<{ value: string | number; label: string }>
    error?: string
    placeholder?: string
  }>(),
  { error: '', placeholder: '请选择' },
)
const emit = defineEmits<{ (e: 'update:modelValue', v: string | number): void }>()
function onChange(ev: Event) {
  emit('update:modelValue', (ev.target as HTMLSelectElement).value)
}
</script>

<template>
  <label class="field">
    <span v-if="label" class="field__label">{{ label }}</span>
    <select :value="modelValue" class="field__input" :aria-invalid="!!error" @change="onChange">
      <option v-if="placeholder" value="" disabled>{{ placeholder }}</option>
      <option v-for="o in options" :key="String(o.value)" :value="o.value">{{ o.label }}</option>
    </select>
    <span v-if="error" class="field__error" role="alert">{{ error }}</span>
  </label>
</template>

<style scoped>
.field {
  display: block;
  margin-bottom: 14px;
}
.field__label {
  display: block;
  font-size: 14px;
  font-weight: 600;
  margin-bottom: 6px;
}
.field__input {
  width: 100%;
  min-height: 44px;
  padding: 0 12px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  font-size: 15px;
  background: var(--paper);
}
.field__input:focus {
  outline: none;
  border-color: var(--brand);
  box-shadow: var(--focus-ring);
}
.field__error {
  display: block;
  color: var(--brand-strong);
  font-size: 13px;
  margin-top: 4px;
}
</style>