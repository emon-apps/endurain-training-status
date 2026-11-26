import { clearAuthTokens, getAccessToken, setAuthTokens } from '@/services/authTokens'
import { getApiBaseUrl } from '@/services/runtime'
import { emitSessionExpired } from '@/services/sessionExpiry'

import { clearSession, getSession, saveSession, setLastSyncAt } from './session'
import { syncState } from './state'

export const API_BASE_URL = getApiBaseUrl()

/** Stands in for the access token until the server has been reached. */
export const OFFLINE_TOKEN = 'offline'

const CONNECT_TIMEOUT_MS = 4_000
const SLOW_TIMEOUT_MS = 25_000
const WRITE_TIMEOUT_MS = 30_000
const PROBE_PATH = '/public/server_settings'

type ResponseType = 'json' | 'text' | 'blob' | 'void'

export interface ApiFetchOptions extends RequestInit {
  auth?: boolean
  responseType?: ResponseType
  retryOnUnauthorized?: boolean
  timeoutMs?: number
}

/** Same contract as upstream: non-2xx answers carry the HTTP status. */
export class HttpError extends Error {
  constructor(
    readonly status: number,
    statusText: string,
    readonly detail: unknown = null,
  ) {
    super(
      typeof detail === 'string' && detail.length > 0
        ? `HTTP ${status} ${detail}`
        : `HTTP ${status} ${statusText}`,
    )
    this.name = 'HttpError'
  }
}

/** The server could not be reached. Status 0 keeps it apart from real answers. */
export class OfflineError extends HttpError {
  constructor(readonly timedOut = false) {
    super(0, timedOut ? 'Server timeout' : 'Server unreachable')
    this.name = 'OfflineError'
  }
}

/** A write that cannot be queued was attempted without the server. */
export class NeedsServerError extends HttpError {
  constructor() {
    super(0, 'This action needs the server')
    this.name = 'NeedsServerError'
  }
}

interface Exchange {
  status: number
  statusText: string
  ok: boolean
  body: string | Blob
}

function buildHeaders(init: ApiFetchOptions, bearer: string | null): Headers {
  const headers = new Headers(init.headers)
  if (!headers.has('Accept')) headers.set('Accept', 'application/json')
  // mobile mode: tokens travel in bodies and headers, no cookie, no CSRF
  headers.set('X-Client-Type', 'mobile')
  if (
    init.body &&
    !headers.has('Content-Type') &&
    !(init.body instanceof FormData) &&
    !(init.body instanceof URLSearchParams)
  ) {
    headers.set('Content-Type', 'application/json')
  }
  if (bearer) headers.set('Authorization', `Bearer ${bearer}`)
  return headers
}

/** One request, fully read, with a timer that does not rely on abort support. */
async function exchange(
  path: string,
  init: ApiFetchOptions,
  bearer: string | null,
  timeoutMs: number,
): Promise<Exchange> {
  const controller = new AbortController()
  const onCallerAbort = () => controller.abort()
  init.signal?.addEventListener('abort', onCallerAbort, { once: true })

  const run = (async (): Promise<Exchange> => {
    const headers = buildHeaders(init, bearer)
    let payload = init.body
    if (payload instanceof URLSearchParams) {
      // sent as plain text: the native HTTP bridge does not need to know the class
      if (!headers.has('Content-Type')) {
        headers.set('Content-Type', 'application/x-www-form-urlencoded;charset=UTF-8')
      }
      payload = payload.toString()
    }
    const response = await fetch(`${API_BASE_URL}${path}`, {
      method: init.method,
      body: payload,
      credentials: 'omit',
      headers,
      signal: controller.signal,
    })
    const body = init.responseType === 'blob' ? await response.blob() : await response.text()
    return { status: response.status, statusText: response.statusText, ok: response.ok, body }
  })()

  let timer: ReturnType<typeof setTimeout> | null = null
  try {
    if (timeoutMs <= 0) return await run
    return await Promise.race([
      run,
      new Promise<never>((_, reject) => {
        timer = setTimeout(() => {
          controller.abort()
          reject(new OfflineError(true))
        }, timeoutMs)
      }),
    ])
  } catch (error) {
    if (init.signal?.aborted) throw error
    noteFailure()
    throw error instanceof OfflineError ? error : new OfflineError(false)
  } finally {
    if (timer) clearTimeout(timer)
    init.signal?.removeEventListener('abort', onCallerAbort)
    // a late rejection after the timer fired must not surface as unhandled
    run.catch(() => undefined)
  }
}

function parseDetail(text: string): unknown {
  if (!text) return null
  try {
    const parsed = JSON.parse(text) as { detail?: unknown }
    return parsed.detail ?? parsed
  } catch {
    return text
  }
}

function toError(result: Exchange): HttpError {
  const text = typeof result.body === 'string' ? result.body : ''
  return new HttpError(result.status, result.statusText, parseDetail(text))
}

// ---- reachability ---------------------------------------------------------

type Listener = () => void
const reconnectListeners = new Set<Listener>()
let probing: Promise<boolean> | null = null
let lastProbeAt = 0

/** Called when the server becomes reachable again (or for the first time). */
export function onReconnect(listener: Listener): void {
  reconnectListeners.add(listener)
}

function setReachable(next: boolean): void {
  const before = syncState.reachable
  syncState.reachable = next
  if (next && before !== true) {
    for (const listener of reconnectListeners) listener()
  }
}

/** Asks the server a tiny public question to learn whether it is there. */
export function probe(): Promise<boolean> {
  probing ??= (async () => {
    try {
      if (!syncState.online) {
        setReachable(false)
        return false
      }
      // any HTTP answer means the server is there
      await exchange(PROBE_PATH, { method: 'GET' }, null, CONNECT_TIMEOUT_MS)
      setReachable(true)
      return true
    } catch {
      setReachable(false)
      return false
    } finally {
      lastProbeAt = Date.now()
      probing = null
    }
  })()
  return probing
}

/** Reachability as last known, probing first when nothing is known yet. */
export async function isReachable(maxAgeMs = Infinity): Promise<boolean> {
  if (syncState.reachable === null || Date.now() - lastProbeAt > maxAgeMs) {
    return probe()
  }
  return syncState.reachable
}

function noteFailure(): void {
  // one failed request is not proof: a heavy answer may just be slow
  if (!probing && Date.now() - lastProbeAt > 2_000) void probe()
}

function readTimeout(): number {
  return syncState.reachable === true ? SLOW_TIMEOUT_MS : CONNECT_TIMEOUT_MS
}

// ---- tokens ---------------------------------------------------------------

interface MobileTokens {
  session_id: string
  access_token: string
  refresh_token: string
}

let refreshing: Promise<void> | null = null

/** Trades the stored refresh token for fresh tokens. */
export function refreshTokens(): Promise<void> {
  refreshing ??= (async () => {
    const stored = getSession()
    if (!stored) {
      throw new HttpError(401, 'No stored session')
    }
    const result = await exchange(
      '/auth/refresh',
      { method: 'POST' },
      stored.refreshToken,
      CONNECT_TIMEOUT_MS * 2,
    )
    if (!result.ok) {
      const error = toError(result)
      if (result.status === 401) {
        // the server no longer knows this session: sign in again
        await clearSession()
        clearAuthTokens()
        emitSessionExpired()
      }
      throw error
    }
    const tokens = JSON.parse(result.body as string) as MobileTokens
    await saveSession({
      user: stored.user,
      refreshToken: tokens.refresh_token,
      sessionId: tokens.session_id,
    })
    setAuthTokens(tokens.access_token, '')
    setReachable(true)
  })().finally(() => {
    refreshing = null
  })
  return refreshing
}

async function currentBearer(init: ApiFetchOptions): Promise<string | null> {
  if (init.auth === false) return null
  const token = getAccessToken()
  if ((!token || token === OFFLINE_TOKEN) && getSession()) {
    await refreshTokens()
    return getAccessToken()
  }
  return token
}

// ---- requests -------------------------------------------------------------

/**
 * Sends a request with auth, one retry after a token refresh, and offline
 * errors mapped to {@link OfflineError}.
 */
export async function send(
  path: string,
  init: ApiFetchOptions = {},
  bearerOverride?: string,
): Promise<Exchange> {
  const method = (init.method ?? 'GET').toUpperCase()
  const timeoutMs = init.timeoutMs ?? (method === 'GET' ? readTimeout() : WRITE_TIMEOUT_MS)

  let result = await exchange(
    path,
    init,
    bearerOverride ?? (await currentBearer(init)),
    timeoutMs,
  )
  const canRetry =
    result.status === 401 &&
    !bearerOverride &&
    init.auth !== false &&
    init.retryOnUnauthorized !== false &&
    !path.startsWith('/auth/')
  if (canRetry) {
    await refreshTokens()
    result = await exchange(path, init, getAccessToken(), timeoutMs)
  }
  if (!result.ok) throw toError(result)

  if (syncState.reachable !== true) setReachable(true)
  if (init.auth !== false && method === 'GET') {
    syncState.lastSyncAt = Date.now()
    setLastSyncAt(syncState.lastSyncAt)
  }
  return result
}

/** Turns a successful exchange into what upstream's `apiFetch` returns. */
export function unwrap<T>(result: Exchange, init: ApiFetchOptions): T {
  if (init.responseType === 'void' || result.status === 204) return undefined as T
  if (init.responseType === 'blob' || init.responseType === 'text') return result.body as T
  return parseJson<T>(result.body as string, result.status)
}

export function parseJson<T>(text: string, status = 200): T {
  if (!text) return undefined as T
  try {
    return JSON.parse(text) as T
  } catch {
    throw new HttpError(status, 'Invalid JSON response')
  }
}
