import { Preferences } from '@capacitor/preferences'

import { disableReminder } from '../native/reminder'

/** What survives an app restart: where the server is and who is signed in. */
export interface StoredSession {
  /** Lower-cased username, also the scope of the offline cache. */
  user: string
  refreshToken: string
  sessionId: string
  /** Device id the server handed out, sent back as `X-Device-Id`. */
  deviceId?: string | null
}

const SERVER_KEY = 'endurain.server'
const LAST_SERVER_KEY = 'endurain.lastServer'
const SESSION_KEY = 'endurain.session'
const SYNC_KEY = 'endurain.lastSync'

let serverUrl: string | null = null
let lastServerUrl: string | null = null
let session: StoredSession | null = null
let lastSyncAt: number | null = null

export async function loadSettings(): Promise<void> {
  const [server, last, stored, sync] = await Promise.all([
    Preferences.get({ key: SERVER_KEY }),
    Preferences.get({ key: LAST_SERVER_KEY }),
    Preferences.get({ key: SESSION_KEY }),
    Preferences.get({ key: SYNC_KEY }),
  ])
  serverUrl = server.value || null
  lastServerUrl = last.value || null
  lastSyncAt = sync.value ? Number(sync.value) || null : null
  try {
    session = stored.value ? (JSON.parse(stored.value) as StoredSession) : null
  } catch {
    session = null
  }
}

export function getServerUrl(): string | null {
  return serverUrl
}

/** Last server used, to prefill the setup screen after "change server". */
export function getLastServerUrl(): string | null {
  return lastServerUrl
}

export async function setServerUrl(url: string | null): Promise<void> {
  if (serverUrl) {
    lastServerUrl = serverUrl
    await Preferences.set({ key: LAST_SERVER_KEY, value: serverUrl })
  }
  serverUrl = url
  if (url) {
    await Preferences.set({ key: SERVER_KEY, value: url })
  } else {
    await Preferences.remove({ key: SERVER_KEY })
  }
}

export function getSession(): StoredSession | null {
  return session
}

export async function saveSession(next: StoredSession): Promise<void> {
  session = next
  await Preferences.set({ key: SESSION_KEY, value: JSON.stringify(next) })
}

export async function clearSession(): Promise<void> {
  session = null
  lastSyncAt = null
  await Promise.all([
    Preferences.remove({ key: SESSION_KEY }),
    Preferences.remove({ key: SYNC_KEY }),
    disableReminder(),
  ])
}

export function getLastSyncAt(): number | null {
  return lastSyncAt
}

let syncTimer: ReturnType<typeof setTimeout> | null = null

export function setLastSyncAt(at: number): void {
  lastSyncAt = at
  // written at most every few seconds, it changes on every request
  syncTimer ??= setTimeout(() => {
    syncTimer = null
    if (lastSyncAt !== null) {
      void Preferences.set({ key: SYNC_KEY, value: String(lastSyncAt) })
    }
  }, 3000)
}
