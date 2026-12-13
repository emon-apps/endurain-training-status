import { beforeEach, describe, expect, it, vi } from 'vitest'

import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { ref } from 'vue'

import type { Athlete } from '@/features/trainingStatus/types'

import i18n from '@/i18n'
import { HttpError, apiFetch } from '@/services/http'
import { queryKeys } from '@/services/queryKeys'
import { todayIsoDate } from '@/utils/datetime'
import MaxHeartRateCard from '@/features/trainingStatus/components/MaxHeartRateCard.vue'
import {
  MAX_HEART_RATE_ANCHOR,
  maxHeartRateOffer,
  maxHeartRateTaken,
} from '@/features/trainingStatus/utils/maxHeartRate'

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

const athlete = (source: Athlete['hr_max_source'], hrMax: number): Athlete => ({
  hr_max: hrMax,
  hr_max_source: source,
  hr_max_observed: null,
  hr_max_exceeded: false,
  hr_rest: 52,
  hr_rest_measured: true,
})

/** A status whose chest strap reading is above the max heart rate it takes. */
const exceeded = (source: Athlete['hr_max_source'], hrMax: number, observed: number): Athlete => ({
  ...athlete(source, hrMax),
  hr_max_observed: observed,
  hr_max_exceeded: true,
})

interface Server {
  /** The profile each GET answers, in turn; the last one repeats. */
  profiles: (typeof PROFILE)[]
  profileWrite: 'ok' | 'offline' | 412
}

let server: Server

function routeApi() {
  let profileReads = 0
  vi.mocked(apiFetch).mockImplementation((path, init) => {
    const method = init?.method ?? 'GET'
    if (path === '/profile' && method === 'GET') {
      const read = server.profiles[Math.min(profileReads, server.profiles.length - 1)]!
      profileReads += 1
      return Promise.resolve(read)
    }
    if (path === '/profile' && method === 'PATCH') {
      if (server.profileWrite === 'offline') return Promise.reject(new HttpError(0, 'Unreachable'))
      if (server.profileWrite === 412) return Promise.reject(new HttpError(412, 'Precondition'))
      return Promise.resolve(undefined)
    }
    if (path === '/training_status') return Promise.resolve({})
    return Promise.reject(new Error(`unexpected ${method} ${path}`))
  })
}

function patches() {
  const all = vi.mocked(apiFetch).mock.calls
  return all.filter(([p, init]) => p === '/profile' && init?.method === 'PATCH')
}

const t = (key: string, named: Record<string, unknown> = {}) => i18n.global.t(key, named)

async function card(
  shown?: Athlete,
  errorHandler?: () => void,
  queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } }),
) {
  routeApi()
  const wrapper = mount(MaxHeartRateCard, {
    props: shown ? { athlete: shown } : {},
    global: {
      plugins: [i18n, [VueQueryPlugin, { queryClient }]] as never,
      ...(errorHandler && { config: { errorHandler } }),
    },
  })
  await flushPromises()
  return wrapper
}

const field = (wrapper: ReturnType<typeof mount>) =>
  wrapper.find<HTMLInputElement>('#training-status-max-hr')
const birthdate = (wrapper: ReturnType<typeof mount>) =>
  wrapper.find<HTMLInputElement>('#training-status-birthdate')
const button = (wrapper: ReturnType<typeof mount>, key: string) =>
  wrapper.findAll('button').find((b) => b.text() === t(key))

beforeEach(() => {
  vi.mocked(apiFetch).mockReset()
  server = { profiles: [PROFILE], profileWrite: 'ok' }
})

describe('the max heart rate the status takes', () => {
  it('is the value entered, whatever the status still says', () => {
    expect(maxHeartRateTaken(athlete('profile', 186), 186)).toEqual({ source: 'profile', hr: 186 })
    expect(maxHeartRateTaken(athlete('profile', 186), 190)).toEqual({ source: 'profile', hr: 190 })
    expect(maxHeartRateTaken(athlete('age', 178.4), 190)).toEqual({ source: 'profile', hr: 190 })
  })

  it('is the one from age or the default, rounded, when nothing is entered', () => {
    expect(maxHeartRateTaken(athlete('age', 178.4), null)).toEqual({ source: 'age', hr: 178 })
    expect(maxHeartRateTaken(athlete('default', 190), null)).toEqual({ source: 'default', hr: 190 })
  })

  it('is unknown while the status still takes a value the profile no longer holds', () => {
    expect(maxHeartRateTaken(athlete('profile', 186), null)).toBeNull()
  })
})

describe('the chest strap reading offered', () => {
  it('is the reading, while the status agrees with the profile read', () => {
    expect(maxHeartRateOffer(exceeded('age', 178.4, 195.6), null)).toBe(195.6)
    expect(maxHeartRateOffer(exceeded('default', 190, 196), null)).toBe(196)
    expect(maxHeartRateOffer(exceeded('profile', 186.2, 195.6), 186)).toBe(195.6)
  })

  it('is nothing while the status still reads a profile the write has changed', () => {
    expect(maxHeartRateOffer(exceeded('profile', 186, 195.6), null)).toBeNull()
    expect(maxHeartRateOffer(exceeded('profile', 186, 195.6), 196)).toBeNull()
    expect(maxHeartRateOffer(exceeded('age', 178, 195.6), 196)).toBeNull()
    expect(maxHeartRateOffer(exceeded('default', 190, 195.6), 196)).toBeNull()
  })

  it('is nothing when the reading is not above the value taken', () => {
    const below = { ...athlete('profile', 196), hr_max_observed: 188 }
    expect(maxHeartRateOffer(below, 196)).toBeNull()
    expect(maxHeartRateOffer(athlete('age', 178), null)).toBeNull()
  })

  it('is nothing for a reading above the value taken but within the margin of the server', () => {
    const within = { ...athlete('profile', 196), hr_max_observed: 197 }
    expect(maxHeartRateOffer(within, 196)).toBeNull()
  })
})

describe('the max heart rate card', () => {
  it('carries the anchor and the title', async () => {
    const wrapper = await card(athlete('age', 178))

    expect(wrapper.attributes('id')).toBe(MAX_HEART_RATE_ANCHOR)
    expect(wrapper.find('h3').text()).toBe(t('trainingStatus.maxHeartRate.title'))
    expect(wrapper.find('label[for="training-status-max-hr"]').text()).toBe(
      t('settings.users.form.maxHeartRate'),
    )
  })

  it('says the value entered, and holds it in the field', async () => {
    server.profiles = [{ ...PROFILE, max_heart_rate: 186 }]
    const wrapper = await card(athlete('profile', 186))

    expect(wrapper.text()).toContain(t('trainingStatus.maxHeartRate.entered', { hr: 186 }))
    expect(field(wrapper).element.value).toBe('186')
  })

  it('says the value from age, rounded, as the field hint when nothing is entered', async () => {
    server.profiles = [{ ...PROFILE, birthdate: '1984-03-02' }]
    const wrapper = await card(athlete('age', 178.4))

    expect(wrapper.text()).toContain(t('trainingStatus.maxHeartRate.age', { hr: 178 }))
    expect(field(wrapper).element.value).toBe('')
    expect(field(wrapper).attributes('placeholder')).toBe('178')
  })

  it('says the default value', async () => {
    const wrapper = await card(athlete('default', 190))

    expect(wrapper.text()).toContain(t('trainingStatus.maxHeartRate.default', { hr: 190 }))
  })

  it('says nothing false while the status still takes a value just cleared', async () => {
    const wrapper = await card(athlete('profile', 186))

    expect(wrapper.text()).not.toContain('186')
    expect(field(wrapper).attributes('placeholder') ?? '').toBe('')
  })

  it('says the value just entered while the status still reads the age', async () => {
    server.profiles = [{ ...PROFILE, max_heart_rate: 190 }]
    const wrapper = await card(athlete('age', 178))

    expect(wrapper.text()).toContain(t('trainingStatus.maxHeartRate.entered', { hr: 190 }))
    expect(wrapper.text()).not.toContain('178')
  })

  it('sends the value alone, at the version read', async () => {
    const wrapper = await card(athlete('age', 178))

    await field(wrapper).setValue('190')
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(patches()).toEqual([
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

  it('clears the value entered by sending null', async () => {
    server.profiles = [{ ...PROFILE, max_heart_rate: 186 }]
    const wrapper = await card(athlete('profile', 186))

    await button(wrapper, 'trainingStatus.maxHeartRate.clear')!.trigger('click')
    await flushPromises()

    expect(patches()).toEqual([
      [
        '/profile',
        {
          method: 'PATCH',
          headers: { 'If-Match': '"4"' },
          body: JSON.stringify({ max_heart_rate: null }),
        },
      ],
    ])
  })

  it('offers no clearing without a value entered', async () => {
    const wrapper = await card(athlete('age', 178))

    expect(button(wrapper, 'trainingStatus.maxHeartRate.save')).toBeDefined()
    expect(button(wrapper, 'trainingStatus.maxHeartRate.clear')).toBeUndefined()
  })

  it.each([
    ['out of bounds', '300'],
    ['below the bounds', '29'],
    ['not a whole number', '180.5'],
  ])('sends nothing and says why for a value %s', async (_case, typed) => {
    const wrapper = await card(athlete('age', 178))

    await field(wrapper).setValue(typed)
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(patches()).toEqual([])
    expect(wrapper.text()).toContain(t('settings.users.form.maxHeartRateInvalid'))
  })

  it('sends nothing and says why for a value that cannot be read', async () => {
    const wrapper = await card(athlete('age', 178))
    const input = field(wrapper)
    expect(input.attributes('type')).toBe('number')
    // jsdom never flags `badInput`; a browser does, and shows the number field empty.
    Object.defineProperty(input.element, 'validity', { value: { badInput: true } })

    await input.setValue('')
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(patches()).toEqual([])
    expect(wrapper.text()).toContain(t('settings.users.form.maxHeartRateInvalid'))
  })

  it('sends nothing for an empty field', async () => {
    server.profiles = [{ ...PROFILE, max_heart_rate: 186 }]
    const wrapper = await card(athlete('profile', 186))

    await field(wrapper).setValue('')
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(patches()).toEqual([])
    expect(wrapper.text()).not.toContain(t('settings.users.form.maxHeartRateInvalid'))
    expect(button(wrapper, 'trainingStatus.maxHeartRate.save')).toBeDefined()
  })

  it('says a write was refused as stale and shows the value read again', async () => {
    server.profileWrite = 412
    server.profiles = [PROFILE, { ...PROFILE, version: 5, max_heart_rate: 192 }]
    const wrapper = await card(athlete('age', 178))

    await field(wrapper).setValue('180')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    await flushPromises()

    expect(patches()).toHaveLength(1)
    expect(wrapper.text()).toContain(t('app.staleError'))
    expect(field(wrapper).element.value).toBe('192')
    expect(wrapper.text()).toContain(t('trainingStatus.maxHeartRate.entered', { hr: 192 }))
  })

  it('says a write did not go through when offline', async () => {
    server.profileWrite = 'offline'
    const wrapper = await card(athlete('age', 178))

    await field(wrapper).setValue('180')
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(patches()).toHaveLength(1)
    expect(wrapper.text()).toContain(t('trainingStatus.sessionDays.error'))
    expect(wrapper.text()).not.toContain(t('app.staleError'))
  })

  it('offers the chest strap reading, rounded, as a line and a button', async () => {
    server.profiles = [{ ...PROFILE, birthdate: '1984-03-02' }]
    const wrapper = await card(exceeded('age', 178, 195.6))

    expect(wrapper.text()).toContain('196 bpm recorded with a chest strap.')
    expect(wrapper.findAll('button').map((b) => b.text())).toContain('Use 196 bpm')
  })

  it('offers no reading below the value entered, even when the status serves one', async () => {
    server.profiles = [{ ...PROFILE, max_heart_rate: 196 }]
    const wrapper = await card({ ...athlete('profile', 196), hr_max_observed: 188 })

    expect(wrapper.text()).not.toContain('188')
    expect(button(wrapper, 'trainingStatus.maxHeartRate.clear')).toBeDefined()
    expect(wrapper.findAll('button')).toHaveLength(2)
  })

  it('writes nothing on its own, even with a reading to offer', async () => {
    server.profiles = [{ ...PROFILE, birthdate: '1984-03-02' }]
    await card(exceeded('age', 178, 195.6))

    expect(patches()).toEqual([])
  })

  it('offers nothing while the status still reads the value just cleared', async () => {
    const wrapper = await card(exceeded('profile', 186, 195.6))

    expect(wrapper.text()).not.toContain('196')
  })

  it.each([
    ['nothing entered', null, exceeded('age', 178, 195.6)],
    ['a value entered', 186, exceeded('profile', 186, 195.6)],
  ])('adopts the reading, rounded, then offers it no more (%s)', async (_case, entered, shown) => {
    server.profiles = [
      { ...PROFILE, birthdate: '1984-03-02', max_heart_rate: entered },
      { ...PROFILE, version: 5, birthdate: '1984-03-02', max_heart_rate: 196 },
    ]
    const wrapper = await card(shown)

    const adopt = wrapper.findAll('button').find((b) => b.text() === 'Use 196 bpm')!
    await adopt.trigger('click')
    await flushPromises()
    await flushPromises()

    expect(patches()).toEqual([
      [
        '/profile',
        {
          method: 'PATCH',
          headers: { 'If-Match': '"4"' },
          body: JSON.stringify({ max_heart_rate: 196 }),
        },
      ],
    ])
    expect(field(wrapper).element.value).toBe('196')
    expect(wrapper.text()).not.toContain('recorded with a chest strap')
    expect(wrapper.findAll('button').map((b) => b.text())).not.toContain('Use 196 bpm')
  })

  describe('without a status', () => {
    it('holds the value entered, says nothing of a status and offers no reading', async () => {
      server.profiles = [{ ...PROFILE, max_heart_rate: 186 }]
      const wrapper = await card()

      expect(field(wrapper).element.value).toBe('186')
      expect(field(wrapper).attributes('placeholder') ?? '').toBe('')
      expect(wrapper.text()).not.toContain(t('trainingStatus.maxHeartRate.entered', { hr: 186 }))
      expect(wrapper.findAll('p.text-hint')).toHaveLength(0)
      expect(wrapper.findAll('button').map((b) => b.text())).toEqual([
        t('trainingStatus.maxHeartRate.save'),
        t('trainingStatus.maxHeartRate.clear'),
      ])
    })

    it('mounts for a new account with nothing entered, says nothing and offers no clearing', async () => {
      const errors = vi.fn<() => void>()
      const wrapper = await card(undefined, errors)

      expect(errors).not.toHaveBeenCalled()
      expect(field(wrapper).element.value).toBe('')
      expect(field(wrapper).attributes('placeholder') ?? '').toBe('')
      expect(wrapper.findAll('p.text-hint')).toHaveLength(0)
      expect(wrapper.findAll('button').map((b) => b.text())).toEqual([
        t('trainingStatus.maxHeartRate.save'),
      ])

      await field(wrapper).setValue('190')
      await wrapper.find('form').trigger('submit')
      await flushPromises()

      expect(errors).not.toHaveBeenCalled()
      expect(patches()).toEqual([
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

    it('saves and clears the value, at the version read', async () => {
      server.profiles = [{ ...PROFILE, max_heart_rate: 186 }]
      const wrapper = await card()

      await field(wrapper).setValue('190')
      await wrapper.find('form').trigger('submit')
      await flushPromises()
      await button(wrapper, 'trainingStatus.maxHeartRate.clear')!.trigger('click')
      await flushPromises()

      const patch = (maxHeartRate: number | null) => [
        '/profile',
        {
          method: 'PATCH',
          headers: { 'If-Match': '"4"' },
          body: JSON.stringify({ max_heart_rate: maxHeartRate }),
        },
      ]
      expect(patches()).toEqual([patch(190), patch(null)])
    })
  })

  describe('the birth date', () => {
    const BORN = { ...PROFILE, birthdate: '1984-03-02' }
    const patch = (body: object, version = 4) => [
      '/profile',
      { method: 'PATCH', headers: { 'If-Match': `"${version}"` }, body: JSON.stringify(body) },
    ]

    it('comes before the max heart rate, labelled, bounded to today, with the date held', async () => {
      server.profiles = [BORN]
      const wrapper = await card(athlete('age', 178))

      expect(birthdate(wrapper).attributes('type')).toBe('date')
      expect(birthdate(wrapper).attributes('max')).toBe(todayIsoDate())
      expect(wrapper.find('label[for="training-status-birthdate"]').text()).toBe(
        t('settings.users.form.birthdate'),
      )
      expect(birthdate(wrapper).element.value).toBe('1984-03-02')
      const html = wrapper.html()
      expect(html.indexOf('id="training-status-birthdate"')).toBeLessThan(
        html.indexOf('id="training-status-max-hr"'),
      )
    })

    it('sends the date alone when the max heart rate field is empty, at the version read', async () => {
      const wrapper = await card(athlete('default', 185))

      await birthdate(wrapper).setValue('1984-03-02')
      await wrapper.find('form').trigger('submit')
      await flushPromises()

      expect(patches()).toEqual([patch({ birthdate: '1984-03-02' })])
    })

    it('sends the date and the max heart rate of the field together', async () => {
      server.profiles = [{ ...PROFILE, max_heart_rate: 186 }]
      const wrapper = await card(athlete('profile', 186))

      await birthdate(wrapper).setValue('1984-03-02')
      await field(wrapper).setValue('190')
      await wrapper.find('form').trigger('submit')
      await flushPromises()

      expect(patches()).toEqual([patch({ birthdate: '1984-03-02', max_heart_rate: 190 })])
    })

    it('leaves out a date that has not changed', async () => {
      server.profiles = [BORN]
      const wrapper = await card(athlete('age', 178))

      await field(wrapper).setValue('190')
      await wrapper.find('form').trigger('submit')
      await flushPromises()

      expect(patches()).toEqual([patch({ max_heart_rate: 190 })])
    })

    it('sends nothing for a date that has not changed and an empty max heart rate', async () => {
      server.profiles = [BORN]
      const wrapper = await card(athlete('age', 178))

      await wrapper.find('form').trigger('submit')
      await flushPromises()

      expect(patches()).toEqual([])
    })

    it('sends nothing and says why for a date to come, even with a max heart rate', async () => {
      const wrapper = await card(athlete('default', 185))

      await birthdate(wrapper).setValue('2999-01-01')
      await field(wrapper).setValue('190')
      await wrapper.find('form').trigger('submit')
      await flushPromises()

      expect(patches()).toEqual([])
      expect(wrapper.text()).toContain(t('trainingStatus.welcome.birthdateFuture'))
      expect(birthdate(wrapper).element.value).toBe('2999-01-01')
    })

    it('never sends a cleared date, and shows the date held again (nothing sent)', async () => {
      server.profiles = [BORN]
      const wrapper = await card(athlete('age', 178))

      await birthdate(wrapper).setValue('')
      await wrapper.find('form').trigger('submit')
      await flushPromises()

      expect(patches()).toEqual([])
      expect(birthdate(wrapper).element.value).toBe('1984-03-02')
    })

    it('never sends a cleared date, and shows the date held again (max heart rate sent)', async () => {
      server.profiles = [BORN]
      const wrapper = await card(athlete('age', 178))

      await birthdate(wrapper).setValue('')
      await field(wrapper).setValue('190')
      await wrapper.find('form').trigger('submit')
      await flushPromises()
      await flushPromises()

      expect(patches()).toEqual([patch({ max_heart_rate: 190 })])
      expect(birthdate(wrapper).element.value).toBe('1984-03-02')
    })

    it('says a write was refused as stale and shows the date read again', async () => {
      server.profileWrite = 412
      server.profiles = [PROFILE, { ...PROFILE, version: 5, birthdate: '1990-05-06' }]
      const wrapper = await card(athlete('default', 185))

      await birthdate(wrapper).setValue('1984-03-02')
      await wrapper.find('form').trigger('submit')
      await flushPromises()
      await flushPromises()

      expect(patches()).toEqual([patch({ birthdate: '1984-03-02' })])
      expect(wrapper.text()).toContain(t('app.staleError'))
      expect(birthdate(wrapper).element.value).toBe('1990-05-06')
    })

    it('reads the status again once a date is saved', async () => {
      const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
      const invalidateQueries = vi.spyOn(queryClient, 'invalidateQueries')
      const wrapper = await card(athlete('default', 185), undefined, queryClient)

      await birthdate(wrapper).setValue('1984-03-02')
      await wrapper.find('form').trigger('submit')
      await flushPromises()

      expect(patches()).toHaveLength(1)
      expect(invalidateQueries).toHaveBeenCalledWith(
        expect.objectContaining({ queryKey: queryKeys.trainingStatus.status() }),
      )
    })

    it('says no default value while the status has not followed a date just given', async () => {
      server.profiles = [BORN]
      const wrapper = await card(athlete('default', 185))

      expect(wrapper.text()).not.toContain(t('trainingStatus.maxHeartRate.default', { hr: 185 }))
      expect(wrapper.text()).not.toContain('185')
      expect(field(wrapper).attributes('placeholder') ?? '').toBe('')
    })

    it('offers no reading while the status has not followed a date just given', async () => {
      server.profiles = [BORN]
      const wrapper = await card(exceeded('default', 185, 195.6))

      expect(wrapper.text()).not.toContain('recorded with a chest strap')
      expect(wrapper.findAll('button').map((b) => b.text())).not.toContain('Use 196 bpm')
    })

    it('says no value from age for a profile without a date', async () => {
      const wrapper = await card(athlete('age', 178))

      expect(wrapper.text()).not.toContain(t('trainingStatus.maxHeartRate.age', { hr: 178 }))
      expect(wrapper.text()).not.toContain('178')
      expect(field(wrapper).attributes('placeholder') ?? '').toBe('')
    })

    it('says the default value for a profile without a date', async () => {
      const wrapper = await card(athlete('default', 185))

      expect(wrapper.text()).toContain(t('trainingStatus.maxHeartRate.default', { hr: 185 }))
      expect(field(wrapper).attributes('placeholder')).toBe('185')
    })

    it('still sends only the max heart rate to clear or adopt, whatever the date field holds', async () => {
      server.profiles = [{ ...BORN, max_heart_rate: 186 }]
      const wrapper = await card(exceeded('profile', 186, 195.6))

      await birthdate(wrapper).setValue('1990-05-06')
      await button(wrapper, 'trainingStatus.maxHeartRate.clear')!.trigger('click')
      await flushPromises()
      const adopt = wrapper.findAll('button').find((b) => b.text() === 'Use 196 bpm')!
      await adopt.trigger('click')
      await flushPromises()

      expect(patches()).toEqual([patch({ max_heart_rate: null }), patch({ max_heart_rate: 196 })])
    })
  })
})
