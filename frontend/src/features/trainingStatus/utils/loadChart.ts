import type { ChartSeries } from '@/features/trainingStatus/components/TimeChart.vue'
import type { LoadDay } from '@/features/trainingStatus/types'

import { toTime } from '@/features/trainingStatus/utils/format'

export interface LoadChart {
  weekly: boolean
  times: number[]
  series: ChartSeries[]
}

// Beyond about three months a day is too thin to read on a phone: the chart switches to weeks.
const DAILY_MAX_DAYS = 92
const WEEK = 7

/**
 * Seven-day blocks counted back from yesterday, so that the last one is the « last 7 days » tile, which reads
 * finished days only. Today and the oldest days that make no whole block are left out.
 */
function weeks(days: LoadDay[]): LoadDay[][] {
  const finished = days.slice(0, -1)
  const start = finished.length % WEEK
  return Array.from({ length: Math.floor(finished.length / WEEK) }, (_, i) =>
    finished.slice(start + i * WEEK, start + (i + 1) * WEEK),
  )
}

function weeklyChart(blocks: LoadDay[][], week: number, t: (key: string) => string): LoadChart {
  // A block stands at its last day, where the usual load, an average per day, is read and scaled to a week.
  const ends = blocks.map((block) => block[WEEK - 1]!)
  return {
    weekly: true,
    times: ends.map((d) => toTime(d.day)),
    series: [
      {
        key: 'weekly',
        label: t('trainingStatus.load.weekly'),
        color: 'var(--muted-foreground)',
        type: 'bars',
        // The last block is the tile's own figure: summing days rounded to 0.1 can miss it by one.
        values: blocks.map((block, i) =>
          i === blocks.length - 1 ? week : block.reduce((sum, d) => sum + d.load, 0),
        ),
      },
      {
        key: 'band',
        label: '',
        color: 'var(--primary)',
        type: 'band',
        values: [],
        low: ends.map((d) => d.long_low * WEEK),
        high: ends.map((d) => d.long_high * WEEK),
        silent: true,
      },
      {
        key: 'long',
        label: t('trainingStatus.load.long'),
        color: 'var(--primary)',
        type: 'line',
        values: ends.map((d) => d.long * WEEK),
      },
    ],
  }
}

/**
 * Load chart over the last `span` days, 0 for all of them: one bar a day up to three months, one a week beyond, unless
 * the history is too short to hold two whole weeks.
 */
export function loadChart(
  load: { days: LoadDay[]; week: number },
  span: number,
  t: (key: string) => string,
): LoadChart {
  const days = span ? load.days.slice(-span) : load.days
  const blocks = !span || span > DAILY_MAX_DAYS ? weeks(days) : []
  // A single block is one bar on the axis, with no line and no band to draw.
  if (blocks.length > 1) return weeklyChart(blocks, load.week, t)
  return {
    weekly: false,
    times: days.map((d) => toTime(d.day)),
    series: [
      {
        key: 'daily',
        label: t('trainingStatus.load.daily'),
        color: 'var(--muted-foreground)',
        type: 'bars',
        values: days.map((d) => d.load),
      },
      {
        key: 'band',
        label: '',
        color: 'var(--primary)',
        type: 'band',
        values: [],
        low: days.map((d) => d.long_low),
        high: days.map((d) => d.long_high),
        silent: true,
      },
      {
        key: 'short',
        label: t('trainingStatus.load.short'),
        color: 'var(--foreground)',
        type: 'line',
        values: days.map((d) => d.short),
      },
      {
        key: 'long',
        label: t('trainingStatus.load.long'),
        color: 'var(--primary)',
        type: 'line',
        values: days.map((d) => d.long),
      },
    ],
  }
}
