import type {
  ActivityDetail,
  ActivitySummary,
  LapLabels,
  Move,
  Pause,
  SessionDays,
  SessionRole,
  TrainingStatus,
} from '@/features/trainingStatus/types'

import { apiFetch } from '@/services/http'
import { ifMatchHeaders } from '@/services/ifMatch'

export async function fetchTrainingStatus(signal?: AbortSignal): Promise<TrainingStatus> {
  const status = await apiFetch<TrainingStatus>('/training_status', { signal })
  // A body served before moves existed (an older server, the app's offline copy) has none.
  if (status.suggestion && !status.suggestion.moves) status.suggestion.moves = []
  return status
}

export function saveFatigueRating(date: string, rating: number | null): Promise<unknown> {
  return apiFetch('/training_status/fatigue', {
    method: 'PUT',
    body: JSON.stringify({ date, rating }),
  })
}

export function startPause(): Promise<Pause> {
  return apiFetch<Pause>('/training_status/pauses', { method: 'POST' })
}

export function endPause(pauseId: string): Promise<unknown> {
  return apiFetch(`/training_status/pauses/${pauseId}/end`, { method: 'POST' })
}

export function saveSettings(settings: { easy_hr: number | null }): Promise<unknown> {
  return apiFetch('/training_status/settings', {
    method: 'PUT',
    body: JSON.stringify(settings),
  })
}

export function saveRaceFlag(activityId: string, isRace: boolean | null): Promise<unknown> {
  return apiFetch(`/training_status/activities/${activityId}/race`, {
    method: 'PUT',
    body: JSON.stringify({ is_race: isRace }),
  })
}

export function saveEffortFlag(activityId: string, ignored: boolean): Promise<unknown> {
  return apiFetch(`/training_status/activities/${activityId}/effort`, {
    method: 'PUT',
    body: JSON.stringify({ ignored }),
  })
}

export function searchRuns(search: string, signal?: AbortSignal): Promise<ActivitySummary[]> {
  return apiFetch<ActivitySummary[]>(
    `/training_status/activities?search=${encodeURIComponent(search)}`,
    { signal },
  )
}

export function fetchActivityDetail(
  activityId: string,
  signal?: AbortSignal,
): Promise<ActivityDetail> {
  return apiFetch<ActivityDetail>(`/training_status/activities/${activityId}`, { signal })
}

export function fetchLapLabels(activityId: string, signal?: AbortSignal): Promise<LapLabels> {
  return apiFetch<LapLabels>(`/training_status/activities/${activityId}/laps`, { signal })
}

export function fetchSessionDays(signal?: AbortSignal): Promise<SessionDays> {
  return apiFetch<SessionDays>('/training_status/session-days', { signal })
}

/** Replaces the preferred days the caller read; a stale copy is refused with 412. */
export function saveSessionDays(days: SessionDays): Promise<SessionDays> {
  const { version, ...body } = days
  return apiFetch<SessionDays>('/training_status/session-days', {
    method: 'PUT',
    headers: ifMatchHeaders(version),
    body: JSON.stringify(body),
  })
}

export function moveSession(role: SessionRole, day: string): Promise<Move> {
  return apiFetch<Move>('/training_status/moves', {
    method: 'POST',
    body: JSON.stringify({ role, day }),
  })
}

export function cancelMove(moveId: string): Promise<unknown> {
  return apiFetch(`/training_status/moves/${moveId}/cancel`, { method: 'POST' })
}
