import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ref } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'

import type { SessionDays } from '@/features/trainingStatus/types'

import i18n from '@/i18n'
import SessionDaysCard from '@/features/trainingStatus/components/SessionDaysCard.vue'
import { apiFetch } from '@/services/http'

vi.mock('pinia', async (importOriginal) => ({
  ...(await importOriginal<typeof import('pinia')>()),
  storeToRefs: () => ({ isAuthenticated: ref(true) }),
}))
vi.mock('@/features/auth/stores/auth', () => ({ useAuthStore: () => ({}) }))
vi.mock('@/services/http', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/services/http')>()),
  apiFetch: vi.fn<typeof apiFetch>(),
}))

let stored: SessionDays

beforeEach(() => {
  stored = { vo2max: null, threshold: 2, hills: null, version: 3 }
  vi.mocked(apiFetch).mockReset()
  vi.mocked(apiFetch).mockImplementation(async (path) => {
    if (path !== '/training_status/session-days') throw new Error(`unexpected call to ${path}`)
    return structuredClone(stored)
  })
})

let wrapper: ReturnType<typeof mount> | undefined

afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
})

describe('the preferred days card', () => {
  it('names the days Monday to Sunday, as the server counts them from 0', async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    wrapper = mount(SessionDaysCard, {
      global: { plugins: [i18n, [VueQueryPlugin, { queryClient: client }]] },
    })
    for (let i = 0; i < 5; i++) await flushPromises()

    const [vo2max, threshold] = wrapper.findAll('select')
    expect(
      vo2max!.findAll<HTMLOptionElement>('option').map((o) => [o.text(), o.element.value]),
    ).toEqual([
      ['No preference', ''],
      ['Monday', '0'],
      ['Tuesday', '1'],
      ['Wednesday', '2'],
      ['Thursday', '3'],
      ['Friday', '4'],
      ['Saturday', '5'],
      ['Sunday', '6'],
    ])
    expect((threshold!.element as HTMLSelectElement).selectedOptions[0]!.text).toBe('Wednesday')
  })
})
