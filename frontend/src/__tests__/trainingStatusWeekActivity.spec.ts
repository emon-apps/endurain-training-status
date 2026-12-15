import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'

import { ChevronRight } from '@lucide/vue'
import { mount } from '@vue/test-utils'
import { ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import type {
  PastWeek,
  PlanningWeek,
  SuggestedDay,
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

/** Tuesday 1 December, run already, after a run on Monday. */
function suggestion(fields: Partial<Suggestion> = {}): Suggestion {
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
      planned('2026-12-02', { kind: 'rest', minutes: 0, load: 0, km: 0 }),
      planned('2026-12-03'),
    ],
    done_today: { load: 60, minutes: 45, km: 9, hard: true, activity_id: 'run-tuesday' },
    paces: { threshold: 250, vo2max_slow: 214, vo2max_fast: 205, easy: 330 },
    moves: [],
    strength: { sessions: [] },
    ...fields,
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
})

/** Each row's links, by its day. */
function links(week: WeekModel, s: Suggestion = suggestion()): Record<string, string[]> {
  wrapper = mount(WeekBody, {
    props: { week, suggestion: s },
    global: { plugins: [i18n, router, [VueQueryPlugin, { queryClient: new QueryClient() }]] },
  })
  const out: Record<string, string[]> = {}
  for (const li of wrapper.findAll('section > ol > li')) {
    out[li.attributes('data-day') ?? ''] = li.findAll('a').map((a) => a.attributes('href') ?? '')
  }
  return out
}

describe('a day run', () => {
  it('opens its run in this week, on a day behind and on today once run', () => {
    const shown = links(weekFromSuggestion(suggestion()))

    expect(shown[MONDAY]).toEqual(['/activity/run-monday'])
    expect(shown[TUESDAY]).toEqual(['/activity/run-tuesday'])
    expect(shown['2026-12-02']).toEqual([])
    expect(shown['2026-12-03']).toEqual(['/session?day=2026-12-03'])
  })

  it('opens its run in a past week, and a day of nothing stays closed', () => {
    const shown = links(
      weekFromPast(
        past([
          done('2026-11-23', { activity_id: 'run-23' }),
          done('2026-11-24', { load: 0, minutes: 0, km: 0, activity_id: null }),
          done('2026-11-25', { load: 70, minutes: 60, km: 0, activity_id: null }),
          done('2026-11-26', { load: 30, minutes: 25, km: 0, activity_id: 'run-26' }),
        ]),
      ),
    )

    expect(shown).toEqual({
      '2026-11-23': ['/activity/run-23'],
      '2026-11-24': [],
      '2026-11-25': [],
      '2026-11-26': [],
    })
  })

  it('stays closed when the answer does not name its run', () => {
    const old = suggestion({
      week: { start: MONDAY, done_days: [done(MONDAY)], block: 'threshold', block_week: 2 },
      done_today: { load: 60, minutes: 45, km: 9, hard: true },
    })

    const current = links(weekFromSuggestion(old), old)
    wrapper?.unmount()
    const before = links(weekFromPast(past([done('2026-11-23')])), old)

    expect([current[MONDAY], current[TUESDAY], before['2026-11-23']]).toEqual([[], [], []])
    expect(wrapper!.text()).toContain(i18n.global.t('trainingStatus.week.doneEasy'))
  })
})

describe('the block badge', () => {
  /**
   * The block's entry: its text, where it leads (null when it is no link), whether it is drawn as a
   * badge, and whether it carries a chevron. A link is a row, a label is a badge: never both.
   */
  function badge(week: WeekModel, s: Suggestion = suggestion(), plan = PLAN) {
    wrapper = mount(WeekBody, {
      props: { week, suggestion: s, plan },
      global: { plugins: [i18n, router, [VueQueryPlugin, { queryClient: new QueryClient() }]] },
    })
    const links = wrapper.findAll('a[href^="/planning"]')
    expect(links.length).toBeLessThanOrEqual(1)
    const link = links[0]
    const badges = wrapper.findAll('[data-slot="badge"]')
    if (link) {
      return {
        text: link.text(),
        href: link.attributes('href') ?? null,
        badge:
          !!link.element.closest('[data-slot="badge"]') ||
          link.find('[data-slot="badge"]').exists() ||
          badges.some((b) => b.text() === link.text()),
        chevron: link.findComponent(ChevronRight).exists(),
      }
    }
    const label = badges.find((b) => b.attributes('data-variant') !== 'outline')
    return {
      text: label?.text() ?? null,
      href: null,
      badge: !!label,
      chevron: !!label?.findComponent(ChevronRight).exists(),
    }
  }

  /** The weeks of the planning tab from these Mondays; only their Mondays count here. */
  function planOn(...mondays: string[]): PlanningWeek[] {
    return mondays.map((start_date) => ({
      start_date,
      block: 'threshold',
      block_week: 1,
      phase: null,
      done_km: null,
      done_load: null,
      planned_km: null,
      planned_load: null,
      long_km: null,
      race: null,
      is_paused: false,
    }))
  }

  // The planning tab holds this week and the week before.
  const PLAN = planOn('2026-11-23', MONDAY)

  function thisWeek(blockWeek: number | null, fields: Partial<Suggestion> = {}): Suggestion {
    return suggestion({
      week: { start: MONDAY, done_days: [], block: 'threshold', block_week: blockWeek },
      ...fields,
    })
  }

  function name(week: number): string {
    const block = i18n.global.t('trainingStatus.today.week.blocks.threshold')
    return i18n.global.t('trainingStatus.today.week.block', { block, week })
  }

  it('opens the planning on this week, whatever week of the block it is', () => {
    for (const blockWeek of [1, 2, 4]) {
      const s = thisWeek(blockWeek)
      expect(badge(weekFromSuggestion(s), s)).toEqual({
        text: name(blockWeek),
        href: `/planning?week=${MONDAY}`,
        badge: false,
        chevron: true,
      })
      wrapper!.unmount()
    }
  })

  it('opens the planning on a past week, whatever week of the block it is', () => {
    for (const blockWeek of [1, 2, 4]) {
      const week = weekFromPast({
        ...past([done('2026-11-23')]),
        week: { target: 600, block: 'threshold', block_week: blockWeek, mode: 'normal' },
      } as PastWeek)
      expect(badge(week)).toEqual({
        text: name(blockWeek),
        href: '/planning?week=2026-11-23',
        badge: false,
        chevron: true,
      })
      wrapper!.unmount()
    }
  })

  it('stays words on a week the planning does not hold', () => {
    const week = weekFromPast({
      ...past([done('2026-11-23')]),
      week: { target: 600, block: 'threshold', block_week: 2, mode: 'normal' },
    } as PastWeek)
    const label = { text: name(2), href: null, badge: true, chevron: false }
    expect(badge(week, suggestion(), planOn(MONDAY))).toEqual(label)
    wrapper!.unmount()
    expect(badge(week, suggestion(), [])).toEqual(label)
  })

  it('opens the planning on a light week, with the mode beside the link as its own badge', () => {
    const week = weekFromPast({
      ...past([done('2026-11-23')]),
      week: { target: 600, block: 'threshold', block_week: 2, mode: 'light' },
    } as PastWeek)
    expect(badge(week)).toEqual({
      text: name(2),
      href: '/planning?week=2026-11-23',
      badge: false,
      chevron: true,
    })
    const link = wrapper!.get('a[href^="/planning"]')
    expect(link.attributes('aria-label')).toBeUndefined()
    const light = i18n.global.t('trainingStatus.week.modes.light')
    const mode = wrapper!.findAll('[data-slot="badge"]').filter((b) => b.text() === light)
    expect(mode).toHaveLength(1)
    expect(mode[0]!.attributes('data-variant')).toBe('outline')
    expect(mode[0]!.element.closest('a')).toBeNull()
    expect(link.element.contains(mode[0]!.element)).toBe(false)
  })

  it('opens nothing while the race sets the sessions', () => {
    const s = thisWeek(2, {
      goal: {
        kind: 'half',
        day: '2026-12-20',
        days_left: 19,
        phase: 'taper',
        expected_seconds: 5520,
        low_seconds: 5340,
        high_seconds: 5760,
        target_seconds: null,
        specific_weeks: 8,
        specific_weeks_left: 0,
      },
    })
    expect(badge(weekFromSuggestion(s), s)).toEqual({
      text: 'Taper',
      href: null,
      badge: true,
      chevron: false,
    })
  })

  it('opens nothing from a week ahead', () => {
    const block = { block: 'threshold', block_week: 3 } as const
    const next: WeekModel = { kind: 'next', start: '2026-12-07', days: [], block, figures: null }
    const label = { text: name(3), href: null, badge: true, chevron: false }
    expect(badge(next)).toEqual(label)
    wrapper!.unmount()
    const outline: WeekModel = {
      kind: 'outline',
      start: '2026-12-14',
      days: [],
      block,
    }
    expect(badge(outline)).toEqual(label)
  })

  it('shows no badge, and no link, without the week of the block', () => {
    const s = thisWeek(null)
    wrapper = mount(WeekBody, {
      props: { week: weekFromSuggestion(s), suggestion: s },
      global: { plugins: [i18n, router, [VueQueryPlugin, { queryClient: new QueryClient() }]] },
    })
    expect(wrapper.find('[data-slot="badge"]').exists()).toBe(false)
    const hrefs = wrapper.findAll('a').map((a) => a.attributes('href'))
    expect(hrefs.filter((href) => href?.startsWith('/planning'))).toEqual([])
  })
})
