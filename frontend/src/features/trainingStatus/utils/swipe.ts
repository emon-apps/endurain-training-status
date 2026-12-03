/** Horizontal travel, in CSS pixels, below which a trace is a tap or a wobble. */
export const SWIPE_MIN_DISTANCE = 60

/** How many times the vertical drift the horizontal travel must reach. */
export const SWIPE_DOMINANCE = 2

/** Width, in CSS pixels, of the band along each side of the screen where a trace may not start. */
export const SWIPE_EDGE = 32

/**
 * What a pointer did between going down and coming up.
 * @property points Every position seen, the first where it went down, the last where it came up.
 * @property width Width of the screen.
 * @property pointers Pointers put down during the trace, its own included, wherever on the screen.
 */
export interface SwipeTrace {
  points: { x: number; y: number }[]
  width: number
  pointers: number
}

/**
 * Whether a trace swipes to another week, and to which one.
 * @param trace What the pointer did.
 * @returns `'next'` for a swipe to the left, `'previous'` for one to the right, null for anything else.
 */
export function swipeDirection(trace: SwipeTrace): 'next' | 'previous' | null {
  const start = trace.points[0]
  const end = trace.points[trace.points.length - 1]
  if (!start || !end || trace.pointers > 1) return null
  // The band along either side belongs to Android's back gesture.
  if (start.x < SWIPE_EDGE || start.x > trace.width - SWIPE_EDGE) return null
  const dx = end.x - start.x
  const drift = Math.max(...trace.points.map((p) => Math.abs(p.y - start.y)))
  if (Math.abs(dx) < SWIPE_MIN_DISTANCE || Math.abs(dx) < SWIPE_DOMINANCE * drift) return null
  return dx < 0 ? 'next' : 'previous'
}

const FIELDS = 'input, textarea, select, [contenteditable]:not([contenteditable="false"])'

/**
 * Whether a pointer went down in a field, where a drag moves the caret or selects text.
 * @param target Where the pointer went down.
 * @returns True inside an input, a text area, a list or an editable block.
 */
export function startsInField(target: EventTarget | null): boolean {
  return target instanceof Element && target.closest(FIELDS) !== null
}
