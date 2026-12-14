import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia } from 'pinia'
import { ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import type {
  Block,
  BlockSession,
  PastWeek,
  PastWeekReview,
  Suggestion,
  TrainingStatus,
} from '@/features/trainingStatus/types'

import i18n from '@/i18n'
import { HttpError, apiFetch } from '@/services/http'
import WeekBody from '@/features/trainingStatus/components/WeekBody.vue'
import TrainingStatusBlockView from '@/features/trainingStatus/views/TrainingStatusBlockView.vue'
import {
  formatDay,
  formatMinutes,
  formatNumber,
  formatSeconds,
  withUnit,
} from '@/features/trainingStatus/utils/format'
import { weekAhead, weekFromPast } from '@/features/trainingStatus/utils/suggestion'

// Only the network seam is replaced; the real `HttpError` stays so `instanceof` checks hold.
vi.mock('@/services/http', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/services/http')>()),
  apiFetch: vi.fn<typeof apiFetch>(),
}))
vi.mock('pinia', async (importOriginal) => ({
  ...(await importOriginal<typeof import('pinia')>()),
  storeToRefs: () => ({ isAuthenticated: ref(true) }),
}))
vi.mock('@/features/auth/stores/auth', () => ({ useAuthStore: () => ({}) }))

let status: TrainingStatus | undefined

function mutation() {
  return { mutate: vi.fn<() => void>(), isPending: ref(false), isError: ref(false) }
}

// `WeekBody`, mounted to compare its review with the block's rows, lifts sessions through these.
vi.mock('@/features/trainingStatus/composables/useTrainingStatus', async (importOriginal) => ({
  ...(await importOriginal<
    typeof import('@/features/trainingStatus/composables/useTrainingStatus')
  >()),
  useTrainingStatusQuery: () => ({ data: ref(status) }),
  useMoveSessionMutation: () => mutation(),
  useCancelMoveMutation: () => mutation(),
  useMovePending: () => ref(false),
}))
vi.mock('@/composables/useToasts', () => ({
  useToasts: () => ({ success: vi.fn<() => void>(), error: vi.fn<() => void>() }),
}))

const t = (key: string, values: Record<string, unknown> = {}) =>
  i18n.global.t(`trainingStatus.${key}`, values)

const START = '2026-11-09'
const END = '2026-12-06'
const FIRST = '2026-11-09'
const SECOND = '2026-11-16'
const THIRD = '2026-11-23'
const FOURTH = '2026-11-30'

function addDay(day: string, n: number): string {
  const d = new Date(`${day}T12:00:00Z`)
  d.setUTCDate(d.getUTCDate() + n)
  return d.toISOString().slice(0, 10)
}

/** A finished week of the given km a day, Monday first, rounded by day; a km weighs 8 load. */
function week(
  start: string,
  kms: number[],
  review: PastWeekReview | null,
  target: number | null = null,
): PastWeek {
  return {
    start_date: start,
    previous_start_date: null,
    days: kms.map((km, i) => ({
      date: addDay(start, i),
      done: { day: addDay(start, i), load: km * 8, minutes: km * 6, km, hard: false },
      planned: null,
    })),
    week: target == null ? null : { target },
    review,
  } as PastWeek
}

// Six runs of 7.94 km: 47.64 raw, but 7.9 a day as the days show them, 47.4 in all.
const WEEK_ONE = week(
  FIRST,
  [7.9, 7.9, 7.9, 0, 7.9, 7.9, 7.9],
  { km: { planned: 52, done: 47.64 }, sessions: { planned: 3, done: 2 }, longest_km: null },
  400,
)
const WEEK_TWO = week(
  SECOND,
  [0, 8.2],
  { km: { planned: 10, done: 8.24 }, sessions: { planned: 1, done: 0 }, longest_km: null },
  120,
)

function done(day: string, load: number, km: number) {
  return { day, load, minutes: km * 6, km, hard: false }
}

/** Wednesday of week 3: 70 run, 450 if the rest is run, for 500; week 4: 480 planned for 520. */
function suggestion(): Suggestion {
  return {
    day: addDay(THIRD, 2),
    week: {
      start: THIRD,
      done_days: [done(THIRD, 70, 9), done(addDay(THIRD, 1), 0, 0)],
      target: 500,
      projected: 450,
      projected_km: 48,
    },
    days: [{ day: addDay(THIRD, 2), kind: 'easy', load: 60, km: 8, optional: false }],
    done_today: null,
    moves: [],
    ahead: {
      next: { week: { start: FOURTH, target: 520, projected: 480, projected_km: 50 }, days: [] },
      outline: [],
    },
  } as unknown as Suggestion
}

/** A suggestion with nothing but what was done, as during an analysis or a pause. */
function lean(start: string): Suggestion {
  return {
    day: addDay(start, 2),
    week: { start, done_days: [done(start, 70, 9)] },
    days: [],
    done_today: null,
    moves: [],
  } as unknown as Suggestion
}

/** This week the block's first, the next its second, the third aiming at `target`, or with no key. */
function farWeeks(target: number | null | undefined): Suggestion {
  const s = suggestion()
  s.week.start = FIRST
  s.week.done_days = [done(FIRST, 70, 9)]
  s.ahead!.next!.week.start = SECOND
  const days = [0, 1, 2, 3, 4, 5, 6].map((i) => ({
    day: addDay(THIRD, i),
    kind: i === 1 ? ('quality' as const) : ('easy' as const),
    optional: false,
  }))
  const far = {
    start: THIRD,
    block: 'threshold' as const,
    block_week: 3,
    target: target ?? null,
    days,
  }
  if (target === undefined) delete (far as Partial<typeof far>).target
  s.ahead!.outline = [far]
  return s
}

function withSuggestion(s: Suggestion | null) {
  status = { activities_pending: 0, suggestion: s } as unknown as TrainingStatus
}

function session(fields: Partial<BlockSession>): BlockSession {
  return {
    activity_id: 'run',
    date: '2026-11-12',
    repetitions: 6,
    shortest_seconds: 120,
    longest_seconds: 120,
    work_seconds: 720,
    work_metres: 3000,
    max_bpm: 171,
    type: null,
    ...fields,
  }
}

const EVEN = session({
  activity_id: 'run-1',
  date: '2026-11-12',
  longest_seconds: 120.4,
  type: 'vo2max',
})
// Shortest and longest far enough apart that the two written in the wrong order would show.
const UNEVEN = session({
  activity_id: 'run-2',
  date: '2026-11-19',
  shortest_seconds: 82,
  longest_seconds: 87,
  work_seconds: 507,
  work_metres: 1950,
  max_bpm: null,
})
const HILLS = session({
  activity_id: 'run-3',
  date: '2026-11-26',
  repetitions: 8,
  shortest_seconds: 45,
  longest_seconds: 45,
  work_seconds: 360,
  work_metres: null,
  max_bpm: 180,
})

function block(fields: Partial<Block> = {}): Block {
  return {
    start_date: START,
    end_date: END,
    block: 'threshold',
    weeks: [WEEK_ONE, WEEK_TWO],
    sessions: [EVEN, UNEVEN, HILLS],
    ...fields,
  }
}

function makeRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/overview', name: 'training-status-overview', component: { render: () => null } },
      { path: '/week', name: 'training-status-week', component: { render: () => null } },
      { path: '/load', name: 'training-status-load', component: { render: () => null } },
      { path: '/block/:start', name: 'training-status-block', component: { render: () => null } },
      {
        path: '/activity/:id',
        name: 'training-status-activity',
        component: { render: () => null },
      },
    ],
  })
}

type Mounted = ReturnType<typeof mount>
let wrapper: Mounted | undefined

beforeEach(() => {
  vi.mocked(apiFetch).mockReset()
  status = undefined
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
})

async function mountBlock(answer: Block | Error) {
  if (answer instanceof Error) vi.mocked(apiFetch).mockRejectedValue(answer)
  else vi.mocked(apiFetch).mockResolvedValue(answer)
  const router = makeRouter()
  await router.push({ name: 'training-status-block', params: { start: START } })
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  wrapper = mount(TrainingStatusBlockView, {
    global: { plugins: [i18n, router, createPinia(), [VueQueryPlugin, { queryClient }]] },
  })
  await flushPromises()
  return { w: wrapper, router }
}

function lines(w: Mounted) {
  return w.findAll('[data-test="block-session"]').map((l) => ({
    href: l.attributes('href') ?? null,
    day: l.find('[data-test="day"]').text(),
    title: l.find('[data-test="title"]').text(),
    figures: l.find('[data-test="figures"]').exists() ? l.find('[data-test="figures"]').text() : '',
  }))
}

/** A finished week whose given days, by index from Monday, counted as a session. */
function withHard(
  past: PastWeek,
  hard: Record<number, { minutes: number; km: number; activity_id?: string; kind?: string }>,
): PastWeek {
  return {
    ...past,
    days: past.days.map((d, i) => {
      const day = hard[i]
      if (!day) return d
      const { kind, ...done } = day
      type Planned = PastWeek['days'][number]['planned']
      const planned = kind ? ({ day: d.date, kind } as unknown as Planned) : null
      return { ...d, done: { ...d.done, ...done, hard: true }, planned }
    }),
  }
}

function heading(w: Mounted): string {
  return w.find('h2').text()
}

function columns(w: Mounted) {
  return w.findAll('[data-test="block-column"]').map((c) => ({
    href: c.attributes('href') ?? null,
    name: c.attributes('aria-label') ?? null,
    figure: c.find('[data-test="figure"]').exists() ? c.find('[data-test="figure"]').text() : '',
    label: c.find('[data-test="label"]').text(),
    done: c.find('[data-test="done"]').exists(),
    planned: c.find('[data-test="planned"]').exists(),
    target: c.find('[data-test="target"]').exists(),
  }))
}

function total(w: Mounted): string | null {
  const line = w.find('[data-test="block-total"]')
  return line.exists() ? line.find('[data-test="block-total-figures"]').text() : null
}

const locale = () => i18n.global.locale.value
function period(start: string, end: string): string {
  return t('week.range', { start: formatDay(start, locale()), end: formatDay(end, locale()) })
}
const km = (value: number, digits = 0) => withUnit(formatNumber(value, digits), 'km')
const weekOf = (start: string) => period(start, addDay(start, 6))
const loadFor = (done: number, target: number) =>
  t('block.loadFor', { done: formatNumber(done), target: formatNumber(target) })
const kmFor = (done: number, planned: number) =>
  t('block.kmFor', { done: km(done), planned: km(planned) })
function columnName(start: string, line: string, target?: number): string {
  const p = weekOf(start)
  return target == null
    ? t('block.column', { period: p, line })
    : t('block.columnTarget', { period: p, line, target: formatNumber(target) })
}
function shortDay(day: string): string {
  const options = { weekday: 'short', day: 'numeric', month: 'short' } as const
  return new Date(`${day}T12:00:00`).toLocaleDateString(locale(), options)
}

describe('the page of a block', () => {
  it('reads the block from its first Monday', async () => {
    await mountBlock(block())
    expect(vi.mocked(apiFetch).mock.calls.map(([path]) => path)).toEqual([
      `/training_status/blocks/${START}`,
    ])
  })

  it('names the block, with its period under the name', async () => {
    const { w } = await mountBlock(block())
    expect(heading(w)).toBe(t('block.title', { block: t('today.week.blocks.threshold') }))
    expect(w.text()).toContain(period(START, END))
  })

  it('gives the period of a named block with no week drawn', async () => {
    const { w } = await mountBlock(block({ weeks: [] }))
    expect(w.find('[data-test="block-chart"]').exists()).toBe(false)
    expect(w.text()).toContain(period(START, END))
  })

  it('has the period alone for a title when no block is named', async () => {
    const { w } = await mountBlock(block({ block: null }))
    expect(heading(w)).toBe(period(START, END))
    expect(w.text().split(period(START, END))).toHaveLength(2)
  })

  it('draws one column a week, under the day of its Monday', async () => {
    const { w } = await mountBlock(block())
    expect(w.text()).toContain(t('block.chart'))
    expect(columns(w).map((c) => c.label)).toEqual(
      [FIRST, SECOND, THIRD, FOURTH].map((d) => formatDay(d, locale())),
    )
  })

  it('gives a finished week its load run and its target, in the words of My week', async () => {
    const { w } = await mountBlock(block())
    const [one, two] = columns(w)
    expect(one).toMatchObject({
      figure: formatNumber(379),
      done: true,
      planned: false,
      target: true,
    })
    expect(one!.name).toBe(
      columnName(FIRST, t('week.loadLineDone', { done: formatNumber(379) }), 400),
    )
    expect(two!.name).toBe(
      columnName(SECOND, t('week.loadLineDone', { done: formatNumber(66) }), 120),
    )
  })

  it('writes the same load and km for a finished week as My week does', async () => {
    const { w } = await mountBlock(block({ weeks: [WEEK_ONE] }))
    const name = columns(w)[0]!.name!
    const line = total(w)!
    wrapper!.unmount()

    wrapper = mount(WeekBody, {
      props: { week: weekFromPast(WEEK_ONE), suggestion: { moves: [] } as unknown as Suggestion },
      global: { plugins: [i18n, makeRouter()] },
    })
    const load = wrapper.find('[data-card-key="load"]')
    expect(name).toContain(load.find('p').text())
    expect(load.text()).toContain(t('week.target', { target: formatNumber(400) }))
    expect(name).toContain(formatNumber(400))
    // The km run, summed from the days as the head of the week writes them: 47, not the raw 48.
    expect(line).toContain(wrapper.find('.text-display').text())
  })

  it('gives this week and the next the figures of My week', async () => {
    withSuggestion(suggestion())
    const { w } = await mountBlock(block())
    const [, , now, next] = columns(w)
    expect(now).toMatchObject({
      figure: formatNumber(70),
      done: true,
      planned: true,
      target: true,
    })
    expect(now!.name).toBe(
      columnName(
        THIRD,
        t('week.loadLine', { done: formatNumber(70), projected: formatNumber(450) }),
        500,
      ),
    )
    expect(next).toMatchObject({
      figure: `≈ ${formatNumber(480)}`,
      done: false,
      planned: true,
      target: true,
    })
    expect(next!.name).toBe(
      columnName(FOURTH, t('week.loadLineAhead', { projected: formatNumber(480) }), 520),
    )
  })

  it('keeps a finished week over a suggestion cached before it ended', async () => {
    const s = suggestion()
    s.week.start = SECOND
    s.ahead!.next!.week.start = THIRD
    withSuggestion(s)
    const { w } = await mountBlock(block())
    const second = columns(w)[1]!
    expect(second).toMatchObject({ figure: formatNumber(66), planned: false, target: true })
    expect(second.name).toBe(
      columnName(SECOND, t('week.loadLineDone', { done: formatNumber(66) }), 120),
    )
    expect(total(w)).toBe(`${loadFor(445, 520)} · ${kmFor(56, 62)}`)
  })

  it('draws no bar for a week with nothing run yet', async () => {
    const s = suggestion()
    s.week.done_days = [done(THIRD, 0, 0)]
    withSuggestion(s)
    const { w } = await mountBlock(block())
    expect(columns(w)[2]).toMatchObject({ done: false, planned: true })
  })

  it('draws every column on one scale, the target at its own height', async () => {
    const big = week(FIRST, [10, 10, 10, 10, 10], null, 300)
    const small = week(SECOND, [10, 10], null, 200)
    const { w } = await mountBlock(block({ weeks: [big, small] }))
    const style = (n: number, part: string) => {
      const el = w.findAll('[data-test="block-column"]')[n]!.find(`[data-test="${part}"]`)
      return (el.element as HTMLElement).style
    }
    expect(style(0, 'done').height).toBe('80%')
    expect(style(0, 'target').bottom).toBe('60%')
    expect(style(1, 'done').height).toBe('32%')
    expect(style(1, 'target').bottom).toBe('40%')
  })

  it('sets the figure above the highest mark of its column, the bar or the target line', async () => {
    const big = week(FIRST, [10, 10, 10, 10, 10], null, 300)
    const small = week(SECOND, [10, 10], null, 200)
    const { w } = await mountBlock(block({ weeks: [big, small] }))
    const figure = (n: number) => {
      const el = w.findAll('[data-test="block-column"]')[n]!.find('[data-test="figure"]')
      return (el.element as HTMLElement).style.bottom
    }
    expect(figure(0)).toBe('80%')
    expect(figure(1)).toBe('40%')
  })

  it('sets the figure of this week and the next on top of what is planned, over the target', async () => {
    // 450 planned this week over a target of 300, 480 the next with none: 480 tops the scale.
    const s = suggestion()
    s.week.target = 300
    s.ahead!.next!.week.target = null
    withSuggestion(s)
    const { w } = await mountBlock(block())
    const figure = (n: number) => {
      const el = w.findAll('[data-test="block-column"]')[n]!.find('[data-test="figure"]')
      return (el.element as HTMLElement).style.bottom
    }
    expect(figure(2)).toBe('75%')
    expect(figure(3)).toBe('80%')
  })

  it('opens each week drawn on My week, at its Monday', async () => {
    withSuggestion(suggestion())
    const { w } = await mountBlock(block())
    expect(columns(w).map((c) => c.href)).toEqual([
      `/week?week=${FIRST}`,
      `/week?week=${SECOND}`,
      `/week?week=${THIRD}`,
      `/week?week=${FOURTH}`,
    ])
  })

  it('leaves the place of a week later than the next, with nothing in it', async () => {
    const s = suggestion()
    s.week.start = FIRST
    s.week.done_days = [done(FIRST, 70, 9)]
    s.ahead!.next!.week.start = SECOND
    s.ahead!.outline = [{ start: THIRD, block: 'threshold', block_week: 3, target: null, days: [] }]
    withSuggestion(s)
    const { w } = await mountBlock(block({ weeks: [] }))
    const [, , third, fourth] = columns(w)
    for (const later of [third, fourth]) {
      expect(later).toEqual({
        href: null,
        name: null,
        figure: '',
        label: later!.label,
        done: false,
        planned: false,
        target: false,
      })
    }
    expect(third!.label).toBe(formatDay(THIRD, locale()))
  })

  it('draws a far week by its target alone, to the ten as My week, and opens it', async () => {
    const s = farWeeks(226.4)
    withSuggestion(s)
    const { w, router } = await mountBlock(block({ weeks: [] }))
    const [, , third, fourth] = columns(w)
    expect(third).toEqual({
      href: `/week?week=${THIRD}`,
      name: t('block.columnAhead', { period: weekOf(THIRD), target: '≈\u00a0230' }),
      figure: '≈\u00a0230',
      label: formatDay(THIRD, locale()),
      done: false,
      planned: false,
      target: true,
    })
    expect(fourth!.href).toBeNull()
    wrapper!.unmount()

    wrapper = mount(WeekBody, {
      props: { week: weekAhead(s, THIRD)!, suggestion: s },
      global: { plugins: [i18n, router] },
    })
    expect(wrapper.find('.text-display').text()).toBe(third!.figure)
  })

  it('sets the target of a far week on the common scale, its line at the target', async () => {
    // 1040 tops 520, the target of the next week: the line sits at the top, the figure above it.
    withSuggestion(farWeeks(1040))
    const { w } = await mountBlock(block({ weeks: [] }))
    const style = (n: number, part: string) => {
      const el = w.findAll('[data-test="block-column"]')[n]!.find(`[data-test="${part}"]`)
      return (el.element as HTMLElement).style
    }
    expect(style(2, 'target').bottom).toBe('80%')
    expect(style(2, 'figure').bottom).toBe('80%')
    expect(style(1, 'target').bottom).toBe('40%')
  })

  it('leaves a far week with no target, or none known yet, empty', async () => {
    for (const target of [null, undefined]) {
      withSuggestion(farWeeks(target))
      const { w } = await mountBlock(block({ weeks: [] }))
      expect(columns(w)[2]).toMatchObject({ href: null, name: null, figure: '', target: false })
      wrapper!.unmount()
    }
  })

  it('leaves the target of a far week out of the sum and of the sessions', async () => {
    const shown = async (target: number | null) => {
      const s = farWeeks(target)
      s.week.start = SECOND
      s.week.done_days = [{ ...done(SECOND, 70, 9), hard: true, activity_id: 'monday' }]
      s.ahead!.next!.week.start = THIRD
      const days = s.ahead!.outline![0]!.days
      s.ahead!.outline = [{ start: FOURTH, block: 'threshold', block_week: 4, target, days }]
      withSuggestion(s)
      const { w } = await mountBlock(block({ weeks: [WEEK_ONE] }))
      const seen = { total: total(w), lines: lines(w), far: columns(w)[3]!.figure }
      wrapper!.unmount()
      return seen
    }
    const without = await shown(null)
    const aimed = await shown(226.4)
    expect(aimed.far).toBe('≈\u00a0230')
    expect(aimed.total).toBe(`${loadFor(379, 400)} · ${kmFor(47.4, 52)}`)
    expect(aimed.total).toBe(without.total)
    expect(aimed.lines).toEqual(without.lines)
    expect(aimed.lines.map((l) => l.href)).toContain('/activity/monday')
  })

  it('reads nothing from the suggestion for a block gone by', async () => {
    const s = suggestion()
    s.week.start = '2026-12-14'
    s.ahead!.next!.week.start = '2026-12-21'
    withSuggestion(s)
    const { w } = await mountBlock(block())
    const cols = columns(w)
    expect(cols.map((c) => c.href)).toEqual([
      `/week?week=${FIRST}`,
      `/week?week=${SECOND}`,
      null,
      null,
    ])
    expect(cols.some((c) => c.planned || c.figure.startsWith('≈'))).toBe(false)
  })

  it('draws what was run alone when the suggestion gives no target', async () => {
    withSuggestion(lean(THIRD))
    const { w } = await mountBlock(block())
    const [, , now, next] = columns(w)
    expect(now).toMatchObject({
      figure: formatNumber(70),
      done: true,
      planned: false,
      target: false,
    })
    expect(next!.href).toBeNull()
  })

  it('draws the finished weeks while the status cannot be read', async () => {
    const { w } = await mountBlock(block())
    expect(columns(w).map((c) => c.href)).toEqual([
      `/week?week=${FIRST}`,
      `/week?week=${SECOND}`,
      null,
      null,
    ])
    withSuggestion(null)
    wrapper!.unmount()
    const again = await mountBlock(block())
    expect(columns(again.w)).toHaveLength(4)
  })

  it('adds up the finished weeks: load beside target, km beside the km planned', async () => {
    const { w } = await mountBlock(block())
    expect(total(w)).toBe(`${loadFor(445, 520)} · ${kmFor(56, 62)}`)
  })

  it('leaves the week under way out of the sum', async () => {
    withSuggestion(suggestion())
    const { w } = await mountBlock(block())
    expect(total(w)).toBe(`${loadFor(445, 520)} · ${kmFor(56, 62)}`)
  })

  it('adds up the targets as each week writes them', async () => {
    const one = week(FIRST, [10], null, 400.4)
    const two = week(SECOND, [10], null, 120.4)
    const { w } = await mountBlock(block({ weeks: [one, two] }))
    expect(total(w)).toBe(`${loadFor(160, 520)} · ${km(20)}`)
  })

  it('gives the km run alone once a finished week has no review', async () => {
    const noReview = week(SECOND, [0, 8.2], null, 120)
    const { w } = await mountBlock(block({ weeks: [WEEK_ONE, noReview] }))
    expect(total(w)).toBe(`${loadFor(445, 520)} · ${km(56)}`)
  })

  it('gives the load run alone once a finished week has no target', async () => {
    const { w } = await mountBlock(block({ weeks: [WEEK_ONE, week(SECOND, [0, 8.2], null)] }))
    expect(total(w)).toBe(`${t('block.load', { done: formatNumber(445) })} · ${km(56)}`)
  })

  it('adds up nothing before a week of the block is finished', async () => {
    const s = suggestion()
    s.week.start = FIRST
    s.ahead!.next!.week.start = SECOND
    withSuggestion(s)
    const { w } = await mountBlock(block({ weeks: [] }))
    expect(columns(w)[0]!.done).toBe(true)
    expect(w.find('[data-test="block-total"]').exists()).toBe(false)
  })

  it('names each session by the one kept for its day, else by its repetitions alone', async () => {
    const { w } = await mountBlock(block())
    expect(w.text()).toContain(t('block.sessions'))
    const range = t('predictions.range', { low: formatSeconds(82), high: formatSeconds(87) })
    expect(lines(w)).toEqual([
      {
        href: '/activity/run-1',
        day: shortDay('2026-11-12'),
        title: t('today.titles.vo2max', { reps: 6, rep: formatMinutes(2) }),
        figures: '',
      },
      {
        href: '/activity/run-2',
        day: shortDay('2026-11-19'),
        title: t('block.repetitions', { reps: 6, rep: range }),
        figures: '',
      },
      {
        href: '/activity/run-3',
        day: shortDay('2026-11-26'),
        title: t('today.titles.hills', { reps: 8, rep: formatSeconds(45) }),
        figures: '',
      },
    ])
  })

  it('names a session neutrally in a block cached before sessions had a type', async () => {
    const cached: Partial<BlockSession> = { ...EVEN }
    delete cached.type
    const { w } = await mountBlock(block({ sessions: [cached as BlockSession] }))
    expect(lines(w).map((l) => l.title)).toEqual([
      t('block.repetitions', { reps: 6, rep: formatMinutes(2) }),
    ])
  })

  it('lists a day counted as a session with no repetitions read, linked to its run', async () => {
    const one = withHard(WEEK_ONE, {
      1: { minutes: 26, km: 5.1, activity_id: 'hard-1' },
      // A hard ride: no run, no session.
      2: { minutes: 60, km: 0 },
    })
    const { w } = await mountBlock(block({ weeks: [one, WEEK_TWO], sessions: [EVEN] }))
    const session = t('today.titles.quality')
    expect(lines(w)).toEqual([
      {
        href: '/activity/hard-1',
        day: shortDay('2026-11-10'),
        title: session,
        figures: `${formatMinutes(26)} · ${km(5.1, 1)}`,
      },
      expect.objectContaining({ href: '/activity/run-1', day: shortDay('2026-11-12') }),
    ])
    expect(w.findAll('[data-test="block-session"] svg')).toHaveLength(2)
  })

  it('gives no line to a hard day planned long or race, but keeps a session read', async () => {
    const one = withHard(WEEK_ONE, {
      3: { minutes: 50, km: 9, activity_id: 'run-1', kind: 'long' },
      5: { minutes: 95, km: 18, activity_id: 'long', kind: 'long' },
      6: { minutes: 45, km: 10, activity_id: 'race', kind: 'race' },
    })
    const { w } = await mountBlock(block({ weeks: [one], sessions: [EVEN] }))
    expect(lines(w).map((l) => l.href)).toEqual(['/activity/run-1'])
  })

  it('makes one line of a hard day whose only run read has no type', async () => {
    const one = withHard(WEEK_ONE, { 3: { minutes: 50, km: 9, activity_id: 'run-1' } })
    const { w } = await mountBlock(block({ weeks: [one], sessions: [{ ...EVEN, type: null }] }))
    expect(lines(w).map((l) => l.href)).toEqual(['/activity/run-1'])
  })

  it('names a session by its type before its missing distance', async () => {
    const { w } = await mountBlock(block({ sessions: [{ ...EVEN, work_metres: null }] }))
    expect(lines(w).map((l) => l.title)).toEqual([
      t('today.titles.vo2max', { reps: 6, rep: formatMinutes(2) }),
    ])
  })

  it('makes one line of a day counted whose session was read, one per run read', async () => {
    const one = withHard(WEEK_ONE, { 3: { minutes: 50, km: 9, activity_id: 'run-1' } })
    const evening = session({ activity_id: 'run-4', date: '2026-11-12', type: null })
    const { w } = await mountBlock(block({ weeks: [one], sessions: [EVEN, evening] }))
    expect(lines(w).map((l) => l.href)).toEqual(['/activity/run-1', '/activity/run-4'])
  })

  it('gives a finished week as many days with a line as its review counts sessions', async () => {
    const one = withHard(WEEK_ONE, {
      1: { minutes: 26, km: 5.1, activity_id: 'hard-1' },
      3: { minutes: 50, km: 9, activity_id: 'run-1' },
      5: { minutes: 45, km: 8, activity_id: 'hard-2' },
    })
    const counted = { ...one, review: { ...one.review!, sessions: { planned: 3, done: 3 } } }
    const { w } = await mountBlock(block({ weeks: [counted], sessions: [EVEN] }))
    const week = new Set(lines(w).map((l) => l.day))
    expect(week.size).toBe(counted.review.sessions.done)
  })

  it('lists the days of this week counted as a session, today included', async () => {
    const s = suggestion()
    s.week.done_days = [
      { ...done(THIRD, 70, 9), hard: true, activity_id: 'monday' },
      done(addDay(THIRD, 1), 0, 0),
    ]
    s.done_today = { load: 90, minutes: 52, km: 10, hard: true, activity_id: 'today' }
    withSuggestion(s)
    const { w } = await mountBlock(block({ sessions: [] }))
    expect(lines(w)).toEqual([
      {
        href: '/activity/monday',
        day: shortDay(THIRD),
        title: t('today.titles.quality'),
        figures: `${formatMinutes(54)} · ${km(9, 1)}`,
      },
      {
        href: '/activity/today',
        day: shortDay(addDay(THIRD, 2)),
        title: t('today.titles.quality'),
        figures: `${formatMinutes(52)} · ${km(10)}`,
      },
    ])
  })

  it('reads no day counted as a session from the suggestion for a block gone by', async () => {
    const s = suggestion()
    s.week.start = '2026-12-14'
    s.ahead!.next!.week.start = '2026-12-21'
    s.week.done_days = [{ ...done(THIRD, 70, 9), hard: true, activity_id: 'monday' }]
    withSuggestion(s)
    const { w } = await mountBlock(block())
    const hrefs = lines(w).map((l) => l.href)
    expect(hrefs).toEqual(['/activity/run-1', '/activity/run-2', '/activity/run-3'])
  })

  it('leaves out the chart with no week drawn, the card of sessions with none', async () => {
    const noWeeks = await mountBlock(block({ weeks: [] }))
    expect(noWeeks.w.find('[data-test="block-chart"]').exists()).toBe(false)
    expect(noWeeks.w.find('[data-test="block-sessions"]').exists()).toBe(true)
    expect(noWeeks.w.text()).not.toContain(t('block.empty'))
    wrapper!.unmount()

    const noSessions = await mountBlock(block({ sessions: [] }))
    expect(noSessions.w.find('[data-test="block-sessions"]').exists()).toBe(false)
    expect(noSessions.w.text()).not.toContain(t('block.sessions'))
    expect(noSessions.w.find('[data-test="block-chart"]').exists()).toBe(true)
    expect(noSessions.w.text()).not.toContain(t('block.empty'))
  })

  it('says that nothing was run when it has neither', async () => {
    const { w } = await mountBlock(block({ weeks: [], sessions: [] }))
    expect(w.findAll('table')).toHaveLength(0)
    expect(w.text()).toContain(t('block.empty'))
  })

  it('does not say that nothing was run while this week has a run', async () => {
    const s = suggestion()
    s.week.start = FIRST
    s.ahead!.next!.week.start = SECOND
    withSuggestion(s)
    const { w } = await mountBlock(block({ weeks: [], sessions: [] }))
    expect(w.text()).not.toContain(t('block.empty'))
  })
})

describe('a block that cannot be read', () => {
  it('goes back to My week when the server knows no such block', async () => {
    const { router } = await mountBlock(
      new HttpError(404, 'Not Found', null, 'urn:endurain:error:not-found'),
    )
    expect(router.currentRoute.value.name).toBe('training-status-week')
  })

  it('says it was not loaded while offline, and offers to try again', async () => {
    const { w } = await mountBlock(new HttpError(0, 'Server unreachable'))
    expect(w.text()).toContain(t('block.offline'))
    expect(w.text()).toContain(t('error.retry'))
  })

  it('says it is unavailable on any other failure', async () => {
    const { w } = await mountBlock(new HttpError(500, 'Server error'))
    expect(w.text()).toContain(t('block.error'))
    expect(w.text()).not.toContain(t('block.offline'))
  })
})
