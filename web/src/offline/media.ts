import { clear, createStore, del, get, keys, set } from 'idb-keyval'

import { getRuntimeBackendHost } from '@/services/runtime'

/**
 * Keeps a copy of the server images the pages showed (avatars, activity
 * photos) and puts it back when the same image fails to load offline.
 * Map tiles are left alone: the tile provider is not ours to mirror.
 */
const store = createStore('endurain-media', 'kv')
const MAX_IMAGE_BYTES = 3_000_000
const MAX_IMAGES = 300

const known = new Set<string>()
const objectUrls = new Map<string, string>()

function isServerImage(target: EventTarget | null): target is HTMLImageElement {
  const host = getRuntimeBackendHost()
  return (
    target instanceof HTMLImageElement &&
    host !== null &&
    target.src.startsWith(`${host}/`) &&
    !target.classList.contains('leaflet-tile')
  )
}

async function remember(src: string): Promise<void> {
  if (known.has(src)) return
  known.add(src)
  try {
    const response = await fetch(src)
    if (!response.ok) return
    const blob = await response.blob()
    if (blob.size === 0 || blob.size > MAX_IMAGE_BYTES) return
    await set(src, blob, store)
    if (known.size > MAX_IMAGES) {
      const oldest = known.values().next().value
      if (oldest) {
        known.delete(oldest)
        await del(oldest, store)
      }
    }
  } catch {
    known.delete(src)
  }
}

async function restore(image: HTMLImageElement): Promise<void> {
  const src = image.src
  if (image.dataset.offlineTried === src) return
  image.dataset.offlineTried = src
  try {
    const blob = await get<Blob>(src, store)
    if (!blob) return
    const url = objectUrls.get(src) ?? URL.createObjectURL(blob)
    objectUrls.set(src, url)
    image.src = url
  } catch {
    // no copy: the page shows its own fallback
  }
}

export async function watchMedia(): Promise<void> {
  try {
    for (const key of await keys(store)) known.add(String(key))
  } catch {
    // storage unavailable: images simply need the server
  }
  // load and error do not bubble, so listen on the way down
  document.addEventListener(
    'load',
    (event) => {
      if (isServerImage(event.target)) void remember(event.target.src)
    },
    true,
  )
  document.addEventListener(
    'error',
    (event) => {
      if (isServerImage(event.target)) void restore(event.target)
    },
    true,
  )
}

export async function clearMedia(): Promise<void> {
  known.clear()
  for (const url of objectUrls.values()) URL.revokeObjectURL(url)
  objectUrls.clear()
  try {
    await clear(store)
  } catch {
    // nothing stored
  }
}
