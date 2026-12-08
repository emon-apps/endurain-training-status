import { beforeEach, describe, expect, it, vi } from 'vitest'

import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { defineComponent, ref } from 'vue'

import type { RaceGoal, SuggestionGoal } from '@/features/trainingStatus/types'

import i18n from '@/i18n'
import { HttpError, apiFetch } from '@/services/http'
import { queryKeys } from '@/services/queryKeys'
import RaceGoalCard from '@/features/trainingStatus/components/RaceGoalCard.vue'
import { currentGoal, goalBody } from '@/features/trainingStatus/utils/goal'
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
  version: 3,
}

/** The race card on a plan read on `today`, with the race `READ` stored, already loaded. */
async function raceCard(
  queryClient = new QueryClient(),
  today = TODAY,
  shown: SuggestionGoal | null = null,
) {
  const wrapper = mount(RaceGoalCard, {
    props: { today, shown, readAt: 0 },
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

const goalReads = () =>
  vi
    .mocked(apiFetch)
    .mock.calls.filter(([path, init]) => path === '/training_status/goal' && !init?.method)

describe('the race the athlete aims at', () => {
  beforeEach(() => {
    vi.mocked(apiFetch).mockReset()
  })

  it('sends a road race at its official distance with no climb, and a trail as typed', () => {
    expect(goalBody({ day: '2026-12-20', kind: 'half', km: '30', ascent: '400' }, TODAY)).toEqual({
      body: { day: '2026-12-20', kind: 'half', distance_m: 21097.5, ascent_m: null },
    })
    expect(goalBody({ day: '2026-12-20', kind: 'marathon', km: '', ascent: '' }, TODAY)).toEqual({
      body: { day: '2026-12-20', kind: 'marathon', distance_m: 42195, ascent_m: null },
    })
    expect(goalBody({ day: TODAY, kind: 'trail', km: '42,5', ascent: '0' }, TODAY)).toEqual({
      body: { day: TODAY, kind: 'trail', distance_m: 42500, ascent_m: 0 },
    })
  })

  it('names the fields to fix before sending: a past day, a trail without its length or climb', () => {
    expect(goalBody({ day: '2026-11-29', kind: '5k', km: '', ascent: '' }, TODAY)).toEqual({
      errors: { day: true },
    })
    expect(goalBody({ day: '2026-12-20', kind: 'trail', km: '', ascent: '' }, TODAY)).toEqual({
      errors: { distance: true, ascent: true },
    })
    expect(goalBody({ day: '', kind: '', km: '', ascent: '' }, TODAY)).toEqual({
      errors: { day: true, kind: true },
    })
  })

  it('saves the race against the version it read, which stays out of the body', async () => {
    vi.mocked(apiFetch).mockResolvedValue(undefined)
    await saveGoal({ day: null, kind: null, distance_m: null, ascent_m: null }, 5)

    expect(apiFetch).toHaveBeenCalledWith('/training_status/goal', {
      method: 'PUT',
      headers: { 'If-Match': '"5"' },
      body: JSON.stringify({ day: null, kind: null, distance_m: null, ascent_m: null }),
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
