import { reactive } from 'vue'

import { getLastSyncAt } from './session'

/** Shared sync status shown by the shell. */
export const syncState = reactive({
  /** Device has a network at all. */
  online: typeof navigator === 'undefined' ? true : navigator.onLine,
  /** Server answered the last probe; `null` until the first probe ends. */
  reachable: null as boolean | null,
  /** Last time the server answered an authenticated read. */
  lastSyncAt: getLastSyncAt(),
  /** Age of the oldest cached answer shown on the current page. */
  viewDataAt: null as number | null,
  /** Offline edits waiting for the server. */
  pending: 0,
  /** Background requests in flight. */
  busy: 0,
  /** Prefetch progress, `null` when idle. */
  prefetch: null as { done: number; total: number } | null,
})

export function isOffline(): boolean {
  return !syncState.online || syncState.reachable === false
}
