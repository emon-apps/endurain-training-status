import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import type { RouteLocationNormalized, RouteLocationNormalizedLoaded } from 'vue-router'

const { isEnabled } = vi.hoisted(() => ({
  isEnabled: vi.fn<(flag: string) => boolean>(() => true),
}))

vi.mock('@/features/config/composables/useAppConfig', () => ({
  useFeatureFlags: () => ({ isEnabled }),
}))

const { fetchOnboardingStatus } = vi.hoisted(() => ({
  fetchOnboardingStatus: vi.fn<() => Promise<{ onboardingRequired: boolean }>>(),
}))

vi.mock('@/features/auth/services/onboarding', () => ({ fetchOnboardingStatus }))

import { authGuard, scrollBehavior } from '@/router'
import { useAuthStore } from '@/features/auth/stores/auth'
import { queryClient } from '@/plugins/vueQuery'
import { queryKeys } from '@/services/queryKeys'

/**
 * Builds a minimal route location for guard assertions.
 *
 * @param meta - Route meta flags under test.
 * @param fullPath - Target full path.
 * @returns A route location accepted by {@link authGuard}.
 */
function routeTo(
  meta: Record<string, unknown>,
  fullPath = '/target',
  query: Record<string, string> = {},
  hash = '',
): RouteLocationNormalized {
  return {
    fullPath: fullPath + hash,
    path: fullPath,
    name: 'target',
    meta,
    query,
    params: {},
    hash,
    matched: [],
    redirectedFrom: undefined,
  } as unknown as RouteLocationNormalized
}

describe('authGuard', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    isEnabled.mockReturnValue(true)
    fetchOnboardingStatus.mockReset()
    fetchOnboardingStatus.mockResolvedValue({ onboardingRequired: false })
  })

  afterEach(() => {
    // The query client is a singleton; drop any seeded current user between tests.
    queryClient.clear()
  })

  it('lets the navigation through, without a login redirect, when the session could not be restored', async () => {
    const auth = useAuthStore()
    auth.isReady = true
    auth.restoreFailed = true

    const result = await authGuard(routeTo({ requiresAuth: true }, '/activities'))

    expect(result).toBe(true)
    expect(fetchOnboardingStatus).not.toHaveBeenCalled()
  })

  it('redirects unauthenticated users to login with a redirect query', async () => {
    const auth = useAuthStore()
    auth.isReady = true

    const result = await authGuard(routeTo({ requiresAuth: true }, '/activities'))

    expect(result).toEqual({ name: 'login', query: { redirect: '/activities' } })
  })

  it('keeps one-time credentials and the fragment out of the login redirect', async () => {
    const auth = useAuthStore()
    auth.isReady = true

    const result = await authGuard(
      routeTo(
        { requiresAuth: true },
        '/settings',
        { code: 'x', state: 'y', tab: '2' },
        '#step_up_ticket=z',
      ),
    )

    expect(result).toEqual({ name: 'login', query: { redirect: '/settings?tab=2' } })
  })

  it('allows authenticated users through protected routes', async () => {
    const auth = useAuthStore()
    auth.isReady = true
    auth.isAuthenticated = true

    const result = await authGuard(routeTo({ requiresAuth: true }))

    expect(result).toBe(true)
  })

  it('redirects authenticated users away from guest-only routes', async () => {
    const auth = useAuthStore()
    auth.isReady = true
    auth.isAuthenticated = true

    const result = await authGuard(routeTo({ requiresAuth: false, guestOnly: true }))

    expect(result).toEqual({ name: 'home' })
  })

  it('lets an in-progress SSO mobile-app handoff reach the login view even when already authenticated', async () => {
    const auth = useAuthStore()
    auth.isReady = true
    auth.isAuthenticated = true

    const result = await authGuard(
      routeTo({ requiresAuth: false, guestOnly: true }, '/login', {
        sso: 'success',
        session_id: '42de30a8-8592-475b-96ba-8dc3d9406051',
        redirect: 'endurain://auth/sso/callback',
        external_redirect: 'true',
      }),
    )

    expect(result).toBe(true)
  })

  it('blocks routes whose feature flag is disabled', async () => {
    isEnabled.mockReturnValue(false)
    const auth = useAuthStore()
    auth.isReady = true
    auth.isAuthenticated = true

    const result = await authGuard(routeTo({ requiresAuth: false, feature: 'signUp' }))

    expect(result).toEqual({ name: 'home' })
    expect(isEnabled).toHaveBeenCalledWith('signUp')
  })

  it('allows administrators through admin-only routes', async () => {
    const auth = useAuthStore()
    auth.isReady = true
    auth.isAuthenticated = true
    queryClient.setQueryData(queryKeys.currentUser(), { accessType: 'admin' })

    const result = await authGuard(routeTo({ requiresAuth: true, requiresAdmin: true }))

    expect(result).toBe(true)
  })

  it('redirects non-administrators away from admin-only routes', async () => {
    const auth = useAuthStore()
    auth.isReady = true
    auth.isAuthenticated = true
    queryClient.setQueryData(queryKeys.currentUser(), { accessType: 'regular' })

    const result = await authGuard(routeTo({ requiresAuth: true, requiresAdmin: true }))

    expect(result).toEqual({ name: 'home' })
  })

  describe('MFA enrolment', () => {
    /**
     * Builds a named route location, so the guard can tell the enrolment route apart.
     *
     * @param name - Route name.
     * @returns A route location accepted by {@link authGuard}.
     */
    function namedRoute(name: string): RouteLocationNormalized {
      return { ...routeTo({ requiresAuth: true }, `/${name}`), name }
    }

    it('sends a signed-in user the server requires to enrol to the enrolment page, from anywhere', async () => {
      const auth = useAuthStore()
      auth.isReady = true
      auth.isAuthenticated = true
      auth.requireMfaEnrolment()

      const result = await authGuard(namedRoute('activities'))

      expect(result).toEqual({ name: 'mfa-enrolment' })
    })

    it('lets the user open the enrolment page', async () => {
      const auth = useAuthStore()
      auth.isReady = true
      auth.isAuthenticated = true
      auth.requireMfaEnrolment()

      const result = await authGuard(namedRoute('mfa-enrolment'))

      expect(result).toBe(true)
    })

    it('lets the user go anywhere again once enrolment is complete', async () => {
      const auth = useAuthStore()
      auth.isReady = true
      auth.isAuthenticated = true
      auth.requireMfaEnrolment()
      auth.completeMfaEnrolment()

      const result = await authGuard(namedRoute('activities'))

      expect(result).toBe(true)
    })

    it('does not trap a visitor who is not signed in', async () => {
      const auth = useAuthStore()
      auth.isReady = true
      auth.requireMfaEnrolment()

      const result = await authGuard({ ...namedRoute('login'), meta: { requiresAuth: false } })

      expect(result).toBe(true)
    })
  })

  describe('first-run onboarding', () => {
    const onboardingRoute = { requiresAuth: false, guestOnly: true }

    /**
     * Builds a named route location, so the guard can tell the onboarding route apart.
     *
     * @param name - Route name.
     * @param meta - Route meta flags.
     * @returns A route location accepted by {@link authGuard}.
     */
    function namedRoute(name: string, meta: Record<string, unknown>): RouteLocationNormalized {
      return { ...routeTo(meta, `/${name}`), name }
    }

    it('sends visitors from the login screen to onboarding while no account exists', async () => {
      fetchOnboardingStatus.mockResolvedValue({ onboardingRequired: true })
      useAuthStore().isReady = true

      const result = await authGuard(namedRoute('login', onboardingRoute))

      expect(result).toEqual({ name: 'onboarding' })
    })

    it('sends visitors from a protected route to onboarding while no account exists', async () => {
      fetchOnboardingStatus.mockResolvedValue({ onboardingRequired: true })
      useAuthStore().isReady = true

      const result = await authGuard(namedRoute('activities', { requiresAuth: true }))

      expect(result).toEqual({ name: 'onboarding' })
    })

    it('lets visitors open onboarding while it is required', async () => {
      fetchOnboardingStatus.mockResolvedValue({ onboardingRequired: true })
      useAuthStore().isReady = true

      const result = await authGuard(namedRoute('onboarding', onboardingRoute))

      expect(result).toBe(true)
    })

    it('sends visitors from onboarding to login once an account exists', async () => {
      useAuthStore().isReady = true

      const result = await authGuard(namedRoute('onboarding', onboardingRoute))

      expect(result).toEqual({ name: 'login' })
    })

    it('does not request the status for an authenticated session', async () => {
      const auth = useAuthStore()
      auth.isReady = true
      auth.isAuthenticated = true

      const result = await authGuard(namedRoute('activities', { requiresAuth: true }))

      expect(result).toBe(true)
      expect(fetchOnboardingStatus).not.toHaveBeenCalled()
    })

    it('treats a failed status request as not required', async () => {
      fetchOnboardingStatus.mockRejectedValue(new Error('network'))
      useAuthStore().isReady = true

      const login = await authGuard(namedRoute('login', onboardingRoute))
      const onboarding = await authGuard(namedRoute('onboarding', onboardingRoute))

      expect(login).toBe(true)
      expect(onboarding).toEqual({ name: 'login' })
    })

    it('never refetches a cached "not required" status', async () => {
      useAuthStore().isReady = true

      await authGuard(namedRoute('login', onboardingRoute))
      await authGuard(namedRoute('login', onboardingRoute))

      expect(fetchOnboardingStatus).toHaveBeenCalledTimes(1)
    })

    it('re-checks a cached "required" status on every navigation', async () => {
      fetchOnboardingStatus.mockResolvedValue({ onboardingRequired: true })
      useAuthStore().isReady = true

      await authGuard(namedRoute('login', onboardingRoute))
      fetchOnboardingStatus.mockResolvedValue({ onboardingRequired: false })
      const result = await authGuard(namedRoute('onboarding', onboardingRoute))

      expect(fetchOnboardingStatus).toHaveBeenCalledTimes(2)
      expect(result).toEqual({ name: 'login' })
    })
  })
})

describe('scrollBehavior', () => {
  const at = (path: string, query: Record<string, string> = {}) =>
    routeTo({}, path, query) as RouteLocationNormalizedLoaded
  const week = (query: Record<string, string> = {}) => at('/training-status/week', query)
  const anchor = routeTo(
    {},
    '/training-status/fitness',
    {},
    '#recovery',
  ) as RouteLocationNormalizedLoaded

  it('keeps the position when only the week of the training status changes', async () => {
    expect(await scrollBehavior(week({ week: '2026-11-23' }), week(), null)).toBe(false)
    expect(await scrollBehavior(week(), week({ week: '2026-11-23' }), null)).toBe(false)
  })

  it('scrolls to the top when anything else changes with the week', async () => {
    const other = at('/training-status/overview')
    expect(await scrollBehavior(other, week({ week: '2026-11-23' }), null)).toEqual({ top: 0 })
    const tab = week({ week: '2026-11-23', tab: 'load' })
    expect(await scrollBehavior(tab, week(), null)).toEqual({ top: 0 })
  })

  it('restores the saved position first', async () => {
    const saved = { left: 0, top: 640 }
    expect(await scrollBehavior(week({ week: '2026-11-23' }), week(), saved)).toEqual(saved)
  })

  it("offsets an anchor by the scroll margin of its element, which the router's scroll ignores", async () => {
    // set by a stylesheet, as the utility class does, so only the computed style sees it
    const style = document.createElement('style')
    style.textContent = '#recovery { scroll-margin-top: 72px }'
    const section = document.createElement('section')
    section.id = 'recovery'
    document.head.append(style)
    document.body.append(section)
    try {
      expect(await scrollBehavior(anchor, at('/training-status/overview'), null)).toEqual({
        el: '#recovery',
        top: 72,
      })
    } finally {
      section.remove()
      style.remove()
    }
  })

  it('scrolls again to an anchor the page is already on', async () => {
    expect(await scrollBehavior(anchor, anchor, null)).toEqual({ el: '#recovery', top: 0 })
  })

  it('does not offset an anchor whose element is not on the page', async () => {
    expect(await scrollBehavior(anchor, at('/training-status/overview'), null)).toEqual({
      el: '#recovery',
      top: 0,
    })
  })
})
