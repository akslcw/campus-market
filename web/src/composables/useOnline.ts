import { onBeforeUnmount, onMounted, ref } from 'vue'

/** 断网状态；仅用于提示与禁用写操作，不用作业务逻辑分支。 */
export function useOnline() {
  const online = ref<boolean>(typeof navigator !== 'undefined' ? navigator.onLine : true)

  function onChange() {
    online.value = navigator.onLine
  }
  onMounted(() => {
    window.addEventListener('online', onChange)
    window.addEventListener('offline', onChange)
  })
  onBeforeUnmount(() => {
    window.removeEventListener('online', onChange)
    window.removeEventListener('offline', onChange)
  })
  return online
}