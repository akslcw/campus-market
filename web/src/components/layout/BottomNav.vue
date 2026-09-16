<script setup lang="ts">
const tabs = [
  { name: 'home', path: '/', label: '首页', icon: '⌂' },
  { name: 'messages', path: '/messages', label: '消息', icon: '✉' },
  { name: 'publish', path: '/publish', label: '发布', icon: '＋' },
  { name: 'orders', path: '/orders', label: '订单', icon: '▤' },
  { name: 'mine', path: '/mine', label: '我的', icon: '☰' },
]
</script>

<template>
  <nav class="nav" aria-label="主导航">
    <RouterLink
      v-for="t in tabs"
      :key="t.name"
      :to="t.path"
      class="nav__item"
      :class="{ 'nav__item--active': $route.name === t.name }"
    >
      <span class="nav__icon" aria-hidden="true">{{ t.icon }}</span>
      <span class="nav__label">{{ t.label }}</span>
    </RouterLink>
  </nav>
</template>

<style scoped>
.nav {
  position: fixed;
  bottom: 0;
  left: 0;
  right: 0;
  z-index: 50;
  height: calc(var(--nav-height) + env(safe-area-inset-bottom));
  padding-bottom: env(safe-area-inset-bottom);
  background: var(--paper);
  border-top: 1px solid var(--line);
  display: flex;
  max-width: 640px;
  margin: 0 auto;
}
.nav__item {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
  color: var(--ink-faint);
  min-height: var(--nav-height);
}
.nav__item--active {
  color: var(--brand);
}
.nav__icon {
  font-size: 20px;
  line-height: 1;
}
.nav__label {
  font-size: 12px;
}
</style>