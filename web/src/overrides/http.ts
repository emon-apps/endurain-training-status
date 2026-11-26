/**
 * Mobile replacement for upstream `src/services/http.ts` (same exports).
 * Reads go through the offline cache, writes through the outbox, and auth
 * uses the backend's mobile mode (refresh token kept on the phone).
 */
import { getAccessToken } from '@/services/authTokens'

import { clearCache } from '~/offline/cache'
import { clearMedia } from '~/offline/media'
import {
  API_BASE_URL,
  HttpError,
  NeedsServerError,
  OFFLINE_TOKEN,
  OfflineError,
  isReachable,
  refreshTokens,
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
const LIVE_GETS = [/\/refresh(\?|$)/, /^\/auth\//, /\/export(\?|$)/]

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
  session_id: string
  access_token: string
  refresh_token?: string
}

function loginName(init: ApiFetchOptions): string | null {
  if (init.body instanceof URLSearchParams) return init.body.get('username')
  if (typeof init.body === 'string') {
    try {
      const parsed = JSON.parse(init.body) as { username?: unknown }
      return typeof parsed.username === 'string' ? parsed.username : null
    } catch {
      return null
    }
  }
  return null
}

/** Login and MFA: keep the refresh token, hand upstream the shape it expects. */
async function signIn<T>(path: string, init: ApiFetchOptions): Promise<T> {
  const result = unwrap<TokenBody | Record<string, unknown>>(
    await send(path, { ...init, timeoutMs: init.timeoutMs ?? 10_000 }),
    init,
  )
  if (result && typeof result === 'object' && 'refresh_token' in result) {
    const tokens = result as TokenBody
    await saveSession({
      user: (loginName(init) ?? 'user').trim().toLowerCase(),
      refreshToken: tokens.refresh_token as string,
      sessionId: tokens.session_id,
    })
    // after upstream has stored the tokens and loaded the profile
    setTimeout(() => {
      for (const listener of signedInListeners) listener()
    }, 1500)
    // upstream must not see the refresh token (newer versions refuse such an answer)
    const answer: Record<string, unknown> = { ...tokens, csrf_token: '' }
    delete answer.refresh_token
    return answer as T
  }
  return result as T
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
    session_id: stored.sessionId,
    access_token: getAccessToken() ?? OFFLINE_TOKEN,
    csrf_token: '',
    token_type: 'bearer',
    next_step: 'tokens',
    expires_in: 0,
    refresh_token_expires_in: 0,
  } as T
}

/** Tells the server when it can be reached, and always forgets local data. */
async function signOut<T>(): Promise<T> {
  const stored = getSession()
  try {
    if (stored) {
      await send('/auth/logout', { method: 'POST', timeoutMs: 4000 }, stored.refreshToken)
    }
  } catch {
    // unreachable or already gone: local data is removed either way
  }
  await clearSession()
  resetOutbox()
  await Promise.all([clearCache(), clearMedia()])
  syncState.lastSyncAt = null
  return { message: 'Logout successful' } as T
}

async function queue<T>(
  rule: NonNullable<ReturnType<typeof findRule>>,
  method: string,
  path: string,
  body: string | null,
): Promise<T> {
  const result = await enqueue<T>(rule, method, path, body)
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
    if (rule) return queue<T>(rule, method, path, body)
    for (const listener of needsServerListeners) listener()
    throw new NeedsServerError()
  }

  try {
    const result = unwrap<T>(await send(path, init), init)
    bumpWriteEpoch()
    return result
  } catch (error) {
    if (!(error instanceof OfflineError)) throw error
    // a timed-out write may have landed: only repeat what is safe to repeat
    if (rule && (!error.timedOut || rule.idempotent)) {
      return queue<T>(rule, method, path, body)
    }
    for (const listener of needsServerListeners) listener()
    throw error
  }
}

export async function apiFetch<T>(path: string, init: ApiFetchOptions = {}): Promise<T> {
  const method = (init.method ?? 'GET').toUpperCase()

  if (path === '/auth/refresh') return restore<T>()
  if (path === '/auth/logout') return signOut<T>()
  if (path === '/auth/login' || path === '/auth/mfa/verify') return signIn<T>(path, init)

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
