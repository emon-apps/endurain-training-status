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

export type DayTone = 'easy' | 'quality' | 'long' | 'none'

/** Colour family of a day, from what it holds. */
export function dayTone(d: WeekDay): DayTone {
  if (d.done) return d.done.km > 0 ? (d.done.hard ? 'quality' : 'easy') : 'none'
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
