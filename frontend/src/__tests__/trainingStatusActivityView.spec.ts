import { beforeEach, describe, expect, it, vi } from 'vitest'

import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { ref } from 'vue'

import i18n from '@/i18n'
import { HttpError, apiFetch } from '@/services/http'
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
})
