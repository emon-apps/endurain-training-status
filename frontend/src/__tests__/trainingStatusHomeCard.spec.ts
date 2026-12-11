import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { type Component, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import type { SuggestedDay, Suggestion, TrainingStatus } from '@/features/trainingStatus/types'

import i18n from '@/i18n'
import HomeTodayCard from '@/features/trainingStatus/components/HomeTodayCard.vue'
import TodayCard from '@/features/trainingStatus/components/TodayCard.vue'
import { formatDay } from '@/features/trainingStatus/utils/format'

const data = ref<TrainingStatus | undefined>()
const isPending = ref(false)
const isError = ref(false)

function mutation() {
  return { mutate: vi.fn<() => void>(), isPending: ref(false), isError: ref(false) }
}

vi.mock('@/features/trainingStatus/composables/useTrainingStatus', async (importOriginal) => ({
  ...(await importOriginal<
    typeof import('@/features/trainingStatus/composables/useTrainingStatus')
  >()),
  useTrainingStatusQuery: () => ({ data, isPending, isError, refetch: vi.fn<() => void>() }),
  useStartPauseMutation: () => mutation(),
  useEndPauseMutation: () => mutation(),
}))

const TODAY = '2026-12-01'
const YESTERDAY = '2026-11-30'
// local wall clock, so the device's date is TODAY whatever the zone of the run
const NOW = new Date(`${TODAY}T10:00`)

function planned(fields: Partial<SuggestedDay> = {}): SuggestedDay {
  return {
    day: TODAY,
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

function suggestion(fields: Partial<Suggestion> = {}): Suggestion {
  return {
    day: TODAY,
    signals: [],
    held: [],
    week: { start: '2026-11-30', done_days: [], block: 'threshold', block_week: 2 },
    days: [planned()],
    done_today: null,
    paces: { threshold: 250, vo2max_slow: 214, vo2max_fast: 205, easy: 330 },
    moves: [],
    strength: { sessions: [] },
    ...fields,
  } as Suggestion
}

function response(fields: Partial<TrainingStatus> = {}): TrainingStatus {
  return {
    generated_at: NOW.toISOString(),
    activities_pending: 0,
    status: { code: 'building', tone: 'ok', confidence: 'high', reasons: [] },
    load: { week: 300, previous_weeks: [], previous_mean: 280 },
    suggestion: suggestion(),
    ...fields,
  } as unknown as TrainingStatus
}

function makeRouter() {
  const stub = { render: () => null }
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', name: 'home', component: stub },
      { path: '/training-status', name: 'training-status', component: stub },
      ...['session', 'week', 'settings'].map((name) => ({
        path: `/training-status/${name}`,
        name: `training-status-${name}`,
        component: stub,
      })),
      { path: '/training-status/activity/:id', name: 'training-status-activity', component: stub },
      {
        path: '/training-status/strength/:slot',
        name: 'training-status-strength',
        component: stub,
      },
    ],
  })
}

let wrappers: ReturnType<typeof mount>[] = []

async function mountOn(component: Component, props = {}) {
  const router = makeRouter()
  await router.push('/')
  const wrapper = mount(component, { props, global: { plugins: [i18n, router] } })
  wrappers.push(wrapper)
  await flushPromises()
  return wrapper
}

const home = () => mountOn(HomeTodayCard)
const t = (key: string, named: Record<string, unknown> = {}) => i18n.global.t(key, named)

beforeEach(() => {
  setActivePinia(createPinia())
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(NOW)
})

afterEach(() => {
  vi.useRealTimers()
  for (const w of wrappers) w.unmount()
  wrappers = []
  data.value = undefined
  isPending.value = false
  isError.value = false
})

/** The lines the home card gives for today's run, as shown. */
function sessionLines(wrapper: ReturnType<typeof mount>): string[] {
  const lines = wrapper.find('[data-test="home-today-session"]').findAll('*')
  return lines.map((n) => n.text())
}

describe('the training status card of the home page', () => {
  it('shows the title, the verdict and the run of the day', async () => {
    data.value = response()
    const card = await home()

    expect(card.text()).toContain(t('nav.trainingStatus'))
    expect(card.text()).toContain(t('trainingStatus.status.building.label'))
    expect(card.text()).toContain(t('trainingStatus.today.titles.easy'))
    expect(card.text()).not.toContain(t('trainingStatus.status.building.description'))
  })

  it('is one link to the training status page, with no button', async () => {
    data.value = response()
    const card = await home()

    const links = card.findAll('a')
    expect(links).toHaveLength(1)
    expect(links[0]!.attributes('href')).toBe('/training-status')
    expect(card.findAll('button')).toHaveLength(0)
  })

  it.each([
    ['without a load', () => response({ load: null } as unknown as Partial<TrainingStatus>)],
    ['without a suggestion', () => response({ suggestion: null })],
    ['without a day', () => response({ suggestion: suggestion({ days: [] }) })],
  ])('is not drawn %s', async (_, make) => {
    data.value = make()
    const card = await home()

    expect(card.html()).toBe('<!--v-if-->')
  })

  it('is drawn when there is not enough data yet but a plan already', async () => {
    data.value = response({
      status: { code: 'insufficient_data', tone: 'ok', confidence: 'low', reasons: [] },
    } as unknown as Partial<TrainingStatus>)
    const card = await home()

    expect(card.text()).toContain(t('trainingStatus.status.insufficient_data.label'))
  })

  it('is not drawn while loading', async () => {
    isPending.value = true
    const card = await home()

    expect(card.html()).toBe('<!--v-if-->')
  })

  it('is not drawn when the answer failed, even with an older one kept', async () => {
    data.value = response()
    isError.value = true
    const card = await home()

    expect(card.html()).toBe('<!--v-if-->')
  })

  it('says of a break what the today card says, and nothing more', async () => {
    const pause = { id: 'p', first_day: '2026-11-20', last_day: null }
    const s = suggestion({ days: [planned({ kind: 'pause', minutes: 0, km: 0, load: 0 })] })
    data.value = response({ suggestion: s, pause } as unknown as Partial<TrainingStatus>)
    const card = await home()
    const today = await mountOn(TodayCard, { suggestion: s, pause })

    expect(sessionLines(card)).toEqual([today.find('.text-card-heading').text()])
    expect(card.text()).not.toContain(
      t('trainingStatus.today.pause.since', { day: formatDay(pause.first_day, 'en') }),
    )
  })

  it('says of a day already run what the today card says, without what was planned', async () => {
    const s = suggestion({
      days: [planned({ is_done: true })],
      done_today: { load: 50, minutes: 42, km: 7.4, hard: false, activity_id: 'a' },
    } as Partial<Suggestion>)
    data.value = response({ suggestion: s })
    const card = await home()
    const today = await mountOn(TodayCard, { suggestion: s })

    expect(sessionLines(card)).toEqual([today.find('.text-card-heading').text()])
    expect(card.text()).not.toContain(
      t('trainingStatus.today.planned', { title: t('trainingStatus.today.titles.easy') }),
    )
  })

  it('gives a rest day its title and no empty line of figures', async () => {
    const s = suggestion({ days: [planned({ kind: 'rest', minutes: 0, km: 0, load: 0 })] })
    data.value = response({ suggestion: s })
    const card = await home()

    expect(sessionLines(card)).toEqual([t('trainingStatus.today.titles.rest')])
  })

  it('gives a run its title, then its figures', async () => {
    data.value = response()
    const card = await home()
    const today = await mountOn(TodayCard, { suggestion: data.value!.suggestion! })

    const lines = sessionLines(card)
    expect(lines).toHaveLength(2)
    expect(lines[0]).toBe(t('trainingStatus.today.titles.easy'))
    expect(today.text()).toContain(lines[1])
    expect(lines[1]).toContain('40')
  })

  it('is not drawn when the stored answer was computed on an earlier day', async () => {
    data.value = response({
      generated_at: new Date(`${YESTERDAY}T21:00`).toISOString(),
      suggestion: suggestion({ day: YESTERDAY, days: [planned({ day: YESTERDAY })] }),
    })
    const card = await home()

    expect(card.html()).toBe('<!--v-if-->')
  })

  it('is drawn when a fresh answer comes from a server still on the day before', async () => {
    data.value = response({
      suggestion: suggestion({ day: YESTERDAY, days: [planned({ day: YESTERDAY })] }),
    })
    const card = await home()

    expect(card.text()).toContain(t('trainingStatus.today.titles.easy'))
  })
})
