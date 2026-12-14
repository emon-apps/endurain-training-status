import i18n from '@/i18n'

import type { RaceKey } from '@/features/trainingStatus/types'

/** A figure and its unit never part at a line break. */
const NBSP = '\u00a0'

export function withUnit(value: string | number, unit: string): string {
  return `${value}${NBSP}${unit}`
}

export function formatRaceTime(seconds: number): string {
  const total = Math.round(seconds)
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = total % 60
  const mm = String(m).padStart(2, '0')
  const ss = String(s).padStart(2, '0')
  return h > 0 ? `${h}:${mm}:${ss}` : `${m}:${ss}`
}

/** Pace in seconds per kilometre to `M:SS`. */
export function formatPace(secondsPerKm: number): string {
  const total = Math.round(secondsPerKm)
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`
}

/** Number written the way the interface language writes it (decimal comma in French). */
export function formatNumber(value: number, digits = 0): string {
  return new Intl.NumberFormat(i18n.global.locale.value, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(value)
}

/**
 * The target of a week after the next, to the ten: it holds only if every day until then is run as
 * proposed, and My week and the block page must write the same figure.
 */
export function formatFarTarget(target: number): string {
  return `≈${NBSP}${formatNumber(Math.round(target / 10) * 10)}`
}

export function formatPaceKm(secondsPerKm: number): string {
  return withUnit(formatPace(secondsPerKm), '/km')
}

/** From the half marathon up, by its name or, for a race at another distance, by its length in metres. */
function halfOrLonger(race: RaceKey | number): boolean {
  return typeof race === 'number' ? race >= 21097.5 : race === 'half' || race === 'marathon'
}

/** A predicted time, no finer than it is known: to the minute from the half marathon up, to 5 s below. */
export function roundPredicted(seconds: number, race: RaceKey | number): number {
  const step = halfOrLonger(race) ? 60 : 5
  return Math.round(seconds / step) * step
}

export function formatPredicted(seconds: number, race: RaceKey | number): string {
  const rounded = roundPredicted(seconds, race)
  if (halfOrLonger(race)) return formatHours(rounded)
  return formatRaceTime(rounded)
}

export function formatHours(seconds: number): string {
  const minutes = Math.round(seconds / 60)
  return `${withUnit(Math.floor(minutes / 60), 'h')}${NBSP}${String(minutes % 60).padStart(2, '0')}`
}

export function formatMinutes(minutes: number): string {
  const total = Math.round(minutes)
  return total >= 60 ? formatHours(total * 60) : withUnit(total, 'min')
}

/** Short stretches in seconds, longer ones in minutes. */
export function formatShortDuration(seconds: number): string {
  return seconds < 90 ? withUnit(Math.round(seconds), 's') : formatMinutes(seconds / 60)
}

/** Exact length of a short stretch: seconds, then minutes and seconds. */
export function formatSeconds(seconds: number): string {
  const total = Math.round(seconds)
  if (total < 60) return withUnit(total, 's')
  return `${withUnit(Math.floor(total / 60), 'min')}${NBSP}${String(total % 60).padStart(2, '0')}`
}

export function formatKm(metres: number, digits = 1): string {
  return formatNumber(metres / 1000, digits)
}

export function formatPercent(share: number, digits = 0): string {
  return withUnit(formatNumber(share * 100, digits), '%')
}

export function formatSigned(share: number, digits = 0): string {
  const scale = 10 ** digits
  const value = Math.round(share * 100 * scale) / scale
  // the sign of the rounded value: a share that rounds to zero is written without one
  const sign = value > 0 ? '+' : value < 0 ? '-' : ''
  const number = new Intl.NumberFormat(i18n.global.locale.value, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
    useGrouping: false,
  }).format(Math.abs(value))
  return withUnit(`${sign}${number}`, '%')
}

export function formatDay(day: string, locale: string, withYear = false): string {
  return new Date(`${day}T12:00:00`).toLocaleDateString(locale, {
    day: 'numeric',
    month: 'short',
    ...(withYear ? { year: 'numeric' } : {}),
  })
}

/** "Vendredi 27", the way a day of the week is named. */
export function formatWeekday(day: string, locale: string): string {
  const text = new Date(`${day}T12:00:00`).toLocaleDateString(locale, {
    weekday: 'long',
    day: 'numeric',
  })
  return text.charAt(0).toLocaleUpperCase(locale) + text.slice(1)
}

/** "dimanche 3 janvier", a day named in full inside a sentence. */
export function formatLongDay(day: string, locale: string): string {
  return new Date(`${day}T12:00:00`).toLocaleDateString(locale, {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
  })
}

export function toTime(day: string): number {
  return new Date(`${day}T12:00:00`).getTime()
}

export function last<T>(items: T[]): T | undefined {
  return items[items.length - 1]
}
