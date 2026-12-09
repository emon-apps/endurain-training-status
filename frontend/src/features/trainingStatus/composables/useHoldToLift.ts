import { onScopeDispose } from 'vue'

export const HOLD_MS = 500
export const SLOP_PX = 8
/** Share of the window height, at its top and at its bottom, where a drag scrolls the page. */
export const EDGE_SHARE = 0.15
const EDGE_STEP_PX = 12

/**
 * Classes of an element while it is lifted. Its `touch-action` stays the default: `none` would
 * stop the page from scrolling under a finger, so a lifted element stops the scroll by cancelling
 * its `touchmove` instead.
 */
export const LIFTED_LOOK =
  'data-lifted:relative data-lifted:z-10 data-lifted:scale-102 data-lifted:rounded-card data-lifted:bg-card data-lifted:shadow-lg'

export type PressOutcome = 'wait' | 'lift' | 'release'

/**
 * What a press has become. A mouse lifts once it moves; a finger or a stylus must first be held
 * still, and moving earlier leaves the touch to the page, which scrolls.
 * @param pointer The `pointerType` of the press.
 * @param heldMs How long the press has lasted.
 * @param distance How far the pointer is from where it went down.
 * @returns Whether to lift now, wait, or leave the press to the page.
 */
export function pressOutcome(pointer: string, heldMs: number, distance: number): PressOutcome {
  if (pointer === 'mouse') return distance > SLOP_PX ? 'lift' : 'wait'
  if (distance > SLOP_PX) return 'release'
  return heldMs >= HOLD_MS ? 'lift' : 'wait'
}

/**
 * Pixels the page scrolls in one frame for a pointer at `y` in a window `height` high.
 * @param y The pointer's height in the window.
 * @param height The window height.
 * @returns The step, negative upwards, 0 away from the edges.
 */
export function edgeScroll(y: number, height: number): number {
  if (y < height * EDGE_SHARE) return -EDGE_STEP_PX
  if (y > height * (1 - EDGE_SHARE)) return EDGE_STEP_PX
  return 0
}

/**
 * What one kind of liftable element does at each step of a press.
 * @property outcome Decides the press, as `pressOutcome` does.
 * @property onLift Called as the element lifts, before it carries `data-lifted` and follows.
 * @property onFollow Called with the pointer's window position each time the element follows it.
 * @property onDrop Called with the pointer's window position when a lifted element is let go.
 * @property onEnd Called when the press ends, dropped, cancelled or never lifted.
 */
export interface Lifter {
  outcome: (pointer: string, heldMs: number, distance: number) => PressOutcome
  onLift: () => void
  onFollow: (x: number, y: number) => void
  onDrop: (x: number, y: number) => void
  onEnd: () => void
}

interface Press {
  lifter: Lifter
  pointerId: number
  pointer: string
  el: HTMLElement
  startX: number
  startY: number
  scrollY: number
  scrollEnd: number
  pageHeight: number
  parentTop: number
  since: number
  x: number
  y: number
  timer: number
  frame: number
  lifted: boolean
  /** Once beyond `SLOP_PX` from the press: an element held still never scrolls the page. */
  moved: boolean
}

// One press for the whole page: a session row sits inside a card, and the press that armed the
// row must not arm the card too.
let press: Press | null = null
// Set from `onDrop`: nothing else lifts until `letGo`, so nothing is carried over a drop not yet drawn.
let kept: Lifter | null = null
let swallowClick = false
let touchEndBound = 0

// A finger's click comes in a later task than its pointerup, once `swallowClick` is cleared, and
// it follows even a long press whose context menu was cancelled. Its touchend shares the
// pointerup's task: cancelling it is what keeps Chromium from sending that click.
function onTouchEnd(event: TouchEvent): void {
  if (swallowClick && event.cancelable) event.preventDefault()
}

function decide(heldMs: number): void {
  if (!press || press.lifted) return
  const distance = Math.hypot(press.x - press.startX, press.y - press.startY)
  const outcome = press.lifter.outcome(press.pointer, heldMs, distance)
  if (outcome === 'lift') lift(press)
  else if (outcome === 'release') end()
}

function lift(p: Press): void {
  window.clearTimeout(p.timer)
  // On the lifted element itself: `useSwipe` reads `data-lifted` on the target of the captured
  // events to leave the tab where it is.
  p.el.setPointerCapture(p.pointerId)
  // Only once captured: `onTouchMove` cancels every move of a lifted press, and an element gone
  // from the page throws above, leaving the touch to the browser, which cancels the pointer.
  p.lifted = true
  p.scrollEnd = document.documentElement.scrollHeight - window.innerHeight
  p.pageHeight = pageHeight()
  p.parentTop = pageTop(p.el.parentElement)
  // Before `data-lifted`, whose `scale` would grow the boxes `onLift` may measure.
  p.lifter.onLift()
  p.el.dataset.lifted = ''
  follow(p)
  p.frame = requestAnimationFrame(edgeFrame)
}

function pageHeight(): number {
  return document.documentElement.getBoundingClientRect().height
}

function pageTop(el: Element | null): number {
  return el ? el.getBoundingClientRect().top + window.scrollY : 0
}

function carry(p: Press): void {
  // The element keeps its place in its parent: what opens above pushes it down as far as its
  // parent moved, which its own `translate` and `scale` cannot.
  const pushed = pageTop(p.el.parentElement) - p.parentTop
  const dy = p.y + window.scrollY - (p.startY + p.scrollY) - pushed
  // `translate`, not `transform`: the lifted element's `scale` applies to `transform` and would
  // carry it 2 % off the finger.
  p.el.style.translate = `0 ${dy}px`
}

function follow(p: Press): void {
  carry(p)
  p.lifter.onFollow(p.x, p.y)
}

function edgeFrame(): void {
  const p = press
  if (!p?.lifted) return
  // The translated element's box grows the scrollable height: the end taken before it moved
  // bounds the scroll, moved by what the layout alone gained since.
  const end = p.scrollEnd + pageHeight() - p.pageHeight
  const step = Math.min(
    p.moved ? edgeScroll(p.y, window.innerHeight) : 0,
    Math.max(end - window.scrollY, 0),
  )
  if (step !== 0) {
    window.scrollBy(0, step)
    follow(p)
  } else {
    carry(p)
  }
  p.frame = requestAnimationFrame(edgeFrame)
}

function onPointerMove(event: PointerEvent): void {
  const p = press
  if (!p || event.pointerId !== p.pointerId) return
  p.x = event.clientX
  p.y = event.clientY
  if (Math.hypot(p.x - p.startX, p.y - p.startY) > SLOP_PX) p.moved = true
  if (p.lifted) follow(p)
  else decide(event.timeStamp - p.since)
}

function onPointerUp(event: PointerEvent): void {
  const p = press
  if (!p || event.pointerId !== p.pointerId) return
  // The press is the whole page's: a drop that throws must not leave it lifted.
  try {
    if (p.lifted) {
      p.x = event.clientX
      p.y = event.clientY
      follow(p)
      // A mouse's click follows its pointerup in the same task and would open the element's link.
      swallowClick = true
      window.setTimeout(() => {
        swallowClick = false
      })
      p.lifter.onDrop(p.x, p.y)
    }
  } finally {
    end()
  }
}

function onPointerCancel(event: PointerEvent): void {
  if (event.pointerId === press?.pointerId) end()
}

function onVisibility(): void {
  if (document.visibilityState === 'hidden') end()
}

function end(): void {
  const p = press
  if (!p) return
  press = null
  window.clearTimeout(p.timer)
  cancelAnimationFrame(p.frame)
  window.removeEventListener('pointermove', onPointerMove)
  window.removeEventListener('pointerup', onPointerUp)
  window.removeEventListener('pointercancel', onPointerCancel)
  window.removeEventListener('blur', end)
  document.removeEventListener('visibilitychange', onVisibility)
  if (p.el.hasPointerCapture(p.pointerId)) p.el.releasePointerCapture(p.pointerId)
  delete p.el.dataset.lifted
  p.el.style.translate = ''
  p.lifter.onEnd()
}

/**
 * Hold an element to lift it, follow the pointer with it, scroll the page at the window's edges
 * and let it go. Only one press is armed at a time on the whole page.
 * @param lifter What the element does at each step of the press.
 * @returns `arm`, to call on every `pointerdown` of the bound element; `holding`, whether this
 *   lifter's press is armed; `keep` and `letGo`, to keep the page's one lift past the end of the
 *   press and to give it back; and the `touchmove` and capturing `click` handlers to bind on the
 *   element from its mount.
 */
export function useHoldToLift(lifter: Lifter) {
  /**
   * Arms a press on an element, unless a press is already armed or the pointer cannot lift it.
   * @param event The `pointerdown`.
   * @param el The element the press would lift, or null when it lifts nothing here.
   * @returns Whether the press was armed.
   */
  function arm(event: PointerEvent, el: HTMLElement | null): boolean {
    swallowClick = false
    if (!el || press || kept || !event.isPrimary || event.button !== 0) return false
    if (lifter.outcome(event.pointerType, 0, 0) === 'release') return false
    press = {
      lifter,
      pointerId: event.pointerId,
      pointer: event.pointerType,
      el,
      startX: event.clientX,
      startY: event.clientY,
      scrollY: window.scrollY,
      scrollEnd: 0,
      pageHeight: 0,
      parentTop: 0,
      since: event.timeStamp,
      x: event.clientX,
      y: event.clientY,
      timer: window.setTimeout(() => decide(HOLD_MS), HOLD_MS),
      frame: 0,
      lifted: false,
      moved: false,
    }
    window.addEventListener('pointermove', onPointerMove)
    window.addEventListener('pointerup', onPointerUp)
    window.addEventListener('pointercancel', onPointerCancel)
    window.addEventListener('blur', end)
    document.addEventListener('visibilitychange', onVisibility)
    return true
  }

  function holding(): boolean {
    return press?.lifter === lifter
  }

  function keep(): void {
    kept = lifter
  }

  function letGo(): void {
    if (kept === lifter) kept = null
  }

  /**
   * Bound from the element's mount, never added once something lifts: a listener added during a
   * touch may not be able to cancel it, and Chrome sends `pointercancel` at the first move it
   * lets the page scroll. Cancelled, the move also leaves the app shell's pull-to-refresh alone.
   */
  function onTouchMove(event: TouchEvent): void {
    if (press?.lifted && event.cancelable) event.preventDefault()
  }

  function onClickCapture(event: MouseEvent): void {
    if (!swallowClick) return
    swallowClick = false
    event.preventDefault()
    event.stopPropagation()
  }

  // On `window`, from the first mount to the last unmount and never during a touch, so that the
  // listener is in place and not passive when the touch ends.
  if (touchEndBound++ === 0) window.addEventListener('touchend', onTouchEnd, { passive: false })

  onScopeDispose(() => {
    if (holding()) end()
    letGo()
    if (--touchEndBound === 0) window.removeEventListener('touchend', onTouchEnd)
  })

  return { arm, holding, keep, letGo, onTouchMove, onClickCapture }
}
