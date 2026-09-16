import { describe, it, expect } from 'vitest'
import { safeNextPath, formatPrice, formatDateTime } from '@/composables/utils'
import { conditionLabel } from '@/constants'

describe('safeNextPath', () => {
  it('接受同源相对路径', () => {
    expect(safeNextPath('/goods/l-1')).toBe('/goods/l-1')
  })
  it('拒绝协议外链', () => {
    expect(safeNextPath('https://evil.example')).toBeNull()
  })
  it('拒绝 // 开头', () => {
    expect(safeNextPath('//evil.example')).toBeNull()
  })
  it('拒绝反斜杠', () => {
    expect(safeNextPath('/a\\b')).toBeNull()
  })
  it('拒绝非路径输入', () => {
    expect(safeNextPath('login')).toBeNull()
    expect(safeNextPath(null)).toBeNull()
  })
})

describe('formatPrice', () => {
  it('分转元', () => {
    expect(formatPrice(1500)).toBe('¥15.00')
    expect(formatPrice(8900)).toContain('89.00')
  })
})

describe('formatDateTime', () => {
  it('无效值返回占位', () => {
    expect(formatDateTime(undefined)).toBe('—')
    expect(formatDateTime('nope')).toBe('—')
  })
})

describe('conditionLabel', () => {
  it('命中枚举返回中文', () => {
    expect(conditionLabel('BRAND_NEW')).toBe('全新')
  })
  it('未知值回退原值', () => {
    expect(conditionLabel('vintage')).toBe('vintage')
  })
})