import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import { defineComponent, nextTick, ref } from 'vue'
import BaseDialog from '@/components/ui/BaseDialog.vue'

/**
 * BaseDialog 可访问性（QA-05）：基于 Reka UI Dialog。
 * 验证焦点进入对话框、Escape 关闭、关闭后焦点返回触发元素。
 */

const Host = defineComponent({
  components: { BaseDialog },
  setup() {
    const open = ref(false)
    return { open }
  },
  template: `
    <button id="trigger" @click="open = true">打开</button>
    <BaseDialog :open="open" title="确认" @close="open = false">
      <button id="inside">对话框内按钮</button>
    </BaseDialog>
  `,
})

async function settle() {
  await nextTick()
  await new Promise((r) => setTimeout(r, 30))
  await nextTick()
}

describe('BaseDialog（Reka UI）', () => {
  it('打开后焦点进入对话框，Escape 关闭且焦点返回触发元素', async () => {
    const wrapper = mount(Host, { attachTo: document.body })
    const trigger = wrapper.get('#trigger').element as HTMLElement
    trigger.focus()
    expect(document.activeElement).toBe(trigger)

    await trigger.click()
    await settle()

    const dialog = document.querySelector('[role="dialog"]') as HTMLElement | null
    expect(dialog).toBeTruthy()
    // 焦点已进入对话框内部
    expect(dialog!.contains(document.activeElement)).toBe(true)

    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await settle()

    expect(document.querySelector('[role="dialog"]')).toBeNull()
    // 焦点返回触发元素
    expect(document.activeElement).toBe(trigger)

    wrapper.unmount()
  })

  it('关闭按钮可点并触发 close', async () => {
    const wrapper = mount(Host, { attachTo: document.body })
    await wrapper.get('#trigger').trigger('click')
    await settle()
    const close = document.querySelector('.dialog__close') as HTMLElement | null
    expect(close).toBeTruthy()
    close!.click()
    await settle()
    expect(document.querySelector('[role="dialog"]')).toBeNull()
    wrapper.unmount()
  })
})
