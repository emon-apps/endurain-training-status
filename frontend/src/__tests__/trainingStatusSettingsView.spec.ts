import { afterEach, describe, expect, it, vi } from 'vitest'

import { flushPromises, mount } from '@vue/test-utils'
import { ref, type Ref } from 'vue'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'

import type {
  Athlete,
  Balance,
  SuggestionGoal,
  TrainingStatus,
} from '@/features/trainingStatus/types'

import i18n from '@/i18n'
import RaceGoalCard from '@/features/trainingStatus/components/RaceGoalCard.vue'
import { useCardOrderStore } from '@/features/trainingStatus/stores/cardOrder'
import TrainingStatusSettingsView from '@/features/trainingStatus/views/TrainingStatusSettingsView.vue'

let status: TrainingStatus | undefined
// whether each query the page shows is still on its first load, the status first
const loading = {
  status: ref(false),
  days: ref(false),
  strength: ref(false),
  intent: ref(false),
  goal: ref(false),
  declaredLevel: ref(false),
  profile: ref(false),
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
    dataUpdatedAt: ref(1),
  }),
  useSessionDaysQuery: () => pendingQuery(loading.days),
  useStrengthSettingsQuery: () => pendingQuery(loading.strength),
  useIntentQuery: () => pendingQuery(loading.intent),
  useGoalQuery: () => pendingQuery(loading.goal),
  useDeclaredLevelQuery: () => pendingQuery(loading.declaredLevel),
}))
vi.mock('@/features/profile/composables/useProfile', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/profile/composables/useProfile')>()),
  useProfileQuery: () => pendingQuery(loading.profile),
}))

const GOAL: SuggestionGoal = {
  kind: 'half',
  day: '2027-01-15',
  days_left: 45,
  phase: 'specific',
  expected_seconds: 5520,
  low_seconds: 5340,
  high_seconds: 5760,
  target_seconds: null,
  specific_weeks: 8,
  specific_weeks_left: 4,
}

const race = (seconds: number) => ({ seconds, low: seconds - 60, high: seconds + 60, pace: 240 })
const PREDICTIONS = { '5k': race(1200), '10k': race(2500), half: race(5520), marathon: race(11600) }

const BALANCE = { easy_hr: 151, easy_hr_entered: false, easy_hr_given: null } as Balance

const ATHLETE: Athlete = {
  hr_max: 186,
  hr_max_source: 'profile',
  hr_max_observed: null,
  hr_max_exceeded: false,
  hr_rest: 52,
  hr_rest_measured: true,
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
  document.getElementById('easy-hr')?.remove()
  localStorage.clear()
})

async function mountSettings(
  hash = '',
  balance: Balance | null = BALANCE,
  suggestion = true,
  predicted = true,
  athlete: Athlete | null = ATHLETE,
) {
  status = {
    activities_pending: 0,
    load: {},
    balance,
    ...(athlete && { athlete }),
    suggestion: suggestion ? { day: '2026-12-01', goal: GOAL } : null,
    ...(predicted && { predictions: { races: PREDICTIONS } }),
  } as unknown as TrainingStatus
  const router = moduleRouter()
  await router.push({ name: 'training-status-settings', hash })
  const pinia = createPinia()
  setActivePinia(pinia)
  wrapper = mount(TrainingStatusSettingsView, {
    global: {
      plugins: [i18n, router, pinia],
      stubs: {
        RaceGoalCard: true,
        DeclaredLevelCard: true,
        SessionDaysCard: true,
        StrengthSettingsCard: true,
        IntentCard: true,
        MaxHeartRateCard: true,
        EasyThresholdCard: true,
      },
    },
  })
  await flushPromises()
  return { router, w: wrapper }
}

describe('the settings page', () => {
  it('holds the seven setting cards: the race, the level, state of mind, days, max heart rate, first threshold, then strength', async () => {
    const { w } = await mountSettings()

    const html = w.html()
    const at = [
      'race-goal-card-stub',
      'declared-level-card-stub',
      'intent-card-stub',
      'session-days-card-stub',
      'max-heart-rate-card-stub',
      'easy-threshold-card-stub',
      'strength-settings-card-stub',
    ].map((card) => html.indexOf(`<${card}`))
    expect(at.every((i) => i > -1)).toBe(true)
    expect([...at].sort((a, b) => a - b)).toEqual(at)
  })

  it('gives the first threshold card the balance, and leaves it out without one', async () => {
    const { w } = await mountSettings()
    expect(w.find('easy-threshold-card-stub').attributes('balance')).toBeDefined()
    wrapper!.unmount()

    const { w: without } = await mountSettings('', null)
    expect(without.find('easy-threshold-card-stub').exists()).toBe(false)
    expect(without.find('strength-settings-card-stub').exists()).toBe(true)
  })

  it('gives the max heart rate card the athlete, and leaves it out without one', async () => {
    const { w } = await mountSettings()
    expect(w.find('max-heart-rate-card-stub').attributes('athlete')).toBeDefined()
    wrapper!.unmount()

    const { w: without } = await mountSettings('', BALANCE, true, true, null)
    expect(without.find('max-heart-rate-card-stub').exists()).toBe(false)
    expect(without.find('easy-threshold-card-stub').exists()).toBe(true)
  })

  it('gives the race card the day and the race of the suggestion', async () => {
    const { w } = await mountSettings()

    const race = w.findComponent(RaceGoalCard)
    expect(race.props()).toMatchObject({ today: '2026-12-01', shown: GOAL })
  })

  it("gives the race card today's predictions, and none when the status carries none", async () => {
    const { w } = await mountSettings()
    expect(w.findComponent(RaceGoalCard).props('predictions')).toEqual(PREDICTIONS)
    wrapper!.unmount()

    const { w: without } = await mountSettings('', BALANCE, true, false)
    expect(without.findComponent(RaceGoalCard).props('predictions')).toBeUndefined()
  })

  it('is titled settings, with an arrow back to the week when opened first', async () => {
    const { router, w } = await mountSettings()
    const push = vi.spyOn(router, 'push')

    expect(w.find('h2').text()).toBe(i18n.global.t('trainingStatus.settings.title'))
    await w.get('button[aria-label="Back"]').trigger('click')
    expect(push).toHaveBeenCalledWith({ name: 'training-status-week' })
  })
})

describe('putting the cards back in the default order', () => {
  const STORED = 'endurain:trainingStatusCardOrder'
  const RESET = i18n.global.t('trainingStatus.settings.resetCards')
  const resetButton = (w: ReturnType<typeof mount>) =>
    w.findAll('button').filter((button) => button.text() === RESET)

  function arrangeTwoScreens() {
    localStorage.setItem(
      STORED,
      '{"week":["load","figures","review","days"],"load":["recent","tiles","spikes","chart","intensity"]}',
    )
  }

  it('offers nothing while every screen is in the default order', async () => {
    const { w } = await mountSettings()
    expect(resetButton(w)).toHaveLength(0)
  })

  it('offers it last on the page once a screen is arranged', async () => {
    arrangeTwoScreens()
    const { w } = await mountSettings()

    expect(resetButton(w)).toHaveLength(1)
    expect(w.get('section').element.lastElementChild).toBe(resetButton(w)[0]!.element)
  })

  it('puts every screen back, forgets the kept order and goes once pressed', async () => {
    arrangeTwoScreens()
    const { w } = await mountSettings()
    expect(resetButton(w)).toHaveLength(1)

    await resetButton(w)[0]!.trigger('click')
    const store = useCardOrderStore()
    expect(store.arranged).toBe(false)
    expect(store.orderOf('week')).toEqual(['figures', 'review', 'days', 'load'])
    expect(store.orderOf('load')).toEqual(['tiles', 'spikes', 'chart', 'intensity', 'recent'])
    expect(localStorage.getItem(STORED)).toBeNull()
    expect(resetButton(w)).toHaveLength(0)
  })

  it('offers it without a suggestion, when no setting card shows', async () => {
    arrangeTwoScreens()
    const { w } = await mountSettings('', BALANCE, false)

    expect(w.find('race-goal-card-stub').exists()).toBe(false)
    expect(resetButton(w)).toHaveLength(1)
  })
})

describe('the settings page opened on an anchor', () => {
  // the stubbed threshold card carries no id, so the anchor is put on the page by hand
  function thresholdAnchor() {
    const card = document.createElement('div')
    card.id = 'easy-hr'
    card.scrollIntoView = vi.fn<() => void>()
    document.body.append(card)
    return card.scrollIntoView
  }

  it('scrolls to it once every query the page shows has loaded, not before', async () => {
    const scroll = thresholdAnchor()
    for (const pending of Object.values(loading)) pending.value = true
    await mountSettings('#easy-hr')

    for (const pending of Object.values(loading)) {
      expect(scroll).not.toHaveBeenCalled()
      pending.value = false
      await flushPromises()
    }
    expect(scroll).toHaveBeenCalledTimes(1)
    // with no argument the card's own scroll margin keeps it below the top bar
    expect(scroll).toHaveBeenCalledWith()
  })

  it('leaves the page alone once the reader has touched it while it loaded', async () => {
    const scroll = thresholdAnchor()
    loading.days.value = true
    await mountSettings('#easy-hr')

    window.dispatchEvent(new Event('touchstart'))
    loading.days.value = false
    await flushPromises()
    expect(scroll).not.toHaveBeenCalled()
  })

  it("leaves the router's scroll alone when nothing was loading on arrival", async () => {
    const scroll = thresholdAnchor()
    await mountSettings('#easy-hr')

    loading.days.value = true
    await flushPromises()
    loading.days.value = false
    await flushPromises()
    expect(scroll).not.toHaveBeenCalled()
  })

  it('does not scroll when opened without an anchor', async () => {
    const scroll = thresholdAnchor()
    loading.goal.value = true
    await mountSettings()

    loading.goal.value = false
    await flushPromises()
    expect(scroll).not.toHaveBeenCalled()
  })
})
