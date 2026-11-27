import { storeToRefs } from 'pinia'
import { toValue, type MaybeRefOrGetter } from 'vue'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'

import { useAuthStore } from '@/features/auth/stores/auth'
import type { SessionDays, SessionRole } from '@/features/trainingStatus/types'

import {
  cancelMove,
  endPause,
  fetchSessionDays,
  fetchActivityDetail,
  fetchTrainingStatus,
  saveEffortFlag,
  saveFatigueRating,
  saveRaceFlag,
  saveSessionDays,
  saveSettings,
  moveSession,
  searchRuns,
  startPause,
} from '@/features/trainingStatus/services/trainingStatus'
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

export function useFatigueMutation() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (input: { date: string; rating: number | null }) =>
      saveFatigueRating(input.date, input.rating),
    onSuccess: () => client.invalidateQueries({ queryKey: queryKeys.trainingStatus.all() }),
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

export function useSettingsMutation() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (input: { easy_hr: number | null }) => saveSettings(input),
    onSuccess: () => client.invalidateQueries({ queryKey: queryKeys.trainingStatus.all() }),
  })
}

export function useRaceFlagMutation() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (input: { activityId: string; isRace: boolean | null }) =>
      saveRaceFlag(input.activityId, input.isRace),
    onSuccess: () => client.invalidateQueries({ queryKey: queryKeys.trainingStatus.all() }),
  })
}

export function useEffortFlagMutation() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (input: { activityId: string; ignored: boolean }) =>
      saveEffortFlag(input.activityId, input.ignored),
    onSuccess: () => client.invalidateQueries({ queryKey: queryKeys.trainingStatus.all() }),
  })
}

export function useRunSearchQuery(search: MaybeRefOrGetter<string>) {
  const { isAuthenticated } = storeToRefs(useAuthStore())
  return useQuery({
    queryKey: [...queryKeys.trainingStatus.all(), 'search', search] as const,
    queryFn: ({ signal }) => searchRuns(toValue(search).trim(), signal),
    enabled: () => isAuthenticated.value && toValue(search).trim().length >= 2,
  })
}

export function useActivityDetailQuery(activityId: MaybeRefOrGetter<string>) {
  const { isAuthenticated } = storeToRefs(useAuthStore())
  return useQuery({
    queryKey: [...queryKeys.trainingStatus.all(), 'activity', activityId] as const,
    queryFn: ({ signal }) => fetchActivityDetail(toValue(activityId), signal),
    enabled: isAuthenticated,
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

export function useMoveSessionMutation() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (input: { role: SessionRole; day: string }) => moveSession(input.role, input.day),
    onSuccess: () => client.invalidateQueries({ queryKey: queryKeys.trainingStatus.status() }),
  })
}

export function useCancelMoveMutation() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (moveId: string) => cancelMove(moveId),
    onSuccess: () => client.invalidateQueries({ queryKey: queryKeys.trainingStatus.status() }),
  })
}
