import type { ChartSeries } from '@/features/trainingStatus/components/TimeChart.vue'

export interface ChartReadingRow {
  key: string
  label: string
  color: string
  type: ChartSeries['type']
  value: string
}

export interface ChartReading {
  index: number
  date: string
  rows: ChartReadingRow[]
}

/**
 * The point written above a chart: the one under the finger, else the last one. A finger resting on the plot keeps its
 * index when the data reloads shorter: past the end, the last point stands.
 */
export function chartReading(
  times: number[],
  series: ChartSeries[],
  touched: number | null,
  format: (value: number) => string,
  locale: string,
): ChartReading | null {
  const index = touched !== null && touched < times.length ? touched : times.length - 1
  const time = times[index]
  if (time === undefined) return null
  return {
    index,
    date: new Date(time).toLocaleDateString(locale, {
      day: 'numeric',
      month: 'short',
      year: 'numeric',
    }),
    rows: series
      .filter((s) => !s.silent)
      .map((s) => {
        const value = s.values[index]
        return {
          key: s.key,
          label: s.label,
          color: s.color,
          type: s.type,
          value: value === null || value === undefined || Number.isNaN(value) ? '–' : format(value),
        }
      }),
  }
}
