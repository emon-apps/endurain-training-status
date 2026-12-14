import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { ref } from 'vue'

import type { DeclaredLevel } from '@/features/trainingStatus/types'

import i18n from '@/i18n'
import { HttpError, apiFetch } from '@/services/http'
import { queryKeys } from '@/services/queryKeys'
import DeclaredLevelCard from '@/features/trainingStatus/components/DeclaredLevelCard.vue'
import { levelBody, parseRaceTime } from '@/features/trainingStatus/utils/declaredLevel'
import { saveDeclaredLevel } from '@/features/trainingStatus/services/trainingStatus'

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

const PATH = '/training_status/declared-level'
const TODAY = '2026-12-07'
const NONE = { race_kind: null, race_seconds: null, race_day: null, vma_kmh: null, vma_day: null }
const EMPTY: DeclaredLevel = { ...NONE, version: 0 }
const STORED: DeclaredLevel = {
  race_kind: 'half',
  race_seconds: 4955,
  race_day: '2025-06-08',
  vma_kmh: 17.5,
  vma_day: '2026-10-01',
  version: 2,
}

async function card(read: DeclaredLevel, queryClient = new QueryClient()) {
  vi.mocked(apiFetch).mockImplementation((_path, init) =>
    Promise.resolve(init?.method ? { ...read, version: read.version + 1 } : read),
  )
  const wrapper = mount(DeclaredLevelCard, {
    global: { plugins: [i18n, [VueQueryPlugin, { queryClient }]] },
  })
  await flushPromises()
  return wrapper
}

const writes = () => vi.mocked(apiFetch).mock.calls.filter(([, init]) => init?.method === 'PUT')

function button(wrapper: Awaited<ReturnType<typeof card>>, key: string) {
  return wrapper.findAll('button').find((b) => b.text() === i18n.global.t(key))!
}

describe('the level the athlete gives', () => {
  beforeEach(() => {
    vi.mocked(apiFetch).mockReset()
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date(`${TODAY}T12:00:00`))
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  it('reads a race time as hours, minutes and seconds, or minutes and seconds', () => {
    expect(parseRaceTime('45:00')).toBe(2700)
    expect(parseRaceTime(' 1:22:35 ')).toBe(4955)
    expect(parseRaceTime('2:51:07')).toBe(10267)
    expect(parseRaceTime('18:5')).toBeNull()
    expect(parseRaceTime('45')).toBeNull()
    expect(parseRaceTime('1:75:00')).toBeNull()
    expect(parseRaceTime('')).toBeNull()
  })

  it('sends the race whole or not at all, and the VMA with its day or not at all', () => {
    expect(
      levelBody(
        { kind: '10k', time: '45:00', raceDay: '2026-10-08', vma: '16,5', vmaDay: '2026-11-01' },
        TODAY,
      ),
    ).toEqual({
      body: {
        race_kind: '10k',
        race_seconds: 2700,
        race_day: '2026-10-08',
        vma_kmh: 16.5,
        vma_day: '2026-11-01',
      },
    })
    expect(levelBody({ kind: '', time: '', raceDay: '', vma: '', vmaDay: '' }, TODAY)).toEqual({
      body: NONE,
    })
    expect(
      levelBody({ kind: '10k', time: '', raceDay: '2026-12-08', vma: '16', vmaDay: '' }, TODAY),
    ).toEqual({ errors: { time: true, raceDay: true, vmaDay: true } })
    expect(
      levelBody({ kind: '', time: '45:00', raceDay: '', vma: '30', vmaDay: TODAY }, TODAY),
    ).toEqual({ errors: { kind: true, raceDay: true, vma: true } })
  })

  it('saves the level against the version it read, which stays out of the body', async () => {
    vi.mocked(apiFetch).mockResolvedValue(undefined)
    await saveDeclaredLevel(NONE, 5)

    expect(apiFetch).toHaveBeenCalledWith(PATH, {
      method: 'PUT',
      headers: { 'If-Match': '"5"' },
      body: JSON.stringify(NONE),
    })
  })

  it('opens a keyboard that has the colon of a time, not the bare number pad', async () => {
    const wrapper = await card(EMPTY)
    expect(wrapper.find('#training-status-level-race-time').attributes('inputmode')).toBeUndefined()
  })

  it('sends the five fields typed, at the ETag it read', async () => {
    const wrapper = await card(EMPTY)

    await wrapper.find('#training-status-level-race-kind').setValue('10k')
    await wrapper.find('#training-status-level-race-time').setValue('45:00')
    await wrapper.find('#training-status-level-race-day').setValue('2026-10-08')
    await wrapper.find('#training-status-level-vma').setValue('16.5')
    await wrapper.find('#training-status-level-vma-day').setValue('2026-11-01')
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(writes()).toEqual([
      [
        PATH,
        {
          method: 'PUT',
          headers: { 'If-Match': '"0"' },
          body: JSON.stringify({
            race_kind: '10k',
            race_seconds: 2700,
            race_day: '2026-10-08',
            vma_kmh: 16.5,
            vma_day: '2026-11-01',
          }),
        },
      ],
    ])
  })

  it('shows what is stored, and clears it with five nulls', async () => {
    const wrapper = await card(STORED)

    expect(wrapper.find('form').exists()).toBe(false)
    expect(wrapper.text()).toContain('1:22:35')
    await button(wrapper, 'trainingStatus.declaredLevel.clear').trigger('click')
    await flushPromises()

    expect(writes()).toEqual([
      [PATH, { method: 'PUT', headers: { 'If-Match': '"2"' }, body: JSON.stringify(NONE) }],
    ])
  })

  it('sends nothing while a field is missing, and says which', async () => {
    const wrapper = await card(EMPTY)

    await wrapper.find('#training-status-level-race-kind').setValue('10k')
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(writes()).toEqual([])
    expect(wrapper.text()).toContain(i18n.global.t('trainingStatus.declaredLevel.errors.time'))
  })

  it('reads the level again on a 412 and says it changed elsewhere', async () => {
    const elsewhere = { ...STORED, vma_kmh: 16, version: 3 }
    let reads = 0
    vi.mocked(apiFetch).mockImplementation((_path, init) => {
      if (init?.method) return Promise.reject(new HttpError(412, 'Precondition Failed'))
      reads += 1
      return Promise.resolve(reads > 1 ? elsewhere : STORED)
    })
    const wrapper = mount(DeclaredLevelCard, {
      global: { plugins: [i18n, [VueQueryPlugin, { queryClient: new QueryClient() }]] },
    })
    await flushPromises()

    await button(wrapper, 'trainingStatus.declaredLevel.clear').trigger('click')
    await flushPromises()
    await flushPromises()

    expect(reads).toBe(2)
    expect(wrapper.text()).toContain(i18n.global.t('trainingStatus.declaredLevel.stale'))
  })

  it('reads every other query of the module again once the level is saved', async () => {
    const queryClient = new QueryClient()
    const invalidateQueries = vi.spyOn(queryClient, 'invalidateQueries')
    const wrapper = await card(STORED, queryClient)

    await button(wrapper, 'trainingStatus.declaredLevel.clear').trigger('click')
    await flushPromises()

    expect(invalidateQueries).toHaveBeenCalledWith(
      expect.objectContaining({ queryKey: queryKeys.trainingStatus.all() }),
    )
  })
})
