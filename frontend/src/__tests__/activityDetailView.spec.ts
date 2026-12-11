import { beforeEach, describe, expect, it, vi } from 'vitest'

import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { ref } from 'vue'
import { RouterLink } from 'vue-router'

import type { ActivityDto, ActivityStreamDto } from '@/features/activities/types'
import type { TrackLock, TrackLockEligibility } from '@/features/activities/services/activityTrack'
import type { ActivityDetail } from '@/features/trainingStatus/types'

import { apiFetch, HttpError } from '@/services/http'
import { queryKeys } from '@/services/queryKeys'
import i18n from '@/i18n'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import ActivityDetailView from '@/features/activities/views/ActivityDetailView.vue'
import ActivityTrackLockCard from '@/features/activities/components/ActivityTrackLockCard.vue'
import ActivityTrackLockDialog from '@/features/activities/components/ActivityTrackLockDialog.vue'
import { activityUuid, userUuid } from './fixtures/activity'

const { route, viewer } = vi.hoisted(() => ({
  route: { params: {} as Record<string, unknown> },
  viewer: {
    authenticated: true,
    user: null as { id: string; name: string; username: string; avatarUrl: null } | null,
  },
}))

vi.mock('vue-router', () => ({
  useRoute: () => route,
  useRouter: () => ({ push: vi.fn<(to: unknown) => Promise<void>>() }),
  RouterLink: { props: ['to'], template: '<a><slot /></a>' },
}))
vi.mock('@/services/http', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/services/http')>()),
  apiFetch: vi.fn<typeof apiFetch>(),
}))
vi.mock('pinia', async (importOriginal) => ({
  ...(await importOriginal<typeof import('pinia')>()),
  storeToRefs: () => ({ isAuthenticated: ref(viewer.authenticated) }),
}))
vi.mock('@/features/auth/stores/auth', () => ({ useAuthStore: () => ({}) }))
vi.mock('@/features/auth/composables/useCurrentUser', () => ({
  useCurrentUser: () => ({ data: ref(viewer.user) }),
}))

const ACTIVITY_ID = activityUuid(1)
const OWNER_ID = userUuid(7)
const ELIGIBILITY_PATH = `/activities/${ACTIVITY_ID}/track-lock/eligibility`
const ANALYSIS_PATH = `/training_status/activities/${ACTIVITY_ID}`

const LOCK: TrackLock = {
  id: activityUuid(9),
  activity_id: ACTIVITY_ID,
  created_at: '2024-05-01T09:00:00Z',
  track: { id: activityUuid(8), name: 'Stade', lap_m: 400 },
  lane: 1,
  distance_m: 400,
  gps_distance_m: 410,
  total_distance_m: 400,
  started_at: '2024-05-01T06:00:00Z',
  ended_at: '2024-05-01T06:01:00Z',
  lap_seconds: [90],
  laps: [],
  points: [],
}

interface Server {
  activity: ActivityDto
  waypoints: ActivityStreamDto['stream_waypoints']
  lock: TrackLock | null
  eligibility: () => Promise<TrackLockEligibility>
  analysis: () => Promise<ActivityDetail>
}

function activityDto(overrides: Partial<ActivityDto> = {}): ActivityDto {
  return {
    id: ACTIVITY_ID,
    version: 1,
    user_id: OWNER_ID,
    name: 'Morning run',
    activity_type: 'run',
    distance: 10000,
    is_hidden: false,
    start_time: '2024-05-01T07:00:00Z',
    ...overrides,
  }
}

function serve(overrides: Partial<Server> = {}): Server {
  const server: Server = {
    activity: activityDto(),
    waypoints: [{ time: '2024-05-01T07:00:00', lat: 38.72, lon: -9.14 }],
    lock: null,
    eligibility: () => Promise.resolve({ eligible: true }),
    analysis: () => Promise.reject(new HttpError(404, 'Not Found')),
    ...overrides,
  }
  const page = (items: unknown[]) => ({ items, total: items.length, page: 1, next: null })
  vi.mocked(apiFetch).mockImplementation((path, init) => {
    if (path === ELIGIBILITY_PATH) {
      return server.eligibility()
    }
    if (path === ANALYSIS_PATH) {
      return server.analysis()
    }
    if (path === `/activities/${ACTIVITY_ID}/track-lock`) {
      if (init?.method === 'DELETE') {
        server.lock = null
        return Promise.resolve(null)
      }
      return Promise.resolve(server.lock)
    }
    if (path.endsWith(`/activities/${ACTIVITY_ID}/detail`)) {
      return Promise.resolve({
        activity: server.activity,
        laps: page([]),
        sets: page([]),
        workout_steps: page([]),
        owner: null,
      })
    }
    if (path.includes(`/activities/${ACTIVITY_ID}/streams?`)) {
      const stream: ActivityStreamDto = {
        id: activityUuid(3),
        activity_id: ACTIVITY_ID,
        stream_type: 'map',
        stream_waypoints: server.waypoints,
      }
      return Promise.resolve(page([stream]))
    }
    return Promise.resolve(null)
  })
  return server
}

// The app's `staleTime`: a cached answer is not read again unless something invalidates it.
function makeClient(): QueryClient {
  return new QueryClient({ defaultOptions: { queries: { staleTime: 30_000, retry: false } } })
}

async function mountView(client = makeClient()) {
  const wrapper = mount(ActivityDetailView, {
    global: {
      plugins: [i18n, [VueQueryPlugin, { queryClient: client }]],
      stubs: { ActivityGallery: true, ActivityGearCard: true, ActivityTrackLockDialog: true },
    },
  })
  await flushPromises()
  return wrapper
}

function hasLockButton(wrapper: VueWrapper): boolean {
  return wrapper
    .findAll('button')
    .some((button) => button.text() === i18n.global.t('activities.track.open'))
}

function analysisLinks(wrapper: VueWrapper) {
  return wrapper
    .findAllComponents(RouterLink)
    .filter((link) => link.text() === i18n.global.t('activities.trainingAnalysis'))
}

function analysisRequested(): boolean {
  return vi.mocked(apiFetch).mock.calls.some(([path]) => path === ANALYSIS_PATH)
}

function eligibilityRequested(): boolean {
  return vi.mocked(apiFetch).mock.calls.some(([path]) => path === ELIGIBILITY_PATH)
}

describe('ActivityDetailView', () => {
  beforeEach(() => {
    vi.mocked(apiFetch).mockReset()
    viewer.authenticated = true
    viewer.user = null
  })

  it.each(['1', 'abc'])(
    'shows the not-found state without a request when the id %s is not a UUID',
    async (id) => {
      route.params = { id }

      const wrapper = await mountView()

      expect(wrapper.text()).toContain(i18n.global.t('activities.notFound.title'))
      expect(apiFetch).not.toHaveBeenCalled()
    },
  )

  describe('the track lock button', () => {
    beforeEach(() => {
      route.params = { id: ACTIVITY_ID }
      viewer.user = { id: OWNER_ID, name: 'Owner', username: 'owner', avatarUrl: null }
    })

    it('shows on a run the server finds a track lap in', async () => {
      serve({ eligibility: () => Promise.resolve({ eligible: true }) })

      const wrapper = await mountView()

      expect(eligibilityRequested()).toBe(true)
      expect(hasLockButton(wrapper)).toBe(true)
      expect(wrapper.findComponent(ActivityTrackLockDialog).exists()).toBe(true)
    })

    it('stays hidden while the server has not answered', async () => {
      serve({ eligibility: () => new Promise<TrackLockEligibility>(() => {}) })

      const wrapper = await mountView()

      expect(wrapper.text()).toContain('Morning run')
      expect(eligibilityRequested()).toBe(true)
      expect(hasLockButton(wrapper)).toBe(false)
      expect(wrapper.findComponent(ActivityTrackLockDialog).exists()).toBe(false)
    })

    it('stays hidden when the server finds no track lap', async () => {
      serve({ eligibility: () => Promise.resolve({ eligible: false }) })

      const wrapper = await mountView()

      expect(wrapper.text()).toContain('Morning run')
      expect(eligibilityRequested()).toBe(true)
      expect(hasLockButton(wrapper)).toBe(false)
      expect(wrapper.findComponent(ActivityTrackLockDialog).exists()).toBe(false)
    })

    it('stays hidden, and the page shows, when the answer fails', async () => {
      serve({ eligibility: () => Promise.reject(new HttpError(429, 'Too Many Requests')) })

      const wrapper = await mountView()

      expect(wrapper.text()).toContain('Morning run')
      expect(eligibilityRequested()).toBe(true)
      expect(hasLockButton(wrapper)).toBe(false)
      expect(wrapper.findComponent(ActivityTrackLockDialog).exists()).toBe(false)
    })

    it.each<[string, Partial<Server>]>([
      ["someone else's activity", { activity: activityDto({ user_id: userUuid(8) }) }],
      ['an activity that is not a run', { activity: activityDto({ activity_type: 'ride' }) }],
      ['an activity without a recorded position', { waypoints: [] }],
      ['a locked activity', { lock: LOCK }],
    ])('is not asked of the server for %s', async (_case, overrides) => {
      serve(overrides)

      const wrapper = await mountView()

      expect(wrapper.text()).toContain('Morning run')
      expect(eligibilityRequested()).toBe(false)
      expect(hasLockButton(wrapper)).toBe(false)
    })

    it('stays hidden on a locked activity whose earlier answer was yes', async () => {
      serve({ lock: LOCK })
      const client = makeClient()
      // A failed refresh after locking leaves this answer in the cache.
      client.setQueryData<TrackLockEligibility>(
        queryKeys.activities.trackLockEligibility(ACTIVITY_ID),
        { eligible: true },
      )

      const wrapper = await mountView(client)

      expect(wrapper.find('[data-testid="track-lock-card"]').exists()).toBe(true)
      expect(hasLockButton(wrapper)).toBe(false)
    })

    it('comes back once the lock is removed, without reloading the page', async () => {
      const server = serve({ lock: LOCK, eligibility: () => Promise.resolve({ eligible: true }) })
      const client = makeClient()
      // Read before the lock was set and still fresh: only the unlock's invalidation renews it.
      client.setQueryData<TrackLockEligibility>(
        queryKeys.activities.trackLockEligibility(ACTIVITY_ID),
        { eligible: false },
      )
      const wrapper = await mountView(client)
      expect(wrapper.find('[data-testid="track-lock-card"]').exists()).toBe(true)
      expect(hasLockButton(wrapper)).toBe(false)

      const card = wrapper.findComponent(ActivityTrackLockCard)
      card.findComponent(ConfirmDialog).vm.$emit('confirm')
      await flushPromises()

      expect(server.lock).toBeNull()
      expect(wrapper.find('[data-testid="track-lock-card"]').exists()).toBe(false)
      expect(eligibilityRequested()).toBe(true)
      expect(hasLockButton(wrapper)).toBe(true)
    })
  })

  describe('the training analysis link', () => {
    const analysed = () => Promise.resolve({ activity_id: ACTIVITY_ID } as ActivityDetail)

    beforeEach(() => {
      route.params = { id: ACTIVITY_ID }
      viewer.user = { id: OWNER_ID, name: 'Owner', username: 'owner', avatarUrl: null }
    })

    it.each<[string, () => Promise<TrackLockEligibility>]>([
      ['beside the track button', () => Promise.resolve({ eligible: true })],
      ['without the track button', () => Promise.resolve({ eligible: false })],
    ])('leads the owner to the analysis of this activity %s', async (_case, eligibility) => {
      serve({ analysis: analysed, eligibility })

      const wrapper = await mountView()

      const links = analysisLinks(wrapper)
      expect(links).toHaveLength(1)
      expect(links[0]?.props('to')).toEqual({
        name: 'training-status-activity',
        params: { id: ACTIVITY_ID },
      })
    })

    it.each<[string, () => Promise<ActivityDetail>]>([
      ['while the analysis is loading', () => new Promise<ActivityDetail>(() => {})],
      ['when the activity has no analysis', () => Promise.reject(new HttpError(404, 'Not Found'))],
      ['when the analysis fails', () => Promise.reject(new HttpError(500, 'Server Error'))],
    ])('is absent %s', async (_case, analysis) => {
      serve({ analysis })

      const wrapper = await mountView()

      expect(wrapper.text()).toContain('Morning run')
      expect(analysisRequested()).toBe(true)
      expect(analysisLinks(wrapper)).toHaveLength(0)
    })

    it.each<[string, () => void, Partial<Server>]>([
      [
        'a visitor who is not signed in',
        () => {
          viewer.authenticated = false
          viewer.user = null
        },
        {},
      ],
      ["someone else's activity", () => {}, { activity: activityDto({ user_id: userUuid(8) }) }],
    ])('is absent, and the analysis is not asked for, for %s', async (_case, who, overrides) => {
      who()
      serve({ analysis: analysed, ...overrides })

      const wrapper = await mountView()

      expect(wrapper.text()).toContain('Morning run')
      expect(analysisRequested()).toBe(false)
      expect(analysisLinks(wrapper)).toHaveLength(0)
    })
  })
})
