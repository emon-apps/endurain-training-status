import { describe, expect, it } from 'vitest'

import {
  HOLD_MS,
  SLOP_PX,
  dayAimed,
  dropDay,
  edgeScroll,
  placeDay,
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

describe('the day a lifted row aims at', () => {
  // three days 40 px high, 8 px apart, in a list from 16 to 374 px across
  const layout = {
    left: 16,
    right: 374,
    days: [
      { day: '2026-12-04', top: 100, bottom: 140 },
      { day: '2026-12-05', top: 148, bottom: 188 },
      { day: '2026-12-06', top: 196, bottom: 236 },
    ],
  }

  it('is the day whose item the point is in, across its whole resting height', () => {
    expect(dayAimed(layout, 200, 100)).toBe('2026-12-04')
    expect(dayAimed(layout, 200, 168)).toBe('2026-12-05')
    expect(dayAimed(layout, 16, 236)).toBe('2026-12-06')
    expect(dayAimed(layout, 374, 148)).toBe('2026-12-05')
  })

  it('is the nearer day in the gap between two items, the gap shared at its middle', () => {
    expect(dayAimed(layout, 200, 141)).toBe('2026-12-04')
    expect(dayAimed(layout, 200, 143.9)).toBe('2026-12-04')
    expect(dayAimed(layout, 200, 144.1)).toBe('2026-12-05')
    expect(dayAimed(layout, 200, 147)).toBe('2026-12-05')
    expect(dayAimed(layout, 200, 194)).toBe('2026-12-06')
  })

  it('is no day above the first item, below the last or beside the list', () => {
    expect(dayAimed(layout, 200, 99)).toBeNull()
    expect(dayAimed(layout, 200, 237)).toBeNull()
    expect(dayAimed(layout, 15, 120)).toBeNull()
    expect(dayAimed(layout, 375, 144)).toBeNull()
  })

  it('is the one day of a list of one, and nothing around it', () => {
    const one = { left: 0, right: 360, days: [{ day: '2026-12-04', top: 50, bottom: 90 }] }
    expect(dayAimed(one, 180, 70)).toBe('2026-12-04')
    expect(dayAimed(one, 180, 49)).toBeNull()
    expect(dayAimed(one, 180, 91)).toBeNull()
  })
})

describe('the day that opens a place for a lifted row', () => {
  const targets = ['2026-12-04', '2026-12-05']

  it('is the day aimed at when it takes the row', () => {
    expect(placeDay(targets, '2026-12-06', '2026-12-05')).toBe('2026-12-05')
  })

  it("is none on the row's own day, on a day that refuses it or on no day", () => {
    expect(placeDay([...targets, '2026-12-06'], '2026-12-06', '2026-12-06')).toBeNull()
    expect(placeDay(targets, '2026-12-06', '2026-12-03')).toBeNull()
    expect(placeDay(targets, '2026-12-06', null)).toBeNull()
  })
})
