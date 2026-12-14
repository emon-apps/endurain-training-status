import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'

import { flushPromises, mount } from '@vue/test-utils'
import { ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import type {
  PastWeek,
  StrengthSession,
  SuggestedDay,
  Suggestion,
  TrainingStatus,
} from '@/features/trainingStatus/types'

import i18n from '@/i18n'
import TrainingStatusWeekView from '@/features/trainingStatus/views/TrainingStatusWeekView.vue'
import { hasCalendarEntries } from '@/features/trainingStatus/utils/suggestion'
import { addDays } from '@/features/trainingStatus/utils/weeks'
import { queryKeys } from '@/services/queryKeys'

const seams = vi.hoisted(() => ({
  downloadBlob: vi.fn<(blob: Blob, filename: string) => void>(),
  downloadWeekCalendar: vi.fn<() => Promise<Blob>>(),
  toastError: vi.fn<(message: string) => void>(),
}))

let status: TrainingStatus | undefined
let past: PastWeek | undefined

function mutation() {
  return { mutate: vi.fn<() => void>(), isPending: ref(false), isError: ref(false) }
}

// Only the server seams and the browser's download are replaced.
vi.mock('@/lib/download', () => ({ downloadBlob: seams.downloadBlob }))
vi.mock('@/features/trainingStatus/services/trainingStatus', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/trainingStatus/services/trainingStatus')>()),
  downloadWeekCalendar: seams.downloadWeekCalendar,
}))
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
  useToasts: () => ({ success: vi.fn<() => void>(), error: seams.toastError }),
}))

const CURRENT = '2026-11-30'
const TODAY = '2026-12-01'
const LAST = '2026-11-23'
const NEXT = '2026-12-07'
const OUTLINED = '2026-12-14'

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

function strength(day: string, fields: Partial<StrengthSession> = {}): StrengthSession {
  return {
    slot: 'a',
    day,
    is_done: false,
    is_heavy: false,
    is_light: false,
    minutes: 40,
    stage: 'lead_in',
    reasons: [],
    blocks: [],
    move_days: [],
    ...fields,
  }
}

/** Monday to Sunday of a week: rest, easy days, the long run on Sunday. */
function plannedWeek(monday: string): SuggestedDay[] {
  const day = (i: number) => addDays(monday, i)
  return [
    planned(day(0), { kind: 'rest', minutes: 0, load: 0, km: null }),
    ...[1, 2, 3, 4, 5].map((i) => planned(day(i))),
    planned(day(6), { kind: 'long', minutes: 100, load: 150, km: 18, distance_km: 18 }),
  ]
}

/**
 * Tuesday 1 December, today's run done; then the days `rest` says, all rest by default, and an easy run on
 * Wednesday unless `rest` overrides it. Every run of the weeks around is still ahead of them.
 */
function suggestion(
  wednesday: Partial<SuggestedDay> | null = {},
  sessions: StrengthSession[] = [],
): Suggestion {
  const rest = { kind: 'rest' as const, minutes: 0, load: 0, km: null }
  const days = [
    planned(TODAY, { is_done: true }),
    planned('2026-12-02', wednesday ?? rest),
    ...[3, 4, 5, 6].map((d) => planned(`2026-12-0${d}`, rest)),
  ]
  return {
    day: TODAY,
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
      mode: 'normal',
    },
    days,
    done_today: { load: 40, minutes: 30, km: 5, hard: false },
    paces: { threshold: 250, vo2max_slow: 214, vo2max_fast: 205, easy: 331 },
    moves: [],
    strength: { sessions },
    goal: null,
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
  } as Suggestion
}

function pastWeek(): PastWeek {
  return {
    start_date: LAST,
    previous_start_date: '2026-11-16',
    days: plannedWeek(LAST).map((p) => ({
      date: p.day,
      done: { day: p.day, load: p.load, minutes: p.minutes, km: p.km ?? 0, hard: false },
      planned: p,
    })),
    week: { target: 600, block: 'threshold', block_week: 2, mode: 'normal' },
    review: null,
  }
}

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
    { path: '/activity/:id', name: 'training-status-activity', component: { render: () => null } },
    { path: '/block/:start', name: 'training-status-block', component: { render: () => null } },
  ],
})

let wrapper: ReturnType<typeof mount> | undefined
let queryClient: QueryClient

beforeEach(() => {
  setActivePinia(createPinia())
  queryClient = new QueryClient()
  seams.downloadBlob.mockReset()
  seams.downloadWeekCalendar.mockReset()
  seams.toastError.mockReset()
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
  past = undefined
})

async function mountWeek(s: Suggestion, week?: string) {
  status = { activities_pending: 0, load: {}, suggestion: s } as unknown as TrainingStatus
  await router.push({ name: 'training-status-week', query: week ? { week } : {} })
  wrapper = mount(TrainingStatusWeekView, {
    global: {
      plugins: [i18n, router, [VueQueryPlugin, { queryClient }]],
      stubs: {
        RaceGoalCard: true,
        SessionDaysCard: true,
        StrengthSettingsCard: true,
        IntentCard: true,
      },
    },
  })
  await flushPromises()
  // The week is on show: an absent button then means it was left out, not that nothing rendered.
  expect(wrapper.findAll('section > ol > li')).toHaveLength(7)
  return wrapper
}

const ADD = i18n.global.t('trainingStatus.week.calendar.add')
const SAVED = i18n.global.t('trainingStatus.week.calendar.saved')

function calendarButton(w: ReturnType<typeof mount>) {
  return w.findAll('button').find((b) => b.text() === ADD)
}

describe('the week as a calendar file, offered on this week alone', () => {
  it('offers the file on this week while a run is left', async () => {
    const w = await mountWeek(suggestion())
    expect(calendarButton(w)).toBeDefined()
    expect(w.text()).not.toContain(SAVED)
  })

  it.each([
    ['last week', LAST],
    ['the next week', NEXT],
    ['a week sketched ahead', OUTLINED],
  ])('does not offer it on %s, though runs are left this week', async (_, week) => {
    past = pastWeek()
    const w = await mountWeek(suggestion(), week)
    expect(calendarButton(w)).toBeUndefined()
  })

  it('does not offer it when the run left is optional', async () => {
    const w = await mountWeek(suggestion({ optional: true }))
    expect(calendarButton(w)).toBeUndefined()
  })

  it('does not offer it once every run is done', async () => {
    const w = await mountWeek(suggestion(null))
    expect(calendarButton(w)).toBeUndefined()
  })

  it('does not offer it during a break', async () => {
    const s = suggestion()
    s.days = s.days.map((d) => ({ ...d, is_done: false, kind: 'pause' }))
    const w = await mountWeek(s)
    expect(calendarButton(w)).toBeUndefined()
  })

  it('offers it for a strength session left alone, not for one done', async () => {
    const left = await mountWeek(suggestion(null, [strength('2026-12-03')]))
    expect(calendarButton(left)).toBeDefined()
    left.unmount()
    wrapper = undefined

    const done = await mountWeek(suggestion(null, [strength('2026-12-03', { is_done: true })]))
    expect(calendarButton(done)).toBeUndefined()
  })

  it('saves the file the server sends under a fixed name, then says it will not follow the plan', async () => {
    const file = new Blob(['BEGIN:VCALENDAR'], { type: 'text/calendar' })
    seams.downloadWeekCalendar.mockResolvedValue(file)
    const w = await mountWeek(suggestion())

    await calendarButton(w)!.trigger('click')
    await flushPromises()

    expect(seams.downloadWeekCalendar).toHaveBeenCalledOnce()
    expect(seams.downloadBlob).toHaveBeenCalledOnce()
    expect(seams.downloadBlob.mock.calls[0]![0]).toBe(file)
    expect(seams.downloadBlob.mock.calls[0]![1]).toBe('week.ics')
    expect(w.text()).toContain(SAVED)
    expect(seams.toastError).not.toHaveBeenCalled()
  })

  it('says something went wrong when the file cannot be read, and saves nothing', async () => {
    seams.downloadWeekCalendar.mockRejectedValue(new Error('offline'))
    const w = await mountWeek(suggestion())

    await calendarButton(w)!.trigger('click')
    await flushPromises()

    expect(seams.toastError).toHaveBeenCalledWith(i18n.global.t('app.error.toast'))
    expect(seams.downloadBlob).not.toHaveBeenCalled()
    expect(w.text()).not.toContain(SAVED)
  })

  it('takes the line back when a later download fails', async () => {
    seams.downloadWeekCalendar.mockResolvedValueOnce(new Blob(['BEGIN:VCALENDAR']))
    seams.downloadWeekCalendar.mockRejectedValueOnce(new Error('offline'))
    const w = await mountWeek(suggestion())

    await calendarButton(w)!.trigger('click')
    await flushPromises()
    expect(w.text()).toContain(SAVED)

    await calendarButton(w)!.trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain(SAVED)
    expect(seams.toastError).toHaveBeenCalledWith(i18n.global.t('app.error.toast'))
  })

  it('cannot be pressed again while the file is on its way', async () => {
    let send: (file: Blob) => void = () => {}
    seams.downloadWeekCalendar.mockReturnValue(new Promise<Blob>((resolve) => (send = resolve)))
    const w = await mountWeek(suggestion())

    await calendarButton(w)!.trigger('click')
    await flushPromises()
    expect(calendarButton(w)!.attributes('disabled')).toBeDefined()

    send(new Blob(['BEGIN:VCALENDAR']))
    await flushPromises()
    expect(calendarButton(w)!.attributes('disabled')).toBeUndefined()
  })

  it('reads the status again when the file cannot be read: what the page shows is out of date', async () => {
    seams.downloadWeekCalendar.mockRejectedValue(new Error('not found'))
    const w = await mountWeek(suggestion())
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')

    await calendarButton(w)!.trigger('click')
    await flushPromises()

    expect(invalidate).toHaveBeenCalledWith({ queryKey: queryKeys.trainingStatus.status() })
  })
})

describe('whether the week holds an event, as the server decides it', () => {
  it('counts a run left that is neither done nor optional', () => {
    expect(hasCalendarEntries(suggestion())).toBe(true)
    expect(hasCalendarEntries(suggestion({ optional: true }))).toBe(false)
    expect(hasCalendarEntries(suggestion({ is_done: true }))).toBe(false)
    expect(hasCalendarEntries(suggestion({ kind: 'race' }))).toBe(false)
    expect(hasCalendarEntries(suggestion({ kind: 'quality' }))).toBe(true)
    expect(hasCalendarEntries(suggestion({ kind: 'long' }))).toBe(true)
  })

  it('counts a strength session not done, from today on', () => {
    expect(hasCalendarEntries(suggestion(null, [strength(TODAY)]))).toBe(true)
    expect(hasCalendarEntries(suggestion(null, [strength(TODAY, { is_done: true })]))).toBe(false)
    expect(hasCalendarEntries(suggestion(null, [strength(CURRENT)]))).toBe(false)
  })
})
