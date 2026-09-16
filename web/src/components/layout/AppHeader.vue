<script setup lang="ts">
import { useSession } from '@/stores/session'

const session = useSession()
const isFixtures = import.meta.env.VITE_FIXTURES === '1'
</script>

<template>
  <header class="header">
    <div class="header__inner">
      <RouterLink to="/" class="header__brand">校园集市</RouterLink>
      <div class="header__actions">
        <RouterLink to="/notifications" class="header__link" aria-label="通知">通知</RouterLink>
        <RouterLink
          v-if="session.state.status === 'authenticated'"
          to="/settings"
          class="header__link"
        >
          {{ session.state.user?.nickname || '我的' }}
        </RouterLink>
        <RouterLink v-else to="/login" class="header__link">登录</RouterLink>
      </div>
    </div>
    <div v-if="isFixtures" class="header__fixture" role="status">
      Fixture 演示数据模式：非真实后端
    </div>
  </header>
</template>

<style scoped>
.header {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  z-index: 50;
  background: var(--paper);
  border-bottom: 1px solid var(--line);
}
.header__inner {
  height: var(--header-height);
  max-width: 640px;
  margin: 0 auto;
  padding: 0 16px;
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.header__brand {
  font-size: 18px;
  font-weight: 800;
  color: var(--ink);
}
.header__actions {
  display: flex;
  gap: 16px;
}
.header__link {
  min-height: 44px;
  display: inline-flex;
  align-items: center;
  color: var(--ink-soft);
  font-size: 14px;
}
.header__fixture {
  background: var(--warn);
  color: #fff;
  font-size: 12px;
  text-align: center;
  padding: 4px 8px;
}
</style>