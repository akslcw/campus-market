<script setup lang="ts">
import {
  DialogClose,
  DialogContent,
  DialogOverlay,
  DialogPortal,
  DialogRoot,
  DialogTitle,
} from 'reka-ui'

/**
 * 模态对话框：基于 Reka UI 的 Dialog（WAI-ARIA Dialog Modal 实现），
 * 获得焦点进入、焦点约束（focus trap）、Escape 关闭、关闭后焦点返回触发元素，
 * 替代此前自研只有 Escape 监听的实现（QA-05）。
 */

defineProps<{ open: boolean; title?: string }>()
const emit = defineEmits<{ (e: 'close'): void }>()

function onUpdate(open: boolean) {
  if (!open) emit('close')
}
</script>

<template>
  <DialogRoot :open="open" @update:open="onUpdate">
    <DialogPortal>
      <DialogOverlay class="overlay" />
      <DialogContent class="dialog" :aria-describedby="undefined" @escape-key-down="onUpdate(false)">
        <header v-if="title" class="dialog__head">
          <DialogTitle class="dialog__title">{{ title }}</DialogTitle>
          <DialogClose class="dialog__close" aria-label="关闭">×</DialogClose>
        </header>
        <div class="dialog__body"><slot /></div>
      </DialogContent>
    </DialogPortal>
  </DialogRoot>
</template>

<style scoped>
.overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.45);
  z-index: 100;
}
.dialog {
  position: fixed;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  z-index: 101;
  background: var(--paper);
  border-radius: 14px;
  width: calc(100% - 32px);
  max-width: 420px;
  max-height: 80vh;
  overflow: auto;
  padding: 16px;
}
.dialog__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
}
.dialog__title {
  font-size: 17px;
  margin: 0;
}
.dialog__close {
  width: 40px;
  height: 40px;
  border: none;
  background: transparent;
  font-size: 22px;
  line-height: 1;
  color: var(--ink-soft);
  cursor: pointer;
}
</style>
