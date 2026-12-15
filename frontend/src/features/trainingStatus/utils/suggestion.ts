import type {
  Move,
  OutlineDay,
  PastWeek,
  PastWeekReview,
  SessionRole,
  StrengthReason,
  StrengthSession,
  SuggestedDay,
  SuggestedSession,
  Suggestion,
  SuggestionDoneDay,
  SuggestionWeek,
} from '@/features/trainingStatus/types'

export type PhaseKind = 'warmup' | 'work' | 'recovery' | 'cooldown'

export interface Phase {
  kind: PhaseKind
  seconds: number
}

/** The session in the order it is run. */
export function sessionPhases(s: SuggestedSession): Phase[] {
  const out: Phase[] = [{ kind: 'warmup', seconds: s.warmup_seconds }]
  for (let i = 0; i < s.reps; i++) {
    if (i > 0) out.push({ kind: 'recovery', seconds: s.recovery_seconds ?? 0 })
    out.push({ kind: 'work', seconds: s.rep_seconds })
  }
  out.push({ kind: 'cooldown', seconds: s.cooldown_seconds })
  return out
}

export interface ProfileBar extends Phase {
  /** Height against the fastest pace drawn, from a zero speed. */
  height: number
  /** False when the engine gives no pace for the phase (a recovery jog, a climb run by feel). */
  paced: boolean
}

export interface ProfileTick {
  /** Seconds per kilometre, slow end first when the phase has a range. */
  paces: number[]
  height: number
}

type EndurancePaces = Pick<Suggestion['paces'], 'endurance_slow' | 'endurance_fast'>

/** The endurance pace, slow end first, one value when both ends are the same; null without it. */
export function endurancePaces(paces: EndurancePaces): number[] | null {
  const { endurance_slow: slow, endurance_fast: fast } = paces
  if (slow == null || fast == null) return null
  return slow === fast ? [slow] : [slow, fast]
}

export function easyMark(paces: EndurancePaces & Pick<Suggestion['paces'], 'easy'>): number[] {
  return endurancePaces(paces) ?? [paces.easy]
}

/** A run without blocks carries the endurance pace, never a hilly long run: a pace on a slope is wrong. */
export function carriesEndurance(day: Pick<SuggestedDay, 'kind' | 'session' | 'reasons'>): boolean {
  if (day.session) return false
  if (day.kind === 'easy') return true
  return day.kind === 'long' && !day.reasons.some((r) => r.code === 'long_hills')
}

// A phase with no pace is drawn under the easy pace (a jog) or at the top (a climb), outlined, with no value.
const JOG_SHARE = 0.6
const CLIMB_SHARE = 1.0
// On a hill session nothing sets the top: the easy pace then sits at three quarters of the height.
const EASY_SHARE_WITHOUT_TOP = 0.75

/** Bars of a session drawn on a speed scale from zero, with the paces to write on its axis. */
export function sessionProfile(s: SuggestedSession, easy: number[]) {
  const easyPace = easy.reduce((sum, pace) => sum + pace, 0) / easy.length
  const fast = s.pace_fast ?? s.pace_slow
  const top = fast ? 1 / fast : 1 / easyPace / EASY_SHARE_WITHOUT_TOP
  const at = (pace: number) => 1 / pace / top
  const workPace = s.pace_slow && s.pace_fast ? (s.pace_slow + s.pace_fast) / 2 : null
  const bars: ProfileBar[] = sessionPhases(s).map((phase) => {
    if (phase.kind === 'work') {
      return workPace
        ? { ...phase, height: at(workPace), paced: true }
        : { ...phase, height: CLIMB_SHARE, paced: false }
    }
    if (phase.kind === 'recovery')
      return { ...phase, height: at(easyPace) * JOG_SHARE, paced: false }
    return { ...phase, height: at(easyPace), paced: true }
  })
  const ticks: ProfileTick[] = [{ paces: easy, height: at(easyPace) }]
  if (s.pace_slow && s.pace_fast) {
    const paces = s.pace_slow === s.pace_fast ? [s.pace_slow] : [s.pace_slow, s.pace_fast]
    ticks.push({ paces, height: at(workPace!) })
  }
  return { bars, ticks }
}

export interface WeekDay {
  day: string
  today: boolean
  done?: SuggestionDoneDay
  plan?: SuggestedDay
  /** On a past day, the suggestion kept for it: what was run sets the day, the plan only stands beside it. */
  planned?: SuggestedDay
  /** On a day of an outlined week, its kind alone. */
  shape?: OutlineDay
}

/** What a week aims at, from whichever source gives it; a figure not given is absent. */
export type WeekFigures = Omit<SuggestionWeek, 'start' | 'done_days' | 'done' | 'intent'>

/** A week with figures: this one, one before it, or the next one as projected. */
export interface FiguredWeek {
  kind: 'past' | 'current' | 'next'
  start: string
  days: WeekDay[]
  block: Pick<SuggestionWeek, 'block' | 'block_week'>
  /** Null on a past week no suggestion was kept for. */
  figures: WeekFigures | null
  /** On a past week, what was run beside what its Monday planned; null when the server gives none. */
  review?: PastWeekReview | null
}

/** A later week by its kind of days and its block; its days are too uncertain to be figured. */
export interface OutlinedWeek {
  kind: 'outline'
  start: string
  days: WeekDay[]
  block: Pick<SuggestionWeek, 'block' | 'block_week'>
}

export type WeekModel = FiguredWeek | OutlinedWeek

/**
 * Monday to Sunday: what was recorded on the days behind, what is suggested from today on. A run already
 * recorded today sits beside today's suggestion, which is drawn from the days before.
 */
export function weekDays(suggestion: Suggestion): WeekDay[] {
  const ranToday = suggestion.done_today
  return [
    ...suggestion.week.done_days.map((done) => ({ day: done.day, today: false, done })),
    ...suggestion.days.map((plan) => {
      const today = plan.day === suggestion.day
      const done = today && ranToday ? { day: plan.day, ...ranToday } : undefined
      return { day: plan.day, today, plan, ...(done ? { done } : {}) }
    }),
  ]
}

/** Where the done line of today leads: the run the answer names, once today counts as done. */
export function ranTodayLink(suggestion: Suggestion) {
  const id = suggestion.done_today?.activity_id
  if (id == null || !suggestion.days[0]?.is_done) return null
  return { name: 'training-status-activity', params: { id } }
}

export function weekFromSuggestion(suggestion: Suggestion): FiguredWeek {
  const w = suggestion.week
  return { kind: 'current', start: w.start, days: weekDays(suggestion), block: w, figures: w }
}

export function weekFromPast(past: PastWeek): FiguredWeek {
  return {
    kind: 'past',
    start: past.start_date,
    days: past.days.map(({ date, done, planned }) => ({
      day: date,
      today: false,
      done,
      ...(planned ? { planned } : {}),
    })),
    block: past.week ?? {},
    figures: past.week,
    // An answer cached before the server sent a review has no such key.
    review: past.review ?? null,
  }
}

/** One of the weeks after this one the suggestion carries, the next in full, the later ones by shape. */
export function weekAhead(suggestion: Suggestion, start: string): WeekModel | null {
  const next = suggestion.ahead?.next
  if (next?.week.start === start) {
    const days = next.days.map((plan) => ({ day: plan.day, today: false, plan }))
    return { kind: 'next', start, days, block: next.week, figures: next.week }
  }
  const outline = suggestion.ahead?.outline?.find((w) => w.start === start)
  if (!outline) return null
  return {
    kind: 'outline',
    start,
    days: outline.days.map((shape) => ({ day: shape.day, today: false, shape })),
    block: { block: outline.block, block_week: outline.block_week },
  }
}

/** Whether a run with distance was recorded on the day, today included. */
export function isDayRun(d: WeekDay): boolean {
  return d.done != null && d.done.km > 0
}

export type DayTone = 'easy' | 'quality' | 'long' | 'race' | 'none'

/** Colour family of a day, from what it holds; the race day keeps its own once run. */
export function dayTone(d: WeekDay): DayTone {
  const kind = (d.plan ?? d.planned ?? d.shape)?.kind
  if (kind === 'race') return 'race'
  if (d.done) return isDayRun(d) ? (d.done.hard ? 'quality' : 'easy') : 'none'
  return kind === 'quality' || kind === 'long' || kind === 'easy' ? kind : 'none'
}

export interface WeekTotals {
  doneKm: number
  doneLoad: number
  projectedKm: number | null
  projectedLoad: number | null
}

/**
 * Done and projected figures of the week. This week and the next project from the engine's figures, a run
 * recorded today taking the place of today's suggestion; a past week projects nothing, its review standing
 * for what was planned.
 */
export function weekTotals(week: FiguredWeek): WeekTotals {
  const doneKm = week.days.reduce((sum, d) => sum + (d.done?.km ?? 0), 0)
  const doneLoad = week.days.reduce((sum, d) => sum + (d.done?.load ?? 0), 0)
  if (week.kind === 'past') return { doneKm, doneLoad, projectedKm: null, projectedLoad: null }
  const today = week.days.find((d) => d.today && d.done)
  const swap = (projected: number | null | undefined, planned: number, done: number) =>
    projected == null ? null : projected - planned + done
  const plan = today?.plan
  return {
    doneKm,
    doneLoad,
    projectedKm: swap(
      week.figures?.projected_km,
      plan?.optional ? 0 : (plan?.km ?? 0),
      today?.done?.km ?? 0,
    ),
    projectedLoad: swap(week.figures?.projected, plan?.load ?? 0, today?.done?.load ?? 0),
  }
}

export interface WeekLoad {
  done: number
  projected: number
  target: number | null
}

export function weekLoad(week: FiguredWeek): WeekLoad {
  const totals = weekTotals(week)
  const done = totals.doneLoad
  return {
    done,
    projected: week.kind === 'past' ? done : (totals.projectedLoad ?? done),
    target: week.figures?.target ?? null,
  }
}

export const LOAD_LINE: Record<FiguredWeek['kind'], string> = {
  current: 'trainingStatus.week.loadLine',
  past: 'trainingStatus.week.loadLineDone',
  next: 'trainingStatus.week.loadLineAhead',
}

/** The move that put a session on this day, if it was moved there. */
export function moveOf(suggestion: Suggestion, role: SessionRole, day: string): Move | undefined {
  return suggestion.moves.find((m) => m.role === role && m.day === day)
}

/**
 * Days a session can be moved to, its own day left out. A run goes to a day from today to Sunday
 * not yet run. A strength session goes only to the days the server keeps for it, none from a copy
 * older than that list.
 */
export function moveTargets(suggestion: Suggestion, role: SessionRole, from: string): string[] {
  if (role === 'strength_a' || role === 'strength_b') {
    const kept = suggestion.strength.sessions.find((s) => strengthRole(s) === role)?.move_days
    return (kept ?? []).filter((day) => day !== from)
  }
  return suggestion.days.filter((d) => d.day !== from && !d.is_done).map((d) => d.day)
}

export function strengthRole(s: StrengthSession): SessionRole {
  return `strength_${s.slot}`
}

/** Strength sessions that fall on a day, beside its run rather than as a day of their own. */
export function strengthOn(suggestion: Suggestion, day: string): StrengthSession[] {
  return suggestion.strength.sessions.filter((s) => s.day === day)
}

export type StrengthState = 'done' | 'moved' | 'light' | null

/** The one state a strength session shows, done first, then moved, then lighter. */
export function strengthState(s: StrengthSession, suggestion: Suggestion): StrengthState {
  if (s.is_done) return 'done'
  if (moveOf(suggestion, strengthRole(s), s.day)) return 'moved'
  return s.is_light ? 'light' : null
}

/** What a strength session holds, as one line: a reason carrying its count, or the kind of session. */
export type StrengthVerdict = StrengthReason | 'lead_in' | 'return' | 'light' | 'heavy' | 'normal'

/**
 * The lead-in and return counts are those from before a done session was recorded, so a done session
 * only says which kind it was.
 */
export function strengthVerdict(s: StrengthSession): StrengthVerdict {
  const counted = s.reasons.find(
    (r): r is StrengthReason & { code: 'lead_in' | 'return' } =>
      r.code === 'lead_in' || r.code === 'return',
  )
  if (counted) return s.is_done ? counted.code : counted
  if (s.stage === 'lead_in') return 'lead_in'
  if (s.is_light) return 'light'
  return s.is_heavy ? 'heavy' : 'normal'
}

const PLACEMENT: StrengthReason['code'][] = [
  'moved',
  'preferred',
  'after_quality',
  'eve_of_quality',
]

/** Why the session falls on its day, if the server says. */
export function strengthPlacement(s: StrengthSession): StrengthReason | undefined {
  return s.reasons.find((r) => PLACEMENT.includes(r.code))
}

const CALENDAR_RUNS: SuggestedDay['kind'][] = ['easy', 'quality', 'long']

/**
 * Whether the week's calendar file would hold an event: a run or a strength session left from today to Sunday.
 * Mirrors the server's `week_entries`, which answers 404 otherwise; an optional day is left out, a calendar
 * would make it a duty. The days of the suggestion run from today to Sunday already.
 */
export function hasCalendarEntries(suggestion: Suggestion): boolean {
  const run = suggestion.days.some(
    (d) => !d.is_done && !d.optional && CALENDAR_RUNS.includes(d.kind) && d.day >= suggestion.day,
  )
  return run || suggestion.strength.sessions.some((s) => !s.is_done && s.day >= suggestion.day)
}
