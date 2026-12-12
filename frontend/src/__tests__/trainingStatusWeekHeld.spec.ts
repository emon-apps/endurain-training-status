import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { nextTick, ref, type Ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import type {
  SessionRole,
  StrengthSession,
  SuggestedDay,
  SuggestedSession,
  Suggestion,
  TrainingStatus,
} from '@/features/trainingStatus/types'
import type { Lifted } from '@/features/trainingStatus/composables/useDragToMove'

import i18n from '@/i18n'
import TrainingStatusWeekView from '@/features/trainingStatus/views/TrainingStatusWeekView.vue'
import { placeDay } from '@/features/trainingStatus/composables/useDragToMove'
import { moveTargets } from '@/features/trainingStatus/utils/suggestion'

let status: TrainingStatus | undefined
// The list's own drag state, as `useDragToMove` gives it to the list: a test sets what is held.
const drag = vi.hoisted(() => ({ lifted: undefined as Ref<Lifted | null> | undefined }))

function mutation() {
  return { mutate: vi.fn<() => void>(), isPending: ref(false), isError: ref(false) }
}

vi.mock('@/features/trainingStatus/composables/useDragToMove', async (importOriginal) => {
  const actual =
    await importOriginal<typeof import('@/features/trainingStatus/composables/useDragToMove')>()
  return {
    ...actual,
    useDragToMove: () => {
      const used = actual.useDragToMove()
      drag.lifted = used.lifted
      return used
    },
  }
})
// No Garmin account is linked: the week reads no send.
vi.mock('@/features/trainingStatus/composables/useWatchSends', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/trainingStatus/composables/useWatchSends')>()),
  useWatchSends: () => ref(undefined),
}))
vi.mock('@/features/trainingStatus/composables/useTrainingStatus', async (importOriginal) => ({
  ...(await importOriginal<
    typeof import('@/features/trainingStatus/composables/useTrainingStatus')
  >()),
  useTrainingStatusQuery: () => ({
    data: ref(status),
    isPending: ref(false),
    isError: ref(false),
    refetch: vi.fn<() => void>(),
  }),
  usePastWeekQuery: () => ({ data: ref(undefined), error: ref(null) }),
  useMoveSessionMutation: () => mutation(),
  useCancelMoveMutation: () => mutation(),
  useMovePending: () => ref(false),
  useStartPauseMutation: () => mutation(),
  useEndPauseMutation: () => mutation(),
}))
vi.mock('@/composables/useToasts', () => ({
  useToasts: () => ({ success: vi.fn<() => void>(), error: vi.fn<() => void>() }),
}))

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

const MONDAY = '2026-11-30'
const TUESDAY = '2026-12-01'
const WEDNESDAY = '2026-12-02'
const FRIDAY = '2026-12-04'
const SATURDAY = '2026-12-05'
const SUNDAY = '2026-12-06'
const HEIGHT = 64

function planned(day: string, fields: Partial<SuggestedDay> = {}): SuggestedDay {
  return {
    day,
    is_done: false,
    kind: 'easy',
    minutes: 30,
    load: 40,
    optional: false,
    session: null,
    distance_km: null,
    km: 5.4,
    reasons: [],
    ...fields,
  }
}

function strength(slot: 'a' | 'b', day: string, moveDays: string[]): StrengthSession {
  return {
    slot,
    day,
    is_done: false,
    is_heavy: false,
    is_light: false,
    minutes: 40,
    stage: 'lead_in',
    reasons: [],
    blocks: [],
    move_days: moveDays,
  }
}

/** Tuesday 1 December: Monday run, a VO2max session today, easy days, the long run on Sunday. */
function week(sessions: StrengthSession[] = []): Suggestion {
  return {
    day: TUESDAY,
    signals: [],
    held: [],
    week: {
      start: MONDAY,
      done_days: [{ day: MONDAY, load: 50, minutes: 40, km: 8, hard: false }],
      target: 600,
      projected: 700,
      projected_km: 60,
      mode: 'normal',
    },
    days: [
      planned(TUESDAY, { kind: 'quality', session: VO2MAX, load: 120, km: 10, minutes: 45 }),
      planned(WEDNESDAY),
      planned('2026-12-03'),
      planned(FRIDAY),
      planned(SATURDAY),
      planned(SUNDAY, { kind: 'long', load: 150, km: 18, distance_km: 18, minutes: 100 }),
    ],
    done_today: null,
    paces: { threshold: 250, vo2max_slow: 214, vo2max_fast: 205, easy: 331 },
    moves: [],
    strength: { sessions },
  }
}

const router = createRouter({
  history: createMemoryHistory(),
  routes: [
    ...['', 'overview', 'session', 'week', 'load', 'settings'].map((name) => ({
      path: `/${name}`,
      name: name ? `training-status-${name}` : 'home',
      component: { render: () => null },
    })),
    {
      path: '/strength/:slot',
      name: 'training-status-strength',
      component: { render: () => null },
    },
  ],
})

let wrapper: ReturnType<typeof mount> | undefined

beforeEach(() => {
  setActivePinia(createPinia())
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
  drag.lifted = undefined
})

function mountWeek(suggestion: Suggestion) {
  status = { activities_pending: 0, load: {}, suggestion } as unknown as TrainingStatus
  wrapper = mount(TrainingStatusWeekView, {
    global: {
      plugins: [i18n, router, [VueQueryPlugin, { queryClient: new QueryClient() }]],
      stubs: {
        RaceGoalCard: true,
        SessionDaysCard: true,
        StrengthSettingsCard: true,
        IntentCard: true,
      },
    },
  })
  return wrapper
}

/** Holds the row of `role` on `from` over `over`, as the drag would: its targets and its place. */
async function hold(suggestion: Suggestion, role: SessionRole, from: string, over: string | null) {
  const w = mountWeek(suggestion)
  const targets = moveTargets(suggestion, role, from)
  const place = placeDay(targets, from, over)
  expect(drag.lifted, 'the week list holds no drag state').toBeDefined()
  drag.lifted!.value = { from, role, height: HEIGHT, targets, over, place }
  await nextTick()
  return w
}

function tiles(w: ReturnType<typeof mount>) {
  return w.findAll('section > ol > li')
}

function tile(w: ReturnType<typeof mount>, day: string) {
  const found = w.find(`section > ol > li[data-day="${day}"]`)
  expect(found.exists(), `no tile for ${day}`).toBe(true)
  return found
}

/** The days whose place is open, read on the drawing: a place drawn taller than nothing. */
function openPlaces(w: ReturnType<typeof mount>): string[] {
  return tiles(w)
    .filter((li) =>
      li
        .findAll('[data-test="place"]')
        .some((p) => !['', '0px'].includes((p.element as HTMLElement).style.height)),
    )
    .map((li) => li.attributes('data-day') ?? '')
}

/** The hole is drawn over the box the held row keeps in the flow: its day does not grow. */
function expectOverItsRow(hole: HTMLElement) {
  expect(hole.style.height, 'the height of the hole').toBe(`${HEIGHT}px`)
  expect(hole.style.marginTop, 'the hole drawn back over its row').toBe(`-${HEIGHT}px`)
}

function marked(w: ReturnType<typeof mount>, attribute: string): string[] {
  return tiles(w)
    .filter((li) => li.attributes(attribute) !== undefined)
    .map((li) => li.attributes('data-day') ?? '')
}

describe('the week list while a session is held', () => {
  it('opens a place at the head of the day a held run aims at, and nowhere else', async () => {
    const w = await hold(week(), 'long', SUNDAY, WEDNESDAY)

    expect(tiles(w)).toHaveLength(7)
    expect(openPlaces(w), 'the days with an open place').toEqual([WEDNESDAY])
    expect(marked(w, 'data-place'), 'the tiles that say they hold the place').toEqual([WEDNESDAY])
    const head = tile(w, WEDNESDAY).element.firstElementChild as HTMLElement | null
    expect(head?.dataset.test, 'the first child of the day aimed at').toBe('place')
    expect(head?.style.height).toBe(`${HEIGHT}px`)
    expect(head?.getAttribute('aria-hidden')).toBe('true')
    expect(head?.textContent?.trim()).toBe('')
  })

  it('opens it above the run of the day for a held strength session, the hole under that session', async () => {
    const sessions = [
      strength('a', FRIDAY, [FRIDAY, WEDNESDAY]),
      strength('b', FRIDAY, [FRIDAY, TUESDAY, SATURDAY]),
    ]
    const w = await hold(week(sessions), 'strength_b', FRIDAY, TUESDAY)

    expect(tiles(w)).toHaveLength(7)
    expect(openPlaces(w), 'the days with an open place').toEqual([TUESDAY])
    const head = tile(w, TUESDAY).element.firstElementChild as HTMLElement | null
    expect(head?.dataset.test, 'the first child of the day aimed at').toBe('place')
    expect(marked(w, 'data-hole'), 'the tiles that say they hold the hole').toEqual([FRIDAY])
    const holes = tile(w, FRIDAY).findAll('[data-test="hole"]')
    expect(holes, 'the holes on Friday').toHaveLength(1)
    const before = holes[0]!.element.previousElementSibling as HTMLElement | null
    expect(before?.dataset.moveRole, 'the row the hole is left by').toBe('strength_b')
    expectOverItsRow(holes[0]!.element as HTMLElement)
    const run = tile(w, FRIDAY).find('[data-test="day-label"]')
    expect(run.classes(), 'the date of the run that stays on Friday').not.toContain('invisible')
  })

  it('shows the date of a held run in the hole left on its day, and none in the row held', async () => {
    const w = await hold(week(), 'long', SUNDAY, null)

    expect(tiles(w)).toHaveLength(7)
    expect(marked(w, 'data-hole'), 'the tiles that say they hold the hole').toEqual([SUNDAY])
    const sunday = tile(w, SUNDAY)
    const hole = sunday.find('[data-test="hole"]')
    expect(hole.exists(), 'no hole on the day of the held run').toBe(true)
    expect(hole.attributes('aria-hidden')).toBe('true')
    expectOverItsRow(hole.element as HTMLElement)
    expect(hole.text(), 'the date shown in the hole').toMatch(/^Sun\w*\s*6$/)
    const row = sunday.find(':scope > [data-move-role]')
    expect(row.exists(), 'the held row left its tile').toBe(true)
    expect(row.find('[data-test="day-label"]').classes(), 'the date in the held row').toContain(
      'invisible',
    )
  })

  it('fades a day that refuses the session and opens nothing there', async () => {
    const w = await hold(week(), 'long', SUNDAY, MONDAY)

    expect(tiles(w)).toHaveLength(7)
    expect(tile(w, MONDAY).classes()).toContain('opacity-50')
    expect(tile(w, SUNDAY).classes(), 'the day of the held run').not.toContain('opacity-50')
    expect(tile(w, MONDAY).find('[data-test="place"]').exists()).toBe(false)
    expect(openPlaces(w), 'the days with an open place').toEqual([])
    expect(marked(w, 'data-place'), 'the tiles that say they hold the place').toEqual([])
  })

  it('opens no place over its own day or off the list', async () => {
    for (const over of [SUNDAY, null]) {
      const w = await hold(week(), 'long', SUNDAY, over)

      expect(tiles(w)).toHaveLength(7)
      expect(openPlaces(w), `the days with an open place, over ${over}`).toEqual([])
      expect(marked(w, 'data-place'), `the tiles with the place, over ${over}`).toEqual([])
      wrapper!.unmount()
      wrapper = undefined
    }
  })

  it('marks the day aimed at by its place alone, with no ring', async () => {
    const w = await hold(week(), 'long', SUNDAY, WEDNESDAY)

    expect(tiles(w).filter((li) => li.classes().includes('ring-2'))).toHaveLength(0)
  })
})
