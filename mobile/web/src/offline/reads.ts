import { cachedKeys, dropCached, readCached, writeCached } from './cache'
import {
  HttpError,
  OfflineError,
  isReachable,
  parseJson,
  send,
  type ApiFetchOptions,
} from './net'
import { getSession } from './session'
import { syncState } from './state'

/** A cached answer younger than this is not asked again. */
const FRESH_MS = 20_000

const inflight = new Map<string, Promise<void>>()
const servedInView = new Map<string, number>()
const changeListeners = new Set<() => void>()

// answers older than the last write are asked again before being shown
let writeEpoch = 0

/** Cache scope: one namespace per signed-in user, one for public answers. */
export function scopeFor(init: ApiFetchOptions): string {
  return init.auth === false ? 'public' : (getSession()?.user ?? 'public')
}

export function cacheKey(path: string, init: ApiFetchOptions = {}): string {
  return `${scopeFor(init)}|${path}`
}

/** Called when a background refresh changed something shown on this page. */
export function onViewDataChanged(listener: () => void): void {
  changeListeners.add(listener)
}

export function bumpWriteEpoch(): void {
  writeEpoch = Date.now()
}

/** Forgets which answers the previous page showed. */
export function resetView(): void {
  servedInView.clear()
  syncState.viewDataAt = null
}

function noteServed(key: string, at: number): void {
  servedInView.set(key, at)
  let oldest: number | null = null
  for (const value of servedInView.values()) {
    if (oldest === null || value < oldest) oldest = value
  }
  syncState.viewDataAt = oldest
}

async function fetchAndStore(key: string, path: string, init: ApiFetchOptions): Promise<string> {
  const result = await send(path, init)
  const text = result.body as string
  await writeCached(key, text)
  return text
}

function revalidate(key: string, path: string, init: ApiFetchOptions, shown: string): void {
  if (inflight.has(key)) return
  syncState.busy += 1
  const task = (async () => {
    try {
      // not tied to the caller: the answer is worth keeping even if the page left
      const text = await fetchAndStore(key, path, { ...init, signal: undefined })
      if (servedInView.has(key)) {
        noteServed(key, Date.now())
        if (text !== shown) {
          for (const listener of changeListeners) listener()
        }
      }
    } catch (error) {
      const gone =
        error instanceof HttpError &&
        !(error instanceof OfflineError) &&
        (error.status === 403 || error.status === 404)
      if (gone) await dropCached(key)
    } finally {
      syncState.busy -= 1
      inflight.delete(key)
    }
  })()
  inflight.set(key, task)
}

/**
 * Stale-while-revalidate read. A cached answer is returned at once and
 * refreshed in the background; without one, the server is asked directly.
 */
export async function cachedGet<T>(path: string, init: ApiFetchOptions): Promise<T> {
  const key = cacheKey(path, init)
  const hit = await readCached(key)

  if (!hit) {
    if (!(await isReachable())) throw new OfflineError()
    const text = await fetchAndStore(key, path, init)
    noteServed(key, Date.now())
    return parseJson<T>(text)
  }

  const age = Date.now() - hit.at
  if (hit.at < writeEpoch && syncState.pending === 0 && syncState.reachable === true) {
    // something was just written: show the server's view, not the old one
    try {
      const text = await fetchAndStore(key, path, init)
      noteServed(key, Date.now())
      return parseJson<T>(text)
    } catch (error) {
      if (!(error instanceof OfflineError)) throw error
    }
  } else if (age > FRESH_MS && syncState.pending === 0) {
    // queued edits are replayed first, so the server cannot undo them here
    void isReachable().then((reachable) => {
      if (reachable) revalidate(key, path, init, hit.text)
    })
  }

  noteServed(key, hit.at)
  return parseJson<T>(hit.text)
}

/** Resolves when no background refresh is running (used to pace the prefetch). */
export async function whenIdle(): Promise<void> {
  while (inflight.size > 0) {
    await Promise.allSettled([...inflight.values()])
  }
}

/** Rewrites cached answers in place (optimistic view of a queued edit). */
export async function patchCached(
  matches: (path: string) => boolean,
  patch: (value: unknown, path: string) => unknown,
): Promise<void> {
  const prefix = `${scopeFor({})}|`
  for (const key of cachedKeys()) {
    if (!key.startsWith(prefix)) continue
    const path = key.slice(prefix.length)
    if (!matches(path)) continue
    const hit = await readCached(key)
    if (!hit) continue
    try {
      const next = patch(JSON.parse(hit.text), path)
      if (next !== undefined) await writeCached(key, JSON.stringify(next), hit.at)
    } catch {
      // unexpected shape: leave the answer alone
    }
  }
}

export async function peekCached<T>(path: string): Promise<T | null> {
  const hit = await readCached(cacheKey(path))
  if (!hit) return null
  try {
    return JSON.parse(hit.text) as T
  } catch {
    return null
  }
}
