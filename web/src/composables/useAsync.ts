import { onBeforeUnmount, ref, type Ref } from 'vue'
import { ApiError } from '@/api/types'
import { registerPrivateCleanup } from '@/stores/session'

/**
 * 通用异步状态：loading / error / data。
 * 页面用其承载“加载/错误/空”三类状态骨架。
 *
 * 登出/换账号与卸载安全（QA-04）：
 * - 每次 run() 递增令牌并新建 AbortController，loader 经 ctx.signal 传给 API 层，
 *   旧请求被真实中止；
 * - 只有最新一次且未被中止的结果允许写入 data/error，晚到的旧响应被丢弃；
 * - 登出/换账号（registerPrivateCleanup）与组件卸载都会中止在途请求并清空数据。
 */
export interface AsyncState<T> {
  data: Ref<T | null>
  error: Ref<ApiError | Error | null>
  loading: Ref<boolean>
  run: () => Promise<T | null>
  reset: () => void
}

export interface AsyncCtx {
  signal: AbortSignal
}

export function useAsync<T>(loader: (ctx: AsyncCtx) => Promise<T>): AsyncState<T> {
  const data = ref<T | null>(null) as Ref<T | null>
  const error = ref<ApiError | Error | null>(null)
  const loading = ref(false)
  let token = 0
  let controller: AbortController | null = null

  async function run(): Promise<T | null> {
    const my = ++token
    controller?.abort()
    controller = new AbortController()
    loading.value = true
    error.value = null
    try {
      const result = await loader({ signal: controller.signal })
      if (my !== token) return null // 已有更新的请求或已被清理，丢弃旧响应
      data.value = result
      return result
    } catch (err) {
      if (my !== token) return null
      if (err instanceof DOMException && err.name === 'AbortError') return null
      error.value = err as ApiError | Error
      return null
    } finally {
      if (my === token) loading.value = false
    }
  }

  function reset() {
    token++
    controller?.abort()
    controller = null
    data.value = null
    error.value = null
    loading.value = false
  }

  // 登出/换账号：中止在途请求并清空，防止旧账号数据残留或晚到回写。
  const unregister = registerPrivateCleanup(reset)
  onBeforeUnmount(() => {
    unregister()
    reset()
  })

  return { data, error, loading, run, reset }
}
