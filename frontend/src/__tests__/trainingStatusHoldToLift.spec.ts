import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'

import { mount, type VueWrapper } from '@vue/test-utils'
import { defineComponent, ref } from 'vue'

import {
  HOLD_MS,
  pressOutcome,
  useHoldToLift,
} from '@/features/trainingStatus/composables/useHoldToLift'

const Liftable = defineComponent({
  setup() {
    const el = ref<HTMLElement | null>(null)
    const noop = () => {}
    const hold = useHoldToLift({
      outcome: pressOutcome,
      onLift: noop,
      onFollow: noop,
      onDrop: noop,
      onEnd: noop,
    })
    return { el, down: (event: PointerEvent) => hold.arm(event, el.value) }
  },
  template: '<div ref="el" @pointerdown="down" />',
})

function pointer(target: EventTarget, type: string) {
  const init = { bubbles: true, isPrimary: true, button: 0, pointerId: 1, pointerType: 'touch' }
  target.dispatchEvent(new PointerEvent(type, { ...init, clientX: 200, clientY: 300 }))
}

function touchEnd(): boolean {
  const event = new Event('touchend', { bubbles: true, cancelable: true })
  window.dispatchEvent(event)
  return event.defaultPrevented
}

describe('the end of a touch on a liftable element', () => {
  let wrapper: VueWrapper | undefined

  beforeAll(() => {
    for (const name of ['setPointerCapture', 'releasePointerCapture'] as const) {
      Object.defineProperty(Element.prototype, name, { value: () => {}, configurable: true })
    }
    Object.defineProperty(Element.prototype, 'hasPointerCapture', {
      value: () => false,
      configurable: true,
    })
  })

  beforeEach(() => {
    vi.useFakeTimers()
    wrapper = mount(Liftable, { attachTo: document.body })
  })

  afterEach(() => {
    wrapper?.unmount()
    vi.useRealTimers()
  })

  it('is cancelled once the element was lifted and let go, so no click follows', () => {
    pointer(wrapper!.element, 'pointerdown')
    vi.advanceTimersByTime(HOLD_MS)
    expect(wrapper!.element.hasAttribute('data-lifted')).toBe(true)
    pointer(window, 'pointerup')
    expect(touchEnd()).toBe(true)
  })

  it('is left alone after a short tap, which opens what it touched', () => {
    pointer(wrapper!.element, 'pointerdown')
    vi.advanceTimersByTime(HOLD_MS / 2)
    pointer(window, 'pointerup')
    expect(touchEnd()).toBe(false)
  })

  it('is left alone once the element is unmounted', () => {
    pointer(wrapper!.element, 'pointerdown')
    vi.advanceTimersByTime(HOLD_MS)
    pointer(window, 'pointerup')
    wrapper!.unmount()
    wrapper = undefined
    expect(touchEnd()).toBe(false)
  })
})
