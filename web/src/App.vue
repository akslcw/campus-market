<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import AppHeader from '@/components/layout/AppHeader.vue'
import BottomNav from '@/components/layout/BottomNav.vue'
import { useOnline } from '@/composables/useOnline'
import { useRealtime } from '@/composables/useRealtime'

const route = useRoute()
const online = useOnline()
useRealtime()

const NAV_ROUTES = new Set(['home', 'messages', 'publish', 'orders', 'mine'])
const showNav = computed(() => NAV_ROUTES.has(String(route.name)))
</script>

<template>
  <AppHeader />
  <div v-if="!online" class="offline-banner" role="alert">当前处于离线状态，部分功能不可用。</div>
  <main class="page" :class="{ 'page--no-nav': !showNav }">
    <RouterView />
  </main>
  <BottomNav v-if="showNav" />
</template>

<style scoped>
.offline-banner {
  position: fixed;
  top: calc(var(--header-height) + 20px);
  left: 50%;
  transform: translateX(-50%);
  z-index: 60;
  background: var(--ink);
  color: #fff;
  font-size: 13px;
  padding: 8px 16px;
  border-radius: 20px;
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.2);
}
</style>