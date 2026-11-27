import { beforeEach, describe, expect, it, vi } from 'vitest'

import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'

import { apiFetch } from '@/services/http'
import i18n from '@/i18n'
import ActivityTrackLockDialog from '@/features/activities/components/ActivityTrackLockDialog.vue'
import { makeActivity } from './fixtures/activity'

vi.mock('@/services/http', () => ({
  apiFetch: vi.fn<typeof apiFetch>(),
  HttpError: class extends Error {},
}))

const passthrough = { template: '<div><slot /></div>' }

function previewCalls(): number {
  return vi.mocked(apiFetch).mock.calls.filter(([path]) => String(path).endsWith('/preview')).length
}

describe('ActivityTrackLockDialog', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    // no known track nearby: the dialog starts on a new track
    vi.mocked(apiFetch).mockImplementation(async (path) =>
      String(path).startsWith('/activity-tracks') ? { items: [] } : new Promise(() => {}),
    )
  })

  it('works out the preview once the name is typed, not on every key', async () => {
    const wrapper = mount(ActivityTrackLockDialog, {
      props: { open: true, activity: makeActivity() },
      global: {
        plugins: [i18n, [VueQueryPlugin, { queryClient: new QueryClient() }]],
        stubs: {
          Dialog: passthrough,
          DialogContent: passthrough,
          DialogHeader: passthrough,
          DialogTitle: passthrough,
          DialogDescription: passthrough,
          DialogFooter: passthrough,
        },
      },
    })
    await flushPromises()
    const name = wrapper.find('input[maxlength="100"]')
    const field = name.element as HTMLInputElement
    for (const typed of ['O', 'Or', 'Ors', 'Orsa', 'Orsay']) {
      field.value = typed
      await name.trigger('input')
    }
    await flushPromises()
    expect(previewCalls()).toBe(0)

    await name.trigger('change')
    await flushPromises()
    expect(previewCalls()).toBe(1)
  })
})
