import { beforeEach, describe, expect, it, vi } from 'vitest'

import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { defineComponent, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import type {
  RaceGoal,
  RaceKey,
  RacePrediction,
  SuggestionGoal,
} from '@/features/trainingStatus/types'

import i18n, { loadLocaleMessages } from '@/i18n'
import { HttpError, apiFetch } from '@/services/http'
import { formatNumber, withUnit } from '@/features/trainingStatus/utils/format'
import { queryKeys } from '@/services/queryKeys'
import RaceGoalCard from '@/features/trainingStatus/components/RaceGoalCard.vue'
import {
  currentGoal,
  goalBody,
  goalDraft,
  opensPastRace,
  serverGoalErrors,
} from '@/features/trainingStatus/utils/goal'
import {
  useMoveSessionMutation,
  useTrainingStatusQuery,
} from '@/features/trainingStatus/composables/useTrainingStatus'
import {
  cancelMove,
  fetchFatigueRating,
  fetchSettings,
  fetchTrainingStatus,
  moveSession,
  saveEffortFlag,
  saveFatigueRating,
  saveGoal,
  saveRaceFlag,
  saveSessionDays,
  saveSettings,
} from '@/features/trainingStatus/services/trainingStatus'

// Only the network seam is replaced; the real `HttpError` stays so `instanceof` checks hold.
vi.mock('@/services/http', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/services/http')>()),
  apiFetch: vi.fn<typeof apiFetch>(),
}))
vi.mock('pinia', async (importOriginal) => ({
  ...(await importOriginal<typeof import('pinia')>()),
  storeToRefs: () => ({ isAuthenticated: ref(true) }),
}))
vi.mock('@/features/auth/stores/auth', () => ({ useAuthStore: () => ({}) }))

describe('the week plan the athlete arranges', () => {
  beforeEach(() => {
    vi.mocked(apiFetch).mockReset()
    vi.mocked(apiFetch).mockResolvedValue(undefined)
  })

  it('saves the preferred days against the version it read, which stays out of the body', async () => {
    await saveSessionDays({ vo2max: 1, threshold: null, hills: 3, runs_per_week: 4, version: 0 })

    expect(apiFetch).toHaveBeenCalledWith('/training_status/session-days', {
      method: 'PUT',
      headers: { 'If-Match': '"0"' },
      body: JSON.stringify({ vo2max: 1, threshold: null, hills: 3, runs_per_week: 4 }),
    })
  })

  it('reads the easy heart rate setting and saves it against the version it read', async () => {
    await fetchSettings()
    await saveSettings({ easy_hr: 142 }, 3)
    await saveSettings({ easy_hr: null }, 4)

    expect(apiFetch).toHaveBeenNthCalledWith(1, '/training_status/settings', { signal: undefined })
    expect(apiFetch).toHaveBeenNthCalledWith(2, '/training_status/settings', {
      method: 'PUT',
      headers: { 'If-Match': '"3"' },
      body: JSON.stringify({ easy_hr: 142 }),
    })
    expect(apiFetch).toHaveBeenNthCalledWith(3, '/training_status/settings', {
      method: 'PUT',
      headers: { 'If-Match': '"4"' },
      body: JSON.stringify({ easy_hr: null }),
    })
  })

  it("reads a day's fatigue rating and rates or clears that day against the version it read", async () => {
    await fetchFatigueRating('2026-11-29')
    await saveFatigueRating('2026-11-29', 4, 0)
    await saveFatigueRating('2026-11-29', null, 1)

    expect(apiFetch).toHaveBeenNthCalledWith(1, '/training_status/fatigue/2026-11-29', {
      signal: undefined,
    })
    expect(apiFetch).toHaveBeenNthCalledWith(2, '/training_status/fatigue/2026-11-29', {
      method: 'PUT',
      headers: { 'If-Match': '"0"' },
      body: JSON.stringify({ rating: 4 }),
    })
    expect(apiFetch).toHaveBeenNthCalledWith(3, '/training_status/fatigue/2026-11-29', {
      method: 'PUT',
      headers: { 'If-Match': '"1"' },
      body: JSON.stringify({ rating: null }),
    })
  })

  it('flags a run as a race, then keeps it out of the efforts, each against the version of the run', async () => {
    const run = '0b7a0c1e-0000-4000-8000-000000000103'
    await saveRaceFlag(run, true, 3)
    await saveEffortFlag(run, true, 4)

    expect(apiFetch).toHaveBeenNthCalledWith(1, `/training_status/activities/${run}/race`, {
      method: 'PUT',
      headers: { 'If-Match': '"3"' },
      body: JSON.stringify({ is_race: true }),
    })
    expect(apiFetch).toHaveBeenNthCalledWith(2, `/training_status/activities/${run}/effort`, {
      method: 'PUT',
      headers: { 'If-Match': '"4"' },
      body: JSON.stringify({ ignored: true }),
    })
  })

  it('moves a session by its role and puts it back by the move id', async () => {
    await moveSession('long', '2026-12-05')
    await cancelMove('0b7a0c1e-0000-4000-8000-0000000000f3')

    expect(apiFetch).toHaveBeenNthCalledWith(1, '/training_status/moves', {
      method: 'POST',
      body: JSON.stringify({ role: 'long', day: '2026-12-05' }),
    })
    expect(apiFetch).toHaveBeenNthCalledWith(
      2,
      '/training_status/moves/0b7a0c1e-0000-4000-8000-0000000000f3/cancel',
      { method: 'POST' },
    )
  })

  it('reads a body from before moves existed as a week with none', async () => {
    vi.mocked(apiFetch).mockResolvedValueOnce({ suggestion: { day: '2026-11-27', days: [] } })

    const status = await fetchTrainingStatus()

    expect(status.suggestion?.moves).toEqual([])
  })
})

describe('a move the server refuses', () => {
  it('reads the week again, so the days offered are those the server holds now', async () => {
    const reads = () =>
      vi.mocked(apiFetch).mock.calls.filter(([path]) => path === '/training_status').length
    vi.mocked(apiFetch).mockReset()
    vi.mocked(apiFetch).mockImplementation(async (path) => {
      if (path === '/training_status') return { suggestion: { day: '2026-12-01', days: [] } }
      throw new HttpError(400, 'Bad Request')
    })
    let move!: ReturnType<typeof useMoveSessionMutation>
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    })
    const wrapper = mount(
      defineComponent({
        setup() {
          useTrainingStatusQuery()
          move = useMoveSessionMutation()
          return () => null
        },
      }),
      { global: { plugins: [[VueQueryPlugin, { queryClient: client }]] } },
    )
    await flushPromises()
    expect(reads()).toBe(1)

    await move.mutateAsync({ role: 'strength_a', day: '2026-12-02' }).catch(() => undefined)
    await flushPromises()

    expect(move.isError.value).toBe(true)
    expect(reads()).toBe(2)
    wrapper.unmount()
  })
})

const TODAY = '2026-11-30'
const READ: RaceGoal = {
  day: '2026-12-20',
  kind: 'half',
  distance_m: 21097.5,
  ascent_m: null,
  target_seconds: null,
  version: 3,
}

/** The race card on a plan read on `today`, with the race `READ` stored, already loaded. */
async function raceCard(
  queryClient = new QueryClient(),
  today = TODAY,
  shown: SuggestionGoal | null = null,
  predictions?: Record<RaceKey, RacePrediction>,
) {
  const wrapper = mount(RaceGoalCard, {
    props: { today, shown, readAt: 0, predictions },
    global: { plugins: [i18n, [VueQueryPlugin, { queryClient }]] },
  })
  await flushPromises()
  return wrapper
}

/** Opens the stored race for a change, moves it to `day` and sends it. */
async function moveRace(wrapper: Awaited<ReturnType<typeof raceCard>>, day: string) {
  await wrapper
    .findAll('button')
    .find((b) => b.text() === i18n.global.t('trainingStatus.raceGoal.change'))!
    .trigger('click')
  await wrapper.find('#training-status-race-day').setValue(day)
  await wrapper.find('form').trigger('submit')
  await flushPromises()
  await flushPromises()
}

const NO_RACE = { day: null, kind: null, distance_m: null, ascent_m: null, target_seconds: null }

const goalReads = () =>
  vi
    .mocked(apiFetch)
    .mock.calls.filter(([path, init]) => path === '/training_status/goal' && !init?.method)

describe('the race the athlete aims at', () => {
  beforeEach(() => {
    vi.mocked(apiFetch).mockReset()
  })

  it('sends a road race at its official distance with no climb, and a trail as typed', () => {
    expect(
      goalBody({ day: '2026-12-20', kind: 'half', km: '30', ascent: '400', target: '' }, TODAY),
    ).toEqual({
      body: {
        day: '2026-12-20',
        kind: 'half',
        distance_m: 21097.5,
        ascent_m: null,
        target_seconds: null,
      },
    })
    expect(
      goalBody({ day: '2026-12-20', kind: 'marathon', km: '', ascent: '', target: '' }, TODAY),
    ).toEqual({
      body: {
        day: '2026-12-20',
        kind: 'marathon',
        distance_m: 42195,
        ascent_m: null,
        target_seconds: null,
      },
    })
    expect(
      goalBody({ day: TODAY, kind: 'trail', km: '42,5', ascent: '0', target: '' }, TODAY),
    ).toEqual({
      body: { day: TODAY, kind: 'trail', distance_m: 42500, ascent_m: 0, target_seconds: null },
    })
  })

  it('names the fields to fix before sending: a past day, a trail without its length or climb', () => {
    expect(
      goalBody({ day: '2026-11-29', kind: '5k', km: '', ascent: '', target: '' }, TODAY),
    ).toEqual({
      errors: { day: true },
    })
    expect(
      goalBody({ day: '2026-12-20', kind: 'trail', km: '', ascent: '', target: '' }, TODAY),
    ).toEqual({
      errors: { distance: true, ascent: true },
    })
    expect(goalBody({ day: '', kind: '', km: '', ascent: '', target: '' }, TODAY)).toEqual({
      errors: { day: true, kind: true },
    })
  })

  it('saves the race against the version it read, which stays out of the body', async () => {
    vi.mocked(apiFetch).mockResolvedValue(undefined)
    await saveGoal(
      { day: null, kind: null, distance_m: null, ascent_m: null, target_seconds: null },
      5,
    )

    expect(apiFetch).toHaveBeenCalledWith('/training_status/goal', {
      method: 'PUT',
      headers: { 'If-Match': '"5"' },
      body: JSON.stringify({
        day: null,
        kind: null,
        distance_m: null,
        ascent_m: null,
        target_seconds: null,
      }),
    })
  })

  it('sends the change with the ETag of the race it read', async () => {
    vi.mocked(apiFetch).mockImplementation((_path, init) =>
      Promise.resolve(init?.method ? { ...READ, day: '2026-12-27', version: 4 } : READ),
    )
    const wrapper = await raceCard()

    await moveRace(wrapper, '2026-12-27')

    expect(apiFetch).toHaveBeenCalledWith('/training_status/goal', {
      method: 'PUT',
      headers: { 'If-Match': '"3"' },
      body: JSON.stringify({
        day: '2026-12-27',
        kind: 'half',
        distance_m: 21097.5,
        ascent_m: null,
        target_seconds: null,
      }),
    })
  })

  it('reads the race again on a 412 and says it changed elsewhere', async () => {
    const elsewhere = { ...READ, day: '2027-01-10', version: 4 }
    vi.mocked(apiFetch).mockImplementation((_path, init) => {
      if (init?.method) return Promise.reject(new HttpError(412, 'Precondition Failed'))
      return Promise.resolve(goalReads().length > 1 ? elsewhere : READ)
    })
    const wrapper = await raceCard()

    await moveRace(wrapper, '2026-12-27')

    expect(goalReads()).toHaveLength(2)
    expect(wrapper.text()).toContain(i18n.global.t('trainingStatus.raceGoal.stale'))
    expect(wrapper.text()).toContain('Jan 10, 2027')
  })

  it('reads every query of the module again once the race is saved', async () => {
    vi.mocked(apiFetch).mockImplementation((_path, init) =>
      Promise.resolve(init?.method ? { ...READ, day: '2026-12-27', version: 4 } : READ),
    )
    const queryClient = new QueryClient()
    const invalidateQueries = vi.spyOn(queryClient, 'invalidateQueries')
    const wrapper = await raceCard(queryClient)

    await moveRace(wrapper, '2026-12-27')

    expect(invalidateQueries).toHaveBeenCalledWith(
      expect.objectContaining({ queryKey: queryKeys.trainingStatus.all() }),
    )
  })

  it('names a refusal that points at no field in one line', async () => {
    vi.mocked(apiFetch).mockImplementation((_path, init) => {
      if (!init?.method) return Promise.resolve(READ)
      return Promise.reject(
        new HttpError(
          422,
          'Unprocessable Content',
          null,
          'urn:endurain:error:validation-failed',
          null,
          [
            {
              field: 'body',
              message: 'Value error, The race day is in the past',
              type: 'value_error',
            },
          ],
        ),
      )
    })
    const wrapper = await raceCard()

    await moveRace(wrapper, '2026-12-27')

    expect(wrapper.text()).toContain(i18n.global.t('trainingStatus.raceGoal.errors.invalid'))
  })
})

const prediction = (seconds: number): RacePrediction => ({
  seconds,
  low: seconds - 120,
  high: seconds + 150,
  pace: 240,
})
/** Today's predictions: 1:24:38 for the half, 40:43 for the 10 km. */
const PREDICTIONS: Record<RaceKey, RacePrediction> = {
  '5k': prediction(1203),
  '10k': prediction(2443),
  half: prediction(5078),
  marathon: prediction(10650),
}

const goalWrites = () =>
  vi
    .mocked(apiFetch)
    .mock.calls.filter(([path, init]) => path === '/training_status/goal' && init?.method === 'PUT')

/** Sends the open form and returns the bodies that went out. */
async function submitRace(wrapper: Awaited<ReturnType<typeof raceCard>>) {
  await wrapper.find('form').trigger('submit')
  await flushPromises()
  await flushPromises()
  return goalWrites().map(([, init]) => JSON.parse(String(init!.body)) as Record<string, unknown>)
}

async function openChange(wrapper: Awaited<ReturnType<typeof raceCard>>) {
  await wrapper
    .findAll('button')
    .find((b) => b.text() === 'Change')!
    .trigger('click')
}

const target = (wrapper: Awaited<ReturnType<typeof raceCard>>) =>
  wrapper.find('#training-status-race-target')

const automatic = (wrapper: Awaited<ReturnType<typeof raceCard>>) =>
  wrapper.findAll('button').find((b) => b.text() === 'Automatic')

describe('the planned time of the race', () => {
  beforeEach(() => {
    vi.mocked(apiFetch).mockReset()
  })

  const draft = { day: '2026-12-20', kind: 'half' as const, km: '', ascent: '' }

  it('sends a typed time to the second, an empty field as null, and refuses a time it cannot read', () => {
    expect(goalBody({ ...draft, target: ' 1:24:30 ' }, TODAY)).toEqual({
      body: {
        day: '2026-12-20',
        kind: 'half',
        distance_m: 21097.5,
        ascent_m: null,
        target_seconds: 5070,
      },
    })
    expect(goalBody({ ...draft, kind: '5k', target: '19:45' }, TODAY)).toMatchObject({
      body: { target_seconds: 1185 },
    })
    expect(goalBody({ ...draft, target: '  ' }, TODAY)).toMatchObject({
      body: { target_seconds: null },
    })
    for (const unread of ['1:2', '84', 'abc', '0:00', '1:75:00'])
      expect(goalBody({ ...draft, target: unread }, TODAY)).toEqual({ errors: { target: true } })
  })

  it('sends no time for a trail, whatever the field held', () => {
    expect(
      goalBody({ ...draft, kind: 'trail', km: '30', ascent: '900', target: '3:10:00' }, TODAY),
    ).toEqual({
      body: {
        day: '2026-12-20',
        kind: 'trail',
        distance_m: 30000,
        ascent_m: 900,
        target_seconds: null,
      },
    })
  })

  it('names the field when the server refuses the time', () => {
    const refused = new HttpError(
      422,
      'Unprocessable Content',
      null,
      'urn:endurain:error:validation-failed',
      null,
      [{ field: 'body.target_seconds', message: 'Value error', type: 'value_error' }],
    )
    expect(serverGoalErrors(refused)).toEqual({ target: true })
  })

  it('offers the field for a road race only, not for a trail nor before a distance is chosen', async () => {
    vi.mocked(apiFetch).mockResolvedValue({ ...NO_RACE, version: 0 })
    const wrapper = await raceCard(new QueryClient(), TODAY, null, PREDICTIONS)
    expect(target(wrapper).exists()).toBe(false)

    await wrapper.find('#training-status-race-kind').setValue('10k')
    expect(target(wrapper).exists()).toBe(true)
    await wrapper.find('#training-status-race-kind').setValue('trail')
    expect(target(wrapper).exists()).toBe(false)
  })

  it('opens a keyboard that has the colon of a time, not the bare number pad', async () => {
    vi.mocked(apiFetch).mockResolvedValue({ ...NO_RACE, version: 0 })
    const wrapper = await raceCard(new QueryClient(), TODAY, null, PREDICTIONS)
    await wrapper.find('#training-status-race-kind').setValue('10k')
    expect(target(wrapper).attributes('inputmode')).toBeUndefined()
  })

  it('greys in the prediction of the distance chosen, rounded as it is shown, and says it is automatic', async () => {
    vi.mocked(apiFetch).mockResolvedValue({ ...NO_RACE, version: 0 })
    const wrapper = await raceCard(new QueryClient(), TODAY, null, PREDICTIONS)

    await wrapper.find('#training-status-race-kind').setValue('half')
    expect(target(wrapper).attributes('placeholder')).toBe('1:25:00')
    expect(wrapper.text()).toContain("Automatic: follows today's prediction.")
    expect(automatic(wrapper)).toBeUndefined()

    await wrapper.find('#training-status-race-kind').setValue('10k')
    expect(target(wrapper).attributes('placeholder')).toBe('40:45')
  })

  it('greys in nothing without a prediction, and the field still takes a time', async () => {
    vi.mocked(apiFetch).mockImplementation((_path, init) =>
      Promise.resolve(init?.method ? { ...READ, target_seconds: 5070, version: 4 } : READ),
    )
    const wrapper = await raceCard()
    await openChange(wrapper)

    expect(target(wrapper).attributes('placeholder')).toBeUndefined()
    await target(wrapper).setValue('1:24:30')
    expect(await submitRace(wrapper)).toEqual([
      {
        day: '2026-12-20',
        kind: 'half',
        distance_m: 21097.5,
        ascent_m: null,
        target_seconds: 5070,
      },
    ])
  })

  it('greys in nothing for a distance whose prediction is not known yet', async () => {
    vi.mocked(apiFetch).mockResolvedValue({ ...NO_RACE, version: 0 })
    const unknown: RacePrediction = { seconds: null, low: null, high: null, pace: null }
    const wrapper = await raceCard(new QueryClient(), TODAY, null, {
      ...PREDICTIONS,
      half: unknown,
    })

    await wrapper.find('#training-status-race-kind').setValue('half')
    expect(target(wrapper).attributes('placeholder')).toBeUndefined()
    expect(wrapper.text()).toContain("Automatic: follows today's prediction.")

    await wrapper.find('#training-status-race-kind').setValue('10k')
    expect(target(wrapper).attributes('placeholder')).toBe('40:45')
  })

  it('shows the stored time to the second, and "Automatic" empties it and sends null', async () => {
    vi.mocked(apiFetch).mockImplementation((_path, init) =>
      Promise.resolve(init?.method ? READ : { ...READ, target_seconds: 5071 }),
    )
    const wrapper = await raceCard(new QueryClient(), TODAY, null, PREDICTIONS)
    await openChange(wrapper)
    expect((target(wrapper).element as HTMLInputElement).value).toBe('1:24:31')

    await automatic(wrapper)!.trigger('click')
    expect((target(wrapper).element as HTMLInputElement).value).toBe('')
    expect(automatic(wrapper)).toBeUndefined()
    expect(await submitRace(wrapper)).toEqual([
      {
        day: '2026-12-20',
        kind: 'half',
        distance_m: 21097.5,
        ascent_m: null,
        target_seconds: null,
      },
    ])
  })

  it('keeps the time typed when the distance changes, and sends none once the race is a trail', async () => {
    vi.mocked(apiFetch).mockImplementation((_path, init) =>
      Promise.resolve(init?.method ? READ : { ...READ, target_seconds: 5070 }),
    )
    const wrapper = await raceCard(new QueryClient(), TODAY, null, PREDICTIONS)
    await openChange(wrapper)
    await wrapper.find('#training-status-race-kind').setValue('marathon')
    expect((target(wrapper).element as HTMLInputElement).value).toBe('1:24:30')

    await wrapper.find('#training-status-race-kind').setValue('trail')
    await wrapper.find('#training-status-race-km').setValue('30')
    await wrapper.find('#training-status-race-ascent').setValue('900')
    expect(await submitRace(wrapper)).toEqual([
      { day: '2026-12-20', kind: 'trail', distance_m: 30000, ascent_m: 900, target_seconds: null },
    ])
  })

  it('names a time it cannot read under the field, and sends nothing', async () => {
    vi.mocked(apiFetch).mockResolvedValue(READ)
    const wrapper = await raceCard()
    await openChange(wrapper)
    await target(wrapper).setValue('1:2')

    expect(await submitRace(wrapper)).toEqual([])
    expect(wrapper.find('.text-field-error').text()).toBe(
      'Enter a time, for example 1:24:30, or leave it empty.',
    )
    expect(target(wrapper).attributes('aria-invalid')).toBe('true')
  })

  it('puts the refusal of the time under its field', async () => {
    vi.mocked(apiFetch).mockImplementation((_path, init) => {
      if (!init?.method) return Promise.resolve(READ)
      return Promise.reject(
        new HttpError(
          422,
          'Unprocessable Content',
          null,
          'urn:endurain:error:validation-failed',
          null,
          [{ field: 'body.target_seconds', message: 'Value error', type: 'value_error' }],
        ),
      )
    })
    const wrapper = await raceCard()
    await openChange(wrapper)
    await target(wrapper).setValue('9:00')
    await submitRace(wrapper)

    expect(wrapper.find('.text-field-error').text()).toBe(
      'Enter a time, for example 1:24:30, or leave it empty.',
    )
    expect(wrapper.text()).not.toContain(i18n.global.t('trainingStatus.raceGoal.errors.invalid'))
  })

  it('reads a race from an older server, without the field, as automatic', async () => {
    const older: Partial<RaceGoal> = { ...READ }
    delete older.target_seconds
    vi.mocked(apiFetch).mockResolvedValue(older)
    const wrapper = await raceCard(new QueryClient(), TODAY, null, PREDICTIONS)
    expect(wrapper.text()).not.toContain('Planned time')
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)

    await openChange(wrapper)
    expect((target(wrapper).element as HTMLInputElement).value).toBe('')
    expect(target(wrapper).attributes('placeholder')).toBe('1:25:00')
  })

  it('sums up a road race with its planned time on a line below, and adds nothing when automatic', async () => {
    vi.mocked(apiFetch).mockResolvedValue({ ...READ, target_seconds: 5070 })
    const set = await raceCard()
    const lines = set.findAll('p').map((p) => p.text())
    expect(lines).toHaveLength(2)
    expect(lines[0]).toMatch(/^Half marathon on /)
    expect(lines[1]).toBe('Planned time: 1:24:30')

    vi.mocked(apiFetch).mockResolvedValue(READ)
    const auto = await raceCard()
    expect(auto.findAll('p').map((p) => p.text())).toEqual([lines[0]])
  })
})

describe('a road race at another distance', () => {
  beforeEach(() => {
    vi.mocked(apiFetch).mockReset()
  })

  const draft = { day: '2026-12-20', kind: 'road' as const, km: '15', ascent: '', target: '' }
  const BOUNDS = 'From 3 to 42.2 km.'
  const refusedDistance = () =>
    new HttpError(
      422,
      'Unprocessable Content',
      null,
      'urn:endurain:error:validation-failed',
      null,
      [{ field: 'body.distance_m', message: 'Value error', type: 'value_error' }],
    )
  const FIFTEEN: RaceGoal = { ...READ, kind: 'road', distance_m: 15000 }

  it('sends the kilometres typed, a comma or a point for the decimals, without climb', () => {
    expect(goalBody(draft, TODAY)).toEqual({
      body: {
        day: '2026-12-20',
        kind: 'road',
        distance_m: 15000,
        ascent_m: null,
        target_seconds: null,
      },
    })
    expect(goalBody({ ...draft, km: '12,5', ascent: '300' }, TODAY)).toMatchObject({
      body: { distance_m: 12500, ascent_m: null },
    })
    expect(goalBody({ ...draft, km: '3' }, TODAY)).toMatchObject({ body: { distance_m: 3000 } })
    expect(goalBody({ ...draft, km: '43.4' }, TODAY)).toMatchObject({ body: { distance_m: 43400 } })
    expect(goalBody({ ...draft, target: '56:30' }, TODAY)).toMatchObject({
      body: { distance_m: 15000, target_seconds: 3390 },
    })
  })

  it('asks for the kilometres when empty, and for 3 km to the marathon outside them', () => {
    expect(goalBody({ ...draft, km: '' }, TODAY)).toEqual({ errors: { distance: true } })
    expect(goalBody({ ...draft, km: '0' }, TODAY)).toEqual({ errors: { distance: true } })
    for (const km of ['2', '2,99', '43,5', '50'])
      expect(goalBody({ ...draft, km }, TODAY)).toEqual({ errors: { bounds: true } })
  })

  it('fills the form with its kilometres in the interface language', () => {
    i18n.global.locale.value = 'fr'
    try {
      expect(goalDraft({ ...FIFTEEN, distance_m: 12500, target_seconds: 3390 })).toEqual({
        day: '2026-12-20',
        kind: 'road',
        km: formatNumber(12.5, 1),
        ascent: '',
        target: '56:30',
      })
      expect(formatNumber(12.5, 1)).toBe('12,5')
    } finally {
      i18n.global.locale.value = 'en'
    }
  })

  it('offers the kilometres and the planned time, not the climb nor an official distance', async () => {
    vi.mocked(apiFetch).mockResolvedValue({ ...NO_RACE, version: 0 })
    const wrapper = await raceCard(new QueryClient(), TODAY, null, PREDICTIONS)
    const option = wrapper.find('#training-status-race-kind option[value="road"]')
    expect(option.text()).toBe('Other distance')

    await wrapper.find('#training-status-race-kind').setValue('road')
    expect(wrapper.find('#training-status-race-km').exists()).toBe(true)
    expect(target(wrapper).exists()).toBe(true)
    expect(target(wrapper).attributes('placeholder')).toBeUndefined()
    expect(wrapper.find('#training-status-race-ascent').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('Official distance')

    await wrapper.find('#training-status-race-day').setValue('2026-12-20')
    await wrapper.find('#training-status-race-km').setValue('12,5')
    expect(await submitRace(wrapper)).toEqual([
      { day: '2026-12-20', kind: 'road', distance_m: 12500, ascent_m: null, target_seconds: null },
    ])
  })

  it('says the bounds under the kilometres, and sends nothing, for a distance out of them', async () => {
    vi.mocked(apiFetch).mockResolvedValue({ ...NO_RACE, version: 0 })
    const wrapper = await raceCard(new QueryClient(), TODAY, null, PREDICTIONS)
    await wrapper.find('#training-status-race-day').setValue('2026-12-20')
    await wrapper.find('#training-status-race-kind').setValue('road')
    await wrapper.find('#training-status-race-km').setValue('50')

    expect(await submitRace(wrapper)).toEqual([])
    expect(wrapper.find('.text-field-error').text()).toBe(BOUNDS)
    expect(wrapper.find('#training-status-race-km').attributes('aria-invalid')).toBe('true')
  })

  it('puts the refusal of its distance under the kilometres, as the bounds', async () => {
    vi.mocked(apiFetch).mockImplementation((_path, init) =>
      init?.method ? Promise.reject(refusedDistance()) : Promise.resolve(FIFTEEN),
    )
    const wrapper = await raceCard(new QueryClient(), TODAY, null, PREDICTIONS)
    await openChange(wrapper)
    await submitRace(wrapper)

    expect(wrapper.find('.text-field-error').text()).toBe(BOUNDS)
    expect(wrapper.find('#training-status-race-km').attributes('aria-invalid')).toBe('true')
    expect(wrapper.text()).not.toContain(i18n.global.t('trainingStatus.raceGoal.errors.invalid'))
  })

  it('leaves no refusal of another distance under the length once the race is a trail', async () => {
    vi.mocked(apiFetch).mockImplementation((_path, init) =>
      init?.method ? Promise.reject(refusedDistance()) : Promise.resolve(FIFTEEN),
    )
    const wrapper = await raceCard(new QueryClient(), TODAY, null, PREDICTIONS)
    const km = () => wrapper.find('#training-status-race-km')
    await openChange(wrapper)
    await km().setValue('50')
    await submitRace(wrapper)
    expect(wrapper.find('.text-field-error').text()).toBe(BOUNDS)

    await wrapper.find('#training-status-race-kind').setValue('trail')
    expect(wrapper.find('.text-field-error').exists()).toBe(false)
    expect(km().attributes('aria-invalid')).not.toBe('true')

    await wrapper.find('#training-status-race-kind').setValue('road')
    await km().setValue('15')
    await submitRace(wrapper)
    expect(wrapper.find('.text-field-error').text()).toBe(BOUNDS)

    await wrapper.find('#training-status-race-kind').setValue('trail')
    expect(wrapper.find('.text-field-error').exists()).toBe(false)
    expect(km().attributes('aria-invalid')).not.toBe('true')
  })

  it('names it and its bounds in French as the French write them', async () => {
    vi.mocked(apiFetch).mockResolvedValue({ ...FIFTEEN, distance_m: 12500 })
    await loadLocaleMessages('fr')
    i18n.global.locale.value = 'fr'
    try {
      const wrapper = await raceCard(new QueryClient(), TODAY, null, PREDICTIONS)
      expect(wrapper.find('p').text()).toMatch(new RegExp(`^${withUnit('12,5', 'km')} `))
      await wrapper
        .findAll('button')
        .find((b) => b.text() === i18n.global.t('trainingStatus.raceGoal.change'))!
        .trigger('click')
      await wrapper.find('#training-status-race-km').setValue('50')
      expect(await submitRace(wrapper)).toEqual([])
      expect(wrapper.find('.text-field-error').text()).toBe('De 3 à 42,2 km.')
    } finally {
      i18n.global.locale.value = 'en'
    }
  })

  it('still asks a trail for its length when the server refuses it', async () => {
    const trail: RaceGoal = { ...READ, kind: 'trail', distance_m: 30000, ascent_m: 900 }
    vi.mocked(apiFetch).mockImplementation((_path, init) =>
      init?.method ? Promise.reject(refusedDistance()) : Promise.resolve(trail),
    )
    const wrapper = await raceCard()
    await openChange(wrapper)
    await submitRace(wrapper)

    expect(wrapper.find('.text-field-error').text()).toBe('Enter the length in km.')
  })

  it('reads a saved one by its kilometres, and opens it again with them, the prediction greyed in nothing', async () => {
    vi.mocked(apiFetch).mockResolvedValue({ ...FIFTEEN, target_seconds: 3390 })
    const wrapper = await raceCard(new QueryClient(), TODAY, null, PREDICTIONS)
    const lines = wrapper.findAll('p').map((p) => p.text())
    expect(lines[0]).toBe(`${withUnit('15', 'km')} on Dec 20, 2026`)
    expect(lines[1]).toBe('Planned time: 56:30')

    await openChange(wrapper)
    expect((wrapper.find('#training-status-race-km').element as HTMLInputElement).value).toBe('15')
    expect((target(wrapper).element as HTMLInputElement).value).toBe('56:30')
    expect(target(wrapper).attributes('placeholder')).toBeUndefined()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })
})

/** `READ` as the plan shows it on `day`. */
function shownOn(day: string, phase: SuggestionGoal['phase']): SuggestionGoal {
  return {
    kind: 'half',
    day: READ.day!,
    days_left: Math.round((Date.parse(READ.day!) - Date.parse(day)) / 86_400_000),
    phase,
    expected_seconds: null,
    low_seconds: null,
    high_seconds: null,
    target_seconds: null,
    specific_weeks: 8,
    specific_weeks_left: phase === 'general' || phase === 'lead' ? 8 : 0,
  }
}

describe('a race as long as the plan aims at it', () => {
  beforeEach(() => {
    vi.mocked(apiFetch).mockReset()
  })

  it('is still aimed at on its own day, even before the plan has read it', () => {
    expect(currentGoal(READ, READ.day!, null)).toBe(READ)
    expect(currentGoal(READ, READ.day!, shownOn(READ.day!, 'race'))).toBe(READ)
  })

  it('stays aimed at through the easy days after it, and is behind once the cycle is back', () => {
    expect(currentGoal(READ, '2026-12-22', shownOn('2026-12-22', 'recovery'))).toBe(READ)
    expect(currentGoal(READ, '2027-01-05', shownOn('2027-01-05', 'after'))).toBeNull()
    expect(currentGoal(READ, '2027-03-01', null)).toBeNull()
  })

  it('does not say the cycle is back while the plan is in the easy days after the race', async () => {
    vi.mocked(apiFetch).mockResolvedValue(READ)
    const recovering = await raceCard(
      new QueryClient(),
      '2026-12-22',
      shownOn('2026-12-22', 'recovery'),
    )
    expect(recovering.text()).not.toContain('back to your usual cycle')
    expect(recovering.text()).toContain(i18n.global.t('trainingStatus.raceGoal.change'))

    const back = await raceCard(new QueryClient(), '2027-01-05', shownOn('2027-01-05', 'after'))
    expect(back.text()).toContain('back to your usual cycle')
  })

  it('marks the status stale once the race is saved, and does not read the race again', async () => {
    vi.mocked(apiFetch).mockImplementation((_path, init) =>
      Promise.resolve(init?.method ? { ...READ, day: '2026-12-27', version: 4 } : READ),
    )
    const queryClient = new QueryClient()
    queryClient.setQueryData(queryKeys.trainingStatus.status(), {})
    const wrapper = await raceCard(queryClient)

    await moveRace(wrapper, '2026-12-27')

    expect(queryClient.getQueryState(queryKeys.trainingStatus.status())?.isInvalidated).toBe(true)
    expect(goalReads()).toHaveLength(1)
  })

  it('says so when the race cannot be read', async () => {
    vi.mocked(apiFetch).mockRejectedValue(new HttpError(500, 'Internal Server Error'))
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const wrapper = await raceCard(queryClient)

    expect(wrapper.text()).toContain(i18n.global.t('trainingStatus.raceGoal.errors.read'))
  })
})

describe('the way back to the weeks of a race behind', () => {
  const WEEKS = [
    { start_date: '2026-12-07', phase: 'specific', is_light: false, done: null },
    { start_date: '2026-12-14', phase: 'race', is_light: false, done: null },
  ] as SuggestionGoal['weeks']
  const served = (day: string, phase: SuggestionGoal['phase']) => ({
    ...shownOn(day, phase),
    weeks: WEEKS,
  })

  beforeEach(() => {
    vi.mocked(apiFetch).mockReset()
  })

  it('is open only once the race is behind and while the plan serves its weeks', () => {
    expect(opensPastRace(READ, '2027-01-05', served('2027-01-05', 'after'))).toBe(true)
    expect(opensPastRace(READ, '2027-01-05', { ...served('2027-01-05', 'after'), weeks: [] })).toBe(
      false,
    )
    expect(opensPastRace(READ, '2027-01-05', shownOn('2027-01-05', 'after'))).toBe(false)
    expect(opensPastRace(READ, '2026-12-22', served('2026-12-22', 'recovery'))).toBe(false)
    expect(opensPastRace(READ, TODAY, served(TODAY, 'general'))).toBe(false)
    expect(opensPastRace(undefined, '2027-01-05', served('2027-01-05', 'after'))).toBe(false)
  })

  async function card(today: string, shown: SuggestionGoal) {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: ['planning', 'settings'].map((name) => ({
        path: `/${name}`,
        name: `training-status-${name}`,
        component: { render: () => null },
      })),
    })
    const wrapper = mount(RaceGoalCard, {
      props: { today, shown, readAt: 0 },
      global: { plugins: [i18n, router, [VueQueryPlugin, { queryClient: new QueryClient() }]] },
    })
    await flushPromises()
    return wrapper
  }
  const link = (w: Awaited<ReturnType<typeof card>>) => w.find('[data-test="past-race-weeks"]')

  it('leads from the race behind to the planning, under the words that say it is behind', async () => {
    vi.mocked(apiFetch).mockResolvedValue(READ)
    const w = await card('2027-01-05', served('2027-01-05', 'after'))
    expect(w.text()).toContain('back to your usual cycle')
    // On the week of the race, Sunday 20 December.
    expect(link(w).attributes('href')).toBe('/planning?week=2026-12-14')
    expect(link(w).text()).toBe(i18n.global.t('trainingStatus.raceGoal.openPast'))

    const gone = await card('2027-03-01', shownOn('2027-03-01', 'after'))
    expect(gone.text()).toContain('back to your usual cycle')
    expect(link(gone).exists()).toBe(false)
  })

  it('has no such link for a race to come, even while it is being changed', async () => {
    vi.mocked(apiFetch).mockResolvedValue(READ)
    const w = await card(TODAY, served(TODAY, 'specific'))
    await w
      .findAll('button')
      .find((b) => b.text() === i18n.global.t('trainingStatus.raceGoal.change'))!
      .trigger('click')
    expect(w.find('form').exists()).toBe(true)
    expect(link(w).exists()).toBe(false)
  })
})
