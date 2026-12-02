import type {
  FatigueMarker,
  Marker,
  StatusCode,
  TrainingStatus,
} from '@/features/trainingStatus/types'

import {
  formatDay,
  formatHours,
  formatNumber,
  formatPercent,
  formatSigned,
  withUnit,
} from '@/features/trainingStatus/utils/format'

type Translate = (key: string, named?: Record<string, unknown>) => string

export interface WhyBar {
  label: string
  value: string
  /** Share of the highest bar. */
  height: number
  recent: boolean
}

export interface WhyLine {
  text: string
  details: string[]
}

export interface StatusWhy {
  bars: WhyBar[]
  lines: WhyLine[]
}

interface Markers {
  hrv?: Marker | null
  resting_hr?: Marker | null
  sleep?: Marker | null
  fatigue?: FatigueMarker | null
}

const LOAD_STATUSES: StatusCode[] = [
  'maintaining',
  'building',
  'productive',
  'easing',
  'recovery',
  'strain_signals',
  'returning',
]
const LEVEL_STATUSES: StatusCode[] = ['building', 'productive']
// An alert leaves after days without one, not after the new figures have held: no delay is given for it.
const ALERTS: StatusCode[] = ['possible_illness', 'strain_signals']

function weekBars(load: NonNullable<TrainingStatus['load']>, t: Translate): WhyBar[] {
  const before = [...load.previous_weeks].reverse()
  const values = [...before, load.week]
  const top = Math.max(...values) || 1
  return values.map((value, i) => ({
    label:
      i < before.length
        ? t('trainingStatus.why.weeksAgo', { n: before.length - i })
        : t('trainingStatus.why.lastDays'),
    value: formatNumber(value),
    height: value / top,
    recent: i === before.length,
  }))
}

function bpm(value: number): string {
  return withUnit(formatNumber(value), 'bpm')
}

/** The markers named in the reasons, with their values in `markers`: today's if `isToday`. */
function markerLines(
  reasons: string[],
  markers: Markers,
  t: Translate,
  isToday: boolean,
): WhyLine[] {
  const { hrv, resting_hr: resting, sleep, fatigue } = markers
  const out: WhyLine[] = []
  if (hrv && (reasons.includes('hrv_below_range') || reasons.includes('hrv_above_range'))) {
    // HRV is served as a logarithm.
    out.push({
      text: t('trainingStatus.why.hrv', {
        value: withUnit(formatNumber(Math.exp(hrv.recent)), 'ms'),
      }),
      details:
        hrv.low != null && hrv.high != null
          ? [
              t('trainingStatus.recovery.hrvRange', {
                low: Math.round(Math.exp(hrv.low)),
                high: Math.round(Math.exp(hrv.high)),
              }),
            ]
          : [],
    })
  }
  if (resting && reasons.includes('resting_hr_elevated')) {
    out.push({
      text: t('trainingStatus.why.restingHr', { value: bpm(resting.recent) }),
      details:
        resting.baseline != null
          ? [t('trainingStatus.recovery.baseline', { value: bpm(resting.baseline) })]
          : [],
    })
  }
  if (sleep && reasons.includes('sleep_below_usual')) {
    out.push({
      text: t('trainingStatus.why.sleep', { value: formatHours(sleep.recent) }),
      details:
        sleep.baseline != null
          ? [t('trainingStatus.recovery.baseline', { value: formatHours(sleep.baseline) })]
          : [],
    })
  }
  if (fatigue && reasons.includes('fatigue_reported')) {
    out.push({
      text: t('trainingStatus.why.fatigue', { value: formatNumber(fatigue.recent, 1) }),
      details:
        isToday && fatigue.today != null
          ? [t('trainingStatus.why.fatigueToday', { value: fatigue.today })]
          : [],
    })
  }
  return out
}

/** Figures behind the status shown, all read from the response: a field it lacks drops its line. */
export function statusWhy(data: TrainingStatus, t: Translate, locale: string): StatusWhy | null {
  const { status } = data
  const { code, rules, basis, reasons } = status
  if (code === 'insufficient_data') return null
  const day = (iso: string) => formatDay(iso, locale)
  const lines: WhyLine[] = []
  const add = (text: string, details: string[] = []) => lines.push({ text, details })
  const withLoad = LOAD_STATUSES.includes(code)

  if (code === 'returning' && basis?.break_days != null && basis.break_last_day) {
    add(t('trainingStatus.why.break', { days: basis.break_days, day: day(basis.break_last_day) }))
  }
  // Without four weeks of load before, the ratio is served as 0 while the tile shows no change.
  if (withLoad && status.short_ratio !== undefined && data.load?.previous_mean) {
    add(
      t('trainingStatus.why.week', { value: formatSigned(status.short_ratio - 1) }),
      rules
        ? [
            t('trainingStatus.why.below', {
              status: t('trainingStatus.status.recovery.label'),
              value: formatSigned(-rules.load_low),
            }),
            // The engine also wants a sign of fatigue before it opens this status.
            t('trainingStatus.why.strainAbove', {
              status: t('trainingStatus.status.strain_signals.label'),
              value: formatSigned(rules.load_high),
            }),
          ]
        : [],
    )
  }
  if (withLoad && status.long_change !== undefined) {
    add(
      t('trainingStatus.why.trend', { value: formatSigned(status.long_change) }),
      rules
        ? [
            t('trainingStatus.why.above', {
              status: t('trainingStatus.status.building.label'),
              value: formatSigned(rules.trend_up),
            }),
            t('trainingStatus.why.below', {
              status: t('trainingStatus.status.easing.label'),
              value: formatSigned(-rules.trend_down),
            }),
          ]
        : [],
    )
  }
  if (basis && reasons.includes('status_held')) {
    const shown = day(basis.day)
    const week = formatSigned(basis.short_ratio - 1)
    const trend = formatSigned(basis.long_change)
    const holds = rules ? [t('trainingStatus.why.holds', { days: rules.hold_days })] : []
    // Outside the load block, the lines below give that day's figures; its load ratio may be empty.
    if (ALERTS.includes(code) && withLoad) {
      add(t('trainingStatus.why.alertOn', { day: shown, week, trend }))
    } else if (ALERTS.includes(code)) {
      add(t('trainingStatus.why.alertDay', { day: shown }))
    } else if (withLoad) {
      add(t('trainingStatus.why.heldOn', { day: shown, week, trend }), holds)
    } else {
      add(t('trainingStatus.why.heldDay', { day: shown }), holds)
    }
  }
  if (LEVEL_STATUSES.includes(code)) {
    // The level is the logarithm of a speed.
    if (status.level_change != null) {
      add(t('trainingStatus.why.level', { value: formatSigned(Math.exp(status.level_change) - 1) }))
    }
    const age = data.predictions?.reference_age_days
    if (age != null) add(t('trainingStatus.why.referenceAge', { days: age }))
  }
  if (code === 'strain_signals' && basis) lines.push(...markerLines(reasons, basis, t, false))
  if (code === 'detraining' && basis) {
    if (basis.idle_days != null) add(t('trainingStatus.why.idle', { days: basis.idle_days }))
    if (basis.very_low && rules) {
      add(
        t('trainingStatus.why.veryLow', {
          share: formatPercent(rules.load_very_low),
          days: rules.very_low_days,
        }),
      )
    }
  }
  if (code === 'possible_illness' && basis) {
    // A night may be missing: only those measured are quoted.
    const [first, second] = (basis.resting_hr_nights ?? []).filter((n): n is number => n != null)
    const details: string[] = []
    if (basis.resting_hr?.baseline != null) {
      details.push(t('trainingStatus.recovery.baseline', { value: bpm(basis.resting_hr.baseline) }))
    }
    if (basis.resting_hr_limit != null) {
      details.push(t('trainingStatus.why.alertAbove', { value: bpm(basis.resting_hr_limit) }))
    }
    if (first !== undefined && second !== undefined) {
      add(
        t('trainingStatus.why.alertNights', { first: formatNumber(first), second: bpm(second) }),
        details,
      )
    } else if (first !== undefined) {
      add(t('trainingStatus.why.alertNight', { value: bpm(first) }), details)
    } else if (details.length) {
      add(t('trainingStatus.why.alertNoNight'), details)
    }
  }
  if (code === 'paused' && data.pause) {
    add(
      t('trainingStatus.why.pauseFrom', { day: day(data.pause.first_day) }),
      data.pause.last_day
        ? [t('trainingStatus.why.pauseUntil', { day: day(data.pause.last_day) })]
        : [],
    )
  }
  if (status.caution && data.recovery) lines.push(...markerLines(reasons, data.recovery, t, true))

  const bars = withLoad && data.load ? weekBars(data.load, t) : []
  return bars.length || lines.length ? { bars, lines } : null
}
