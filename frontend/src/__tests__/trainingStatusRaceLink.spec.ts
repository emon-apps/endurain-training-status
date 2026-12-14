import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import type {
  PastWeek,
  SuggestedDay,
  Suggestion,
  SuggestionGoal,
} from '@/features/trainingStatus/types'

import i18n from '@/i18n'
import WeekBody from '@/features/trainingStatus/components/WeekBody.vue'
import {
  type WeekModel,
  weekAhead,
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

const MONDAY = '2026-12-14'
const NEXT = '2026-12-21'

function planned(day: string): SuggestedDay {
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
  } as SuggestedDay
}

const GOAL: SuggestionGoal = {
  kind: '10k',
  day: '2027-01-03',
  days_left: 20,
  phase: 'specific',
  expected_seconds: 2400,
  low_seconds: 2340,
  high_seconds: 2460,
  target_seconds: null,
  specific_weeks: 6,
  specific_weeks_left: 1,
  taper_start_date: '2026-12-26',
  weeks: [
    { start_date: MONDAY, phase: 'specific', is_light: false },
    { start_date: NEXT, phase: 'taper', is_light: false },
    { start_date: '2026-12-28', phase: 'race', is_light: false },
  ],
} as SuggestionGoal

function suggestion(goal: SuggestionGoal): Suggestion {
  return {
    day: MONDAY,
    signals: [],
    held: [],
    week: { start: MONDAY, done_days: [], block: 'threshold', block_week: 2 },
    days: [planned(MONDAY), planned('2026-12-16')],
    done_today: null,
    paces: { threshold: 250, vo2max_slow: 214, vo2max_fast: 205, easy: 330 },
    moves: [],
    strength: { sessions: [] },
    goal,
    ahead: {
      next: { week: { start: NEXT, block: 'threshold', block_week: 3 }, days: [planned(NEXT)] },
      outline: [],
    },
  } as unknown as Suggestion
}

const PAST: PastWeek = {
  start_date: '2026-12-07',
  days: [{ date: '2026-12-07', done: null }],
  week: null,
} as unknown as PastWeek

const router = createRouter({
  history: createMemoryHistory(),
  routes: ['race', 'week', 'session', 'settings', 'block/:start'].map((path) => ({
    path: `/${path}`,
    name: `training-status-${path.split('/')[0]}`,
    component: { render: () => null },
  })),
})

let wrapper: ReturnType<typeof mount> | undefined

beforeEach(() => {
  setActivePinia(createPinia())
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
})

function body(s: Suggestion, week: WeekModel = weekFromSuggestion(s)) {
  wrapper = mount(WeekBody, {
    props: { week, suggestion: s },
    global: { plugins: [i18n, router, [VueQueryPlugin, { queryClient: new QueryClient() }]] },
  })
  return wrapper
}

const raceLinks = (w: ReturnType<typeof body>) =>
  w.findAll('a').filter((a) => a.attributes('href') === '/race')

describe('the race line of My week', () => {
  it('opens the weeks to the race, flag and words in one link, the predicted time outside it', () => {
    const w = body(suggestion(GOAL))
    const links = raceLinks(w)
    expect(links).toHaveLength(1)
    const link = links[0]!
    expect(link.find('svg.text-goal').exists()).toBe(true)
    expect(link.text()).toContain('10 km')
    expect(link.attributes('aria-label')).toContain(link.text().trim())
    expect(link.text()).not.toContain('Predicted')
  })

  it('still opens the weeks in the easy days after the race, and no longer once the cycle is back', () => {
    const run = { ...GOAL, day: '2026-12-13', days_left: -1, phase: 'recovery' } as SuggestionGoal
    expect(raceLinks(body(suggestion(run)))).toHaveLength(1)

    wrapper?.unmount()
    const back = body(suggestion({ ...run, days_left: -15, phase: 'after' }))
    expect(raceLinks(back)).toHaveLength(0)
    expect(back.find('svg.text-goal').exists()).toBe(false)
  })

  it('stays words once there is no week to the race', () => {
    const w = body(suggestion({ ...GOAL, weeks: [] }))
    expect(raceLinks(w)).toHaveLength(0)
    expect(w.text()).toContain('10 km')
    expect(w.find('svg.text-goal').exists()).toBe(true)

    wrapper?.unmount()
    const before = { ...GOAL }
    delete before.weeks
    expect(raceLinks(body(suggestion(before)))).toHaveLength(0)
  })

  it('is on this week alone: neither the next week nor a past one opens the race', () => {
    const s = suggestion(GOAL)
    const next = weekAhead(s, NEXT)!
    expect(next.kind).toBe('next')
    expect(raceLinks(body(s, next))).toHaveLength(0)

    wrapper?.unmount()
    expect(raceLinks(body(s, weekFromPast(PAST)))).toHaveLength(0)
  })
})
