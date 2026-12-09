import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'

import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin, onlineManager } from '@tanstack/vue-query'
import { defineComponent, ref } from 'vue'

import type { Suggestion } from '@/features/trainingStatus/types'

import i18n from '@/i18n'
import { HOLD_MS, useDragToMove } from '@/features/trainingStatus/composables/useDragToMove'
import { pressOutcome, useHoldToLift } from '@/features/trainingStatus/composables/useHoldToLift'

vi.mock('@/features/trainingStatus/services/trainingStatus', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/trainingStatus/services/trainingStatus')>()),
  // A move never answered: the row stays dropped as long as a test needs.
  moveSession: vi.fn<() => Promise<never>>(() => new Promise<never>(() => {})),
}))
vi.mock('@/composables/useToasts', () => ({
  useToasts: () => ({ success: vi.fn<() => void>(), error: vi.fn<() => void>() }),
}))

const FROM = '2026-12-05'
const TO = '2026-12-04'
// jsdom lays nothing out: each day's box, in the window, is given here.
const BOXES: Record<string, DOMRect> = {
  [FROM]: new DOMRect(0, 200, 400, 60),
  [TO]: new DOMRect(0, 100, 400, 60),
}

const suggestion = {
  days: [],
  strength: {
    sessions: [{ slot: 'b', day: FROM, is_done: false, move_days: [TO, FROM] }],
  },
} as unknown as Suggestion

// The week list reduced to Renfo B on its day and the day it is dropped on, with a card that
// lifts beside it.
const Week = defineComponent({
  setup() {
    const drag = useDragToMove()
    const card = ref<HTMLElement | null>(null)
    const noop = () => {}
    const cardHold = useHoldToLift({
      outcome: pressOutcome,
      onLift: noop,
      onFollow: noop,
      onDrop: noop,
      onEnd: noop,
    })
    return {
      card,
      lifted: drag.lifted,
      down: (event: PointerEvent) => drag.onPointerDown(event, suggestion),
      downOnCard: (event: PointerEvent) => cardHold.arm(event, card.value),
    }
  },
  template: `
    <div>
      <ol @pointerdown="down">
        <li data-day="${TO}"><span data-test="place" /></li>
        <li data-day="${FROM}">
          <div data-test="row" data-move-role="strength_b" data-move-from="${FROM}" />
        </li>
      </ol>
      <div ref="card" data-test="card" @pointerdown="downOnCard" />
    </div>`,
})

function pointer(target: EventTarget, type: string, y: number) {
  const init = { bubbles: true, isPrimary: true, button: 0, pointerId: 1, pointerType: 'touch' }
  target.dispatchEvent(new PointerEvent(type, { ...init, clientX: 200, clientY: y }))
}

describe('a session row dropped on a day that takes it', () => {
  let wrapper: VueWrapper | undefined
  let client: QueryClient

  const row = () => wrapper!.find('[data-test="row"]').element as HTMLElement
  const posed = () => row().hasAttribute('data-posed')
  const lifted = () => (wrapper!.vm as unknown as { lifted: unknown }).lifted

  function cardLifts(): boolean {
    const card = wrapper!.find('[data-test="card"]').element as HTMLElement
    pointer(card, 'pointerdown', 400)
    vi.advanceTimersByTime(HOLD_MS)
    const lifts = card.hasAttribute('data-lifted')
    pointer(window, 'pointercancel', 400)
    return lifts
  }

  async function frame(): Promise<void> {
    await vi.advanceTimersByTimeAsync(16)
    await flushPromises()
  }

  async function drop(): Promise<void> {
    pointer(row(), 'pointerdown', 230)
    vi.advanceTimersByTime(HOLD_MS)
    pointer(window, 'pointermove', 130)
    pointer(window, 'pointerup', 130)
    await vi.advanceTimersByTimeAsync(0)
    await flushPromises()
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
    client = new QueryClient()
    wrapper = mount(Week, {
      attachTo: document.body,
      global: { plugins: [i18n, [VueQueryPlugin, { queryClient: client }]] },
    })
    for (const li of wrapper.findAll('li')) {
      const box = BOXES[li.attributes('data-day') ?? '']!
      vi.spyOn(li.element, 'getBoundingClientRect').mockImplementation(() => box)
    }
    vi.spyOn(wrapper.find('ol').element, 'getBoundingClientRect').mockImplementation(
      () => new DOMRect(0, 100, 400, 160),
    )
    const days = wrapper.findAll('li').map((li) => li.element)
    Object.defineProperty(document, 'elementFromPoint', {
      configurable: true,
      value: (_x: number, y: number) =>
        days.find((li) => {
          const box = li.getBoundingClientRect()
          return y >= box.top && y <= box.bottom
        }) ?? null,
    })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = undefined
    client.clear()
    onlineManager.setOnline(true)
    Reflect.deleteProperty(document, 'elementFromPoint')
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it('stays posed while its move is sent, and keeps the one lift of the page', async () => {
    await drop()
    expect(posed(), 'the row is not posed').toBe(true)
    await frame()
    expect(posed(), 'the row left its place a frame later').toBe(true)
    expect(lifted(), 'the hole and the place closed').not.toBeNull()
    expect(cardLifts(), 'a card lifted while the move is sent').toBe(false)
  })

  it('goes back to its day when its move waits for the network', async () => {
    onlineManager.setOnline(false)
    await drop()
    await frame()
    expect(posed(), 'the row stays posed over a move paused').toBe(false)
    expect(row().style.translate, 'the row stays drawn on the other day').toBe('')
    expect(lifted(), 'the hole and the place stay open').toBeNull()
    expect(cardLifts(), 'no card lifts while the move waits for the network').toBe(true)
  })

  it('goes back when its element is given to another row', async () => {
    await drop()
    expect(posed(), 'the row is not posed').toBe(true)
    row().dataset.moveFrom = TO
    await frame()
    expect(posed(), 'another row is drawn on the place').toBe(false)
    expect(row().style.translate).toBe('')
    expect(lifted()).toBeNull()
    expect(cardLifts(), 'the lift was not given back').toBe(true)
  })

  it('goes back, and stops drawing, when its element leaves the page', async () => {
    await drop()
    const el = row()
    expect(posed(), 'the row is not posed').toBe(true)
    el.remove()
    await frame()
    expect(el.hasAttribute('data-posed'), 'a row off the page stays posed').toBe(false)
    expect(lifted()).toBeNull()
    expect(cardLifts(), 'the lift was not given back').toBe(true)
  })
})
