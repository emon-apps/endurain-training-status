import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { h } from 'vue'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createMemoryHistory, createRouter, RouterView, type Router } from 'vue-router'

import type { RaceGoal, SuggestionGoal } from '@/features/trainingStatus/types'

import i18n from '@/i18n'
import { useAuthStore } from '@/features/auth/stores/auth'
import { racePlanLine } from '@/features/trainingStatus/utils/goal'
import TrainingStatusSettingsView from '@/features/trainingStatus/views/TrainingStatusSettingsView.vue'
import TrainingStatusView from '@/features/trainingStatus/views/TrainingStatusView.vue'
import { HttpError } from '@/services/http'

// Only the network is replaced: the status, the race and its save go through the real cache.
const { apiFetch } = vi.hoisted(() => ({
  apiFetch: vi.fn<(path: string, init?: RequestInit) => Promise<unknown>>(),
}))
vi.mock('@/services/http', async (importOriginal) => ({
  ...(await importOriginal<object>()),
  apiFetch,
}))

const TODAY = '2026-12-01'
const STUB = { template: '<div />' }
const TABS = ['overview', 'week', 'planning', 'load', 'predictions', 'fitness']

const HALF: RaceGoal = {
  day: '2027-01-15',
  kind: 'half',
  distance_m: 21097.5,
  ascent_m: null,
  target_seconds: null,
  version: 3,
}

/** The race `day` as the plan reads it on `TODAY`. */
function planned(
  day: string,
  phase: SuggestionGoal['phase'],
  weeksLeft: number,
  weeks = 8,
): SuggestionGoal {
  return {
    kind: 'half',
    day,
    days_left: Math.round((Date.parse(day) - Date.parse(TODAY)) / 86_400_000),
    phase,
    expected_seconds: null,
    low_seconds: null,
    high_seconds: null,
    target_seconds: null,
    specific_weeks: weeks,
    specific_weeks_left: weeksLeft,
  }
}

// What the server holds: the race, and the race as its plan reads it.
let race: RaceGoal
let plan: SuggestionGoal | null
// While set, a read of the status waits for it.
let held: Promise<void> | null = null
// What the server saves of a body it takes; as sent unless a test says otherwise.
let keep: (sent: RaceGoal) => RaceGoal = (sent) => sent

function serve() {
  apiFetch.mockReset()
  apiFetch.mockImplementation(async (path, init) => {
    if (path === '/training_status/goal') {
      if (init?.method === 'PUT') {
        race = { ...keep(JSON.parse(String(init.body)) as RaceGoal), version: race.version + 1 }
      }
      return race
    }
    if (path === '/training_status') {
      if (held) await held
      return {
        activities_pending: 0,
        load: {},
        balance: null,
        suggestion: { day: TODAY, days: [], goal: plan },
      }
    }
    throw new HttpError(500, 'Internal Server Error')
  })
}

let wrapper: VueWrapper | undefined

// The plan read after a save is told from the one before it by the time it was read, which a real network keeps
// apart; the clock is moved by hand here.
beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] })
})

afterEach(() => {
  vi.useRealTimers()
  wrapper?.unmount()
  wrapper = undefined
  held = null
  keep = (sent) => sent
})

/** The settings page of the module, opened on `race` as the plan reads it (`plan`). */
async function settings(): Promise<{ w: VueWrapper; router: Router }> {
  serve()
  const pinia = createPinia()
  setActivePinia(pinia)
  useAuthStore().isAuthenticated = true
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      {
        path: '/training-status',
        component: TrainingStatusView,
        children: [
          ...TABS.map((tab) => ({ path: tab, name: `training-status-${tab}`, component: STUB })),
          {
            path: 'settings',
            name: 'training-status-settings',
            component: TrainingStatusSettingsView,
          },
        ],
      },
    ],
  })
  await router.push('/training-status/settings')
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  wrapper = mount(
    { render: () => h(RouterView) },
    {
      global: {
        plugins: [i18n, router, pinia, [VueQueryPlugin, { queryClient }]],
        stubs: {
          IntentCard: true,
          SessionDaysCard: true,
          StrengthSettingsCard: true,
          EasyThresholdCard: true,
        },
      },
    },
  )
  await flushPromises()
  return { w: wrapper, router }
}

const card = (w: VueWrapper) => w.get('#race')
const button = (w: VueWrapper, key: string) =>
  card(w)
    .findAll('button')
    .find((b) => b.text() === i18n.global.t(`trainingStatus.raceGoal.${key}`))!

/** Opens the race for a change, moves it to `day` and saves it; the server's plan then reads `next`. */
async function saveOn(w: VueWrapper, day: string, next: SuggestionGoal | null) {
  plan = next
  vi.setSystemTime(Date.now() + 1000)
  await button(w, 'change').trigger('click')
  await card(w).find('#training-status-race-day').setValue(day)
  await card(w).find('form').trigger('submit')
  await flushPromises()
  await flushPromises()
}

const TAPER = 'Race in 5 days: taper only.'

describe('the line the race card gives once a race is saved', () => {
  it('says the race is in taper only, with the days to go', async () => {
    race = HALF
    plan = planned(HALF.day!, 'general', 8)
    const { w } = await settings()

    await saveOn(w, '2026-12-06', planned('2026-12-06', 'taper', 0))

    expect(card(w).text()).toContain(TAPER)
  })

  it('says how many specific weeks are left, a single one in the singular', async () => {
    race = HALF
    plan = planned(HALF.day!, 'general', 8)
    const { w } = await settings()

    await saveOn(w, '2026-12-20', planned('2026-12-20', 'specific', 1))

    expect(card(w).text()).toContain('Specific preparation: 1 of 8 week left.')
  })

  it('gives no line when the whole preparation is ahead', async () => {
    race = { ...HALF, day: '2026-12-20' }
    plan = planned('2026-12-20', 'specific', 1)
    const { w } = await settings()

    await saveOn(w, '2027-03-14', planned('2027-03-14', 'general', 8))

    expect(card(w).text()).toContain('Mar 14, 2027')
    expect(card(w).text()).not.toContain('Specific preparation')
    expect(card(w).text()).not.toContain('taper only')
  })

  it('waits for the plan read after the save, never the line of the plan before it', async () => {
    race = HALF
    plan = planned(HALF.day!, 'specific', 4)
    const { w } = await settings()
    let release = (): void => {}
    held = new Promise((resolve) => (release = resolve))

    // the same race saved again: the plan already shown names it, but as it read before the save
    await saveOn(w, HALF.day!, planned(HALF.day!, 'specific', 3))
    expect(card(w).text()).not.toContain('Specific preparation')

    release()
    await flushPromises()
    expect(card(w).text()).toContain('Specific preparation: 3 of 8 weeks left.')
  })

  it('gives no line on arrival, without a save, even for a race in taper', async () => {
    race = { ...HALF, day: '2026-12-06' }
    plan = planned('2026-12-06', 'taper', 0)
    const { w } = await settings()

    expect(card(w).text()).toContain('Dec 6, 2026')
    expect(card(w).text()).not.toContain('taper only')
  })

  it('gives no line, and no error, when the plan read does not carry the weeks', async () => {
    race = HALF
    plan = planned(HALF.day!, 'general', 8)
    const { w } = await settings()
    const older: Partial<SuggestionGoal> = planned('2026-12-06', 'taper', 0)
    delete older.specific_weeks
    delete older.specific_weeks_left

    await saveOn(w, '2026-12-06', older as SuggestionGoal)

    expect(card(w).text()).toContain('Dec 6, 2026')
    expect(card(w).text()).not.toContain('taper only')
    expect(card(w).find('[role="alert"]').exists()).toBe(false)
  })

  it('is gone once the race is removed', async () => {
    race = HALF
    plan = planned(HALF.day!, 'general', 8)
    const { w } = await settings()
    await saveOn(w, '2026-12-06', planned('2026-12-06', 'taper', 0))
    expect(card(w).text()).toContain(TAPER)

    plan = null
    await button(w, 'remove').trigger('click')
    await flushPromises()
    await flushPromises()

    expect(card(w).text()).not.toContain('taper only')
  })

  it('is gone once the form is opened again, and a new save gives it again', async () => {
    race = HALF
    plan = planned(HALF.day!, 'general', 8)
    const { w } = await settings()
    await saveOn(w, '2026-12-06', planned('2026-12-06', 'taper', 0))
    expect(card(w).text()).toContain(TAPER)

    await button(w, 'change').trigger('click')
    expect(card(w).text()).not.toContain('taper only')
    await button(w, 'cancel').trigger('click')
    expect(card(w).text()).not.toContain('taper only')

    // the change button is pressed again by `saveOn`
    await saveOn(w, '2026-12-02', planned('2026-12-02', 'taper', 0))
    expect(card(w).text()).toContain('Race in 1 day: taper only.')
  })

  it('is decided on the race the server saved, a 21 km at another distance being the half', async () => {
    race = HALF
    plan = planned(HALF.day!, 'general', 8)
    keep = (sent) =>
      sent.kind === 'road' && sent.distance_m === 21000
        ? { ...sent, kind: 'half', distance_m: 21097.5 }
        : sent
    const { w } = await settings()
    plan = planned('2026-12-06', 'taper', 0)
    vi.setSystemTime(Date.now() + 1000)
    await button(w, 'change').trigger('click')
    await card(w).find('#training-status-race-day').setValue('2026-12-06')
    await card(w).find('#training-status-race-kind').setValue('road')
    await card(w).find('#training-status-race-km').setValue('21')
    await card(w).find('form').trigger('submit')
    await flushPromises()
    await flushPromises()

    expect(race.kind).toBe('half')
    expect(card(w).text()).toContain(TAPER)
  })

  it('is decided on the distance the server saved, for two races at another distance the same day', async () => {
    /** The card once a 15 km is saved and the plan reads another distance of `metres` that day. */
    async function savedAgainst(metres: number): Promise<string> {
      race = { ...HALF, kind: 'road', distance_m: 15000 }
      plan = planned(HALF.day!, 'general', 8)
      const { w } = await settings()
      await saveOn(w, '2026-12-06', {
        ...planned('2026-12-06', 'taper', 0),
        kind: 'road',
        distance_m: metres,
      })
      const text = card(w).text()
      w.unmount()
      wrapper = undefined
      return text
    }

    expect(await savedAgainst(15000)).toContain(TAPER)
    expect(await savedAgainst(12000)).not.toContain('taper only')
  })

  it('is not shown again after leaving the settings and coming back', async () => {
    race = HALF
    plan = planned(HALF.day!, 'general', 8)
    const { w, router } = await settings()
    await saveOn(w, '2026-12-06', planned('2026-12-06', 'taper', 0))
    expect(card(w).text()).toContain(TAPER)

    await router.push('/training-status/week')
    await flushPromises()
    expect(w.find('#race').exists()).toBe(false)
    await router.push('/training-status/settings')
    await flushPromises()

    expect(card(w).text()).toContain('Dec 6, 2026')
    expect(card(w).text()).not.toContain('taper only')
  })
})

describe('the line for a race saved, as the plan reads it', () => {
  const SAVED = { day: '2026-12-06', kind: 'half' as const }

  it('is the days to go when only the taper is left, from the day before the race', () => {
    expect(racePlanLine(SAVED, planned('2026-12-06', 'taper', 0))).toEqual({ days: 5 })
    expect(racePlanLine(SAVED, { ...planned('2026-12-06', 'race', 0), days_left: 1 })).toEqual({
      days: 1,
    })
    expect(racePlanLine(SAVED, { ...planned('2026-12-06', 'race', 0), days_left: 0 })).toBe(null)
  })

  it('is the specific weeks left once the specific preparation has begun, not before', () => {
    expect(racePlanLine(SAVED, planned('2026-12-06', 'specific', 3, 6))).toEqual({
      left: 3,
      total: 6,
    })
    expect(racePlanLine(SAVED, planned('2026-12-06', 'specific', 6, 6))).toBe(null)
    expect(racePlanLine(SAVED, planned('2026-12-06', 'general', 8))).toBe(null)
  })

  it('is nothing for another race, without a plan, or without the weeks', () => {
    expect(racePlanLine(SAVED, planned('2026-12-13', 'taper', 0))).toBe(null)
    expect(racePlanLine(SAVED, { ...planned('2026-12-06', 'taper', 0), kind: '10k' })).toBe(null)
    expect(racePlanLine(SAVED, null)).toBe(null)
    const older: Partial<SuggestionGoal> = planned('2026-12-06', 'taper', 0)
    delete older.specific_weeks_left
    expect(racePlanLine(SAVED, older as SuggestionGoal)).toBe(null)
  })

  it('is nothing for a race at another distance the same day, when the plan gives its distance', () => {
    const road = { day: '2026-12-06', kind: 'road' as const, distance_m: 15000 }
    const shown = { ...planned('2026-12-06', 'taper', 0), kind: 'road' as const }
    expect(racePlanLine(road, { ...shown, distance_m: 15000 })).toEqual({ days: 5 })
    expect(racePlanLine(road, { ...shown, distance_m: 12000 })).toBe(null)
    expect(racePlanLine(road, shown)).toEqual({ days: 5 })
  })
})
