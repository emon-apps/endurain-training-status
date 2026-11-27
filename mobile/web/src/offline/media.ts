import { clear, createStore, del, get, set } from 'idb-keyval'

import { getRuntimeBackendHost } from '@/services/runtime'

import { syncState } from './state'

/**
 * Images served by the backend (map previews, avatars, activity photos, login
 * photo) are shown from a copy kept on the phone.
 *
 * The page lives on https://localhost and the backend answers everything with
 * `Cross-Origin-Resource-Policy: same-site`, so the webview refuses a plain
 * `<img src="https://server/...">`. `fetch` is not concerned (native HTTP on the
 * phone), so each such image is fetched, stored, and shown from a blob URL.
 * The same copy serves offline. Map tiles are left alone: they come from the
 * tile provider, not from the backend.
 */
const store = createStore('endurain-media', 'kv')
const INDEX_KEY = '__index__'

const MAX_IMAGE_BYTES = 4_000_000
const MAX_TOTAL_BYTES = 80_000_000
const REFRESH_AFTER_MS = 24 * 3600_000
const FETCH_TIMEOUT_MS = 20_000

interface Row {
  size: number
  at: number
  used: number
}

let index = new Map<string, Row>()
let saveTimer: ReturnType<typeof setTimeout> | null = null
const objectUrls = new Map<string, string>()
const loading = new Map<string, Promise<string | null>>()
// images handed back their own address because no copy could be had
const givenBack = new WeakMap<HTMLImageElement, string>()

function isServerUrl(src: string): boolean {
  const host = getRuntimeBackendHost()
  return host !== null && src.startsWith(`${host}/`)
}

/** Same picture, same key: the signed token of a preview changes, the picture does not. */
function keyFor(src: string): string {
  try {
    const url = new URL(src)
    url.searchParams.delete('t')
    return url.toString()
  } catch {
    return src
  }
}

function saveIndexSoon(): void {
  saveTimer ??= setTimeout(() => {
    saveTimer = null
    void set(INDEX_KEY, Object.fromEntries(index), store).catch(() => undefined)
  }, 800)
}

async function evict(): Promise<void> {
  let total = mediaBytes()
  if (total <= MAX_TOTAL_BYTES) return
  const rows = [...index.entries()].sort((a, b) => a[1].used - b[1].used)
  for (const [key, row] of rows) {
    if (total <= MAX_TOTAL_BYTES * 0.9) return
    index.delete(key)
    total -= row.size
    await del(key, store).catch(() => undefined)
  }
}

async function download(src: string, key: string): Promise<string | null> {
  if (!syncState.online || syncState.reachable === false) return null
  try {
    const blob = await Promise.race([
      fetch(src, { credentials: 'omit' }).then((response) =>
        response.ok ? response.blob() : null,
      ),
      new Promise<null>((resolve) => setTimeout(() => resolve(null), FETCH_TIMEOUT_MS)),
    ])
    if (!blob || blob.size === 0) return null
    const url = URL.createObjectURL(blob)
    objectUrls.set(key, url)
    if (blob.size <= MAX_IMAGE_BYTES) {
      await set(key, blob, store)
      index.set(key, { size: blob.size, at: Date.now(), used: Date.now() })
      await evict()
      saveIndexSoon()
    }
    return url
  } catch {
    return null
  }
}

/** A blob URL for a backend image: from memory, from the phone, else from the server. */
function objectUrlFor(src: string): Promise<string | null> {
  const key = keyFor(src)
  const ready = objectUrls.get(key)
  if (ready) return Promise.resolve(ready)
  const pending = loading.get(key)
  if (pending) return pending

  const task = (async () => {
    const row = index.get(key)
    if (row) {
      try {
        const blob = await get<Blob>(key, store)
        if (blob) {
          const url = URL.createObjectURL(blob)
          objectUrls.set(key, url)
          row.used = Date.now()
          saveIndexSoon()
          // an old copy is shown now and replaced for the next time
          if (Date.now() - row.at > REFRESH_AFTER_MS) void download(src, key)
          return url
        }
      } catch {
        // unreadable copy: ask the server
      }
      index.delete(key)
    }
    return download(src, key)
  })().finally(() => loading.delete(key))
  loading.set(key, task)
  return task
}

async function adopt(image: HTMLImageElement): Promise<void> {
  const attribute = image.getAttribute('src')
  // our own writes (blob URL, removed attribute) come back through the observer
  if (!attribute || attribute.startsWith('blob:') || attribute.startsWith('data:')) return
  const src = image.src
  if (!isServerUrl(src)) {
    delete image.dataset.serverSrc
    return
  }
  if (givenBack.get(image) === src) return

  image.dataset.serverSrc = src
  // stop the direct load before the webview refuses it
  image.removeAttribute('src')
  const url = await objectUrlFor(src)
  if (image.dataset.serverSrc !== src) return
  if (url) {
    image.src = url
  } else {
    // no copy and no server: the page's own fallback (initials, empty slot) takes over
    givenBack.set(image, src)
    image.src = src
  }
}

function consider(node: Node): void {
  if (node instanceof HTMLImageElement) {
    void adopt(node)
  } else if (node instanceof Element) {
    for (const image of node.querySelectorAll('img')) void adopt(image)
  }
}

export async function watchMedia(): Promise<void> {
  try {
    const stored = await get<Record<string, Row>>(INDEX_KEY, store)
    index = new Map(Object.entries(stored ?? {}))
  } catch {
    index = new Map()
  }
  new MutationObserver((records) => {
    for (const record of records) {
      if (record.type === 'attributes') consider(record.target)
      else record.addedNodes.forEach(consider)
    }
  }).observe(document.documentElement, {
    subtree: true,
    childList: true,
    attributes: true,
    attributeFilter: ['src'],
  })
  consider(document.documentElement)
}

/** Tries again the images that could not be had while the server was away. */
export function retryMissingImages(): void {
  for (const image of document.querySelectorAll<HTMLImageElement>('img[data-server-src]')) {
    if (givenBack.has(image)) {
      givenBack.delete(image)
      void adopt(image)
    }
  }
}

/** Fetches and keeps a backend image ahead of time (prefetch). */
export async function rememberImage(src: string | null | undefined): Promise<void> {
  if (!src || !isServerUrl(src)) return
  const key = keyFor(src)
  if (index.has(key) || objectUrls.has(key)) return
  await objectUrlFor(src)
}

export function mediaBytes(): number {
  let total = 0
  for (const row of index.values()) total += row.size
  return total
}

export function mediaCount(): number {
  return index.size
}

export async function clearMedia(): Promise<void> {
  index = new Map()
  for (const url of objectUrls.values()) URL.revokeObjectURL(url)
  objectUrls.clear()
  try {
    await clear(store)
  } catch {
    // nothing stored
  }
}
