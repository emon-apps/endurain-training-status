import type {
  ActivityDetail,
  ActivitySummary,
  DeclaredLevel,
  DeclaredLevelFields,
  EffortFlagResult,
  FatigueRating,
  Focus,
  FocusChoice,
  Intent,
  LapLabels,
  Move,
  PastWeek,
  Pause,
  RaceFlagResult,
  RaceGoal,
  RaceGoalFields,
  RunSession,
  RunSessionPage,
  SessionDays,
  SessionRole,
  Settings,
  StrengthSettings,
  TrainingStatus,
} from '@/features/trainingStatus/types'
import type { Schemas } from '@/types'

import { runSearchFilters } from '@/features/trainingStatus/utils/runSearch'
import { apiFetch } from '@/services/http'
import { ifMatchHeaders } from '@/services/ifMatch'

export async function fetchTrainingStatus(signal?: AbortSignal): Promise<TrainingStatus> {
  const status = await apiFetch<TrainingStatus>('/training_status', { signal })
  // An older body has no moves or no strength: an older server's, or the app's offline copy.
  if (status.suggestion) {
    status.suggestion.moves ??= []
    status.suggestion.strength ??= { sessions: [] }
  }
  return status
}

export function fetchPastWeek(start: string, signal?: AbortSignal): Promise<PastWeek> {
  return apiFetch<PastWeek>(`/training_status/weeks/${start}`, { signal })
}

/** The sessions run from `start` to `end`, in one page: the 26 weeks the server allows hold fewer than 200. */
export async function fetchRunSessions(
  start: string,
  end: string,
  signal?: AbortSignal,
): Promise<RunSession[]> {
  const params = new URLSearchParams({ start_date: start, end_date: end, num_records: '200' })
  const path = `/training_status/sessions?${params.toString()}`
  const page = await apiFetch<RunSessionPage>(path, { signal })
  return page.items
}

export function fetchFatigueRating(day: string, signal?: AbortSignal): Promise<FatigueRating> {
  return apiFetch<FatigueRating>(`/training_status/fatigue/${day}`, { signal })
}

/** Rates `day`, or clears it with null, against the `version` the caller read; a stale copy is refused with 412. */
export function saveFatigueRating(
  day: string,
  rating: number | null,
  version: number,
): Promise<FatigueRating> {
  return apiFetch<FatigueRating>(`/training_status/fatigue/${day}`, {
    method: 'PUT',
    headers: ifMatchHeaders(version),
    body: JSON.stringify({ rating }),
  })
}

export function startPause(): Promise<Pause> {
  return apiFetch<Pause>('/training_status/pauses', { method: 'POST' })
}

export function endPause(pauseId: string): Promise<unknown> {
  return apiFetch(`/training_status/pauses/${pauseId}/end`, { method: 'POST' })
}

export function fetchSettings(signal?: AbortSignal): Promise<Settings> {
  return apiFetch<Settings>('/training_status/settings', { signal })
}

/** Replaces the settings the caller read at `version`; a stale copy is refused with 412. */
export function saveSettings(
  input: { easy_hr: number | null },
  version: number,
): Promise<Settings> {
  return apiFetch<Settings>('/training_status/settings', {
    method: 'PUT',
    headers: ifMatchHeaders(version),
    body: JSON.stringify(input),
  })
}

/** Flags a run as a race or not, or leaves it to the engine with null, against the `version` of the run read. */
export function saveRaceFlag(
  activityId: string,
  isRace: boolean | null,
  version: number,
): Promise<RaceFlagResult> {
  return apiFetch<RaceFlagResult>(`/training_status/activities/${activityId}/race`, {
    method: 'PUT',
    headers: ifMatchHeaders(version),
    body: JSON.stringify({ is_race: isRace }),
  })
}

/** Keeps a run out of the efforts or takes it back, against the `version` of the run read. */
export function saveEffortFlag(
  activityId: string,
  ignored: boolean,
  version: number,
): Promise<EffortFlagResult> {
  return apiFetch<EffortFlagResult>(`/training_status/activities/${activityId}/effort`, {
    method: 'PUT',
    headers: ifMatchHeaders(version),
    body: JSON.stringify({ ignored }),
  })
}

export async function searchRuns(text: string, signal?: AbortSignal): Promise<ActivitySummary[]> {
  const params = new URLSearchParams({ ...runSearchFilters(text), num_records: '20' })
  const page = await apiFetch<Schemas['Page_ActivitySummary_']>(
    `/training_status/activities?${params.toString()}`,
    { signal },
  )
  return page.items as ActivitySummary[]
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

export async function fetchStrengthSettings(signal?: AbortSignal): Promise<StrengthSettings> {
  const settings = await apiFetch<StrengthSettings>('/training_status/strength-settings', {
    signal,
  })
  // An older body has no switch, as in `fetchTrainingStatus`; the server reads a missing one as on.
  settings.enabled ??= true
  return settings
}

/** Replaces the strength settings the caller read; a stale copy is refused with 412. */
export function saveStrengthSettings(settings: StrengthSettings): Promise<StrengthSettings> {
  const { version, ...body } = settings
  return apiFetch<StrengthSettings>('/training_status/strength-settings', {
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

export function fetchGoal(signal?: AbortSignal): Promise<RaceGoal> {
  return apiFetch<RaceGoal>('/training_status/goal', { signal })
}

/** Replaces the race the caller read at `version`, or removes it with every field null; a stale copy is refused with 412. */
export function saveGoal(goal: RaceGoalFields, version: number): Promise<RaceGoal> {
  return apiFetch<RaceGoal>('/training_status/goal', {
    method: 'PUT',
    headers: ifMatchHeaders(version),
    body: JSON.stringify(goal),
  })
}

export function fetchDeclaredLevel(signal?: AbortSignal): Promise<DeclaredLevel> {
  return apiFetch<DeclaredLevel>('/training_status/declared-level', { signal })
}

/** Replaces the race time and VMA the caller read at `version`, or clears them with every field null; a stale copy is refused with 412. */
export function saveDeclaredLevel(
  level: DeclaredLevelFields,
  version: number,
): Promise<DeclaredLevel> {
  return apiFetch<DeclaredLevel>('/training_status/declared-level', {
    method: 'PUT',
    headers: ifMatchHeaders(version),
    body: JSON.stringify(level),
  })
}

export function fetchIntent(signal?: AbortSignal): Promise<Intent> {
  return apiFetch<Intent>('/training_status/intent', { signal })
}

/** Replaces the state of mind the caller read at `version`; a stale copy is refused with 412. */
export function saveIntent(intent: Intent['intent'], version: number): Promise<Intent> {
  return apiFetch<Intent>('/training_status/intent', {
    method: 'PUT',
    headers: ifMatchHeaders(version),
    body: JSON.stringify({ intent }),
  })
}

export function fetchFocus(signal?: AbortSignal): Promise<Focus> {
  return apiFetch<Focus>('/training_status/focus', { signal })
}

/** Replaces the quality the caller read at `version`, or ends it with both fields null; a stale copy is refused with 412. */
export function saveFocus(choice: FocusChoice, version: number): Promise<Focus> {
  return apiFetch<Focus>('/training_status/focus', {
    method: 'PUT',
    headers: ifMatchHeaders(version),
    body: JSON.stringify({ quality: choice.quality, weeks: choice.weeks }),
  })
}

/** The runs and strength sessions left from today to Sunday, as an iCalendar file; 404 when none is left. */
export function downloadWeekCalendar(): Promise<Blob> {
  return apiFetch<Blob>('/training_status/week/calendar', { responseType: 'blob' })
}
