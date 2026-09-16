import { apiFetch } from './client'
import type { Conversation, MessagePage, ChatMessage } from './types'

/**
 * 聊天业务适配（S3-01）。
 * - 会话列表/详情是普通分页；消息是 after/before/limit 键集分页。
 * - 非成员读任何会话/消息 → 后端 404，前端按“不可用”处理。
 */
export interface MessageListParams {
  after?: number
  before?: number
  limit?: number
}

export const messagingApi = {
  listConversations(opts?: { signal?: AbortSignal }) {
    return apiFetch<{ count: number; next: string | null; previous: string | null; results: Conversation[] }>(
      '/api/v1/conversations/',
      opts,
    )
  },
  getConversation(id: string, opts?: { signal?: AbortSignal }) {
    return apiFetch<Conversation>(`/api/v1/conversations/${id}/`, opts)
  },
  openConversation(listingId: string) {
    return apiFetch<Conversation>('/api/v1/conversations/', {
      method: 'POST',
      body: { listing: listingId },
    })
  },
  listMessages(id: string, params: MessageListParams = {}, opts?: { signal?: AbortSignal }) {
    const qs = new URLSearchParams()
    if (params.after != null) qs.set('after', String(params.after))
    if (params.before != null) qs.set('before', String(params.before))
    if (params.limit != null) qs.set('limit', String(params.limit))
    const q = qs.toString()
    return apiFetch<MessagePage>(`/api/v1/conversations/${id}/messages/${q ? `?${q}` : ''}`, opts)
  },
  sendMessage(id: string, payload: { client_id: string; text?: string; attachment?: string }) {
    return apiFetch<ChatMessage>(`/api/v1/conversations/${id}/messages/`, {
      method: 'POST',
      body: payload,
    })
  },
  markRead(id: string, messageId: string) {
    return apiFetch<{ last_read_seq: number }>(`/api/v1/conversations/${id}/read/`, {
      method: 'POST',
      body: { message_id: messageId },
    })
  },
}