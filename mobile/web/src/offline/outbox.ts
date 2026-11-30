import { readMeta, writeMeta } from './cache'
import { HttpError, OfflineError, send } from './net'
import { bumpWriteEpoch, patchCached, peekCached } from './reads'
import { syncState } from './state'

/** A write kept on the phone until the server can take it. */
interface QueuedWrite {
  id: string
  method: string
  path: string
  body: string | null
  /** Headers that belong to the edit itself (`If-Match` version of the record). */
  headers?: Record<string, string>
  at: number
  attempts: number
}

type Json = Record<string, unknown>

interface QueueRule {
  method: string
  path: RegExp
  /** Safe to send twice: may be queued even when the first try timed out. */
  idempotent: boolean
  /**
   * A write to the same path still waiting takes the new body and keeps its place and its `If-Match`: two
   * edits made offline leave one, sent at the version that was read, instead of a second one refused with 412.
   */
  replacesQueued?: boolean
  /** Shows the edit in the cached answers and returns what the caller expects. */
  apply: (body: Json, path: string) => Promise<unknown>
}

function isRecord(value: unknown): value is Json {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/**
 * Writes that can wait for the server. Everything else is refused offline.
 * Each rule mirrors one upstream service call; see README before adding one.
 */
const RULES: QueueRule[] = [
  // a day's fatigue rating: saveFatigueRating(day, rating, version)
  {
    method: 'PUT',
    path: /^\/training_status\/fatigue\/\d{4}-\d{2}-\d{2}$/,
    // the If-Match version makes a second delivery a refusal, not a second rating
    idempotent: true,
    replacesQueued: true,
    apply: async (body, path) => {
      const day = path.slice('/training_status/fatigue/'.length)
      const rating = typeof body.rating === 'number' ? body.rating : null
      await patchCached(
        (cached) => cached === '/training_status',
        (value) => {
          if (!isRecord(value) || !isRecord(value.recovery)) return undefined
          const series = value.recovery.series
          if (!isRecord(series) || !Array.isArray(series.fatigue)) return undefined
          const points = (series.fatigue as Json[]).filter((point) => point.day !== day)
          if (rating !== null) points.push({ day, value: rating })
          series.fatigue = points
          return value
        },
      )
      // the version stays the one read: the write in the queue goes out at it
      await patchCached(
        (cached) => cached === path,
        (value) => (isRecord(value) ? { ...value, rating } : undefined),
      )
      return (await peekCached<Json>(path)) ?? { date: day, rating, version: 0 }
    },
  },
  // activity name, notes, visibility: editActivity(id, input, version)
  {
    method: 'PATCH',
    path: /^\/activities\/[^/?]+$/,
    // the If-Match version makes a second delivery a refusal, not a second edit
    idempotent: true,
    apply: async (body, path) => {
      const id = path.slice('/activities/'.length)
      const merge = (activity: unknown) =>
        isRecord(activity) && activity.id === id ? { ...activity, ...body } : activity
      await patchCached(
        (cached) => /^\/(activities|users\/[^/]+\/activities)([/?]|$)/.test(cached),
        (value) => {
          if (!isRecord(value)) return undefined
          if (value.id === id) return merge(value)
          if (isRecord(value.activity) && value.activity.id === id) {
            return { ...value, activity: merge(value.activity) }
          }
          if (Array.isArray(value.items)) return { ...value, items: value.items.map(merge) }
          return undefined
        },
      )
      const plain = await peekCached<Json>(path)
      if (plain) return plain
      const detail = await peekCached<Json>(`${path}/detail`)
      const inner = detail ? detail.activity : null
      return isRecord(inner) ? inner : { id, ...body }
    },
  },
  // new weight entry: createWeightEntry(input)
  {
    method: 'POST',
    path: /^\/health\/weight$/,
    idempotent: false,
    apply: async (body) => {
      const entry = { ...body, id: `local-${Date.now()}` }
      await patchCached(
        (path) => /^\/health\/weight\?.*page_number=1(&|$)/.test(path),
        (value) => {
          if (!isRecord(value)) return undefined
          const items = Array.isArray(value.items) ? value.items : []
          return {
            ...value,
            items: [entry, ...items],
            total: (typeof value.total === 'number' ? value.total : items.length) + 1,
          }
        },
      )
      return entry
    },
  },
]

let queue: QueuedWrite[] = []
let replaying: Promise<void> | null = null
const dropListeners = new Set<(count: number) => void>()

export async function openOutbox(): Promise<void> {
  queue = (await readMeta<QueuedWrite[]>('outbox')) ?? []
  syncState.pending = queue.length
}

async function persist(): Promise<void> {
  syncState.pending = queue.length
  await writeMeta('outbox', queue)
}

export function resetOutbox(): void {
  queue = []
  syncState.pending = 0
}

/** Called when the server refused queued edits for good. */
export function onWritesDropped(listener: (count: number) => void): void {
  dropListeners.add(listener)
}

export function findRule(method: string, path: string, body: unknown): QueueRule | null {
  if (body !== undefined && body !== null && typeof body !== 'string') return null
  return RULES.find((rule) => rule.method === method && rule.path.test(path)) ?? null
}

/** Stores the write, shows it in the cache, and answers like the server would. */
export async function enqueue<T>(
  rule: QueueRule,
  method: string,
  path: string,
  body: string | null,
  headers?: Record<string, string>,
): Promise<T> {
  let parsed: Json = {}
  try {
    const value: unknown = body ? JSON.parse(body) : {}
    if (isRecord(value)) parsed = value
  } catch {
    // keep the empty object
  }
  // the write being sent has left with its body: an edit made meanwhile queues behind it
  const waiting = rule.replacesQueued
    ? queue.find(
        (write, index) =>
          write.method === method && write.path === path && !(replaying && index === 0),
      )
    : undefined
  if (waiting) {
    waiting.body = body
  } else {
    queue.push({
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      method,
      path,
      body,
      headers,
      at: Date.now(),
      attempts: 0,
    })
  }
  await persist()
  return (await rule.apply(parsed, path)) as T
}

/** Sends queued writes in order. Stops at the first one the network refuses. */
export function replayOutbox(): Promise<void> {
  replaying ??= (async () => {
    let sent = 0
    let dropped = 0
    while (queue.length > 0) {
      const next = queue[0] as QueuedWrite
      try {
        await send(next.path, {
          method: next.method,
          body: next.body ?? undefined,
          headers: next.headers,
        })
        sent += 1
      } catch (error) {
        if (error instanceof OfflineError) break
        const status = error instanceof HttpError ? error.status : 0
        next.attempts += 1
        // a 4xx will not get better; a 5xx gets a few tries
        if (status === 401 || (status >= 500 && next.attempts < 3)) {
          await persist()
          break
        }
        dropped += 1
      }
      queue.shift()
      await persist()
    }
    if (sent > 0 || dropped > 0) bumpWriteEpoch()
    if (dropped > 0) {
      for (const listener of dropListeners) listener(dropped)
    }
  })().finally(() => {
    replaying = null
  })
  return replaying
}
