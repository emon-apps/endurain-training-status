import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import i18n, { loadLocaleMessages } from '@/i18n'
import StatTile from '@/features/trainingStatus/components/StatTile.vue'
import TimeChart from '@/features/trainingStatus/components/TimeChart.vue'
import VerdictCard from '@/features/trainingStatus/components/VerdictCard.vue'
import TrainingStatusFitnessView from '@/features/trainingStatus/views/TrainingStatusFitnessView.vue'
import { useAuthStore } from '@/features/auth/stores/auth'
import { toTime } from '@/features/trainingStatus/utils/format'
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

class NoResize {
  observe() {}
  disconnect() {}
}

function fitnessPage(data: object = DATA, { drawCharts = false } = {}) {
  const pinia = createPinia()
  setActivePinia(pinia)
  useAuthStore().isAuthenticated = true
  return mount(TrainingStatusFitnessView, {
    global: {
      plugins: [i18n, pinia, [VueQueryPlugin, { queryClient: new QueryClient() }]],
      stubs: {
        StatusGate: { setup: () => ({ data }), template: '<div><slot :data="data" /></div>' },
        RouterLink: {
          props: { to: { type: Object, required: true }, replace: Boolean },
          template:
            '<a :data-to="to.name" :data-hash="to.hash" :data-replace="replace"><slot /></a>',
        },
        ...(drawCharts ? {} : { TimeChart: true }),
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

  it('chooses the period of the thresholds chart with tabs', async () => {
    const point = (days: number) => ({
      day: new Date(Date.now() - days * 86_400_000).toISOString().slice(0, 10),
      '30': 240,
      '60': 250,
      '60_low': 245,
      '60_high': 255,
    })
    const history = [point(500), point(100)]
    const page = fitnessPage({ ...DATA, fitness: { ...DATA.fitness, threshold_history: history } })
    await flushPromises()
    const title = t('trainingStatus.fitness.thresholdsChart')
    const chart = () => page.findAllComponents(TimeChart).find((c) => c.props('label') === title)!
    const group = page.get('[role="tablist"]')
    expect(group.attributes('aria-label')).toBe(t('trainingStatus.range.label'))
    expect(page.find('select').exists()).toBe(false)
    expect(group.findAll('[role="tab"]').map((tab) => tab.text())).toEqual(['1 yr', '2 yr', 'All'])
    expect(chart().props('times')).toHaveLength(2)

    await group.get('[role="tab"][aria-label="1 year"]').trigger('mousedown', { button: 0 })
    await flushPromises()

    expect(chart().props('times')).toHaveLength(1)
  })

  it('says the recovery right under the level, as a link to its section', async () => {
    const page = fitnessPage()
    await flushPromises()

    const line = page.find('[data-test="recovery-line"]')
    expect(line.exists(), 'no recovery line on the fitness page').toBe(true)
    expect(line.attributes('data-to')).toBe('training-status-fitness')
    expect(line.attributes('data-hash')).toBe('#recovery')
    expect(line.attributes('data-replace'), 'the jump stacks the history').toBe('true')
    expect(line.text()).toContain(t('trainingStatus.overview.recovery'))
    expect(line.text()).toContain(t('trainingStatus.recovery.allNormal'))
    const threshold = page.get('[data-test="threshold"]').element
    expect(
      line.element.compareDocumentPosition(threshold) & Node.DOCUMENT_POSITION_FOLLOWING,
      'the recovery line does not come before the thresholds',
    ).toBeTruthy()
  })

  it.each([
    [['hrv', 'sleep'], 3, () => t('trainingStatus.recovery.someOff', 2)],
    [['hrv'], 3, () => t('trainingStatus.recovery.someOff', 1)],
  ])('says %j of %i nights as the tile of today does', async (unusual, tracked, text) => {
    const page = fitnessPage({ ...DATA, recovery: { ...DATA.recovery, unusual, tracked } })
    await flushPromises()

    const line = page.get('[data-test="recovery-line"]')
    expect(line.text()).toContain(text())
    expect(line.text()).not.toContain('–')
  })

  it('says nights are missing on the recovery line, where the tile shows a dash', async () => {
    const page = fitnessPage({ ...DATA, recovery: { ...DATA.recovery, tracked: 0 } })
    await flushPromises()

    const line = page.get('[data-test="recovery-line"]')
    expect(line.text()).toContain(t('trainingStatus.recovery.missing'))
    expect(line.text()).not.toContain('–')
  })

  it('keeps the named marker in the recovery verdict when only one is off', async () => {
    const page = fitnessPage({ ...DATA, recovery: { ...DATA.recovery, unusual: ['hrv'] } })
    await flushPromises()

    expect(page.get('#recovery').text()).toContain(t('trainingStatus.recovery.off.hrv'))
    expect(page.get('#recovery').text()).not.toContain(t('trainingStatus.recovery.someOff', 1))
  })

  it('gives the aerobic base pace one card: title, value, runs and chart', async () => {
    const index = [
      { day: '2026-10-01', pace: 330, pace_low: 325, pace_high: 335, runs: 9 },
      { day: '2026-11-01', pace: 320, pace_low: 315, pace_high: 325, runs: 12 },
    ]
    const page = fitnessPage({ ...DATA, fitness: { ...DATA.fitness, index } })
    await flushPromises()

    const headings = page.findAll('.text-section-heading')
    const above = headings.filter((h) => !h.element.closest('#recovery')).map((h) => h.text())
    expect(above, 'a section heading above the card').toEqual([])
    const title = t('trainingStatus.fitness.chartTitle', { hr: 140 })
    const cards = page.findAll('[data-slot="card"]').filter((c) => c.text().includes(title))
    expect(cards, 'the aerobic base pace is not in one card').toHaveLength(1)
    const card = cards[0]!
    expect(card.text()).toContain('5:20')
    expect(card.text()).toContain('12 runs measured in 6 weeks')
    expect(card.findComponent(TimeChart).exists(), 'no chart in the card').toBe(true)
  })

  it('shows one value and no chart from a single point', async () => {
    const index = [{ day: '2026-11-01', pace: 320, pace_low: 315, pace_high: 325, runs: 12 }]
    const page = fitnessPage({ ...DATA, fitness: { ...DATA.fitness, index } })
    await flushPromises()

    const title = t('trainingStatus.fitness.chartTitle', { hr: 140 })
    const card = page.findAll('[data-slot="card"]').find((c) => c.text().includes(title))!
    expect(card.text()).toContain('5:20')
    expect(card.text()).toContain('12 runs measured in 6 weeks')
    expect(card.findComponent(TimeChart).exists()).toBe(false)
    expect(page.text()).not.toContain(t('trainingStatus.fitness.noIndex'))
  })

  it('says once that the aerobic base pace needs easy runs, with no value', async () => {
    const page = fitnessPage()
    await flushPromises()

    const noIndex = t('trainingStatus.fitness.noIndex')
    expect(page.text().split(noIndex)).toHaveLength(2)
    const title = t('trainingStatus.fitness.chartTitle', { hr: 140 })
    const card = page.findAll('[data-slot="card"]').find((c) => c.text().includes(title))!
    expect(card.text()).not.toContain('–')
  })

  function paceCard(page: ReturnType<typeof fitnessPage>) {
    const title = t('trainingStatus.fitness.chartTitle', { hr: 140 })
    return page.findAll('[data-slot="card"]').find((c) => c.text().includes(title))!
  }

  describe('the line under the aerobic base pace', () => {
    afterEach(() => {
      i18n.global.locale.value = 'en'
    })

    it.each([
      ['en', 0, '0 runs measured in 6 weeks'],
      ['en', 1, '1 run measured in 6 weeks'],
      ['en', 5, '5 runs measured in 6 weeks'],
      ['fr', 0, '0 sortie mesurée en 6 semaines'],
      ['fr', 1, '1 sortie mesurée en 6 semaines'],
      ['fr', 5, '5 sorties mesurées en 6 semaines'],
    ])('in %s, counts %i runs', async (locale, runs, line) => {
      await loadLocaleMessages(locale as 'fr')
      i18n.global.locale.value = locale as 'en'
      const index = [{ day: '2026-11-01', pace: 320, pace_low: 315, pace_high: 325, runs }]
      const page = fitnessPage({ ...DATA, fitness: { ...DATA.fitness, index } })
      await flushPromises()

      expect(paceCard(page).text()).toContain(line)
    })
  })

  it('says the aerobic base pace has ended, with no value but its chart', async () => {
    const index = [
      { day: '2026-06-01', pace: 330, pace_low: 325, pace_high: 335, runs: 9 },
      { day: '2026-06-08', pace: 320, pace_low: 315, pace_high: 325, runs: 12 },
    ]
    const fitness = { ...DATA.fitness, index, index_ended: true }
    const page = fitnessPage({ ...DATA, fitness })
    await flushPromises()

    const noIndex = t('trainingStatus.fitness.noIndex')
    expect(page.text().split(noIndex)).toHaveLength(2)
    const card = paceCard(page)
    expect(card.text()).not.toContain('5:20')
    expect(card.text()).not.toContain('runs measured')
    expect(card.text()).not.toContain('–')
    expect(card.findComponent(TimeChart).exists(), 'no chart in the card').toBe(true)
  })

  it('shows the last value when the answer does not say whether the pace has ended', async () => {
    const index = [
      { day: '2026-10-01', pace: 330, pace_low: 325, pace_high: 335, runs: 9 },
      { day: '2026-11-01', pace: 320, pace_low: 315, pace_high: 325, runs: 12 },
    ]
    const page = fitnessPage({ ...DATA, fitness: { ...DATA.fitness, index } })
    await flushPromises()

    expect(paceCard(page).text()).toContain('5:20')
    expect(page.text()).not.toContain(t('trainingStatus.fitness.noIndex'))
  })

  describe('the aerobic base pace chart', () => {
    const tz = process.env.TZ
    beforeEach(() => vi.stubGlobal('ResizeObserver', NoResize))
    afterEach(() => {
      vi.unstubAllGlobals()
      process.env.TZ = tz
    })

    async function drawnStarts(days: string[]) {
      const index = days.map((day) => ({ day, pace: 320, pace_low: 315, pace_high: 325, runs: 9 }))
      const fitness = { ...DATA.fitness, index }
      const page = fitnessPage({ ...DATA, fitness }, { drawCharts: true })
      await flushPromises()
      const title = t('trainingStatus.fitness.chartTitle', { hr: 140 })
      const svg = page.get(`svg[aria-label="${title}"]`)
      const starts = (selector: string) => svg.get(selector).attributes('d')!.split('M').length - 1
      return { line: starts('path[fill="none"]'), band: starts('path[fill-opacity="0.14"]') }
    }

    it('breaks the line and the band across two weeks without a point', async () => {
      const starts = await drawnStarts(['2026-09-01', '2026-09-08', '2026-09-22', '2026-09-29'])

      expect(starts).toEqual({ line: 2, band: 2 })
    })

    it('keeps one line and one band across a week and an hour', async () => {
      process.env.TZ = 'Europe/Paris'
      const days = ['2026-10-15', '2026-10-22', '2026-10-29']
      expect(toTime(days[2]!) - toTime(days[1]!), 'no clock change between the points').toBe(
        (7 * 24 + 1) * 3_600_000,
      )
      const starts = await drawnStarts(days)

      expect(starts).toEqual({ line: 1, band: 1 })
    })
  })

  function levelVerdict(page: ReturnType<typeof fitnessPage>) {
    const cards = page
      .findAllComponents(VerdictCard)
      .filter((card) => !card.element.closest('#recovery'))
    expect(cards, 'not one level verdict').toHaveLength(1)
    return cards[0]!
  }

  it('leaves the one-hour pace and its range to the tile under the level verdict', async () => {
    const page = fitnessPage()
    await flushPromises()

    const text = levelVerdict(page).text()
    expect(text).toContain(t('trainingStatus.fitness.verdictLine.stable'))
    for (const pace of ['4:00', '3:56', '4:04']) expect(text).not.toContain(pace)
    expect(page.get('[data-test="pace"]').text()).toContain('4:00')
  })

  it('says an uncertain level in one sentence', async () => {
    const fitness = { ...DATA.fitness, verdict: { code: 'uncertain', weeks: null } }
    const page = fitnessPage({ ...DATA, fitness })
    await flushPromises()

    const text = levelVerdict(page).text()
    expect(text).toContain('Without a recent reference time, the range widens.')
    expect(text).not.toContain('narrow')
  })

  it('says missing nights once, without the three marker tiles', async () => {
    const page = fitnessPage({ ...DATA, recovery: { ...DATA.recovery, tracked: 0 } })
    await flushPromises()

    const recovery = page.get('#recovery')
    expect(recovery.text().split(t('trainingStatus.recovery.missing'))).toHaveLength(2)
    expect(recovery.findAllComponents(StatTile)).toHaveLength(0)
  })

  it('keeps the three marker tiles, hints included, from the first night', async () => {
    const page = fitnessPage()
    await flushPromises()

    const tiles = page.get('#recovery').findAllComponents(StatTile)
    expect(tiles).toHaveLength(3)
    for (const tile of tiles) expect(tile.text()).toContain(t('trainingStatus.recovery.missing'))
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
