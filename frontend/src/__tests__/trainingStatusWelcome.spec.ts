import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { flushPromises, mount, RouterLinkStub } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { ref } from 'vue'

import type { DeclaredLevel } from '@/features/trainingStatus/types'

import i18n from '@/i18n'
import { HttpError, apiFetch } from '@/services/http'
import { queryKeys } from '@/services/queryKeys'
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

interface Server {
  /** The declared level each GET answers, in turn; the last one repeats. */
  levels: DeclaredLevel[]
  /** The answer to a PUT of the level: the stored level at its next version, or a refusal. */
  levelWrite: 'ok' | 'offline' | 412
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

async function invitation(queryClient?: QueryClient) {
  routeApi()
  const wrapper = mount(WelcomeQuestions, { global: global(queryClient) })
  await flushPromises()
  return wrapper
}

const shown = (wrapper: ReturnType<typeof mount>) => wrapper.find('[data-test="welcome"]').exists()

function dismissButton(wrapper: ReturnType<typeof mount>) {
  return wrapper.findAll('button').find((b) => b.text() === t('trainingStatus.welcome.dismiss'))!
}

const settingsLink = (wrapper: ReturnType<typeof mount>) =>
  wrapper
    .findAllComponents(RouterLinkStub)
    .find((l) => l.text() === t('trainingStatus.welcome.openSettings'))

const writes = () =>
  vi.mocked(apiFetch).mock.calls.filter(([, init]) => (init?.method ?? 'GET') !== 'GET')

beforeEach(() => {
  vi.mocked(apiFetch).mockReset()
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(new Date(`${TODAY}T12:00:00`))
  server = {
    levels: [level(0)],
    levelWrite: 'ok',
    status: { activities_pending: 0, activities_total: 0 },
  }
})
afterEach(() => {
  vi.useRealTimers()
})

describe('the invitation of a first visit', () => {
  it('invites to the settings while the level was never saved, and asks no question itself', async () => {
    const wrapper = await invitation()

    expect(shown(wrapper)).toBe(true)
    expect(wrapper.text()).toContain(t('trainingStatus.welcome.title'))
    expect(wrapper.text()).toContain(t('trainingStatus.welcome.optional'))
    expect(settingsLink(wrapper)?.props('to')).toEqual({ name: 'training-status-settings' })
    expect(dismissButton(wrapper)).toBeDefined()
    expect(wrapper.findAll('button')).toHaveLength(1)
    expect(wrapper.findAll('input, form, select, textarea')).toHaveLength(0)
    const headings = wrapper.findAll('h3, h4').map((h) => h.text())
    expect(headings).toEqual([t('trainingStatus.welcome.title')])
  })

  it('shows nothing once the level was saved, even empty', async () => {
    server.levels = [level(1)]
    const wrapper = await invitation()

    expect(shown(wrapper)).toBe(false)
    expect(wrapper.text()).not.toContain(t('trainingStatus.welcome.title'))
  })

  it('shows once a read again finds the level never saved, after a first read that had it', async () => {
    server.levels = [level(1), level(0)]
    const queryClient = new QueryClient()
    const wrapper = await invitation(queryClient)
    expect(shown(wrapper)).toBe(false)

    await queryClient.invalidateQueries({ queryKey: queryKeys.trainingStatus.declaredLevel() })
    await flushPromises()

    expect(shown(wrapper)).toBe(true)
  })

  it('leaves once a read again finds the level saved elsewhere, the settings included', async () => {
    const queryClient = new QueryClient()
    const wrapper = await invitation(queryClient)
    expect(shown(wrapper)).toBe(true)

    server.levels = [level(1)]
    await queryClient.invalidateQueries({ queryKey: queryKeys.trainingStatus.declaredLevel() })
    await flushPromises()

    expect(shown(wrapper)).toBe(false)
  })

  it('"Open settings" writes nothing and stays', async () => {
    const wrapper = await invitation()

    await settingsLink(wrapper)!.trigger('click')
    await flushPromises()

    expect(writes()).toEqual([])
    expect(shown(wrapper)).toBe(true)
  })

  it('"Don\'t show again" saves the empty level at version 0, then shows no more', async () => {
    const wrapper = await invitation()

    await dismissButton(wrapper).trigger('click')
    await flushPromises()

    expect(calls('PUT', LEVEL)).toEqual([
      [LEVEL, { method: 'PUT', headers: { 'If-Match': '"0"' }, body: JSON.stringify(NONE) }],
    ])
    expect(shown(wrapper)).toBe(false)
  })

  it('"Don\'t show again" writes nothing but the level', async () => {
    const wrapper = await invitation()

    await dismissButton(wrapper).trigger('click')
    await flushPromises()

    expect(writes().map(([path, init]) => `${init?.method} ${path}`)).toEqual([`PUT ${LEVEL}`])
  })

  it('"Don\'t show again" is inactive while its write is on its way', async () => {
    const wrapper = await invitation()
    server.held = `PUT ${LEVEL}`

    await dismissButton(wrapper).trigger('click')
    await flushPromises()
    expect(dismissButton(wrapper).attributes('disabled')).toBeDefined()
    await dismissButton(wrapper).trigger('click')
    release()
    await flushPromises()

    expect(calls('PUT', LEVEL)).toHaveLength(1)
    expect(shown(wrapper)).toBe(false)
  })

  it('stays with a message when "Don\'t show again" cannot be saved', async () => {
    server.levelWrite = 'offline'
    const wrapper = await invitation()

    await dismissButton(wrapper).trigger('click')
    await flushPromises()

    expect(calls('PUT', LEVEL)).toHaveLength(1)
    expect(shown(wrapper)).toBe(true)
    expect(wrapper.find('[data-test="welcome"] > [role="alert"]').text()).toBe(
      t('trainingStatus.sessionDays.error'),
    )
  })

  it('leaves on a 412 to "Don\'t show again" once the read again finds the level saved elsewhere', async () => {
    server.levelWrite = 412
    const wrapper = await invitation()
    server.levels = [level(2)]

    await dismissButton(wrapper).trigger('click')
    await flushPromises()

    expect(shown(wrapper)).toBe(false)
  })

  it('stays on a 412 to "Don\'t show again" while the read again still finds version 0', async () => {
    server.levelWrite = 412
    const wrapper = await invitation()

    await dismissButton(wrapper).trigger('click')
    await flushPromises()

    expect(shown(wrapper)).toBe(true)
  })
})

describe('where the invitation is shown', () => {
  async function gate(welcome?: boolean) {
    routeApi()
    const wrapper = mount(StatusGate, {
      props: welcome === undefined ? { title: 'Today' } : { title: 'Today', welcome },
      global: global(),
    })
    await flushPromises()
    return wrapper
  }

  it('shows above the empty page of an account with nothing analysed', async () => {
    const wrapper = await gate(true)

    expect(shown(wrapper)).toBe(true)
    expect(wrapper.text()).toContain(t('trainingStatus.empty.title'))
    const html = wrapper.html()
    expect(html.indexOf('data-test="welcome"')).toBeLessThan(
      html.indexOf(t('trainingStatus.empty.title')),
    )
  })

  it('shows nothing on a page that does not ask for it', async () => {
    const wrapper = await gate()

    expect(shown(wrapper)).toBe(false)
    expect(calls('GET', LEVEL)).toEqual([])
  })

  it('shows on Today', async () => {
    routeApi()
    const wrapper = mount(TrainingStatusOverviewView, { global: global() })
    await flushPromises()

    expect(shown(wrapper)).toBe(true)
  })
})
