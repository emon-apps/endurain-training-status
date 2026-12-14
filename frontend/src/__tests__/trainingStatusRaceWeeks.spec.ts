import { afterEach, describe, expect, it, vi } from 'vitest'

import { flushPromises, mount } from '@vue/test-utils'
import { ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import type {
  GoalWeek,
  GoalWeekDone,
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

/**
 * The weeks from the Monday `first`, `runs` giving each phase and its number of weeks in order, and `done` what was
 * run in each of the first weeks.
 */
function weeksOf(
  runs: [GoalWeekPhase, number][],
  light: string[],
  first = TODAY,
  done: GoalWeekDone[] = [],
): GoalWeek[] {
  const out: GoalWeek[] = []
  for (const [phase, n] of runs)
    for (let i = 0; i < n; i++) {
      const start = addDays(first, 7 * out.length)
      out.push({
        start_date: start,
        phase,
        is_light: light.includes(start),
        done: done[out.length] ?? null,
      })
    }
  return out
}

const ran = (run_km: number, longest_run_km: number, is_main_session_run = false) => ({
  run_km,
  longest_run_km,
  is_main_session_run,
})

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

/** A marathon read in its specific weeks: four weeks of longer long runs and five specific ones run, this one too. */
const RUNNING = goalOf({
  kind: 'marathon',
  day: '2027-01-31',
  days_left: 48,
  phase: 'specific',
  taper_start_date: '2027-01-12',
  weeks: weeksOf(
    [
      ['lead', 4],
      ['specific', 8],
      ['taper', 2],
      ['race', 1],
    ],
    ['2026-12-28'],
    '2026-10-19',
    [
      ran(48.2, 18.4),
      ran(52, 21),
      ran(55.6, 24.2),
      ran(40.1, 16),
      ran(58, 26, true),
      ran(61.3, 28.5),
      ran(9.4, 0),
      ran(63, 30.4, true),
      ran(12.5, 12.5),
    ],
  ),
  preparation: {
    start_date: '2026-10-19',
    longest_run_km: 30.4,
    longest_run_date: '2026-12-06',
    weekly_run_km: 47.21,
    main_sessions_run: 2,
  },
})
const RAN = RUNNING.weeks!.filter((w) => w.done)
const AHEAD = RUNNING.weeks!.filter((w) => !w.done)

/** A half run on Sunday 6 December, read in the easy days after it. */
const RUN = goalOf({
  kind: 'half',
  day: '2026-12-06',
  days_left: -8,
  phase: 'recovery',
  taper_start_date: '2026-11-28',
  weeks: weeksOf(
    [
      ['specific', 3],
      ['taper', 1],
      ['race', 1],
    ],
    [],
    '2026-11-02',
    [ran(40, 15, true), ran(42.5, 16), ran(44, 17.2, true), ran(30, 12), ran(8, 8)],
  ),
  preparation: {
    start_date: '2026-11-02',
    longest_run_km: 17.2,
    longest_run_date: '2026-11-22',
    weekly_run_km: 39.13,
    main_sessions_run: 2,
  },
})

describe('the phases on the way to the race', () => {
  it('count the weeks of each phase in order, each from the day it starts', () => {
    expect(racePhaseLines(MARATHON, TODAY)).toEqual([
      { phase: 'general', weeks: 4, day: null },
      { phase: 'lead', weeks: 4, day: '2027-01-11' },
      { phase: 'specific', weeks: 8, day: '2027-02-08' },
      { phase: 'taper', weeks: 2, day: '2027-04-06' },
      { phase: 'race', weeks: 1, day: '2027-04-25' },
    ])
    expect(racePhaseLines(HALF, TODAY)).toEqual([
      { phase: 'general', weeks: 2, day: null },
      { phase: 'specific', weeks: 8, day: '2026-12-28' },
      { phase: 'taper', weeks: 1, day: '2027-02-23' },
      { phase: 'race', weeks: 1, day: '2027-03-07' },
    ])
    expect(racePhaseLines(TEN_K, TODAY)).toEqual([
      { phase: 'specific', weeks: 1, day: null },
      { phase: 'taper', weeks: 1, day: '2026-12-26' },
      { phase: 'race', weeks: 1, day: '2027-01-03' },
    ])
  })

  it('give the first phase its day once weeks of the preparation are behind', () => {
    expect(racePhaseLines(RUNNING, TODAY)).toEqual([
      { phase: 'lead', weeks: 4, day: '2026-10-19' },
      { phase: 'specific', weeks: 8, day: '2026-11-16' },
      { phase: 'taper', weeks: 2, day: '2027-01-12' },
      { phase: 'race', weeks: 1, day: '2027-01-31' },
    ])
    expect(racePhaseLines(RUN, TODAY)[0]).toEqual({
      phase: 'specific',
      weeks: 3,
      day: '2026-11-02',
    })
  })

  it('list the Mondays of the light weeks, and none when there is none', () => {
    expect(lightMondays(MARATHON)).toEqual(['2026-12-21', '2027-01-18', '2027-02-15', '2027-03-15'])
    expect(lightMondays(HALF)).toEqual(['2026-12-21', '2027-01-18'])
    expect(lightMondays(TEN_K)).toEqual([])
  })

  it('are none once the race is past', () => {
    const past = goalOf({ weeks: [], taper_start_date: '2027-04-06' })
    expect(racePhaseLines(past, TODAY)).toEqual([])
    expect(lightMondays(past)).toEqual([])
    expect(racePhaseLines(goalOf({}), TODAY)).toEqual([])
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
          suggestion: { day: TODAY, week: { start: TODAY }, goal } as unknown as Suggestion,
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

  it('outlines each week ahead in the colour of its phase, lowers the light and taper weeks, and marks this week', async () => {
    const { page } = await racePage(HALF)
    const bars = page.findAll('[data-week]')
    const fill = (i: number) => bars[i]!.get('[data-fill]')
    expect(fill(0).classes()).toContain('border-brand')
    expect(fill(2).classes()).toContain('border-effort')
    expect(fill(10).classes()).toContain('border-muted-foreground')
    expect(fill(11).classes()).toContain('border-goal')
    for (const bar of bars) expect(bar.get('[data-fill]').classes().join(' ')).not.toMatch(/\bbg-/)

    const height = (i: number) => fill(i).attributes('style')
    expect(height(0)).toBe(height(2))
    expect(height(1)).not.toBe(height(0))
    expect(height(10)).not.toBe(height(0))
    expect(height(11)).toBe(height(0))

    const marked = bars.map((bar) => bar.find('[data-current]').exists())
    expect(marked).toEqual(HALF.weeks!.map((w) => w.start_date === TODAY))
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

  it('has no fact of the preparation nor week run before the preparation starts', async () => {
    for (const goal of [MARATHON, HALF, TEN_K]) {
      const { page } = await racePage(goal)
      expect(page.find('[data-facts]').exists()).toBe(false)
      expect(page.find('[data-test="race-weeks"]').exists()).toBe(false)
      wrapper?.unmount()
    }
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

  it('fills the weeks run and outlines those ahead, marking this week by its Monday', async () => {
    const { page } = await racePage(RUNNING)
    const bars = page.findAll('[data-week]')
    const look = (start: string) =>
      page.get(`[data-week="${start}"] [data-fill]`).classes().join(' ')
    for (const week of RAN) {
      expect(look(week.start_date)).toMatch(/\bbg-(info|effort)\b/)
      expect(look(week.start_date)).not.toContain('border')
    }
    for (const week of AHEAD) {
      expect(look(week.start_date)).toMatch(/\bborder-(effort|muted-foreground|goal)\b/)
      expect(look(week.start_date)).not.toMatch(/\bbg-/)
    }
    expect(bars.map((bar) => bar.find('[data-current]').exists())).toEqual(
      RUNNING.weeks!.map((w) => w.start_date === TODAY),
    )
  })

  it('gives the three facts of the preparation, each a figure and its label', async () => {
    const { page } = await racePage(RUNNING)
    const fact = (name: string) => page.get(`[data-fact="${name}"]`)
    expect(page.findAll('[data-fact]').map((f) => f.attributes('data-fact'))).toEqual([
      'longest',
      'weekly',
      'sessions',
    ])
    expect(fact('longest').text()).toContain('30\u00a0km')
    expect(fact('longest').text()).toContain(t('week.review.longest'))
    expect(fact('longest').text()).toContain(day('2026-12-06'))
    expect(fact('weekly').text()).toContain('47\u00a0km')
    expect(fact('weekly').text()).toContain(t('raceGoal.facts.weekly'))
    expect(fact('sessions').get('dt').text()).toBe(t('raceGoal.facts.sessions'))
    expect(fact('sessions').get('dd').text()).toBe('2')
  })

  it('leaves out the average without a finished week, and the longest run without a run', async () => {
    const early = goalOf({
      ...RUNNING,
      preparation: {
        start_date: TODAY,
        longest_run_km: null,
        longest_run_date: null,
        weekly_run_km: null,
        main_sessions_run: 0,
      },
    })
    const { page } = await racePage(early)
    expect(page.findAll('[data-fact]').map((f) => f.attributes('data-fact'))).toEqual(['sessions'])
    expect(page.get('[data-fact="sessions"] dd').text()).toBe('0')
  })

  it('lists the weeks run, the latest first, and no week ahead', async () => {
    const { page } = await racePage(RUNNING)
    const table = page.get('[data-test="race-weeks"]')
    const rows = table.findAll('tbody tr')
    expect(rows.map((row) => row.attributes('data-row'))).toEqual(
      RAN.map((w) => w.start_date).reverse(),
    )
    for (const week of AHEAD) expect(table.text()).not.toContain(day(week.start_date))

    const row = (start: string) => table.get(`[data-row="${start}"]`)
    const cells = (start: string) =>
      row(start)
        .findAll('td')
        .map((td) => td.text())
    expect(cells('2026-12-07')).toEqual(['63\u00a0km', '30\u00a0km', t('week.review.run')])
    expect(cells('2026-11-30')).toEqual(['9.4\u00a0km', '–', ''])
    expect(row('2026-12-07').find('[data-main]').exists()).toBe(true)
    expect(row('2026-11-23').find('[data-main]').exists()).toBe(false)
  })

  it('opens My week on each finished week, and not on this one', async () => {
    const { page } = await racePage(RUNNING)
    const link = (start: string) => page.get(`[data-row="${start}"]`).find('a')
    expect(link('2026-12-07').attributes('href')).toBe('/week?week=2026-12-07')
    expect(link('2026-10-19').attributes('href')).toBe('/week?week=2026-10-19')
    expect(link(TODAY).exists()).toBe(false)
    expect(page.get(`[data-row="${TODAY}"] th`).text()).toBe(day(TODAY))
  })

  it('lays the table out without a subgrid nor a breakpoint, its cells on one line', async () => {
    const { page } = await racePage(RUNNING)
    const html = page.get('[data-test="race-weeks"]').html()
    expect(html).not.toContain('subgrid')
    expect(html).not.toMatch(/\bsm:/)
    for (const td of page.findAll('[data-test="race-weeks"] tbody td').filter((c) => c.text()))
      expect(td.classes()).toContain('whitespace-nowrap')
  })

  it('stays once the race is run: no countdown, every week full, the facts and the weeks', async () => {
    const { page, replace } = await racePage(RUN)
    expect(replace).not.toHaveBeenCalled()
    expect(page.text()).not.toContain('to go')
    for (const bar of page.findAll('[data-week]')) {
      expect(bar.get('[data-fill]').classes().join(' ')).toMatch(/\bbg-/)
      expect(bar.find('[data-current]').exists()).toBe(false)
    }
    expect(page.findAll('[data-fact]')).toHaveLength(3)
    expect(page.findAll('[data-test="race-weeks"] tbody tr')).toHaveLength(5)
    expect(page.findAll('[data-test="race-weeks"] a')).toHaveLength(5)
    expect(page.findAll('[data-phase]').map((li) => li.text())).toEqual([
      `Specific preparation · ${weeks(3)} · ${from('2026-11-02')}`,
      `Taper · ${weeks(1)} · ${from('2026-11-28')}`,
      `Race day · ${day('2026-12-06')}`,
    ])
    expect(page.find('[data-light]').exists()).toBe(false)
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
