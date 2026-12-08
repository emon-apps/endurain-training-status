import { beforeEach, describe, expect, it, vi } from 'vitest'

import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { ref } from 'vue'

import type { ActivityDetail, HeldSession } from '@/features/trainingStatus/types'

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

/** The VO2max session of 2026-12-04 as it was proposed and as it was run. */
function held(overrides: Partial<HeldSession> = {}): HeldSession {
  return {
    planned: {
      day: '2026-12-04',
      is_done: true,
      kind: 'quality',
      minutes: 47,
      load: 80,
      optional: false,
      distance_km: null,
      km: 9,
      reasons: [],
      session: {
        type: 'vo2max',
        main: true,
        reps: 6,
        rep_seconds: 120,
        recovery_seconds: 120,
        pace_slow: 208.0,
        pace_fast: 200.5,
        warmup_seconds: 780,
        cooldown_seconds: 600,
        seconds: 2820,
      },
    },
    warmup_seconds: 780,
    cooldown_seconds: 441,
    repetitions: [
      { seconds: 120, metres: 585, max_bpm: 169 },
      { seconds: 120, metres: 600, max_bpm: 175 },
      { seconds: 120, metres: 603, max_bpm: 177 },
      { seconds: 120, metres: 588, max_bpm: 176 },
      { seconds: 120, metres: 585, max_bpm: 177 },
      { seconds: 120, metres: 569, max_bpm: 177 },
    ],
    // 119.6 s and 120.4 s are the same second: one duration, not a range.
    recoveries: [
      { seconds: 120, metres: 448 },
      { seconds: 119.6, metres: 400 },
      { seconds: 120, metres: 370 },
      { seconds: 120.4, metres: 420 },
      { seconds: 120, metres: 390 },
    ],
    ...overrides,
  }
}

function hills(): HeldSession {
  const base = held()
  return {
    ...base,
    planned: {
      ...base.planned,
      session: {
        ...base.planned.session!,
        type: 'hills',
        reps: 8,
        rep_seconds: 45,
        recovery_seconds: 90,
        pace_slow: null,
        pace_fast: null,
      },
    },
    repetitions: base.repetitions.map((rep) => ({ ...rep, seconds: 45, metres: 200 })),
    recoveries: base.recoveries.map((r) => ({ ...r, seconds: 90, metres: 180 })),
  }
}

type Wrapper = Awaited<ReturnType<typeof mountWith>>

const plain = (text: string) => text.replace(/ /g, ' ').replace(/\s+/g, ' ').trim()

function heldCard(wrapper: Wrapper) {
  return wrapper.find('[data-test="held-session"]')
}

/** Rows of a table of the card, each the text of its header and cells. */
function rows(wrapper: Wrapper, table: number): string[][] {
  const tables = heldCard(wrapper).findAll('table')
  return tables[table]!.findAll('tr').map((tr) => tr.findAll('th, td').map((c) => plain(c.text())))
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

  it('sets the proposed session beside what was run', async () => {
    const wrapper = await mountWith(detail({ session: held() }))
    const card = heldCard(wrapper)
    expect(card.exists(), 'no session card').toBe(true)
    expect(plain(card.get('h3').text())).toBe('Planned: VO2max: 6 × 2 min')
    expect(plain(card.text())).toContain('Between 3:28 /km and 3:21 /km')
    expect(rows(wrapper, 0)).toEqual([
      ['', 'Planned', 'Run'],
      ['Warm-up', '13 min', '13 min 00'],
      ['Recovery', '2 min', '2 min 00 · 4:28 to 5:24 /km'],
      ['Cool-down', '10 min', '7 min 21'],
    ])
    expect(rows(wrapper, 1)).toEqual([
      ['Rep', 'Duration', 'Average pace', 'Max HR'],
      ['1', '2 min 00', '3:25', '169'],
      ['2', '2 min 00', '3:20', '175'],
      ['3', '2 min 00', '3:19', '177'],
      ['4', '2 min 00', '3:24', '176'],
      ['5', '2 min 00', '3:25', '177'],
      ['6', '2 min 00', '3:31', '177'],
    ])
  })

  it('hides no column of the session behind a breakpoint', async () => {
    const wrapper = await mountWith(detail({ session: held() }))
    const card = heldCard(wrapper)
    const classes = [card, ...card.findAll('*')].flatMap((el) => el.classes())
    expect(classes.length).toBeGreaterThan(0)
    const hiding = /^(hidden|invisible|sr-only)$|^(max-)?(sm|md|lg|xl|2xl):|^overflow-|subgrid/
    expect(classes.filter((c) => hiding.test(c))).toEqual([])
  })

  it('names neither a pace target nor paces on a hill session', async () => {
    const wrapper = await mountWith(detail({ session: hills() }))
    expect(plain(heldCard(wrapper).get('h3').text())).toBe('Planned: Hills: 8 × 45 s')
    expect(plain(heldCard(wrapper).text())).not.toContain('/km')
    expect(rows(wrapper, 0)[2]).toEqual(['Recovery', '1 min 30', '1 min 30'])
    expect(rows(wrapper, 1)[0]).toEqual(['Rep', 'Duration', 'Max HR'])
    expect(rows(wrapper, 1)[1]).toEqual(['1', '45 s', '169'])
  })

  it('leaves out the heart rate column when no repetition has one', async () => {
    const session = held()
    const wrapper = await mountWith(
      detail({
        session: {
          ...session,
          repetitions: session.repetitions.map((rep) => ({ ...rep, max_bpm: null })),
        },
      }),
    )
    expect(rows(wrapper, 1)[0]).toEqual(['Rep', 'Duration', 'Average pace'])
    expect(rows(wrapper, 1)[1]).toEqual(['1', '2 min 00', '3:25'])
  })

  it('leaves out the recovery of a single repetition', async () => {
    const session = held()
    const wrapper = await mountWith(
      detail({
        session: { ...session, repetitions: session.repetitions.slice(0, 1), recoveries: [] },
      }),
    )
    expect(rows(wrapper, 0).map((row) => row[0])).toEqual(['', 'Warm-up', 'Cool-down'])
    expect(rows(wrapper, 1)).toHaveLength(2)
  })

  it('gives the shortest and longest recovery when they differ', async () => {
    const wrapper = await mountWith(
      detail({
        session: held({
          recoveries: [
            { seconds: 110, metres: 400 },
            { seconds: 135, metres: 450 },
            { seconds: 120, metres: 400 },
          ],
        }),
      }),
    )
    expect(rows(wrapper, 0)[2]).toEqual([
      'Recovery',
      '2 min',
      '1 min 50 to 2 min 15 · 4:35 to 5:00 /km',
    ])
  })

  it('gives what was run where it differs from the proposal', async () => {
    const session = held()
    const repetitions = session.repetitions.map((rep, i) =>
      i === 2 ? { seconds: 104, metres: 520, max_bpm: 171 } : rep,
    )
    const wrapper = await mountWith(
      detail({ session: { ...session, warmup_seconds: 700, repetitions } }),
    )
    expect(rows(wrapper, 0)[1]).toEqual(['Warm-up', '13 min', '11 min 40'])
    expect(rows(wrapper, 1)[3]).toEqual(['3', '1 min 44', '3:20', '171'])
  })

  it('keeps the heart rate column when one repetition has none', async () => {
    const session = held()
    const repetitions = session.repetitions.map((rep, i) =>
      i === 1 ? { ...rep, max_bpm: null } : rep,
    )
    const wrapper = await mountWith(detail({ session: { ...session, repetitions } }))
    expect(rows(wrapper, 1)[0]).toEqual(['Rep', 'Duration', 'Average pace', 'Max HR'])
    expect(rows(wrapper, 1)[2]).toEqual(['2', '2 min 00', '3:20', '–'])
    expect(rows(wrapper, 1)[3]).toEqual(['3', '2 min 00', '3:19', '177'])
  })

  it('gives one recovery pace when they all read the same', async () => {
    const wrapper = await mountWith(
      detail({
        session: held({
          recoveries: [
            { seconds: 120, metres: 448 },
            { seconds: 120, metres: 447 },
          ],
        }),
      }),
    )
    expect(rows(wrapper, 0)[2]).toEqual(['Recovery', '2 min', '2 min 00 · 4:28 /km'])
  })

  it('counts a recovery without distance in the durations but not in the paces', async () => {
    const wrapper = await mountWith(
      detail({
        session: held({
          recoveries: [
            { seconds: 120, metres: 448 },
            { seconds: 120, metres: 0 },
            { seconds: 130, metres: 370 },
          ],
        }),
      }),
    )
    expect(rows(wrapper, 0)[2]).toEqual([
      'Recovery',
      '2 min',
      '2 min 00 to 2 min 10 · 4:28 to 5:51 /km',
    ])
    expect(heldCard(wrapper).text()).not.toMatch(/Infinity|NaN/)
  })

  it('shows no session card when the run is not compared', async () => {
    const wrapper = await mountWith(detail({ session: null }))
    expect(heldCard(wrapper).exists()).toBe(false)
    expect(wrapper.text()).not.toContain('Planned')
  })

  it('shows no session card on an answer kept without the field', async () => {
    const wrapper = await mountWith(detail({}))
    expect(heldCard(wrapper).exists()).toBe(false)
    expect(wrapper.text()).not.toContain('Planned')
  })

  it('puts the session card between the tiles and the fast stretches', async () => {
    const wrapper = await mountWith(detail({ session: held(), bouts: [BOUT], fast_seconds: 60 }))
    const html = wrapper.html()
    const card = html.indexOf('data-test="held-session"')
    expect(card).toBeGreaterThan(html.indexOf(loadLabel()))
    expect(card).toBeGreaterThan(html.indexOf(fastLabel()))
    expect(card).toBeLessThan(html.indexOf(boutsTitle()))
  })
})
