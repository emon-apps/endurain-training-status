import { describe, expect, it } from 'vitest'

import type { LoadDay } from '@/features/trainingStatus/types'

import { last, toTime } from '@/features/trainingStatus/utils/format'
import { addDays } from '@/features/trainingStatus/utils/weeks'
import { loadChart } from '@/features/trainingStatus/utils/loadChart'

const TODAY = '2026-12-06'
const KEYS = (key: string) => key

// The seven finished days the « last 7 days » tile adds up, as the server sends them: rounded to 0.1.
const LAST_WEEK = [12.3, 0, 55.6, 70.0, 0, 33.3, 90.1]
// What the tile shows: the same days summed before rounding.
const TILE_WEEK = 12.34 + 0 + 55.55 + 70.04 + 0 + 33.33 + 90.06

/** `count` days ending today: 30 a day, except a heavy day just before the tile's week and a heavy today. */
function history(count: number): { days: LoadDay[]; week: number } {
  const days = Array.from({ length: count }, (_, i) => {
    const fromEnd = count - 1 - i
    const load =
      fromEnd === 0 ? 500 : fromEnd === 8 ? 400 : fromEnd <= 7 ? LAST_WEEK[7 - fromEnd]! : 30
    const yesterday = fromEnd === 1
    return {
      day: addDays(TODAY, -fromEnd),
      load,
      estimated: 0,
      short: 35,
      long: yesterday ? 41.5 : 40,
      long_low: yesterday ? 30 : 28,
      long_high: yesterday ? 53 : 52,
    }
  })
  return { days, week: TILE_WEEK }
}

function bars(chart: ReturnType<typeof loadChart>) {
  return chart.series.find((s) => s.type === 'bars')!
}

describe('load chart', () => {
  const load = history(200)

  it('draws one bar a day up to three months, with both lines and the band', () => {
    const chart = loadChart(load, 90, KEYS)

    expect(chart.weekly).toBe(false)
    expect(bars(chart).values).toHaveLength(90)
    expect(last(bars(chart).values)).toBe(500)
    expect(last(chart.times)).toBe(toTime(TODAY))
    expect(chart.series.map((s) => s.key)).toEqual(['daily', 'band', 'short', 'long'])
  })

  // Orange means a session in « My week »: the recent load takes the text colour instead.
  it('draws the recent load in the text colour, not the session orange', () => {
    const short = loadChart(load, 90, KEYS).series.find((s) => s.key === 'short')!

    expect(short.color).not.toBe('var(--color-effort)')
    expect(short.color).toBe('var(--foreground)')
  })

  it('draws one bar a week beyond three months, the last one being the last 7 days tile', () => {
    const chart = loadChart(load, 180, KEYS)

    expect(chart.weekly).toBe(true)
    expect(bars(chart).values).toHaveLength(25)
    expect(last(bars(chart).values)).toBe(TILE_WEEK)
    expect(bars(chart).values[23]).toBe(400 + 6 * 30)
    expect(bars(chart).label).toBe('trainingStatus.load.weekly')
    expect(last(chart.times)).toBe(toTime('2026-12-05'))
    expect(chart.times[0]).toBe(toTime('2026-06-20'))
  })

  it('draws the usual load per week with its band, and no recent load, beyond three months', () => {
    const chart = loadChart(load, 180, KEYS)

    expect(chart.series.map((s) => s.key)).toEqual(['weekly', 'band', 'long'])
    const long = chart.series.find((s) => s.key === 'long')!
    const band = chart.series.find((s) => s.key === 'band')!
    expect(last(long.values)).toBeCloseTo(41.5 * 7)
    expect(last(band.low!)).toBeCloseTo(30 * 7)
    expect(last(band.high!)).toBeCloseTo(53 * 7)
    expect(long.values).toHaveLength(25)
  })

  it('counts all time as beyond three months, even on a short history', () => {
    expect(bars(loadChart(load, 0, KEYS)).values).toHaveLength(28)
    expect(loadChart(load, 0, KEYS).times[0]).toBe(toTime('2026-05-30'))
    const short = bars(loadChart(history(20), 0, KEYS)).values
    expect(short).toHaveLength(2)
    expect(short[0]).toBe(30 * 6 + 400)
    expect(short[1]).toBe(TILE_WEEK)
  })

  it('draws the four months of the overview as 17 weeks', () => {
    const chart = loadChart(load, 120, KEYS)

    expect(bars(chart).values).toHaveLength(17)
    expect(chart.times[0]).toBe(toTime('2026-08-15'))
  })

  it('draws the days of a history too short for a whole week, whatever the range', () => {
    for (const span of [120, 0]) {
      const chart = loadChart(history(5), span, KEYS)
      expect(chart.weekly).toBe(false)
      expect(bars(chart).values).toEqual([...LAST_WEEK.slice(3), 500])
    }
  })

  it('draws the days of a history holding a single whole week, whatever the range', () => {
    for (const span of [120, 0]) {
      const chart = loadChart(history(10), span, KEYS)
      expect(chart.weekly).toBe(false)
      expect(bars(chart).values).toHaveLength(10)
    }
  })
})
