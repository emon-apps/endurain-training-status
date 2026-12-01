import type {
  SuggestedDay,
  SuggestedSession,
  Suggestion,
  SuggestionDoneDay,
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

// A phase with no pace is drawn under the easy pace (a jog) or at the top (a climb), outlined, with no value.
const JOG_SHARE = 0.6
const CLIMB_SHARE = 1.0
// On a hill session nothing sets the top: the easy pace then sits at three quarters of the height.
const EASY_SHARE_WITHOUT_TOP = 0.75

/** Bars of a session drawn on a speed scale from zero, with the paces to write on its axis. */
export function sessionProfile(s: SuggestedSession, easyPace: number) {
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
  const ticks: ProfileTick[] = [{ paces: [easyPace], height: at(easyPace) }]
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
}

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

/** Whether a run with distance was recorded on the day, today included. */
export function isDayRun(d: WeekDay): boolean {
  return d.done != null && d.done.km > 0
}

export type DayTone = 'easy' | 'quality' | 'long' | 'race' | 'none'

/** Colour family of a day, from what it holds; the race day keeps its own once run. */
export function dayTone(d: WeekDay): DayTone {
  if (d.plan?.kind === 'race') return 'race'
  if (d.done) return isDayRun(d) ? (d.done.hard ? 'quality' : 'easy') : 'none'
  const kind = d.plan?.kind
  return kind === 'quality' || kind === 'long' || kind === 'easy' ? kind : 'none'
}

export interface WeekTotals {
  doneKm: number
  doneLoad: number
  projectedKm: number | null
  projectedLoad: number | null
}

/** Done and projected figures of the week, a run recorded today taking the place of today's suggestion. */
export function weekTotals(suggestion: Suggestion): WeekTotals {
  const w = suggestion.week
  const days = weekDays(suggestion)
  const doneKm = days.reduce((sum, d) => sum + (d.done?.km ?? 0), 0)
  const doneLoad = days.reduce((sum, d) => sum + (d.done?.load ?? 0), 0)
  const today = days.find((d) => d.today && d.done)?.plan
  const swap = (projected: number | null | undefined, planned: number, done: number) =>
    projected == null ? null : projected - (today ? planned : 0) + (today ? done : 0)
  const ran = suggestion.done_today
  return {
    doneKm,
    doneLoad,
    projectedKm: swap(w.projected_km, today?.optional ? 0 : (today?.km ?? 0), ran?.km ?? 0),
    projectedLoad: swap(w.projected, today?.load ?? 0, ran?.load ?? 0),
  }
}
