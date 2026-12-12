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
import { formatDay } from '@/features/trainingStatus/utils/format'
import {
  nextWeek,
  previousWeek,
  shownWeek,
  weeksAhead,
  weeksFrom,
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
) {
  await router.push({ name: 'training-status-week', query: week ? { ...query, week } : query })
  // The app's retry policy: a 404 must not be asked again.
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: shouldRetryQuery } } })
  const wrapper = mount(WeekPager, {
    props: { suggestion: s },
    slots: { default: '<p data-test="current">this week in full</p>' },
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
  const label = i18n.global.t('trainingStatus.week.backToThisWeek')
  return w.findAll('button').find((b) => b.text() === label)
}

function relative(w: Mounted) {
  return w.get('[data-test="week-relative"]').text()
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

  it('writes the dates of the week in the running text, of medium weight', async () => {
    const { wrapper } = await pager(suggestion(AHEAD))
    const locale = i18n.global.locale.value
    const range = i18n.global.t('trainingStatus.week.range', {
      start: formatDay(CURRENT, locale),
      end: formatDay('2026-12-06', locale),
    })
    const title = wrapper.findAll('nav span').filter((s) => s.text() === range)

    expect(title).toHaveLength(1)
    expect(title[0]!.classes()).toEqual(expect.arrayContaining(['text-foreground', 'font-medium']))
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

describe('where the shown week stands', () => {
  const t = i18n.global.t
  const CURRENT_LABEL = 'trainingStatus.week.relative.current'

  it('counts the weeks from this one, before and after', () => {
    expect(weeksFrom(CURRENT, CURRENT)).toBe(0)
    expect(weeksFrom(CURRENT, LAST_WEEK)).toBe(-1)
    expect(weeksFrom(CURRENT, '2026-11-09')).toBe(-3)
    expect(weeksFrom(CURRENT, '2026-12-07')).toBe(1)
    expect(weeksFrom(CURRENT, '2026-12-14')).toBe(2)
    expect(weeksFrom('2026-03-23', '2026-03-30')).toBe(1)
    expect(weeksFrom('2026-01-05', '2025-12-29')).toBe(-1)
  })

  it('names this week under its dates, with no way back to it', async () => {
    const { wrapper } = await pager(suggestion(AHEAD))

    expect(relative(wrapper)).toBe(t(CURRENT_LABEL))
    expect(thisWeekButton(wrapper)).toBeUndefined()
  })

  it.each([
    [LAST_WEEK, 'trainingStatus.week.relative.past', 1],
    ['2026-11-09', 'trainingStatus.week.relative.past', 3],
    ['2026-12-07', 'trainingStatus.week.relative.ahead', 1],
    ['2026-12-14', 'trainingStatus.week.relative.ahead', 2],
  ])('says how far %s stands, and offers the way back', async (week, key, n) => {
    vi.mocked(apiFetch).mockResolvedValue(pastWeek('2026-11-16'))
    const { wrapper } = await pager(suggestion(AHEAD), week)

    expect(relative(wrapper)).toBe(t(key, n))
    expect(relative(wrapper)).not.toBe(t(CURRENT_LABEL))
    expect(wrapper.text()).not.toContain(t(CURRENT_LABEL))
    const back = thisWeekButton(wrapper)
    expect(back).toBeDefined()
    expect(back!.attributes('data-variant')).toBe('outline')
  })

  it('tells one week from several', () => {
    expect(t('trainingStatus.week.relative.past', 1)).not.toContain('1')
    expect(t('trainingStatus.week.relative.past', 3)).toContain('3')
    expect(t('trainingStatus.week.relative.ahead', 2)).toContain('2')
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

describe('a swipe across the week', () => {
  it('leaves the row of weeks to the tabs, and the address as it was', async () => {
    vi.mocked(apiFetch).mockResolvedValue(pastWeek('2026-11-16'))
    const { wrapper, router } = await pager(suggestion(AHEAD), LAST_WEEK)
    const replace = vi.spyOn(router, 'replace')
    const nav = wrapper.find('nav').element
    function at(type: string, x: number) {
      const init = { bubbles: true, pointerId: 1, isPrimary: true, pointerType: 'touch' }
      nav.dispatchEvent(new PointerEvent(type, { ...init, clientX: x, clientY: 300 }))
    }

    for (const dx of [-120, 120]) {
      at('pointerdown', 500)
      at('pointermove', 500 + dx / 2)
      at('pointerup', 500 + dx)
      await flushPromises()
    }

    expect(router.currentRoute.value.query.week).toBe(LAST_WEEK)
    expect(replace).not.toHaveBeenCalled()
    // A `data-swipe` zone is one the tabs refuse to start from.
    expect(wrapper.find('[data-swipe]').exists()).toBe(false)
  })
})
