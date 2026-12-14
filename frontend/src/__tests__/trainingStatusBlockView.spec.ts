import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { type DOMWrapper, flushPromises, mount } from '@vue/test-utils'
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
} from '@/features/trainingStatus/types'

import i18n from '@/i18n'
import { HttpError, apiFetch } from '@/services/http'
import WeekBody from '@/features/trainingStatus/components/WeekBody.vue'
import TrainingStatusBlockView from '@/features/trainingStatus/views/TrainingStatusBlockView.vue'
import {
  formatDay,
  formatNumber,
  formatSeconds,
  withUnit,
} from '@/features/trainingStatus/utils/format'
import { weekFromPast } from '@/features/trainingStatus/utils/suggestion'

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

function mutation() {
  return { mutate: vi.fn<() => void>(), isPending: ref(false), isError: ref(false) }
}

// `WeekBody`, mounted to compare its review with the block's rows, lifts sessions through these.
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

const t = (key: string, values: Record<string, unknown> = {}) =>
  i18n.global.t(`trainingStatus.${key}`, values)

const START = '2026-11-09'
const END = '2026-12-06'
const FIRST = '2026-11-09'
const SECOND = '2026-11-16'

function addDay(day: string, n: number): string {
  const d = new Date(`${day}T12:00:00Z`)
  d.setUTCDate(d.getUTCDate() + n)
  return d.toISOString().slice(0, 10)
}

/** A finished week whose runs, Monday first, are the given km, as the server rounds each day. */
function week(start: string, kms: number[], review: PastWeekReview | null): PastWeek {
  return {
    start_date: start,
    previous_start_date: null,
    days: kms.map((km, i) => ({
      date: addDay(start, i),
      done: { day: addDay(start, i), load: km * 8, minutes: km * 6, km, hard: false },
      planned: null,
    })),
    week: null,
    review,
  } as PastWeek
}

// Six runs of 7.94 km: 47.64 raw, but 7.9 a day as the days show them, 47.4 in all.
const WEEK_ONE = week(FIRST, [7.9, 7.9, 7.9, 0, 7.9, 7.9, 7.9], {
  km: { planned: 52, done: 47.64 },
  sessions: { planned: 3, done: 2 },
  longest_km: { planned: 20, done: 22 },
})
const WEEK_TWO = week(SECOND, [0, 8.2], {
  km: { planned: 9.5, done: 8.24 },
  sessions: { planned: 1, done: 0 },
  longest_km: null,
})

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
    ...fields,
  }
}

const EVEN = session({ activity_id: 'run-1', date: '2026-11-12', longest_seconds: 120.4 })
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

function texts(rows: DOMWrapper<Element>[]): string[][] {
  return rows.map((tr) => tr.findAll('th, td').map((c) => c.text()))
}

/** A table's cells, row by row, its head first. */
function cells(w: Mounted, name: 'weeks' | 'sessions'): string[][] {
  return texts(w.findAll(`[data-test="block-${name}"] tr`))
}

function heading(w: Mounted): string {
  return w.find('h2').text()
}

const locale = () => i18n.global.locale.value
function period(start: string, end: string): string {
  return t('week.range', { start: formatDay(start, locale()), end: formatDay(end, locale()) })
}
const km = (value: number, digits = 0) => withUnit(formatNumber(value, digits), 'km')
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

  it('names the block and its four weeks', async () => {
    const { w } = await mountBlock(block())
    expect(heading(w)).toBe(t('block.title', { block: t('today.week.blocks.threshold') }))
    expect(w.text()).toContain(period(START, END))
  })

  it('has the period alone for a title when no block is named', async () => {
    const { w } = await mountBlock(block({ block: null }))
    expect(heading(w)).toBe(period(START, END))
    expect(w.text().split(period(START, END))).toHaveLength(2)
  })

  it('gives each finished week the figures of its review, run beside planned', async () => {
    const { w } = await mountBlock(block())
    expect(w.text()).toContain(t('week.pager'))
    expect(w.text()).toContain(`${t('week.review.run')} / ${t('week.review.planned')}`)
    expect(cells(w, 'weeks')).toEqual([
      ['', t('week.review.sessions'), t('week.review.km'), t('week.review.longest')],
      [
        period(FIRST, addDay(FIRST, 6)),
        `${formatNumber(2)} / ${formatNumber(3)}`,
        // The km run summed from the days, as the week's own review gives them: 47, not the raw 48.
        `${formatNumber(47)} / ${formatNumber(52)}`,
        `${km(22)} / ${km(20)}`,
      ],
      [
        period(SECOND, addDay(SECOND, 6)),
        `${formatNumber(0)} / ${formatNumber(1)}`,
        `${formatNumber(8.2, 1)} / ${formatNumber(9.5, 1)}`,
        '–',
      ],
    ])
  })

  it('writes the same figures as the review of the week itself', async () => {
    const { w } = await mountBlock(block())
    const blockRow = cells(w, 'weeks')[1]!
    wrapper!.unmount()

    wrapper = mount(WeekBody, {
      props: { week: weekFromPast(WEEK_ONE), suggestion: { moves: [] } as unknown as Suggestion },
      global: { plugins: [i18n, makeRouter()] },
    })
    const rows = texts(wrapper.findAll('table tbody tr'))
    const review = Object.fromEntries(rows.map((r) => [r[0], `${r[1]} / ${r[2]}`]))
    expect(blockRow.slice(1)).toEqual([
      review[t('week.review.sessions')],
      review[t('week.review.km')],
      review[t('week.review.longest')],
    ])
  })

  it('puts a dash in each cell of a week with no review', async () => {
    const { w } = await mountBlock(block({ weeks: [week(FIRST, [10], null)] }))
    expect(cells(w, 'weeks')[1]).toEqual([period(FIRST, addDay(FIRST, 6)), '–', '–', '–'])
  })

  it('opens each week on My week, at its Monday', async () => {
    const { w } = await mountBlock(block())
    const links = w.findAll('[data-test="block-weeks"] a').map((a) => a.attributes('href'))
    expect(links).toEqual([`/week?week=${FIRST}`, `/week?week=${SECOND}`])
  })

  it('lists each session run: its day, its repetitions, its pace and its pulse', async () => {
    const { w } = await mountBlock(block())
    expect(w.text()).toContain(t('block.sessions'))
    expect(cells(w, 'sessions')).toEqual([
      ['', t('activity.held.rep'), t('activity.col.pace'), t('activity.col.hr')],
      [shortDay('2026-11-12'), `6 × ${formatSeconds(120)}`, '4:00', '171'],
      [
        shortDay('2026-11-19'),
        `6 × ${t('predictions.range', { low: formatSeconds(82), high: formatSeconds(87) })}`,
        '4:20',
        '',
      ],
      [shortDay('2026-11-26'), `8 × ${formatSeconds(45)}`, '', '180'],
    ])
  })

  it('writes unequal repetitions shortest first, then longest', async () => {
    const { w } = await mountBlock(block({ sessions: [UNEVEN] }))
    const range = t('predictions.range', { low: formatSeconds(82), high: formatSeconds(87) })
    expect(cells(w, 'sessions')[1]![1]).toBe(`6 × ${range}`)
  })

  it('opens each session on its analysis', async () => {
    const { w } = await mountBlock(block())
    const links = w.findAll('[data-test="block-sessions"] a').map((a) => a.attributes('href'))
    expect(links).toEqual(['/activity/run-1', '/activity/run-2', '/activity/run-3'])
  })

  it('drops the pace column with no pace, the pulse column with no pulse', async () => {
    const hills = await mountBlock(block({ sessions: [HILLS] }))
    expect(cells(hills.w, 'sessions')).toEqual([
      ['', t('activity.held.rep'), t('activity.col.hr')],
      [shortDay('2026-11-26'), `8 × ${formatSeconds(45)}`, '180'],
    ])
    wrapper!.unmount()

    const noPulse = await mountBlock(block({ sessions: [UNEVEN] }))
    expect(cells(noPulse.w, 'sessions')[0]).toEqual([
      '',
      t('activity.held.rep'),
      t('activity.col.pace'),
    ])
  })

  it('leaves out the card of weeks with no week, the card of sessions with none', async () => {
    const noWeeks = await mountBlock(block({ weeks: [] }))
    expect(noWeeks.w.find('[data-test="block-weeks"]').exists()).toBe(false)
    expect(noWeeks.w.text()).not.toContain(t('week.pager'))
    expect(noWeeks.w.find('[data-test="block-sessions"]').exists()).toBe(true)
    expect(noWeeks.w.text()).not.toContain(t('block.empty'))
    wrapper!.unmount()

    const noSessions = await mountBlock(block({ sessions: [] }))
    expect(noSessions.w.find('[data-test="block-sessions"]').exists()).toBe(false)
    expect(noSessions.w.text()).not.toContain(t('block.sessions'))
    expect(noSessions.w.find('[data-test="block-weeks"]').exists()).toBe(true)
    expect(noSessions.w.text()).not.toContain(t('block.empty'))
  })

  it('says that nothing was run when it has neither', async () => {
    const { w } = await mountBlock(block({ weeks: [], sessions: [] }))
    expect(w.findAll('table')).toHaveLength(0)
    expect(w.text()).toContain(t('block.empty'))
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
