import { onBeforeUnmount, watch } from 'vue'
import type { RealtimeEvent } from '@/api/types'
import { registerPrivateCleanup, useSession } from '@/stores/session'

/**
 * 实时提示通道（S3-01）。
 * 后端只推 {conversation_id, seq, sender_id} 这类提示，不含正文；正文一律以 REST
 * 补取（后端为权威）。这里把提示（含 "connected" 重连事件）广播给已订阅的视图，
 * 由视图决定是否重新拉取。
 *
 * 生命周期安全（QA-04 / 裁决 5）：
 * - 仅已认证时连接；登出/换账号时关闭并注销清理（registerPrivateCleanup）。
 * - onopen/onmessage("connected") 后通知订阅者“已连接”，用于重连主动补取。
 * - 断线在 online 事件后自动重连；onclose 时按退避重连。
 * - 收到 session.revoked（后端封禁/注销）表现为服务端关闭，本端不再持有连接。
 */

type Listener = (ev: RealtimeEvent) => void

const listeners = new Set<Listener>()
let ws: WebSocket | null = null
let started = false
let reconnectTimer: number | null = null
let desired = false

function wsUrl(): string {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws'
  return `${proto}://${location.host}/ws/notifications/`
}

/** 订阅实时提示；返回注销函数（卸载/清理时调用，避免旧订阅泄漏）。 */
export function subscribeRealtime(fn: Listener): () => void {
  listeners.add(fn)
  return () => {
    listeners.delete(fn)
  }
}

function emit(event: RealtimeEvent): void {
  for (const fn of [...listeners]) {
    try {
      fn(event)
    } catch {
      /* 单个订阅失败不影响其他订阅 */
    }
  }
}

function teardown() {
  if (reconnectTimer != null) {
    window.clearTimeout(reconnectTimer)
    reconnectTimer = null
  }
  if (ws) {
    ws.onopen = null
    ws.onmessage = null
    ws.onclose = null
    ws.onerror = null
    ws.close()
    ws = null
  }
}

function scheduleReconnect() {
  if (!desired || reconnectTimer != null) return
  reconnectTimer = window.setTimeout(() => {
    reconnectTimer = null
    connect()
  }, 2000)
}

function connect() {
  if (!desired) return
  teardown()
  let socket: WebSocket
  try {
    socket = new WebSocket(wsUrl())
  } catch {
    scheduleReconnect()
    return
  }
  ws = socket
  socket.onmessage = (ev) => {
    let data: unknown
    try {
      data = JSON.parse(ev.data)
    } catch {
      return
    }
    if (!data || typeof data !== 'object') return
    const type = (data as RealtimeEvent).type
    if (type === 'message' || type === 'conversation' || type === 'connected') {
      emit(data as RealtimeEvent)
    }
  }
  socket.onclose = () => {
    ws = null
    if (desired) scheduleReconnect()
  }
  socket.onerror = () => {
    socket.close()
  }
}

export function useRealtime() {
  const session = useSession()
  if (!started) {
    started = true
    watch(
      () => session.state.status,
      (status) => {
        desired = status === 'authenticated'
        if (desired) connect()
        else teardown()
      },
      { immediate: true },
    )
    window.addEventListener('online', () => {
      if (desired) connect()
    })
    const unregister = registerPrivateCleanup(() => {
      desired = false
      teardown()
    })
    onBeforeUnmount(() => {
      unregister()
    })
  }
  return {}
}