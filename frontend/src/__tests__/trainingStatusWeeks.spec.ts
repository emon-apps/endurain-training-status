import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { defineComponent, ref } from 'vue'
import { createMemoryHistory, createRouter, type Router } from 'vue-router'

import type { PastWeek, Suggestion } from '@/features/trainingStatus/types'

import i18n from '@/i18n'
import { shouldRetryQuery } from '@/plugins/vueQuery'
import { HttpError, apiFetch } from '@/services/http'
import { queryKeys } from '@/services/queryKeys'
import WeekPager from '@/features/trainingStatus/components/WeekPager.vue'
import { useMoveSessionMutation } from '@/features/trainingStatus/composables/useTrainingStatus'
import {
  nextWeek,
  previousWeek,
  shownWeek,
  weeksAhead,
} from '@/features/trainingStatus/utils/weeks'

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

/** Monday of this week: Tuesday 1 December 2026. */
const CURRENT = '2026-11-30'
const LAST_WEEK = '2026-11-23'
const AHEAD = {
  next: { week: { start: '2026-12-07' }, days: [] },
  outline: ['2026-12-14', '2026-12-21', '2026-12-28'].map((start) => ({ start, days: [] })),
} as unknown as Suggestion['ahead']
const PAUSE: Suggestion['ahead'] = { next: null, outline: [] }

function suggestion(ahead: Suggestion['ahead']): Suggestion {
  return { week: { start: CURRENT, done_days: [] }, ahead } as unknown as Suggestion
}

function pastWeek(previous: string | null): PastWeek {
  return {
    start_date: LAST_WEEK,
    previous_start_date: previous,
    days: [],
    week: null,
    review: null,
  }
}

const NOT_FOUND = new HttpError(404, 'Not Found', null, 'urn:endurain:error:not-found')
// What the app's offline layer rejects a read with when the server cannot be reached.
const UNREACHABLE = new HttpError(0, 'Server unreachable')
const PREVIOUS = 'trainingStatus.week.previous'
const NEXT = 'trainingStatus.week.next'
const WEEKS = '/training_status/weeks/'

type Mounted = ReturnType<typeof mount>

function makeRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/overview', name: 'training-status-overview', component: { render: () => null } },
      { path: '/week', name: 'training-status-week', component: { render: () => null } },
    ],
  })
}

async function pager(
  s: Suggestion,
  week?: string,
  router: Router = makeRouter(),
  query: Record<string, string> = {},
  slot = '<p data-test="current">this week in full</p>',
) {
  await router.push({ name: 'training-status-week', query: week ? { ...query, week } : query })
  // The app's retry policy: a 404 must not be asked again.
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: shouldRetryQuery } } })
  const wrapper = mount(WeekPager, {
    props: { suggestion: s },
    slots: { default: slot },
    global: { plugins: [i18n, router, [VueQueryPlugin, { queryClient }]] },
  })
  mounted.push(wrapper)
  await flushPromises()
  return { wrapper, router }
}

function button(w: Mounted, key: string) {
  return w.find(`button[aria-label="${i18n.global.t(key)}"]`)
}

function off(w: Mounted, key: string) {
  return button(w, key).attributes('disabled') !== undefined
}

function thisWeekButton(w: Mounted) {
  const label = i18n.global.t('trainingStatus.week.thisWeek')
  return w.findAll('button').find((b) => b.text() === label)
}

function showsCurrent(w: Mounted) {
  return w.find('[data-test="current"]').exists()
}

function weekReads() {
  return vi.mocked(apiFetch).mock.calls.filter(([path]) => String(path).startsWith(WEEKS))
}

const mounted: Mounted[] = []

beforeEach(() => {
  vi.mocked(apiFetch).mockReset()
})

afterEach(() => {
  mounted.splice(0).forEach((w) => w.unmount())
})

describe('turning the weeks', () => {
  it('replaces the history entry, so the back button leaves the screen', async () => {
    const router = makeRouter()
    await router.push({ name: 'training-status-overview' })
    const { wrapper } = await pager(suggestion(AHEAD), undefined, router)
    const replace = vi.spyOn(router, 'replace')
    const push = vi.spyOn(router, 'push')

    await button(wrapper, NEXT).trigger('click')
    await flushPromises()
    await button(wrapper, NEXT).trigger('click')
    await flushPromises()

    expect(replace).toHaveBeenNthCalledWith(1, { query: { week: '2026-12-07' } })
    expect(replace).toHaveBeenNthCalledWith(2, { query: { week: '2026-12-14' } })
    expect(push).not.toHaveBeenCalled()
    router.back()
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('training-status-overview')
  })

  it('keeps the other parameters of the address when it turns a week', async () => {
    const query = { tab: 'load' }
    const { wrapper, router } = await pager(suggestion(AHEAD), undefined, makeRouter(), query)

    await button(wrapper, NEXT).trigger('click')
    await flushPromises()

    expect(router.currentRoute.value.query).toEqual({ tab: 'load', week: '2026-12-07' })
  })

  it('comes to this week from the week before with no week in the address', async () => {
    vi.mocked(apiFetch).mockResolvedValue(pastWeek('2026-11-16'))
    const { wrapper, router } = await pager(suggestion(AHEAD), LAST_WEEK)
    const replace = vi.spyOn(router, 'replace')

    await button(wrapper, NEXT).trigger('click')
    await flushPromises()

    expect(replace.mock.calls).toEqual([[{ query: {} }]])
    expect('week' in router.currentRoute.value.query).toBe(false)
  })

  it('keeps both arrows at the ends of the row when "this week" shows', async () => {
    vi.mocked(apiFetch).mockResolvedValue(pastWeek('2026-11-16'))
    const { wrapper } = await pager(suggestion(AHEAD), LAST_WEEK)
    const row = wrapper.find('nav').element

    expect(thisWeekButton(wrapper)).toBeDefined()
    expect(row.firstElementChild).toBe(button(wrapper, PREVIOUS).element)
    expect(row.lastElementChild).toBe(button(wrapper, NEXT).element)
    expect(row.children).toHaveLength(3)
  })

  it('drops the week from the address to come back to this week', async () => {
    vi.mocked(apiFetch).mockResolvedValue(pastWeek('2026-11-16'))
    const { wrapper, router } = await pager(suggestion(AHEAD), LAST_WEEK)

    expect(showsCurrent(wrapper)).toBe(false)
    await thisWeekButton(wrapper)!.trigger('click')
    await flushPromises()

    expect(router.currentRoute.value.query.week).toBeUndefined()
    expect(showsCurrent(wrapper)).toBe(true)
    expect(thisWeekButton(wrapper)).toBeUndefined()
  })

  it('shows this week in full, and nothing of it on another week', async () => {
    const { wrapper } = await pager(suggestion(AHEAD), '2026-12-07')

    expect(showsCurrent(wrapper)).toBe(false)
    expect(wrapper.find('[aria-busy="true"]').exists()).toBe(false)
    expect(weekReads()).toHaveLength(0)
  })
})

describe('the ends of the weeks', () => {
  it('stops "next" on the last week the suggestion carries', async () => {
    expect(off((await pager(suggestion(AHEAD), '2026-12-21')).wrapper, NEXT)).toBe(false)
    const last = (await pager(suggestion(AHEAD), '2026-12-28')).wrapper
    expect(off(last, NEXT)).toBe(true)
    expect(off(last, PREVIOUS)).toBe(false)
    expect(nextWeek('2026-12-28', CURRENT, weeksAhead(suggestion(AHEAD)))).toBeNull()
  })

  it('stops "next" on this week during a pause, and with no weeks ahead in the body', async () => {
    expect(off((await pager(suggestion(PAUSE))).wrapper, NEXT)).toBe(true)
    expect(off((await pager(suggestion(undefined))).wrapper, NEXT)).toBe(true)
    expect(off((await pager(suggestion(AHEAD))).wrapper, NEXT)).toBe(false)
  })

  it('stops "previous" on a week the server says has nothing before it', async () => {
    vi.mocked(apiFetch).mockResolvedValue(pastWeek(null))
    const first = (await pager(suggestion(AHEAD), LAST_WEEK)).wrapper

    expect(apiFetch).toHaveBeenCalledWith(`${WEEKS}${LAST_WEEK}`, expect.anything())
    expect(off(first, PREVIOUS)).toBe(true)
    expect(off(first, NEXT)).toBe(false)

    vi.mocked(apiFetch).mockResolvedValue(pastWeek('2026-11-16'))
    expect(off((await pager(suggestion(AHEAD), LAST_WEEK)).wrapper, PREVIOUS)).toBe(false)
  })

  it('stays on this week and turns "previous" off when the week before answers 404', async () => {
    vi.mocked(apiFetch).mockRejectedValue(NOT_FOUND)
    const { wrapper, router } = await pager(suggestion(AHEAD))
    expect(off(wrapper, PREVIOUS)).toBe(false)

    await button(wrapper, PREVIOUS).trigger('click')
    await flushPromises()
    await flushPromises()
    await flushPromises()

    expect(router.currentRoute.value.query.week).toBeUndefined()
    expect(showsCurrent(wrapper)).toBe(true)
    expect(off(wrapper, PREVIOUS)).toBe(true)
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(weekReads()).toHaveLength(1)
  })

  it('comes back to this week with "previous" on when a week long before answers 404', async () => {
    vi.mocked(apiFetch).mockRejectedValue(NOT_FOUND)
    const { wrapper, router } = await pager(suggestion(AHEAD), '2026-10-05')
    await flushPromises()

    expect('week' in router.currentRoute.value.query).toBe(false)
    expect(showsCurrent(wrapper)).toBe(true)
    expect(off(wrapper, PREVIOUS)).toBe(false)
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })

  it('offers "previous" from this week until the server has said otherwise', () => {
    expect(previousWeek(CURRENT, CURRENT, undefined, '2026-10-05')).toBe(LAST_WEEK)
    expect(previousWeek(CURRENT, CURRENT, undefined, null)).toBe(LAST_WEEK)
    expect(previousWeek(CURRENT, CURRENT, undefined, LAST_WEEK)).toBeNull()
    expect(previousWeek(LAST_WEEK, CURRENT, undefined, null)).toBeNull()
    expect(previousWeek(LAST_WEEK, CURRENT, pastWeek('2026-11-16'), null)).toBe('2026-11-16')
  })
})

describe('reading a past week', () => {
  it('shows a busy skeleton while the week is read', async () => {
    vi.mocked(apiFetch).mockReturnValue(new Promise(() => {}))
    const { wrapper, router } = await pager(suggestion(AHEAD), LAST_WEEK)

    expect(wrapper.find('[aria-busy="true"]').exists()).toBe(true)
    expect(showsCurrent(wrapper)).toBe(false)
    expect(router.currentRoute.value.query.week).toBe(LAST_WEEK)
  })

  it('offers to read the week again when it failed', async () => {
    vi.mocked(apiFetch).mockRejectedValue(new HttpError(400, 'Bad Request'))
    const { wrapper } = await pager(suggestion(AHEAD), LAST_WEEK)

    const alert = wrapper.find('[role="alert"]')
    expect(alert.text()).toContain(i18n.global.t('trainingStatus.week.pastError'))
    await alert.find('button').trigger('click')
    await flushPromises()
    expect(weekReads()).toHaveLength(2)
  })

  it('says a week never read offline was not loaded, and offers to read it again', async () => {
    vi.mocked(apiFetch).mockRejectedValue(UNREACHABLE)
    const { wrapper } = await pager(suggestion(AHEAD), LAST_WEEK)

    expect(wrapper.text()).toContain(i18n.global.t('trainingStatus.week.pastOffline'))
    expect(wrapper.text()).not.toContain(i18n.global.t('trainingStatus.week.pastError'))
    expect(off(wrapper, NEXT)).toBe(false)
    expect(thisWeekButton(wrapper)).toBeDefined()

    const retry = wrapper
      .findAll('button')
      .find((b) => b.text() === i18n.global.t('trainingStatus.error.retry'))
    await retry!.trigger('click')
    await flushPromises()
    expect(weekReads()).toHaveLength(2)
  })

  it('keys a past week under the status, so a move reads it again', async () => {
    const queryClient = new QueryClient()
    const key = queryKeys.trainingStatus.pastWeek(LAST_WEEK)
    queryClient.setQueryData(key, pastWeek(null))
    vi.mocked(apiFetch).mockResolvedValue({})
    const probe: { move?: ReturnType<typeof useMoveSessionMutation> } = {}
    const Probe = defineComponent({
      setup() {
        probe.move = useMoveSessionMutation()
        return () => null
      },
    })
    mounted.push(mount(Probe, { global: { plugins: [[VueQueryPlugin, { queryClient }]] } }))

    await probe.move!.mutateAsync({ role: 'main', day: '2026-12-02' })

    expect(key.slice(0, 2)).toEqual([...queryKeys.trainingStatus.status()])
    expect(queryClient.getQueryState(key)?.isInvalidated).toBe(true)
  })
})

describe('the week the address asks for', () => {
  const ahead = weeksAhead(suggestion(AHEAD))

  it.each([
    ['unreadable', 'soon'],
    ['given twice', ['2026-11-23', '2026-11-16']],
    ['a day that does not exist', '2026-02-30'],
    ['a Tuesday', '2026-11-24'],
    ['after the weeks ahead', '2027-01-04'],
    ['this Monday', CURRENT],
    ['absent', undefined],
  ])('falls back to this week when %s', (_why, raw) => {
    expect(shownWeek(raw, CURRENT, ahead)).toBe(CURRENT)
  })

  it('keeps an earlier Monday and one of the weeks ahead', () => {
    expect(shownWeek(LAST_WEEK, CURRENT, ahead)).toBe(LAST_WEEK)
    expect(shownWeek('2026-12-28', CURRENT, ahead)).toBe('2026-12-28')
    expect(shownWeek('2026-12-07', CURRENT, weeksAhead(suggestion(PAUSE)))).toBe(CURRENT)
  })

  it('shows this week in full for a value it cannot use', async () => {
    const { wrapper } = await pager(suggestion(AHEAD), '2026-11-24')

    expect(showsCurrent(wrapper)).toBe(true)
    expect(thisWeekButton(wrapper)).toBeUndefined()
    expect(weekReads()).toHaveLength(0)
  })

  it.each([
    ['unreadable', 'soon'],
    ['a Tuesday', '2026-11-24'],
    ['after the weeks ahead', '2027-01-04'],
    ['this Monday', CURRENT],
  ])('drops it from the address, keeping the rest, when %s', async (_why, week) => {
    const { router } = await pager(suggestion(AHEAD), week, makeRouter(), { tab: 'load' })

    expect(router.currentRoute.value.query).toEqual({ tab: 'load' })
  })
})

describe('swiping the week', () => {
  interface Stroke {
    pointerType?: string
    /** Where the finger goes down; the pager row unless given. */
    on?: Element
    /** Height of the finger at the start, the middle and the end. */
    ys?: [number, number, number]
    /** Run with the finger halfway, before it comes up. */
    midway?: () => void
  }

  /** A finger `dx` pixels across from mid-screen; jsdom is 1024 pixels wide. */
  async function swipe(w: Mounted, dx: number, stroke: Stroke = {}) {
    const { pointerType = 'touch', ys = [300, 300, 300] } = stroke
    const target = stroke.on ?? w.find('nav').element
    function at(type: string, x: number, y: number) {
      const init = { bubbles: true, pointerId: 1, isPrimary: true, pointerType }
      target.dispatchEvent(new PointerEvent(type, { ...init, clientX: x, clientY: y }))
    }
    at('pointerdown', 500, ys[0])
    at('pointermove', 500 + dx / 2, ys[1])
    stroke.midway?.()
    at('pointerup', 500 + dx, ys[2])
    await flushPromises()
  }

  /** A second finger, down and up again where the week does not reach. */
  function fingerElsewhere() {
    const init = { bubbles: true, pointerId: 2, isPrimary: false, pointerType: 'touch' }
    document.body.dispatchEvent(new PointerEvent('pointerdown', init))
    document.body.dispatchEvent(new PointerEvent('pointerup', init))
  }

  it('turns to the next week to the left and back to the right, through the address', async () => {
    const { wrapper, router } = await pager(suggestion(AHEAD))
    const replace = vi.spyOn(router, 'replace')

    await swipe(wrapper, -120)
    expect(router.currentRoute.value.query.week).toBe('2026-12-07')
    await swipe(wrapper, 120)
    expect(router.currentRoute.value.query.week).toBeUndefined()
    expect(replace).toHaveBeenCalledTimes(2)
  })

  it('does nothing past the last week ahead, rather than come back to this week', async () => {
    const { wrapper, router } = await pager(suggestion(AHEAD), '2026-12-28')

    await swipe(wrapper, -120)

    expect(router.currentRoute.value.query.week).toBe('2026-12-28')
  })

  it('does nothing before the first week, rather than come back to this week', async () => {
    vi.mocked(apiFetch).mockResolvedValue(pastWeek(null))
    const { wrapper, router } = await pager(suggestion(AHEAD), LAST_WEEK)

    await swipe(wrapper, 120)

    expect(router.currentRoute.value.query.week).toBe(LAST_WEEK)
  })

  it.each(['mouse', 'pen'])('leaves a %s drag to text selection', async (pointerType) => {
    const { wrapper, router } = await pager(suggestion(AHEAD))

    await swipe(wrapper, -120, { pointerType })

    expect(router.currentRoute.value.query.week).toBeUndefined()
  })

  it('refuses a diagonal, even one that comes back to its height', async () => {
    const { wrapper, router } = await pager(suggestion(AHEAD))

    await swipe(wrapper, -120, { ys: [300, 380, 300] })

    expect(router.currentRoute.value.query.week).toBeUndefined()
    await swipe(wrapper, -120, { ys: [300, 320, 300] })
    expect(router.currentRoute.value.query.week).toBe('2026-12-07')
  })

  it('does not turn when another finger goes down outside the week meanwhile', async () => {
    const { wrapper, router } = await pager(suggestion(AHEAD))

    await swipe(wrapper, -120, { midway: fingerElsewhere })

    expect(router.currentRoute.value.query.week).toBeUndefined()
    await swipe(wrapper, -120)
    expect(router.currentRoute.value.query.week).toBe('2026-12-07')
  })

  it('stops watching for other fingers when the trace ends and when the week leaves', async () => {
    const add = vi.spyOn(window, 'addEventListener')
    const remove = vi.spyOn(window, 'removeEventListener')
    const watchers = () => add.mock.calls.filter(([type]) => type === 'pointerdown')
    const released = (listener: unknown) =>
      remove.mock.calls.some(([type, fn]) => type === 'pointerdown' && fn === listener)
    const { wrapper } = await pager(suggestion(AHEAD))

    await swipe(wrapper, -120)
    expect(watchers()).toHaveLength(1)
    expect(released(watchers()[0]![1])).toBe(true)

    mounted.splice(mounted.indexOf(wrapper), 1)
    await swipe(wrapper, -120, { midway: () => wrapper.unmount() })
    expect(watchers()).toHaveLength(2)
    expect(released(watchers()[1]![1])).toBe(true)
    add.mockRestore()
    remove.mockRestore()
  })

  it.each([
    ['a text box', '<input data-test="field" />'],
    ['a text area', '<textarea data-test="field"></textarea>'],
    ['a list', '<select data-test="field"><option>1</option></select>'],
    ['an editable block', '<div data-test="field" contenteditable="true"><span>draft</span></div>'],
  ])('leaves a drag that starts in %s to the field', async (_what, field) => {
    const { wrapper, router } = await pager(suggestion(AHEAD), undefined, makeRouter(), {}, field)

    const target = wrapper.find('[data-test="field"]').element
    await swipe(wrapper, -120, { on: target.firstElementChild ?? target })

    expect(router.currentRoute.value.query.week).toBeUndefined()
    await swipe(wrapper, -120)
    expect(router.currentRoute.value.query.week).toBe('2026-12-07')
  })
})
