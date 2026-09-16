<script setup lang="ts">
withDefaults(defineProps<{ width?: string; height?: string; lines?: number }>(), {
  width: '100%',
  height: '18px',
  lines: 1,
})
</script>

<template>
  <div class="sk">
    <div v-for="i in lines" :key="i" class="sk__line" :style="{ width: i === lines ? '60%' : width, height }" />
  </div>
</template>

<style scoped>
.sk {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.sk__line {
  background: linear-gradient(90deg, var(--paper-soft) 25%, #eee 50%, var(--paper-soft) 75%);
  background-size: 200% 100%;
  animation: shimmer 1.2s infinite;
  border-radius: 6px;
}
@keyframes shimmer {
  0% {
    background-position: 200% 0;
  }
  100% {
    background-position: -200% 0;
  }
}
</style>