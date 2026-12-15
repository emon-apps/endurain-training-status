import { describe, expect, it } from 'vitest'

import type { StreamMetric } from '@/features/activities/types'

import {
  smoothStream,
  smoothingWindow,
  stopSideBounds,
} from '@/features/activities/utils/streamSmoothing'

// Every series below is fabricated; none comes from a recorded activity.
const T0 = 1_700_000_000

/** Sample times, `step` seconds apart. */
function timesEvery(step: number, count: number, from = T0): number[] {
  return Array.from({ length: count }, (_, i) => from + i * step)
}

/** Spread of the values between two indices (both included). */
function spread(values: readonly number[], from: number, to: number): number {
  const part = values.slice(from, to + 1)
  return Math.max(...part) - Math.min(...part)
}

/** Sign changes of the slope: how often a curve turns. */
function turns(values: readonly number[]): number {
  let count = 0
  let previous = 0
  for (let i = 1; i < values.length; i += 1) {
    const slope = Math.sign((values[i] ?? 0) - (values[i - 1] ?? 0))
    if (slope !== 0 && previous !== 0 && slope !== previous) {
      count += 1
    }
    if (slope !== 0) {
      previous = slope
    }
  }
  return count
}

/** A triangle wave between 0 and 1, `period` samples long. */
function tooth(i: number, period: number): number {
  const phase = (i % period) / period
  return phase < 0.5 ? phase * 2 : 2 - phase * 2
}

describe('smoothStream', () => {
  it('returns as many values as it was given, a bump staying on its own sample', () => {
    const times = timesEvery(1, 3601)
    const data = times.map((_, i) => (Math.abs(i - 1800) <= 30 ? 170 : 140) + (i % 3))

    const smoothed = smoothStream('hr', times, data, null)

    expect(smoothed).toHaveLength(data.length)
    expect(smoothed.indexOf(Math.max(...smoothed))).toBeGreaterThanOrEqual(1790)
    expect(smoothed.indexOf(Math.max(...smoothed))).toBeLessThanOrEqual(1810)
    expect(smoothed[1800]).toBeCloseTo(171, 0)
  })

  it.each<[StreamMetric, number]>([
    ['hr', 140.5],
    ['cadence', 87.3],
    ['power', 251.7],
    ['velocity', 3.3],
    ['pace', 312.4],
  ])('keeps a constant %s constant', (metric, value) => {
    const times = timesEvery(1, 3601)
    const data = times.map(() => value)

    const smoothed = smoothStream(metric, times, data, null)

    for (const point of smoothed) {
      expect(point).toBeCloseTo(value, 9)
    }
  })

  it('averages a pace through its speed', () => {
    // A speed rising evenly: its mean over a centred window is the speed in the middle,
    // so a pace averaged through speed comes back unchanged, and a pace averaged as is would not.
    const times = timesEvery(1, 3601)
    const pace = times.map((_, i) => 1000 / (1 + i / 100))

    const smoothed = smoothStream('pace', times, pace, null)

    for (let i = 60; i < 3540; i += 1) {
      expect(smoothed[i]).toBeCloseTo(pace[i] ?? Number.NaN, 6)
    }
  })

  it.each<[StreamMetric, number, number]>([
    ['pace', 300, 600],
    ['velocity', 3.3, 9.9],
  ])('takes a 3 s jump of the %s away', (metric, steady, jump) => {
    const times = timesEvery(1, 3601)
    const data = times.map((_, i) => (i >= 1000 && i < 1003 ? jump : steady))

    const smoothed = smoothStream(metric, times, data, null)

    for (const point of smoothed) {
      expect(point).toBeCloseTo(steady, 9)
    }
  })

  it('smooths samples 7 s apart without breaking the line', () => {
    const times = timesEvery(7, 600)
    const data = times.map((_, i) => (i % 2 === 0 ? 130 : 150))

    const smoothed = smoothStream('hr', times, data, null)

    expect(smoothed.every(Number.isFinite)).toBe(true)
    expect(spread(smoothed, 10, 589)).toBeLessThan(5)
  })

  it('crosses a 13 min pause with neither a break nor a jump', () => {
    const before = timesEvery(1, 1800)
    const after = timesEvery(1, 1800, T0 + 1799 + 780)
    const times = [...before, ...after]
    const data = times.map((_, i) => (i < 1800 ? 120 : 160))

    const smoothed = smoothStream('hr', times, data, null)

    expect(smoothed.every(Number.isFinite)).toBe(true)
    expect(Math.min(...smoothed)).toBeGreaterThanOrEqual(120 - 1e-9)
    expect(Math.max(...smoothed)).toBeLessThanOrEqual(160 + 1e-9)
    // The pause counts as a short step: the last samples before it still weigh on the first after.
    expect(smoothed[1800]).toBeLessThan(158)
    expect(smoothed[1799]).toBeGreaterThan(122)
  })

  it.each<[StreamMetric, number, number]>([
    ['hr', 175, 130],
    ['velocity', 5, 2],
    ['pace', 200, 500],
  ])('keeps 90 s %s repeats at least 0.9 of their gap to recoveries', (metric, effort, rest) => {
    const times = timesEvery(1, 7200)
    const inRepeat = (i: number): boolean => Math.floor(i / 90) % 2 === 0
    const data = times.map((_, i) => (inRepeat(i) ? effort : rest))

    const smoothed = smoothStream(metric, times, data, null)

    for (let start = 180; start + 180 <= 7020; start += 180) {
      const repeat = smoothed.slice(start, start + 90)
      const recovery = smoothed.slice(start + 90, start + 180)
      const kept =
        effort > rest
          ? Math.max(...repeat) - Math.min(...recovery)
          : Math.max(...recovery) - Math.min(...repeat)
      expect(kept / Math.abs(effort - rest)).toBeGreaterThanOrEqual(0.9)
    }
  })

  it('brings the detail back on a zoom', () => {
    const times = timesEvery(1, 3601)
    const data = times.map((_, i) => 140 + 8 * tooth(i, 20))
    const zoom = { start: T0 + 1500, end: T0 + 2100 }

    const whole = smoothStream('hr', times, data, null).slice(1500, 2101)
    const zoomed = smoothStream('hr', times, data, zoom).slice(1500, 2101)

    expect(spread(whole, 0, 600)).toBeLessThan(1)
    expect(spread(zoomed, 0, 600)).toBeGreaterThan(4)
    expect(turns(zoomed)).toBeGreaterThanOrEqual(55)
  })

  it('fills a missing sample from its neighbours and leaves a long hole open', () => {
    const times = timesEvery(1, 3601)
    const data = times.map((_, i) => (i === 500 || (i >= 2000 && i < 2200) ? Number.NaN : 150))

    const smoothed = smoothStream('hr', times, data, null)

    expect(smoothed[500]).toBeCloseTo(150, 9)
    expect(smoothed[2100]).toBeNaN()
    expect(smoothed[1990]).toBeCloseTo(150, 9)
  })

  it('treats a zero, negative or infinite pace as missing, without spoiling the rest', () => {
    const times = timesEvery(1, 3601)
    const broken: Record<number, number> = { 400: 0, 900: -5, 1500: Infinity, 2500: Number.NaN }
    const data = times.map((_, i) => broken[i] ?? 300)

    const smoothed = smoothStream('pace', times, data, null)

    expect(smoothed.every(Number.isFinite)).toBe(true)
    for (const point of smoothed) {
      expect(point).toBeCloseTo(300, 9)
    }
  })

  it.each<StreamMetric>(['elevation', 'temperature'])('leaves the %s as recorded', (metric) => {
    const times = timesEvery(1, 3601)
    const data = times.map((_, i) => 200 + (i % 7))

    expect(smoothStream(metric, times, data, null)).toEqual(data)
  })

  it('leaves the data as recorded when the times are unknown', () => {
    const times = timesEvery(1, 3601)
    const data = times.map((_, i) => 140 + (i % 7))
    const untimed = times.map((time, i) => (i === 1000 ? Number.NaN : time))

    expect(smoothStream('hr', untimed, data, null)).toEqual(data)
    expect(smoothStream('hr', [], data, null)).toEqual(data)
    expect(smoothStream('hr', [T0], [150], null)).toEqual([150])
  })

  it.each<StreamMetric>(['hr', 'pace'])(
    'leaves %s as recorded when every sample carries the same time',
    (metric) => {
      const data = Array.from({ length: 3601 }, (_, i) => 280 + (i % 7))
      const frozen = data.map(() => T0)

      expect(smoothStream(metric, frozen, data, null)).toBe(data)
    },
  )
})

describe('smoothingWindow', () => {
  it('narrows with the zoom and stops at 10 s', () => {
    const times = timesEvery(1, 3601)

    expect(smoothingWindow(times, null)).toBeCloseTo(45, 9)
    expect(smoothingWindow(times, { start: T0 + 1000, end: T0 + 2200 })).toBeCloseTo(15, 9)
    expect(smoothingWindow(times, { start: T0 + 1000, end: T0 + 1400 })).toBe(10)
    expect(smoothingWindow(times, { start: T0 - 500, end: T0 - 100 })).toBe(10)
  })

  it('counts a pause as 10 s at most', () => {
    const times = [...timesEvery(1, 1801), ...timesEvery(1, 1800, T0 + 1800 + 3600)]

    expect(smoothingWindow(times, null)).toBeCloseTo(0.0125 * 3609, 9)
  })
})

/** An hour of running at 1 Hz, `run(i)` each second, stopped 60 s at `value` from the half hour. */
function withStop(run: (i: number) => number, value: number): { times: number[]; data: number[] } {
  const times = timesEvery(1, 3601)
  const data = times.map((_, i) => (i >= 1800 && i < 1860 ? value : run(i)))
  return { times, data }
}

/** Fabricated running paces between 270 and 330 s/km. */
const runningPace = (i: number): number => 270 + 60 * tooth(i, 240)

describe('stopSideBounds', () => {
  it('bounds a pace between the 2nd and 98th percentiles plus a quarter of their gap', () => {
    // Sorted: 0..100 then 1000. Interpolated percentiles: p2 = 2.02, p98 = 98.98.
    const values = [...Array.from({ length: 101 }, (_, i) => i), 1000]

    expect(stopSideBounds('pace', values, null)?.max).toBeCloseTo(98.98 + 96.96 / 4, 9)
    expect(stopSideBounds('pace', values, null)?.min).toBeUndefined()
  })

  it('bounds a cadence on its low side by the same rule', () => {
    // Sorted: -1000 then 0..100. Interpolated percentiles: p2 = 1.02, p98 = 97.98.
    const values = [-1000, ...Array.from({ length: 101 }, (_, i) => i)]

    expect(stopSideBounds('cadence', values, null)?.min).toBeCloseTo(1.02 - 96.96 / 4, 9)
    expect(stopSideBounds('cadence', values, null)?.max).toBeUndefined()
  })

  it('never bounds beyond the true extreme', () => {
    const values = Array.from({ length: 101 }, (_, i) => i)

    expect(stopSideBounds('pace', values, null)).toEqual({ max: 100 })
    expect(stopSideBounds('cadence', values, null)).toEqual({ min: 0 })
  })

  it('reads only the values on screen, skipping the missing ones', () => {
    const values = [500, Number.NaN, 300, 300, 300, Number.NaN, 900]

    expect(stopSideBounds('pace', values, { from: 1, to: 5 })).toEqual({ max: 300 })
  })

  it('keeps a 60 s stop from setting the scale of a pace, and the fastest pace inside it', () => {
    const { times, data } = withStop(runningPace, 1100)
    const drawn = smoothStream('pace', times, data, null)

    const bounds = stopSideBounds('pace', drawn, null)

    expect(Math.max(...drawn)).toBeGreaterThan(1000)
    expect(bounds?.max).toBeLessThan(500)
    expect(bounds?.min).toBeUndefined()
    const running = drawn.filter((_, i) => i < 1700 || i > 1960)
    expect(Math.max(...running)).toBeLessThanOrEqual(bounds?.max ?? Number.NaN)
  })

  it('keeps a 60 s stop from setting the scale of a cadence', () => {
    const { times, data } = withStop((i) => 165 + 10 * tooth(i, 240), 0)
    const drawn = smoothStream('cadence', times, data, null)

    const bounds = stopSideBounds('cadence', drawn, null)

    expect(Math.min(...drawn)).toBeLessThan(10)
    expect(bounds?.min).toBeGreaterThan(100)
    expect(bounds?.max).toBeUndefined()
    const running = drawn.filter((_, i) => i < 1700 || i > 1960)
    expect(Math.min(...running)).toBeGreaterThanOrEqual(bounds?.min ?? Number.NaN)
  })

  it('shows the whole stop once zoomed onto it', () => {
    const { times, data } = withStop(runningPace, 1100)
    const zoom = { start: T0 + 1750, end: T0 + 1910 }
    const drawn = smoothStream('pace', times, data, zoom)

    expect(stopSideBounds('pace', drawn, { from: 1750, to: 1910 })?.max).toBeCloseTo(1100, 6)
  })

  it.each<StreamMetric>(['hr', 'power', 'velocity', 'elevation'])('frees %s', (metric) => {
    const { data } = withStop((i) => 140 + 20 * tooth(i, 240), 0)

    expect(stopSideBounds(metric, data, null)).toBeUndefined()
  })

  it('leaves the scale free when nothing on screen has a value', () => {
    expect(stopSideBounds('pace', [Number.NaN, 300], { from: 0, to: 0 })).toBeUndefined()
  })
})
