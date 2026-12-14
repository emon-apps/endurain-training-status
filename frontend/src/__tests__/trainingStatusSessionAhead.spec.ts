import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import type { SentWorkout } from '@/features/integrations/types'
import type {
  StrengthSession,
  SuggestedDay,
  SuggestedSession,
  Suggestion,
  TrainingStatus,
} from '@/features/trainingStatus/types'

import i18n, { loadLocaleMessages } from '@/i18n'
import MoveMenu from '@/features/trainingStatus/components/MoveMenu.vue'
import SessionProfile from '@/features/trainingStatus/components/SessionProfile.vue'
import StatusGate from '@/features/trainingStatus/components/StatusGate.vue'
import TodayCard from '@/features/trainingStatus/components/TodayCard.vue'
import WeekBody from '@/features/trainingStatus/components/WeekBody.vue'
import TrainingStatusSessionView from '@/features/trainingStatus/views/TrainingStatusSessionView.vue'
import TrainingStatusWeekView from '@/features/trainingStatus/views/TrainingStatusWeekView.vue'
import { listSentWorkouts } from '@/features/integrations/services/garmin'
import { queryKeys } from '@/services/queryKeys'
import { formatDay, formatMinutes, formatWeekday } from '@/features/trainingStatus/utils/format'
import {
  type WeekModel,
  weekAhead,
  weekFromSuggestion,
} from '@/features/trainingStatus/utils/suggestion'

let status: TrainingStatus | undefined

function mutation() {
  return { mutate: vi.fn<() => void>(), isPending: ref(false), isError: ref(false) }
}

vi.mock('@/features/trainingStatus/composables/useTrainingStatus', async (importOriginal) => ({
  ...(await importOriginal<
    typeof import('@/features/trainingStatus/composables/useTrainingStatus')
  >()),
  useTrainingStatusQuery: () => ({
    data: ref(status),
    isPending: ref(false),
    isError: ref(false),
    refetch: vi.fn<() => void>(),
  }),
  useMoveSessionMutation: () => mutation(),
  useCancelMoveMutation: () => mutation(),
  useMovePending: () => ref(false),
  useStartPauseMutation: () => mutation(),
  useEndPauseMutation: () => mutation(),
}))
vi.mock('@/composables/useToasts', () => ({
  useToasts: () => ({ success: vi.fn<() => void>(), error: vi.fn<() => void>() }),
}))
// Garmin is linked unless a test unlinks it: only the day can keep the watch button away.
let garminLinked = true
vi.mock('@/features/auth/composables/useCurrentUser', () => ({
  useCurrentUser: () => ({ data: ref({ isGarminConnectLinked: garminLinked }) }),
}))
vi.mock('@/features/integrations/services/garmin', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/integrations/services/garmin')>()),
  listSentWorkouts: vi.fn<() => Promise<unknown>>(),
}))

const THRESHOLD: SuggestedSession = {
  type: 'threshold',
  main: true,
  reps: 3,
  rep_seconds: 480,
  recovery_seconds: 120,
  pace_slow: 236,
  pace_fast: 228,
  warmup_seconds: 900,
  cooldown_seconds: 600,
  seconds: 3000,
}

function planned(day: string, fields: Partial<SuggestedDay> = {}): SuggestedDay {
  return {
    day,
    is_done: false,
    kind: 'easy',
    minutes: 40,
    load: 45,
    optional: false,
    session: null,
    distance_km: null,
    km: 7,
    reasons: [],
    ...fields,
  }
}

const TUESDAY = '2026-12-01'
const WEDNESDAY = '2026-12-02'
const THURSDAY = '2026-12-03'
const SUNDAY = '2026-12-06'
const NEXT = '2026-12-07'

/** Tuesday 1 December: an easy run today, a threshold session on Thursday, a long run on Sunday. */
function suggestion(fields: Partial<Suggestion> = {}): Suggestion {
  return {
    day: TUESDAY,
    signals: [],
    held: [],
    week: { start: '2026-11-30', done_days: [], block: 'threshold', block_week: 2 },
    days: [
      planned(TUESDAY),
      planned(WEDNESDAY, { kind: 'rest', minutes: 0, load: 0, km: 0 }),
      planned(THURSDAY, {
        kind: 'quality',
        minutes: 50,
        load: 110,
        km: 9.5,
        session: THRESHOLD,
        reasons: [{ code: 'block_main', block: 'threshold' }],
      }),
      planned('2026-12-04'),
      planned('2026-12-05', { kind: 'rest', minutes: 0, load: 0, km: 0 }),
      planned(SUNDAY, { kind: 'long', minutes: 90, load: 130, km: 16, distance_km: 16 }),
    ],
    done_today: null,
    paces: { threshold: 250, vo2max_slow: 214, vo2max_fast: 205, easy: 330 },
    moves: [],
    strength: { sessions: [] },
    ahead: {
      next: {
        week: { start: NEXT, block: 'threshold', block_week: 3 },
        days: [planned(NEXT), planned('2026-12-08', { kind: 'quality', session: THRESHOLD })],
      },
      outline: [],
    },
    ...fields,
  } as Suggestion
}

function makeRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      ...['overview', 'session', 'week', 'load', 'settings'].map((name) => ({
        path: `/${name}`,
        name: `training-status-${name}`,
        component: { render: () => null },
      })),
      {
        path: '/activity/:id',
        name: 'training-status-activity',
        component: { render: () => null },
      },
      {
        path: '/strength/:slot',
        name: 'training-status-strength',
        component: { render: () => null },
      },
      {
        path: '/block/:start',
        name: 'training-status-block',
        component: { render: () => null },
      },
    ],
  })
}

let wrapper: ReturnType<typeof mount> | undefined

// The screens lay out their cards in the order a Pinia store keeps.
beforeEach(() => {
  setActivePinia(createPinia())
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
  status = undefined
})

const t = (key: string) => i18n.global.t(`trainingStatus.${key}`)

// The server names a run by its UUID.
const RUN_ID = '0b7e6c1a-0000-4000-8000-000000000042'

describe('the session page of a day', () => {
  async function sessionPage(day: string | null, s: Suggestion = suggestion()) {
    status = { activities_pending: 0, load: {}, suggestion: s } as unknown as TrainingStatus
    const router = makeRouter()
    await router.push({ name: 'training-status-session', query: day ? { day } : {} })
    const replace = vi.spyOn(router, 'replace')
    wrapper = mount(TrainingStatusSessionView, {
      global: {
        plugins: [i18n, router],
        stubs: {
          StatusGate: {
            setup: () => ({ data: status }),
            template: '<div><slot :data="data" /></div>',
          },
          SubPageHeader: true,
          SendToWatch: true,
        },
      },
    })
    await flushPromises()
    return { page: wrapper, router, replace }
  }

  it('shows a session ahead by its weekday and date, its outline and its reasons, sent for its own day', async () => {
    const { page } = await sessionPage(THURSDAY)

    const caption = page.find('header .text-caption').text()
    expect(caption).toBe(formatWeekday(THURSDAY, 'en'))
    expect(caption).not.toContain(t('today.title'))
    expect(page.find('h3.text-card-heading').text()).toBe(`Threshold: 3 × ${formatMinutes(8)}`)
    expect(page.findComponent(SessionProfile).props('session')).toEqual(THRESHOLD)
    expect(page.text()).toContain(t('session.why'))
    const send = page.find('send-to-watch-stub')
    expect([send.attributes('date'), send.attributes('kind')]).toEqual([THURSDAY, 'run'])
  })

  it('offers nothing to send on a rest day ahead', async () => {
    const { page } = await sessionPage(WEDNESDAY)

    expect(page.find('send-to-watch-stub').exists()).toBe(false)
  })

  it('colours easy running and work like the week: brand for easy, effort for work', async () => {
    const { page } = await sessionPage(THURSDAY)

    const fills = page
      .findComponent(SessionProfile)
      .findAll('.rounded-t-sm')
      .map((bar) => bar.classes())
    expect(fills[0]).toContain('bg-brand')
    expect(fills[1]).toContain('bg-effort')
    expect(fills[fills.length - 1]).toContain('bg-brand')
    expect(fills.flat()).not.toContain('bg-info')
    expect(fills.flat()).not.toContain('bg-hr')

    const dots = page.findAll('li > span.w-2').map((dot) => dot.classes())
    expect(dots[0]).toContain('bg-brand')
    expect(dots[1]).toContain('bg-effort')
    expect(dots[dots.length - 1]).toContain('bg-brand')
  })

  it("sends today's session to the watch, with or without its day in the address", async () => {
    for (const day of [null, TUESDAY]) {
      const { page } = await sessionPage(day)
      expect(page.find('header .text-caption').text()).toBe(
        `${t('today.title')} · ${formatDay(TUESDAY, 'en')}`,
      )
      expect(page.find('send-to-watch-stub').exists()).toBe(true)
      wrapper?.unmount()
      wrapper = undefined
    }
  })

  it('says nothing of a run done today on the page of another day', async () => {
    const s = suggestion({
      done_today: { load: 50, minutes: 40, km: 8, hard: false, activity_id: RUN_ID },
    })
    s.days[0] = { ...s.days[0]!, is_done: true }
    const { page } = await sessionPage(SUNDAY, s)

    expect(page.find('[role="status"]').exists()).toBe(false)
    expect(page.find('a[href^="/activity"]').exists()).toBe(false)
    expect(page.find('h3.text-card-heading').text()).toBe(t('today.titles.long'))
  })

  it('goes back to the week, in place, for a day no longer planned', async () => {
    const { router, replace } = await sessionPage('2026-11-30')

    expect(replace).toHaveBeenCalledWith({ name: 'training-status-week' })
    expect(router.currentRoute.value.name).toBe('training-status-week')
  })

  it('is titled for any day', async () => {
    await loadLocaleMessages('fr')
    expect(t('session.title')).toBe('Session')
    expect(i18n.global.t('trainingStatus.session.title', {}, { locale: 'fr' })).toBe('Séance')
  })
})

describe('the rows of this week', () => {
  const router = makeRouter()

  function rows(s: Suggestion, week: WeekModel = weekFromSuggestion(s)) {
    wrapper = mount(WeekBody, {
      props: { week, suggestion: s },
      global: { plugins: [i18n, router, [VueQueryPlugin, { queryClient: new QueryClient() }]] },
    })
    return wrapper.findAll('section > ol > li')
  }
  const rowOf = (items: ReturnType<typeof rows>, day: string) =>
    items.find((li) => li.attributes('data-day') === day)!
  const hrefOf = (items: ReturnType<typeof rows>, day: string) =>
    rowOf(items, day)
      .findAll('a')
      .filter((a) => a.attributes('href')?.startsWith('/session'))
      .map((a) => a.attributes('href'))

  it('open the session of each run to do, on its own day', () => {
    const items = rows(suggestion())

    expect(hrefOf(items, TUESDAY)).toEqual(['/session'])
    expect(hrefOf(items, THURSDAY)).toEqual([`/session?day=${THURSDAY}`])
    expect(hrefOf(items, SUNDAY)).toEqual([`/session?day=${SUNDAY}`])
    expect(hrefOf(items, '2026-12-04')).toEqual(['/session?day=2026-12-04'])
    expect(hrefOf(items, WEDNESDAY)).toEqual([])
  })

  it('keep a session ahead movable, its link inside the held row and its menu beside the link', () => {
    const items = rows(suggestion())

    const held = rowOf(items, THURSDAY).find('[data-move-role]')
    expect(held.attributes('data-move-role')).toBe('main')
    expect(held.attributes('data-move-from')).toBe(THURSDAY)
    const link = held.find('a')
    expect(link.attributes('href')).toBe(`/session?day=${THURSDAY}`)
    const menu = held.findComponent(MoveMenu)
    expect(menu.exists()).toBe(true)
    expect(link.element.contains(menu.element)).toBe(false)
  })

  it("keep today's link after a ride alone, and lose it once a run is recorded", () => {
    const ride = suggestion({ done_today: { load: 60, minutes: 70, km: 0, hard: false } })
    expect(hrefOf(rows(ride), TUESDAY)).toEqual(['/session'])
    wrapper?.unmount()

    const run = suggestion({ done_today: { load: 50, minutes: 40, km: 8, hard: false } })
    run.days[0] = { ...run.days[0]!, is_done: true }
    expect(rowOf(rows(run), TUESDAY).find('a').exists()).toBe(false)
  })

  it('leave the days of the next week without a link', () => {
    const s = suggestion()
    const next = weekAhead(s, NEXT)!
    expect(next.kind).toBe('next')
    expect(rows(s, next).flatMap((li) => li.findAll('a'))).toHaveLength(0)
  })
})

describe('what the watch holds, in the rows of this week', () => {
  const router = makeRouter()
  const FRIDAY = '2026-12-04'
  let n = 0
  const sent = (day: string, kind: SentWorkout['kind'], state: SentWorkout['state']) => ({
    id: `0b7a0c1e-0000-4000-8000-${String(++n).padStart(12, '0')}`,
    date: day,
    kind,
    state,
  })
  const LIFTING_A = {
    slot: 'a',
    day: FRIDAY,
    is_done: false,
    is_heavy: false,
    is_light: false,
    minutes: 30,
    stage: 'base',
    reasons: [],
    blocks: [],
    move_days: [],
  } as unknown as StrengthSession

  function rows(sends: SentWorkout[] | undefined, s: Suggestion = suggestion()) {
    wrapper = mount(WeekBody, {
      props: { week: weekFromSuggestion(s), suggestion: s, sends },
      global: { plugins: [i18n, router, [VueQueryPlugin, { queryClient: new QueryClient() }]] },
    })
    return wrapper.findAll('section > ol > li')
  }
  const rowOf = (items: ReturnType<typeof rows>, day: string) =>
    items.find((li) => li.attributes('data-day') === day)!
  const marks = (items: ReturnType<typeof rows>) =>
    Object.fromEntries(
      items
        .map((li) => [li.attributes('data-day'), li.findAll('[data-test="watch-update"]').length])
        .filter(([, count]) => count),
    )
  const leftovers = (items: ReturnType<typeof rows>) =>
    Object.fromEntries(
      items
        .map((li): [string | undefined, string[]] => [
          li.attributes('data-day'),
          li.findAll('[data-test="watch-leftover"]').map((line) => line.get('span').text()),
        ])
        .filter(([, lines]) => lines.length),
    )

  it('mark the day of a session that changed since it was sent, and leave it opening its page', () => {
    const items = rows([sent(THURSDAY, 'run', 'outdated')])

    expect(marks(items)).toEqual({ [THURSDAY]: 1 })
    const mark = rowOf(items, THURSDAY).get('[data-test="watch-update"]')
    expect(mark.text()).toBe('Sent session to update')
    expect(mark.find('.sr-only').exists()).toBe(true)
    expect(mark.element.closest('a')?.getAttribute('href')).toBe(`/session?day=${THURSDAY}`)
    expect(leftovers(items)).toEqual({})
  })

  it('mark nothing of a session on the watch as planned', () => {
    const items = rows([sent(THURSDAY, 'run', 'current'), sent(SUNDAY, 'run', 'current')])

    expect([marks(items), leftovers(items)]).toEqual([{}, {}])
  })

  it('offer to remove a run left on the watch of a day that no longer has one, outside its link', () => {
    const items = rows([sent(WEDNESDAY, 'run', 'outdated')])

    expect(marks(items)).toEqual({})
    expect(leftovers(items)).toEqual({
      [WEDNESDAY]: ['A run is still on your watch'],
    })
    const line = rowOf(items, WEDNESDAY).get('[data-test="watch-leftover"]')
    expect(line.element.closest('a')).toBeNull()
    expect(line.get('button').text()).toBe('Remove from the watch')
  })

  it('put a strength session moved since it was sent on the row of the day it was sent for', () => {
    const s = suggestion({ strength: { sessions: [LIFTING_A] } })
    const items = rows([sent(THURSDAY, 'strength_a', 'outdated')], s)

    expect(leftovers(items)).toEqual({
      [THURSDAY]: ['A strength session is still on your watch'],
    })
    expect(marks(items)).toEqual({})
  })

  it('mark the strength row of a session that changed on its own day', () => {
    const s = suggestion({ strength: { sessions: [LIFTING_A] } })
    const items = rows([sent(FRIDAY, 'strength_a', 'outdated')], s)

    expect(marks(items)).toEqual({ [FRIDAY]: 1 })
    const mark = rowOf(items, FRIDAY).get('[data-test="watch-update"]')
    expect(mark.element.closest('a')?.getAttribute('href')).toBe('/strength/a')
  })

  it('give a row one line for each send left on its watch', () => {
    const s = suggestion({ strength: { sessions: [LIFTING_A] } })
    const items = rows(
      [sent(WEDNESDAY, 'run', 'outdated'), sent(WEDNESDAY, 'strength_a', 'outdated')],
      s,
    )

    expect(leftovers(items)[WEDNESDAY]).toHaveLength(2)
  })

  it('show nothing of the watch until the sends are read', () => {
    const items = rows(undefined)

    expect(items.flatMap((li) => li.findAll('[data-test^="watch-"]'))).toHaveLength(0)
  })
})

describe('what the watch holds, in the page of the week', () => {
  const page = (items: SentWorkout[]) => ({
    items,
    total: items.length,
    page: 1,
    num_records: 25,
    next: null,
  })
  const SENDS = [
    { id: '0b7a0c1e-0000-4000-8000-0000000000f1', date: THURSDAY, kind: 'run', state: 'outdated' },
    { id: '0b7a0c1e-0000-4000-8000-0000000000f2', date: WEDNESDAY, kind: 'run', state: 'outdated' },
  ] as SentWorkout[]
  let queryClient: QueryClient

  beforeEach(() => {
    queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    vi.mocked(listSentWorkouts).mockReset()
    vi.mocked(listSentWorkouts).mockResolvedValue(page(SENDS))
  })
  afterEach(() => {
    garminLinked = true
  })

  async function weekPage() {
    status = {
      activities_pending: 0,
      load: {},
      suggestion: suggestion(),
    } as unknown as TrainingStatus
    const router = makeRouter()
    await router.push({ name: 'training-status-week' })
    wrapper = mount(TrainingStatusWeekView, {
      global: {
        plugins: [i18n, router, [VueQueryPlugin, { queryClient }]],
        stubs: {
          StatusGate: {
            setup: () => ({ data: status }),
            template: '<div><slot :data="data" /></div>',
          },
        },
      },
    })
    await flushPromises()
    return wrapper
  }
  const shown = (w: ReturnType<typeof mount>) => ({
    marks: w.findAll('[data-test="watch-update"]').length,
    leftovers: w.findAll('[data-test="watch-leftover"]').length,
  })

  it('mark the sends it read in the rows of their days', async () => {
    expect(shown(await weekPage())).toEqual({ marks: 1, leftovers: 1 })
  })

  it('show nothing of the sends still in the cache once Garmin is unlinked', async () => {
    expect(shown(await weekPage())).toEqual({ marks: 1, leftovers: 1 })
    wrapper!.unmount()

    garminLinked = false
    const unlinked = await weekPage()

    expect(queryClient.getQueryData(queryKeys.trainingStatus.watchSends())).toBeDefined()
    expect(shown(unlinked)).toEqual({ marks: 0, leftovers: 0 })
  })

  it('show nothing of the sends once a read again fails, though the last answer is kept', async () => {
    const w = await weekPage()
    expect(shown(w)).toEqual({ marks: 1, leftovers: 1 })

    vi.mocked(listSentWorkouts).mockRejectedValue(new Error('offline'))
    await queryClient.invalidateQueries({ queryKey: queryKeys.trainingStatus.watchSends() })
    await flushPromises()

    expect(queryClient.getQueryData(queryKeys.trainingStatus.watchSends())).toBeDefined()
    expect(shown(w)).toEqual({ marks: 0, leftovers: 0 })
  })
})

describe('the session of the today card', () => {
  it('is one link over its title, its figures and its button, with nothing else to press inside', () => {
    wrapper = mount(TodayCard, {
      props: { suggestion: suggestion({ days: [planned(TUESDAY, { session: null })] }) },
      global: { plugins: [i18n, makeRouter()] },
    })

    const links = wrapper.findAll('a').filter((a) => a.attributes('href') === '/session')
    expect(links).toHaveLength(1)
    const link = links[0]!
    expect(link.find('.text-card-heading').text()).toBe(t('today.titles.easy'))
    expect(link.text()).toContain(t('today.openSession'))
    expect(link.findAll('a, button, details, input, [tabindex]')).toHaveLength(0)
    expect(wrapper.find('a[href="/week"]').element.closest('a[href="/session"]')).toBeNull()
  })

  it('is no link on a rest day', () => {
    wrapper = mount(TodayCard, {
      props: { suggestion: suggestion({ days: [planned(TUESDAY, { kind: 'rest' })] }) },
      global: { plugins: [i18n, makeRouter()] },
    })

    expect(wrapper.find('a[href^="/session"]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain(t('today.openSession'))
  })
})

describe('the run done today', () => {
  const DONE = `Done today: ${formatMinutes(40)}`

  function ranToday(activityId: string | null, today: Partial<SuggestedDay> = {}) {
    const s = suggestion({
      done_today: { load: 50, minutes: 40, km: 8, hard: false, activity_id: activityId },
    })
    s.days[0] = { ...s.days[0]!, is_done: true, ...today }
    return s
  }

  function todayCard(s: Suggestion) {
    wrapper = mount(TodayCard, {
      props: { suggestion: s },
      global: { plugins: [i18n, makeRouter()] },
    })
    return wrapper
  }

  async function sessionPage(s: Suggestion) {
    status = { activities_pending: 0, load: {}, suggestion: s } as unknown as TrainingStatus
    const router = makeRouter()
    await router.push({ name: 'training-status-session' })
    wrapper = mount(TrainingStatusSessionView, {
      global: {
        plugins: [i18n, router],
        stubs: {
          StatusGate: {
            setup: () => ({ data: status }),
            template: '<div><slot :data="data" /></div>',
          },
          SubPageHeader: true,
          SendToWatch: true,
        },
      },
    })
    await flushPromises()
    return wrapper
  }

  it('leads from the card to its analysis, beside the session link and never inside it', () => {
    const card = todayCard(ranToday(RUN_ID))

    const ran = card.findAll('a').filter((a) => a.attributes('href') === `/activity/${RUN_ID}`)
    expect(ran).toHaveLength(1)
    expect(ran[0]!.text()).toContain(DONE)
    expect(ran[0]!.text()).not.toContain(t('today.openSession'))
    expect(ran[0]!.element.closest('a[href="/session"]')).toBeNull()

    const session = card.findAll('a').filter((a) => a.attributes('href') === '/session')
    expect(session).toHaveLength(1)
    expect(session[0]!.text()).toContain(
      i18n.global.t('trainingStatus.today.planned', { title: t('today.titles.easy') }),
    )
    expect(session[0]!.text()).toContain(t('today.openSession'))
    expect(session[0]!.text()).not.toContain(DONE)
    expect(card.findAll('a a')).toHaveLength(0)
  })

  it('leads to its analysis on a day with no run planned', () => {
    const card = todayCard(ranToday(RUN_ID, { kind: 'rest', minutes: 0, load: 0, km: 0 }))

    expect(card.get(`a[href="/activity/${RUN_ID}"]`).text()).toContain(DONE)
    expect(card.find('a[href="/session"]').exists()).toBe(false)
  })

  it('keeps the done line in the session link when the answer names no run', () => {
    const card = todayCard(ranToday(null))

    expect(card.find('a[href^="/activity"]').exists()).toBe(false)
    expect(card.get('a[href="/session"]').text()).toContain(DONE)
  })

  it('leads from the banner of the session page to its analysis', async () => {
    const page = await sessionPage(ranToday(RUN_ID))

    const banner = page.get(`a[href="/activity/${RUN_ID}"]`)
    expect(banner.attributes('data-slot')).toBe('card')
    expect(banner.text()).toContain(DONE)
    expect(page.find('[role="status"]').exists()).toBe(false)
  })

  it('keeps the banner of the session page a status when the answer names no run', async () => {
    const page = await sessionPage(ranToday(null))

    expect(page.find('a[href^="/activity"]').exists()).toBe(false)
    const banner = page.get('[role="status"]')
    expect(banner.element.tagName).toBe('P')
    expect(banner.text()).toContain(DONE)
  })
})

describe('the title of a training status page', () => {
  function gate(subPage: boolean) {
    status = { activities_pending: 0, load: {} } as unknown as TrainingStatus
    wrapper = mount(StatusGate, {
      props: { title: 'Week', subPage },
      global: { plugins: [i18n, makeRouter(), createPinia()] },
    })
    return wrapper
  }

  it('leaves the name of a tab to the tab bar below lg, and to screen readers', () => {
    const title = gate(false).get('h2')

    expect(title.text()).toBe('Week')
    expect(title.classes()).toEqual(
      expect.arrayContaining(['sr-only', 'lg:not-sr-only', 'lg:text-page-title']),
    )
  })

  it('shows the title of a sub-page, which no tab names', () => {
    const title = gate(true).get('h2')

    expect(title.text()).toBe('Week')
    expect(title.classes()).not.toContain('sr-only')
  })
})
