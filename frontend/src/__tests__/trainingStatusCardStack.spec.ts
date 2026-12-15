import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'

import { mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { type Component, computed, nextTick, ref } from 'vue'
import { createMemoryHistory, createRouter, type Router } from 'vue-router'

import type { SuggestionGoal } from '@/features/trainingStatus/types'
import type { FiguredWeek } from '@/features/trainingStatus/utils/suggestion'

import i18n from '@/i18n'
import VerdictCard from '@/features/trainingStatus/components/VerdictCard.vue'
import WeekBody from '@/features/trainingStatus/components/WeekBody.vue'
import TrainingStatusFitnessView from '@/features/trainingStatus/views/TrainingStatusFitnessView.vue'
import TrainingStatusLoadView from '@/features/trainingStatus/views/TrainingStatusLoadView.vue'
import TrainingStatusOverviewView from '@/features/trainingStatus/views/TrainingStatusOverviewView.vue'
import TrainingStatusPredictionsView from '@/features/trainingStatus/views/TrainingStatusPredictionsView.vue'
import { CARD_ORIGINS, type CardScreen } from '@/features/trainingStatus/cardOrigins'
import { HOLD_MS } from '@/features/trainingStatus/composables/useHoldToLift'
import {
  CARD_ORDER_STORAGE_KEY,
  useCardOrderStore,
} from '@/features/trainingStatus/stores/cardOrder'

function mutation() {
  return { mutate: vi.fn<() => void>(), isPending: ref(false), isError: ref(false) }
}

vi.mock('@/features/trainingStatus/composables/useTrainingStatus', async (importOriginal) => ({
  ...(await importOriginal<object>()),
  useRaceFlagMutation: () => mutation(),
  useEffortFlagMutation: () => mutation(),
  useRunSearchQuery: () => ({ data: ref([]) }),
  useMoveSessionMutation: () => mutation(),
  useMovePending: () => computed(() => false),
}))

const STORED = `endurain:${CARD_ORDER_STORAGE_KEY}`

const RACE = { seconds: 1200, low: 1170, high: 1230, pace: 240 }
const RACES = { '5k': RACE, '10k': RACE, half: RACE, marathon: RACE }
const PACE = { pace: 240, pace_low: 236, pace_high: 244, hr: 170 }
const HALF: SuggestionGoal = {
  kind: 'half',
  day: '2026-12-20',
  days_left: 20,
  phase: 'taper',
  expected_seconds: 5520,
  low_seconds: 5340,
  high_seconds: 5760,
  specific_weeks: 8,
  specific_weeks_left: 0,
  target_seconds: null,
}

/** A status in which every block of every screen has something to show. */
function full() {
  return {
    status: {
      code: 'productive',
      reasons: [],
      confidence: 'high',
      caution: false,
      tone: 'ok',
      long_change: 0.03,
    },
    athlete: { hr_max: 190, hr_max_observed: 196, hr_max_exceeded: true },
    load: {
      days: [],
      previous_weeks: [],
      previous_mean: 300,
      week: 330,
      weekly_km: 40,
      estimated_share_28d: 0,
      long_run_spikes: [
        { activity_id: 'a', day: '2026-11-29', distance: 24_000, previous_longest: 20_000 },
        { activity_id: 'b', day: '2026-11-22', distance: 22_000, previous_longest: 19_000 },
      ],
      spike_rule: { ratio: 0.1, days: 30 },
    },
    intensity: { four_weeks: { share: [0.8, 0.13, 0.07] } },
    balance: {},
    activities: [
      {
        activity_id: 'r1',
        name: 'Morning run',
        day: '2026-12-01',
        minutes: 50,
        distance: 10_000,
        load: 60,
      },
    ],
    recovery: {
      unusual: [],
      tracked: 3,
      hrv: null,
      resting_hr: null,
      sleep: null,
      series: { hrv: [], resting_hr: [], sleep: [], fatigue: [] },
    },
    races: [],
    predictions: {
      races: RACES,
      key_sessions: [],
      history: [],
      reference: null,
      reference_age_days: null,
      reference_fresh: false,
      ignored: [],
      gamma_personal: false,
      marathon: { cost: 0, parts: {} },
      accuracy: { races: 0, too_slow: 0, mean_error: null },
    },
    fitness: {
      verdict: { code: 'stable', weeks: null },
      thresholds: { '30': PACE, '60': PACE },
      threshold_history: [],
      index: [],
      index_hr: 140,
    },
    suggestion: { goal: HALF },
    pause: null,
  }
}

/** A week before this one, with its figures, its review and its target. */
const PAST: FiguredWeek = {
  kind: 'past',
  start: '2026-11-23',
  days: [{ day: '2026-11-24', today: false }],
  block: {},
  figures: { target: 300 } as unknown as FiguredWeek['figures'],
  review: {
    km: { done: 30, planned: 35 },
    sessions: { done: 2, planned: 3 },
    longest_km: null,
  },
}

const VIEWS: Record<Exclude<CardScreen, 'week'>, Component> = {
  overview: TrainingStatusOverviewView,
  load: TrainingStatusLoadView,
  predictions: TrainingStatusPredictionsView,
  fitness: TrainingStatusFitnessView,
}

const ROUTES = ['overview', 'load', 'predictions', 'fitness', 'data', 'activity', 'settings']

let router: Router
const mounted: VueWrapper[] = []

beforeEach(() => {
  localStorage.clear()
  setActivePinia(createPinia())
  router = createRouter({
    history: createMemoryHistory(),
    routes: ROUTES.map((name) => ({
      path: `/${name}/:id?`,
      name: `training-status-${name}`,
      component: { render: () => null },
    })),
  })
  router.addRoute({ path: '/activity/:id', name: 'activity', component: { render: () => null } })
  router.addRoute({ path: '/', component: { render: () => null } })
})

afterEach(() => {
  mounted.splice(0).forEach((w) => w.unmount())
})

const STUBS = {
  TodayCard: true,
  IntensityCard: true,
  RecoverySection: true,
  TimeChart: true,
  WeekChart: true,
  WhyFigures: true,
}

async function screen(name: CardScreen, data: object = full()) {
  const global = {
    plugins: [i18n, router],
    stubs: {
      ...STUBS,
      StatusGate: { setup: () => ({ data }), template: '<div><slot :data="data" /></div>' },
    },
  }
  const page =
    name === 'week'
      ? mount(WeekBody, { props: { week: PAST, suggestion: {} as never }, global })
      : mount(VIEWS[name], { global })
  mounted.push(page)
  await router.isReady()
  await nextTick()
  return page
}

const keys = (page: VueWrapper) =>
  page.findAll('[data-card-key]').map((card) => card.attributes('data-card-key'))

const SCREENS = Object.keys(CARD_ORIGINS) as CardScreen[]

describe('the card lists of the screens', () => {
  it.each(SCREENS)('names each block of %s once', (name) => {
    const list: readonly string[] = CARD_ORIGINS[name]
    expect(list.filter((key, index) => list.indexOf(key) !== index)).toEqual([])
  })

  it('keeps the keys shipped, which the order kept on a device is read by', () => {
    expect(CARD_ORIGINS).toEqual({
      overview: ['today', 'hrMax', 'intensity', 'predictions', 'loadChart'],
      week: ['figures', 'review', 'days', 'load'],
      load: ['tiles', 'spikes', 'chart', 'intensity', 'recent'],
      predictions: ['goal', 'races', 'history', 'competitions', 'keySessions'],
      fitness: ['thresholds', 'thresholdsChart', 'index', 'recovery'],
    })
  })

  it.each(SCREENS)('lays out every block of %s, nothing more, in origin order', async (name) => {
    expect(keys(await screen(name))).toEqual(CARD_ORIGINS[name])
  })
})

describe('the cards of a screen in a kept order', () => {
  it.each(SCREENS)('lays out %s in the order kept on the device', async (name) => {
    const reversed = [...CARD_ORIGINS[name]].reverse()
    localStorage.setItem(STORED, JSON.stringify({ [name]: reversed }))
    setActivePinia(createPinia())
    expect(keys(await screen(name))).toEqual(reversed)
  })

  it.each(SCREENS)('keeps every block of %s a card of its own stack', async (name) => {
    const cards = (await screen(name)).findAll('[data-card-key]')
    expect(cards).toHaveLength(CARD_ORIGINS[name].length)
    const stack = cards[0]!.element.parentElement!
    expect([...stack.children]).toEqual(cards.map((card) => card.element))
  })

  it.each(SCREENS)(
    'keeps the text of the %s stack from selecting under a finger, its fields aside',
    async (name) => {
      const stack = (await screen(name)).get('[data-card-key]').element.parentElement!
      expect([...stack.classList]).toEqual(
        expect.arrayContaining([
          'pointer-coarse:select-none',
          'pointer-coarse:[-webkit-touch-callout:none]',
          'pointer-coarse:[&_:is(input,textarea)]:select-text',
        ]),
      )
    },
  )

  it('keeps the verdict of the predictions first and outside the cards', async () => {
    localStorage.setItem(STORED, JSON.stringify({ predictions: ['keySessions', 'goal'] }))
    setActivePinia(createPinia())
    const page = await screen('predictions')
    const verdict = page.getComponent(VerdictCard).element
    expect(verdict.closest('[data-card-key]')).toBeNull()
    const first = page.get('[data-card-key]').element
    expect(first.getAttribute('data-card-key')).toBe('keySessions')
    expect(verdict.compareDocumentPosition(first) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('keeps the verdict of today first and outside the cards', async () => {
    localStorage.setItem(STORED, JSON.stringify({ overview: ['loadChart', 'predictions'] }))
    setActivePinia(createPinia())
    const page = await screen('overview')
    const label = i18n.global.t('trainingStatus.status.productive.label')
    const verdict = page.findAll('[data-slot="card"]').find((c) => c.text().includes(label))!
    expect(verdict.element.closest('[data-card-key]')).toBeNull()
    expect(page.element.firstElementChild).toBe(verdict.element)
  })

  it('keeps the recovery line before the cards and the data link last on fitness', async () => {
    const order = ['recovery', 'index', 'thresholdsChart', 'thresholds']
    localStorage.setItem(STORED, JSON.stringify({ fitness: order }))
    setActivePinia(createPinia())
    const page = await screen('fitness')
    const children: Element[] = [...(page.element as Element).children]
    expect(children).toHaveLength(4)
    expect(children[0]).toBe(page.getComponent(VerdictCard).element)
    expect(children[1]!.getAttribute('data-test')).toBe('recovery-line')
    expect(children[2]!.firstElementChild!.getAttribute('data-card-key')).toBe('recovery')
    const data = router.resolve({ name: 'training-status-data' }).href
    expect(children[3]!.getAttribute('href')).toBe(data)
  })

  it('shows the same order in two copies of a screen after a card is dropped', async () => {
    const first = await screen('load')
    const second = await screen('load')
    useCardOrderStore().drop('load', 'recent', 'tiles')
    await nextTick()
    const moved = ['recent', 'tiles', 'spikes', 'chart', 'intensity']
    expect(keys(first)).toEqual(moved)
    expect(keys(second)).toEqual(moved)
  })
})

describe('a block with nothing to show', () => {
  it('leaves no element on today', async () => {
    const data = { ...full(), suggestion: null, intensity: null }
    data.athlete.hr_max_exceeded = false
    const page = await screen('overview', data)
    expect(keys(page)).toEqual(['predictions', 'loadChart'])
  })

  it('leaves no element for the long-run alerts when there is none', async () => {
    const data = full()
    data.load.long_run_spikes = []
    const page = await screen('load', data)
    expect(keys(page)).toEqual(['tiles', 'chart', 'intensity', 'recent'])
    expect(page.get('[data-card-key]').element.parentElement!.children).toHaveLength(4)
  })

  it('holds every long-run alert in one block', async () => {
    const page = await screen('load')
    expect(page.get('[data-card-key="spikes"]').findAll('[data-slot="card"]')).toHaveLength(2)
  })
})

describe('a card drawn from large screens only', () => {
  it.each(['intensity', 'loadChart'])('is hidden by its own card: %s', async (key) => {
    const card = (await screen('overview')).get(`[data-card-key="${key}"]`)
    expect(card.attributes('data-slot')).toBe('card')
    expect(card.classes()).toEqual(expect.arrayContaining(['hidden', 'lg:flex']))
    expect(card.classes()).not.toContain('flex')
  })
})

// jsdom draws nothing: every box is empty, so a lift reorders nothing and only the press is played.
describe('a press on a card', () => {
  beforeAll(() => {
    for (const name of ['setPointerCapture', 'releasePointerCapture'] as const) {
      Object.defineProperty(Element.prototype, name, { value: () => {}, configurable: true })
    }
    Object.defineProperty(Element.prototype, 'hasPointerCapture', {
      value: () => false,
      configurable: true,
    })
  })

  beforeEach(() => {
    vi.useFakeTimers()
  })

  afterEach(() => {
    window.dispatchEvent(new PointerEvent('pointercancel', { pointerId: 1 }))
    vi.useRealTimers()
  })

  function press(el: Element, pointerType: string, type = 'pointerdown', x = 200, y = 300) {
    const init = { bubbles: true, isPrimary: true, button: 0, pointerId: 1, pointerType }
    const target = type === 'pointerdown' ? el : window
    target.dispatchEvent(new PointerEvent(type, { ...init, clientX: x, clientY: y }))
  }

  const lifted = (page: VueWrapper) => page.findAll('[data-lifted]').map((el) => el.element)

  it('lifts a card under a finger held still', async () => {
    const page = await screen('load')
    const card = page.get('[data-card-key="recent"] h3').element
    press(card, 'touch')
    vi.advanceTimersByTime(HOLD_MS)
    expect(lifted(page)).toEqual([page.get('[data-card-key="recent"]').element])
  })

  it('never lifts a card under a mouse, held or moved', async () => {
    const page = await screen('load')
    const card = page.get('[data-card-key="recent"] h3').element
    press(card, 'mouse')
    vi.advanceTimersByTime(HOLD_MS * 2)
    press(card, 'mouse', 'pointermove', 200, 360)
    expect(lifted(page)).toEqual([])
  })

  it('never lifts the week card from its list of days', async () => {
    const page = await screen('week')
    press(page.get('[data-card-key="review"] table').element, 'touch')
    vi.advanceTimersByTime(HOLD_MS)
    expect(lifted(page)).toEqual([page.get('[data-card-key="review"]').element])
    press(page.get('[data-card-key="review"]').element, 'touch', 'pointercancel')

    press(page.get('[data-test="day-empty"]').element, 'touch')
    vi.advanceTimersByTime(HOLD_MS)
    expect(lifted(page)).toEqual([])
  })

  it('lifts the max heart rate warning, a link, under a finger held on its text', async () => {
    const page = await screen('overview')
    const card = page.get('[data-card-key="hrMax"]').element
    expect(card.tagName).toBe('A')
    press(card.querySelector('span')!, 'touch')
    vi.advanceTimersByTime(HOLD_MS)
    expect(lifted(page)).toEqual([card])
  })

  it('opens a card leading to a tab on a short tap, not once lifted and let go', async () => {
    const page = await screen('overview')
    const push = vi.spyOn(router, 'push')
    const link = page.get('[data-card-key="predictions"]').element
    expect(link.tagName).toBe('A')

    press(link, 'touch')
    vi.advanceTimersByTime(HOLD_MS)
    expect(lifted(page)).toEqual([link])
    press(link, 'touch', 'pointerup')
    link.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, button: 0 }))
    expect(push).not.toHaveBeenCalled()

    vi.advanceTimersByTime(10)
    press(link, 'touch')
    press(link, 'touch', 'pointerup')
    link.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, button: 0 }))
    expect(push).toHaveBeenCalledTimes(1)
  })
})
