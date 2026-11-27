import { useI18n } from 'vue-i18n'

import type {
  Suggestion,
  SuggestedDay,
  SuggestedSession,
  SuggestionReason,
  SuggestionSignal,
  SuggestionWeek,
} from '@/features/trainingStatus/types'

import {
  formatDay,
  formatMinutes,
  formatNumber,
  formatPaceKm,
  formatSeconds,
  withUnit,
} from '@/features/trainingStatus/utils/format'

/** How the suggestion is worded on every screen that shows it. */
export function useSuggestionText() {
  const { t, locale } = useI18n()

  function km(value: number): string {
    return withUnit(formatNumber(value, value > 0 && value < 10 ? 1 : 0), 'km')
  }

  function signals(list: SuggestionSignal[] | null | undefined): string {
    return (list ?? []).map((s) => t(`trainingStatus.today.signals.${s}`)).join(', ')
  }

  /** A length to the second when it does not fall on a whole minute. */
  function duration(seconds: number): string {
    return seconds % 60 ? formatSeconds(seconds) : formatMinutes(seconds / 60)
  }

  /** The repetitions alone, as a session's title. */
  function sessionTitle(s: SuggestedSession): string {
    return t(`trainingStatus.today.titles.${s.type}`, {
      reps: s.reps,
      rep: duration(s.rep_seconds),
    })
  }

  /** Pace of the repetitions; null on a hill, run by feel. */
  function pace(s: SuggestedSession): string | null {
    if (s.type === 'threshold' && s.pace_slow) {
      return t('trainingStatus.session.at', { pace: formatPaceKm(s.pace_slow) })
    }
    if (s.type === 'vo2max' && s.pace_slow && s.pace_fast) {
      return t('trainingStatus.session.between', {
        slow: formatPaceKm(s.pace_slow),
        fast: formatPaceKm(s.pace_fast),
      })
    }
    return null
  }

  /** Short title of a day, the figures going on the line below. */
  function title(day: SuggestedDay): string {
    if (day.kind === 'quality' && day.session) return sessionTitle(day.session)
    if (day.kind === 'easy' && day.optional) return t('trainingStatus.today.titles.easyOptional')
    return t(`trainingStatus.today.titles.${day.kind}`)
  }

  /** Duration and estimated distance of a day. */
  function figures(day: SuggestedDay): string {
    if (day.kind === 'rest' || day.kind === 'pause') return ''
    const minutes = formatMinutes(day.minutes)
    if (day.kind === 'long' && day.distance_km) return `${km(day.distance_km)} · ≈\u00a0${minutes}`
    return day.km ? `${minutes} · ≈\u00a0${km(day.km)}` : minutes
  }

  function reason(r: SuggestionReason): string {
    const day = r.day ? formatDay(r.day, locale.value) : ''
    return t(`trainingStatus.today.reasons.${r.code}`, {
      days: r.days_off ?? r.easy_days ?? 0,
      day,
      signals: signals(r.signals),
      block: r.block ? t(`trainingStatus.today.week.blocks.${r.block}`) : '',
      recent: r.recent_km ? km(r.recent_km) : '',
      cap: r.cap_km ? km(r.cap_km) : '',
    })
  }

  function block(w: SuggestionWeek): string | null {
    if (!w.block || !w.block_week) return null
    return t('trainingStatus.today.week.block', {
      block: t(`trainingStatus.today.week.blocks.${w.block}`),
      week: w.block_week,
    })
  }

  function targetWhy(w: SuggestionWeek): string | null {
    const why = w.target_why
    if (!why) return null
    return t(`trainingStatus.today.week.why.${why.code}`, {
      signals: signals(why.signals),
      usual: formatNumber(why.usual ?? 0),
      best: formatNumber(why.best_recent ?? 0),
    })
  }

  /** What was run today, once the engine counts today as done. */
  function done(suggestion: Suggestion): string | null {
    const d = suggestion.done_today
    if (!d || !suggestion.days[0]?.is_done) return null
    return t(d.hard ? 'trainingStatus.today.doneHard' : 'trainingStatus.today.done', {
      minutes: formatMinutes(d.minutes),
      km: km(d.km),
    })
  }

  return { km, duration, sessionTitle, pace, title, figures, reason, block, targetWhy, done }
}
