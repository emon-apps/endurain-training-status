import { defineComponent, h } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type {
  StrengthExercise,
  StrengthReason,
  StrengthSession,
  StrengthSettings,
} from '@/features/trainingStatus/types'

import i18n, { loadLocaleMessages } from '@/i18n'
import { apiFetch } from '@/services/http'
import { queryKeys } from '@/services/queryKeys'
import { useStrengthSettingsMutation } from '@/features/trainingStatus/composables/useTrainingStatus'
import { useStrengthText } from '@/features/trainingStatus/composables/useStrengthText'
import {
  fetchStrengthSettings,
  fetchTrainingStatus,
  saveStrengthSettings,
} from '@/features/trainingStatus/services/trainingStatus'

vi.mock('@/services/http', () => ({
  apiFetch: vi.fn<typeof apiFetch>(),
}))

let wrapper: ReturnType<typeof mount> | undefined

afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
})

beforeEach(() => {
  vi.mocked(apiFetch).mockReset()
})

function withSetup<T>(setup: () => T, queryClient = new QueryClient()): T {
  let result: T | undefined
  wrapper = mount(
    defineComponent({
      setup() {
        result = setup()
        return () => h('div')
      },
    }),
    { global: { plugins: [i18n, [VueQueryPlugin, { queryClient }]] } },
  )
  if (result === undefined) throw new Error('setup did not run')
  return result
}

function exercise(fields: Partial<StrengthExercise>): StrengthExercise {
  return {
    code: 'split_squat',
    load: 'dumbbells',
    sets: 3,
    reps: 6,
    seconds: null,
    is_per_side: false,
    reserve: null,
    hold_seconds: null,
    rest_seconds: 90,
    during_rest: null,
    ...fields,
  }
}

describe('the strength sessions of the week', () => {
  it('reads a body from before strength existed as a week with no strength session', async () => {
    vi.mocked(apiFetch).mockResolvedValueOnce({
      suggestion: { day: '2026-12-01', days: [], moves: [] },
    })

    const status = await fetchTrainingStatus()

    expect(status.suggestion?.strength).toEqual({ sessions: [] })
  })

  it('keeps the sessions of a body that has them', async () => {
    const sessions = [{ slot: 'a', day: '2026-12-01', is_done: false, blocks: [], reasons: [] }]
    vi.mocked(apiFetch).mockResolvedValueOnce({
      suggestion: { day: '2026-12-01', days: [], moves: [], strength: { sessions } },
    })

    const status = await fetchTrainingStatus()

    expect(status.suggestion?.strength).toEqual({ sessions })
  })
})

describe('the strength settings', () => {
  it('reads settings without the switch, as an older server or the offline copy holds them, as on', async () => {
    vi.mocked(apiFetch).mockResolvedValue({
      equipment: ['bench'],
      day_a: 2,
      day_b: null,
      version: 3,
    })

    expect(await fetchStrengthSettings()).toEqual({
      enabled: true,
      equipment: ['bench'],
      day_a: 2,
      day_b: null,
      version: 3,
    })
  })

  it('keeps the switch as the server holds it', async () => {
    vi.mocked(apiFetch).mockResolvedValue({
      enabled: false,
      equipment: [],
      day_a: null,
      day_b: null,
      version: 1,
    })

    expect((await fetchStrengthSettings()).enabled).toBe(false)
  })

  it('saves all four settings against the version read, which stays out of the body', async () => {
    vi.mocked(apiFetch).mockResolvedValue(undefined)

    await saveStrengthSettings({
      enabled: false,
      equipment: [],
      day_a: null,
      day_b: null,
      version: 4,
    })

    const [path, init] = vi.mocked(apiFetch).mock.calls[0]!
    expect(path).toBe('/training_status/strength-settings')
    expect(init?.method).toBe('PUT')
    expect(init?.headers).toEqual({ 'If-Match': '"4"' })
    expect(JSON.parse(String(init?.body))).toEqual({
      enabled: false,
      equipment: [],
      day_a: null,
      day_b: null,
    })
  })

  it('makes a second change against the version the first one answered', async () => {
    const client = new QueryClient()
    const key = queryKeys.trainingStatus.strengthSettings()
    client.setQueryData<StrengthSettings>(key, {
      enabled: true,
      equipment: [],
      day_a: null,
      day_b: null,
      version: 0,
    })
    let saved = 0
    vi.mocked(apiFetch).mockImplementation((_path, init) => {
      saved += 1
      return Promise.resolve({ ...JSON.parse(String(init?.body)), version: saved })
    })
    const mutation = withSetup(() => useStrengthSettingsMutation(), client)

    await mutation.mutateAsync({ ...client.getQueryData<StrengthSettings>(key)!, day_a: 1 })
    await flushPromises()
    await mutation.mutateAsync({ ...client.getQueryData<StrengthSettings>(key)!, day_b: 4 })

    const second = vi.mocked(apiFetch).mock.calls[1]![1]
    expect(second?.headers).toEqual({ 'If-Match': '"1"' })
    expect(JSON.parse(String(second?.body))).toEqual({
      enabled: true,
      equipment: [],
      day_a: 1,
      day_b: 4,
    })
  })
})

describe('the strength texts', () => {
  it('names each session by its slot', () => {
    const text = withSetup(() => useStrengthText())

    expect(text.title({ slot: 'a' } as StrengthSession)).toBe('Strength A')
    expect(text.title({ slot: 'b' } as StrengthSession)).toBe('Strength B')
  })

  it('writes the dose in repetitions or in seconds, per side only when it is', () => {
    const text = withSetup(() => useStrengthText())

    const held = { sets: 2, reps: null, seconds: 30 }

    expect(text.dose(exercise({ reps: 6, is_per_side: true }))).toBe('3 × 6 per side')
    expect(text.dose(exercise({ reps: 8 }))).toBe('3 × 8')
    expect(text.dose(exercise({ ...held, is_per_side: true }))).toBe('2 × 30\u00a0s per side')
    expect(text.dose(exercise(held))).toBe('2 × 30\u00a0s')
  })

  it('writes a timed set with the repetitions it stands for, and a held one without', async () => {
    await loadLocaleMessages('fr')
    const text = withSetup(() => useStrengthText())

    i18n.global.locale.value = 'fr'
    try {
      expect(text.dose(exercise({ reps: 6, seconds: 25, is_per_side: true }))).toBe(
        '3 × 25 s par côté · ≈ 6 rép.',
      )
      expect(text.dose(exercise({ sets: 2, reps: null, seconds: 30, is_per_side: true }))).toBe(
        '2 × 30 s par côté',
      )
    } finally {
      i18n.global.locale.value = 'en'
    }
    expect(text.dose(exercise({ reps: 5, seconds: 10 }))).toBe('3 × 10 s · ≈ 5 reps')
  })

  it('writes a copy kept offline with repetitions and no length as it always did', () => {
    const text = withSetup(() => useStrengthText())

    expect(text.dose(exercise({ reps: 6, seconds: null, is_per_side: true }))).toBe(
      '3 × 6 per side',
    )
  })

  it('gives a reserve or a hold line only when the server sends one', () => {
    const text = withSetup(() => useStrengthText())

    expect(text.reserve(exercise({ reserve: 2 }))).toBe('keep 2 reps in reserve')
    expect(text.reserve(exercise({ reserve: 1 }))).toBe('keep 1 rep in reserve')
    expect(text.reserve(exercise({ reserve: null }))).toBeNull()
    expect(text.hold(exercise({ hold_seconds: 3 }))).toBe('hold 3\u00a0s at the top')
    expect(text.hold(exercise({ hold_seconds: null }))).toBeNull()
  })

  it('writes the rest to the second only when it does not fall on a whole minute', () => {
    const text = withSetup(() => useStrengthText())

    expect(text.rest(exercise({ rest_seconds: 150 }))).toBe('rest 2\u00a0min\u00a030')
    expect(text.rest(exercise({ rest_seconds: 45 }))).toBe('rest 45\u00a0s')
    expect(text.rest(exercise({ rest_seconds: 120 }))).toBe('rest 2\u00a0min')
  })

  it('gives no rest line for an exercise with no rest', () => {
    const text = withSetup(() => useStrengthText())

    expect(text.rest(exercise({ rest_seconds: 0 }))).toBeNull()
  })

  it('tells the session of tonight by its title', () => {
    const text = withSetup(() => useStrengthText())

    const tonight = { slot: 'b', minutes: 35, is_done: false } as StrengthSession
    expect(text.today(tonight)).toBe('Tonight: Strength B, 35\u00a0min')
  })

  it('has a text for every reason shown, in English and in French', async () => {
    // A code added to the API and left out here fails the type check.
    // `no_heavy_load` is never shown, so it has no text.
    const codes = {
      moved: null,
      preferred: null,
      after_quality: null,
      eve_of_quality: null,
      lead_in: 2,
      return: 2,
      light_week: null,
    } satisfies Record<Exclude<StrengthReason['code'], 'no_heavy_load'>, number | null>
    await loadLocaleMessages('fr')
    const text = withSetup(() => useStrengthText())

    for (const locale of ['en', 'fr'] as const) {
      for (const code of Object.keys(codes)) {
        const key = `trainingStatus.strength.reasons.${code}`
        expect(i18n.global.te(key, locale), `${locale} ${code}`).toBe(true)
      }
    }
    for (const [code, left] of Object.entries(codes)) {
      expect(text.reason({ code, left } as StrengthReason)).not.toContain('trainingStatus')
    }
  })

  it('words the return, the lighter week and the eve of a hard session as they are', async () => {
    await loadLocaleMessages('fr')
    const text = withSetup(() => useStrengthText())

    i18n.global.locale.value = 'fr'
    try {
      expect(text.reason({ code: 'return', left: 2 })).toContain('puis la progression reprend.')
      expect(text.reason({ code: 'light_week', left: null })).toBe(
        'Semaine allégée : moins de séries et de sauts.',
      )
      expect(text.reason({ code: 'eve_of_quality', left: null })).toMatch(
        /^La veille d'une séance dure : /,
      )
    } finally {
      i18n.global.locale.value = 'en'
    }
  })

  it('counts the sessions left from what the server sends', () => {
    const text = withSetup(() => useStrengthText())

    expect(text.reason({ code: 'lead_in', left: 4 })).toContain('4 learning sessions left')
    expect(text.reason({ code: 'lead_in', left: 1 })).toContain('1 learning session left')
    expect(text.reason({ code: 'return', left: 2 })).toContain('2 light sessions left')
    expect(text.reason({ code: 'return', left: 1 })).toContain('1 light session left')
    expect(text.reason({ code: 'preferred', left: null })).toBe('Your usual day.')
  })
})
