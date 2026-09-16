<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { messagingApi } from '@/api/messaging'
import { listingsApi } from '@/api/listings'
import { subscribeRealtime } from '@/composables/useRealtime'
import type { ChatMessage, Conversation } from '@/api/types'
import { ApiError } from '@/api/types'
import { useSession } from '@/stores/session'
import { registerPrivateCleanup } from '@/stores/session'
import { formatDateTime } from '@/composables/utils'
import ErrorState from '@/components/ui/ErrorState.vue'

const route = useRoute()
const session = useSession()
// 路由复用：/messages/:id1 → /messages/:id2 复用同一组件实例，参数变化由 watch 重建。
const conversationId = ref(String(route.params.id))

const conversation = ref<Conversation | null>(null)
const headerError = ref('')
const notFound = ref(false)
const loading = ref(false)
const hasMoreEarlier = ref(false)
const draft = ref('')
const sending = ref(false)
const sendError = ref('')
const imageBusy = ref(false)
const scroller = ref<HTMLElement | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)

// 一次发送的幂等键：失败重试复用同一 client_id / 同一负载。
const pendingClientId = ref('')
const pendingPayload = ref<{ text?: string; attachment?: string } | null>(null)

// 消息按 seq 去重：断线补取 / 实时补取可被重复提示，但同 seq 只保留一条。
// 必须 reactive 的 Map —— 纯 Map 不是响应式的，mutate 后 computed 不会重算。
const messageBySeq = reactive(new Map<number, ChatMessage>())
const messages = computed(() =>
  [...messageBySeq.values()].sort((a, b) => a.seq - b.seq),
)
const lastSeq = computed(() => {
  const list = messages.value
  return list.length > 0 ? list[list.length - 1].seq : 0
})

// 身份/会话代际：只有 invalidate()（登出、换号、换会话、卸载)才 ++gen。每个请求捕获
// 自己的 myGen，晚到的旧响应据此被丢弃，绝不写回新身份。loadHeader 与 loadLatest 不再
// 各自 ++ 同一个 token（那会让标题响应当场被消息初始化作废）。
let gen = 0
let controller: AbortController | null = null
let syncing = false
// 已收到提示但可能尚未补取到的最高 seq（高水位）：syncing 期间的提示不会丢。
let pendingHigh = 0

function invalidate() {
  gen++
  controller?.abort()
  controller = null
  syncing = false
  pendingHigh = 0
  conversation.value = null
  messageBySeq.clear()
  hasMoreEarlier.value = false
  headerError.value = ''
  notFound.value = false
  loading.value = false
  pendingClientId.value = ''
  pendingPayload.value = null
  sendError.value = ''
}
const unregisterCleanup = registerPrivateCleanup(invalidate)
onBeforeUnmount(() => {
  unsubRealtime()
  unregisterCleanup()
  invalidate()
})

function merge(items: ChatMessage[]) {
  for (const m of items) {
    if (!messageBySeq.has(m.seq)) messageBySeq.set(m.seq, m)
  }
}

function newClientId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0
    const v = c === 'x' ? r : (r & 0x3) | 0x8
    return v.toString(16)
  })
}

async function loadHeader() {
  const myGen = gen
  conversation.value = null
  headerError.value = ''
  notFound.value = false
  try {
    const data = await messagingApi.getConversation(conversationId.value)
    if (myGen !== gen) return
    conversation.value = data
  } catch (err) {
    if (myGen !== gen) return
    if (err instanceof DOMException && err.name === 'AbortError') return
    if (err instanceof ApiError && err.httpStatus === 404) notFound.value = true
    else headerError.value = err instanceof ApiError ? err.displayMessage : '加载失败。'
  }
}

async function loadLatest() {
  const myGen = gen
  controller?.abort()
  controller = new AbortController()
  loading.value = true
  try {
    const page = await messagingApi.listMessages(
      conversationId.value,
      { limit: 30 },
      { signal: controller.signal },
    )
    if (myGen !== gen) return
    messageBySeq.clear()
    merge(page.items)
    hasMoreEarlier.value = page.has_more
    await markReadIfNeeded()
  } catch (err) {
    if (myGen !== gen) return
    if (err instanceof DOMException && err.name === 'AbortError') return
  } finally {
    if (myGen === gen) loading.value = false
  }
  if (myGen === gen) await scrollToBottom()
}

/**
 * 有界串行补取。用高水位 pendingHigh 吸收 syncing 期间到达的提示：每次从 lastSeq 向后
 * 拉，直到没有更多且已覆盖所有已提示 seq；期间新提示把 pendingHigh 抬高，循环继续，不会
 * 吞掉最后一条。
 */
async function syncLoop() {
  if (syncing) return
  syncing = true
  const myGen = gen
  try {
    let guard = 0
    while (myGen === gen && guard++ < 20) {
      const fromSeq = lastSeq.value
      const page = await messagingApi.listMessages(conversationId.value, {
        after: fromSeq,
        limit: 50,
      })
      if (myGen !== gen) return
      merge(page.items)
      if (!page.has_more && pendingHigh <= lastSeq.value) break
    }
    if (myGen === gen) {
      await markReadIfNeeded()
      await scrollToBottom()
    }
  } finally {
    syncing = false
  }
}

async function markReadIfNeeded() {
  const me = session.state.user?.id
  const lastFromOther = messages.value
    .slice()
    .reverse()
    .find((m) => m.sender_id !== me)
  if (!lastFromOther) return
  try {
    await messagingApi.markRead(conversationId.value, lastFromOther.id)
  } catch {
    /* 游标推进失败不阻塞聊天 */
  }
}

async function loadEarlier() {
  const myGen = gen
  const first = messages.value[0]
  if (!first || !hasMoreEarlier.value) return
  const page = await messagingApi.listMessages(conversationId.value, {
    before: first.seq,
    limit: 30,
  })
  if (myGen !== gen) return
  if (page.items.length > 0) {
    merge(page.items)
    hasMoreEarlier.value = page.has_more
  }
}

async function scrollToBottom() {
  await nextTick()
  if (scroller.value) scroller.value.scrollTop = scroller.value.scrollHeight
}

function onScroll() {
  const el = scroller.value
  if (el && el.scrollTop <= 8) void loadEarlier()
}

async function doSend(text: string, attachment?: string) {
  const myGen = gen
  if (!pendingClientId.value) {
    pendingClientId.value = newClientId()
    pendingPayload.value = { text, attachment }
  }
  sending.value = true
  sendError.value = ''
  try {
    const message = await messagingApi.sendMessage(conversationId.value, {
      client_id: pendingClientId.value,
      text: pendingPayload.value?.text,
      attachment: pendingPayload.value?.attachment,
    })
    if (myGen !== gen) return
    pendingClientId.value = ''
    pendingPayload.value = null
    merge([message])
    void scrollToBottom()
  } catch (err) {
    if (myGen !== gen) return
    sendError.value = err instanceof ApiError ? err.displayMessage : '发送失败，可重试。'
  } finally {
    if (myGen === gen) sending.value = false
  }
}

function submitText() {
  const text = draft.value.trim()
  if (!text || sending.value) return
  draft.value = ''
  void doSend(text)
}

function retrySend() {
  if (!pendingPayload.value) return
  void doSend(pendingPayload.value.text ?? '', pendingPayload.value.attachment)
}

function pickImage() {
  fileInput.value?.click()
}

async function onImageChosen(ev: Event) {
  const myGen = gen
  const input = ev.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || imageBusy.value) return
  imageBusy.value = true
  sendError.value = ''
  try {
    const upload = await listingsApi.uploadImage(file, 'CHAT')
    if (myGen !== gen) return
    await doSend('', upload.id)
  } catch (err) {
    if (myGen !== gen) return
    sendError.value = err instanceof ApiError ? err.displayMessage : '图片发送失败。'
  } finally {
    if (myGen === gen) imageBusy.value = false
  }
}

const meId = computed(() => session.state.user?.id ?? null)
function isMine(m: ChatMessage): boolean {
  return m.sender_id === meId.value
}

// 实时：本会话新消息提示 → 抬高水位并补取；重连 → 补全（含离线积累）。
const unsubRealtime = subscribeRealtime((ev) => {
  if (ev.type === 'connected') {
    if (messageBySeq.size === 0) void loadLatest()
    else void syncLoop()
    return
  }
  if (ev.type === 'message' && ev.conversation_id === conversationId.value) {
    pendingHigh = Math.max(pendingHigh, ev.seq)
    void syncLoop()
  }
})

// 路由参数变化（复用组件）→ 重建会话上下文。
watch(
  () => route.params.id,
  (newId) => {
    const id = String(newId)
    if (id === conversationId.value) return
    conversationId.value = id
    invalidate()
    void loadHeader()
    void loadLatest()
  },
)

void loadHeader()
void loadLatest()
</script>

<template>
  <div class="chat">
    <ErrorState v-if="headerError" :message="headerError" retryable @retry="loadHeader" />
    <ErrorState v-else-if="notFound" :message="'会话不存在或不可用。'" />
    <template v-else>
      <header class="chat__head">
        <img v-if="conversation?.listing.cover" :src="conversation.listing.cover" class="chat__cover" :alt="conversation.listing.title" />
        <div class="chat__head-main">
          <div class="chat__peer">{{ conversation?.other_user.nickname ?? '…' }}</div>
          <div class="chat__listing">{{ conversation?.listing.title }}</div>
        </div>
      </header>

      <div ref="scroller" class="chat__body" @scroll="onScroll">
        <button v-if="hasMoreEarlier" class="chat__earlier" @click="loadEarlier">加载更早</button>
        <p v-if="!loading && messages.length === 0" class="chat__empty">还没有消息，发一句吧。</p>
        <div v-for="m in messages" :key="m.id" :class="['msg', isMine(m) ? 'msg--mine' : 'msg--theirs']">
          <div class="msg__bubble">
            <img v-if="m.attachment" :src="m.attachment.url" class="msg__image" :alt="'图片'" />
            <p v-if="m.text" class="msg__text">{{ m.text }}</p>
          </div>
          <div class="msg__time">{{ formatDateTime(m.created_at) }}</div>
        </div>
      </div>

      <footer class="chat__composer">
        <p v-if="sendError" class="chat__senderror">
          {{ sendError }}
          <button v-if="pendingPayload" @click="retrySend">重试</button>
        </p>
        <div class="composer">
          <button class="composer__img" :disabled="imageBusy" @click="pickImage">图片</button>
          <input v-model="draft" class="composer__input" :disabled="sending" placeholder="输入消息…" @keydown.enter.prevent="submitText" />
          <button class="composer__send" :disabled="sending || !draft.trim()" @click="submitText">发送</button>
        </div>
        <input ref="fileInput" type="file" accept="image/jpeg,image/png,image/webp" hidden @change="onImageChosen" />
      </footer>
    </template>
  </div>
</template>

<style scoped>
.chat {
  display: flex;
  flex-direction: column;
  height: calc(100dvh - var(--header-height) - var(--nav-height, 60px));
}
.chat__head {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 16px;
  border-bottom: 1px solid var(--line);
}
.chat__cover {
  width: 40px;
  height: 40px;
  border-radius: 8px;
  object-fit: cover;
  background: var(--paper-soft);
}
.chat__peer {
  font-weight: 700;
}
.chat__listing {
  color: var(--ink-soft);
  font-size: 12px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 220px;
}
.chat__body {
  flex: 1;
  overflow-y: auto;
  padding: 12px 16px;
}
.chat__empty {
  text-align: center;
  color: var(--ink-faint);
  margin-top: 40px;
}
.chat__earlier {
  display: block;
  margin: 0 auto 10px;
  color: var(--ink-soft);
  font-size: 13px;
  background: none;
  border: none;
}
.msg {
  display: flex;
  flex-direction: column;
  margin-bottom: 12px;
}
.msg--mine {
  align-items: flex-end;
}
.msg--theirs {
  align-items: flex-start;
}
.msg__bubble {
  max-width: 76%;
  padding: 10px 12px;
  border-radius: 12px;
  background: var(--paper-soft);
  border: 1px solid var(--line);
}
.msg--mine .msg__bubble {
  background: var(--brand);
  color: #fff;
  border-color: var(--brand);
}
.msg__text {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
}
.msg__image {
  display: block;
  max-width: 180px;
  border-radius: 8px;
  margin-bottom: 4px;
}
.msg__time {
  font-size: 11px;
  color: var(--ink-faint);
  margin-top: 3px;
}
.chat__composer {
  border-top: 1px solid var(--line);
  padding: 10px 12px;
  background: var(--paper);
}
.chat__senderror {
  color: var(--brand-strong);
  font-size: 12px;
  margin: 0 0 6px;
}
.chat__senderror button {
  color: var(--brand);
  background: none;
  border: none;
  margin-left: 6px;
  font-weight: 600;
}
.composer {
  display: flex;
  align-items: center;
  gap: 8px;
}
.composer__img {
  min-height: 40px;
  padding: 0 12px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--paper);
  color: var(--ink-soft);
}
.composer__input {
  flex: 1;
  min-height: 40px;
  padding: 0 12px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  font-size: 15px;
}
.composer__send {
  min-height: 40px;
  padding: 0 16px;
  border: none;
  border-radius: var(--radius);
  background: var(--brand);
  color: #fff;
  font-weight: 600;
}
.composer__send:disabled {
  opacity: 0.5;
}
</style>