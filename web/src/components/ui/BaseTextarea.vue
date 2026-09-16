<script setup lang="ts">
withDefaults(
  defineProps<{
    label?: string
    modelValue: string
    placeholder?: string
    rows?: number
    error?: string
  }>(),
  { placeholder: '', rows: 5, error: '' },
)
const emit = defineEmits<{ (e: 'update:modelValue', v: string): void }>()
function onInput(ev: Event) {
  emit('update:modelValue', (ev.target as HTMLTextAreaElement).value)
}
</script>

<template>
  <label class="field">
    <span v-if="label" class="field__label">{{ label }}</span>
    <textarea
      :value="modelValue"
      :placeholder="placeholder"
      :rows="rows"
      class="field__input"
      :aria-invalid="!!error"
      @input="onInput"
    />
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
  padding: 10px 12px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  font-size: 15px;
  font-family: inherit;
  resize: vertical;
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