import { readdirSync, readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'

import { flushPromises, mount } from '@vue/test-utils'
import { ref } from 'vue'
import { createMemoryHistory, createRouter, RouterLink } from 'vue-router'

import type {
  PastWeek,
  Planning,
  PlanningWeek,
  SuggestedDay,
  SuggestedSession,
  Suggestion,
  TrainingStatus,
} from '@/features/trainingStatus/types'

import i18n from '@/i18n'
import DayTag from '@/features/trainingStatus/components/DayTag.vue'
import MoveMenu from '@/features/trainingStatus/components/MoveMenu.vue'
import StrengthRow from '@/features/trainingStatus/components/StrengthRow.vue'
import WeekBody from '@/features/trainingStatus/components/WeekBody.vue'
import WeekChart from '@/features/trainingStatus/components/WeekChart.vue'
import TrainingStatusWeekView from '@/features/trainingStatus/views/TrainingStatusWeekView.vue'
import {
  type FiguredWeek,
  type WeekModel,
  weekAhead,
  weekDays,
  weekFromPast,
  weekFromSuggestion,
  weekTotals,
} from '@/features/trainingStatus/utils/suggestion'
import { formatNumber, withUnit } from '@/features/trainingStatus/utils/format'
import { addDays } from '@/features/trainingStatus/utils/weeks'

let status: TrainingStatus | undefined
let past: PastWeek | undefined

function mutation() {
  return { mutate: vi.fn<() => void>(), isPending: ref(false), isError: ref(false) }
}

// Only the server seams are replaced: the screens read the status and the past week as fetched.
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
  usePastWeekQuery: () => ({
    data: ref(past),
    error: ref(null),
    isPending: ref(false),
    isError: ref(false),
    refetch: vi.fn<() => void>(),
  }),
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
    km: 5,
    reasons: [],
    ...fields,
  }
}

/** Rest, the main session, three easy days, the last of them optional, the long run on Sunday. */
function plannedWeek(monday: string): SuggestedDay[] {
  const day = (i: number) => addDays(monday, i)
  return [
    planned(day(0), { kind: 'rest', minutes: 0, load: 0, km: null }),
    planned(day(1), { kind: 'quality', session: VO2MAX, minutes: 45, load: 120, km: 10 }),
    planned(day(2)),
    planned(day(3)),
    planned(day(4)),
    planned(day(5), { optional: true }),
    planned(day(6), { kind: 'long', minutes: 100, load: 150, km: 18, distance_km: 18 }),
  ]
}

const CURRENT = '2026-11-30'
const LAST = '2026-11-23'
const NEXT = '2026-12-07'
const OUTLINED = '2026-12-14'

/** Tuesday 1 December, a half marathon on the 20th, every figure of this week set so that a leak shows. */
function suggestion(): Suggestion {
  const [, ...days] = plannedWeek(CURRENT)
  return {
    day: '2026-12-01',
    signals: [],
    held: [],
    week: {
      start: CURRENT,
      done_days: [{ day: CURRENT, load: 50, minutes: 40, km: 8, hard: false }],
      target: 600,
      projected: 700,
      projected_km: 60,
      block: 'threshold',
      block_week: 3,
      mode: 'light',
    },
    days,
    done_today: null,
    paces: { threshold: 250, vo2max_slow: 214, vo2max_fast: 205, easy: 331 },
    moves: [],
    strength: { sessions: [] },
    goal: {
      kind: 'half',
      day: '2026-12-20',
      days_left: 19,
      phase: 'general',
      expected_seconds: 5520,
      low_seconds: 5340,
      high_seconds: 5760,
      target_seconds: null,
      specific_weeks: 8,
      specific_weeks_left: 8,
    },
    ahead: {
      next: {
        week: {
          start: NEXT,
          target: 650,
          block: 'vo2max',
          block_week: 1,
          mode: 'normal',
          projected: 610,
          projected_km: 47,
        },
        days: plannedWeek(NEXT),
      },
      outline: [
        {
          start: OUTLINED,
          block: 'vo2max',
          block_week: 2,
          target: null,
          days: plannedWeek(OUTLINED).map(({ day, kind, optional }) => ({ day, kind, optional })),
        },
      ],
    },
  }
}

/** The week before this one, run day by day; the plan kept for the days `kept` says. */
function pastWeek(kept: (day: SuggestedDay, i: number) => boolean): PastWeek {
  const plan = plannedWeek(LAST)
  return {
    start_date: LAST,
    previous_start_date: '2026-11-16',
    days: plan.map((p, i) => ({
      date: p.day,
      done: {
        day: p.day,
        load: p.kind === 'rest' ? 0 : p.load,
        minutes: p.kind === 'rest' ? 0 : p.minutes,
        km: p.kind === 'rest' ? 0 : (p.km ?? 0),
        hard: p.kind === 'quality',
      },
      planned: kept(p, i) ? p : null,
    })),
    week: { target: 600, block: 'threshold', block_week: 2, mode: 'normal' },
    review: null,
  }
}

const ALL_KEPT = () => true
const NONE_KEPT = () => false

const router = createRouter({
  history: createMemoryHistory(),
  routes: [
    ...['overview', 'session', 'week', 'load', 'settings'].map((name) => ({
      path: `/${name}`,
      name: `training-status-${name}`,
      component: { render: () => null },
    })),
    {
      path: '/strength/:slot',
      name: 'training-status-strength',
      component: { render: () => null },
    },
    {
      path: '/activity/:id',
      name: 'training-status-activity',
      component: { render: () => null },
    },
    {
      path: '/planning',
      name: 'training-status-planning',
      component: { render: () => null },
    },
  ],
})

let wrapper: ReturnType<typeof mount> | undefined

// The screens lay out their cards in the order a Pinia store keeps.
beforeEach(() => {
  setActivePinia(createPinia())
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
  past = undefined
})

async function mountWeek(week: string, s: Suggestion = suggestion(), planning?: Planning) {
  status = { activities_pending: 0, load: {}, suggestion: s, planning } as unknown as TrainingStatus
  await router.push({ name: 'training-status-week', query: { week } })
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
  await flushPromises()
  return wrapper
}

function dayRows(w: ReturnType<typeof mount>) {
  return w.findAll('section > ol > li')
}

const t = (key: string, named: Record<string, unknown> = {}) =>
  i18n.global.t(`trainingStatus.${key}`, named)
const PLANNED_PREFIX = t('today.planned', { title: '' }).trim()

/** The figure at the head of the week, the line under it, and what the chart is read out as. */
function heading(w: ReturnType<typeof mount>) {
  const value = w.find('.text-display')
  return {
    value: value.text(),
    hint: value.element.nextElementSibling?.textContent?.trim(),
    chart: w.find('figure').attributes('aria-label'),
  }
}

async function showLoad(w: ReturnType<typeof mount>) {
  const tab = w.findAll('[role="tab"]').find((b) => b.text() === t('week.load'))
  await tab!.trigger('mousedown', { button: 0 })
  await flushPromises()
}

/** Numbers of every figure a week can carry; a block's week number is a rank, not a quantity. */
function numbersIn(value: unknown, path = ''): string[] {
  if (typeof value === 'number') return [path]
  if (value && typeof value === 'object')
    return Object.entries(value).flatMap(([key, child]) => numbersIn(child, `${path}.${key}`))
  return []
}

describe('the week on show, from its four sources', () => {
  it('reads this week from the suggestion, today first among the days ahead', () => {
    const s = suggestion()
    const week = weekFromSuggestion(s)

    expect(week.kind).toBe('current')
    expect(week.start).toBe(CURRENT)
    expect(week.days).toEqual(weekDays(s))
    expect(week.figures).toBe(s.week)
    expect(week.days.filter((d) => d.today).map((d) => d.day)).toEqual([s.days[0]!.day])
  })

  it('reads a past week as what was run, with the plan kept beside it', () => {
    const week = weekFromPast(pastWeek((_, i) => i !== 2))

    expect(week.kind).toBe('past')
    expect(week.start).toBe(LAST)
    expect(week.days).toHaveLength(7)
    expect(week.days.every((d) => d.done && !d.plan && !d.today)).toBe(true)
    expect(week.days[1]!.planned?.session).toEqual(VO2MAX)
    expect(week.days[2]!.planned).toBeUndefined()
    expect(week.figures).toEqual({ target: 600, block: 'threshold', block_week: 2, mode: 'normal' })
  })

  it('reads the next week as its projected days, none of them today nor done', () => {
    const s = suggestion()
    expect(weekAhead(s, NEXT)?.kind).toBe('next')
    const week = weekAhead(s, NEXT) as FiguredWeek

    expect(week.days.map((d) => d.plan)).toEqual(s.ahead!.next!.days)
    expect(week.days.some((d) => d.today || d.done)).toBe(false)
    expect(week.figures?.target).toBe(650)
    // The server's figures, not the sum of the days: 43 km and 430 of load.
    expect(weekTotals(week)).toEqual({
      doneKm: 0,
      doneLoad: 0,
      projectedKm: 47,
      projectedLoad: 610,
    })
  })

  it('reads a later week by its shape alone, with no figure in it at all', () => {
    const week = weekAhead(suggestion(), OUTLINED)

    expect(week?.kind).toBe('outline')
    expect(week?.days.map((d) => d.shape?.kind)).toEqual([
      'rest',
      'quality',
      'easy',
      'easy',
      'easy',
      'easy',
      'long',
    ])
    expect(week?.days.some((d) => d.plan || d.done || d.planned)).toBe(false)
    expect(numbersIn(week)).toEqual(['.block.block_week'])
  })

  it('reads no week the suggestion does not carry', () => {
    expect(weekAhead(suggestion(), '2026-12-21')).toBeNull()
    expect(weekAhead({ ...suggestion(), ahead: undefined }, NEXT)).toBeNull()
  })
})

const CARDS = [
  'session-days-card-stub',
  'strength-settings-card-stub',
  'intent-card-stub',
  'race-goal-card-stub',
]

function settingsLinks(w: ReturnType<typeof mount>) {
  return w
    .findAllComponents(RouterLink)
    .filter((link) => (link.props('to') as { name?: string }).name === 'training-status-settings')
}

// The way to the settings is in the module's own header, not in this week's.
describe('the way to the settings', () => {
  it('leaves the four setting cards and any link to them out of this week', async () => {
    const w = await mountWeek(CURRENT)

    expect(CARDS.filter((card) => w.find(card).exists())).toEqual([])
    expect(settingsLinks(w)).toEqual([])
  })

  it('leaves it out of a past week, and before the status can be shown', async () => {
    past = pastWeek(ALL_KEPT)
    expect(settingsLinks(await mountWeek(LAST))).toEqual([])
    wrapper!.unmount()

    status = undefined
    await router.push({ name: 'training-status-week' })
    wrapper = mount(TrainingStatusWeekView, {
      global: { plugins: [i18n, router, [VueQueryPlugin, { queryClient: new QueryClient() }]] },
    })
    await flushPromises()
    expect(settingsLinks(wrapper)).toEqual([])
  })
})

describe('a past week beside its Monday', () => {
  const REVIEW = {
    km: { planned: 52, done: 48.2 },
    sessions: { planned: 3, done: 2 },
    longest_km: { planned: 20, done: 21.5 },
  }
  const km = (value: number, digits = 0) => withUnit(formatNumber(value, digits), 'km')

  /** A past week whose runs, Monday first, are the given km, as the server rounds each day. */
  function ran(kms: number[]): PastWeek {
    const week = pastWeek(ALL_KEPT)
    return {
      ...week,
      days: week.days.map((d, i) => ({ ...d, done: { ...d.done, km: kms[i] ?? 0 } })),
    }
  }

  /** The table's cells, row by row, its head first. */
  function review(w: ReturnType<typeof mount>) {
    return w.findAll('table tr').map((tr) => tr.findAll('th, td').map((c) => c.text()))
  }

  /** The head of a past week gives the km run, and no planned total beside them. */
  function expectRunAlone(w: ReturnType<typeof mount>) {
    expect(heading(w).value).toBe(km(48))
    expect(heading(w).hint).toBe(t('week.kmDone'))
  }

  it('sets what was run beside what Monday planned, rounded as the week rounds km', async () => {
    past = { ...pastWeek(ALL_KEPT), review: REVIEW }
    const w = await mountWeek(LAST)

    expect(review(w)).toEqual([
      ['', t('week.review.run'), t('week.review.planned')],
      [t('week.review.km'), formatNumber(48), formatNumber(52)],
      [t('week.review.sessions'), formatNumber(2), formatNumber(3)],
      [t('week.review.longest'), km(22), km(20)],
    ])
    expectRunAlone(w)
  })

  it('gives the km run as the head does, not the raw sum the review carries', async () => {
    // Six runs of 7.94 km: 47.64 raw, but 7.9 a day as the days show them, 47.4 in all.
    past = {
      ...ran([7.9, 7.9, 7.9, 0, 7.9, 7.9, 7.9]),
      review: { ...REVIEW, km: { planned: 52, done: 47.64 } },
    }
    const w = await mountWeek(LAST)

    expect(review(w)[1]).toEqual([t('week.review.km'), formatNumber(47), formatNumber(52)])
    expect(heading(w).value).toBe(km(47))
  })

  it('gives a tenth of a km under ten, as the rest of the week does', async () => {
    past = {
      ...ran([0, 8.2]),
      review: {
        km: { planned: 9.5, done: 8.24 },
        sessions: { planned: 1, done: 0 },
        longest_km: { planned: 7.5, done: 8.24 },
      },
    }
    const w = await mountWeek(LAST)

    expect(review(w).slice(1)).toEqual([
      [t('week.review.km'), formatNumber(8.2, 1), formatNumber(9.5, 1)],
      [t('week.review.sessions'), formatNumber(0), formatNumber(1)],
      [t('week.review.longest'), km(8.2, 1), km(7.5, 1)],
    ])
  })

  it('holds figures and nothing else, with no colour to grade them', async () => {
    past = { ...pastWeek(ALL_KEPT), review: REVIEW }
    const w = await mountWeek(LAST)

    const table = w.find('table')
    expect(table.element.parentElement!.textContent).toBe(table.element.textContent)
    const cells = table.findAll('td').flatMap((c) => c.classes())
    expect(cells.filter((c) => /^text-(?!end$|foreground$)/.test(c))).toEqual([])
  })

  it('leaves the longest run out when Monday planned none', async () => {
    past = { ...pastWeek(ALL_KEPT), review: { ...REVIEW, longest_km: null } }
    const w = await mountWeek(LAST)

    expect(review(w).map((cells) => cells[0])).toEqual([
      '',
      t('week.review.km'),
      t('week.review.sessions'),
    ])
    expect(w.text()).not.toContain(t('week.review.longest'))
    expectRunAlone(w)
  })

  it('shows no table without a review, nor from a cached answer that predates it', async () => {
    past = pastWeek(ALL_KEPT)
    const none = await mountWeek(LAST)
    expect(none.find('table').exists()).toBe(false)
    expect(none.text()).not.toContain(t('week.review.planned'))
    expectRunAlone(none)
    wrapper!.unmount()

    const { review: _, ...cached } = pastWeek(ALL_KEPT)
    past = cached as PastWeek
    const old = await mountWeek(LAST)
    expect(old.find('table').exists()).toBe(false)
    expectRunAlone(old)
  })
})

describe('a past week', () => {
  it('says what was run each day, the plan kept below it, and nothing to change', async () => {
    past = pastWeek((_, i) => i !== 2)
    const w = await mountWeek(LAST)

    const rows = dayRows(w)
    expect(rows).toHaveLength(7)
    expect(rows[0]!.text()).toContain(t('week.nothing'))
    expect(rows[1]!.text()).toContain(t('week.doneHard'))
    expect(rows[1]!.text()).toContain(`${PLANNED_PREFIX} VO2max`)
    expect(rows[3]!.text()).toContain(t('week.doneEasy'))
    expect(rows[3]!.text()).toContain(`${PLANNED_PREFIX} ${t('today.titles.easy')}`)
    expect(rows[2]!.text()).not.toContain(PLANNED_PREFIX)
    expect(w.findComponent(WeekChart).props('days')).toHaveLength(7)
    expect(w.findAllComponents(MoveMenu)).toHaveLength(0)
    expect(w.text()).not.toContain(t('week.notKept'))
    expect(w.text()).not.toContain(t('week.forecast'))
    expect(w.find('session-days-card-stub').exists()).toBe(false)
    expect(w.find('race-goal-card-stub').exists()).toBe(false)
  })

  it('says once that the plan was not kept when no day kept one', async () => {
    past = pastWeek(NONE_KEPT)
    const w = await mountWeek(LAST)

    expect(dayRows(w)).toHaveLength(7)
    expect(w.text().split(t('week.notKept'))).toHaveLength(2)
    expect(w.text()).not.toContain(PLANNED_PREFIX)
  })

  it('says nothing of a plan not kept when one day kept its plan', async () => {
    past = pastWeek((_, i) => i === 6)
    const w = await mountWeek(LAST)

    expect(dayRows(w)[6]!.text()).toContain(PLANNED_PREFIX)
    expect(w.text()).not.toContain(t('week.notKept'))
  })
})

describe('the next week', () => {
  it('shows its projected days as a forecast, with nothing to move or open', async () => {
    const w = await mountWeek(NEXT)

    const rows = dayRows(w)
    expect(rows).toHaveLength(7)
    expect(rows[1]!.text()).toContain('VO2max')
    expect(rows[6]!.text()).toContain('≈')
    expect(w.text()).toContain(t('week.forecast'))
    expect(w.findComponent(WeekChart).props('days')).toHaveLength(7)
    expect(w.findComponent(WeekChart).text()).toContain('≈')
    expect(w.findAllComponents(MoveMenu)).toHaveLength(0)
    expect(w.findAllComponents(StrengthRow)).toHaveLength(0)
    expect(w.findAll('a').filter((a) => a.attributes('href') === '/session')).toHaveLength(0)
    const tags = w.findAllComponents(DayTag).map((tag) => tag.props('label'))
    expect(tags).not.toContain(t('today.title'))
    expect(w.find('session-days-card-stub').exists()).toBe(false)
    expect(w.find('strength-settings-card-stub').exists()).toBe(false)
    expect(w.find('intent-card-stub').exists()).toBe(false)
    expect(w.find('race-goal-card-stub').exists()).toBe(false)
  })

  it('gives the block and the load of its own week, not this one', async () => {
    const w = await mountWeek(NEXT)

    const block = t('today.week.block', { block: t('today.week.blocks.vo2max'), week: 1 })
    expect(w.text()).toContain(block)
    expect(w.text()).toContain(t('week.target', { target: formatNumber(650) }))
    expect(w.text()).not.toContain(t('week.modes.light'))
    expect(w.text()).not.toContain(t('week.target', { target: formatNumber(600) }))
  })
})

describe('the choice between km and load', () => {
  it('is a pair of tabs that switches the chart', async () => {
    const w = await mountWeek(CURRENT)
    const tabs = () =>
      w.findAll('[role="tab"]').map((tab) => [tab.text(), tab.attributes('aria-selected')])

    expect(tabs()).toEqual([
      [t('week.km'), 'true'],
      [t('week.load'), 'false'],
    ])
    expect(w.findComponent(WeekChart).props('metric')).toBe('km')

    await w.findAll('[role="tab"]')[1]!.trigger('mousedown', { button: 0 })
    await flushPromises()

    expect(tabs()).toEqual([
      [t('week.km'), 'false'],
      [t('week.load'), 'true'],
    ])
    expect(w.findComponent(WeekChart).props('metric')).toBe('load')
  })
})

describe('the legend of the chart', () => {
  it('names the kinds of run of this week and nothing else', async () => {
    const w = await mountWeek(CURRENT)

    const legend = w.findAll('ul').find((ul) => ul.text().includes(t('week.legend.easy')))
    expect(legend!.findAll('li').map((li) => li.text())).toEqual([
      t('week.legend.easy'),
      t('week.legend.quality'),
      t('week.legend.long'),
    ])
  })
})

describe('the lines of each kind of week', () => {
  it('speak of this week and of the rest of it on this week alone', async () => {
    const w = await mountWeek(CURRENT)

    expect(heading(w)).toEqual({
      value: withUnit(formatNumber(8, 1), 'km'),
      hint: t('week.kmHint', { planned: withUnit(formatNumber(60), 'km') }),
      chart: t('week.chartKm'),
    })
    await showLoad(w)
    expect(heading(w)).toEqual({
      value: formatNumber(50),
      hint: t('week.loadHint', { target: formatNumber(600) }),
      chart: t('week.chartLoad'),
    })
    expect(w.text()).toContain(
      t('week.loadLine', { done: formatNumber(50), projected: formatNumber(700) }),
    )
  })

  it('say what was done this week when this week gives neither a total nor a target', async () => {
    const s = suggestion()
    s.week.projected_km = null
    s.week.target = null
    const w = await mountWeek(CURRENT, s)

    expect(heading(w).hint).toBe(t('week.doneHint'))
    await showLoad(w)
    expect(heading(w).hint).toBe(t('week.doneHint'))
  })

  it('say what was run on a past week', async () => {
    past = pastWeek((_, i) => i !== 4)
    const w = await mountWeek(LAST)

    expect(heading(w)).toEqual({
      value: withUnit(formatNumber(48), 'km'),
      hint: t('week.kmDone'),
      chart: t('week.chartKmDone'),
    })
    await showLoad(w)
    expect(heading(w)).toEqual({
      value: formatNumber(430),
      hint: t('week.loadHint', { target: formatNumber(600) }),
      chart: t('week.chartLoadDone'),
    })
    expect(w.text()).toContain(t('week.loadLineDone', { done: formatNumber(430) }))
  })

  it('name the load done on a past week with no target', async () => {
    past = { ...pastWeek(ALL_KEPT), week: null }
    const w = await mountWeek(LAST)

    await showLoad(w)
    expect(heading(w).hint).toBe(t('week.loadDone'))
  })

  it('give the next week the totals of the server, as planned', async () => {
    const w = await mountWeek(NEXT)

    expect(heading(w)).toEqual({
      value: withUnit(formatNumber(47), 'km'),
      hint: t('week.kmAhead'),
      chart: t('week.chartKmAhead'),
    })
    await showLoad(w)
    expect(heading(w)).toEqual({
      value: formatNumber(610),
      hint: t('week.loadAheadHint', { target: formatNumber(650) }),
      chart: t('week.chartLoadAhead'),
    })
    expect(w.text()).toContain(t('week.loadLineAhead', { projected: formatNumber(610) }))
    // The head of the figures card and the load bar; the chart of the days keeps its own.
    for (const part of ['[data-card-key="figures"] .grid', '[data-card-key="load"]']) {
      expect(w.get(part).text()).not.toContain('≈')
    }
  })
})

const LOCALES = resolve(dirname(fileURLToPath(import.meta.url)), '../i18n/locales')

describe('the totals of a week, in every language', () => {
  // A day or a session keeps its `≈`: a week's total is the plan's own figure, written as the planning tab writes it.
  const QUALIFIER = /≈|~|\benv\.|\benviron\b|\babout\b|\bat least\b|\bau moins\b/i
  it.each(readdirSync(LOCALES))('carry no approximation in %s', (locale) => {
    const file = resolve(LOCALES, locale, 'trainingStatus.json')
    const { week, today } = JSON.parse(readFileSync(file, 'utf8')) as Record<
      'week' | 'today',
      Record<string, string>
    >
    const totals = {
      'week.kmHint': week.kmHint,
      'week.kmAhead': week.kmAhead,
      'week.loadAhead': week.loadAhead,
      'week.loadAheadHint': week.loadAheadHint,
      'week.loadLine': week.loadLine,
      'week.loadLineAhead': week.loadLineAhead,
      'today.weekKm': today.weekKm,
    }
    expect(Object.values(totals).every((value) => typeof value === 'string')).toBe(true)
    const qualified = Object.entries(totals).filter(([, value]) => QUALIFIER.test(value!))
    expect(qualified).toEqual([])
    expect(week.loadTargetHint).toBeUndefined()
  })
})

describe('a later week, by its shape alone', () => {
  it('writes no figure but the dates, the days of the month and the week of the block', async () => {
    const w = await mountWeek(OUTLINED)

    const rows = dayRows(w)
    expect(rows).toHaveLength(7)
    expect(rows[0]!.text()).toContain(t('today.titles.rest'))
    expect(rows[1]!.text()).toContain(t('today.titles.quality'))
    expect(rows[6]!.text()).toContain(t('today.titles.long'))
    expect(rows[5]!.text()).toContain(t('week.optional'))
    const badge = t('today.week.block', { block: t('today.week.blocks.vo2max'), week: 2 })
    expect(w.text()).toContain(badge)
    expect(w.text()).toContain(t('week.forecast'))
    expect(w.findComponent(WeekChart).exists()).toBe(false)
    expect(w.findAllComponents(MoveMenu)).toHaveLength(0)
    expect(w.text()).not.toContain(t('week.modes.light'))

    // Left out: the range of dates in the pager, each row's weekday and day of the month, the block's week.
    for (const el of w.findAll('nav, [data-test="day-label"]')) el.element.remove()
    expect(w.findAll('[data-test="day-label"]')).toHaveLength(0)
    const text = w.text().replace(badge, '')
    expect(text).not.toMatch(/\d/)
  })
})

function planningWeek(start: string, fields: Partial<PlanningWeek> = {}): PlanningWeek {
  return {
    start_date: start,
    block: 'vo2max',
    block_week: 1,
    phase: null,
    done_km: null,
    done_load: null,
    planned_km: 47,
    planned_load: 610,
    long_km: 18,
    race: null,
    is_paused: false,
    ...fields,
  }
}

/** The plan of the planning tab: the later week runs 73.4 km for a load of 562, far from the target of 226.4. */
function planOf(later: Partial<PlanningWeek> = {}): Planning {
  return {
    weeks: [
      planningWeek(CURRENT, { block: 'threshold', block_week: 3, done_km: 8, done_load: 50 }),
      planningWeek(NEXT),
      planningWeek(OUTLINED, { block_week: 2, planned_km: 73.4, planned_load: 562, ...later }),
    ],
  }
}

/** A later week the suggestion aims at a load of 226.4. */
function aiming(): Suggestion {
  const s = suggestion()
  s.ahead!.outline![0]!.target = 226.4
  return s
}

/** The text of a later week with its dates, its days of the month and its block's week left out. */
function undated(w: ReturnType<typeof mount>): string {
  for (const el of w.findAll('nav, [data-test="day-label"]')) el.element.remove()
  const badge = t('today.week.block', { block: t('today.week.blocks.vo2max'), week: 2 })
  return w.text().replace(badge, '')
}

describe('a later week with the plan of the planning tab', () => {
  it('writes the kilometres and the load the plan runs, as the planning tab writes them', async () => {
    const w = await mountWeek(OUTLINED, aiming(), planOf())

    const head = () => {
      const value = w.find('.text-display')
      return { value: value.text(), hint: value.element.nextElementSibling?.textContent?.trim() }
    }
    expect(head()).toEqual({ value: withUnit(formatNumber(73), 'km'), hint: t('week.kmAhead') })
    await showLoad(w)
    expect(head()).toEqual({ value: formatNumber(562), hint: t('week.loadAhead') })
    expect(w.text()).toContain(t('week.forecast'))
    expect(w.get('[data-card-key="figures"]').text()).not.toMatch(/≈|226|230/)
  })

  it('adds the two figures and nothing else: no chart, no load bar, no duration, no figure on a day', async () => {
    const w = await mountWeek(OUTLINED, aiming(), planOf())

    expect(w.findAll('[role="tab"]').map((tab) => tab.text())).toEqual([
      t('week.km'),
      t('week.load'),
    ])
    expect(w.findComponent(WeekChart).exists()).toBe(false)
    expect(w.find('[data-card-key="load"]').exists()).toBe(false)
    expect(w.text()).not.toContain(t('week.loadTitle'))
    expect(w.text()).not.toContain(t('week.modes.light'))
    const rows = dayRows(w)
    expect(rows).toHaveLength(7)
    expect(rows[1]!.text()).toContain(t('today.titles.quality'))
    w.get('[data-card-key="figures"]').element.remove()
    expect(undated(w)).not.toMatch(/\d/)
  })

  it.each<[string, Planning | undefined]>([
    ['from a status kept before the plan was served', undefined],
    ['on a paused week', planOf({ is_paused: true })],
    ['on a week the plan gives no figure', planOf({ planned_km: null, planned_load: null })],
    ['on a week the plan does not hold', { weeks: planOf().weeks.slice(0, 2) }],
  ])('shows the shape alone %s, whatever the target', async (_, planning) => {
    const w = await mountWeek(OUTLINED, aiming(), planning)

    expect(w.find('.text-display').exists()).toBe(false)
    expect(w.find('[data-card-key="figures"]').exists()).toBe(false)
    expect(w.text()).toContain(t('week.forecast'))
    expect(dayRows(w)).toHaveLength(7)
    const text = undated(w)
    expect(text).not.toContain('≈')
    expect(text).not.toContain('NaN')
    expect(text).not.toMatch(/\d/)
  })

  it('leaves the head of the next week to the suggestion', async () => {
    const w = await mountWeek(NEXT, aiming(), planOf())

    await showLoad(w)
    expect(heading(w)).toEqual({
      value: formatNumber(610),
      hint: t('week.loadAheadHint', { target: formatNumber(650) }),
      chart: t('week.chartLoadAhead'),
    })
  })
})

describe('a day with neither a plan nor a run', () => {
  it('still makes a row', () => {
    const week: WeekModel = {
      kind: 'next',
      start: NEXT,
      days: [{ day: NEXT, today: false }],
      block: {},
      figures: null,
    }
    wrapper = mount(WeekBody, {
      props: { week, suggestion: suggestion() },
      global: { plugins: [i18n, router, [VueQueryPlugin, { queryClient: new QueryClient() }]] },
    })

    expect(dayRows(wrapper)).toHaveLength(1)
    expect(dayRows(wrapper)[0]!.text()).toContain(t('week.nothing'))
  })

  it('holds its date and nothing else on one thin line; a planned day keeps two levels', () => {
    const planDay = addDays(NEXT, 1)
    const week: WeekModel = {
      kind: 'next',
      start: NEXT,
      days: [
        { day: NEXT, today: false },
        { day: planDay, today: false, plan: planned(planDay) },
      ],
      block: {},
      figures: null,
    }
    wrapper = mount(WeekBody, {
      props: { week, suggestion: suggestion() },
      global: { plugins: [i18n, router, [VueQueryPlugin, { queryClient: new QueryClient() }]] },
    })

    const [empty, run] = dayRows(wrapper)
    expect(empty!.attributes('data-day')).toBe(NEXT)
    const line = empty!.find('[data-test="day-empty"]')
    expect(line.exists()).toBe(true)
    expect(line.find('[data-test="day-label"]').text()).toMatch(/\b7$/)
    expect(line.text()).toContain(t('week.nothing'))
    expect(empty!.find('.text-section-heading').exists()).toBe(false)

    expect(run!.find('[data-test="day-empty"]').exists()).toBe(false)
    expect(run!.find('[data-test="day-label"] .text-section-heading').text()).toBe('8')
  })
})

describe('the stripe of a day', () => {
  const stripe = (row: ReturnType<typeof dayRows>[number]) =>
    row.find('span.w-1\\.5[aria-hidden="true"]').classes()

  it.each([
    [false, 'bg-brand'],
    [true, 'bg-effort'],
  ])('run today on an optional plan (hard: %s), takes its colour', async (hard, colour) => {
    const s = suggestion()
    s.days[0] = planned('2026-12-01', { optional: true })
    s.done_today = { load: 50, minutes: 40, km: 8, hard }
    const w = await mountWeek(CURRENT, s)

    const classes = stripe(dayRows(w)[1]!)
    expect(classes).toContain(colour)
    expect(classes).not.toContain('bg-brand/40')
  })

  it('optional and not run, stays light', async () => {
    const w = await mountWeek(CURRENT)

    expect(stripe(dayRows(w)[5]!)).toContain('bg-brand/40')
  })
})

describe('the load card of the week', () => {
  function loadCard(s: Suggestion) {
    wrapper = mount(WeekBody, {
      props: { week: weekFromSuggestion(s), suggestion: s },
      global: { plugins: [i18n, router, [VueQueryPlugin, { queryClient: new QueryClient() }]] },
    })
    return wrapper
      .findAll('[data-slot="card"]')
      .find((c) => c.text().includes(t('week.loadTitle')))!
  }

  it('opens the load tab, named by its title, with its why beside the link and not in it', () => {
    const s = suggestion()
    s.week.target_why = { code: 'usual', usual: 300, raised: 0.1 }
    const card = loadCard(s)

    const links = card.findAll('a')
    expect(links).toHaveLength(1)
    const link = links[0]!
    expect(link.attributes('href')).toBe(router.resolve({ name: 'training-status-load' }).href)
    const title = card.find(`[id="${link.attributes('aria-labelledby')}"]`)
    expect(title.text()).toBe(t('week.loadTitle'))
    expect(link.findAll('a, button, details, input, [tabindex]')).toHaveLength(0)
    expect(card.find('details').exists()).toBe(true)
  })
})

describe('the order of a week', () => {
  const follows = (a: Element, b: Element) =>
    Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING)

  function parts(w: ReturnType<typeof mount>) {
    const days = w.findAll('section > ol')
    expect(days).toHaveLength(1)
    const load = w
      .findAll('[data-slot="card"]')
      .filter((c) => c.text().includes(t('week.loadTitle')))
    expect(load).toHaveLength(1)
    return { days: days[0]!.element.parentElement!, load: load[0]!.element }
  }

  it.each([CURRENT, LAST, NEXT])('puts the days of %s before its load card', async (week) => {
    if (week === LAST) past = pastWeek(ALL_KEPT)
    const w = await mountWeek(week)

    const { days, load } = parts(w)
    expect(follows(days, load)).toBe(true)
  })

  it('keeps the review of a past week above its days', async () => {
    past = {
      ...pastWeek(ALL_KEPT),
      review: {
        km: { planned: 52, done: 48.2 },
        sessions: { planned: 3, done: 2 },
        longest_km: { planned: 20, done: 21.5 },
      },
    }
    const w = await mountWeek(LAST)

    const { days, load } = parts(w)
    const table = w.find('table').element
    expect(follows(table, days)).toBe(true)
    expect(follows(days, load)).toBe(true)
  })
})

describe('the race day of this week', () => {
  const TODAY = '2026-12-01'
  const AHEAD = '2026-12-03'
  const RAN = { load: 10, minutes: 12, km: 2, hard: false, activity_id: 'run-today' }

  /** This week with a half on `day`, a road race unless `pace` is null. */
  function raceWeek(day: string, pace: number | null, fields: Partial<Suggestion> = {}) {
    const s = suggestion()
    const race = planned(day, { kind: 'race', distance_km: 21.0975, km: 21.1 })
    return {
      ...s,
      days: s.days.map((d) => (d.day === day ? race : d)),
      goal: { ...s.goal!, day, phase: 'race' as const, pace, passages: [] },
      ...fields,
    }
  }

  /** The way each row of this week opens, to a session or to a run, by its day. */
  function rowLinks(s: Suggestion) {
    wrapper = mount(WeekBody, {
      props: { week: weekFromSuggestion(s), suggestion: s },
      global: { plugins: [i18n, router, [VueQueryPlugin, { queryClient: new QueryClient() }]] },
    })
    const out: Record<string, string[]> = {}
    for (const li of dayRows(wrapper)) {
      out[li.attributes('data-day') ?? ''] = li
        .findAll('a')
        .map((a) => a.attributes('href') ?? '')
        .filter((href) => /^\/(session|activity)/.test(href))
    }
    return out
  }

  it('leads to the race page on a road race to come, by its day', () => {
    expect(rowLinks(raceWeek(AHEAD, 262))[AHEAD]).toEqual([`/session?day=${AHEAD}`])
  })

  it('leads to the race page on the race day itself, named by no day', () => {
    expect(rowLinks(raceWeek(TODAY, 262))[TODAY]).toEqual(['/session'])
  })

  it('leads nowhere on a trail, which has no pace to show', () => {
    expect(rowLinks(raceWeek(AHEAD, null))[AHEAD]).toEqual([])
  })

  it('still leads to the race after a warm-up, which does not run it', () => {
    const s = raceWeek(TODAY, 262, { done_today: RAN })
    expect(rowLinks(s)[TODAY]).toEqual(['/session'])
  })

  it('leads to the run once the race is run', () => {
    const s = raceWeek(TODAY, 262, {
      done_today: { ...RAN, km: 21.2, minutes: 92 },
    })
    s.days = s.days.map((d) => (d.day === TODAY ? { ...d, is_done: true } : d))
    expect(rowLinks(s)[TODAY]).toEqual(['/activity/run-today'])
  })
})
