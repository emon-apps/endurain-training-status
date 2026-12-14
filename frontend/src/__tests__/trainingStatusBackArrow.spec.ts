import { afterEach, describe, expect, it, vi } from 'vitest'
import { h } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'

import i18n from '@/i18n'
import { useAuthStore } from '@/features/auth/stores/auth'
import TrainingStatusActivityView from '@/features/trainingStatus/views/TrainingStatusActivityView.vue'
import TrainingStatusDataView from '@/features/trainingStatus/views/TrainingStatusDataView.vue'
import TrainingStatusRaceView from '@/features/trainingStatus/views/TrainingStatusRaceView.vue'
import TrainingStatusView from '@/features/trainingStatus/views/TrainingStatusView.vue'
import { HttpError } from '@/services/http'

const { apiFetch } = vi.hoisted(() => ({
  apiFetch: vi.fn<(path: string, init?: RequestInit) => Promise<unknown>>(),
}))
vi.mock('@/services/http', async (importOriginal) => ({
  ...(await importOriginal<object>()),
  apiFetch,
}))

const STUB = { template: '<div />' }
const TABS = ['overview', 'week', 'load', 'predictions', 'fitness']

function moduleRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      {
        path: '/training-status',
        component: TrainingStatusView,
        children: [
          ...TABS.map((tab) => ({ path: tab, name: `training-status-${tab}`, component: STUB })),
          { path: 'settings', name: 'training-status-settings', component: STUB },
          { path: 'data', name: 'training-status-data', component: TrainingStatusDataView },
          { path: 'race', name: 'training-status-race', component: TrainingStatusRaceView },
          {
            path: 'activity/:id',
            name: 'training-status-activity',
            component: TrainingStatusActivityView,
          },
        ],
      },
    ],
  })
}

/** The module after visiting `pages`, its reads failing; `previous` is what the browser keeps. */
async function opened(pages: string[], previous: string | null) {
  apiFetch.mockReset()
  apiFetch.mockRejectedValue(new HttpError(500, 'Internal Server Error'))
  const pinia = createPinia()
  setActivePinia(pinia)
  useAuthStore().isAuthenticated = true
  const router = moduleRouter()
  await router.push(`/training-status/${pages[0]}`)
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = mount(
    { render: () => h(RouterView) },
    { global: { plugins: [i18n, router, pinia, [VueQueryPlugin, { queryClient }]] } },
  )
  for (const page of pages.slice(1)) await router.push(`/training-status/${page}`)
  await flushPromises()
  window.history.replaceState(previous ? { back: `/training-status/${previous}` } : null, '')
  return { router, wrapper }
}

const ARROW = 'button[aria-label="Back"]'

afterEach(() => {
  window.history.replaceState(null, '')
})

describe('the back arrow of a page without a tab', () => {
  it('goes back to the page before, when there is one', async () => {
    const { router, wrapper } = await opened(['fitness', 'data', 'activity/a1'], 'data')
    const back = vi.spyOn(router, 'back').mockImplementation(() => {})
    const push = vi.spyOn(router, 'push')

    await wrapper.get(ARROW).trigger('click')
    await flushPromises()

    expect(back).toHaveBeenCalledOnce()
    expect(push).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('goes to the tab marked, when the page is the first one opened', async () => {
    const CASES: [string[], string][] = [
      [['activity/a1'], 'training-status-load'],
      [['data'], 'training-status-fitness'],
      [['predictions', 'activity/a1'], 'training-status-predictions'],
      [['race'], 'training-status-week'],
    ]
    for (const [pages, tab] of CASES) {
      const { router, wrapper } = await opened(pages, null)

      await wrapper.get(ARROW).trigger('click')
      await flushPromises()

      expect({ pages, to: router.currentRoute.value.name }).toEqual({ pages, to: tab })
      wrapper.unmount()
    }
  })

  it('is there when the page cannot be read', async () => {
    for (const page of ['data', 'activity/a1', 'race']) {
      const { wrapper } = await opened([page], null)

      const error = wrapper.find('[role="alert"]').exists()
      const arrow = wrapper.find(ARROW).exists()
      expect({ page, error, arrow }).toEqual({ page, error: true, arrow: true })
      wrapper.unmount()
    }
  })
})
