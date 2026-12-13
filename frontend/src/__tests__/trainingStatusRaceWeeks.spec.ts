import { afterEach, describe, expect, it, vi } from 'vitest'

import { flushPromises, mount } from '@vue/test-utils'
import { ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import type {
  GoalWeek,
  GoalWeekPhase,
  Suggestion,
  SuggestionGoal,
  TrainingStatus,
} from '@/features/trainingStatus/types'

import i18n from '@/i18n'
import TrainingStatusRaceView from '@/features/trainingStatus/views/TrainingStatusRaceView.vue'
import {
  TRAINING_STATUS_ZONES,
  trainingStatusTabFor,
} from '@/features/trainingStatus/trainingStatusNav'
import { lightMondays, racePhaseLines } from '@/features/trainingStatus/utils/goal'
import { addDays } from '@/features/trainingStatus/utils/weeks'
import { formatDay } from '@/features/trainingStatus/utils/format'

let status: TrainingStatus | undefined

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
}))

const TODAY = '2026-12-14'

/** The weeks from this Monday, `runs` giving each phase and its number of weeks in order. */
function weeksOf(runs: [GoalWeekPhase, number][], light: string[]): GoalWeek[] {
  const out: GoalWeek[] = []
  for (const [phase, n] of runs)
    for (let i = 0; i < n; i++) {
      const start = addDays(TODAY, 7 * out.length)
      out.push({ start_date: start, phase, is_light: light.includes(start) })
    }
  return out
}

function goalOf(fields: Partial<SuggestionGoal>): SuggestionGoal {
  return {
    kind: 'marathon',
    day: '2027-04-25',
    days_left: 132,
    phase: 'general',
    expected_seconds: 12000,
    low_seconds: 11700,
    high_seconds: 12300,
    target_seconds: null,
    specific_weeks: 8,
    specific_weeks_left: 8,
    ...fields,
  } as SuggestionGoal
}

const MARATHON = goalOf({
  kind: 'marathon',
  day: '2027-04-25',
  days_left: 132,
  phase: 'general',
  taper_start_date: '2027-04-06',
  weeks: weeksOf(
    [
      ['general', 4],
      ['lead', 4],
      ['specific', 8],
      ['taper', 2],
      ['race', 1],
    ],
    ['2026-12-21', '2027-01-18', '2027-02-15', '2027-03-15'],
  ),
})

const HALF = goalOf({
  kind: 'half',
  day: '2027-03-07',
  days_left: 83,
  phase: 'general',
  taper_start_date: '2027-02-23',
  weeks: weeksOf(
    [
      ['general', 2],
      ['specific', 8],
      ['taper', 1],
      ['race', 1],
    ],
    ['2026-12-21', '2027-01-18'],
  ),
})

const TEN_K = goalOf({
  kind: '10k',
  day: '2027-01-03',
  days_left: 20,
  phase: 'specific',
  taper_start_date: '2026-12-26',
  weeks: weeksOf(
    [
      ['specific', 1],
      ['taper', 1],
      ['race', 1],
    ],
    [],
  ),
})

describe('the phases on the way to the race', () => {
  it('count the weeks of each phase in order, each from the day it starts', () => {
    expect(racePhaseLines(MARATHON)).toEqual([
      { phase: 'general', weeks: 4, day: null },
      { phase: 'lead', weeks: 4, day: '2027-01-11' },
      { phase: 'specific', weeks: 8, day: '2027-02-08' },
      { phase: 'taper', weeks: 2, day: '2027-04-06' },
      { phase: 'race', weeks: 1, day: '2027-04-25' },
    ])
    expect(racePhaseLines(HALF)).toEqual([
      { phase: 'general', weeks: 2, day: null },
      { phase: 'specific', weeks: 8, day: '2026-12-28' },
      { phase: 'taper', weeks: 1, day: '2027-02-23' },
      { phase: 'race', weeks: 1, day: '2027-03-07' },
    ])
    expect(racePhaseLines(TEN_K)).toEqual([
      { phase: 'specific', weeks: 1, day: null },
      { phase: 'taper', weeks: 1, day: '2026-12-26' },
      { phase: 'race', weeks: 1, day: '2027-01-03' },
    ])
  })

  it('list the Mondays of the light weeks, and none when there is none', () => {
    expect(lightMondays(MARATHON)).toEqual(['2026-12-21', '2027-01-18', '2027-02-15', '2027-03-15'])
    expect(lightMondays(HALF)).toEqual(['2026-12-21', '2027-01-18'])
    expect(lightMondays(TEN_K)).toEqual([])
  })

  it('are none once the race is past', () => {
    const past = goalOf({ weeks: [], taper_start_date: '2027-04-06' })
    expect(racePhaseLines(past)).toEqual([])
    expect(lightMondays(past)).toEqual([])
    expect(racePhaseLines(goalOf({}))).toEqual([])
  })
})

function makeRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: ['race', 'week'].map((name) => ({
      path: `/${name}`,
      name: `training-status-${name}`,
      component: { render: () => null },
    })),
  })
}

let wrapper: ReturnType<typeof mount> | undefined

afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
  status = undefined
})

async function racePage(goal: SuggestionGoal | null | undefined) {
  status =
    goal === undefined
      ? undefined
      : ({
          activities_pending: 0,
          load: {},
          suggestion: { day: TODAY, goal } as unknown as Suggestion,
        } as unknown as TrainingStatus)
  const router = makeRouter()
  await router.push({ name: 'training-status-race' })
  const replace = vi.spyOn(router, 'replace')
  wrapper = mount(TrainingStatusRaceView, {
    global: {
      plugins: [i18n, router],
      stubs: {
        StatusGate: {
          setup: () => ({ data: status }),
          template: '<div><slot :data="data" /></div>',
        },
        SubPageHeader: true,
      },
    },
  })
  await flushPromises()
  return { page: wrapper, replace }
}

const t = (key: string, values: Record<string, unknown> = {}, n?: number) =>
  n === undefined
    ? i18n.global.t(`trainingStatus.${key}`, values)
    : i18n.global.t(`trainingStatus.${key}`, values, n)
const day = (d: string) => formatDay(d, 'en')
const weeks = (n: number) => t('raceGoal.weekCount', { n }, n)
const from = (d: string) => t('raceGoal.from', { day: day(d) })

describe('the page of the weeks to the race', () => {
  it('shows one bar per week, in order, out of reach of screen readers', async () => {
    for (const goal of [MARATHON, HALF, TEN_K]) {
      const { page } = await racePage(goal)
      const frieze = page.get('[data-frieze]')
      expect(frieze.attributes('aria-hidden')).toBe('true')
      expect(frieze.findAll('[data-week]').map((bar) => bar.attributes('data-week'))).toEqual(
        goal.weeks!.map((w) => w.start_date),
      )
      wrapper?.unmount()
    }
  })

  it('colours each bar by its phase, lowers the light and taper weeks, and marks this week', async () => {
    const { page } = await racePage(HALF)
    const bars = page.findAll('[data-week]')
    const fill = (i: number) => bars[i]!.get('[data-fill]')
    expect(fill(0).classes()).toContain('bg-brand')
    expect(fill(2).classes()).toContain('bg-effort')
    expect(fill(10).classes()).toContain('bg-muted-foreground')
    expect(fill(11).classes()).toContain('bg-goal')

    const height = (i: number) => fill(i).attributes('style')
    expect(height(0)).toBe(height(2))
    expect(height(1)).not.toBe(height(0))
    expect(height(10)).not.toBe(height(0))
    expect(height(11)).toBe(height(0))

    const marked = bars.map((bar) => bar.find('[data-current]').exists())
    expect(marked).toEqual(HALF.weeks!.map((_, i) => i === 0))
  })

  it('lists the phases of the marathon, the taper from its first day and the race on its day', async () => {
    const { page } = await racePage(MARATHON)
    expect(page.findAll('[data-phase]').map((li) => li.text())).toEqual([
      `General preparation · ${weeks(4)}`,
      `Longer long runs · ${weeks(4)} · ${from('2027-01-11')}`,
      `Specific preparation · ${weeks(8)} · ${from('2027-02-08')}`,
      `Taper · ${weeks(2)} · ${from('2027-04-06')}`,
      `Race day · ${day('2027-04-25')}`,
    ])
    expect(page.find('[data-phase="lead"] span').classes()).toContain('bg-info')
  })

  it('lists the phases of the half and of the 10 km, none that is not on the way', async () => {
    const half = (await racePage(HALF)).page
    expect(half.findAll('[data-phase]').map((li) => li.text())).toEqual([
      `General preparation · ${weeks(2)}`,
      `Specific preparation · ${weeks(8)} · ${from('2026-12-28')}`,
      `Taper · ${weeks(1)} · ${from('2027-02-23')}`,
      `Race day · ${day('2027-03-07')}`,
    ])
    wrapper?.unmount()

    const tenK = (await racePage(TEN_K)).page
    expect(tenK.findAll('[data-phase]').map((li) => li.text())).toEqual([
      `Specific preparation · ${weeks(1)}`,
      `Taper · ${weeks(1)} · ${from('2026-12-26')}`,
      `Race day · ${day('2027-01-03')}`,
    ])
  })

  it('names the light weeks by their Mondays, and has no such line without one', async () => {
    const marathon = (await racePage(MARATHON)).page
    const light = marathon.get('[data-light]').text()
    for (const monday of ['2026-12-21', '2027-01-18', '2027-02-15', '2027-03-15'])
      expect(light).toContain(day(monday))
    expect(light).not.toContain(day('2027-04-12'))
    wrapper?.unmount()

    const half = (await racePage(HALF)).page
    expect(half.get('[data-light]').text()).toBe(
      t('raceGoal.lightWeeks', {
        days: `${day('2026-12-21')}, ${day('2027-01-18')}`,
      }),
    )
    wrapper?.unmount()

    expect((await racePage(TEN_K)).page.find('[data-light]').exists()).toBe(false)
  })

  it('titles the race and its day, with the days left', async () => {
    const { page } = await racePage(HALF)
    expect(page.attributes('title')).toBe(
      t('raceGoal.line', { race: t('raceGoal.kinds.half'), day: day('2027-03-07') }),
    )
    expect(page.text()).toContain(t('raceGoal.countdown', { days: 83 }, 83))
  })

  it('holds no load, distance or duration, nor a subgrid', async () => {
    for (const goal of [MARATHON, HALF, TEN_K]) {
      const { page } = await racePage(goal)
      // The title, outside the stubbed gate, names the 10 km: what is under it holds no such figure.
      expect(page.text()).not.toMatch(/km|min|≈/)
      expect(page.html()).not.toContain('subgrid')
      wrapper?.unmount()
    }
  })

  it('goes back to My week once there is no week to show, never while the status loads', async () => {
    for (const goal of [goalOf({ weeks: [] }), null]) {
      const { page, replace } = await racePage(goal)
      expect(replace).toHaveBeenCalledWith({ name: 'training-status-week' })
      expect(page.find('[data-frieze]').exists()).toBe(false)
      wrapper?.unmount()
    }

    const { replace } = await racePage(undefined)
    expect(replace).not.toHaveBeenCalled()
  })

  it('marks My week, without a tab of its own', () => {
    expect(trainingStatusTabFor('training-status-race', null)?.name).toBe('training-status-week')
    expect(trainingStatusTabFor('training-status-race', 'training-status-week')?.name).toBe(
      'training-status-week',
    )
    expect(TRAINING_STATUS_ZONES.map((zone) => zone.name)).not.toContain('training-status-race')
  })
})
