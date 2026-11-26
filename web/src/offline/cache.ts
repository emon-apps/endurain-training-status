import { clear, createStore, del, get, set } from 'idb-keyval'

/** One cached GET answer: the raw JSON text and when the server sent it. */
export interface CachedResponse {
  at: number
  text: string
}

interface IndexRow {
  at: number
  used: number
  size: number
}

// sizes are counted in characters of JSON text
const MAX_TOTAL = 150_000_000
const MAX_ENTRY = 12_000_000
const BIG_ENTRY = 400_000

const responses = createStore('endurain-responses', 'kv')
const meta = createStore('endurain-meta', 'kv')

let index = new Map<string, IndexRow>()
let saveTimer: ReturnType<typeof setTimeout> | null = null

export async function openCache(): Promise<void> {
  try {
    const stored = await get<Record<string, IndexRow>>('index', meta)
    index = new Map(Object.entries(stored ?? {}))
  } catch {
    index = new Map()
  }
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden') void saveIndex()
  })
}

async function saveIndex(): Promise<void> {
  try {
    await set('index', Object.fromEntries(index), meta)
  } catch {
    // best effort, the index is rebuilt lazily from reads
  }
}

function saveIndexSoon(): void {
  saveTimer ??= setTimeout(() => {
    saveTimer = null
    void saveIndex()
  }, 800)
}

export async function readCached(key: string): Promise<CachedResponse | null> {
  try {
    const hit = await get<CachedResponse>(key, responses)
    if (!hit) {
      index.delete(key)
      return null
    }
    index.set(key, { at: hit.at, used: Date.now(), size: hit.text.length })
    saveIndexSoon()
    return hit
  } catch {
    return null
  }
}

export async function writeCached(key: string, text: string, at = Date.now()): Promise<void> {
  if (text.length > MAX_ENTRY) {
    await dropCached(key)
    return
  }
  try {
    await set(key, { at, text } satisfies CachedResponse, responses)
    index.set(key, { at, used: Date.now(), size: text.length })
    await evict()
    saveIndexSoon()
  } catch {
    // quota or private mode: the app still works online
  }
}

export async function dropCached(key: string): Promise<void> {
  index.delete(key)
  saveIndexSoon()
  try {
    await del(key, responses)
  } catch {
    // nothing to drop
  }
}

/** Drops least recently used answers, the big ones (streams) first. */
async function evict(): Promise<void> {
  let total = cacheSize()
  if (total <= MAX_TOTAL) return
  const rows = [...index.entries()].sort((a, b) => a[1].used - b[1].used)
  for (const pass of ['big', 'any'] as const) {
    for (const [key, row] of rows) {
      if (total <= MAX_TOTAL * 0.9) return
      if (!index.has(key) || (pass === 'big' && row.size < BIG_ENTRY)) continue
      total -= row.size
      await dropCached(key)
    }
  }
}

export function cacheSize(): number {
  let total = 0
  for (const row of index.values()) total += row.size
  return total
}

export function cacheCount(): number {
  return index.size
}

export function cachedKeys(): string[] {
  return [...index.keys()]
}

export async function clearCache(): Promise<void> {
  index = new Map()
  try {
    await Promise.all([clear(responses), clear(meta)])
  } catch {
    // nothing stored
  }
}

/** Small persisted values next to the index (outbox, media list). */
export function readMeta<T>(key: string): Promise<T | undefined> {
  return get<T>(key, meta).catch(() => undefined)
}

export function writeMeta<T>(key: string, value: T): Promise<void> {
  return set(key, value, meta).catch(() => undefined)
}
