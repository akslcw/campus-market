import { apiFetch } from './client'
import type {
  Category,
  ListingDetail,
  ListingPayload,
  ListingSummary,
  Paginated,
  Profile,
  SiteConfig,
  UploadResult,
} from './types'

/**
 * 业务 API 适配（契约草案，P05 待冻结）。
 * 本批仅覆盖账号与商品；聊天/订单等接口不在此处伪造，未实现能力由页面显式“未开放”。
 */

export interface RequestOpts {
  signal?: AbortSignal
}

export interface ListingListParams {
  q?: string
  category?: string
  sort?: 'newest' | 'price_asc' | 'price_desc'
  page?: number
}

export const listingsApi = {
  getSiteConfig(opts?: RequestOpts) {
    return apiFetch<SiteConfig>('/api/v1/config/', opts)
  },
  getCategories(opts?: RequestOpts) {
    return apiFetch<Category[]>('/api/v1/categories/', opts)
  },
  list(params: ListingListParams = {}, opts?: RequestOpts) {
    const qs = new URLSearchParams()
    if (params.q) qs.set('q', params.q)
    if (params.category) qs.set('category', params.category)
    if (params.sort) qs.set('sort', params.sort)
    if (params.page && params.page > 1) qs.set('page', String(params.page))
    const q = qs.toString()
    return apiFetch<Paginated<ListingSummary>>(`/api/v1/listings/${q ? `?${q}` : ''}`, opts)
  },
  get(id: string, opts?: RequestOpts) {
    return apiFetch<ListingDetail>(`/api/v1/listings/${id}/`, opts)
  },
  create(payload: ListingPayload) {
    return apiFetch<ListingDetail>('/api/v1/listings/', { method: 'POST', body: payload })
  },
  patch(id: string, payload: ListingPayload) {
    return apiFetch<ListingDetail>(`/api/v1/listings/${id}/`, { method: 'PATCH', body: payload })
  },
  submit(id: string) {
    return apiFetch<ListingDetail>(`/api/v1/listings/${id}/submit/`, { method: 'POST' })
  },
  /** 撤回送审：PENDING → DRAFT（与 DOMAIN_DESIGN v3 一致）。 */
  withdraw(id: string) {
    return apiFetch<ListingDetail>(`/api/v1/listings/${id}/withdraw/`, { method: 'POST' })
  },
  /** 下架已上架商品：sale_status → OFF_SHELF。 */
  takeOffShelf(id: string) {
    return apiFetch<ListingDetail>(`/api/v1/listings/${id}/off-shelf/`, { method: 'POST' })
  },
  mine(opts?: RequestOpts) {
    return apiFetch<Paginated<ListingSummary>>('/api/v1/mine/listings/', opts)
  },
  favorites(opts?: RequestOpts) {
    return apiFetch<Paginated<ListingSummary>>('/api/v1/favorites/', opts)
  },
  addFavorite(id: string) {
    return apiFetch<{ is_favorite: boolean }>(`/api/v1/listings/${id}/favorite/`, { method: 'POST' })
  },
  removeFavorite(id: string) {
    return apiFetch<{ is_favorite: boolean }>(`/api/v1/listings/${id}/favorite/`, { method: 'DELETE' })
  },
  getProfile(opts?: RequestOpts) {
    return apiFetch<Profile>('/api/v1/profile/', opts)
  },
  updateProfile(nickname: string) {
    return apiFetch<Profile>('/api/v1/profile/', { method: 'PATCH', body: { nickname } })
  },
  uploadImage(file: File, kind: 'LISTING' | 'CHAT'): Promise<UploadResult> {
    const fd = new FormData()
    fd.append('file', file)
    fd.append('kind', kind)
    return apiFetch<UploadResult>('/api/v1/uploads/', { method: 'POST', formData: fd })
  },
}