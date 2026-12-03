import { onScopeDispose, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import type { SessionRole, Suggestion } from '@/features/trainingStatus/types'

import {
  useMovePending,
  useMoveSessionMutation,
} from '@/features/trainingStatus/composables/useTrainingStatus'
import { moveTargets } from '@/features/trainingStatus/utils/suggestion'
import { useToasts } from '@/composables/useToasts'

export const HOLD_MS = 500
export const SLOP_PX = 8
/** Share of the window height, at its top and at its bottom, where a drag scrolls the page. */
export const EDGE_SHARE = 0.15
const EDGE_STEP_PX = 12

/**
 * Classes of a row that can be dragged. Its `touch-action` stays the default: `none` would stop
 * the list from scrolling under a finger, so a lifted row stops the scroll by cancelling its
 * `touchmove` instead.
 */
export const DRAGGABLE_ROW =
  'select-none [-webkit-touch-callout:none] data-lifted:relative data-lifted:z-10 data-lifted:scale-102 data-lifted:rounded-card data-lifted:bg-card data-lifted:shadow-lg'

export type PressOutcome = 'wait' | 'lift' | 'release'

/**
 * What a press on a row has become. A mouse lifts the row once it moves; a finger or a stylus
 * must first be held still, and moving earlier leaves the touch to the page, which scrolls.
 */
export function pressOutcome(pointer: string, heldMs: number, distance: number): PressOutcome {
  if (pointer === 'mouse') return distance > SLOP_PX ? 'lift' : 'wait'
  if (distance > SLOP_PX) return 'release'
  return heldMs >= HOLD_MS ? 'lift' : 'wait'
}

/** The day a row dropped over moves to: one of its targets, else none. */
export function dropDay(targets: readonly string[], over: string | null): string | null {
  return over !== null && targets.includes(over) ? over : null
}

/** Pixels the page scrolls in one frame for a pointer at `y` in a window `height` high. */
export function edgeScroll(y: number, height: number): number {
  if (y < height * EDGE_SHARE) return -EDGE_STEP_PX
  if (y > height * (1 - EDGE_SHARE)) return EDGE_STEP_PX
  return 0
}

/**
 * The day whose list item is under a point; only the items carry `data-day`. A point where
 * something else is drawn over the list, like a sticky bar, is on no day.
 */
function dayAt(list: HTMLElement, x: number, y: number): string | null {
  const hit = document.elementFromPoint(x, y)
  if (!hit || !list.contains(hit)) return null
  for (const item of list.querySelectorAll<HTMLElement>('[data-day]')) {
    const box = item.getBoundingClientRect()
    if (x >= box.left && x <= box.right && y >= box.top && y <= box.bottom) {
      return item.dataset.day ?? null
    }
  }
  return null
}

function rowOf(target: EventTarget | null): HTMLElement | null {
  return target instanceof Element ? target.closest<HTMLElement>('[data-move-role]') : null
}

interface Press {
  pointerId: number
  pointer: string
  list: HTMLElement
  row: HTMLElement
  role: SessionRole
  from: string
  suggestion: Suggestion
  startX: number
  startY: number
  scrollY: number
  scrollEnd: number
  since: number
  x: number
  y: number
  timer: number
  frame: number
  lifted: boolean
  /** Once beyond `SLOP_PX` from the press: a row held still never scrolls the page. */
  moved: boolean
}

export interface Lifted {
  from: string
  targets: string[]
  over: string | null
}

/**
 * Drag a session to another day of the week list: held, a row lifts, follows the pointer and,
 * dropped on a day the move menu offers, is moved there exactly as the menu would. Rows carry
 * `data-move-role` and `data-move-from`, the days `data-day`; the handlers are bound on the list.
 */
export function useDragToMove() {
  const { t } = useI18n()
  const toasts = useToasts()
  const move = useMoveSessionMutation()
  const pending = useMovePending()
  const failed = () => toasts.error(t('trainingStatus.week.moveError'))
  const lifted = ref<Lifted | null>(null)
  let press: Press | null = null
  let swallowClick = false

  function onPointerDown(event: PointerEvent, suggestion: Suggestion): void {
    swallowClick = false
    const row = rowOf(event.target)
    // the move menu's button keeps its own press
    const onButton = event.target instanceof Element && event.target.closest('button') !== null
    if (!row || onButton || press || pending.value || !event.isPrimary || event.button !== 0) return
    press = {
      pointerId: event.pointerId,
      pointer: event.pointerType,
      list: event.currentTarget as HTMLElement,
      row,
      role: row.dataset.moveRole as SessionRole,
      from: row.dataset.moveFrom ?? '',
      suggestion,
      startX: event.clientX,
      startY: event.clientY,
      scrollY: window.scrollY,
      scrollEnd: 0,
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
  }

  function decide(heldMs: number): void {
    if (!press || press.lifted) return
    const distance = Math.hypot(press.x - press.startX, press.y - press.startY)
    const outcome = pressOutcome(press.pointer, heldMs, distance)
    if (outcome === 'lift') lift(press)
    else if (outcome === 'release') end()
  }

  function lift(p: Press): void {
    p.lifted = true
    window.clearTimeout(p.timer)
    p.row.setPointerCapture(p.pointerId)
    p.scrollEnd = document.documentElement.scrollHeight - window.innerHeight
    p.row.dataset.lifted = ''
    lifted.value = { from: p.from, targets: moveTargets(p.suggestion, p.role, p.from), over: null }
    follow(p)
    p.frame = requestAnimationFrame(edgeFrame)
  }

  function follow(p: Press): void {
    const dy = p.y + window.scrollY - (p.startY + p.scrollY)
    // `translate`, not `transform`: the lifted row's `scale` applies to `transform` and would carry the row
    // 2 % off the finger.
    p.row.style.translate = `0 ${dy}px`
    if (lifted.value) lifted.value.over = dayAt(p.list, p.x, p.y)
  }

  function edgeFrame(): void {
    const p = press
    if (!p?.lifted) return
    // The translated row's box grows the page, so the end taken before it moved bounds the scroll.
    const step = Math.min(
      p.moved ? edgeScroll(p.y, window.innerHeight) : 0,
      Math.max(p.scrollEnd - window.scrollY, 0),
    )
    if (step !== 0) {
      window.scrollBy(0, step)
      follow(p)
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
    if (p.lifted) {
      p.x = event.clientX
      p.y = event.clientY
      follow(p)
      const day = dropDay(lifted.value?.targets ?? [], lifted.value?.over ?? null)
      if (day) move.mutate({ role: p.role, day }, { onError: failed })
      // A mouse's click follows its pointerup in the same task and would open the row's link.
      swallowClick = true
      window.setTimeout(() => {
        swallowClick = false
      })
    }
    end()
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
    if (p.row.hasPointerCapture(p.pointerId)) p.row.releasePointerCapture(p.pointerId)
    delete p.row.dataset.lifted
    p.row.style.translate = ''
    lifted.value = null
  }

  /**
   * Bound on the list from its mount, never added once a row lifts: a listener added during a
   * touch may not be able to cancel it, and Chrome sends `pointercancel` at the first move it lets
   * the page scroll.
   */
  function onTouchMove(event: TouchEvent): void {
    if (lifted.value && event.cancelable) event.preventDefault()
  }

  /**
   * On a draggable row only: a long press would open the link menu or select text, and a link
   * dragged natively ends the press with `pointercancel`.
   */
  function preventOnRow(event: Event): void {
    if (rowOf(event.target)) event.preventDefault()
  }

  function onClickCapture(event: MouseEvent): void {
    if (!swallowClick) return
    swallowClick = false
    event.preventDefault()
    event.stopPropagation()
  }

  onScopeDispose(end)

  return { lifted, onPointerDown, onTouchMove, preventOnRow, onClickCapture }
}
