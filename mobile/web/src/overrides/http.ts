/**
 * Mobile replacement for upstream `src/services/http.ts` (same exports).
 * Reads go through the offline cache, writes through the outbox, and auth
 * uses the backend's mobile mode (refresh token kept on the phone).
 */
import { getAccessToken } from '@/services/authTokens'
import { generateCodeChallenge, generateCodeVerifier } from '@/features/auth/utils/pkce'

import { clearCache } from '~/offline/cache'
import { clearMedia } from '~/offline/media'
import {
  API_BASE_URL,
  HttpError,
  NeedsServerError,
  OFFLINE_TOKEN,
  OfflineError,
  isReachable,
  knownDeviceId,
  refreshTokens,
  rememberDeviceId,
  send,
  unwrap,
  type ApiFetchOptions,
} from '~/offline/net'
import { enqueue, findRule, resetOutbox } from '~/offline/outbox'
import { bumpWriteEpoch, cachedGet } from '~/offline/reads'
import { clearSession, getSession, saveSession } from '~/offline/session'
import { syncState } from '~/offline/state'

export { API_BASE_URL, HttpError }
export type { ApiFetchOptions }

// GETs that trigger work on the server: never answered from the cache
// a job status read from the cache would never move: always ask the server
// a session told "on your watch" from an old copy may have changed since: unread offline
const LIVE_GETS = [
  /\/refresh(\?|$)/,
  /^\/auth\//,
  /\/export(\?|$)/,
  /^\/jobs\//,
  /^\/garmin\/workouts(\?|$)/,
]

const needsServerListeners = new Set<() => void>()
const signedInListeners = new Set<() => void>()
const queuedListeners = new Set<() => void>()

/** Called when an edit was kept on the phone for later. */
export function onQueued(listener: () => void): void {
  queuedListeners.add(listener)
}

/** Called once a login went through (the offline prefetch starts there). */
export function onSignedIn(listener: () => void): void {
  signedInListeners.add(listener)
}

/** Called when an action was refused because the server is out of reach. */
export function onNeedsServer(listener: () => void): void {
  needsServerListeners.add(listener)
}

interface TokenBody {
  next_step?: string
  session_id: string
  access_token: string
  refresh_token?: string
  device_id?: string | null
}

// PKCE verifier and username of the sign-in in progress (login, then MFA or password change)
let pendingVerifier: string | null = null
let pendingUser: string | null = null

function loginName(init: ApiFetchOptions): string | null {
  return init.body instanceof URLSearchParams ? init.body.get('username') : null
}

/**
 * Sign-in steps in the backend's mobile mode. A mobile login carries a PKCE
 * challenge and ends with `next_step: "exchange"`; the session is then traded
 * for tokens with the verifier. The refresh token stays here, and upstream gets
 * the web-shaped token answer it expects.
 */
async function signIn<T>(path: string, init: ApiFetchOptions): Promise<T> {
  let request = init
  if (path === '/auth/login' && init.body instanceof URLSearchParams) {
    pendingVerifier = generateCodeVerifier()
    pendingUser = loginName(init)
    const form = new URLSearchParams(init.body)
    form.set('code_challenge', await generateCodeChallenge(pendingVerifier))
    form.set('code_challenge_method', 'S256')
    request = { ...init, body: form }
  }
  let answer = unwrap<TokenBody | Record<string, unknown>>(
    await send(path, { ...request, timeoutMs: init.timeoutMs ?? 10_000 }),
    init,
  )
  if (!answer || typeof answer !== 'object') return answer as T
  rememberDeviceId((answer as TokenBody).device_id)

  if (answer.next_step === 'exchange' && pendingVerifier) {
    const exchangeInit: ApiFetchOptions = {
      method: 'POST',
      body: JSON.stringify({ code_verifier: pendingVerifier }),
      auth: false,
      timeoutMs: 10_000,
    }
    answer = unwrap<TokenBody | Record<string, unknown>>(
      await send(`/auth/sessions/${String(answer.session_id)}/tokens`, exchangeInit),
      exchangeInit,
    )
    rememberDeviceId((answer as TokenBody).device_id)
  }

  if (answer.next_step === 'tokens' && typeof answer.refresh_token === 'string') {
    const tokens = answer as TokenBody
    await saveSession({
      user: (pendingUser ?? 'user').trim().toLowerCase(),
      refreshToken: tokens.refresh_token as string,
      sessionId: tokens.session_id,
      deviceId: knownDeviceId(),
    })
    pendingVerifier = null
    // after upstream has stored the tokens and loaded the profile
    setTimeout(() => {
      for (const listener of signedInListeners) listener()
    }, 1500)
    // upstream refuses a token answer that carries a refresh token
    const web: Record<string, unknown> = { ...tokens }
    delete web.refresh_token
    delete web.device_id
    return web as T
  }
  return answer as T
}

/**
 * Upstream calls this at start to restore the session. Answered from the
 * stored session so the app opens at once; the real refresh runs behind.
 */
function restore<T>(): T {
  const stored = getSession()
  if (!stored) throw new HttpError(401, 'No stored session')
  void refreshTokens().catch(() => undefined)
  return {
    next_step: 'tokens',
    session_id: stored.sessionId,
    access_token: getAccessToken() ?? OFFLINE_TOKEN,
    token_type: 'bearer',
    expires_in: 0,
    refresh_token_expires_in: 0,
  } as T
}

/** Tells the server when it can be reached, and always forgets local data. */
async function signOut<T>(): Promise<T> {
  const stored = getSession()
  try {
    if (stored) {
      await send('/auth/logout', {
        method: 'POST',
        body: JSON.stringify({ refresh_token: stored.refreshToken }),
        auth: false,
        timeoutMs: 4000,
      })
    }
  } catch {
    // unreachable or already gone: local data is removed either way
  }
  await clearSession()
  resetOutbox()
  await Promise.all([clearCache(), clearMedia()])
  syncState.lastSyncAt = null
  return { idp_logout_url: null } as T
}

async function queue<T>(
  rule: NonNullable<ReturnType<typeof findRule>>,
  method: string,
  path: string,
  body: string | null,
  init: ApiFetchOptions,
): Promise<T> {
  // the record version travels with the edit
  const ifMatch = new Headers(init.headers).get('If-Match')
  const result = await enqueue<T>(rule, method, path, body, ifMatch ? { 'If-Match': ifMatch } : undefined)
  for (const listener of queuedListeners) listener()
  return result
}

async function write<T>(method: string, path: string, init: ApiFetchOptions): Promise<T> {
  const rule = findRule(method, path, init.body)
  const body = typeof init.body === 'string' ? init.body : null

  // known to be away: do not make the user wait for a timeout. An action that
  // cannot be queued gets a fresh look first, the server may just be back.
  const recheck = syncState.reachable === false && !rule
  if (!(await isReachable(recheck ? 5_000 : Infinity))) {
    if (rule) return queue<T>(rule, method, path, body, init)
    for (const listener of needsServerListeners) listener()
    throw new NeedsServerError()
  }

  try {
    const result = unwrap<T>(await send(path, init), init)
    bumpWriteEpoch()
    return result
  } catch (error) {
    // a 412 says the server changed since our read: the re-read that follows must reach it
    if (error instanceof HttpError && error.status === 412) bumpWriteEpoch()
    if (!(error instanceof OfflineError)) throw error
    // a timed-out write may have landed: only repeat what is safe to repeat
    if (rule && (!error.timedOut || rule.idempotent)) {
      return queue<T>(rule, method, path, body, init)
    }
    for (const listener of needsServerListeners) listener()
    throw error
  }
}

export async function apiFetch<T>(path: string, init: ApiFetchOptions = {}): Promise<T> {
  const method = (init.method ?? 'GET').toUpperCase()

  if (path === '/auth/refresh') return restore<T>()
  if (path === '/auth/logout') return signOut<T>()
  // every sign-in step: login, MFA, forced password change, SSO session exchange
  if (method === 'POST' && path.startsWith('/auth/')) return signIn<T>(path, init)

  if (method === 'GET') {
    const json = init.responseType === undefined || init.responseType === 'json'
    if (json && !LIVE_GETS.some((pattern) => pattern.test(path))) {
      return cachedGet<T>(path, init)
    }
    if (!(await isReachable())) throw new OfflineError()
    return unwrap<T>(await send(path, init), init)
  }

  // the realtime ticket is asked again and again: never worth a toast
  if (path === '/ws/ticket') {
    if (syncState.reachable !== true) throw new OfflineError()
    return unwrap<T>(await send(path, init), init)
  }

  return write<T>(method, path, init)
}
