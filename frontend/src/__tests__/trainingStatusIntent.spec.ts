import { beforeEach, describe, expect, it, vi } from 'vitest'

import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { defineComponent, ref } from 'vue'

import type { Intent, SuggestionWeek } from '@/features/trainingStatus/types'

import i18n, { loadLocaleMessages } from '@/i18n'
import { HttpError, apiFetch } from '@/services/http'
import { queryKeys } from '@/services/queryKeys'
import IntentCard from '@/features/trainingStatus/components/IntentCard.vue'
import { useSuggestionText } from '@/features/trainingStatus/composables/useSuggestionText'
import { fetchIntent, saveIntent } from '@/features/trainingStatus/services/trainingStatus'
import { formatPercent } from '@/features/trainingStatus/utils/format'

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

const READ: Intent = { intent: 'normal', version: 3 }

async function intentCard(queryClient = new QueryClient()) {
  const wrapper = mount(IntentCard, {
    global: { plugins: [i18n, [VueQueryPlugin, { queryClient }]] },
  })
  await flushPromises()
  return wrapper
}

type Card = Awaited<ReturnType<typeof intentCard>>

function option(wrapper: Card, intent: Intent['intent']) {
  const label = i18n.global.t(`trainingStatus.intent.options.${intent}.label`)
  return wrapper.findAll('[role="group"] button').find((b) => b.text() === label)!
}

async function pick(wrapper: Card, intent: Intent['intent']) {
  await option(wrapper, intent).trigger('click')
  await flushPromises()
  await flushPromises()
}

const pressed = (wrapper: Card) =>
  wrapper
    .findAll('[role="group"] button')
    .filter((b) => b.attributes('aria-pressed') === 'true')
    .map((b) => b.text())

const allDisabled = (wrapper: Card) =>
  wrapper.findAll('[role="group"] button').every((b) => b.attributes('disabled') !== undefined)

const intentReads = () =>
  vi
    .mocked(apiFetch)
    .mock.calls.filter(([path, init]) => path === '/training_status/intent' && !init?.method)

describe('the state of mind the athlete picks', () => {
  beforeEach(() => {
    vi.mocked(apiFetch).mockReset()
  })

  it('reads the state of mind and saves it against the version it read', async () => {
    vi.mocked(apiFetch).mockResolvedValue(undefined)
    await fetchIntent()
    await saveIntent('performance', 3)

    expect(apiFetch).toHaveBeenNthCalledWith(1, '/training_status/intent', { signal: undefined })
    expect(apiFetch).toHaveBeenNthCalledWith(2, '/training_status/intent', {
      method: 'PUT',
      headers: { 'If-Match': '"3"' },
      body: JSON.stringify({ intent: 'performance' }),
    })
  })

  it('keeps its buttons off until the version is read', async () => {
    vi.mocked(apiFetch).mockReturnValue(new Promise(() => {}))
    const wrapper = await intentCard()

    expect(wrapper.findAll('[role="group"] button')).toHaveLength(3)
    expect(allDisabled(wrapper)).toBe(true)
    await option(wrapper, 'performance').trigger('click')
    expect(vi.mocked(apiFetch).mock.calls.some(([, init]) => init?.method)).toBe(false)
  })

  it('keeps its buttons off while the choice is written, and shows what the server holds', async () => {
    vi.mocked(apiFetch).mockImplementation((_path, init) =>
      init?.method ? new Promise(() => {}) : Promise.resolve(READ),
    )
    const wrapper = await intentCard()
    expect(allDisabled(wrapper)).toBe(false)

    await pick(wrapper, 'performance')

    expect(allDisabled(wrapper)).toBe(true)
    expect(pressed(wrapper)).toEqual([i18n.global.t('trainingStatus.intent.options.normal.label')])
  })

  it('reads every other query of the module again once saved, but not the state of mind it was answered', async () => {
    vi.mocked(apiFetch).mockImplementation((_path, init) =>
      Promise.resolve(init?.method ? { intent: 'performance', version: 4 } : READ),
    )
    const queryClient = new QueryClient()
    queryClient.setQueryData(queryKeys.trainingStatus.status(), {})
    const wrapper = await intentCard(queryClient)

    await pick(wrapper, 'performance')

    expect(apiFetch).toHaveBeenCalledWith('/training_status/intent', {
      method: 'PUT',
      headers: { 'If-Match': '"3"' },
      body: JSON.stringify({ intent: 'performance' }),
    })
    expect(queryClient.getQueryState(queryKeys.trainingStatus.status())?.isInvalidated).toBe(true)
    expect(queryClient.getQueryState(queryKeys.trainingStatus.intent())?.isInvalidated).toBe(false)
    expect(intentReads()).toHaveLength(1)
    expect(pressed(wrapper)).toEqual([
      i18n.global.t('trainingStatus.intent.options.performance.label'),
    ])
    expect(wrapper.text()).toContain(
      i18n.global.t('trainingStatus.intent.options.performance.text'),
    )
  })

  it('reads the state of mind again on a 412 and shows the one the server holds', async () => {
    const elsewhere: Intent = { intent: 'maintain', version: 4 }
    vi.mocked(apiFetch).mockImplementation((_path, init) => {
      if (init?.method) return Promise.reject(new HttpError(412, 'Precondition Failed'))
      return Promise.resolve(intentReads().length > 1 ? elsewhere : READ)
    })
    const wrapper = await intentCard()

    await pick(wrapper, 'performance')

    expect(intentReads()).toHaveLength(2)
    expect(wrapper.text()).toContain(i18n.global.t('app.staleError'))
    expect(pressed(wrapper)).toEqual([
      i18n.global.t('trainingStatus.intent.options.maintain.label'),
    ])
    expect(wrapper.text()).toContain(i18n.global.t('trainingStatus.intent.options.maintain.text'))
    expect(allDisabled(wrapper)).toBe(false)
  })

  it('writes the first choice of an account at version 0', async () => {
    vi.mocked(apiFetch).mockImplementation((_path, init) =>
      Promise.resolve(init?.method ? { intent: 'maintain', version: 1 } : { ...READ, version: 0 }),
    )
    const wrapper = await intentCard()

    await pick(wrapper, 'maintain')

    expect(apiFetch).toHaveBeenCalledWith('/training_status/intent', {
      method: 'PUT',
      headers: { 'If-Match': '"0"' },
      body: JSON.stringify({ intent: 'maintain' }),
    })
  })

  it('writes nothing when the choice already held is tapped', async () => {
    vi.mocked(apiFetch).mockResolvedValue(READ)
    const wrapper = await intentCard()

    await pick(wrapper, 'normal')

    expect(vi.mocked(apiFetch).mock.calls.some(([, init]) => init?.method)).toBe(false)
  })

  it('shows the three choices and the saved one, without any explanation of how it works', async () => {
    vi.mocked(apiFetch).mockResolvedValue(READ)
    const wrapper = await intentCard()

    expect(wrapper.find('details').exists()).toBe(false)
    expect(wrapper.findAll('.text-hint').map((p) => p.text())).toEqual([
      i18n.global.t('trainingStatus.intent.options.normal.text'),
    ])
  })

  it('is not shown when the state of mind cannot be read', async () => {
    vi.mocked(apiFetch).mockRejectedValue(new HttpError(500, 'Internal Server Error'))
    const wrapper = await intentCard(
      new QueryClient({ defaultOptions: { queries: { retry: false } } }),
    )

    expect(intentReads()).toHaveLength(1)
    expect(wrapper.find('[role="group"]').exists()).toBe(false)
    expect(wrapper.text()).toBe('')
  })

  it('stays with its message when the read after a failed write fails too', async () => {
    vi.mocked(apiFetch).mockImplementation((_path, init) => {
      if (init?.method || intentReads().length > 1) {
        return Promise.reject(new HttpError(500, 'Internal Server Error'))
      }
      return Promise.resolve(READ)
    })
    const wrapper = await intentCard(
      new QueryClient({ defaultOptions: { queries: { retry: false } } }),
    )

    await pick(wrapper, 'maintain')

    expect(intentReads()).toHaveLength(2)
    expect(wrapper.find('[role="group"]').exists()).toBe(true)
    expect(wrapper.text()).toContain(i18n.global.t('trainingStatus.intent.error'))
  })

  it('says a failed write was not saved, apart from the 412', async () => {
    vi.mocked(apiFetch).mockImplementation((_path, init) =>
      init?.method
        ? Promise.reject(new HttpError(500, 'Internal Server Error'))
        : Promise.resolve(READ),
    )
    const wrapper = await intentCard()

    await pick(wrapper, 'maintain')

    expect(wrapper.text()).toContain(i18n.global.t('trainingStatus.intent.error'))
    expect(wrapper.text()).not.toContain(i18n.global.t('app.staleError'))
    expect(pressed(wrapper)).toEqual([i18n.global.t('trainingStatus.intent.options.normal.label')])
  })
})

function suggestionText(): ReturnType<typeof useSuggestionText> {
  let text!: ReturnType<typeof useSuggestionText>
  mount(
    defineComponent({
      setup() {
        text = useSuggestionText()
        return () => null
      },
    }),
    { global: { plugins: [i18n] } },
  )
  return text
}

function week(fields: Partial<SuggestionWeek>): SuggestionWeek {
  return {
    start: '2026-11-30',
    done_days: [],
    target: 330,
    target_why: { code: 'usual', usual: 300, raised: 0.1 },
    ...fields,
  }
}

describe('what the state of mind adds to the target, as the server sent it', () => {
  it('says there is no raise in maintenance, and the raise applied in performance', () => {
    const text = suggestionText()

    expect(
      text.intentWhy(week({ intent: 'maintain', target_why: { code: 'usual', raised: 0 } })),
    ).toBe(i18n.global.t('trainingStatus.today.week.why.intent.maintain'))
    expect(text.intentWhy(week({ intent: 'performance' }))).toBe(
      i18n.global.t('trainingStatus.today.week.why.intent.performance', {
        raised: formatPercent(0.1),
      }),
    )
  })

  it('says the raise applied in performance, not the most it may reach', () => {
    const text = suggestionText()

    const said = text.intentWhy(
      week({ intent: 'performance', target_why: { code: 'usual', raised: 0.04 } }),
    )

    expect(said).toBe(
      i18n.global.t('trainingStatus.today.week.why.intent.performance', {
        raised: formatPercent(0.04),
      }),
    )
    expect(said).toContain('4')
    expect(said).not.toContain(formatPercent(0.1))
  })

  it('says nothing in performance when nothing was raised', () => {
    const text = suggestionText()

    expect(
      text.intentWhy(week({ intent: 'performance', target_why: { code: 'usual', raised: 0 } })),
    ).toBeNull()
  })

  it('says nothing in performance when the raise shows as 0 %', () => {
    const text = suggestionText()

    expect(
      text.intentWhy(week({ intent: 'performance', target_why: { code: 'usual', raised: 0.001 } })),
    ).toBeNull()
  })

  it('says nothing in normal, nor when the state of mind is missing from the answer', () => {
    const text = suggestionText()

    expect(text.intentWhy(week({ intent: 'normal' }))).toBeNull()
    expect(text.intentWhy(week({}))).toBeNull()
  })

  it('says nothing when another reason than the usual week set the target', () => {
    const text = suggestionText()

    expect(
      text.intentWhy(week({ intent: 'maintain', target_why: { code: 'light_signals' } })),
    ).toBeNull()
    expect(
      text.intentWhy(
        week({ intent: 'performance', target_why: { code: 'light_full_weeks', raised: 0.1 } }),
      ),
    ).toBeNull()
    expect(
      text.intentWhy(week({ intent: 'performance', target_why: { code: 'taper', raised: 0.1 } })),
    ).toBeNull()
    expect(
      text.intentWhy(
        week({ intent: 'performance', target_why: { code: 'light_block', raised: 0.1 } }),
      ),
    ).toBeNull()
  })
})

describe('where the target of a fourth week of the block comes from', () => {
  it('says it is the light one, in English and in French', async () => {
    const text = suggestionText()
    const fourth = week({ target_why: { code: 'light_block' } })

    expect(text.targetWhy(fourth)).toBe('Lighter week: the fourth of the block.')
    await loadLocaleMessages('fr')
    i18n.global.locale.value = 'fr'
    try {
      expect(text.targetWhy(fourth)).toBe('Semaine allégée : la quatrième du bloc.')
    } finally {
      i18n.global.locale.value = 'en'
    }
  })
})
