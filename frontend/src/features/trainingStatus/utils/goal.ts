import type {
  GoalKind,
  GoalWeek,
  GoalWeekDone,
  GoalWeekPhase,
  RaceGoal,
  RaceGoalFields,
  RaceKey,
  SuggestedDay,
  Suggestion,
  SuggestionGoal,
} from '@/features/trainingStatus/types'

import { parseRaceTime } from '@/features/trainingStatus/utils/declaredLevel'
import { addDays } from '@/features/trainingStatus/utils/weeks'
import {
  formatNumber,
  formatPredicted,
  formatRaceTime,
} from '@/features/trainingStatus/utils/format'
import { isProblem } from '@/services/problems'

/** Official length of each named road race, in metres: the server refuses any other for these four names. */
export const ROAD_METRES: Record<RaceKey, number> = {
  '5k': 5000,
  '10k': 10000,
  half: 21097.5,
  marathon: 42195,
}

/** What the server takes for a road race at another distance, in metres. */
export const ROAD_RANGE = { min: 3000, max: ROAD_METRES.marathon * 1.03 }

export const GOAL_KINDS: GoalKind[] = ['5k', '10k', 'half', 'marathon', 'road', 'trail']

/** The race form as typed: the kilometres, a trail's climb and a road race's planned time are text until sent. */
export interface GoalDraft {
  day: string
  kind: GoalKind | ''
  km: string
  ascent: string
  /** Empty while the plan follows the prediction of the day. */
  target: string
}

/** `bounds`: kilometres typed outside `ROAD_RANGE`. */
export type GoalField = 'day' | 'kind' | 'distance' | 'bounds' | 'ascent' | 'target'

export type GoalErrors = Partial<Record<GoalField, true>>

/** Every field null: the server removes the race. */
export const NO_GOAL: RaceGoalFields = {
  day: null,
  kind: null,
  distance_m: null,
  ascent_m: null,
  target_seconds: null,
}

/**
 * The stored race while it is still aimed at: until its day, then through the easy days after it, as long as the
 * plan (`shown`) has not gone back to the usual cycle. The server keeps a past race; it is then no longer aimed at.
 */
export function currentGoal(
  read: RaceGoal | undefined,
  today: string,
  shown: SuggestionGoal | null | undefined,
): RaceGoal | null {
  if (!read?.day || !read.kind) return null
  const after = !shown || shown.phase === 'after'
  return read.day >= today || !after ? read : null
}

/**
 * What the plan leaves the race `saved` before its day: only the taper, or part of the specific preparation. Nothing
 * when `shown` names another race, gives the whole preparation, is the race day, or comes from a body without the
 * weeks (an older server's, or a copy kept by an older app). Two races at another distance the same day are told
 * apart by their distance, when `shown` gives it.
 */
export function racePlanLine(
  saved: { day: string; kind: GoalKind; distance_m?: number | null },
  shown: SuggestionGoal | null | undefined,
): { days: number } | { left: number; total: number } | null {
  if (!shown || shown.day !== saved.day || shown.kind !== saved.kind) return null
  if (saved.kind === 'road' && shown.distance_m != null && shown.distance_m !== saved.distance_m)
    return null
  const left: unknown = shown.specific_weeks_left
  const total: unknown = shown.specific_weeks
  if (typeof left !== 'number' || typeof total !== 'number') return null
  if (left === 0) return shown.days_left >= 1 ? { days: shown.days_left } : null
  return left < total ? { left, total } : null
}

/** A trail's length keeps its decimal, written the way the interface language writes it. */
export function trailKm(km: number): string {
  return formatNumber(km, Number.isInteger(km) ? 0 : 1)
}

/** The form filled from the race aimed at, or empty. */
export function goalDraft(goal: RaceGoal | null): GoalDraft {
  if (!goal?.kind) return { day: '', kind: '', km: '', ascent: '', target: '' }
  const trail = goal.kind === 'trail'
  const typed = trail || goal.kind === 'road'
  return {
    day: goal.day ?? '',
    kind: goal.kind,
    km: typed && goal.distance_m != null ? draftKm(goal.distance_m / 1000) : '',
    ascent: trail && goal.ascent_m != null ? String(goal.ascent_m) : '',
    // `!= null`: an older server sends no `target_seconds` at all
    target: !trail && goal.target_seconds != null ? formatRaceTime(goal.target_seconds) : '',
  }
}

/** Kilometres as the form shows them, to the metre, in the interface language: `number` reads them back. */
function draftKm(km: number): string {
  const decimals = Math.min(3, String(km).split('.')[1]?.length ?? 0)
  return formatNumber(km, decimals)
}

function number(text: string): number | null {
  // A comma or a point for the decimals, and a grouping space, whatever the language the athlete types in.
  const value = Number(text.replace(/\s/g, '').replace(',', '.'))
  return text.trim() && Number.isFinite(value) ? value : null
}

/**
 * The body the server takes, or the fields to fix first. A named road race goes out at its official distance, a road
 * race at another distance at the kilometres typed within `ROAD_RANGE`; either without climb, and with its planned
 * time when one is typed. A trail needs its kilometres and its climb, 0 when flat, and never has a planned time.
 */
export function goalBody(
  draft: GoalDraft,
  today: string,
): { body: RaceGoalFields } | { errors: GoalErrors } {
  const errors: GoalErrors = {}
  if (!draft.day || draft.day < today) errors.day = true
  if (!draft.kind) errors.kind = true
  let distance: number | null = null
  let ascent: number | null = null
  let target: number | null = null
  if (draft.kind === 'trail') {
    const km = number(draft.km)
    distance = km != null && km > 0 ? km * 1000 : null
    ascent = number(draft.ascent)
    if (distance == null) errors.distance = true
    if (ascent == null || ascent < 0) errors.ascent = true
  } else if (draft.kind === 'road') {
    const km = number(draft.km)
    if (km == null || km <= 0) errors.distance = true
    else if (km * 1000 < ROAD_RANGE.min || km * 1000 >= ROAD_RANGE.max) errors.bounds = true
    else distance = km * 1000
  } else if (draft.kind) {
    distance = ROAD_METRES[draft.kind]
  }
  if (draft.kind && draft.kind !== 'trail' && draft.target.trim()) {
    target = parseRaceTime(draft.target)
    if (target == null || target <= 0) errors.target = true
  }
  if (Object.keys(errors).length || !draft.kind) return { errors }
  return {
    body: {
      day: draft.day,
      kind: draft.kind,
      distance_m: distance,
      ascent_m: ascent,
      target_seconds: target,
    },
  }
}

const SERVER_FIELDS: Record<string, GoalField> = {
  day: 'day',
  kind: 'kind',
  distance_m: 'distance',
  ascent_m: 'ascent',
  target_seconds: 'target',
}

/**
 * The fields a 422 names. The rules that join two fields (a trail's climb, a road race's distance, a past day)
 * are checked on the whole body and name none: those come back empty, and the form says so in one line.
 */
export function serverGoalErrors(error: unknown): GoalErrors | null {
  if (!isProblem(error, 'validation-failed')) return null
  const named: GoalErrors = {}
  for (const failure of error.errors) {
    const [scope, name] = failure.field.split('.')
    const field = scope === 'body' && name ? SERVER_FIELDS[name] : undefined
    if (field) named[field] = true
  }
  return named
}

/** The time the athlete typed for the race; null while the plan follows the prediction, and from an older server. */
export function goalTarget(goal: SuggestionGoal): number | null {
  return goal.target_seconds ?? null
}

/** The predicted time of the race day and its range; null for a trail, whose time is not predicted. */
export function goalTimes(
  goal: SuggestionGoal,
): { time: string; low: string; high: string } | null {
  const { kind, expected_seconds: expected, low_seconds: low, high_seconds: high } = goal
  if (kind === 'trail' || expected == null || low == null || high == null) return null
  const race = kind === 'road' ? goal.distance_m : kind
  if (race == null) return null
  return {
    time: formatPredicted(expected, race),
    low: formatPredicted(low, race),
    high: formatPredicted(high, race),
  }
}

/** Whether the day is a run of the plan, as opposed to rest, a pause or the race itself. */
export function isRunDay(day: SuggestedDay): boolean {
  return day.kind === 'easy' || day.kind === 'quality' || day.kind === 'long'
}

/** Whether a day falls from the suggestion's day to the Sunday of its week: the days the server sends. */
export function inSendWindow(day: string, suggestion: Pick<Suggestion, 'day' | 'week'>): boolean {
  return suggestion.day <= day && day <= addDays(suggestion.week.start, 6)
}

/**
 * Whether the run of a day can be sent to the watch: a run not done yet, from today to Sunday. The server has
 * nothing to send on a rest or race day.
 */
export function canSendToWatch(
  day: SuggestedDay,
  suggestion: Pick<Suggestion, 'day' | 'week'>,
): boolean {
  return !day.is_done && isRunDay(day) && inSendWindow(day.day, suggestion)
}

/**
 * Whether the race day leads to its page: a road race not yet run, whose time the server gives a pace. A trail has
 * no pace to show, and an older server sends none.
 */
export function opensRaceDay(day: SuggestedDay, goal: SuggestionGoal | null | undefined): boolean {
  return day.kind === 'race' && !day.is_done && goal?.pace != null
}

/** A phase of the race's weeks; `day` is null when it is the first and starts this week. */
export interface RacePhaseLine {
  phase: GoalWeekPhase
  weeks: number
  day: string | null
}

/** The phases of `goal.weeks` in order, `monday` opening this week. The taper's first day and race day need no Monday. */
export function racePhaseLines(goal: SuggestionGoal, monday: string): RacePhaseLine[] {
  const lines: RacePhaseLine[] = []
  ;(goal.weeks ?? []).forEach((week, i) => {
    const line = lines[lines.length - 1]
    if (line?.phase === week.phase) line.weeks += 1
    else
      lines.push({
        phase: week.phase,
        weeks: 1,
        day: i === 0 && week.start_date === monday ? null : week.start_date,
      })
  })
  for (const line of lines) {
    if (line.phase === 'taper' && line.day && goal.taper_start_date)
      line.day = goal.taper_start_date
    if (line.phase === 'race') line.day = goal.day
  }
  return lines
}

/** The Mondays of the light weeks of the cycle on the way to the race. */
export function lightMondays(goal: SuggestionGoal): string[] {
  return (goal.weeks ?? []).filter((week) => week.is_light).map((week) => week.start_date)
}

/** The weeks of the preparation run so far, the latest first. */
export function preparationWeeks(goal: SuggestionGoal): (GoalWeek & { done: GoalWeekDone })[] {
  return (goal.weeks ?? [])
    .flatMap(({ done, ...week }) => (done ? [{ ...week, done }] : []))
    .reverse()
}

/**
 * Whether the race card leads to the weeks of the stored race once it is behind: only while the plan still serves
 * them. A race still aimed at is reached from the race line of My week.
 */
export function opensPastRace(
  read: RaceGoal | undefined,
  today: string,
  shown: SuggestionGoal | null | undefined,
): boolean {
  if (!read?.day || !read.kind || currentGoal(read, today, shown)) return false
  return !!shown?.weeks?.length
}
