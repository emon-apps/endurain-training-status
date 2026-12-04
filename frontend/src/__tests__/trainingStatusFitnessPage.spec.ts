import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import i18n from '@/i18n'
import TrainingStatusFitnessView from '@/features/trainingStatus/views/TrainingStatusFitnessView.vue'
import { useAuthStore } from '@/features/auth/stores/auth'
import { todayIsoDate } from '@/utils/datetime'

const { apiFetch } = vi.hoisted(() => ({
  apiFetch: vi.fn<(path: string, init?: RequestInit) => Promise<unknown>>(),
}))
vi.mock('@/services/http', async (importOriginal) => ({
  ...(await importOriginal<object>()),
  apiFetch,
}))

const PACE = { pace: 240, pace_low: 236, pace_high: 244, hr: 170 }
const DATA = {
  status: { code: 'productive', reasons: [], caution: false, tone: 'ok' },
  fitness: {
    verdict: { code: 'stable', weeks: null },
    thresholds: { '30': PACE, '60': PACE },
    threshold_history: [],
    index: [],
    index_hr: 140,
  },
  recovery: {
    unusual: [],
    tracked: 3,
    hrv: null,
    resting_hr: null,
    sleep: null,
    series: { hrv: [], resting_hr: [], sleep: [], fatigue: [] },
  },
}

function fitnessPage() {
  const pinia = createPinia()
  setActivePinia(pinia)
  useAuthStore().isAuthenticated = true
  return mount(TrainingStatusFitnessView, {
    global: {
      plugins: [i18n, pinia, [VueQueryPlugin, { queryClient: new QueryClient() }]],
      stubs: {
        StatusGate: { setup: () => ({ data: DATA }), template: '<div><slot :data="data" /></div>' },
        RouterLink: {
          props: { to: { type: Object, required: true } },
          template: '<a :data-to="to.name"><slot /></a>',
        },
        TimeChart: true,
      },
    },
  })
}

describe('the fitness page', () => {
  const t = i18n.global.t
  const day = todayIsoDate()

  beforeEach(() => {
    apiFetch.mockReset()
    apiFetch.mockImplementation(async (path, init) => {
      if (path !== `/training_status/fatigue/${day}`) throw new Error(`unexpected call to ${path}`)
      if (init?.method === 'PUT') return { date: day, rating: 4, version: 4 }
      return { date: day, rating: 2, version: 3 }
    })
  })

  it('holds the recovery section under its anchor', async () => {
    const page = fitnessPage()
    await flushPromises()

    expect(page.find('#recovery').exists(), 'no #recovery section').toBe(true)
    expect(page.get('#recovery h3').text()).toBe(t('trainingStatus.recovery.title'))
  })

  it('sends a fatigue rating at the version the day was read', async () => {
    const page = fitnessPage()
    await flushPromises()

    const levels = page.find('[data-test="fatigue-levels"]')
    expect(levels.exists(), 'no fatigue card on the fitness page').toBe(true)
    await levels.findAll('button')[3]!.trigger('click')
    await flushPromises()

    expect(apiFetch).toHaveBeenCalledWith(`/training_status/fatigue/${day}`, {
      method: 'PUT',
      headers: { 'If-Match': '"3"' },
      body: JSON.stringify({ rating: 4 }),
    })
  })

  it('ends on a link to the data page', async () => {
    const page = fitnessPage()
    await flushPromises()

    const links = page.findAll('a[data-to]')
    const last = links[links.length - 1]
    expect(last?.attributes('data-to')).toBe('training-status-data')
    expect(last?.text()).toBe(t('trainingStatus.nav.data'))
  })
})
