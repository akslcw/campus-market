<script setup lang="ts">
import EmptyState from '@/components/ui/EmptyState.vue'
</script>

<template>
  <EmptyState
    title="订单功能本批未开放"
    description="预约、双确认、冻结等交易流程依赖后端 T04/T05，尚未在本批实现。"
  />
</template>