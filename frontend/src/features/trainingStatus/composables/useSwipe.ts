import { onBeforeUnmount, readonly, ref } from 'vue'

import {
  type SwipeTrace,
  startsInField,
  swipeDirection,
  swipeOffset,
} from '@/features/trainingStatus/utils/swipe'

/**
 * Follow one finger across an element and report a swipe once it comes up.
 * @param accepts Whether a finger that went down on this element may swipe here.
 * @param onSwipe Called with the direction of a swipe recognised by `swipeDirection`, while `offset` still holds the
 * finger's travel.
 * @returns The pointer handlers to bind on the element, and `offset`: how far a swipe in the making has gone, per
 * `swipeOffset`, 0 the rest of the time.
 */
export function useSwipe(
  accepts: (start: Element) => boolean,
  onSwipe: (direction: 'next' | 'previous') => void,
) {
  let trace: (SwipeTrace & { id: number }) | null = null
  const offset = ref(0)

  // Listened to on `window`: the second finger of a pinch may land outside the element.
  function onOtherDown(e: PointerEvent) {
    if (trace && e.pointerId !== trace.id) {
      trace.pointers += 1
      offset.value = 0
    }
  }

  function stop() {
    trace = null
    offset.value = 0
    window.removeEventListener('pointerdown', onOtherDown, true)
  }

  // A mouse or a stylus selects text, and a drag in a field moves its caret: the swipe is a finger's, elsewhere.
  function onDown(e: PointerEvent) {
    if (e.pointerType !== 'touch' || !e.isPrimary || startsInField(e.target)) return
    if (!(e.target instanceof Element) || !accepts(e.target)) return
    stop()
    trace = {
      id: e.pointerId,
      points: [{ x: e.clientX, y: e.clientY }],
      width: window.innerWidth,
      pointers: 1,
    }
    window.addEventListener('pointerdown', onOtherDown, true)
  }

  function onMove(e: PointerEvent) {
    if (trace?.id !== e.pointerId) return
    trace.points.push({ x: e.clientX, y: e.clientY })
    // The finger moves the row it lifted, and leaves the page where it was.
    const lifted = e.target instanceof Element && e.target.closest('[data-lifted]') !== null
    offset.value = lifted ? 0 : swipeOffset(trace)
  }

  function onUp(e: PointerEvent) {
    if (trace?.id !== e.pointerId) return
    // A row lifted by this pointer still carries `data-lifted` here: its drag ends on `window`, after us.
    if (e.target instanceof Element && e.target.closest('[data-lifted]')) return stop()
    trace.points.push({ x: e.clientX, y: e.clientY })
    const direction = swipeDirection(trace)
    if (direction) onSwipe(direction)
    stop()
  }

  // The browser took the finger, to scroll or to zoom: no pointerup follows.
  function onCancel(e: PointerEvent) {
    if (trace?.id === e.pointerId) stop()
  }

  onBeforeUnmount(stop)

  return { onDown, onMove, onUp, onCancel, offset: readonly(offset) }
}
