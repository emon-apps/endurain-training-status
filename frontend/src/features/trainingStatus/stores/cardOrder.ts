import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import { getStorageItem, removeStorageItem, setStorageItem } from '@/lib/storage'
import { CARD_ORIGINS, type CardScreen } from '@/features/trainingStatus/cardOrigins'
import { arrange, isOrigin, move } from '@/features/trainingStatus/utils/cardOrder'

/** The storage key of the card order; it is device-scoped, so it outlives logout. */
export const CARD_ORDER_STORAGE_KEY = 'trainingStatusCardOrder'

type KeptOrders = Partial<Record<CardScreen, string[]>>

function isCardScreen(screen: string): screen is CardScreen {
  return Object.prototype.hasOwnProperty.call(CARD_ORIGINS, screen)
}

/**
 * The orders kept on the device, without the screens they would lay out in the origin order.
 * A value with one damaged screen is ignored whole and left in storage; a value that held such a
 * screen, or an unknown one, is written back without it.
 * @returns The order kept for each arranged screen.
 */
function readKept(): KeptOrders {
  const value: unknown = getStorageItem(CARD_ORDER_STORAGE_KEY)
  if (typeof value !== 'object' || value === null || Array.isArray(value)) return {}
  const kept: KeptOrders = {}
  for (const [screen, order] of Object.entries(value)) {
    if (!Array.isArray(order) || !order.every((key) => typeof key === 'string')) return {}
    if (!isCardScreen(screen)) continue
    const origin = CARD_ORIGINS[screen]
    if (!isOrigin(arrange(order, origin), origin)) kept[screen] = order
  }
  if (Object.keys(kept).length < Object.keys(value).length) {
    if (Object.keys(kept).length > 0) setStorageItem(CARD_ORDER_STORAGE_KEY, kept)
    else removeStorageItem(CARD_ORDER_STORAGE_KEY)
  }
  return kept
}

/** The card order of the training status screens, kept on the device. */
export const useCardOrderStore = defineStore('trainingStatusCardOrder', () => {
  const kept = ref<KeptOrders>(readKept())
  const arranged = computed(() => Object.keys(kept.value).length > 0)

  function persist(): void {
    if (arranged.value) setStorageItem(CARD_ORDER_STORAGE_KEY, kept.value)
    else removeStorageItem(CARD_ORDER_STORAGE_KEY)
  }

  /**
   * The full order of a screen's cards.
   * @param screen The screen.
   * @returns Every block key of the screen once.
   */
  function orderOf(screen: CardScreen): string[] {
    return arrange(kept.value[screen] ?? null, CARD_ORIGINS[screen])
  }

  /**
   * Keeps the order of a screen after a card is dropped, and forgets it once it is the origin again.
   * @param screen The screen.
   * @param key The card dropped.
   * @param before The card it was dropped before, or null for the end.
   */
  function drop(screen: CardScreen, key: string, before: string | null): void {
    const order = move(orderOf(screen), key, before)
    const next = { ...kept.value }
    if (isOrigin(order, CARD_ORIGINS[screen])) delete next[screen]
    else next[screen] = order
    kept.value = next
    persist()
  }

  /** Puts every screen back in its origin order. */
  function reset(): void {
    kept.value = {}
    persist()
  }

  return { arranged, orderOf, drop, reset }
})
