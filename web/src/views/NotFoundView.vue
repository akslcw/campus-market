<script setup lang="ts">
import EmptyState from '@/components/ui/EmptyState.vue'
</script>

<template>
  <EmptyState
    title="页面不存在或不可见"
    description="你访问的内容不存在，或你没有权限查看。"
    action="返回首页"
    @action="$router.push('/')"
  />
</template>