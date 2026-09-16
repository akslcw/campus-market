/**
 * 商品成色枚举：与后端 `listings.models.ListingCondition` 五个取值严格一致
 * （api/campus_market_api/listings/models.py）。不要退回旧的三档候选值，
 * 后端对未知值返回 invalid_choice（见 ACCEPTANCE_SAMPLE_01 QA-01）。
 */
export const CONDITION_OPTIONS = [
  { value: 'BRAND_NEW', label: '全新' },
  { value: 'LIKE_NEW', label: '几乎全新' },
  { value: 'GOOD', label: '成色较好' },
  { value: 'FAIR', label: '成色一般' },
  { value: 'WORN', label: '成色较差' },
] as const

export type ConditionValue = (typeof CONDITION_OPTIONS)[number]['value']

export function conditionLabel(value: string): string {
  return CONDITION_OPTIONS.find((c) => c.value === value)?.label ?? value
}
