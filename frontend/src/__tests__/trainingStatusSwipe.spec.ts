import { describe, expect, it } from 'vitest'

import { type SwipeTrace, swipeDirection, swipeOffset } from '@/features/trainingStatus/utils/swipe'

function p(x: number, y: number) {
  return { x, y }
}

/** A phone of 400 CSS pixels; every trace starts mid-screen unless it says otherwise. */
function trace(points: SwipeTrace['points'], rest: Partial<SwipeTrace> = {}): SwipeTrace {
  return {
    points,
    width: 400,
    pointers: 1,
    ...rest,
  }
}

describe('what a swipe on the week is', () => {
  it('turns to the next week to the left and to the previous one to the right', () => {
    expect(swipeDirection(trace([p(200, 300), p(120, 300)]))).toBe('next')
    expect(swipeDirection(trace([p(200, 300), p(280, 300)]))).toBe('previous')
  })

  it('needs a long enough travel', () => {
    expect(swipeDirection(trace([p(200, 300), p(141, 300)]))).toBeNull()
    expect(swipeDirection(trace([p(200, 300), p(259, 300)]))).toBeNull()
    expect(swipeDirection(trace([p(200, 300), p(140, 300)]))).toBe('next')
  })

  it('ignores a diagonal, even one that comes back to its height', () => {
    expect(swipeDirection(trace([p(200, 300), p(100, 360)]))).toBeNull()
    expect(swipeDirection(trace([p(200, 300), p(150, 360), p(100, 300)]))).toBeNull()
    expect(swipeDirection(trace([p(200, 300), p(100, 340)]))).toBe('next')
  })

  it('leaves a trace from the left edge to the system back gesture', () => {
    expect(swipeDirection(trace([p(10, 300), p(200, 300)]))).toBeNull()
    expect(swipeDirection(trace([p(31, 300), p(200, 300)]))).toBeNull()
    expect(swipeDirection(trace([p(33, 300), p(200, 300)]))).toBe('previous')
  })

  it('leaves a trace from the right edge to the system back gesture', () => {
    expect(swipeDirection(trace([p(390, 300), p(200, 300)]))).toBeNull()
    expect(swipeDirection(trace([p(369, 300), p(200, 300)]))).toBeNull()
    expect(swipeDirection(trace([p(367, 300), p(200, 300)]))).toBe('next')
  })

  it('drops a trace a second finger joined', () => {
    expect(swipeDirection(trace([p(200, 300), p(100, 300)], { pointers: 2 }))).toBeNull()
  })

  it('reads nothing from a trace without points', () => {
    expect(swipeDirection(trace([]))).toBeNull()
  })
})

describe('how far the page follows the finger', () => {
  it('follows the horizontal travel once it passes a tap', () => {
    expect(swipeOffset(trace([p(200, 300), p(191, 300)]))).toBe(0)
    expect(swipeOffset(trace([p(200, 300), p(190, 300)]))).toBe(-10)
    expect(swipeOffset(trace([p(200, 300), p(150, 304)]))).toBe(-50)
    expect(swipeOffset(trace([p(200, 300), p(270, 300)]))).toBe(70)
  })

  it('stays put while the finger goes more down than across', () => {
    expect(swipeOffset(trace([p(200, 300), p(180, 330)]))).toBe(0)
    expect(swipeOffset(trace([p(200, 300), p(170, 340), p(160, 300)]))).toBe(0)
  })

  it('stays put for a trace the system back gesture or a second finger owns', () => {
    expect(swipeOffset(trace([p(31, 300), p(120, 300)]))).toBe(0)
    expect(swipeOffset(trace([p(369, 300), p(280, 300)]))).toBe(0)
    expect(swipeOffset(trace([p(200, 300), p(100, 300)], { pointers: 2 }))).toBe(0)
  })

  it('reads nothing from a trace without points', () => {
    expect(swipeOffset(trace([]))).toBe(0)
  })
})
