import type { PastWeek, Suggestion } from '@/features/trainingStatus/types'

import { parseIsoDateQuery } from '@/composables/useRouteQuery'

export function addDays(day: string, days: number): string {
  const date = new Date(`${day}T00:00:00Z`)
  date.setUTCDate(date.getUTCDate() + days)
  return date.toISOString().slice(0, 10)
}

/** The Monday of the week holding `day`. */
export function mondayOf(day: string): string {
  const weekday = new Date(`${day}T00:00:00Z`).getUTCDay()
  return addDays(day, -((weekday + 6) % 7))
}

function isMonday(value: string): boolean {
  const date = new Date(`${value}T00:00:00Z`)
  // A day past the end of its month fails to parse or rolls into the next one, depending on the engine.
  return (
    !Number.isNaN(date.getTime()) && date.toISOString().startsWith(value) && date.getUTCDay() === 1
  )
}

/** Mondays of the weeks after this one that the suggestion carries; none during a pause or from an older body. */
export function weeksAhead(s: Suggestion): string[] {
  const next = s.ahead?.next?.week.start
  return [...(next ? [next] : []), ...(s.ahead?.outline ?? []).map((w) => w.start)]
}

/**
 * The Monday of the week `?week=` asks for, or `current` when it asks for nothing readable: a value other than one
 * Monday, or a later week the suggestion does not carry. An earlier week is kept: only the server knows the first one.
 */
export function shownWeek(raw: unknown, current: string, ahead: string[]): string {
  const week = parseIsoDateQuery(raw)
  if (!week || !isMonday(week)) return current
  return week < current || ahead.includes(week) ? week : current
}

/**
 * Monday of the week before `shown`, or null when there is none to read. From this week it is always offered, unless
 * the server already said `missing` has nothing, which holds for every earlier week too.
 */
export function previousWeek(
  shown: string,
  current: string,
  past: PastWeek | undefined,
  missing: string | null,
): string | null {
  if (shown < current) return past?.previous_start_date ?? null
  const before = addDays(shown, -7)
  return missing !== null && before <= missing ? null : before
}

export function nextWeek(shown: string, current: string, ahead: string[]): string | null {
  const after = addDays(shown, 7)
  return after <= current || ahead.includes(after) ? after : null
}

/** Weeks from the Monday `current` to the Monday `shown`: negative before it, positive after. */
export function weeksFrom(current: string, shown: string): number {
  const days = (Date.parse(`${shown}T00:00:00Z`) - Date.parse(`${current}T00:00:00Z`)) / 86_400_000
  return Math.round(days / 7)
}
