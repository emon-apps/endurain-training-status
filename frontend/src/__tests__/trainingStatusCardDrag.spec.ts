import { describe, expect, it } from 'vitest'

import {
  type CardBounds,
  cardDropBefore,
  cardPressOutcome,
  reorders,
} from '@/features/trainingStatus/composables/useCardDrag'
import { HOLD_MS, SLOP_PX } from '@/features/trainingStatus/composables/useHoldToLift'

describe('a press on a card', () => {
  it('never lifts under a mouse, held or moved', () => {
    expect(cardPressOutcome('mouse', 0, 0)).toBe('release')
    expect(cardPressOutcome('mouse', HOLD_MS * 4, 0)).toBe('release')
    expect(cardPressOutcome('mouse', 0, SLOP_PX + 1)).toBe('release')
  })

  it('lifts under a finger or a stylus held still long enough, not before', () => {
    expect(cardPressOutcome('touch', 0, 0)).toBe('wait')
    expect(cardPressOutcome('touch', HOLD_MS - 1, SLOP_PX)).toBe('wait')
    expect(cardPressOutcome('touch', HOLD_MS, SLOP_PX)).toBe('lift')
    expect(cardPressOutcome('pen', HOLD_MS, 0)).toBe('lift')
  })

  it('leaves a finger that moves before the hold to the page', () => {
    expect(cardPressOutcome('touch', HOLD_MS - 1, SLOP_PX + 1)).toBe('release')
  })
})

// a 100 to 200, b 220 to 420, c 440 to 500; the lifted card, between a and b, is not among them
const others: CardBounds[] = [
  { key: 'a', top: 100, bottom: 200 },
  { key: 'b', top: 220, bottom: 420 },
  { key: 'c', top: 440, bottom: 500 },
]

describe('the place a lifted card drops at', () => {
  it('is before the first card whose middle is below the finger', () => {
    expect(cardDropBefore(0, others)).toBe('a')
    expect(cardDropBefore(149, others)).toBe('a')
    expect(cardDropBefore(150, others)).toBe('b')
    expect(cardDropBefore(319, others)).toBe('b')
    expect(cardDropBefore(320, others)).toBe('c')
  })

  it('is the end below the middle of the last card', () => {
    expect(cardDropBefore(470, others)).toBeNull()
    expect(cardDropBefore(5000, others)).toBeNull()
  })

  it('reads the finger, not the lifted card, which may be taller than the screen', () => {
    // a 2000 px card between a and b, taken from above: only the finger counts
    const around = [
      { key: 'a', top: 0, bottom: 100 },
      { key: 'b', top: 2120, bottom: 2220 },
    ]
    expect(cardDropBefore(10, around)).toBe('a')
    expect(cardDropBefore(1000, around)).toBe('b')
    expect(cardDropBefore(2200, around)).toBeNull()
  })

  it('ignores a hidden card', () => {
    const hidden = [
      { key: 'a', top: 100, bottom: 200 },
      { key: 'h', top: 300, bottom: 300 },
      { key: 'c', top: 440, bottom: 500 },
    ]
    expect(cardDropBefore(250, hidden)).toBe('c')
  })

  it('is no place at all in an empty stack', () => {
    expect(cardDropBefore(0, [])).toBeNull()
  })
})

describe('a dropped card', () => {
  const stack: CardBounds[] = [
    { key: 'a', top: 0, bottom: 100 },
    { key: 'l', top: 120, bottom: 220 },
    { key: 'h', top: 0, bottom: 0 },
    { key: 'b', top: 240, bottom: 340 },
  ]

  it('changes the order when it lands elsewhere among the shown cards', () => {
    expect(reorders(stack, 'l', 'a')).toBe(true)
    expect(reorders(stack, 'l', null)).toBe(true)
  })

  it('changes nothing back at its own place, a hidden card between or not', () => {
    expect(reorders(stack, 'l', 'b')).toBe(false)
    expect(reorders(stack, 'b', null)).toBe(false)
    expect(reorders(stack, 'a', 'l')).toBe(false)
  })
})
