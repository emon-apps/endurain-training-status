/**
 * The full order of a screen's cards from the order kept for it.
 * @param saved The order kept for the screen, or null when none is.
 * @param origin The keys of the screen's blocks, in the order the code lays them out.
 * @returns Every key of `origin` once, kept keys in their kept order, and each key missing from it
 *   right after the key before it in `origin` that is already placed, or first when there is none.
 */
export function arrange(saved: readonly string[] | null, origin: readonly string[]): string[] {
  const known = new Set(origin)
  const order = [...new Set(saved ?? origin)].filter((key) => known.has(key))
  const kept = new Set(order)
  let previous: string | null = null
  for (const key of origin) {
    if (!kept.has(key)) {
      order.splice(previous === null ? 0 : order.indexOf(previous) + 1, 0, key)
    }
    previous = key
  }
  return order
}

/**
 * The order after a card is dropped.
 * @param order The full order of the screen, blocks absent from it right now included.
 * @param key The card dropped.
 * @param before The card it was dropped before, or null for the end.
 * @returns A new full order.
 */
export function move(order: readonly string[], key: string, before: string | null): string[] {
  if (!order.includes(key) || key === before) return [...order]
  const rest = order.filter((other) => other !== key)
  const at = before === null ? -1 : rest.indexOf(before)
  rest.splice(at === -1 ? rest.length : at, 0, key)
  return rest
}

/**
 * Whether a full order is the origin one.
 * @param order The full order of a screen.
 * @param origin The keys of the screen's blocks, in the order the code lays them out.
 * @returns True when both hold the same keys in the same order.
 */
export function isOrigin(order: readonly string[], origin: readonly string[]): boolean {
  return order.length === origin.length && order.every((key, index) => key === origin[index])
}
