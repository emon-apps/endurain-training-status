import { onScopeDispose, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import type { SessionRole, Suggestion } from '@/features/trainingStatus/types'

import {
  EDGE_SHARE,
  HOLD_MS,
  LIFTED_LOOK,
  SLOP_PX,
  edgeScroll,
  pressOutcome,
  useHoldToLift,
} from '@/features/trainingStatus/composables/useHoldToLift'
import {
  useMovePending,
  useMoveSessionMutation,
} from '@/features/trainingStatus/composables/useTrainingStatus'
import { moveTargets } from '@/features/trainingStatus/utils/suggestion'
import { useToasts } from '@/composables/useToasts'

export { EDGE_SHARE, HOLD_MS, SLOP_PX, edgeScroll, pressOutcome }
export type { PressOutcome } from '@/features/trainingStatus/composables/useHoldToLift'

const POSED_LOOK = 'data-posed:relative data-posed:z-10 data-posed:rounded-card data-posed:bg-card'

/** On every row that is a link: a long press neither selects its text nor opens its callout. */
export const PRESSABLE_ROW = 'select-none [-webkit-touch-callout:none]'

export const DRAGGABLE_ROW = `${PRESSABLE_ROW} ${LIFTED_LOOK} ${POSED_LOOK}`

export function dropDay(targets: readonly string[], over: string | null): string | null {
  return over !== null && targets.includes(over) ? over : null
}

export interface DaySpan {
  day: string
  top: number
  bottom: number
}

export interface DayLayout {
  left: number
  right: number
  days: DaySpan[]
}

// Between two items the nearer one is aimed at, the gap shared at its middle.
export function dayAimed(layout: DayLayout, x: number, y: number): string | null {
  if (x < layout.left || x > layout.right) return null
  let above: DaySpan | null = null
  for (const span of layout.days) {
    if (y < span.top) {
      if (!above) return null
      return y < (above.bottom + span.top) / 2 ? above.day : span.day
    }
    if (y <= span.bottom) return span.day
    above = span
  }
  return null
}

// The place opens on the day a drop would take, never on the row's own.
export function placeDay(
  targets: readonly string[],
  from: string,
  over: string | null,
): string | null {
  return over === from ? null : dropDay(targets, over)
}

function measure(list: HTMLElement): DayLayout {
  const box = list.getBoundingClientRect()
  const days = [...list.querySelectorAll<HTMLElement>('[data-day]')].map((item) => {
    const b = item.getBoundingClientRect()
    const top = b.top + window.scrollY
    return { day: item.dataset.day ?? '', top, bottom: top + b.height }
  })
  return { left: box.left + window.scrollX, right: box.right + window.scrollX, days }
}

// Read on the list as measured at the lift: items that move during a drag must not move the target.
function dayAt(list: HTMLElement, layout: DayLayout, x: number, y: number): string | null {
  const hit = document.elementFromPoint(x, y)
  if (!hit || !list.contains(hit)) return null
  return dayAimed(layout, x + window.scrollX, y + window.scrollY)
}

function rowOf(target: EventTarget | null): HTMLElement | null {
  return target instanceof Element ? target.closest<HTMLElement>('[data-move-role]') : null
}

interface Row {
  el: HTMLElement
  list: HTMLElement
  role: SessionRole
  from: string
  suggestion: Suggestion
}

// The row stays a child of its own day: `translate` alone draws it `dy` pixels down, over the place.
interface Posed {
  el: HTMLElement
  list: HTMLElement
  role: SessionRole
  from: string
  day: string
  dy: number
  frame: number
}

export interface Lifted {
  from: string
  role: SessionRole
  height: number
  targets: string[]
  over: string | null
  place: string | null
}

// Rows carry `data-move-role` and `data-move-from`, the days `data-day`; the handlers bind on the list.
export function useDragToMove() {
  const { t } = useI18n()
  const toasts = useToasts()
  const move = useMoveSessionMutation()
  const pending = useMovePending()
  const failed = () => toasts.error(t('trainingStatus.week.moveError'))
  const lifted = ref<Lifted | null>(null)
  let row: Row | null = null
  let posed: Posed | null = null
  let layout: DayLayout = { left: 0, right: 0, days: [] }
  let lastPointer: string | null = null

  function pose(): void {
    const p = posed
    if (!p) return
    if (move.isPaused.value) return unpose()
    // A read of the plan meanwhile may give the element to another row, or take it off the page.
    const same = p.el.dataset.moveRole === p.role && p.el.dataset.moveFrom === p.from
    if (!p.el.isConnected || !same) return unpose()
    const place = p.list.querySelector(`[data-day="${p.day}"] > [data-test="place"]`)
    if (place) {
      p.dy += place.getBoundingClientRect().top - p.el.getBoundingClientRect().top
      p.el.style.translate = `0 ${p.dy}px`
    }
    p.frame = requestAnimationFrame(pose)
  }

  // Runs in the task of the answer's redraw: Query renders the re-read status before `onSuccess`.
  function unpose(): void {
    const p = posed
    if (!p) return
    posed = null
    cancelAnimationFrame(p.frame)
    delete p.el.dataset.posed
    p.el.style.translate = ''
    hold.letGo()
    lifted.value = null
  }

  const hold = useHoldToLift({
    outcome: pressOutcome,
    onLift() {
      if (!row) return
      const targets = moveTargets(row.suggestion, row.role, row.from)
      const height = row.el.getBoundingClientRect().height
      layout = measure(row.list)
      lifted.value = {
        from: row.from,
        role: row.role,
        height,
        targets,
        over: null,
        place: null,
      }
    },
    onFollow(x, y) {
      const l = lifted.value
      if (!l || !row) return
      l.over = dayAt(row.list, layout, x, y)
      l.place = placeDay(l.targets, l.from, l.over)
    },
    onDrop() {
      const day = dropDay(lifted.value?.targets ?? [], lifted.value?.over ?? null)
      if (!day || !row) return
      move.mutate(
        { role: row.role, day },
        {
          onSuccess: unpose,
          onError() {
            unpose()
            failed()
          },
        },
      )
      hold.keep()
      posed = { el: row.el, list: row.list, role: row.role, from: row.from, day, dy: 0, frame: 0 }
    },
    onEnd() {
      row = null
      if (!posed) {
        lifted.value = null
        return
      }
      posed.el.dataset.posed = ''
      pose()
    },
  })

  onScopeDispose(unpose)

  function onPointerDown(event: PointerEvent, suggestion: Suggestion): void {
    lastPointer = event.pointerType
    const el = rowOf(event.target)
    // the move menu's button keeps its own press
    const onButton = event.target instanceof Element && event.target.closest('button') !== null
    if (!hold.arm(event, onButton || pending.value ? null : el) || !el) return
    row = {
      el,
      list: event.currentTarget as HTMLElement,
      role: el.dataset.moveRole as SessionRole,
      from: el.dataset.moveFrom ?? '',
      suggestion,
    }
  }

  /**
   * Cancels the native menu and link drag on a draggable row whatever the pointer: a link dragged
   * natively ends the press with `pointercancel`. On any other link, cancels them unless the last
   * `pointerdown` came from a mouse, which keeps the browser's menu and link drag; a finger held
   * on it would show the WebView's link callout. The pointer is read on that `pointerdown`, never
   * on the `contextmenu`: Chromium builds that event from a synthetic mouse, and what it carries
   * after a long press in a WebView is unknown. No press heard means cancel.
   */
  function preventOnRow(event: Event): void {
    const onLink = event.target instanceof Element && event.target.closest('a') !== null
    if (rowOf(event.target) || (onLink && lastPointer !== 'mouse')) event.preventDefault()
  }

  return {
    lifted,
    onPointerDown,
    onTouchMove: hold.onTouchMove,
    preventOnRow,
    onClickCapture: hold.onClickCapture,
  }
}
