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

describe('a lifted element while the page moves under it', () => {
  // jsdom lays nothing out: the page, its scroll and the parent's box are kept here by hand.
  let wrapper: VueWrapper | undefined
  let scroll = 0
  let scrollHeight = 2000
  let layoutHeight = 2000
  let parentTop = 500
  const saved = (['scrollY', 'innerHeight'] as const).map(
    (name) => [name, Object.getOwnPropertyDescriptor(window, name)] as const,
  )

  function pointerAt(target: EventTarget, type: string, x: number, y: number) {
    const init = { bubbles: true, isPrimary: true, button: 0, pointerId: 1, pointerType: 'touch' }
    target.dispatchEvent(new PointerEvent(type, { ...init, clientX: x, clientY: y }))
  }

  function lifted(): HTMLElement {
    pointerAt(wrapper!.element, 'pointerdown', 200, 300)
    vi.advanceTimersByTime(HOLD_MS)
    const el = wrapper!.element as HTMLElement
    expect(el.hasAttribute('data-lifted'), 'the element did not lift').toBe(true)
    return el
  }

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
    vi.useFakeTimers({
      toFake: ['setTimeout', 'clearTimeout', 'requestAnimationFrame', 'cancelAnimationFrame'],
    })
    scroll = 0
    scrollHeight = 2000
    layoutHeight = 2000
    parentTop = 500
    Object.defineProperty(window, 'scrollY', { get: () => scroll, configurable: true })
    Object.defineProperty(window, 'innerHeight', { value: 800, configurable: true })
    // A browser scrolls no further than the scrollable height, translated boxes included.
    vi.spyOn(window, 'scrollBy').mockImplementation(((_x: number, y: number) => {
      scroll = Math.max(0, Math.min(scroll + y, scrollHeight - window.innerHeight))
    }) as typeof window.scrollBy)
    const root = document.documentElement
    Object.defineProperty(root, 'scrollHeight', { get: () => scrollHeight, configurable: true })
    vi.spyOn(root, 'getBoundingClientRect').mockImplementation(
      () => new DOMRect(0, -scroll, 400, layoutHeight),
    )
    wrapper = mount(Liftable, { attachTo: document.body })
    vi.spyOn(wrapper.element.parentElement!, 'getBoundingClientRect').mockImplementation(
      () => new DOMRect(0, parentTop - scroll, 400, 100),
    )
  })

  afterEach(() => {
    pointerAt(window, 'pointercancel', 0, 0)
    wrapper?.unmount()
    vi.useRealTimers()
    vi.restoreAllMocks()
    Reflect.deleteProperty(document.documentElement, 'scrollHeight')
    for (const [name, descriptor] of saved) {
      if (descriptor) Object.defineProperty(window, name, descriptor)
    }
  })

  it('stays under a still pointer when what is above pushes it down, frame after frame', () => {
    const el = lifted()
    parentTop += 70
    vi.advanceTimersByTime(16)
    // jsdom writes the `0` back as `0px`
    expect(el.style.translate).toMatch(/^0(px)? -70px$/)
    parentTop += 30
    vi.advanceTimersByTime(16)
    expect(el.style.translate).toMatch(/^0(px)? -100px$/)
    expect(scroll, 'a still element scrolled the page').toBe(0)
  })

  it('scrolls to the end of the page as it is laid out now, not as far as its own box reaches', () => {
    lifted()
    layoutHeight = 2070
    scrollHeight = 2500
    pointerAt(window, 'pointermove', 200, 750)
    vi.advanceTimersByTime(4000)
    expect(scroll).toBe(2000 - 800 + 70)
  })
})

describe('the one lift of the page while a drop is on its way', () => {
  // `keeps`: its drop keeps the page's one lift until `letGo`.
  const Keeper = defineComponent({
    props: { keeps: { type: Boolean, default: false } },
    setup(props, { expose }) {
      const el = ref<HTMLElement | null>(null)
      const noop = () => {}
      const hold: ReturnType<typeof useHoldToLift> = useHoldToLift({
        outcome: pressOutcome,
        onLift: noop,
        onFollow: noop,
        onDrop: () => {
          if (props.keeps) hold.keep()
        },
        onEnd: noop,
      })
      expose({ letGo: () => hold.letGo() })
      return { el, down: (event: PointerEvent) => hold.arm(event, el.value) }
    },
    template: '<div ref="el" @pointerdown="down" />',
  })
  let dropped: VueWrapper | undefined
  let other: VueWrapper | undefined

  function liftsOnHold(target: Element): boolean {
    pointer(target, 'pointerdown')
    vi.advanceTimersByTime(HOLD_MS)
    const lifted = target.hasAttribute('data-lifted')
    pointer(window, 'pointercancel')
    return lifted
  }

  function dropKept(): void {
    pointer(dropped!.element, 'pointerdown')
    vi.advanceTimersByTime(HOLD_MS)
    pointer(window, 'pointerup')
  }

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
    dropped = mount(Keeper, { props: { keeps: true }, attachTo: document.body })
    other = mount(Keeper, { attachTo: document.body })
  })

  afterEach(() => {
    dropped?.unmount()
    other?.unmount()
    vi.useRealTimers()
  })

  it('lifts nothing else until the element dropped gives it back', () => {
    dropKept()
    expect(dropped!.element.hasAttribute('data-lifted'), 'the drop kept the press').toBe(false)
    expect(liftsOnHold(other!.element), 'lifted while a drop keeps the lift').toBe(false)
    expect(liftsOnHold(dropped!.element), 'the element dropped lifted again').toBe(false)
    ;(dropped!.vm as unknown as { letGo: () => void }).letGo()
    expect(liftsOnHold(other!.element), 'nothing lifts once the lift is given back').toBe(true)
  })

  it('is given back when the element dropped is unmounted', () => {
    dropKept()
    dropped!.unmount()
    dropped = undefined
    expect(liftsOnHold(other!.element)).toBe(true)
  })

  it('is not given back when another element that lifts is unmounted', () => {
    dropKept()
    other!.unmount()
    other = mount(Keeper, { attachTo: document.body })
    const third = mount(Keeper, { attachTo: document.body })
    third.unmount()
    expect(liftsOnHold(other.element), 'lifted after another element was unmounted').toBe(false)
  })

  it('is not kept by a drop that does not keep it', () => {
    pointer(other!.element, 'pointerdown')
    vi.advanceTimersByTime(HOLD_MS)
    pointer(window, 'pointerup')
    expect(liftsOnHold(dropped!.element)).toBe(true)
  })
})
