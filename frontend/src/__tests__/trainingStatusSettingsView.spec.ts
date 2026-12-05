import { afterEach, describe, expect, it, vi } from 'vitest'

import { flushPromises, mount } from '@vue/test-utils'
import { ref, type Ref } from 'vue'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'

import type { SuggestionGoal, TrainingStatus } from '@/features/trainingStatus/types'

import i18n from '@/i18n'
import RaceGoalCard from '@/features/trainingStatus/components/RaceGoalCard.vue'
import TrainingStatusSettingsView from '@/features/trainingStatus/views/TrainingStatusSettingsView.vue'

let status: TrainingStatus | undefined
// whether each query the page shows is still on its first load, the status first
const loading = {
  status: ref(false),
  days: ref(false),
  strength: ref(false),
  intent: ref(false),
  goal: ref(false),
}
const pendingQuery = (pending: Ref<boolean>) => ({ data: ref(undefined), isPending: pending })

// Only the server seam is replaced: the page reads the status as fetched.
vi.mock('@/features/trainingStatus/composables/useTrainingStatus', async (importOriginal) => ({
  ...(await importOriginal<
    typeof import('@/features/trainingStatus/composables/useTrainingStatus')
  >()),
  useTrainingStatusQuery: () => ({
    data: ref(status),
    isPending: loading.status,
    isError: ref(false),
    refetch: vi.fn<() => void>(),
  }),
  useSessionDaysQuery: () => pendingQuery(loading.days),
  useStrengthSettingsQuery: () => pendingQuery(loading.strength),
  useIntentQuery: () => pendingQuery(loading.intent),
  useGoalQuery: () => pendingQuery(loading.goal),
}))

const GOAL: SuggestionGoal = {
  kind: 'half',
  day: '2027-01-15',
  days_left: 45,
  phase: 'specific',
  expected_seconds: 5520,
  low_seconds: 5340,
  high_seconds: 5760,
}

const STUB = { render: () => null }

function moduleRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/week', name: 'training-status-week', component: STUB },
      { path: '/settings', name: 'training-status-settings', component: STUB },
    ],
  })
}

let wrapper: ReturnType<typeof mount> | undefined

afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
  window.history.replaceState(null, '')
  for (const pending of Object.values(loading)) pending.value = false
  document.getElementById('race')?.remove()
})

async function mountSettings(hash = '') {
  status = {
    activities_pending: 0,
    load: {},
    suggestion: { day: '2026-12-01', goal: GOAL },
  } as unknown as TrainingStatus
  const router = moduleRouter()
  await router.push({ name: 'training-status-settings', hash })
  wrapper = mount(TrainingStatusSettingsView, {
    global: {
      plugins: [i18n, router, createPinia()],
      stubs: {
        RaceGoalCard: true,
        SessionDaysCard: true,
        StrengthSettingsCard: true,
        IntentCard: true,
      },
    },
  })
  await flushPromises()
  return { router, w: wrapper }
}

describe('the settings page', () => {
  it('holds the four setting cards: days, strength, state of mind, then the race', async () => {
    const { w } = await mountSettings()

    const html = w.html()
    const at = [
      'session-days-card-stub',
      'strength-settings-card-stub',
      'intent-card-stub',
      'race-goal-card-stub',
    ].map((card) => html.indexOf(`<${card}`))
    expect(at.every((i) => i > -1)).toBe(true)
    expect([...at].sort((a, b) => a - b)).toEqual(at)
  })

  it('gives the race card the day and the race of the suggestion', async () => {
    const { w } = await mountSettings()

    const race = w.findComponent(RaceGoalCard)
    expect(race.props()).toMatchObject({ today: '2026-12-01', shown: GOAL })
  })

  it('is titled settings, with an arrow back to the week when opened first', async () => {
    const { router, w } = await mountSettings()
    const push = vi.spyOn(router, 'push')

    expect(w.find('h2').text()).toBe(i18n.global.t('trainingStatus.settings.title'))
    await w.get('button[aria-label="Back"]').trigger('click')
    expect(push).toHaveBeenCalledWith({ name: 'training-status-week' })
  })
})

describe('the settings page opened on an anchor', () => {
  // the stubbed race card carries no id, so the anchor is put on the page by hand
  function raceAnchor() {
    const race = document.createElement('div')
    race.id = 'race'
    race.scrollIntoView = vi.fn<() => void>()
    document.body.append(race)
    return race.scrollIntoView
  }

  it('scrolls to it once every query the page shows has loaded, not before', async () => {
    const scroll = raceAnchor()
    for (const pending of Object.values(loading)) pending.value = true
    await mountSettings('#race')

    for (const pending of Object.values(loading)) {
      expect(scroll).not.toHaveBeenCalled()
      pending.value = false
      await flushPromises()
    }
    expect(scroll).toHaveBeenCalledTimes(1)
  })

  it('leaves the page alone once the reader has touched it while it loaded', async () => {
    const scroll = raceAnchor()
    loading.days.value = true
    await mountSettings('#race')

    window.dispatchEvent(new Event('touchstart'))
    loading.days.value = false
    await flushPromises()
    expect(scroll).not.toHaveBeenCalled()
  })

  it("leaves the router's scroll alone when nothing was loading on arrival", async () => {
    const scroll = raceAnchor()
    await mountSettings('#race')

    loading.days.value = true
    await flushPromises()
    loading.days.value = false
    await flushPromises()
    expect(scroll).not.toHaveBeenCalled()
  })

  it('does not scroll when opened without an anchor', async () => {
    const scroll = raceAnchor()
    loading.goal.value = true
    await mountSettings()

    loading.goal.value = false
    await flushPromises()
    expect(scroll).not.toHaveBeenCalled()
  })
})
