import { afterEach, describe, expect, it, vi } from 'vitest'
import { h, nextTick, ref } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createMemoryHistory, createRouter, RouterView, type RouteRecordRaw } from 'vue-router'

import type {
  PlanningWeek,
  RaceGoal,
  RunSession,
  RunSessionPage,
  Suggestion,
  SuggestionGoal,
  TrainingStatus,
} from '@/features/trainingStatus/types'

import i18n from '@/i18n'
import appRouter from '@/router'
import { useAuthStore } from '@/features/auth/stores/auth'
import { HttpError, apiFetch } from '@/services/http'
import TrainingStatusView from '@/features/trainingStatus/views/TrainingStatusView.vue'
import TrainingStatusPlanningView from '@/features/trainingStatus/views/TrainingStatusPlanningView.vue'
import {
  formatDay,
  formatMinutes,
  formatSeconds,
  withUnit,
} from '@/features/trainingStatus/utils/format'
import {
  columnAt,
  planningColumns,
  planningSegments,
  planningWeekIndex,
} from '@/features/trainingStatus/utils/planning'
import { addDays } from '@/features/trainingStatus/utils/weeks'

let status: TrainingStatus | undefined
let declared: RaceGoal | undefined

// Only the network seam is replaced; the real `HttpError` stays so `instanceof` checks hold.
vi.mock('@/services/http', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/services/http')>()),
  apiFetch: vi.fn<typeof apiFetch>(),
}))

/** The sessions the server answers, by the first day asked; an error for a range that fails. */
let sessions: Record<string, RunSession[] | Error> = {}
/** Each range of sessions asked for, as `start..end`. */
let asked: string[] = []

function answer(path: string): Promise<unknown> {
  const url = new URL(path, 'http://x')
  if (url.pathname !== '/training_status/sessions') return new Promise(() => {})
  const start = url.searchParams.get('start_date')!
  asked.push(`${start}..${url.searchParams.get('end_date')}`)
  const items = sessions[start] ?? []
  if (items instanceof Error) return Promise.reject(items)
  const page: RunSessionPage = { items, page: 1, num_records: 200, total: items.length }
  return Promise.resolve(page)
}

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
  useGoalQuery: () => ({ data: ref(declared) }),
}))

function t(key: string, values: Record<string, unknown> = {}, plural = 1): string {
  return i18n.global.t(`trainingStatus.${key}`, values, plural)
}
const day = (d: string) => formatDay(d, i18n.global.locale.value)
const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1)

const THIS_MONDAY = '2026-12-14'

function week(start: string, fields: Partial<PlanningWeek> = {}): PlanningWeek {
  const ahead = start > THIS_MONDAY
  return {
    start_date: start,
    block: 'hills',
    block_week: 1,
    phase: null,
    done_km: ahead ? null : 40,
    done_load: ahead ? null : 300,
    planned_km: 50,
    planned_load: 380,
    long_km: ahead ? 16 : null,
    race: null,
    is_paused: false,
    ...fields,
  }
}

/** `count` weeks from `first`, each given its block and its rank by `of`. */
function run(first: string, count: number, of: (i: number) => Partial<PlanningWeek>) {
  return Array.from({ length: count }, (_, i) => week(addDays(first, 7 * i), of(i)))
}

describe('the segments under the planning chart', () => {
  it('keeps two blocks of the same quality that follow each other apart', () => {
    const weeks = run('2026-11-02', 8, (i) => ({ block: 'hills', block_week: (i % 4) + 1 }))

    expect(planningSegments(weeks, THIS_MONDAY)).toEqual([
      { kind: 'block', block: 'hills', phase: null, first: 0, count: 4 },
      { kind: 'block', block: 'hills', phase: null, first: 4, count: 4 },
    ])
  })

  it('starts a block where the first week shown falls in it, and changes quality with the next', () => {
    const weeks = [
      week('2026-11-30', { block: 'vo2max', block_week: 3 }),
      week('2026-12-07', { block: 'vo2max', block_week: 4 }),
      week('2026-12-14', { block: 'threshold', block_week: 1 }),
    ]

    const segments = planningSegments(weeks, THIS_MONDAY)
    expect(segments.map((s) => [s.block, s.first, s.count])).toEqual([
      ['vo2max', 0, 2],
      ['threshold', 2, 1],
    ])
  })

  it('groups the weeks of a phase, the race week with the taper, and the recovery after', () => {
    const phases: PlanningWeek['phase'][] = [
      'general',
      'lead',
      'lead',
      'specific',
      'specific',
      'taper',
      'race',
      'recovery',
    ]
    const weeks = run('2026-12-14', 8, (i) => ({ phase: phases[i], block_week: i + 1 }))

    const segments = planningSegments(weeks, THIS_MONDAY)
    expect(segments.map((s) => [s.kind, s.phase, s.count])).toEqual([
      ['block', 'general', 1],
      ['phase', 'lead', 2],
      ['phase', 'specific', 2],
      ['phase', 'taper', 2],
      ['phase', 'recovery', 1],
    ])
  })

  it('gives the race week a segment of its own when no taper comes before it', () => {
    const weeks = run('2026-12-14', 3, (i) => ({
      phase: i < 2 ? 'general' : 'race',
      block_week: i + 1,
    }))

    const segments = planningSegments(weeks, THIS_MONDAY)
    expect(segments.map((s) => [s.kind, s.count])).toEqual([
      ['block', 2],
      ['race', 1],
    ])
  })

  it('beyond 30 weeks, joins the blocks of the cycle still to come, and keeps the one under way', () => {
    const LEAD_IN = ['specific', 'specific', 'specific', 'specific', 'taper', 'race'] as const
    // A block behind, this one in its second week, then blocks of the cycle up to the specific weeks.
    const weeks = run('2026-11-09', 36, (i) => {
      const quality = (['vo2max', 'hills', 'threshold'] as const)[Math.floor(i / 4) % 3]
      return {
        block: quality,
        block_week: (i % 4) + 1,
        phase: i < 30 ? 'general' : LEAD_IN[i - 30],
      }
    })

    const segments = planningSegments(weeks, THIS_MONDAY)
    expect(segments.map((s) => [s.kind, s.first, s.count])).toEqual([
      ['block', 0, 4],
      ['block', 4, 4],
      ['general', 8, 22],
      ['phase', 30, 4],
      ['phase', 34, 2],
    ])
    expect(weeks[5]!.start_date).toBe(THIS_MONDAY)
    expect(weeks[8]!.start_date > THIS_MONDAY).toBe(true)
  })

  it('up to 30 weeks, names every block still to come', () => {
    const weeks = run('2026-12-14', 30, (i) => ({
      block: (['vo2max', 'hills', 'threshold'] as const)[Math.floor(i / 4) % 3],
      block_week: (i % 4) + 1,
      phase: 'general',
    }))

    expect(planningSegments(weeks, THIS_MONDAY).every((s) => s.kind === 'block')).toBe(true)
    expect(planningSegments(weeks, THIS_MONDAY)).toHaveLength(8)
  })
})

describe('the figures on the columns', () => {
  function shown(weeks: PlanningWeek[], metric: 'km' | 'load') {
    return planningColumns(weeks, metric, THIS_MONDAY).map((c) => c.figure !== null)
  }

  it('stand on every column up to 20 weeks in km and 12 in load', () => {
    expect(
      shown(
        run('2026-12-14', 20, () => ({})),
        'km',
      ),
    ).toEqual(Array(20).fill(true))
    expect(
      shown(
        run('2026-12-14', 12, () => ({})),
        'load',
      ),
    ).toEqual(Array(12).fill(true))
  })

  it('beyond, stand only on this week, the highest and the race', () => {
    const weeks = run('2026-11-30', 21, (i) => ({
      planned_km: i === 9 ? 80 : 50,
      planned_load: i === 9 ? 600 : 380,
      race: i === 20 ? { km: 21.1, load: 160 } : null,
    }))
    const expected = weeks.map((_, i) => i === 2 || i === 9 || i === 20)

    expect(shown(weeks, 'km')).toEqual(expected)
    expect(shown(weeks.slice(0, 13), 'load')).toEqual(expected.slice(0, 13))
  })

  it('give what was run before this week and what is planned from it, and nothing on a paused week', () => {
    const weeks = [
      week('2026-12-07', { done_km: 60, planned_km: 63.8 }),
      week('2026-12-14', { done_km: 8.4, planned_km: 61, is_paused: false }),
      week('2026-12-21', { planned_km: 73 }),
      week('2026-12-28', { planned_km: 12, is_paused: true }),
    ]

    const columns = planningColumns(weeks, 'km', THIS_MONDAY)
    expect(columns.map((c) => [c.figure, c.figureDone])).toEqual([
      [60, true],
      [61, false],
      [73, false],
      [null, false],
    ])
  })
})

describe('the week under a finger or asked for by the address', () => {
  it('is the column the finger is over, held to the ends', () => {
    expect(columnAt(10, 0, 600, 6)).toBe(0)
    expect(columnAt(299, 0, 600, 6)).toBe(2)
    expect(columnAt(350, 50, 600, 6)).toBe(3)
    expect(columnAt(-40, 0, 600, 6)).toBe(0)
    expect(columnAt(900, 0, 600, 6)).toBe(5)
  })

  it('opens on the Monday asked for, and on this week for anything else', () => {
    const weeks = run('2026-11-30', 6, () => ({}))

    expect(planningWeekIndex('2026-12-28', weeks, THIS_MONDAY)).toBe(4)
    expect(planningWeekIndex('2026-11-30', weeks, THIS_MONDAY)).toBe(0)
    expect(planningWeekIndex(undefined, weeks, THIS_MONDAY)).toBe(2)
    expect(planningWeekIndex('nonsense', weeks, THIS_MONDAY)).toBe(2)
    expect(planningWeekIndex('2026-12-29', weeks, THIS_MONDAY)).toBe(2)
    expect(planningWeekIndex('2027-06-07', weeks, THIS_MONDAY)).toBe(2)
    expect(planningWeekIndex('2026-11-23', weeks, THIS_MONDAY)).toBe(2)
  })
})

// The chart of the maintenance story: two weeks behind, this one, then two of a new block.
const WEEKS: PlanningWeek[] = [
  week('2026-11-30', {
    block_week: 1,
    done_km: 60,
    done_load: 470,
    planned_km: 48,
    planned_load: 454,
  }),
  week('2026-12-07', {
    block_week: 2,
    done_km: 50,
    done_load: 390,
    planned_km: 63.8,
    planned_load: 493,
  }),
  week('2026-12-14', {
    block_week: 3,
    done_km: 8.4,
    done_load: 52,
    planned_km: 61,
    planned_load: 480,
  }),
  week('2026-12-21', { block_week: 4, planned_km: 73, planned_load: 560 }),
  week('2026-12-28', { block: 'threshold', block_week: 1, planned_km: 70, planned_load: 540 }),
]

function suggestion(goal: SuggestionGoal | null = null, ahead: string[] = []): Suggestion {
  const [next, ...outline] = ahead
  return {
    day: '2026-12-16',
    week: { start: THIS_MONDAY, done_days: [], block: 'hills', block_week: 3 },
    goal,
    ahead: {
      next: next ? { week: { start: next } } : null,
      outline: outline.map((start) => ({ start })),
    },
  } as unknown as Suggestion
}

function statusWith(fields: Partial<TrainingStatus>): TrainingStatus {
  return {
    load: { acute: 1 },
    suggestion: suggestion(),
    planning: { weeks: WEEKS },
    pause: null,
    ...fields,
  } as unknown as TrainingStatus
}

const HALF: SuggestionGoal = {
  day: '2027-03-07',
  days_left: 81,
  kind: 'half',
  phase: 'specific',
  expected_seconds: null,
  low_seconds: null,
  high_seconds: null,
  target_seconds: null,
  specific_weeks: 8,
  specific_weeks_left: 8,
} as SuggestionGoal

const mounted: ReturnType<typeof mount>[] = []
afterEach(() => {
  mounted.splice(0).forEach((w) => w.unmount())
  status = undefined
  declared = undefined
  sessions = {}
  asked = []
})

// The module's routes as the app declares them, each page on a stub but this one, each redirect kept.
const STUB = { template: '<div><p data-test="plain">a card</p></div>' }
const moduleRoute = appRouter.options.routes.find((r) => r.path === '/training-status')
function stubbed(child: RouteRecordRaw): RouteRecordRaw {
  if (child.redirect) return { path: child.path, name: child.name, redirect: child.redirect }
  const real = child.name === 'training-status-planning'
  const component = real ? TrainingStatusPlanningView : STUB
  return { path: child.path, name: child.name, component } as RouteRecordRaw
}

async function open(path: string) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      {
        path: '/training-status',
        component: TrainingStatusView,
        children: (moduleRoute?.children ?? []).map(stubbed),
      },
    ],
  })
  await router.push(path)
  vi.mocked(apiFetch).mockImplementation(answer)
  const pinia = createPinia()
  setActivePinia(pinia)
  useAuthStore().isAuthenticated = true
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = mount(
    { render: () => h(RouterView) },
    {
      global: { plugins: [i18n, router, pinia, [VueQueryPlugin, { queryClient }]] },
      attachTo: document.body,
    },
  )
  mounted.push(wrapper)
  await flushPromises()
  return { wrapper, router }
}

/** The page of the tab shown, not a tab drawn beside it. */
function page(wrapper: ReturnType<typeof mount>) {
  return wrapper.get('[data-testid="tab-open"]')
}

describe('the planning tab', () => {
  it('names the maintenance and the block under way, with no race', async () => {
    status = statusWith({})
    const { wrapper } = await open('/training-status/planning')

    const text = page(wrapper).text()
    expect(text).toContain(t('planning.upkeep'))
    const block = { block: t('today.week.blocks.hills'), week: 3 }
    expect(text).toContain(t('today.week.block', block))
    expect(text).not.toContain(t('raceGoal.countdown', { days: '0' }, 0))
  })

  it('says the pause under way in place of the block', async () => {
    status = statusWith({ pause: { id: 'p', first_day: '2026-12-10', last_day: null } })
    const { wrapper } = await open('/training-status/planning')

    const head = page(wrapper).get('[data-test="planning-head"]').text()
    expect(head).toContain(t('today.pause.since', { day: day('2026-12-10') }))
    const block = { block: t('today.week.blocks.hills'), week: 3 }
    expect(head).not.toContain(t('today.week.block', block))
  })

  it('names the maintenance again once the plan is back to the usual cycle after a race', async () => {
    const after = { ...HALF, day: '2026-10-18', days_left: -59, phase: 'after' as const }
    status = statusWith({ suggestion: suggestion(after) })
    const { wrapper } = await open('/training-status/planning')

    const text = page(wrapper).text()
    expect(text).toContain(t('planning.upkeep'))
    const race = { race: t('raceGoal.kinds.half'), day: day('2026-10-18') }
    expect(text).not.toContain(t('raceGoal.line', race))
  })

  it('names a race week after the race aimed at only if it holds its day', async () => {
    const weeks = [
      week('2026-11-30', { phase: 'race', planned_km: 30, race: { km: 21, load: 9 } }),
      week('2026-12-07', { phase: 'recovery' }),
      week('2026-12-14', { phase: 'general', block_week: 3, planned_km: 60 }),
      week('2027-03-01', { phase: 'race', planned_km: 30, race: { km: 15, load: 100 } }),
    ]
    status = statusWith({ suggestion: suggestion(HALF), planning: { weeks } })
    const { wrapper } = await open('/training-status/planning?week=2026-11-30')

    const raceWeek = capital(t('raceGoal.phases.race'))
    const segments = page(wrapper).findAll('[data-test="planning-segment"]')
    expect(segments.map((s) => s.findAll('span')[1]!.text())).toEqual([
      raceWeek,
      capital(t('raceGoal.phases.recovery')),
      t('today.week.blocks.hills'),
      t('raceGoal.kinds.half'),
    ])
    expect(page(wrapper).get('[data-test="planning-block"]').text()).toBe(raceWeek)
    // The race's share of its week, measured against the week and not against the tallest one.
    const columns = page(wrapper).findAll('[data-test="planning-column"]')
    const race = columns[3]!.get('[data-test="race"]')
    expect(race.attributes('style')).toContain('height: 50%')
  })

  it('names the race, its countdown and its phase', async () => {
    status = statusWith({ suggestion: suggestion(HALF) })
    const { wrapper } = await open('/training-status/planning')

    const text = page(wrapper).text()
    const race = { race: t('raceGoal.kinds.half'), day: day('2027-03-07') }
    expect(text).toContain(t('raceGoal.line', race))
    expect(text).toContain(t('raceGoal.countdown', { days: '81' }, 81))
    expect(text).not.toContain(t('planning.upkeep'))
  })

  it('names the race declared while the level is unknown, never the maintenance', async () => {
    status = statusWith({})
    declared = { day: '2027-03-07', kind: 'half', version: 1 } as unknown as RaceGoal
    const { wrapper } = await open('/training-status/planning')

    const text = page(wrapper).text()
    const race = { race: t('raceGoal.kinds.half'), day: day('2027-03-07') }
    expect(text).toContain(t('raceGoal.line', race))
    expect(text).not.toContain(t('planning.upkeep'))
  })

  it('opens on this week: what was run of what is planned', async () => {
    status = statusWith({})
    const { wrapper } = await open('/training-status/planning')

    const card = page(wrapper).get('[data-test="planning-week"]')
    expect(card.text()).toContain(t('week.relative.current'))
    expect(card.text()).toContain('8.4')
    expect(card.text()).toContain(t('planning.of', { planned: withUnit('61', 'km') }))
  })

  it('draws what was run beyond the plan apart from what was run within it', async () => {
    status = statusWith({})
    const { wrapper } = await open('/training-status/planning')

    const columns = page(wrapper).findAll('[data-test="planning-column"]')
    expect(columns).toHaveLength(5)
    const surplus = columns.map((c) => c.find('[data-test="surplus"]'))
    expect(surplus[0]!.exists()).toBe(true)
    expect(surplus[0]!.classes()).toContain('bg-brand-mid')
    expect(surplus[0]!.classes()).not.toContain('bg-brand')
    // Above what was planned: 48 of the 60 run, not of the tallest column.
    expect(surplus[0]!.attributes('style')).toContain('bottom: 80%')
    expect(surplus.slice(1).some((s) => s.exists())).toBe(false)
    // Run within the plan, in the brand colour; the plan itself, paler.
    expect(columns[1]!.get('[data-test="done"]').classes()).toContain('bg-brand')
    expect(columns[3]!.find('[data-test="done"]').exists()).toBe(false)
  })

  it('puts a segment under each block, the block under way marked', async () => {
    status = statusWith({})
    const { wrapper } = await open('/training-status/planning')

    const segments = page(wrapper).findAll('[data-test="planning-segment"]')
    const lines = segments.map((s) => s.findAll('span').map((span) => span.text()))
    expect(lines).toEqual([
      ['', t('today.week.blocks.hills'), day('2026-11-30')],
      ['', t('today.week.blocks.threshold'), day('2026-12-28')],
    ])
    expect(segments.map((s) => s.attributes('aria-current') ?? '-')).toEqual(['true', '-'])
  })

  it('reads the week of the address, a week ahead as planned', async () => {
    status = statusWith({})
    const { wrapper } = await open('/training-status/planning?week=2026-12-21')

    const card = page(wrapper).get('[data-test="planning-week"]').text()
    const dates = { start: day('2026-12-21'), end: day('2026-12-27') }
    expect(card).toContain(t('planning.dates', dates))
    expect(card).toContain(withUnit('73', 'km'))
    expect(card).toContain(t('week.kmAhead'))
  })

  it('follows the finger over the chart and the arrow keys, and says the week it rests on', async () => {
    status = statusWith({})
    const { wrapper } = await open('/training-status/planning')
    const slider = page(wrapper).get('[role="slider"]')
    vi.spyOn(slider.element, 'getBoundingClientRect').mockReturnValue({
      left: 0,
      width: 500,
      top: 0,
      height: 200,
    } as DOMRect)

    const touch = { bubbles: true, pointerType: 'touch', pointerId: 7 }
    const at = (type: string, x: number, y = 0) =>
      slider.element.dispatchEvent(new PointerEvent(type, { ...touch, clientX: x, clientY: y }))
    const card = () => page(wrapper).get('[data-test="planning-week"]').text()

    // A tap.
    at('pointerdown', 30)
    at('pointerup', 32)
    await nextTick()
    expect(card()).toContain(withUnit('60', 'km'))
    expect(card()).not.toContain(t('planning.of', { planned: withUnit('48', 'km') }))

    // A slide sideways.
    at('pointerdown', 30)
    at('pointermove', 60)
    at('pointermove', 470)
    at('pointerup', 470)
    await nextTick()
    expect(card()).toContain(withUnit('70', 'km'))

    // A scroll down that starts on the chart, until the browser takes the finger.
    at('pointerdown', 30)
    at('pointermove', 34, 40)
    at('pointermove', 260, 80)
    at('pointercancel', 260, 80)
    await nextTick()
    expect(card()).toContain(withUnit('70', 'km'))

    await slider.trigger('keydown', { key: 'ArrowLeft' })
    expect(card()).toContain(withUnit('73', 'km'))
    expect(slider.attributes('aria-valuenow')).toBe('3')
    expect(slider.attributes('aria-valuetext')).toContain(withUnit('73', 'km'))
    expect(slider.attributes('aria-valuetext')).toContain(day('2026-12-21'))
  })

  it('takes the keys of a slider', async () => {
    status = statusWith({})
    const { wrapper } = await open('/training-status/planning')
    const slider = page(wrapper).get('[role="slider"]')

    const now: string[] = []
    const keys = ['ArrowDown', 'ArrowUp', 'PageDown', 'PageUp', 'Home', 'End', 'ArrowRight']
    for (const key of keys) {
      await slider.trigger('keydown', { key })
      now.push(slider.attributes('aria-valuenow')!)
    }
    expect(now).toEqual(['1', '2', '1', '2', '0', '4', '4'])
  })

  it('switches the chart and the figure to the load', async () => {
    status = statusWith({})
    const { wrapper } = await open('/training-status/planning')

    const tabs = page(wrapper).findAll('[role="tab"]')
    const load = tabs.find((tab) => tab.text() === t('week.load'))!
    await load.trigger('mousedown', { button: 0 })
    await flushPromises()
    const card = page(wrapper).get('[data-test="planning-week"]').text()
    expect(card).toContain(t('planning.of', { planned: '480' }))
  })

  it('leaves a paused week empty, still to be chosen', async () => {
    status = statusWith({
      planning: { weeks: [...WEEKS.slice(0, 4), { ...WEEKS[4]!, is_paused: true }] },
    })
    const { wrapper } = await open('/training-status/planning?week=2026-12-28')

    const columns = page(wrapper).findAll('[data-test="planning-column"]')
    expect(columns[4]!.find('[data-test="bar"]').exists()).toBe(false)
    const card = page(wrapper).get('[data-test="planning-week"]').text()
    expect(card).toContain(t('today.titles.pause'))
  })

  it('says the plan is not loaded yet from a status kept before it, and nothing without a suggestion', async () => {
    status = statusWith({ planning: undefined })
    const kept = await open('/training-status/planning')
    expect(page(kept.wrapper).text()).toContain(t('planning.offline'))

    status = statusWith({ planning: null, suggestion: null })
    const none = await open('/training-status/planning')
    expect(page(none.wrapper).text()).not.toContain(t('planning.offline'))
  })

  it('writes no approximation on any figure, even with a predicted time', async () => {
    const predicted = { expected_seconds: 5400, low_seconds: 5300, high_seconds: 5500 }
    status = statusWith({ suggestion: suggestion({ ...HALF, ...predicted }) })
    for (const path of ['', '?week=2026-12-07', '?week=2026-12-21']) {
      const { wrapper } = await open(`/training-status/planning${path}`)
      expect(page(wrapper).text()).not.toMatch(/≈|~|\babout\b|\bat least\b/i)
    }
  })
})

describe('a plan beyond 30 weeks', () => {
  it('marks the months, and names only the block under way and the last segment', async () => {
    const LEAD_IN = ['specific', 'specific', 'specific', 'specific', 'taper', 'race'] as const
    const weeks = run('2026-11-09', 36, (i) => ({
      block: (['vo2max', 'hills', 'threshold'] as const)[Math.floor(i / 4) % 3],
      block_week: (i % 4) + 1,
      phase: i < 30 ? 'general' : LEAD_IN[i - 30],
    }))
    status = statusWith({ planning: { weeks } })
    const { wrapper } = await open('/training-status/planning')

    const months = page(wrapper).findAll('[data-test="planning-months"] span')
    expect(months).toHaveLength(36)
    const january = new Date('2027-01-04T12:00:00').toLocaleDateString('en', { month: 'narrow' })
    expect([months[1]!.text(), months[8]!.text()]).toEqual(['', january])
    const segments = page(wrapper).findAll('[data-test="planning-segment"]')
    const named = segments.map((s) => s.findAll('span').filter((span) => span.text() !== ''))
    expect(named.map((spans) => spans.map((span) => span.text()))).toEqual([
      [],
      [t('today.week.blocks.hills')],
      [],
      [],
      [capital(t('raceGoal.phases.taper'))],
    ])
  })
})

describe('a finger across the planning chart', () => {
  function drag(target: Element, dx: number) {
    const init = { bubbles: true, pointerId: 1, isPrimary: true, pointerType: 'touch' }
    const at = (type: string, x: number) => new PointerEvent(type, { ...init, clientX: x })
    target.dispatchEvent(at('pointerdown', 500))
    target.dispatchEvent(at('pointermove', 500 + dx / 2))
    target.dispatchEvent(at('pointerup', 500 + dx))
  }

  it('moves through the weeks and leaves the tab where it is; elsewhere on the page it changes tab', async () => {
    status = statusWith({})
    const { wrapper, router } = await open('/training-status/planning')
    const slider = page(wrapper).get('[role="slider"]').element
    const box = { left: 0, width: 500, top: 0, height: 200 } as DOMRect
    vi.spyOn(slider, 'getBoundingClientRect').mockReturnValue(box)

    drag(slider, -120)
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('training-status-planning')
    const dates = { start: day('2026-12-28'), end: day('2027-01-03') }
    const card = page(wrapper).get('[data-test="planning-week"]').text()
    expect(card).toContain(t('planning.dates', dates))

    drag(page(wrapper).get('[data-test="planning-week"]').element, -120)
    await flushPromises()
    const band = document.querySelector('[data-testid="tab-band"]')!
    const end = new Event('transitionend', { bubbles: true })
    Object.defineProperty(end, 'propertyName', { value: 'transform' })
    band.dispatchEvent(end)
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('training-status-load')
  })
})

// A block of VO2max and one of threshold before the maintenance story, the threshold one the oldest.
const BEHIND: PlanningWeek[] = [
  ...run('2026-10-05', 4, (i) => ({ block: 'threshold', block_week: i + 1 })),
  ...run('2026-11-02', 4, (i) => ({ block: 'vo2max', block_week: i + 1 })),
]

function repetitions(fields: Partial<RunSession>): RunSession {
  return {
    kind: 'repetitions',
    activity_id: 'run',
    date: '2026-12-01',
    repetitions: 6,
    shortest_seconds: 120,
    longest_seconds: 120,
    work_seconds: 720,
    work_metres: 3000,
    max_bpm: 171,
    type: null,
    ...fields,
  } as RunSession
}

const TYPED = repetitions({ activity_id: 'run-1', longest_seconds: 120.4, type: 'vo2max' })
// Shortest and longest far enough apart that the two written in the wrong order would show.
const UNEVEN = repetitions({
  activity_id: 'run-2',
  date: '2026-12-03',
  shortest_seconds: 82,
  longest_seconds: 87,
})
const HILL = repetitions({
  activity_id: 'run-3',
  date: '2026-12-08',
  repetitions: 8,
  shortest_seconds: 45,
  longest_seconds: 45,
  work_metres: null,
})
const HARD = {
  kind: 'hard_day',
  activity_id: 'hard-1',
  date: '2026-12-10',
  duration_minutes: 26,
  distance_km: 5.1,
} as RunSession

function shortDay(d: string): string {
  const options = { weekday: 'short', day: 'numeric', month: 'short' } as const
  return new Date(`${d}T12:00:00`).toLocaleDateString(i18n.global.locale.value, options)
}

function rows(wrapper: ReturnType<typeof mount>) {
  return page(wrapper).findAll('[data-test="planning-row"]')
}

function rowOf(wrapper: ReturnType<typeof mount>, name: string) {
  return rows(wrapper).find((r) => r.get('[data-test="row-name"]').text() === name)!
}

function sessionLines(row: ReturnType<ReturnType<typeof mount>['get']>) {
  return row.findAll('[data-test="planning-session"]').map((l) => ({
    href: l.attributes('href') ?? null,
    day: l.get('[data-test="day"]').text(),
    title: l.get('[data-test="title"]').text(),
    figures: l.find('[data-test="figures"]').exists() ? l.get('[data-test="figures"]').text() : '',
  }))
}

function perWeek(low: string, high?: string): string {
  const km = (v: string) => withUnit(v, 'km')
  const range = high ? t('predictions.range', { low, high: km(high) }) : km(low)
  return t('planning.perWeek', { range })
}
const longRun = (km: string) => t('planning.long', { km: withUnit(km, 'km') })

describe('the card of the blocks', () => {
  it('gives each block its dates and its weekly range, a finished week by what was run', async () => {
    status = statusWith({})
    const { wrapper } = await open('/training-status/planning')

    const hills = rowOf(wrapper, t('today.week.blocks.hills'))
    const dates = { start: day('2026-11-30'), end: day('2026-12-27') }
    expect(hills.get('[data-test="row-dates"]').text()).toBe(t('planning.dates', dates))
    // 60 and 50 run, then 61 and 73 planned: the 48 and the 63.8 planned behind count for nothing.
    expect(hills.get('[data-test="row-figures"]').text()).toBe(
      `${perWeek('50', '73')} · ${longRun('16')}`,
    )
    const threshold = rowOf(wrapper, t('today.week.blocks.threshold'))
    expect(threshold.get('[data-test="row-figures"]').text()).toBe(
      `${perWeek('70')} · ${longRun('16')}`,
    )
  })

  it('leaves the paused weeks and the race week out of the range, and gives the race its line', async () => {
    const goal = { ...HALF, day: '2027-01-10', days_left: 25, phase: 'taper' as const }
    const weeks = [
      week('2026-12-14', { phase: 'general', block_week: 3, planned_km: 61 }),
      week('2026-12-21', { phase: 'taper', planned_km: 40 }),
      week('2026-12-28', { phase: 'taper', planned_km: 10, is_paused: true }),
      week('2027-01-04', { phase: 'race', planned_km: 30, race: { km: 21.1, load: 150 } }),
    ]
    status = statusWith({ suggestion: suggestion(goal), planning: { weeks } })
    const { wrapper } = await open('/training-status/planning')

    const taper = rowOf(wrapper, capital(t('raceGoal.phases.taper')))
    expect(taper.get('[data-test="row-figures"]').text()).toBe(
      `${perWeek('40')} · ${longRun('16')}`,
    )
    const race = page(wrapper).get('[data-test="planning-race"]').text()
    expect(race).toContain(t('raceGoal.kinds.half'))
    expect(race).toContain(day('2027-01-10'))
  })

  it('gives the range in load once the chart is in load', async () => {
    status = statusWith({})
    const { wrapper } = await open('/training-status/planning')

    const tabs = page(wrapper).findAll('[role="tab"]')
    await tabs.find((tab) => tab.text() === t('week.load'))!.trigger('mousedown', { button: 0 })
    await flushPromises()
    const hills = rowOf(wrapper, t('today.week.blocks.hills'))
    const range = t('predictions.range', { low: '390', high: '560' })
    expect(hills.get('[data-test="row-figures"]').text()).toContain(
      t('planning.loadPerWeek', { range }),
    )
  })

  it('lists the sessions run under the block under way and the one before, never a week ahead', async () => {
    status = statusWith({ planning: { weeks: [...BEHIND, ...WEEKS] } })
    sessions = { '2026-11-30': [TYPED, UNEVEN, HILL, HARD] }
    const { wrapper } = await open('/training-status/planning')

    expect(asked.sort()).toEqual(['2026-11-02..2026-11-29', '2026-11-30..2026-12-20'])
    const range = t('predictions.range', { low: formatSeconds(82), high: formatSeconds(87) })
    expect(sessionLines(rowOf(wrapper, t('today.week.blocks.hills')))).toEqual([
      {
        href: '/training-status/activity/run-1',
        day: shortDay('2026-12-01'),
        title: t('today.titles.vo2max', { reps: 6, rep: formatMinutes(2) }),
        figures: '',
      },
      {
        href: '/training-status/activity/run-2',
        day: shortDay('2026-12-03'),
        title: t('block.repetitions', { reps: 6, rep: range }),
        figures: '',
      },
      {
        href: '/training-status/activity/run-3',
        day: shortDay('2026-12-08'),
        title: t('today.titles.hills', { reps: 8, rep: formatSeconds(45) }),
        figures: '',
      },
      {
        href: '/training-status/activity/hard-1',
        day: shortDay('2026-12-10'),
        title: t('today.titles.quality'),
        figures: `${formatMinutes(26)} · ${withUnit('5.1', 'km')}`,
      },
    ])
    const ahead = rows(wrapper)[3]!
    expect(ahead.get('[data-test="row-dates"]').text()).toContain(day('2026-12-28'))
    expect(ahead.find('[data-test="row-toggle"]').exists()).toBe(false)
    expect(sessionLines(ahead)).toEqual([])
  })

  it('reads the sessions of a block that starts this Monday', async () => {
    const weeks = [
      ...run('2026-11-16', 4, (i) => ({ block: 'vo2max', block_week: i + 1 })),
      ...run(THIS_MONDAY, 2, (i) => ({ block: 'hills', block_week: i + 1 })),
    ]
    status = statusWith({ planning: { weeks } })
    const { wrapper } = await open('/training-status/planning')

    expect(asked.sort()).toEqual(['2026-11-16..2026-12-13', '2026-12-14..2026-12-20'])
    expect(rows(wrapper).map((r) => r.attributes('aria-current') ?? '-')).toEqual(['-', 'true'])
  })

  it('names a session by its type before its missing distance', async () => {
    status = statusWith({})
    const flat = repetitions({ activity_id: 'run-1', type: 'vo2max', work_metres: null })
    sessions = { '2026-11-30': [flat] }
    const { wrapper } = await open('/training-status/planning')

    const titles = sessionLines(rowOf(wrapper, t('today.week.blocks.hills'))).map((l) => l.title)
    expect(titles).toEqual([t('today.titles.vo2max', { reps: 6, rep: formatMinutes(2) })])
  })

  it('reads the sessions of an older block only once it is opened', async () => {
    status = statusWith({ planning: { weeks: [...BEHIND, ...WEEKS] } })
    sessions = { '2026-10-05': [{ ...TYPED, date: '2026-10-07' }] }
    const { wrapper } = await open('/training-status/planning')

    const oldest = () => rows(wrapper)[0]!
    expect(oldest().get('[data-test="row-name"]').text()).toBe(t('today.week.blocks.threshold'))
    expect(asked.some((range) => range.startsWith('2026-10-05'))).toBe(false)
    const toggle = oldest().get('[data-test="row-toggle"]')
    expect(toggle.attributes('aria-expanded')).toBe('false')
    // The block under way and the one before open of themselves, with nothing to tap.
    expect(rows(wrapper)[2]!.find('[data-test="row-toggle"]').exists()).toBe(false)

    await toggle.trigger('click')
    await flushPromises()
    expect(asked).toContain('2026-10-05..2026-11-01')
    expect(oldest().get('[data-test="row-toggle"]').attributes('aria-expanded')).toBe('true')
    expect(sessionLines(oldest()).map((l) => l.href)).toEqual(['/training-status/activity/run-1'])
  })

  it('says the sessions are not loaded while offline, and keeps the chart', async () => {
    status = statusWith({})
    sessions = { '2026-11-30': new HttpError(0, 'Server unreachable') }
    const { wrapper } = await open('/training-status/planning')

    const hills = rowOf(wrapper, t('today.week.blocks.hills')).text()
    expect(hills).toContain(t('planning.sessionsOffline'))
    expect(hills).not.toContain(t('planning.offline'))
    expect(page(wrapper).find('[role="slider"]').exists()).toBe(true)
  })

  it('says the block is unavailable on any other failure', async () => {
    status = statusWith({})
    sessions = { '2026-11-30': new HttpError(500, 'Server error') }
    const { wrapper } = await open('/training-status/planning')

    const hills = rowOf(wrapper, t('today.week.blocks.hills')).text()
    expect(hills).toContain(t('block.error'))
    expect(hills).not.toContain(t('planning.sessionsOffline'))
  })

  it('writes one figure when the lowest and the highest week write alike', async () => {
    const weeks = [
      week(THIS_MONDAY, { block_week: 1, planned_km: 49.6, long_km: 14 }),
      week('2026-12-21', { block_week: 2, planned_km: 50.4, long_km: 19 }),
      week('2026-12-28', { block_week: 3, planned_km: 50, long_km: 17 }),
    ]
    status = statusWith({ planning: { weeks } })
    const { wrapper } = await open('/training-status/planning')

    const hills = rowOf(wrapper, t('today.week.blocks.hills'))
    expect(hills.get('[data-test="row-figures"]').text()).toBe(
      `${perWeek('50')} · ${longRun('19')}`,
    )
  })

  it('leaves out of the range and of the long run a week marked race by either sign', async () => {
    const marks: Partial<PlanningWeek>[] = [
      { phase: 'race', race: null },
      { phase: 'taper', race: { km: 21.1, load: 150 } },
    ]
    for (const mark of marks) {
      const weeks = [
        week(THIS_MONDAY, { phase: 'general', block_week: 3, planned_km: 61 }),
        week('2026-12-21', { phase: 'taper', planned_km: 40, long_km: 16 }),
        week('2026-12-28', { planned_km: 30, long_km: 25, ...mark }),
      ]
      status = statusWith({ planning: { weeks } })
      const { wrapper } = await open('/training-status/planning')

      const taper = rowOf(wrapper, capital(t('raceGoal.phases.taper')))
      const figures = taper.get('[data-test="row-figures"]').text()
      expect({ mark, figures }).toEqual({ mark, figures: `${perWeek('40')} · ${longRun('16')}` })
    }
  })

  it('gives the three facts of a preparation under way, each a figure and its label', async () => {
    const preparation = {
      start_date: '2026-10-19',
      longest_run_km: 30.4,
      longest_run_date: '2026-12-06',
      weekly_run_km: 47.21,
      main_sessions_run: 2,
    }
    status = statusWith({ suggestion: suggestion({ ...HALF, preparation } as SuggestionGoal) })
    const { wrapper } = await open('/training-status/planning')

    const fact = (name: string) => page(wrapper).get(`[data-fact="${name}"]`)
    const facts = page(wrapper).findAll('[data-fact]')
    expect(facts.map((f) => f.attributes('data-fact'))).toEqual(['longest', 'weekly', 'sessions'])
    expect(fact('longest').text()).toContain('30 km')
    expect(fact('longest').text()).toContain(t('week.review.longest'))
    expect(fact('longest').text()).toContain(day('2026-12-06'))
    expect(fact('weekly').text()).toContain('47 km')
    expect(fact('weekly').text()).toContain(t('raceGoal.facts.weekly'))
    expect(fact('sessions').get('dt').text()).toBe(t('raceGoal.facts.sessions'))
    expect(fact('sessions').get('dd').text()).toBe('2')
  })

  it('leaves out the average without a finished week, the longest run without a run', async () => {
    const preparation = {
      start_date: THIS_MONDAY,
      longest_run_km: null,
      longest_run_date: null,
      weekly_run_km: null,
      main_sessions_run: 0,
    }
    status = statusWith({ suggestion: suggestion({ ...HALF, preparation } as SuggestionGoal) })
    const { wrapper } = await open('/training-status/planning')

    const facts = page(wrapper).findAll('[data-fact]')
    expect(facts.map((f) => f.attributes('data-fact'))).toEqual(['sessions'])
    expect(page(wrapper).get('[data-fact="sessions"] dd').text()).toBe('0')
  })

  it('has no fact without a preparation', async () => {
    status = statusWith({})
    const { wrapper } = await open('/training-status/planning')
    expect(page(wrapper).find('[data-fact]').exists()).toBe(false)
  })
})

describe('the block of the week chosen', () => {
  async function blockLine(week: string, ahead = ['2026-12-21'], weeks = WEEKS) {
    status = statusWith({ suggestion: suggestion(null, ahead), planning: { weeks } })
    const { wrapper } = await open(`/training-status/planning?week=${week}`)
    return page(wrapper).get('[data-test="planning-block"]')
  }

  it('opens My week on a week behind, this one and the next it carries', async () => {
    for (const week of ['2026-11-30', THIS_MONDAY, '2026-12-21']) {
      const line = await blockLine(week)
      expect({ week, tag: line.element.tagName }).toEqual({ week, tag: 'A' })
      expect(line.attributes('href')).toBe(`/training-status/week?week=${week}`)
    }
  })

  it('stays words on a week My week does not carry', async () => {
    const line = await blockLine('2026-12-28')
    expect(line.element.tagName).not.toBe('A')
    expect(line.find('a').exists()).toBe(false)
    const block = { block: t('today.week.blocks.threshold'), week: 1 }
    expect(line.text()).toBe(t('today.week.block', block))
  })

  it('opens My week on a week two on that it carries, and not on one beyond', async () => {
    const ahead = ['2026-12-21', '2026-12-28']
    const weeks = [...WEEKS, week('2027-01-04', { block: 'threshold', block_week: 2 })]
    const carried = await blockLine('2026-12-28', ahead, weeks)
    expect(carried.attributes('href')).toBe('/training-status/week?week=2026-12-28')

    const beyond = await blockLine('2027-01-04', ahead, weeks)
    expect(beyond.element.tagName).not.toBe('A')
  })
})

describe('the addresses of the pages the tab replaced', () => {
  it('lead a block to the tab, on the week it started', async () => {
    status = statusWith({})
    const { wrapper, router } = await open('/training-status/block/2026-11-30')

    expect(router.currentRoute.value.name).toBe('training-status-planning')
    expect(router.currentRoute.value.query.week).toBe('2026-11-30')
    expect(page(wrapper).get('[role="slider"]').attributes('aria-valuenow')).toBe('0')
  })

  it('lead the race to the tab', async () => {
    status = statusWith({})
    const { router } = await open('/training-status/race')
    expect(router.currentRoute.value.name).toBe('training-status-planning')
  })
})
