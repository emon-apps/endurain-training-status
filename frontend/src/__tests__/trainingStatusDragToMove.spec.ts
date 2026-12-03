import { describe, expect, it } from 'vitest'

import {
  HOLD_MS,
  SLOP_PX,
  dropDay,
  edgeScroll,
  pressOutcome,
} from '@/features/trainingStatus/composables/useDragToMove'

describe('a press on a session row', () => {
  it('lifts under a finger held still long enough, not before', () => {
    expect(pressOutcome('touch', HOLD_MS - 1, 0)).toBe('wait')
    expect(pressOutcome('touch', HOLD_MS, SLOP_PX)).toBe('lift')
    expect(pressOutcome('pen', HOLD_MS, 0)).toBe('lift')
  })

  it('leaves a finger that moves before the hold to the page', () => {
    expect(pressOutcome('touch', HOLD_MS - 1, SLOP_PX + 1)).toBe('release')
  })

  it('lifts under a mouse as soon as it moves, and leaves a still click alone', () => {
    expect(pressOutcome('mouse', 0, SLOP_PX + 1)).toBe('lift')
    expect(pressOutcome('mouse', HOLD_MS * 4, SLOP_PX)).toBe('wait')
  })
})

describe('a lifted session row dropped', () => {
  const targets = ['2026-12-04', '2026-12-05']

  it('moves to a target day only', () => {
    expect(dropDay(targets, '2026-12-05')).toBe('2026-12-05')
    expect(dropDay(targets, '2026-12-06')).toBeNull()
    expect(dropDay(targets, null)).toBeNull()
  })
})

describe('the page under a dragged row', () => {
  it('scrolls up near the top, down near the bottom, and stays put between', () => {
    expect(edgeScroll(50, 800)).toBeLessThan(0)
    expect(edgeScroll(750, 800)).toBeGreaterThan(0)
    expect(edgeScroll(400, 800)).toBe(0)
  })
})
