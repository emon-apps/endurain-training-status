import { retryMissingImages } from './media'
import { probe, onReconnect } from './net'
import { replayOutbox } from './outbox'
import { prefetchOffline } from './prefetch'
import { getSession } from './session'
import { syncState } from './state'
import { onSignedIn } from '../overrides/http'

const RETRY_MS = 20_000

let refreshView: () => void = () => undefined
let started = false

/** The shell tells us how to make the pages read their data again. */
export function setViewRefresher(refresher: () => void): void {
  refreshView = refresher
}

async function afterReconnect(): Promise<void> {
  retryMissingImages()
  if (!getSession()) return
  if (syncState.pending > 0) {
    await replayOutbox()
    refreshView()
  }
  void prefetchOffline()
}

export function startSync(): void {
  if (started) return
  started = true

  onReconnect(() => void afterReconnect())
  onSignedIn(() => void prefetchOffline(true))

  window.addEventListener('online', () => {
    syncState.online = true
    void probe()
  })
  window.addEventListener('offline', () => {
    syncState.online = false
    syncState.reachable = false
  })
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') void probe()
  })
  // while away, look for the server now and then
  setInterval(() => {
    if (document.visibilityState === 'visible' && syncState.reachable !== true) void probe()
  }, RETRY_MS)

  void probe()
}

/** Manual refresh: look for the server, send queued edits, reload the page data. */
export async function syncNow(): Promise<boolean> {
  const reachable = await probe()
  if (reachable) {
    if (syncState.pending > 0) await replayOutbox()
    refreshView()
  }
  return reachable
}
