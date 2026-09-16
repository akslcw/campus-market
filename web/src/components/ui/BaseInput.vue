<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(
  defineProps<{
    label?: string
    modelValue: string
    type?: string
    placeholder?: string
    autocomplete?: string
    error?: string
    disabled?: boolean
  }>(),
  { type: 'text', placeholder: '', autocomplete: 'off', error: '', disabled: false },
)

const emit = defineEmits<{
  (e: 'update:modelValue', v: string): void
}>()

let seed = 0
const id = computed(() => `field-${++seed}-input`)

function onInput(ev: Event) {
  emit('update:modelValue', (ev.target as HTMLInputElement).value)
}
</script>

<template>
  <label class="field">
    <span v-if="label" class="field__label">{{ label }}</span>
    <input
      :value="modelValue"
      :type="type"
      :placeholder="placeholder"
      :autocomplete="autocomplete"
      :disabled="disabled"
      class="field__input"
      :aria-invalid="!!error"
      :aria-describedby="error ? id : undefined"
      @input="onInput"
    />
    <span v-if="error" :id="id" class="field__error" role="alert">{{ error }}</span>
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