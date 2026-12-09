import { ref } from 'vue'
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

/** Classes of a row that can be dragged. */
export const DRAGGABLE_ROW = `select-none [-webkit-touch-callout:none] ${LIFTED_LOOK}`

/** The day a row dropped over moves to: one of its targets, else none. */
export function dropDay(targets: readonly string[], over: string | null): string | null {
  return over !== null && targets.includes(over) ? over : null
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

interface Row {
  list: HTMLElement
  role: SessionRole
  from: string
  suggestion: Suggestion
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
  let row: Row | null = null

  const hold = useHoldToLift({
    outcome: pressOutcome,
    onLift() {
      if (!row) return
      const targets = moveTargets(row.suggestion, row.role, row.from)
      lifted.value = { from: row.from, targets, over: null }
    },
    onFollow(x, y) {
      if (lifted.value && row) lifted.value.over = dayAt(row.list, x, y)
    },
    onDrop() {
      const day = dropDay(lifted.value?.targets ?? [], lifted.value?.over ?? null)
      if (day && row) move.mutate({ role: row.role, day }, { onError: failed })
    },
    onEnd() {
      row = null
      lifted.value = null
    },
  })

  function onPointerDown(event: PointerEvent, suggestion: Suggestion): void {
    const el = rowOf(event.target)
    // the move menu's button keeps its own press
    const onButton = event.target instanceof Element && event.target.closest('button') !== null
    if (!hold.arm(event, onButton || pending.value ? null : el) || !el) return
    row = {
      list: event.currentTarget as HTMLElement,
      role: el.dataset.moveRole as SessionRole,
      from: el.dataset.moveFrom ?? '',
      suggestion,
    }
  }

  /**
   * On a draggable row only: a long press would open the link menu or select text, and a link
   * dragged natively ends the press with `pointercancel`.
   */
  function preventOnRow(event: Event): void {
    if (rowOf(event.target)) event.preventDefault()
  }

  return {
    lifted,
    onPointerDown,
    onTouchMove: hold.onTouchMove,
    preventOnRow,
    onClickCapture: hold.onClickCapture,
  }
}
