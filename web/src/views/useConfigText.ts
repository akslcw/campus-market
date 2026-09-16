import { ref } from 'vue'
import { listingsApi } from '@/api/listings'

/**
 * 条款/隐私文案：后端 GET /api/v1/config/ 未配置的文本项返回空串。
 * 本模块区分“未配置”（后端刻意空串，不替学校发布条款）与“加载失败”，
 * 两种情况都回退到本地默认说明，但标注口径不同。
 */
const PLACEHOLDERS: Record<string, string> = {
  terms: '本平台为同校二手交易集市，采用线下面交，平台不收款、不担保货款。请自行核实商品与交易安全。',
  privacy: '平台公开资料不含邮箱等隐私；私有内容仅授权成员可见。',
}

export type ConfigTextState = 'loading' | 'ready' | 'unconfigured' | 'unavailable'

export function useState(kind: 'terms' | 'privacy') {
  const text = ref('')
  const state = ref<ConfigTextState>('loading')
  void listingsApi
    .getSiteConfig()
    .then((cfg) => {
      const v = kind === 'terms' ? cfg.terms : cfg.privacy
      text.value = v && v.trim() ? v : PLACEHOLDERS[kind]
      // 后端刻意不填占位文本（避免替学校发布条款）；空串明确标注为“未配置”。
      state.value = v && v.trim() ? 'ready' : 'unconfigured'
    })
    .catch(() => {
      state.value = 'unavailable'
      text.value = PLACEHOLDERS[kind]
    })
  return { text, state }
}