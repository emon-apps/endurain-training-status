import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { nextTick, ref } from 'vue'
import { type DOMWrapper, flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'

import type { StrengthSettings } from '@/features/trainingStatus/types'

import i18n, { loadLocaleMessages } from '@/i18n'
import { Switch } from '@/components/ui/switch'
import StrengthSettingsCard from '@/features/trainingStatus/components/StrengthSettingsCard.vue'
import { apiFetch, HttpError } from '@/services/http'

vi.mock('pinia', async (importOriginal) => ({
  ...(await importOriginal<typeof import('pinia')>()),
  storeToRefs: () => ({ isAuthenticated: ref(true) }),
}))
vi.mock('@/features/auth/stores/auth', () => ({ useAuthStore: () => ({}) }))
vi.mock('@/services/http', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/services/http')>()),
  apiFetch: vi.fn<typeof apiFetch>(),
}))

const PATH = '/training_status/strength-settings'

/**
 * The settings as the server holds them. A write against another version is refused with 412, as the
 * server does, so a card that sent a stale version would fail here too.
 */
let stored: StrengthSettings
/** What the next write answers instead of being stored, when set. */
let refusal: HttpError | null
/** Holds the next write until released, to see the card while it saves. */
let hold: Promise<void> | null

function put(init: RequestInit): StrengthSettings {
  if (refusal) throw refusal
  const version = Number(String((init.headers as Record<string, string>)['If-Match']).slice(1, -1))
  if (version !== stored.version) throw new HttpError(412, 'Precondition Failed')
  stored = {
    ...(JSON.parse(String(init.body)) as object),
    version: version + 1,
  } as StrengthSettings
  return stored
}

beforeEach(() => {
  stored = { enabled: true, equipment: ['barbell', 'bench'], day_a: 1, day_b: null, version: 4 }
  refusal = null
  hold = null
  vi.mocked(apiFetch).mockReset()
  vi.mocked(apiFetch).mockImplementation(async (path, init) => {
    if (path !== PATH) throw new Error(`unexpected call to ${path}`)
    if (init?.method !== 'PUT') return structuredClone(stored)
    if (hold) await hold
    return put(init)
  })
})

/** Vue Query hands its results over on a timer: a save, its failure and the reread each take a turn. */
async function settle() {
  for (let i = 0; i < 5; i++) await flushPromises()
}

let wrapper: ReturnType<typeof mount> | undefined

afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
})

async function mountCard() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  wrapper = mount(StrengthSettingsCard, {
    global: { plugins: [i18n, [VueQueryPlugin, { queryClient: client }]] },
  })
  await settle()
  return wrapper
}

function switches(w: ReturnType<typeof mount>) {
  return w.findAllComponents(Switch)
}

/** The switch of an item, by its label. */
function item(w: ReturnType<typeof mount>, label: string) {
  const found = switches(w).find((s) => s.text() === label)
  if (!found) throw new Error(`no switch named ${label}`)
  return found.find<HTMLInputElement>('input[role="switch"]')
}

function writes() {
  return vi.mocked(apiFetch).mock.calls.filter(([, init]) => init?.method === 'PUT')
}

/** The name a screen reader gives a control: its `aria-label`, else the text of its label. */
function accessibleName(element: Element): string {
  const input = element as HTMLInputElement
  return input.getAttribute('aria-label') ?? input.labels?.[0]?.textContent?.trim() ?? ''
}

/** Text, value and state of each option of a list of days. */
function options(select: DOMWrapper<HTMLSelectElement>) {
  return select
    .findAll<HTMLOptionElement>('option')
    .map((o) => [o.text(), o.element.value, o.element.disabled])
}

function checked(w: ReturnType<typeof mount>) {
  return switches(w)
    .filter((s) => s.find<HTMLInputElement>('input').element.checked)
    .map((s) => s.text())
}

describe('the strength settings card', () => {
  it('lists the switch of strength training then the eight items of equipment, each named by its label', async () => {
    const w = await mountCard()

    expect(switches(w).map((s) => s.text())).toEqual([
      'Suggest strength training',
      'Dumbbells',
      'Heavy dumbbells (2 × 25 kg or more)',
      'Kettlebell',
      'Barbell and plates',
      'Pull-up bar',
      'Step, bench or sturdy chair',
      'Gym ball',
      'Jump rope',
    ])
    expect(switches(w).map((s) => accessibleName(s.find('input[role="switch"]').element))).toEqual(
      switches(w).map((s) => s.text()),
    )
    expect(checked(w)).toEqual([
      'Suggest strength training',
      'Barbell and plates',
      'Step, bench or sturdy chair',
    ])
    expect(w.text()).toContain('With nothing ticked, the sessions use body weight alone.')
  })

  it('names the items in French, in the same order', async () => {
    await loadLocaleMessages('fr')
    i18n.global.locale.value = 'fr'
    try {
      const w = await mountCard()
      await nextTick()

      expect(switches(w).map((s) => s.text())).toEqual([
        'Proposer le renfo',
        'Haltères',
        'Haltères lourds (2 × 25 kg ou plus)',
        'Kettlebell',
        'Barre et disques',
        'Barre de traction',
        'Step, banc ou chaise solide',
        'Ballon de gym',
        'Corde à sauter',
      ])
      expect(w.text()).toContain('Sans rien de coché, les séances se font au poids du corps.')
      expect(w.findAll('option')[0]!.text()).toBe('Au mieux')
    } finally {
      i18n.global.locale.value = 'en'
    }
  })

  it('saves an item switched on with the two days, in the order of the list, against the version read', async () => {
    const w = await mountCard()

    await item(w, 'Dumbbells').setValue(true)
    await settle()

    expect(writes()).toEqual([
      [
        PATH,
        {
          method: 'PUT',
          headers: { 'If-Match': '"4"' },
          body: JSON.stringify({
            enabled: true,
            equipment: ['dumbbells', 'barbell', 'bench'],
            day_a: 1,
            day_b: null,
          }),
        },
      ],
    ])
    expect(checked(w)).toEqual([
      'Suggest strength training',
      'Dumbbells',
      'Barbell and plates',
      'Step, bench or sturdy chair',
    ])
  })

  it('saves a day picked with the equipment and the other day', async () => {
    const w = await mountCard()

    const [dayA, dayB] = w.findAll('select')
    expect((dayA!.element as HTMLSelectElement).value).toBe('1')
    expect((dayB!.element as HTMLSelectElement).value).toBe('')
    await dayB!.setValue('4')
    await settle()

    expect(writes()).toEqual([
      [
        PATH,
        {
          method: 'PUT',
          headers: { 'If-Match': '"4"' },
          body: JSON.stringify({
            enabled: true,
            equipment: ['barbell', 'bench'],
            day_a: 1,
            day_b: 4,
          }),
        },
      ],
    ])
  })

  it('names the days Monday to Sunday, as the server counts them from 0', async () => {
    const w = await mountCard()

    const [dayA] = w.findAll('select')
    expect(options(dayA!).map(([text, value]) => [text, value])).toEqual([
      ['Best fit', ''],
      ['Monday', '0'],
      ['Tuesday', '1'],
      ['Wednesday', '2'],
      ['Thursday', '3'],
      ['Friday', '4'],
      ['Saturday', '5'],
      ['Sunday', '6'],
    ])
    expect((dayA!.element as HTMLSelectElement).selectedOptions[0]!.text).toBe('Tuesday')
  })

  /** Values of the options of each list of days that cannot be picked, A then B. */
  function disabled(w: ReturnType<typeof mount>) {
    return w.findAll<HTMLSelectElement>('select').map((select) =>
      options(select)
        .filter(([, , off]) => off)
        .map(([, value]) => value),
    )
  }

  it('offers in each list no day of the other session nor next to it, and best fit always', async () => {
    stored = { enabled: true, equipment: [], day_a: 1, day_b: 4, version: 4 }
    const w = await mountCard()

    expect(disabled(w)).toEqual([
      ['3', '4', '5'],
      ['0', '1', '2'],
    ])

    stored = { enabled: true, equipment: [], day_a: 1, day_b: null, version: 4 }
    w.unmount()
    expect(disabled(await mountCard())).toEqual([[], ['0', '1', '2']])
  })

  it('holds Sunday and Monday next to each other', async () => {
    stored = { enabled: true, equipment: [], day_a: null, day_b: 6, version: 4 }
    const w = await mountCard()
    expect(disabled(w)).toEqual([['0', '5', '6'], []])

    stored = { enabled: true, equipment: [], day_a: 0, day_b: null, version: 4 }
    w.unmount()
    expect(disabled(await mountCard())).toEqual([[], ['0', '1', '6']])
  })

  it('saves best fit as no day', async () => {
    const w = await mountCard()

    await w.findAll('select')[0]!.setValue('')
    await settle()

    expect(writes().map(([, init]) => init!.body)).toEqual([
      JSON.stringify({ enabled: true, equipment: ['barbell', 'bench'], day_a: null, day_b: null }),
    ])
  })

  it('makes the first save against version 0, the version of settings never saved', async () => {
    stored = { enabled: true, equipment: [], day_a: null, day_b: null, version: 0 }
    const w = await mountCard()

    await item(w, 'Kettlebell').setValue(true)
    await settle()

    expect(writes().map(([, init]) => init!.headers)).toEqual([{ 'If-Match': '"0"' }])
    expect(w.find('[role="alert"]').exists()).toBe(false)
    expect(checked(w)).toEqual(['Suggest strength training', 'Kettlebell'])
  })

  it('locks the card while it saves, then makes the next change against the version the save returned', async () => {
    let release!: () => void
    hold = new Promise((resolve) => (release = resolve))
    const w = await mountCard()

    await item(w, 'Gym ball').setValue(true)
    await settle()
    expect(switches(w).every((s) => s.find('input').element.hasAttribute('disabled'))).toBe(true)
    expect(w.findAll('select').every((s) => s.element.hasAttribute('disabled'))).toBe(true)

    hold = null
    release()
    await settle()
    await item(w, 'Barbell and plates').setValue(false)
    await settle()

    expect(writes().map(([, init]) => [init!.headers, init!.body])).toEqual([
      [
        { 'If-Match': '"4"' },
        JSON.stringify({
          enabled: true,
          equipment: ['barbell', 'bench', 'gym_ball'],
          day_a: 1,
          day_b: null,
        }),
      ],
      [
        { 'If-Match': '"5"' },
        JSON.stringify({ enabled: true, equipment: ['bench', 'gym_ball'], day_a: 1, day_b: null }),
      ],
    ])
    expect(w.find('[role="alert"]').exists()).toBe(false)
    expect(checked(w)).toEqual([
      'Suggest strength training',
      'Step, bench or sturdy chair',
      'Gym ball',
    ])
  })

  it('on a change made on another device, says so and shows what the server holds, not the click', async () => {
    const w = await mountCard()
    stored = { enabled: true, equipment: ['gym_ball'], day_a: 2, day_b: null, version: 5 }

    await item(w, 'Dumbbells').setValue(true)
    await settle()

    expect(writes()).toHaveLength(1)
    expect(w.find('[role="alert"]').text()).toBe(
      'Changed on another device: here is the latest version, change it again.',
    )
    expect(checked(w)).toEqual(['Suggest strength training', 'Gym ball'])
    expect(item(w, 'Dumbbells').element.checked).toBe(false)
    expect((w.findAll('select')[0]!.element as HTMLSelectElement).value).toBe('2')
  })

  it('on any other failure, says it was not saved and leaves the switch as the server holds it', async () => {
    const w = await mountCard()
    refusal = new HttpError(500, 'Internal Server Error')

    await item(w, 'Dumbbells').setValue(true)
    await settle()

    expect(w.find('[role="alert"]').text()).toBe('Not saved. Try again.')
    expect(item(w, 'Dumbbells').element.checked).toBe(false)
    expect(checked(w)).toEqual([
      'Suggest strength training',
      'Barbell and plates',
      'Step, bench or sturdy chair',
    ])
  })

  it('switched off, saves the four fields and keeps only the title and the switch', async () => {
    const w = await mountCard()

    await item(w, 'Suggest strength training').setValue(false)
    await settle()

    expect(writes()).toEqual([
      [
        PATH,
        {
          method: 'PUT',
          headers: { 'If-Match': '"4"' },
          body: JSON.stringify({
            enabled: false,
            equipment: ['barbell', 'bench'],
            day_a: 1,
            day_b: null,
          }),
        },
      ],
    ])
    expect(switches(w).map((s) => s.text())).toEqual(['Suggest strength training'])
    expect(checked(w)).toEqual([])
    expect(w.findAll('select')).toHaveLength(0)
    expect(w.text()).not.toContain('Equipment')
    expect(w.text()).not.toContain('The days of your two strength sessions')
    expect(w.text()).toContain('My strength training')
  })

  it('switched back on, saves the four fields and shows the days and the equipment kept', async () => {
    stored = { enabled: false, equipment: ['gym_ball'], day_a: 2, day_b: null, version: 6 }
    const w = await mountCard()
    expect(w.findAll('select')).toHaveLength(0)

    await item(w, 'Suggest strength training').setValue(true)
    await settle()

    expect(writes().map(([, init]) => [init!.headers, init!.body])).toEqual([
      [
        { 'If-Match': '"6"' },
        JSON.stringify({ enabled: true, equipment: ['gym_ball'], day_a: 2, day_b: null }),
      ],
    ])
    expect(checked(w)).toEqual(['Suggest strength training', 'Gym ball'])
    expect((w.findAll('select')[0]!.element as HTMLSelectElement).value).toBe('2')
  })

  describe('with a band kept from before, which the server refuses', () => {
    beforeEach(() => {
      const kept = ['bands', 'barbell', 'bench'] as unknown as StrengthSettings['equipment']
      stored = { enabled: true, equipment: kept, day_a: 1, day_b: null, version: 4 }
    })

    it('drops it when it saves a day', async () => {
      const w = await mountCard()

      await w.findAll('select')[1]!.setValue('4')
      await settle()

      expect(writes().map(([, init]) => init!.body)).toEqual([
        JSON.stringify({ enabled: true, equipment: ['barbell', 'bench'], day_a: 1, day_b: 4 }),
      ])
    })

    it('drops it when it switches strength training off', async () => {
      const w = await mountCard()

      await item(w, 'Suggest strength training').setValue(false)
      await settle()

      expect(writes().map(([, init]) => init!.body)).toEqual([
        JSON.stringify({ enabled: false, equipment: ['barbell', 'bench'], day_a: 1, day_b: null }),
      ])
    })
  })
})
