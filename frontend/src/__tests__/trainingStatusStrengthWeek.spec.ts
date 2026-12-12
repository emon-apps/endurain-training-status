import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'

import { nextTick, ref } from 'vue'
import { mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'

import type {
  Move,
  StrengthSession,
  SuggestedDay,
  SuggestedSession,
  Suggestion,
  SuggestionGoal,
  TrainingStatus,
} from '@/features/trainingStatus/types'

import i18n, { loadLocaleMessages } from '@/i18n'
import DayTag from '@/features/trainingStatus/components/DayTag.vue'
import MoveMenu from '@/features/trainingStatus/components/MoveMenu.vue'
import StrengthRow from '@/features/trainingStatus/components/StrengthRow.vue'
import TodayCard from '@/features/trainingStatus/components/TodayCard.vue'
import WeekChart from '@/features/trainingStatus/components/WeekChart.vue'
import TrainingStatusWeekView from '@/features/trainingStatus/views/TrainingStatusWeekView.vue'
import {
  moveTargets,
  weekFromSuggestion,
  weekTotals,
} from '@/features/trainingStatus/utils/suggestion'

let status: TrainingStatus | undefined

function mutation() {
  return { mutate: vi.fn<() => void>(), isPending: ref(false), isError: ref(false) }
}

// Only the server seams are replaced: the screens read the status as fetched and mutate nothing.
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

const TUESDAY = '2026-12-01'
const FRIDAY = '2026-12-04'
const SUNDAY = '2026-12-06'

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

function strength(slot: 'a' | 'b', day: string, fields: Partial<StrengthSession> = {}) {
  const session: StrengthSession = {
    slot,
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
  return session
}

/** Tuesday 1 December: Monday run, a VO2max session today, easy days, the long run on Sunday. */
function week(sessions: StrengthSession[], fields: Partial<Suggestion> = {}): Suggestion {
  return {
    day: TUESDAY,
    signals: [],
    held: [],
    week: {
      start: '2026-11-30',
      done_days: [{ day: '2026-11-30', load: 50, minutes: 40, km: 8, hard: false }],
      target: 600,
      projected: 700,
      projected_km: 60,
      mode: 'normal',
    },
    days: [
      planned(TUESDAY, { kind: 'quality', session: VO2MAX, load: 120, km: 10, minutes: 45 }),
      planned('2026-12-02'),
      planned('2026-12-03'),
      planned(FRIDAY),
      planned('2026-12-05'),
      planned(SUNDAY, { kind: 'long', load: 150, km: 18, distance_km: 18, minutes: 100 }),
    ],
    done_today: null,
    paces: { threshold: 250, vo2max_slow: 214, vo2max_fast: 205, easy: 331 },
    moves: [],
    strength: { sessions },
    ...fields,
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

// The screens lay out their cards in the order a Pinia store keeps.
beforeEach(() => {
  setActivePinia(createPinia())
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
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

function dayRows(w: ReturnType<typeof mount>) {
  return w.findAll('section > ol > li')
}

describe('the strength sessions in the week list', () => {
  it('puts each session under the row of its day, the week keeping its seven days', () => {
    const w = mountWeek(week([strength('a', TUESDAY), strength('b', FRIDAY)]))

    const rows = dayRows(w)
    expect(rows).toHaveLength(7)
    expect(w.findComponent(WeekChart).props('days')).toHaveLength(7)
    expect(w.findAllComponents(StrengthRow)).toHaveLength(2)
    const tuesday = rows[1]!.findAllComponents(StrengthRow)
    const friday = rows[4]!.findAllComponents(StrengthRow)
    expect(tuesday).toHaveLength(1)
    expect(friday).toHaveLength(1)
    expect(tuesday[0]!.props('session')).toMatchObject({ slot: 'a' })
    expect(friday[0]!.props('session')).toMatchObject({ slot: 'b' })
    expect(tuesday[0]!.text()).toContain('Strength A')
    expect(tuesday[0]!.text()).toContain('40 min')
    expect(friday[0]!.text()).toContain('Strength B')
  })

  it('leaves the km and load of the week as they are without strength', () => {
    const plain = week([])
    const withStrength = week([strength('a', TUESDAY), strength('b', FRIDAY)])

    expect(weekTotals(weekFromSuggestion(withStrength))).toEqual(
      weekTotals(weekFromSuggestion(plain)),
    )
  })

  it('draws no strength row when the week has no session', () => {
    const w = mountWeek(week([]))

    expect(dayRows(w)).toHaveLength(7)
    expect(w.findAllComponents(StrengthRow)).toHaveLength(0)
  })

  it('shows a done session as done, on the past day it was done, with no move menu', () => {
    const w = mountWeek(week([strength('a', '2026-11-30', { is_done: true })]))

    const [monday] = dayRows(w)[0]!.findAllComponents(StrengthRow)
    expect(monday!.text()).toContain('Done')
    expect(monday!.findComponent(DayTag).props('done')).toBe(true)
    expect(monday!.findComponent(MoveMenu).exists()).toBe(false)
  })

  it('shows a moved session as moved and a lighter one as lighter, each with its move menu', () => {
    const move: Move = {
      id: '0b7a0c1e-0000-4000-8000-0000000000f3',
      role: 'strength_b',
      day: FRIDAY,
    }
    const w = mountWeek(
      week([strength('a', TUESDAY, { is_light: true }), strength('b', FRIDAY)], {
        moves: [move],
      }),
    )

    const [tuesday] = dayRows(w)[1]!.findAllComponents(StrengthRow)
    const [friday] = dayRows(w)[4]!.findAllComponents(StrengthRow)
    expect(tuesday!.text()).toContain('Lighter')
    expect(friday!.text()).toContain('Moved')
    expect(friday!.findComponent(DayTag).props('done')).toBe(false)
    expect(friday!.findComponent(MoveMenu).props()).toMatchObject({
      role: 'strength_b',
      day: FRIDAY,
    })
    expect(tuesday!.findComponent(MoveMenu).props()).toMatchObject({
      role: 'strength_a',
      day: TUESDAY,
    })
  })
})

describe('the strength sessions in the week list, in French', () => {
  async function inFrench(check: () => void) {
    await loadLocaleMessages('fr')
    i18n.global.locale.value = 'fr'
    try {
      await nextTick()
      check()
    } finally {
      i18n.global.locale.value = 'en'
    }
  }

  const MOVED: Move = {
    id: '0b7a0c1e-0000-4000-8000-0000000000f5',
    role: 'strength_b',
    day: FRIDAY,
  }

  it('agrees each state with « Renfo », the run keeping its own word', async () => {
    const moves: Move[] = [
      MOVED,
      { id: '0b7a0c1e-0000-4000-8000-0000000000f6', role: 'long', day: SUNDAY },
    ]
    const w = mountWeek(
      week([strength('a', TUESDAY, { is_light: true }), strength('b', FRIDAY)], { moves }),
    )

    await inFrench(() => {
      expect(dayRows(w)[1]!.findComponent(StrengthRow).findComponent(DayTag).text()).toBe('Allégé')
      expect(dayRows(w)[4]!.findComponent(StrengthRow).findComponent(DayTag).text()).toBe('Déplacé')
      expect(dayRows(w)[6]!.text()).toContain('Déplacée')
    })
  })

  it('says a session done after it was moved is done', async () => {
    const w = mountWeek(week([strength('b', FRIDAY, { is_done: true })], { moves: [MOVED] }))

    await inFrench(() => {
      const tag = dayRows(w)[4]!.findComponent(StrengthRow).findComponent(DayTag)
      expect(tag.text()).toBe('Fait')
      expect(tag.props('done')).toBe(true)
    })
  })
})

describe('the way to a strength session', () => {
  it('opens the session from its row of the week', () => {
    const w = mountWeek(week([strength('b', FRIDAY)]))

    const link = dayRows(w)[4]!.findComponent(StrengthRow).find('a')
    expect(link.attributes('href')).toBe('/strength/b')
    expect(link.text()).toContain('Strength B')
  })

  it("opens tonight's session from the today card, below the run and its button", () => {
    wrapper = mount(TodayCard, {
      props: { suggestion: week([strength('a', TUESDAY)]) },
      global: { plugins: [i18n, router] },
    })

    const line = wrapper.find('a[href="/strength/a"]')
    const run = wrapper.find('a[href="/session"]')
    expect(line.text()).toBe('Tonight: Strength A, 40 min')
    expect(run.exists()).toBe(true)
    expect(run.element.compareDocumentPosition(line.element)).toBe(Node.DOCUMENT_POSITION_FOLLOWING)
    expect(line.element.compareDocumentPosition(wrapper.find('a[href="/week"]').element)).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    )
  })
})

describe('the way to the race from the today card', () => {
  const RACE: SuggestionGoal = {
    kind: 'half',
    day: '2027-01-15',
    days_left: 45,
    phase: 'specific',
    expected_seconds: 5520,
    low_seconds: 5340,
    high_seconds: 5760,
    target_seconds: null,
    specific_weeks: 8,
    specific_weeks_left: 4,
  }

  it('sets a race on the settings, the week opening on its own', () => {
    wrapper = mount(TodayCard, {
      props: { suggestion: week([], { goal: null }) },
      global: { plugins: [i18n, router] },
    })

    const set = wrapper.findAll('a').find((a) => a.text() === 'Set a race')
    expect(set?.attributes('href')).toBe('/settings#race')
    expect(wrapper.find('a[href="/week"]').exists()).toBe(true)
  })

  it('opens the race set on the settings', () => {
    wrapper = mount(TodayCard, {
      props: { suggestion: week([], { goal: RACE }) },
      global: { plugins: [i18n, router] },
    })

    const line = wrapper.findAll('a').find((a) => a.text().startsWith('Half'))
    expect(line?.attributes('href')).toBe('/settings#race')
    expect(wrapper.find('a[href="/week"]').exists()).toBe(true)
  })
})

describe('where a session can be moved', () => {
  // Today's run is done: a run cannot go there any more, strength done in the evening can.
  const ranToday = week(
    [strength('b', FRIDAY, { move_days: [TUESDAY, '2026-12-03', FRIDAY, SUNDAY] })],
    { done_today: { load: 120, minutes: 45, km: 10, hard: true } },
  )
  ranToday.days[0] = { ...ranToday.days[0]!, is_done: true }

  it('offers a strength session the days the server keeps for it but its own, a day already run included', () => {
    expect(moveTargets(ranToday, 'strength_b', FRIDAY)).toEqual([TUESDAY, '2026-12-03', SUNDAY])
  })

  it('offers no day to a strength session read from before the server kept its days', () => {
    const { move_days: _, ...kept } = strength('b', FRIDAY)
    const before = week([kept as StrengthSession])

    expect(moveTargets(before, 'strength_b', FRIDAY)).toEqual([])
  })

  it('still keeps a run off a day already run', () => {
    expect(moveTargets(ranToday, 'long', SUNDAY)).toEqual([
      '2026-12-02',
      '2026-12-03',
      FRIDAY,
      '2026-12-05',
    ])
  })
})

describe('the strength line of the today card', () => {
  function mountToday(suggestion: Suggestion) {
    wrapper = mount(TodayCard, { props: { suggestion }, global: { plugins: [i18n, router] } })
    return wrapper
  }

  it('tells the session of tonight with its length', () => {
    const w = mountToday(week([strength('a', TUESDAY), strength('b', FRIDAY)]))

    expect(w.text()).toContain('Tonight: Strength A, 40 min')
    expect(w.text()).not.toContain('Strength B')
  })

  it('says it is done once it is', () => {
    const w = mountToday(week([strength('a', TUESDAY, { is_done: true })]))

    expect(w.text()).toContain('Strength done')
    expect(w.text()).not.toContain('Tonight')
  })

  it('says nothing of strength on a day without a session', () => {
    const w = mountToday(week([strength('b', FRIDAY)]))

    expect(w.text()).not.toContain('Tonight')
    expect(w.text()).not.toContain('Strength')
  })
})
