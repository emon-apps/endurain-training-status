import { describe, expect, it } from 'vitest'

import { fatigueTap } from '@/features/trainingStatus/utils/fatigue'

const DAY = '2026-11-29'

describe('a tap on a fatigue rating', () => {
  it("clears the day's rating only when the day's read has that rating, at the read's version", () => {
    const read = { date: DAY, rating: 4, version: 2 }

    // the status still shows 3, the read already knows another device gave 4
    expect(fatigueTap(3, DAY, read, 3)).toEqual({ rating: 3, version: 2 })
    expect(fatigueTap(4, DAY, read, 3)).toEqual({ rating: null, version: 2 })
  })

  it('falls back on the rating the status shows at version 0 while the read of the day is missing', () => {
    expect(fatigueTap(3, DAY, undefined, 3)).toEqual({ rating: null, version: 0 })
    expect(fatigueTap(2, DAY, undefined, null)).toEqual({ rating: 2, version: 0 })
  })

  it('does not take the read of another day, past midnight, for the day tapped', () => {
    const yesterday = { date: '2026-11-28', rating: 2, version: 5 }

    expect(fatigueTap(2, DAY, yesterday, null)).toEqual({ rating: 2, version: 0 })
  })
})
