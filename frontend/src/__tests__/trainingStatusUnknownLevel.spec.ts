import { describe, expect, it, vi } from 'vitest'

import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import type { Component } from 'vue'

import type { ActivityDetail } from '@/features/trainingStatus/types'

import i18n from '@/i18n'
import { apiFetch } from '@/services/http'
import { useAuthStore } from '@/features/auth/stores/auth'
import TimeChart from '@/features/trainingStatus/components/TimeChart.vue'
import VerdictCard from '@/features/trainingStatus/components/VerdictCard.vue'
import TrainingStatusActivityView from '@/features/trainingStatus/views/TrainingStatusActivityView.vue'
import TrainingStatusFitnessView from '@/features/trainingStatus/views/TrainingStatusFitnessView.vue'
import TrainingStatusOverviewView from '@/features/trainingStatus/views/TrainingStatusOverviewView.vue'
import TrainingStatusPredictionsView from '@/features/trainingStatus/views/TrainingStatusPredictionsView.vue'

vi.mock('@/services/http', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/services/http')>()),
  apiFetch: vi.fn<typeof apiFetch>(),
}))

const t = i18n.global.t
const UNKNOWN = t('trainingStatus.predictions.verdict.unknown')
const DECLARE = t('trainingStatus.predictions.declare')
const RACE = { seconds: 1200, low: 1170, high: 1230, pace: 240 }
const NO_RACE = { seconds: null, low: null, high: null, pace: null }
const PACE = { pace: 240, pace_low: 236, pace_high: 244, hr: 170 }
const NO_PACE = { pace: null, pace_low: null, pace_high: null, hr: null }

/** A status as the server sends it: with the level known, or every figure drawn from it null. */
function status(known: boolean) {
  const race = known ? RACE : NO_RACE
  const pace = known ? PACE : NO_PACE
  return {
    status: { code: 'maintaining', reasons: [], caution: false, tone: 'ok', confidence: 'medium' },
    load: { days: [], previous_mean: 300, week: 330 },
    recovery: {
      unusual: [],
      tracked: 3,
      hrv: null,
      resting_hr: null,
      sleep: null,
      series: { hrv: [], resting_hr: [], sleep: [], fatigue: [] },
    },
    suggestion: null,
    races: [
      {
        activity_id: 'r1',
        day: '2026-10-04',
        name: 'Town 10K',
        distance: 10000,
        minutes: 45,
        is_race: true,
      },
    ],
    predictions: {
      level_known: known,
      // no reference time, yet the level is known
      reference_age_days: null,
      reference_fresh: false,
      declared: false,
      evidence_day: null,
      reference: null,
      key_sessions: [],
      ignored: [],
      accuracy: { races: 0, too_slow: 0, mean_error: null },
      races: { '5k': race, '10k': race, half: race, marathon: race },
      marathon: {
        supported: false,
        readiness: 0.4,
        cost: 0.03,
        experience: 0.015,
        marathons_run: 0,
        parts: known ? { own: 11000 } : {},
      },
      half: { cost: 0.03, parts: known ? { own: 5400 } : {} },
      history: known ? [{ day: '2026-11-01', '5k': 1200, low: {}, high: {}, ran: {} }] : [],
    },
    fitness: {
      verdict: { code: 'uncertain', weeks: null },
      thresholds: { '30': pace, '60': pace },
      threshold_history: known
        ? [{ day: '2026-11-01', '30': 240, '60': 250, '60_low': 245, '60_high': 255 }]
        : [],
      index: [],
      index_hr: 140,
      index_ended: false,
    },
  }
}

const router = createRouter({
  history: createMemoryHistory(),
  routes: ['overview', 'predictions', 'fitness', 'settings', 'load', 'data'].map((name) => ({
    path: `/${name}`,
    name: `training-status-${name}`,
    component: { render: () => null },
  })),
})
router.addRoute({ path: '/activity/:id', name: 'activity', component: { render: () => null } })
router.addRoute({
  path: '/ts-activity/:id',
  name: 'training-status-activity',
  component: { render: () => null },
})

async function page(view: Component, data: object): Promise<VueWrapper> {
  const pinia = createPinia()
  setActivePinia(pinia)
  useAuthStore().isAuthenticated = true
  vi.mocked(apiFetch).mockResolvedValue({ rating: null, version: 0, items: [] })
  const wrapper = mount(view, {
    global: {
      plugins: [i18n, pinia, router, [VueQueryPlugin, { queryClient: new QueryClient() }]],
      stubs: {
        StatusGate: { setup: () => ({ data }), template: '<div><slot :data="data" /></div>' },
        TimeChart: true,
        WhyFigures: true,
      },
    },
  })
  await flushPromises()
  return wrapper
}

/** No figure drawn from a null: neither a zero time, "0:00" or "0 h 00", nor a broken number. */
function noFakeFigure(wrapper: VueWrapper) {
  expect(wrapper.text()).not.toMatch(/(^|\D)0(:|\s*h\s*)00/)
  expect(wrapper.text()).not.toContain('NaN')
}

const LEVEL_SETTING = router.resolve({ name: 'training-status-settings', hash: '#level' }).href
const settingsLinks = (wrapper: VueWrapper) =>
  wrapper.findAll('a').filter((a) => a.attributes('href') === LEVEL_SETTING)

const chartLabels = (wrapper: VueWrapper) =>
  wrapper.findAllComponents(TimeChart).map((chart) => chart.props('label'))

describe('a status whose level is not known yet', () => {
  it('shows no predicted time on the Today card, which still leads to the predictions', async () => {
    const wrapper = await page(TrainingStatusOverviewView, status(false))
    const title = t('trainingStatus.predictions.title')
    const card = wrapper.findAll('a').find((a) => a.text().includes(title))!

    expect(card.text()).toContain(UNKNOWN)
    const predictions = router.resolve({ name: 'training-status-predictions' }).href
    expect(card.attributes('href')).toBe(predictions)
    expect(card.text()).not.toContain(t('trainingStatus.races.10k'))
    noFakeFigure(wrapper)
  })

  it('shows the four times on the Today card when the level is known, even without a reference time', async () => {
    const wrapper = await page(TrainingStatusOverviewView, status(true))

    expect(wrapper.text()).not.toContain(UNKNOWN)
    expect(wrapper.text()).toContain(t('trainingStatus.races.10k'))
    expect(wrapper.text()).toContain('20:00')
  })

  it('shows the four times of a response from before the field, which has a level', async () => {
    const { level_known: _, ...predictions } = status(true).predictions
    const wrapper = await page(TrainingStatusOverviewView, { ...status(true), predictions })

    expect(wrapper.text()).not.toContain(UNKNOWN)
    expect(wrapper.text()).toContain(t('trainingStatus.races.10k'))
    expect(wrapper.text()).toContain('20:00')
  })

  it('shows on the predictions page the title and the way to give a level, not a race or a curve', async () => {
    const wrapper = await page(TrainingStatusPredictionsView, status(false))

    expect(wrapper.findComponent(VerdictCard).props('title')).toBe(UNKNOWN)
    expect(settingsLinks(wrapper).map((a) => a.text())).toEqual([DECLARE])
    expect(wrapper.text()).not.toContain(t('trainingStatus.racesShort.10k'))
    expect(chartLabels(wrapper)).not.toContain(t('trainingStatus.predictions.historyTitle'))
    // the races run, the search to add one and the key sessions stay
    expect(wrapper.text()).toContain(t('trainingStatus.predictions.racesTitle'))
    expect(wrapper.text()).toContain('Town 10K')
    expect(wrapper.text()).toContain(t('trainingStatus.predictions.addTitle'))
    expect(wrapper.text()).toContain(t('trainingStatus.predictions.keyTitle'))
    noFakeFigure(wrapper)
  })

  it('shows the race times and their curve on the predictions page when the level is known', async () => {
    const wrapper = await page(TrainingStatusPredictionsView, status(true))

    expect(wrapper.findComponent(VerdictCard).props('title')).not.toBe(UNKNOWN)
    expect(settingsLinks(wrapper)).toHaveLength(0)
    expect(wrapper.text()).toContain('20:00')
    expect(chartLabels(wrapper)).toContain(t('trainingStatus.predictions.historyTitle'))
  })

  it('shows on the fitness page the title alone, no pace tile and no threshold curve', async () => {
    const wrapper = await page(TrainingStatusFitnessView, status(false))
    const verdict = wrapper.findComponent(VerdictCard)

    expect(verdict.props('title')).toBe(UNKNOWN)
    expect(verdict.props('lines') ?? []).toEqual([])
    expect(wrapper.findAll('[data-test="threshold"]')).toHaveLength(0)
    expect(chartLabels(wrapper)).not.toContain(t('trainingStatus.fitness.thresholdsChart'))
    // the easy pace and the recovery stay
    expect(wrapper.text()).toContain(t('trainingStatus.fitness.chartTitle', { hr: 140 }))
    expect(wrapper.find('#recovery').exists()).toBe(true)
    noFakeFigure(wrapper)
  })

  it('shows the two pace tiles and the threshold curve when the level is known', async () => {
    const wrapper = await page(TrainingStatusFitnessView, status(true))

    expect(wrapper.findComponent(VerdictCard).props('title')).toBe(
      t('trainingStatus.fitness.verdictPlain.uncertain'),
    )
    expect(wrapper.findAll('[data-test="threshold"]')).toHaveLength(2)
    expect(chartLabels(wrapper)).toContain(t('trainingStatus.fitness.thresholdsChart'))
  })
})

describe('the analysis of a run without a level', () => {
  function detail(critical_pace: number | null): ActivityDetail {
    return {
      activity_id: 'a1',
      version: 1,
      day: '2026-11-30',
      name: 'Morning run',
      sport: 'running',
      sub_sport: 'generic',
      minutes: 45,
      distance: 9000,
      ascent: 40,
      load: 60,
      method: 'strap',
      uncertainty: 0.1,
      hr_source: 'strap',
      hr_score: 1,
      speed_score: 1,
      flags: [],
      hard: false,
      race: false,
      is_race: null,
      ignored: false,
      low: 50,
      high: 10,
      fast_seconds: 0,
      fast_metres: 0,
      critical_pace,
      fast_min_seconds: 20,
      bouts: [],
    }
  }

  async function analysis(critical_pace: number | null) {
    const pinia = createPinia()
    setActivePinia(pinia)
    useAuthStore().isAuthenticated = true
    vi.mocked(apiFetch).mockResolvedValue(detail(critical_pace))
    await router.push({ name: 'activity', params: { id: 'a1' } })
    const wrapper = mount(TrainingStatusActivityView, {
      global: {
        plugins: [
          i18n,
          pinia,
          router,
          [
            VueQueryPlugin,
            { queryClient: new QueryClient({ defaultOptions: { queries: { retry: false } } }) },
          ],
        ],
      },
    })
    await flushPromises()
    return wrapper
  }

  it('has no tile of fast running', async () => {
    const wrapper = await analysis(null)
    expect(wrapper.text()).toContain(t('trainingStatus.activity.load'))
    expect(wrapper.text()).not.toContain(t('trainingStatus.activity.fast'))
    noFakeFigure(wrapper)
  })

  it('keeps it with a level', async () => {
    expect((await analysis(270)).text()).toContain(t('trainingStatus.activity.fast'))
  })
})
