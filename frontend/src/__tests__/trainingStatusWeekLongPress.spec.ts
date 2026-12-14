import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'

import { mount } from '@vue/test-utils'
import { ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import type {
  PastWeek,
  StrengthSession,
  SuggestedDay,
  SuggestedSession,
  Suggestion,
  SuggestionDoneDay,
} from '@/features/trainingStatus/types'

import i18n from '@/i18n'
import WeekBody from '@/features/trainingStatus/components/WeekBody.vue'
import {
  type WeekModel,
  weekFromPast,
  weekFromSuggestion,
} from '@/features/trainingStatus/utils/suggestion'

function mutation() {
  return { mutate: vi.fn<() => void>(), isPending: ref(false), isError: ref(false) }
}

vi.mock('@/features/trainingStatus/composables/useTrainingStatus', async (importOriginal) => ({
  ...(await importOriginal<
    typeof import('@/features/trainingStatus/composables/useTrainingStatus')
  >()),
  useMoveSessionMutation: () => mutation(),
  useCancelMoveMutation: () => mutation(),
  useMovePending: () => ref(false),
}))
vi.mock('@/composables/useToasts', () => ({
  useToasts: () => ({ success: vi.fn<() => void>(), error: vi.fn<() => void>() }),
}))

const MONDAY = '2026-11-30'
const TUESDAY = '2026-12-01'
const REST = '2026-12-02'
const EASY = '2026-12-03'
const QUALITY = '2026-12-04'

const VO2MAX: SuggestedSession = {
  type: 'vo2max',
  main: true,
  reps: 6,
  rep_seconds: 90,
  recovery_seconds: 90,
  pace_slow: 214,
  pace_fast: 205,
  warmup_seconds: 1110,
  cooldown_seconds: 600,
  seconds: 2700,
}

function planned(day: string, fields: Partial<SuggestedDay> = {}): SuggestedDay {
  return {
    day,
    is_done: false,
    kind: 'easy',
    minutes: 40,
    load: 45,
    optional: false,
    session: null,
    distance_km: null,
    km: 7,
    reasons: [],
    ...fields,
  }
}

function done(day: string, fields: Partial<SuggestionDoneDay> = {}): SuggestionDoneDay {
  return { day, load: 50, minutes: 40, km: 8, hard: false, ...fields }
}

const STRENGTH_DONE: StrengthSession = {
  slot: 'a',
  day: MONDAY,
  is_done: true,
  is_heavy: false,
  is_light: false,
  minutes: 40,
  stage: 'lead_in',
  reasons: [],
  blocks: [],
  move_days: [],
}

/** Tuesday 1 December, run already, after a run and a strength session on Monday. */
function suggestion(): Suggestion {
  return {
    day: TUESDAY,
    signals: [],
    held: [],
    week: {
      start: MONDAY,
      done_days: [done(MONDAY, { activity_id: 'run-monday' })],
      block: 'threshold',
      block_week: 2,
    },
    days: [
      planned(TUESDAY, { is_done: true }),
      planned(REST, { kind: 'rest', minutes: 0, load: 0, km: 0 }),
      planned(EASY),
      planned(QUALITY, { kind: 'quality', session: VO2MAX, load: 120, km: 10, minutes: 45 }),
    ],
    done_today: { load: 60, minutes: 45, km: 9, hard: true, activity_id: 'run-tuesday' },
    paces: { threshold: 250, vo2max_slow: 214, vo2max_fast: 205, easy: 330 },
    moves: [],
    strength: { sessions: [STRENGTH_DONE] },
  } as Suggestion
}

function past(days: SuggestionDoneDay[]): PastWeek {
  return {
    start_date: '2026-11-23',
    previous_start_date: null,
    days: days.map((d) => ({ date: d.day, done: d, planned: null })),
    week: null,
    review: null,
  } as PastWeek
}

const router = createRouter({
  history: createMemoryHistory(),
  routes: [
    ...['week', 'session', 'load'].map((name) => ({
      path: `/${name}`,
      name: `training-status-${name}`,
      component: { render: () => null },
    })),
    {
      path: '/activity/:id',
      name: 'training-status-activity',
      component: { render: () => null },
    },
    {
      path: '/strength/:slot',
      name: 'training-status-strength',
      component: { render: () => null },
    },
    {
      path: '/block/:start',
      name: 'training-status-block',
      component: { render: () => null },
    },
  ],
})

let wrapper: ReturnType<typeof mount> | undefined

// jsdom has no pointer capture, which a press armed on a movable row takes and releases.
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
  setActivePinia(createPinia())
})

afterEach(() => {
  window.dispatchEvent(new PointerEvent('pointerup', { pointerId: 1 }))
  wrapper?.unmount()
  wrapper = undefined
})

function mountWeek(week: WeekModel = weekFromSuggestion(suggestion())) {
  wrapper = mount(WeekBody, {
    props: { week, suggestion: suggestion() },
    global: { plugins: [i18n, router, [VueQueryPlugin, { queryClient: new QueryClient() }]] },
    attachTo: document.body,
  })
}

function day(d: string): HTMLElement {
  return wrapper!.get(`[data-day="${d}"]`).element as HTMLElement
}

/** The first link of a day's run row, the strength rows left out. */
function runLink(d: string): HTMLElement {
  const a = day(d).querySelector<HTMLElement>(':scope > div a[href]')
  if (!a) throw new Error(`no run link on ${d}`)
  return a
}

function strengthLink(): HTMLElement {
  const a = day(MONDAY).querySelector<HTMLElement>('a[href^="/strength/"]')
  if (!a) throw new Error('no strength link')
  return a
}

function press(on: HTMLElement, pointerType: string, button = 0): void {
  on.dispatchEvent(
    new PointerEvent('pointerdown', {
      bubbles: true,
      pointerType,
      button,
      isPrimary: true,
      pointerId: 1,
    }),
  )
}

/** Whether each native gesture the WebView starts on `on` went through, `contextmenu` first. */
function gestures(on: HTMLElement, menuPointer = 'mouse'): [boolean, boolean] {
  const menu = new PointerEvent('contextmenu', {
    bubbles: true,
    cancelable: true,
    pointerType: menuPointer,
    button: 2,
  })
  const drag = new Event('dragstart', { bubbles: true, cancelable: true })
  return [on.dispatchEvent(menu), on.dispatchEvent(drag)]
}

const NOT_MOVABLE: [string, () => HTMLElement][] = [
  ['a day run', () => runLink(MONDAY)],
  ['an easy run still to do', () => runLink(EASY)],
  ['a strength session done', strengthLink],
]

describe.each(NOT_MOVABLE)('a long press on the link of %s', (_, link) => {
  it('shows nothing native after a finger went down, whatever the menu event carries', () => {
    mountWeek()
    for (const menuPointer of ['mouse', 'touch', '']) {
      press(link(), 'touch')
      expect(gestures(link(), menuPointer)).toEqual([false, false])
    }
  })

  it('shows nothing native when no press was heard', () => {
    mountWeek()
    expect(gestures(link())).toEqual([false, false])
  })

  it("leaves the browser's menu and link drag to a mouse, right button included", () => {
    mountWeek()
    press(link(), 'mouse', 2)
    expect(gestures(link())).toEqual([true, true])
    press(link(), 'mouse')
    expect(gestures(link(), 'touch')).toEqual([true, true])
  })

  it('cannot be selected and shows no callout', () => {
    mountWeek()
    const row = link().closest<HTMLElement>('[class*="select-none"]')
    expect(row?.className).toContain('[-webkit-touch-callout:none]')
    expect(row?.dataset.moveRole).toBeUndefined()
  })

  it('arms no lift: the day does not rise after the hold', () => {
    vi.useFakeTimers()
    try {
      mountWeek()
      press(link(), 'touch')
      vi.advanceTimersByTime(2000)
      expect(wrapper!.find('[data-lifted]').exists()).toBe(false)
    } finally {
      vi.useRealTimers()
    }
  })
})

describe('a long press on a movable row', () => {
  it('shows nothing native, whatever pointer went down', () => {
    mountWeek()
    const link = runLink(QUALITY)
    expect(link.closest<HTMLElement>('[data-move-role]')?.dataset.moveRole).toBe('main')
    press(link, 'mouse', 2)
    expect(gestures(link)).toEqual([false, false])
    press(link, 'touch')
    expect(gestures(link, 'touch')).toEqual([false, false])
  })
})

describe('a long press on a day that leads nowhere', () => {
  it('keeps the native menu and text selection on a planned rest day', () => {
    mountWeek()
    const rest = day(REST)
    expect(rest.querySelector('a')).toBeNull()
    const target = rest.querySelector<HTMLElement>(':scope > div')!
    press(target, 'touch')
    expect(gestures(target)[0]).toBe(true)
    expect(rest.querySelector('[class*="select-none"]')).toBeNull()
  })

  it('keeps them on a past day done without a run, and guards the past run beside it', () => {
    mountWeek(
      weekFromPast(
        past([
          done('2026-11-23', { activity_id: 'run-23' }),
          done('2026-11-25', { load: 70, minutes: 60, km: 0, activity_id: null }),
        ]),
      ),
    )
    const ride = day('2026-11-25')
    expect(ride.querySelector('a')).toBeNull()
    const target = ride.querySelector<HTMLElement>(':scope > div')!
    press(target, 'touch')
    expect(gestures(target)[0]).toBe(true)
    expect(ride.querySelector('[class*="select-none"]')).toBeNull()

    const run = runLink('2026-11-23')
    press(run, 'touch')
    expect(gestures(run)).toEqual([false, false])
  })
})
