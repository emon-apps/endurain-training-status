import type { SentWorkout, WorkoutKind } from '@/features/integrations/types'
import type { StrengthSession, Suggestion } from '@/features/trainingStatus/types'

import { canSendToWatch, inSendWindow } from '@/features/trainingStatus/utils/goal'

/** Whether a strength session can be sent to the watch: not done yet, on a day from today to Sunday. */
export function canSendStrength(session: StrengthSession, suggestion: Suggestion): boolean {
  return !session.is_done && inSendWindow(session.day, suggestion)
}

/** What a watch send holds for a strength session. */
export function strengthKind(session: StrengthSession): WorkoutKind {
  return session.slot === 'a' ? 'strength_a' : 'strength_b'
}

/** Whether the plan gives that day a session of that kind to send: the page of that session exists. */
export function sendableOn(kind: WorkoutKind, day: string, suggestion: Suggestion): boolean {
  if (kind === 'run') {
    const planned = suggestion.days.find((d) => d.day === day)
    return !!planned && canSendToWatch(planned, suggestion)
  }
  const session = suggestion.strength.sessions.find((s) => strengthKind(s) === kind)
  return !!session && session.day === day && canSendStrength(session, suggestion)
}

/** What the page of a session sendable that day shows of its send: the button, the send on the watch, or a change. */
export type PageWatch = 'send' | 'current' | 'outdated'

/** The page's look of its send, read from the sends; none read yet, or none sent, offers the button alone. */
export function pageWatch(
  sends: SentWorkout[] | undefined,
  day: string,
  kind: WorkoutKind,
): { look: PageWatch; sent: SentWorkout | null } {
  const sent = sends?.find((s) => s.date === day && s.kind === kind) ?? null
  return { look: sent ? sent.state : 'send', sent }
}

/**
 * The sends a day of the week flags: an outdated one whose session the plan still gives that day is `update` (its
 * page offers the update); one the plan no longer gives that day is `leftover`, removed from the row itself. A
 * current send flags nothing.
 */
export function weekWatch(
  sends: SentWorkout[],
  day: string,
  suggestion: Suggestion,
): { sent: SentWorkout; look: 'update' | 'leftover' }[] {
  return sends
    .filter((s) => s.date === day && s.state === 'outdated')
    .map((sent) => ({
      sent,
      look: sendableOn(sent.kind, day, suggestion) ? ('update' as const) : ('leftover' as const),
    }))
}
