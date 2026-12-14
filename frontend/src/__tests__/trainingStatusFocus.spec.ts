import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { ref } from 'vue'

import type { Focus } from '@/features/trainingStatus/types'

import i18n, { loadLocaleMessages } from '@/i18n'
import { HttpError, apiFetch } from '@/services/http'
import { queryKeys } from '@/services/queryKeys'
import FocusCard from '@/features/trainingStatus/components/FocusCard.vue'
import { fetchFocus, saveFocus } from '@/features/trainingStatus/services/trainingStatus'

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

const PATH = '/training_status/focus'
// 2027-01-03 is a Sunday
const RUNNING: Focus = { quality: 'vo2max', weeks: 4, last_day: '2027-01-03', version: 3 }
const NONE: Focus = { quality: null, weeks: null, last_day: null, version: 0 }
const ENDED: Focus = { quality: null, weeks: null, last_day: null, version: 5 }

async function focusCard(queryClient = new QueryClient()) {
  const wrapper = mount(FocusCard, {
    global: { plugins: [i18n, [VueQueryPlugin, { queryClient }]] },
  })
  await flushPromises()
  return wrapper
}

type Card = Awaited<ReturnType<typeof focusCard>>

const t = (key: string) => i18n.global.t(key)
const qualityLabel = (quality: string) => {
  const label = t(`trainingStatus.today.week.blocks.${quality}`)
  return label.charAt(0).toLocaleUpperCase('en') + label.slice(1)
}
const qualityButtons = (wrapper: Card) => wrapper.findAll('[role="group"] button')
const pressed = (wrapper: Card) =>
  qualityButtons(wrapper)
    .filter((b) => b.attributes('aria-pressed') === 'true')
    .map((b) => b.text())
const byText = (wrapper: Card, key: string) =>
  wrapper.findAll('button').find((b) => b.text() === t(key))
const saveButton = (wrapper: Card) => byText(wrapper, 'trainingStatus.focus.save')!
const backButton = (wrapper: Card) => byText(wrapper, 'trainingStatus.focus.back')
const weeksField = (wrapper: Card) => wrapper.find<HTMLInputElement>('#training-status-focus-weeks')
const saveOff = (wrapper: Card) => saveButton(wrapper).attributes('disabled') !== undefined

async function pick(wrapper: Card, quality: string) {
  await qualityButtons(wrapper)
    .find((b) => b.text() === qualityLabel(quality))!
    .trigger('click')
}

async function settle() {
  await flushPromises()
  await flushPromises()
}

const writes = () => vi.mocked(apiFetch).mock.calls.filter(([, init]) => init?.method)
const focusReads = () =>
  vi.mocked(apiFetch).mock.calls.filter(([path, init]) => path === PATH && !init?.method)

describe('the quality the athlete chooses to work on', () => {
  beforeEach(() => {
    vi.mocked(apiFetch).mockReset()
  })

  afterEach(() => {
    i18n.global.locale.value = 'en'
  })

  it('reads the quality and saves it against the version it read', async () => {
    vi.mocked(apiFetch).mockResolvedValue(undefined)
    await fetchFocus()
    await saveFocus({ quality: 'hills', weeks: 6 }, 3)

    expect(apiFetch).toHaveBeenNthCalledWith(1, PATH, { signal: undefined })
    expect(apiFetch).toHaveBeenNthCalledWith(2, PATH, {
      method: 'PUT',
      headers: { 'If-Match': '"3"' },
      body: JSON.stringify({ quality: 'hills', weeks: 6 }),
    })
  })

  it('shows the three qualities under their block names, the title and nothing else to read', async () => {
    vi.mocked(apiFetch).mockResolvedValue(RUNNING)
    const wrapper = await focusCard()

    expect(wrapper.find('h3').text()).toBe('Quality to work on')
    expect(qualityButtons(wrapper).map((b) => b.text())).toEqual([
      'Threshold',
      'VO2max',
      'Speed and hills',
    ])
    expect(wrapper.findAll('p').map((p) => p.text())).toEqual(['Until Sunday, January 3.'])
    expect(wrapper.text().toLowerCase()).not.toContain('endurance')
  })

  it('shows the running choice: its quality pressed, its weeks, its last Sunday and the way back', async () => {
    vi.mocked(apiFetch).mockResolvedValue(RUNNING)
    const wrapper = await focusCard()

    expect(pressed(wrapper)).toEqual(['VO2max'])
    expect(weeksField(wrapper).element.value).toBe('4')
    expect(wrapper.text()).toContain('Until Sunday, January 3.')
    expect(backButton(wrapper)).toBeDefined()
    expect(saveOff(wrapper)).toBe(false)
  })

  it('names the last Sunday in French', async () => {
    await loadLocaleMessages('fr')
    i18n.global.locale.value = 'fr'
    vi.mocked(apiFetch).mockResolvedValue(RUNNING)
    const wrapper = await focusCard()

    expect(wrapper.find('h3').text()).toBe('Qualité à travailler')
    expect(wrapper.text()).toContain("Jusqu'au dimanche 3 janvier.")
    expect(backButton(wrapper)?.text()).toBe('Revenir au cycle')
    expect(qualityButtons(wrapper).map((b) => b.text())).toEqual([
      'Seuil',
      'VMA',
      'Vitesse et côtes',
    ])
    expect(wrapper.text().toLowerCase()).not.toContain('endurance')
  })

  it.each([
    ['never chosen', NONE],
    ['ended', ENDED],
  ])('shows nothing chosen when the choice was %s', async (_, read) => {
    vi.mocked(apiFetch).mockResolvedValue(read)
    const wrapper = await focusCard()

    expect(pressed(wrapper)).toEqual([])
    expect(weeksField(wrapper).element.value).toBe('')
    expect(wrapper.findAll('p')).toHaveLength(0)
    expect(backButton(wrapper)).toBeUndefined()
    expect(saveOff(wrapper)).toBe(true)
  })

  it('keeps "Save" off without a quality, even with a number of weeks', async () => {
    vi.mocked(apiFetch).mockResolvedValue(NONE)
    const wrapper = await focusCard()

    await weeksField(wrapper).setValue('3')
    expect(saveOff(wrapper)).toBe(true)
    await pick(wrapper, 'threshold')
    expect(saveOff(wrapper)).toBe(false)
  })

  it.each(['', '0', '13', '1.5', '-2'])(
    'keeps "Save" off with a quality and "%s" weeks',
    async (weeks) => {
      vi.mocked(apiFetch).mockResolvedValue(NONE)
      const wrapper = await focusCard()

      await pick(wrapper, 'threshold')
      await weeksField(wrapper).setValue(weeks)
      expect(saveOff(wrapper)).toBe(true)
      await wrapper.find('form').trigger('submit')
      await settle()
      expect(writes()).toHaveLength(0)
    },
  )

  it.each(['1', '12'])('turns "Save" on with a quality and %s weeks', async (weeks) => {
    vi.mocked(apiFetch).mockResolvedValue(NONE)
    const wrapper = await focusCard()

    await pick(wrapper, 'hills')
    await weeksField(wrapper).setValue(weeks)
    expect(saveOff(wrapper)).toBe(false)
  })

  it('keeps every button off until the version is read', async () => {
    vi.mocked(apiFetch).mockReturnValue(new Promise(() => {}))
    const wrapper = await focusCard()

    expect(qualityButtons(wrapper)).toHaveLength(3)
    expect(qualityButtons(wrapper).every((b) => b.attributes('disabled') !== undefined)).toBe(true)
    expect(saveOff(wrapper)).toBe(true)
  })

  it('saves the quality and the weeks at the version read, then reads every other query of the module again', async () => {
    const saved: Focus = { quality: 'hills', weeks: 6, last_day: '2027-01-17', version: 4 }
    vi.mocked(apiFetch).mockImplementation((_path, init) =>
      Promise.resolve(init?.method ? saved : RUNNING),
    )
    const queryClient = new QueryClient()
    queryClient.setQueryData(queryKeys.trainingStatus.status(), {})
    const wrapper = await focusCard(queryClient)

    await pick(wrapper, 'hills')
    await weeksField(wrapper).setValue('6')
    await wrapper.find('form').trigger('submit')
    await settle()

    expect(writes()).toEqual([
      [
        PATH,
        {
          method: 'PUT',
          headers: { 'If-Match': '"3"' },
          body: JSON.stringify({ quality: 'hills', weeks: 6 }),
        },
      ],
    ])
    expect(queryClient.getQueryState(queryKeys.trainingStatus.status())?.isInvalidated).toBe(true)
    expect(queryClient.getQueryState(queryKeys.trainingStatus.focus())?.isInvalidated).toBe(false)
    expect(focusReads()).toHaveLength(1)
    expect(pressed(wrapper)).toEqual(['Speed and hills'])
    expect(wrapper.text()).toContain('Until Sunday, January 17.')
  })

  it('keeps every button off while the choice is written', async () => {
    vi.mocked(apiFetch).mockImplementation((_path, init) =>
      init?.method ? new Promise(() => {}) : Promise.resolve(RUNNING),
    )
    const wrapper = await focusCard()

    await wrapper.find('form').trigger('submit')
    await settle()

    expect(writes()).toHaveLength(1)
    expect(saveOff(wrapper)).toBe(true)
    expect(backButton(wrapper)!.attributes('disabled')).toBeDefined()
  })

  it('goes back to the cycle by sending two nulls at the version read, whatever the card shows', async () => {
    vi.mocked(apiFetch).mockImplementation((_path, init) =>
      Promise.resolve(init?.method ? { ...ENDED, version: 4 } : RUNNING),
    )
    const wrapper = await focusCard()
    await pick(wrapper, 'threshold')
    await weeksField(wrapper).setValue('8')

    await backButton(wrapper)!.trigger('click')
    await settle()

    expect(writes()).toEqual([
      [
        PATH,
        {
          method: 'PUT',
          headers: { 'If-Match': '"3"' },
          body: JSON.stringify({ quality: null, weeks: null }),
        },
      ],
    ])
    expect(pressed(wrapper)).toEqual([])
    expect(weeksField(wrapper).element.value).toBe('')
    expect(backButton(wrapper)).toBeUndefined()
    expect(wrapper.findAll('p')).toHaveLength(0)
  })

  it('reads the quality again on a 412 and shows the one the server holds', async () => {
    const elsewhere: Focus = { quality: 'threshold', weeks: 2, last_day: '2026-12-27', version: 4 }
    vi.mocked(apiFetch).mockImplementation((_path, init) => {
      if (init?.method) return Promise.reject(new HttpError(412, 'Precondition Failed'))
      return Promise.resolve(focusReads().length > 1 ? elsewhere : RUNNING)
    })
    const wrapper = await focusCard()

    await pick(wrapper, 'hills')
    await wrapper.find('form').trigger('submit')
    await settle()

    expect(focusReads()).toHaveLength(2)
    expect(wrapper.text()).toContain(t('app.staleError'))
    expect(pressed(wrapper)).toEqual(['Threshold'])
    expect(weeksField(wrapper).element.value).toBe('2')
    expect(saveOff(wrapper)).toBe(false)
  })

  it('says a failed write was not saved, apart from the 412', async () => {
    vi.mocked(apiFetch).mockImplementation((_path, init) =>
      init?.method
        ? Promise.reject(new HttpError(500, 'Internal Server Error'))
        : Promise.resolve(RUNNING),
    )
    const wrapper = await focusCard()

    await backButton(wrapper)!.trigger('click')
    await settle()

    expect(wrapper.find('[role="alert"]').text()).toBe('Not saved. Try again.')
    expect(wrapper.text()).not.toContain(t('app.staleError'))
    expect(pressed(wrapper)).toEqual(['VO2max'])
  })

  it('is not shown when the quality cannot be read', async () => {
    vi.mocked(apiFetch).mockRejectedValue(new HttpError(500, 'Internal Server Error'))
    const wrapper = await focusCard(
      new QueryClient({ defaultOptions: { queries: { retry: false } } }),
    )

    expect(focusReads()).toHaveLength(1)
    expect(wrapper.text()).toBe('')
  })
})
