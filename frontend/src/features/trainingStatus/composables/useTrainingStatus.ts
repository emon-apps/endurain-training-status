import { storeToRefs } from 'pinia'
import { computed, toValue, type MaybeRefOrGetter, type Ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useIsMutating, useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'

import { useAuthStore } from '@/features/auth/stores/auth'
import type {
  DeclaredLevelFields,
  FocusChoice,
  Intent,
  RaceGoalFields,
  SessionDays,
  SessionRole,
  StrengthSettings,
} from '@/features/trainingStatus/types'

import {
  cancelMove,
  downloadWeekCalendar,
  endPause,
  fetchDeclaredLevel,
  fetchFatigueRating,
  fetchFocus,
  fetchGoal,
  fetchIntent,
  fetchSessionDays,
  fetchSettings,
  fetchStrengthSettings,
  fetchActivityDetail,
  fetchPastWeek,
  fetchRunSessions,
  fetchTrainingStatus,
  saveDeclaredLevel,
  saveEffortFlag,
  saveFatigueRating,
  saveFocus,
  saveGoal,
  saveIntent,
  saveRaceFlag,
  saveSessionDays,
  saveSettings,
  saveStrengthSettings,
  moveSession,
  searchRuns,
  startPause,
} from '@/features/trainingStatus/services/trainingStatus'
import { useToasts } from '@/composables/useToasts'
import { isStaleWrite } from '@/services/ifMatch'
import { queryKeys } from '@/services/queryKeys'

const POLL_WHILE_ANALYSING_MS = 5000

export function useTrainingStatusQuery() {
  const { isAuthenticated } = storeToRefs(useAuthStore())

  return useQuery({
    queryKey: queryKeys.trainingStatus.status(),
    queryFn: ({ signal }) => fetchTrainingStatus(signal),
    enabled: isAuthenticated,
    staleTime: 60_000,
    // Activities are analysed in the background, so keep asking until none is left.
    refetchInterval: (query) =>
      (query.state.data?.activities_pending ?? 0) > 0 ? POLL_WHILE_ANALYSING_MS : false,
  })
}

/**
 * The week as a calendar file; the caller saves it. A refusal reads the status again: a 404 means the page shows
 * a session left that is no longer left, recorded on another device since, and the button then goes.
 */
export function useDownloadWeekCalendarMutation() {
  const client = useQueryClient()
  return useMutation<Blob, Error, void>({
    mutationFn: () => downloadWeekCalendar(),
    onError: () => client.invalidateQueries({ queryKey: queryKeys.trainingStatus.status() }),
  })
}

/** A week before this one, read only while `start` names one. */
export function usePastWeekQuery(start: MaybeRefOrGetter<string | null>) {
  const { isAuthenticated } = storeToRefs(useAuthStore())
  return useQuery({
    queryKey: computed(() => queryKeys.trainingStatus.pastWeek(toValue(start))),
    queryFn: ({ queryKey, signal }) => fetchPastWeek(String(queryKey[3]), signal),
    enabled: () => isAuthenticated.value && toValue(start) !== null,
  })
}

/** The sessions run from `start` to `end` of `days`, both included. */
export function useRunSessionsQuery(days: MaybeRefOrGetter<{ start: string; end: string }>) {
  const { isAuthenticated } = storeToRefs(useAuthStore())
  return useQuery({
    queryKey: computed(() => {
      const { start, end } = toValue(days)
      return queryKeys.trainingStatus.sessions(start, end)
    }),
    queryFn: ({ queryKey, signal }) =>
      fetchRunSessions(String(queryKey[3]), String(queryKey[4]), signal),
    enabled: isAuthenticated,
  })
}

export function useFatigueQuery(day: Ref<string>) {
  const { isAuthenticated } = storeToRefs(useAuthStore())
  return useQuery({
    queryKey: [...queryKeys.trainingStatus.all(), 'fatigue', day] as const,
    queryFn: ({ signal }) => fetchFatigueRating(day.value, signal),
    enabled: isAuthenticated,
  })
}

/**
 * Rates a day at the version read. Saved, the day is read again rather than set from the answer, so that the
 * app's offline copy carries the new version; refused with 412, another device rated first and the day is read
 * again with the status. The mutation settles once they are read: the next rating goes out at the new version.
 */
export function useFatigueMutation() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (input: { day: string; rating: number | null; version: number }) =>
      saveFatigueRating(input.day, input.rating, input.version),
    onSettled: () => client.invalidateQueries({ queryKey: queryKeys.trainingStatus.all() }),
  })
}

export function useStartPauseMutation() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => startPause(),
    onSuccess: () => client.invalidateQueries({ queryKey: queryKeys.trainingStatus.all() }),
  })
}

export function useEndPauseMutation() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (pauseId: string) => endPause(pauseId),
    onSuccess: () => client.invalidateQueries({ queryKey: queryKeys.trainingStatus.all() }),
  })
}

export function useSettingsQuery() {
  const { isAuthenticated } = storeToRefs(useAuthStore())
  return useQuery({
    queryKey: queryKeys.trainingStatus.settings(),
    queryFn: ({ signal }) => fetchSettings(signal),
    enabled: isAuthenticated,
  })
}

/**
 * Saves the settings at the version read. The answer carries the new version, so the next change is made
 * against it; a 412 means another device saved first, and the settings are read again.
 */
export function useSettingsMutation() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (input: { easy_hr: number | null; version: number }) =>
      saveSettings({ easy_hr: input.easy_hr }, input.version),
    onSuccess: (saved) => {
      client.setQueryData(queryKeys.trainingStatus.settings(), saved)
      // Not the setting just answered: refetched now, the app's offline copy would postdate the write and
      // answer the re-read after a 412 itself.
      void client.invalidateQueries({
        queryKey: queryKeys.trainingStatus.all(),
        predicate: (query) => query.queryKey[1] !== 'settings',
      })
    },
    onError: () => client.invalidateQueries({ queryKey: queryKeys.trainingStatus.settings() }),
  })
}

/**
 * What a flag of a run does once answered. The race and effort flags of a run share its version, so the mutation
 * settles only once the run is read again, saved or refused with 412: the next flag of the same run, either one,
 * goes out at the new version. A 412 means another device flagged the run first.
 */
function useRunFlagSettled() {
  const client = useQueryClient()
  const toasts = useToasts()
  const { t } = useI18n()
  return {
    onError: (error: unknown) => {
      if (isStaleWrite(error)) toasts.error(t('app.staleError'))
    },
    onSettled: () => client.invalidateQueries({ queryKey: queryKeys.trainingStatus.all() }),
  }
}

export function useRaceFlagMutation() {
  return useMutation({
    mutationFn: (input: { activityId: string; isRace: boolean | null; version: number }) =>
      saveRaceFlag(input.activityId, input.isRace, input.version),
    ...useRunFlagSettled(),
  })
}

export function useEffortFlagMutation() {
  return useMutation({
    mutationFn: (input: { activityId: string; ignored: boolean; version: number }) =>
      saveEffortFlag(input.activityId, input.ignored, input.version),
    ...useRunFlagSettled(),
  })
}

export function useRunSearchQuery(search: MaybeRefOrGetter<string>) {
  const { isAuthenticated } = storeToRefs(useAuthStore())
  return useQuery({
    queryKey: [...queryKeys.trainingStatus.all(), 'search', search] as const,
    queryFn: ({ signal }) => searchRuns(toValue(search), signal),
    enabled: () => isAuthenticated.value && toValue(search).trim().length >= 2,
  })
}

export function useActivityDetailQuery(
  activityId: MaybeRefOrGetter<string>,
  enabled: MaybeRefOrGetter<boolean> = true,
) {
  const { isAuthenticated } = storeToRefs(useAuthStore())
  return useQuery({
    queryKey: [...queryKeys.trainingStatus.all(), 'activity', activityId] as const,
    queryFn: ({ signal }) => fetchActivityDetail(toValue(activityId), signal),
    enabled: () => isAuthenticated.value && toValue(enabled),
  })
}

export function useSessionDaysQuery() {
  const { isAuthenticated } = storeToRefs(useAuthStore())
  return useQuery({
    queryKey: queryKeys.trainingStatus.sessionDays(),
    queryFn: ({ signal }) => fetchSessionDays(signal),
    enabled: isAuthenticated,
  })
}

/**
 * Saves the preferred days. The answer carries the new version, so the next change is made against it;
 * a 412 means another device saved first, and the days are read again.
 */
export function useSessionDaysMutation() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (days: SessionDays) => saveSessionDays(days),
    onSuccess: (saved) => {
      client.setQueryData(queryKeys.trainingStatus.sessionDays(), saved)
      void client.invalidateQueries({ queryKey: queryKeys.trainingStatus.status() })
    },
    onError: () => client.invalidateQueries({ queryKey: queryKeys.trainingStatus.sessionDays() }),
  })
}

export function useStrengthSettingsQuery() {
  const { isAuthenticated } = storeToRefs(useAuthStore())
  return useQuery({
    queryKey: queryKeys.trainingStatus.strengthSettings(),
    queryFn: ({ signal }) => fetchStrengthSettings(signal),
    enabled: isAuthenticated,
  })
}

/**
 * Saves the strength settings. The answer carries the new version, so the next change is made against it;
 * a 412 means another device saved first, and the settings are read again.
 */
export function useStrengthSettingsMutation() {
  const client = useQueryClient()
  const key = queryKeys.trainingStatus.strengthSettings()
  return useMutation({
    mutationFn: (settings: StrengthSettings) => saveStrengthSettings(settings),
    onSuccess: (saved) => {
      client.setQueryData(key, saved)
      void client.invalidateQueries({ queryKey: queryKeys.trainingStatus.status() })
    },
    onError: () => client.invalidateQueries({ queryKey: key }),
  })
}

export function useMoveSessionMutation() {
  const client = useQueryClient()
  return useMutation({
    mutationKey: queryKeys.trainingStatus.moves(),
    mutationFn: (input: { role: SessionRole; day: string }) => moveSession(input.role, input.day),
    onSuccess: () => client.invalidateQueries({ queryKey: queryKeys.trainingStatus.status() }),
    // A refusal means the days offered were out of date. The reread is not awaited, so the refusal
    // is told at once and not after a read that may wait on the network.
    onError: () => void client.invalidateQueries({ queryKey: queryKeys.trainingStatus.status() }),
  })
}

export function useCancelMoveMutation() {
  const client = useQueryClient()
  return useMutation({
    mutationKey: queryKeys.trainingStatus.moves(),
    mutationFn: (moveId: string) => cancelMove(moveId),
    onSuccess: () => client.invalidateQueries({ queryKey: queryKeys.trainingStatus.status() }),
  })
}

/** Whether a move or its cancel is on its way, whichever menu or row sent it. */
export function useMovePending() {
  const count = useIsMutating({ mutationKey: queryKeys.trainingStatus.moves() })
  return computed(() => count.value > 0)
}

export function useGoalQuery() {
  const { isAuthenticated } = storeToRefs(useAuthStore())
  return useQuery({
    queryKey: queryKeys.trainingStatus.goal(),
    queryFn: ({ signal }) => fetchGoal(signal),
    enabled: isAuthenticated,
  })
}

/**
 * Saves or removes the race at the version read. The answer carries the new version, and every other query
 * of the module is read again: the race moves the whole plan. A 412 means another device changed the race
 * first, and it is read again.
 */
export function useGoalMutation() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (input: { goal: RaceGoalFields; version: number }) =>
      saveGoal(input.goal, input.version),
    onSuccess: (saved) => {
      client.setQueryData(queryKeys.trainingStatus.goal(), saved)
      // Not the race just answered, for the reason given in `useSettingsMutation`.
      void client.invalidateQueries({
        queryKey: queryKeys.trainingStatus.all(),
        predicate: (query) => query.queryKey[1] !== 'goal',
      })
    },
    onError: (error) => {
      if (isStaleWrite(error))
        void client.invalidateQueries({ queryKey: queryKeys.trainingStatus.goal() })
    },
  })
}

export function useDeclaredLevelQuery() {
  const { isAuthenticated } = storeToRefs(useAuthStore())
  return useQuery({
    queryKey: queryKeys.trainingStatus.declaredLevel(),
    queryFn: ({ signal }) => fetchDeclaredLevel(signal),
    enabled: isAuthenticated,
  })
}

/** Saves or clears the declared level at the version read; the level moves the paces and the predictions. */
export function useDeclaredLevelMutation() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (input: { level: DeclaredLevelFields; version: number }) =>
      saveDeclaredLevel(input.level, input.version),
    onSuccess: (saved) => {
      client.setQueryData(queryKeys.trainingStatus.declaredLevel(), saved)
      // Not the level just answered, for the reason given in `useSettingsMutation`.
      void client.invalidateQueries({
        queryKey: queryKeys.trainingStatus.all(),
        predicate: (query) => query.queryKey[1] !== 'declaredLevel',
      })
    },
    onError: (error) => {
      if (isStaleWrite(error))
        void client.invalidateQueries({ queryKey: queryKeys.trainingStatus.declaredLevel() })
    },
  })
}

export function useIntentQuery() {
  const { isAuthenticated } = storeToRefs(useAuthStore())
  return useQuery({
    queryKey: queryKeys.trainingStatus.intent(),
    queryFn: ({ signal }) => fetchIntent(signal),
    enabled: isAuthenticated,
  })
}

/**
 * Saves the state of mind at the version read. The answer carries the new version, and every other query of the
 * module is read again: the state of mind moves the week's target. On any failure it is read again, so the
 * buttons show what the server holds.
 */
export function useIntentMutation() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (input: { intent: Intent['intent']; version: number }) =>
      saveIntent(input.intent, input.version),
    onSuccess: (saved) => {
      client.setQueryData(queryKeys.trainingStatus.intent(), saved)
      // Not the state of mind just answered, for the reason given in `useSettingsMutation`.
      void client.invalidateQueries({
        queryKey: queryKeys.trainingStatus.all(),
        predicate: (query) => query.queryKey[1] !== 'intent',
      })
    },
    onError: () => client.invalidateQueries({ queryKey: queryKeys.trainingStatus.intent() }),
  })
}

export function useFocusQuery() {
  const { isAuthenticated } = storeToRefs(useAuthStore())
  return useQuery({
    queryKey: queryKeys.trainingStatus.focus(),
    queryFn: ({ signal }) => fetchFocus(signal),
    enabled: isAuthenticated,
  })
}

/**
 * Saves the quality at the version read, or ends it. The answer carries the new version, and every other query of
 * the module is read again: the quality sets the sessions of its weeks. On any failure the quality is read again.
 */
export function useFocusMutation() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (input: { choice: FocusChoice; version: number }) =>
      saveFocus(input.choice, input.version),
    onSuccess: (saved) => {
      client.setQueryData(queryKeys.trainingStatus.focus(), saved)
      // Not the quality just answered, for the reason given in `useSettingsMutation`.
      void client.invalidateQueries({
        queryKey: queryKeys.trainingStatus.all(),
        predicate: (query) => query.queryKey[1] !== 'focus',
      })
    },
    onError: () => client.invalidateQueries({ queryKey: queryKeys.trainingStatus.focus() }),
  })
}
