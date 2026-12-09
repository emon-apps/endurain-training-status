import { type Ref, watch } from 'vue'

import {
  type PressOutcome,
  pressOutcome,
  useHoldToLift,
} from '@/features/trainingStatus/composables/useHoldToLift'
import { move } from '@/features/trainingStatus/utils/cardOrder'
import { SWIPE_EDGE, startsInField } from '@/features/trainingStatus/utils/swipe'

// A button, a disclosure or a field keeps its own press; on a chart a held finger reads a value;
// a session row lifts itself, and the week's day list is all drop targets for those rows.
const KEEPS_PRESS = 'button, summary, [data-swipe], [data-move-role], [data-no-card-lift]'

/**
 * What a press on a card has become: as on a session row under a finger or a stylus, never under
 * a mouse, which keeps selecting text and hovering charts.
 * @param pointer The `pointerType` of the press.
 * @param heldMs How long the press has lasted.
 * @param distance How far the pointer is from where it went down.
 * @returns Whether to lift now, wait, or leave the press to the page.
 */
export function cardPressOutcome(pointer: string, heldMs: number, distance: number): PressOutcome {
  return pointer === 'mouse' ? 'release' : pressOutcome(pointer, heldMs, distance)
}

/**
 * The vertical extent of a card in the page.
 * @property key The card's key.
 * @property top Its top edge, in page pixels.
 * @property bottom Its bottom edge, in page pixels.
 */
export interface CardBounds {
  key: string
  top: number
  bottom: number
}

// `display: none` leaves an empty box: a hidden card takes no place.
function isShown(card: CardBounds): boolean {
  return card.bottom > card.top
}

/**
 * The card a lifted card would drop before, read from the finger rather than from the lifted
 * card, which may be taller than the screen.
 * @param y The finger's height in the page.
 * @param others The other cards of the stack in their order, as laid out before the lift, hidden
 *   ones included.
 * @returns The key of the first shown card whose middle is below the finger, or null for the end.
 */
export function cardDropBefore(y: number, others: readonly CardBounds[]): string | null {
  for (const card of others) {
    if (isShown(card) && y < (card.top + card.bottom) / 2) return card.key
  }
  return null
}

/**
 * Whether dropping a card before another changes the order shown.
 * @param cards The cards of the stack in their order, hidden ones included.
 * @param key The card dropped.
 * @param before The card it is dropped before, or null for the end.
 * @returns False when the card lands where it already was among the shown cards.
 */
export function reorders(
  cards: readonly CardBounds[],
  key: string,
  before: string | null,
): boolean {
  const order = cards.filter(isShown).map((card) => card.key)
  return move(order, key, before).some((other, index) => other !== order[index])
}

interface Placed extends CardBounds {
  el: HTMLElement
}

/**
 * Hold a card of a stack to lift it and drop it at another place of the stack. Cards carry their
 * key in `data-card-key`; a region marked `data-no-card-lift` never lifts its card. Only a finger
 * or a stylus held still lifts a card.
 * @param stack The element holding the cards; its handlers are bound from its mount.
 * @param onDrop Called with the card dropped and the card it now comes before, or null for the
 *   end, when the order shown changes.
 */
export function useCardDrag(
  stack: Readonly<Ref<HTMLElement | null>>,
  onDrop: (key: string, before: string | null) => void,
): void {
  let card: HTMLElement | null = null
  let cards: Placed[] = []
  let others: Placed[] = []
  let at = -1
  let span = 0
  let before: string | null = null

  const hold = useHoldToLift({
    outcome: cardPressOutcome,
    onLift() {
      const found = stack.value?.querySelectorAll<HTMLElement>('[data-card-key]') ?? []
      cards = [...found].map((el) => {
        const box = el.getBoundingClientRect()
        const top = box.top + window.scrollY
        return { el, key: el.dataset.cardKey ?? '', top, bottom: top + box.height }
      })
      at = cards.findIndex((placed) => placed.el === card)
      others = cards.filter((_, index) => index !== at)
      const shown = cards.filter(isShown)
      const self = shown.findIndex((placed) => placed.el === card)
      const lifted = shown[self]
      const next = shown[self + 1]
      const previous = shown[self - 1]
      // The lifted card's height and the gap after it: what the cards it passes move by.
      if (!lifted) span = 0
      else if (next) span = next.top - lifted.top
      else if (previous) span = lifted.bottom - previous.bottom
      else span = lifted.bottom - lifted.top
    },
    onFollow(_x, y) {
      // The bounds taken at the lift: measured while the cards make room, the place would flicker.
      before = cardDropBefore(y + window.scrollY, others)
      const place = before === null ? others.length : others.findIndex((o) => o.key === before)
      others.forEach((other, index) => {
        let shift = 0
        if (index >= at && index < place) shift = -span
        else if (index < at && index >= place) shift = span
        other.el.style.translate = shift === 0 ? '' : `0 ${shift}px`
      })
    },
    onDrop() {
      const key = card?.dataset.cardKey
      if (key !== undefined && reorders(cards, key, before)) onDrop(key, before)
    },
    onEnd() {
      for (const other of others) other.el.style.translate = ''
      card = null
      cards = []
      others = []
      at = -1
      span = 0
      before = null
    },
  })

  function onPointerDown(event: PointerEvent): void {
    const target = event.target instanceof Element ? event.target : null
    const found = target?.closest<HTMLElement>('[data-card-key]') ?? null
    // The bands along the sides of the screen belong to Android's back gesture.
    const onEdge = event.clientX < SWIPE_EDGE || event.clientX > window.innerWidth - SWIPE_EDGE
    const lifts =
      found !== null &&
      stack.value?.contains(found) === true &&
      !onEdge &&
      !startsInField(target) &&
      target?.closest(KEEPS_PRESS) === null
    if (hold.arm(event, lifts ? found : null)) card = found
  }

  /**
   * Only a finger or a stylus arms a card, so a mouse keeps its text selection, its context menu
   * and its link drag. Under a held finger, they would take the press from the card.
   */
  function preventWhileHeld(event: Event): void {
    if (hold.holding()) event.preventDefault()
  }

  watch(
    stack,
    (el, _previous, onCleanup) => {
      if (!el) return
      el.addEventListener('pointerdown', onPointerDown)
      el.addEventListener('touchmove', hold.onTouchMove, { passive: false })
      el.addEventListener('contextmenu', preventWhileHeld)
      el.addEventListener('dragstart', preventWhileHeld)
      el.addEventListener('selectstart', preventWhileHeld)
      el.addEventListener('click', hold.onClickCapture, { capture: true })
      onCleanup(() => {
        el.removeEventListener('pointerdown', onPointerDown)
        el.removeEventListener('touchmove', hold.onTouchMove)
        el.removeEventListener('contextmenu', preventWhileHeld)
        el.removeEventListener('dragstart', preventWhileHeld)
        el.removeEventListener('selectstart', preventWhileHeld)
        el.removeEventListener('click', hold.onClickCapture, { capture: true })
      })
    },
    { immediate: true },
  )
}
