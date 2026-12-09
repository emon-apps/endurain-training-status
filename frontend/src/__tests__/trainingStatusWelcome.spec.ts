import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { flushPromises, mount, RouterLinkStub } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { ref } from 'vue'

import type { DeclaredLevel } from '@/features/trainingStatus/types'

import i18n from '@/i18n'
import { HttpError, apiFetch } from '@/services/http'
import { queryKeys } from '@/services/queryKeys'
import HeartRateCard from '@/features/trainingStatus/components/HeartRateCard.vue'
import RaceGoalCard from '@/features/trainingStatus/components/RaceGoalCard.vue'
import StatusGate from '@/features/trainingStatus/components/StatusGate.vue'
import WelcomeQuestions from '@/features/trainingStatus/components/WelcomeQuestions.vue'
import TrainingStatusOverviewView from '@/features/trainingStatus/views/TrainingStatusOverviewView.vue'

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

const LEVEL = '/training_status/declared-level'
const TODAY = '2026-12-08'
const NONE = { race_kind: null, race_seconds: null, race_day: null, vma_kmh: null, vma_day: null }
const race = (seconds: number) => ({ seconds, low: seconds - 60, high: seconds + 60, pace: 240 })
const PREDICTIONS = { '5k': race(1200), '10k': race(2500), half: race(5520), marathon: race(11600) }
const PROFILE = {
  id: '0b7a0c1e-0000-4000-8000-000000000001',
  version: 4,
  name: 'Runner',
  username: 'runner',
  email: 'runner@example.org',
  birthdate: null as string | null,
  max_heart_rate: null as number | null,
  gender: 'male',
  units: 'metric',
  currency: 'euro',
  preferred_language: 'en',
  first_day_of_week: 'monday',
  access_type: 'regular',
  has_local_password: true,
  mfa_enabled: false,
}

interface Server {
  /** The declared level each GET answers, in turn; the last one repeats. */
  levels: DeclaredLevel[]
  /** The answer to a PUT of the level: the stored level at its next version, or a refusal. */
  levelWrite: 'ok' | 'offline' | 412
  profiles: (typeof PROFILE)[]
  profileWrite: 'ok' | 412
  /** The status, without `load`: an account with nothing analysed yet. */
  status: object
  /** A write, as `method path`, whose next send waits for `release()`. */
  held?: string
}

let server: Server
let release: () => void = () => {}

function level(version: number, fields = NONE): DeclaredLevel {
  return { ...fields, version }
}

function routeApi() {
  let levelReads = 0
  let profileReads = 0
  vi.mocked(apiFetch).mockImplementation((path, init) => {
    const method = init?.method ?? 'GET'
    if (server.held === `${method} ${path}`) {
      server.held = undefined
      return new Promise<void>((resolve) => (release = resolve)).then(() => answer(path, init))
    }
    return answer(path, init)
  })

  function answer(path: string, init?: RequestInit): Promise<unknown> {
    const method = init?.method ?? 'GET'
    if (path === LEVEL && method === 'GET') {
      const read = server.levels[Math.min(levelReads, server.levels.length - 1)]!
      levelReads += 1
      return Promise.resolve(read)
    }
    if (path === LEVEL && method === 'PUT') {
      if (server.levelWrite === 'offline') return Promise.reject(new HttpError(0, 'Unreachable'))
      if (server.levelWrite === 412) return Promise.reject(new HttpError(412, 'Precondition'))
      const sent = JSON.parse(String(init?.body)) as typeof NONE
      const stored = server.levels[server.levels.length - 1]!
      const saved = { ...sent, version: stored.version + 1 }
      server.levels = [saved]
      levelReads = 0
      return Promise.resolve(saved)
    }
    if (path === '/profile' && method === 'GET') {
      const read = server.profiles[Math.min(profileReads, server.profiles.length - 1)]!
      profileReads += 1
      return Promise.resolve(read)
    }
    if (path === '/profile' && method === 'PATCH') {
      if (server.profileWrite === 412) return Promise.reject(new HttpError(412, 'Precondition'))
      return Promise.resolve(undefined)
    }
    if (path === '/training_status') return Promise.resolve(server.status)
    if (path === '/training_status/goal') {
      return Promise.resolve({
        day: null,
        kind: null,
        distance_m: null,
        ascent_m: null,
        target_seconds: null,
        version: 0,
      })
    }
    if (path === '/training_status/session-days') {
      return Promise.resolve({
        vo2max: null,
        threshold: null,
        hills: null,
        runs_per_week: null,
        version: 0,
      })
    }
    return Promise.reject(new Error(`unexpected ${method} ${path}`))
  }
}

function calls(method: string, path: string) {
  const all = vi.mocked(apiFetch).mock.calls
  return all.filter(([p, init]) => p === path && (init?.method ?? 'GET') === method)
}

const t = (key: string) => i18n.global.t(key)

function global(queryClient = new QueryClient()) {
  return {
    plugins: [i18n, [VueQueryPlugin, { queryClient }]] as never,
    stubs: { RouterLink: RouterLinkStub },
  }
}

async function panel(queryClient?: QueryClient) {
  routeApi()
  const wrapper = mount(WelcomeQuestions, { global: global(queryClient) })
  await flushPromises()
  return wrapper
}

const shown = (wrapper: ReturnType<typeof mount>) => wrapper.find('[data-test="welcome"]').exists()

function doneButton(wrapper: ReturnType<typeof mount>) {
  return wrapper.findAll('button').find((b) => b.text() === t('trainingStatus.welcome.done'))!
}

async function saveLevelInCard(wrapper: ReturnType<typeof mount>) {
  await wrapper.find('#training-status-level-vma').setValue('16.5')
  await wrapper.find('#training-status-level-vma-day').setValue('2026-11-01')
  await wrapper.find('#level form').trigger('submit')
  await flushPromises()
}

beforeEach(() => {
  vi.mocked(apiFetch).mockReset()
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(new Date(`${TODAY}T12:00:00`))
  server = {
    levels: [level(0)],
    levelWrite: 'ok',
    profiles: [PROFILE],
    profileWrite: 'ok',
    status: { activities_pending: 0, activities_total: 0 },
  }
})
afterEach(() => {
  vi.useRealTimers()
})

describe('the questions of a first visit', () => {
  it('asks its four questions while the level was never saved', async () => {
    const wrapper = await panel()

    expect(shown(wrapper)).toBe(true)
    const headings = wrapper.findAll('h3').map((h) => h.text())
    expect(headings).toEqual(
      expect.arrayContaining([
        t('trainingStatus.declaredLevel.title'),
        t('trainingStatus.raceGoal.title'),
        t('trainingStatus.sessionDays.title'),
        t('trainingStatus.welcome.heartRate'),
      ]),
    )
    expect(wrapper.text()).toContain(t('trainingStatus.welcome.title'))
    expect(wrapper.text()).toContain(t('trainingStatus.welcome.optional'))
  })

  it("gives the race card today's predictions, and none when the status carries none", async () => {
    server.status = {
      activities_pending: 0,
      activities_total: 0,
      predictions: { races: PREDICTIONS },
    }
    const wrapper = await panel()
    expect(wrapper.findComponent(RaceGoalCard).props('predictions')).toEqual(PREDICTIONS)
    wrapper.unmount()

    server.status = { activities_pending: 0, activities_total: 0 }
    const without = await panel()
    expect(without.findComponent(RaceGoalCard).props('predictions')).toBeUndefined()
  })

  it('asks nothing once the level was saved, even empty', async () => {
    server.levels = [level(1)]
    const wrapper = await panel()

    expect(shown(wrapper)).toBe(false)
    expect(wrapper.text()).not.toContain(t('trainingStatus.welcome.title'))
  })

  it('asks once a read again finds the level never saved, after a first read that had it', async () => {
    server.levels = [level(1), level(0)]
    const queryClient = new QueryClient()
    const wrapper = await panel(queryClient)
    expect(shown(wrapper)).toBe(false)

    await queryClient.invalidateQueries({ queryKey: queryKeys.trainingStatus.declaredLevel() })
    await flushPromises()

    expect(shown(wrapper)).toBe(true)
  })

  it('hides once a read again finds the level saved elsewhere, after a first read that had it never saved', async () => {
    const queryClient = new QueryClient()
    const wrapper = await panel(queryClient)
    expect(shown(wrapper)).toBe(true)

    server.levels = [level(1)]
    await queryClient.invalidateQueries({ queryKey: queryKeys.trainingStatus.declaredLevel() })
    await flushPromises()

    expect(shown(wrapper)).toBe(false)
  })

  it('"Done" saves the empty level at version 0, then asks no more', async () => {
    const wrapper = await panel()

    await doneButton(wrapper).trigger('click')
    await flushPromises()

    expect(calls('PUT', LEVEL)).toEqual([
      [LEVEL, { method: 'PUT', headers: { 'If-Match': '"0"' }, body: JSON.stringify(NONE) }],
    ])
    expect(shown(wrapper)).toBe(false)
  })

  it('"Done" never writes the profile', async () => {
    const wrapper = await panel()

    await doneButton(wrapper).trigger('click')
    await flushPromises()

    expect(calls('PATCH', '/profile')).toEqual([])
  })

  it('keeps the other questions once the level is saved in its card, and "Done" then sends nothing', async () => {
    const wrapper = await panel()

    await wrapper.find('#training-status-level-vma').setValue('16.5')
    await wrapper.find('#training-status-level-vma-day').setValue('2026-11-01')
    await wrapper.find('#level form').trigger('submit')
    await flushPromises()
    expect(calls('PUT', LEVEL)).toHaveLength(1)
    expect(server.levels[server.levels.length - 1]!.version).toBe(1)
    expect(shown(wrapper)).toBe(true)

    await doneButton(wrapper).trigger('click')
    await flushPromises()

    expect(calls('PUT', LEVEL)).toHaveLength(1)
    expect(shown(wrapper)).toBe(false)
  })

  it('keeps the other questions once the level saved in its card has left the mutation cache', async () => {
    const queryClient = new QueryClient()
    const wrapper = await panel(queryClient)

    await saveLevelInCard(wrapper)
    expect(server.levels[server.levels.length - 1]!.version).toBe(1)
    queryClient.getMutationCache().clear()
    await flushPromises()

    expect(shown(wrapper)).toBe(true)
  })

  it('asks nothing at a saved level for a level saved in its card before the panel was shown', async () => {
    const queryClient = new QueryClient()
    const first = await panel(queryClient)
    await saveLevelInCard(first)
    first.unmount()

    vi.setSystemTime(new Date(`${TODAY}T12:00:01`))
    const second = mount(WelcomeQuestions, { global: global(queryClient) })
    await flushPromises()

    expect(shown(second)).toBe(false)
  })

  it('"Done" waits while a level saved in its card is on its way, then sends nothing', async () => {
    const wrapper = await panel()
    server.held = `PUT ${LEVEL}`

    await saveLevelInCard(wrapper)
    expect(calls('PUT', LEVEL)).toHaveLength(1)
    expect(doneButton(wrapper).attributes('disabled')).toBeDefined()
    await doneButton(wrapper).trigger('click')
    release()
    await flushPromises()

    expect(calls('PUT', LEVEL)).toHaveLength(1)
    expect(server.levels[server.levels.length - 1]!.vma_kmh).toBe(16.5)
    expect(shown(wrapper)).toBe(true)
  })

  it('stays with a message when "Done" cannot be saved', async () => {
    server.levelWrite = 'offline'
    const wrapper = await panel()

    await doneButton(wrapper).trigger('click')
    await flushPromises()

    expect(calls('PUT', LEVEL)).toHaveLength(1)
    expect(shown(wrapper)).toBe(true)
    expect(wrapper.find('[data-test="welcome"] > [role="alert"]').text()).toBe(
      t('trainingStatus.sessionDays.error'),
    )
  })

  it('closes on a 412 to "Done" once the read again finds the level saved elsewhere', async () => {
    server.levelWrite = 412
    const wrapper = await panel()
    server.levels = [level(2)]

    await doneButton(wrapper).trigger('click')
    await flushPromises()

    expect(shown(wrapper)).toBe(false)
  })
})

describe('the heart rate question', () => {
  async function card(queryClient = new QueryClient()) {
    routeApi()
    const wrapper = mount(HeartRateCard, { global: global(queryClient) })
    await flushPromises()
    return wrapper
  }

  const birthdate = (wrapper: ReturnType<typeof mount>) =>
    wrapper.find<HTMLInputElement>('#training-status-welcome-birthdate')
  const maxHr = (wrapper: ReturnType<typeof mount>) =>
    wrapper.find<HTMLInputElement>('#training-status-welcome-max-hr')

  it('shows the birth date and max heart rate the profile holds', async () => {
    server.profiles = [{ ...PROFILE, birthdate: '1984-03-02', max_heart_rate: 186 }]
    const wrapper = await card()

    expect(wrapper.find('h3').text()).toBe(t('trainingStatus.welcome.heartRate'))
    expect(birthdate(wrapper).element.value).toBe('1984-03-02')
    expect(maxHr(wrapper).element.value).toBe('186')
  })

  it('sends only the birth date when it alone is filled, at the version read', async () => {
    const wrapper = await card()

    await birthdate(wrapper).setValue('1984-03-02')
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(calls('PATCH', '/profile')).toEqual([
      [
        '/profile',
        {
          method: 'PATCH',
          headers: { 'If-Match': '"4"' },
          body: JSON.stringify({ birthdate: '1984-03-02' }),
        },
      ],
    ])
  })

  it('sends nothing and says why for a max heart rate out of bounds', async () => {
    const wrapper = await card()

    await maxHr(wrapper).setValue('300')
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(calls('PATCH', '/profile')).toEqual([])
    expect(wrapper.text()).toContain(t('settings.users.form.maxHeartRateInvalid'))
  })

  it('sends only the max heart rate when the birth date held is cleared', async () => {
    server.profiles = [{ ...PROFILE, birthdate: '1984-03-02', max_heart_rate: 186 }]
    const wrapper = await card()

    await birthdate(wrapper).setValue('')
    await maxHr(wrapper).setValue('190')
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(calls('PATCH', '/profile')).toEqual([
      [
        '/profile',
        {
          method: 'PATCH',
          headers: { 'If-Match': '"4"' },
          body: JSON.stringify({ max_heart_rate: 190 }),
        },
      ],
    ])
  })

  it('sends nothing and says why for a max heart rate that is not a whole number', async () => {
    const wrapper = await card()

    await maxHr(wrapper).setValue('180.5')
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(calls('PATCH', '/profile')).toEqual([])
    expect(wrapper.text()).toContain(t('settings.users.form.maxHeartRateInvalid'))
  })

  it('sends nothing and says why for a max heart rate that cannot be read', async () => {
    const wrapper = await card()
    const field = maxHr(wrapper)
    expect(field.attributes('type')).toBe('number')
    // jsdom never flags `badInput`; a browser does, and shows the number field empty.
    Object.defineProperty(field.element, 'validity', { value: { badInput: true } })

    await birthdate(wrapper).setValue('1984-03-02')
    await field.setValue('')
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(calls('PATCH', '/profile')).toEqual([])
    expect(wrapper.text()).toContain(t('settings.users.form.maxHeartRateInvalid'))
  })

  it('sends nothing and says why for a birth date to come', async () => {
    const wrapper = await card()

    await birthdate(wrapper).setValue('2026-12-09')
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(calls('PATCH', '/profile')).toEqual([])
    expect(wrapper.text()).toContain(t('trainingStatus.welcome.birthdateFuture'))
  })

  it('shows the value the server holds after a 412', async () => {
    server.profileWrite = 412
    server.profiles = [PROFILE, { ...PROFILE, version: 5, max_heart_rate: 192 }]
    const wrapper = await card()

    await maxHr(wrapper).setValue('180')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    await flushPromises()

    expect(calls('PATCH', '/profile')).toHaveLength(1)
    expect(maxHr(wrapper).element.value).toBe('192')
  })

  it('reads the status again once saved', async () => {
    const queryClient = new QueryClient()
    const invalidateQueries = vi.spyOn(queryClient, 'invalidateQueries')
    const wrapper = await card(queryClient)

    await maxHr(wrapper).setValue('186')
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(calls('PATCH', '/profile')).toHaveLength(1)
    expect(invalidateQueries).toHaveBeenCalledWith(
      expect.objectContaining({ queryKey: queryKeys.trainingStatus.status() }),
    )
  })

  it('reads the status again once saved, even with the card gone before the answer', async () => {
    const queryClient = new QueryClient()
    const invalidateQueries = vi.spyOn(queryClient, 'invalidateQueries')
    const wrapper = await card(queryClient)
    server.held = 'PATCH /profile'

    await maxHr(wrapper).setValue('186')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    wrapper.unmount()
    release()
    await flushPromises()

    expect(calls('PATCH', '/profile')).toHaveLength(1)
    expect(invalidateQueries).toHaveBeenCalledWith(
      expect.objectContaining({ queryKey: queryKeys.trainingStatus.status() }),
    )
  })
})

describe('where the questions are asked', () => {
  async function gate(welcome?: boolean) {
    routeApi()
    const wrapper = mount(StatusGate, {
      props: welcome === undefined ? { title: 'Today' } : { title: 'Today', welcome },
      global: global(),
    })
    await flushPromises()
    return wrapper
  }

  it('asks above the empty page of an account with nothing analysed', async () => {
    const wrapper = await gate(true)

    expect(shown(wrapper)).toBe(true)
    expect(wrapper.text()).toContain(t('trainingStatus.empty.title'))
    const html = wrapper.html()
    expect(html.indexOf('data-test="welcome"')).toBeLessThan(
      html.indexOf(t('trainingStatus.empty.title')),
    )
  })

  it('asks nothing on a page that does not ask for it', async () => {
    const wrapper = await gate()

    expect(shown(wrapper)).toBe(false)
    expect(calls('GET', LEVEL)).toEqual([])
  })

  it('asks on Today', async () => {
    routeApi()
    const wrapper = mount(TrainingStatusOverviewView, { global: global() })
    await flushPromises()

    expect(shown(wrapper)).toBe(true)
  })
})
