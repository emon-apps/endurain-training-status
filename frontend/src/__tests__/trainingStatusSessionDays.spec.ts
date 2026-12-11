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
  stored = { vo2max: null, threshold: 2, hills: null, runs_per_week: null, version: 3 }
  vi.mocked(apiFetch).mockReset()
  vi.mocked(apiFetch).mockImplementation(async (path, init) => {
    if (path !== '/training_status/session-days') throw new Error(`unexpected call to ${path}`)
    if (init?.method === 'PUT') {
      stored = { ...JSON.parse(String(init.body)), version: stored.version + 1 }
    }
    return structuredClone(stored)
  })
})

let wrapper: ReturnType<typeof mount> | undefined

afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
})

async function settle() {
  for (let i = 0; i < 5; i++) await flushPromises()
}

async function mountCard() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  wrapper = mount(SessionDaysCard, {
    global: { plugins: [i18n, [VueQueryPlugin, { queryClient: client }]] },
  })
  await settle()
  return wrapper
}

function bodies() {
  return vi
    .mocked(apiFetch)
    .mock.calls.filter(([, init]) => init?.method === 'PUT')
    .map(([, init]) => JSON.parse(String(init!.body)))
}

describe('the preferred days card', () => {
  it('opens on the number of running days, then the track and hill hint, then the preferred days', async () => {
    const w = await mountCard()

    const [runs, firstDay] = w.findAll('select').map((s) => s.element)
    const hintText = i18n.global.t('trainingStatus.sessionDays.hint')
    const hint = w.findAll('p').find((p) => p.text() === hintText)!.element
    const before = (a: Node, b: Node) =>
      Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING)

    expect(runs!.getAttribute('name')).toBe('runs-per-week')
    expect([before(runs!, hint), before(hint, firstDay!)]).toEqual([true, true])
  })

  it('puts each label above its list, in a column the list fills', async () => {
    const w = await mountCard()

    const fields = w.findAll('select').map((s) => {
      const select = s.element as HTMLSelectElement
      const label = select.previousElementSibling as HTMLLabelElement | null
      const row = select.parentElement!.classList
      return {
        label: select.id !== '' && label?.htmlFor === select.id,
        column: row.contains('flex-col'),
        inline: row.contains('justify-between') || row.contains('items-center'),
        fixedWidth: select.classList.contains('w-52'),
      }
    })

    const above = { label: true, column: true, inline: false, fixedWidth: false }
    expect(fields).toEqual([above, above, above, above])
  })

  it('names the days Monday to Sunday, as the server counts them from 0', async () => {
    const w = await mountCard()

    const [vo2max, threshold] = w.findAll('select:not([name="runs-per-week"])')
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

  it('offers automatic or one to seven running days a week, automatic when none is set', async () => {
    const w = await mountCard()

    const runs = w.find<HTMLSelectElement>('select[name="runs-per-week"]')
    expect(w.text()).toContain('Running days a week')
    expect(
      runs.findAll<HTMLOptionElement>('option').map((o) => [o.text(), o.element.value]),
    ).toEqual([
      ['Automatic', ''],
      ['1', '1'],
      ['2', '2'],
      ['3', '3'],
      ['4', '4'],
      ['5', '5'],
      ['6', '6'],
      ['7', '7'],
    ])
    expect(runs.element.value).toBe('')
  })

  it('saves the number of running days with the three preferred days, and automatic as null', async () => {
    const w = await mountCard()

    await w.find('select[name="runs-per-week"]').setValue('4')
    await settle()
    await w.find('select[name="runs-per-week"]').setValue('')
    await settle()

    expect(bodies()).toEqual([
      { vo2max: null, threshold: 2, hills: null, runs_per_week: 4 },
      { vo2max: null, threshold: 2, hills: null, runs_per_week: null },
    ])
  })

  it('keeps the number of running days when a preferred day changes', async () => {
    stored = { vo2max: null, threshold: 2, hills: null, runs_per_week: 5, version: 3 }
    const w = await mountCard()

    await w.findAll('select:not([name="runs-per-week"])')[0]!.setValue('1')
    await settle()

    expect(bodies()).toEqual([{ vo2max: 1, threshold: 2, hills: null, runs_per_week: 5 }])
    expect(w.find<HTMLSelectElement>('select[name="runs-per-week"]').element.value).toBe('5')
  })
})
