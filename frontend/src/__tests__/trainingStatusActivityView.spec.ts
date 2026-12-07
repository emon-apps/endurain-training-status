import { beforeEach, describe, expect, it, vi } from 'vitest'

import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { ref } from 'vue'

import type { ActivityDetail } from '@/features/trainingStatus/types'

import i18n from '@/i18n'
import { HttpError, apiFetch } from '@/services/http'
import { formatShortDuration } from '@/features/trainingStatus/utils/format'
import TrainingStatusActivityView from '@/features/trainingStatus/views/TrainingStatusActivityView.vue'

vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { id: 'a1' } }),
  useRouter: () => ({ push: vi.fn<(to: unknown) => Promise<void>>(), back: vi.fn<() => void>() }),
  RouterLink: { template: '<a><slot /></a>' },
}))
vi.mock('@/services/http', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/services/http')>()),
  apiFetch: vi.fn<typeof apiFetch>(),
}))
vi.mock('pinia', async (importOriginal) => ({
  ...(await importOriginal<typeof import('pinia')>()),
  storeToRefs: () => ({ isAuthenticated: ref(true) }),
}))
vi.mock('@/features/auth/stores/auth', () => ({ useAuthStore: () => ({}) }))

function detailReads() {
  return vi
    .mocked(apiFetch)
    .mock.calls.filter(([path]) => path === '/training_status/activities/a1')
}

function detail(overrides: Partial<ActivityDetail>): ActivityDetail {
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
    critical_pace: 270,
    fast_min_seconds: 20,
    bouts: [],
    ...overrides,
  }
}

const BOUT = {
  start: 600,
  seconds: 60,
  mean_speed: 4.5,
  max_speed: 5,
  metres: 270,
  cadence: 180,
  max_hr: 170,
}

async function mountWith(activity: ActivityDetail) {
  vi.mocked(apiFetch).mockResolvedValue(activity)
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = mount(TrainingStatusActivityView, {
    global: { plugins: [i18n, [VueQueryPlugin, { queryClient }]] },
  })
  await flushPromises()
  return wrapper
}

function hasFastTile(wrapper: Awaited<ReturnType<typeof mountWith>>): boolean {
  const label = i18n.global.t('trainingStatus.activity.fast')
  return wrapper.findAll('span').some((span) => span.text() === label)
}

const boutsTitle = () => i18n.global.t('trainingStatus.activity.boutsTitle')
const flagsTitle = () => i18n.global.t('trainingStatus.activity.flagsTitle')
const openLabel = () => i18n.global.t('trainingStatus.activity.open')
const confirmLabel = () => i18n.global.t('trainingStatus.predictions.confirm')
const unconfirmLabel = () => i18n.global.t('trainingStatus.predictions.unconfirm')
const raceLabel = () => i18n.global.t('trainingStatus.data.race')
const loadLabel = () => i18n.global.t('trainingStatus.activity.load')
const fastLabel = () => i18n.global.t('trainingStatus.activity.fast')

function dateLine(wrapper: Awaited<ReturnType<typeof mountWith>>) {
  return wrapper.get('header p')
}

describe('the training status page of one activity', () => {
  beforeEach(() => {
    vi.mocked(apiFetch).mockReset()
    setActivePinia(createPinia())
  })

  it('offers to try again when the activity cannot be read, and reads it again', async () => {
    vi.mocked(apiFetch).mockRejectedValue(new HttpError(500, 'Internal Server Error'))
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const wrapper = mount(TrainingStatusActivityView, {
      global: { plugins: [i18n, [VueQueryPlugin, { queryClient }]] },
    })
    await flushPromises()
    expect(detailReads()).toHaveLength(1)

    const retry = wrapper
      .findAll('button')
      .find((button) => button.text() === i18n.global.t('trainingStatus.error.retry'))
    expect(retry, 'no retry action in the error state').toBeDefined()
    await retry!.trigger('click')
    await flushPromises()

    expect(detailReads()).toHaveLength(2)
  })

  it('names a load assumed from the duration under the load', async () => {
    const wrapper = await mountWith(detail({ method: 'assumed', sport: 'swimming', distance: 0 }))
    expect(wrapper.text()).toContain('From duration alone')
    expect(wrapper.text()).not.toContain('trainingStatus.data.methods')
  })

  it('shows neither the fast tile nor the fast stretches outside running', async () => {
    const wrapper = await mountWith(detail({ sport: 'strength', distance: 0, bouts: [BOUT] }))
    expect(wrapper.text()).toContain(i18n.global.t('trainingStatus.activity.load'))
    expect(hasFastTile(wrapper)).toBe(false)
    expect(wrapper.text()).not.toContain(boutsTitle())
  })

  it('keeps the fast tile of a run without fast stretches but no stretches card', async () => {
    const wrapper = await mountWith(detail({ bouts: [] }))
    expect(hasFastTile(wrapper)).toBe(true)
    expect(wrapper.text()).not.toContain(boutsTitle())
  })

  it('shows no set-aside card when nothing was set aside', async () => {
    const wrapper = await mountWith(detail({ bouts: [BOUT], fast_seconds: 60 }))
    expect(wrapper.text()).toContain(boutsTitle())
    expect(wrapper.text()).not.toContain(flagsTitle())
  })

  it('draws the fast stretches on a band as long as the run, above the whole table', async () => {
    const wrapper = await mountWith(
      detail({
        minutes: 10,
        bouts: [
          { ...BOUT, start: 60, seconds: 30 },
          { ...BOUT, start: 300, seconds: 240 },
        ],
      }),
    )
    const band = wrapper.get('[role="img"][aria-label="2 fast stretches"]')
    const blocks = band.findAll('div').map((block) => (block.element as HTMLElement).style)
    expect(blocks.map((style) => [style.left, style.width])).toEqual([
      ['10%', '5%'],
      ['50%', '40%'],
    ])
    expect(wrapper.findAll('tbody tr')).toHaveLength(2)
    const html = wrapper.html()
    expect(html.indexOf('role="img"')).toBeLessThan(html.indexOf('<table'))
  })

  it('keeps a fast stretch running past the end of the run inside the band', async () => {
    const wrapper = await mountWith(
      detail({
        minutes: 10,
        bouts: [
          { ...BOUT, start: 540, seconds: 120 },
          { ...BOUT, start: 660, seconds: 30 },
        ],
      }),
    )
    const band = wrapper.get('[role="img"][aria-label="2 fast stretches"]')
    const blocks = band.findAll('div').map((block) => (block.element as HTMLElement).style)
    expect(blocks.map((style) => [style.left, style.width])).toEqual([
      ['90%', '10%'],
      ['100%', '0%'],
    ])
  })

  it('names a band of one fast stretch in the singular', async () => {
    const wrapper = await mountWith(detail({ minutes: 10, bouts: [BOUT] }))
    expect(wrapper.find('[role="img"][aria-label="1 fast stretch"]').exists()).toBe(true)
  })

  it('shows what was set aside before the fast stretches', async () => {
    const wrapper = await mountWith(
      detail({
        bouts: [BOUT],
        fast_seconds: 60,
        flags: [{ channel: 'hr', name: 'spike', seconds: 30 }],
      }),
    )
    const text = wrapper.text()
    expect(text).toContain(
      i18n.global.t('trainingStatus.data.flags.hr.spike', { time: formatShortDuration(30) }),
    )
    expect(text).toContain(flagsTitle())
    expect(text.indexOf(flagsTitle())).toBeLessThan(text.indexOf(boutsTitle()))
  })

  it('puts the link to the activity under the date line, ahead of the tiles', async () => {
    const wrapper = await mountWith(detail({}))
    expect(dateLine(wrapper).text()).not.toContain(openLabel())
    const link = wrapper.findAll('a').find((a) => a.text() === openLabel())
    expect(link, 'no link to the activity').toBeDefined()
    const text = wrapper.text()
    expect(text.indexOf(openLabel())).toBeGreaterThan(text.indexOf(dateLine(wrapper).text()))
    expect(text.indexOf(openLabel())).toBeLessThan(text.indexOf(loadLabel()))
  })

  it('offers to mark a run as a race after its fast stretches', async () => {
    const wrapper = await mountWith(detail({ bouts: [BOUT], fast_seconds: 60 }))
    const text = wrapper.text()
    expect(text).toContain(confirmLabel())
    expect(text.indexOf(confirmLabel())).toBeGreaterThan(text.indexOf(boutsTitle()))
  })

  it('offers to mark a run without fast stretches as a race after its tiles', async () => {
    const wrapper = await mountWith(detail({ bouts: [] }))
    const text = wrapper.text()
    expect(text).toContain(confirmLabel())
    expect(text.indexOf(confirmLabel())).toBeGreaterThan(text.indexOf(fastLabel()))
  })

  it('offers to remove the confirmation of a confirmed race last', async () => {
    const wrapper = await mountWith(
      detail({ race: true, is_race: true, bouts: [BOUT], fast_seconds: 60 }),
    )
    const text = wrapper.text()
    expect(text).not.toContain(confirmLabel())
    expect(text.indexOf(unconfirmLabel())).toBeGreaterThan(text.indexOf(boutsTitle()))
  })

  it('offers no race button outside running', async () => {
    const wrapper = await mountWith(detail({ sport: 'strength', distance: 0 }))
    expect(wrapper.text()).not.toContain(confirmLabel())
    expect(wrapper.text()).not.toContain(unconfirmLabel())
  })

  it('names a race on the date line', async () => {
    const wrapper = await mountWith(detail({ race: true }))
    expect(
      dateLine(wrapper)
        .findAll('span')
        .some((span) => span.text() === raceLabel()),
    ).toBe(true)
  })

  it('does not name a plain run a race', async () => {
    const wrapper = await mountWith(detail({ race: false }))
    expect(wrapper.findAll('span').some((span) => span.text() === raceLabel())).toBe(false)
  })
})
