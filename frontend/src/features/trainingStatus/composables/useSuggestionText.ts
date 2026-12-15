import { useI18n } from 'vue-i18n'

import type {
  GoalKind,
  GoalPhase,
  Suggestion,
  SuggestedDay,
  SuggestedSession,
  SuggestionReason,
  SuggestionGoal,
  SuggestionSignal,
  SuggestionWeek,
} from '@/features/trainingStatus/types'

import { goalTarget, goalTimes, trailKm } from '@/features/trainingStatus/utils/goal'
import {
  carriesEndurance,
  endurancePaces,
  type FiguredWeek,
  weekTotals,
} from '@/features/trainingStatus/utils/suggestion'
import {
  formatDay,
  formatMinutes,
  formatNumber,
  formatPaceKm,
  formatPercent,
  formatRaceTime,
  formatSeconds,
  withUnit,
} from '@/features/trainingStatus/utils/format'

/** A planned day, or a day of an outlined week, which has its kind alone. */
type TitledDay = Pick<SuggestedDay, 'kind' | 'optional'> & { session?: SuggestedSession | null }

/** How the suggestion is worded on every screen that shows it. */
export function useSuggestionText() {
  const { t, locale } = useI18n()

  /** Kilometres as the screens round them, without the unit. */
  function kmFigure(value: number): string {
    return formatNumber(value, value > 0 && value < 10 ? 1 : 0)
  }

  function km(value: number): string {
    return withUnit(kmFigure(value), 'km')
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

  /** Count and length of the repetitions, as `6 × 1 min 30`. */
  function reps(s: SuggestedSession): string {
    return `${s.reps} × ${duration(s.rep_seconds)}`
  }

  /** Pace of the repetitions; null on a hill, run by feel. */
  function pace(s: SuggestedSession): string | null {
    if (s.type === 'threshold' && s.pace_slow) {
      return t('trainingStatus.session.at', { pace: formatPaceKm(s.pace_slow) })
    }
    const banded = s.type === 'vo2max' || s.type === 'steady' || s.type === 'surges'
    if ((banded || s.type.startsWith('pace_')) && s.pace_slow && s.pace_fast) {
      if (s.pace_slow === s.pace_fast)
        return t('trainingStatus.session.at', { pace: formatPaceKm(s.pace_slow) })
      return t('trainingStatus.session.between', {
        slow: formatPaceKm(s.pace_slow),
        fast: formatPaceKm(s.pace_fast),
      })
    }
    return null
  }

  /** The endurance pace as one line; null without it. */
  function endurance(paces: Suggestion['paces']): string | null {
    const range = endurancePaces(paces)
    if (!range) return null
    const [slow, fast] = range
    if (fast === undefined) return t('trainingStatus.session.at', { pace: formatPaceKm(slow!) })
    return t('trainingStatus.session.between', {
      slow: formatPaceKm(slow!),
      fast: formatPaceKm(fast),
    })
  }

  /** The pace line under a day's title: its session's, else the endurance pace of a run that carries it. */
  function dayPace(day: SuggestedDay, paces: Suggestion['paces']): string | null {
    if (day.session) return pace(day.session)
    return carriesEndurance(day) ? endurance(paces) : null
  }

  /** Short title of a day, the figures going on the line below. */
  function title(day: TitledDay): string {
    if ((day.kind === 'quality' || day.kind === 'long') && day.session)
      return sessionTitle(day.session)
    if (day.kind === 'easy' && day.optional) return t('trainingStatus.today.titles.easyOptional')
    return t(`trainingStatus.today.titles.${day.kind}`)
  }

  /** Duration and estimated distance of a day. */
  function figures(day: SuggestedDay): string {
    if (day.kind === 'rest' || day.kind === 'pause') return ''
    // A race day's minutes are what the plan counts, not a time to show: a trail's is not predicted.
    if (day.kind === 'race') return raceFigures(day)
    const minutes = formatMinutes(day.minutes)
    if (day.kind === 'long' && day.distance_km) return `${km(day.distance_km)} · ≈\u00a0${minutes}`
    return day.km ? `${minutes} · ≈\u00a0${km(day.km)}` : minutes
  }

  /** `goal` is the race of the same suggestion, which names a race at another distance by its length. */
  function reason(r: SuggestionReason, goal?: SuggestionGoal | null): string {
    const day = r.day ? formatDay(r.day, locale.value) : ''
    return t(`trainingStatus.today.reasons.${r.code}`, {
      days: r.days_off ?? r.easy_days ?? 0,
      day,
      signals: signals(r.signals),
      block: r.block ? t(`trainingStatus.today.week.blocks.${r.block}`) : '',
      recent: r.recent_km ? km(r.recent_km) : '',
      cap: r.cap_km ? km(r.cap_km) : '',
      race: r.kind ? race(r.kind, goal?.distance_m) : '',
      phase: r.phase ? t(`trainingStatus.raceGoal.phases.${r.phase}`) : '',
      goal: r.goal_pace_s_km ? formatPaceKm(r.goal_pace_s_km) : '',
      kept: r.kept_pace_s_km ? formatPaceKm(r.kept_pace_s_km) : '',
      share: r.bound_share ? formatPercent(r.bound_share) : '',
    })
  }

  /** A race at another distance by its length when it is known, as a trail's is written; any other by its kind. */
  function race(kind: GoalKind, metres?: number | null): string {
    if (kind === 'road' && metres != null) return withUnit(trailKm(metres / 1000), 'km')
    return t(`trainingStatus.raceGoal.kinds.${kind}`)
  }

  /** A road race by its name or its length; a trail by its length too, which no kind names. */
  function raceFigures(day: SuggestedDay): string {
    const kind = day.reasons.find((r) => r.code === 'race')?.kind
    if (kind === 'road' && day.distance_km) return race(kind, day.distance_km * 1000)
    if (kind !== 'trail') return kind ? race(kind) : ''
    const length = day.distance_km ? withUnit(trailKm(day.distance_km), 'km') : ''
    return [race(kind), length].filter(Boolean).join(' · ')
  }

  /** The phase in words; the race week says so on the day itself. */
  function phase(goal: SuggestionGoal): string {
    const key: GoalPhase | 'raceDay' = goal.days_left === 0 ? 'raceDay' : goal.phase
    return t(`trainingStatus.raceGoal.phases.${key}`)
  }

  /** The race by its kind and day, the days left and the phase; null once the cycle is back. */
  function goalLine(goal: SuggestionGoal | null | undefined): string | null {
    if (!goal || goal.phase === 'after') return null
    const parts = [
      t('trainingStatus.raceGoal.line', {
        race: race(goal.kind, goal.distance_m),
        day: formatDay(goal.day, locale.value),
      }),
    ]
    if (goal.days_left > 0)
      parts.push(
        t(
          'trainingStatus.raceGoal.countdown',
          { days: formatNumber(goal.days_left) },
          goal.days_left,
        ),
      )
    parts.push(phase(goal))
    return parts.join(' · ')
  }

  /**
   * The planned time to the second once the athlete typed one; otherwise the time predicted for the race day, always
   * with its range. Null for a trail and once the race is past.
   */
  function predicted(goal: SuggestionGoal | null | undefined): string | null {
    const target = goal ? goalTarget(goal) : null
    if (target != null)
      return t('trainingStatus.raceGoal.targetLine', { time: formatRaceTime(target) })
    const times = goal ? goalTimes(goal) : null
    return times ? t('trainingStatus.raceGoal.predicted', times) : null
  }

  // The race's own sessions run in these phases, instead of the cycle's blocks.
  const RACE_WEEKS: GoalPhase[] = ['specific', 'taper', 'race', 'recovery']

  /** Whether the race, and not the cycle's block, sets this week's sessions. */
  function raceSets(goal: SuggestionGoal | null | undefined): goal is SuggestionGoal {
    return goal != null && RACE_WEEKS.includes(goal.phase)
  }

  function block(
    w: Pick<SuggestionWeek, 'block' | 'block_week'>,
    goal?: SuggestionGoal | null,
  ): string | null {
    if (raceSets(goal)) return capital(phase(goal))
    if (!w.block || !w.block_week) return null
    return t('trainingStatus.today.week.block', {
      block: t(`trainingStatus.today.week.blocks.${w.block}`),
      week: w.block_week,
    })
  }

  /** A finished week's run figures beside its Monday's plan; null without a review. */
  function reviewFigures(week: FiguredWeek) {
    const r = week.review
    if (r == null) return null
    return {
      // The head's figure, summed from days the server rounds: the review's raw sum can round apart from
      // it on the same screen.
      km: { done: kmFigure(weekTotals(week).doneKm), planned: kmFigure(r.km.planned) },
      sessions: { done: formatNumber(r.sessions.done), planned: formatNumber(r.sessions.planned) },
      longest: r.longest_km
        ? { done: km(r.longest_km.done), planned: km(r.longest_km.planned) }
        : null,
    }
  }

  function targetWhy(w: SuggestionWeek): string | null {
    const why = w.target_why
    if (!why) return null
    return t(`trainingStatus.today.week.why.${why.code}`, {
      signals: signals(why.signals),
      usual: formatNumber(why.usual ?? 0),
      best: formatNumber(why.best_recent ?? 0),
      share: formatPercent(why.share ?? 0),
    })
  }

  /** What the state of mind adds to a usual week; nothing in normal, nor when another reason set the week. */
  function intentWhy(w: SuggestionWeek): string | null {
    const intent = w.intent ?? 'normal'
    if (w.target_why?.code !== 'usual' || intent === 'normal') return null
    if (intent === 'maintain') return t('trainingStatus.today.week.why.intent.maintain')
    // `raised` is continuous: a raise shown as 0 % is no raise to the reader
    const raised = formatPercent(w.target_why.raised ?? 0)
    if (raised === formatPercent(0)) return null
    return t('trainingStatus.today.week.why.intent.performance', { raised })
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

  function capital(text: string): string {
    return text.charAt(0).toLocaleUpperCase(locale.value) + text.slice(1)
  }

  return {
    km,
    kmFigure,
    duration,
    sessionTitle,
    reps,
    pace,
    dayPace,
    title,
    figures,
    reason,
    race,
    goalLine,
    predicted,
    block,
    raceSets,
    reviewFigures,
    targetWhy,
    intentWhy,
    done,
    capital,
  }
}
