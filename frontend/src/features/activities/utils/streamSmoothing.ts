import type { ChartRenderOptions, ChartSpan } from '@/composables/useChartProvider'
import type { StreamMetric } from '@/features/activities/types'

import type { TimeSpan } from './streams'

/** Share of the recorded time on screen that the smoothing window spans. */
const WINDOW_SHARE = 0.0125
/** Narrowest smoothing window, in seconds. */
const WINDOW_FLOOR = 10
/** Width of the median that takes GPS jumps out of pace and speed, in seconds. */
const MEDIAN_SECONDS = 11
/** Longest step between two samples counted on the recorded clock, in seconds. */
const GAP_CAP = 10

/** The end of the y-axis a stop pulls away: the slow end of a pace, the low end of a cadence. */
const STOP_SIDE: Partial<Record<StreamMetric, 'min' | 'max'>> = { pace: 'max', cadence: 'min' }

/** Metrics smoothed for reading; elevation is smoothed when stored, so its chart and gain agree. */
const SMOOTHED: ReadonlySet<StreamMetric> = new Set(['pace', 'velocity', 'cadence', 'hr', 'power'])

/**
 * Seconds of recording up to each sample. A pause advances it by `GAP_CAP` at most, so it neither
 * weighs in the window nor cuts the curve; cutting at a fixed gap would break the curve of
 * watches that record every few seconds.
 *
 * @param times - Sample times, in epoch seconds.
 * @returns The recorded clock, aligned to `times`.
 */
function recordedClock(times: readonly number[]): Float64Array {
  const clock = new Float64Array(times.length)
  for (let i = 1; i < times.length; i += 1) {
    const step = (times[i] ?? 0) - (times[i - 1] ?? 0)
    clock[i] = (clock[i - 1] ?? 0) + Math.min(Math.max(step, 0), GAP_CAP)
  }
  return clock
}

/**
 * Applies `reduce` to the values within `half` seconds of each sample on the recorded clock.
 *
 * @param clock - The recorded clock.
 * @param values - The values, `NaN` when missing.
 * @param half - Half-width of the window, in seconds.
 * @param reduce - Reduces the indices `[from, to)` to one value, `NaN` when none is present.
 * @returns The reduced values, aligned to `values`.
 */
function rolling(
  clock: Float64Array,
  values: Float64Array,
  half: number,
  reduce: (from: number, to: number) => number,
): Float64Array {
  const out = new Float64Array(values.length)
  let from = 0
  let to = 0
  for (let i = 0; i < values.length; i += 1) {
    const centre = clock[i] ?? 0
    while (to < values.length && (clock[to] ?? 0) <= centre + half) {
      to += 1
    }
    while ((clock[from] ?? 0) < centre - half) {
      from += 1
    }
    out[i] = reduce(from, to)
  }
  return out
}

/**
 * Rolling median over the present values.
 *
 * @param clock - The recorded clock.
 * @param values - The values, `NaN` when missing.
 * @param half - Half-width of the window, in seconds.
 * @returns The medians, `NaN` where the window holds no value.
 */
function rollingMedian(clock: Float64Array, values: Float64Array, half: number): Float64Array {
  return rolling(clock, values, half, (from, to) => {
    const present = Array.from(values.subarray(from, to)).filter((value) => !Number.isNaN(value))
    if (present.length === 0) {
      return Number.NaN
    }
    present.sort((a, b) => a - b)
    const middle = present.length >> 1
    return present.length % 2 === 1
      ? (present[middle] ?? Number.NaN)
      : ((present[middle - 1] ?? Number.NaN) + (present[middle] ?? Number.NaN)) / 2
  })
}

/**
 * Centred rolling mean over the present values, through prefix sums so a long ride stays cheap.
 *
 * @param clock - The recorded clock.
 * @param values - The values, `NaN` when missing.
 * @param half - Half-width of the window, in seconds.
 * @returns The means, `NaN` where the window holds no value.
 */
function rollingMean(clock: Float64Array, values: Float64Array, half: number): Float64Array {
  const sums = new Float64Array(values.length + 1)
  const counts = new Uint32Array(values.length + 1)
  for (let i = 0; i < values.length; i += 1) {
    const value = values[i] ?? Number.NaN
    const present = !Number.isNaN(value)
    sums[i + 1] = (sums[i] ?? 0) + (present ? value : 0)
    counts[i + 1] = (counts[i] ?? 0) + (present ? 1 : 0)
  }
  return rolling(clock, values, half, (from, to) => {
    const count = (counts[to] ?? 0) - (counts[from] ?? 0)
    return count === 0 ? Number.NaN : ((sums[to] ?? 0) - (sums[from] ?? 0)) / count
  })
}

/** Whether sample times can place every sample. */
function timed(times: readonly number[], length: number): boolean {
  return times.length === length && times.every((time) => !Number.isNaN(time))
}

/**
 * Width of the smoothing window: a share of the recorded time on screen, at least `WINDOW_FLOOR`.
 *
 * @param times - Sample times, in epoch seconds.
 * @param span - The stretch on screen, `null` for the whole activity.
 * @returns The window width, in seconds.
 */
export function smoothingWindow(times: readonly number[], span: TimeSpan | null): number {
  const clock = recordedClock(times)
  let first = Number.NaN
  let last = Number.NaN
  for (let i = 0; i < times.length; i += 1) {
    const time = times[i] ?? Number.NaN
    if (span === null || (time >= span.start && time <= span.end)) {
      if (Number.isNaN(first)) {
        first = clock[i] ?? 0
      }
      last = clock[i] ?? 0
    }
  }
  return Number.isNaN(first) ? WINDOW_FLOOR : Math.max(WINDOW_FLOOR, WINDOW_SHARE * (last - first))
}

/**
 * The values to draw for a metric chart: pace, speed, cadence, heart rate and power smoothed for
 * reading, the other metrics as recorded. The whole series is smoothed and only the window width
 * follows the stretch on screen, so the edges of a zoom do not jump. The result keeps the indices
 * of `data`, which the zoom and the lap bands rely on; `data` itself is never modified, as the
 * figures under a chart are read from it.
 *
 * @param metric - The chart metric.
 * @param times - Sample times, in epoch seconds.
 * @param data - The recorded values, `NaN` when missing.
 * @param span - The stretch on screen, `null` for the whole activity.
 * @returns The values to draw, as many as in `data`; `data` itself when it is left as recorded.
 */
export function smoothStream(
  metric: StreamMetric,
  times: readonly number[],
  data: number[],
  span: TimeSpan | null,
): number[] {
  if (!SMOOTHED.has(metric) || data.length < 2 || !timed(times, data.length)) {
    return data
  }
  const clock = recordedClock(times)
  // A clock that never advances puts every sample in every window.
  if ((clock[clock.length - 1] ?? 0) === 0) {
    return data
  }
  const half = smoothingWindow(times, span) / 4
  const pace = metric === 'pace'
  // An Infinity or a NaN in the prefix sums would spoil every mean after it.
  let values: Float64Array = Float64Array.from(data, (value) =>
    Number.isFinite(value) && (!pace || value > 0) ? value : Number.NaN,
  )
  if (pace || metric === 'velocity') {
    values = rollingMedian(clock, values, MEDIAN_SECONDS / 2)
  }
  if (pace) {
    // Paces average through speed: the mean of the paces would overweight the slow seconds.
    values = values.map((value) => 1 / value)
  }
  values = rollingMean(clock, rollingMean(clock, values, half), half)
  return Array.from(values, (value) => (pace ? 1 / value : value))
}

/**
 * Value at `share` of sorted values, interpolated between the two nearest ranks.
 *
 * @param sorted - The values, in ascending order, at least one.
 * @param share - Between 0 and 1.
 * @returns The quantile.
 */
function quantile(sorted: readonly number[], share: number): number {
  const position = share * (sorted.length - 1)
  const below = Math.floor(position)
  const lower = sorted[below] ?? Number.NaN
  const upper = sorted[Math.min(below + 1, sorted.length - 1)] ?? lower
  return lower + (upper - lower) * (position - below)
}

/**
 * The end of the y-axis on the stop side of a pace or a cadence, so a stop does not squash the
 * running into a thin band: the 2nd or 98th percentile of the values on screen, widened by a
 * quarter of the gap between them, never beyond the most extreme of them. The other end is left
 * free, so the fastest pace and the highest cadence are never cut.
 *
 * @param metric - The chart metric.
 * @param drawn - The values drawn, `NaN` when missing.
 * @param window - The samples on screen (both ends included), `null` for all of them.
 * @returns The bound, `undefined` for the other metrics or when nothing on screen has a value.
 */
export function stopSideBounds(
  metric: StreamMetric,
  drawn: readonly number[],
  window: ChartSpan | null,
): ChartRenderOptions['yBounds'] {
  const side = STOP_SIDE[metric]
  if (!side) {
    return undefined
  }
  const visible = drawn
    .slice(window?.from ?? 0, window ? window.to + 1 : drawn.length)
    .filter((value) => Number.isFinite(value))
    .sort((a, b) => a - b)
  const lowest = visible[0]
  const highest = visible[visible.length - 1]
  if (lowest === undefined || highest === undefined) {
    return undefined
  }
  const low = quantile(visible, 0.02)
  const high = quantile(visible, 0.98)
  const margin = (high - low) / 4
  return side === 'max'
    ? { max: Math.min(high + margin, highest) }
    : { min: Math.max(low - margin, lowest) }
}
