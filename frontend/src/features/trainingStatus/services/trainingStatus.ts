import type {
  ActivityDetail,
  ActivitySummary,
  LapLabels,
  Pause,
  TrainingStatus,
} from '@/features/trainingStatus/types'

import { apiFetch } from '@/services/http'

export function fetchTrainingStatus(signal?: AbortSignal): Promise<TrainingStatus> {
  return apiFetch<TrainingStatus>('/training_status', { signal })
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
