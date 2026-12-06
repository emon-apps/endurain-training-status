/** Widest left margin of a chart, kept for long labels such as race times. */
export const MAX_AXIS_MARGIN = 46

/** Half of a short date label at 11 px: the first date label is centred on the left edge of the plot. */
export const MIN_AXIS_MARGIN = 24

/** Width of a character of a graduation label, drawn at 11 px. */
const CHAR_WIDTH = 6.6

/**
 * Step between value graduations: 1, 2, 5 or 10 times a power of ten, rounded up so that a span holds at most
 * `target + 1` graduations.
 */
export function niceStep(span: number, target: number): number {
  const raw = span / target
  const power = 10 ** Math.floor(Math.log10(raw))
  return [1, 2, 5, 10].find((factor) => factor * power >= raw)! * power
}

/** Left margin that fits the longest graduation label and the gap before the plot. */
export function axisMargin(labels: string[]): number {
  const longest = Math.max(0, ...labels.map((label) => label.length))
  return Math.min(MAX_AXIS_MARGIN, Math.max(MIN_AXIS_MARGIN, Math.ceil(longest * CHAR_WIDTH) + 8))
}
