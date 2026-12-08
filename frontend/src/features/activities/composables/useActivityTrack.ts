import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, toValue, type MaybeRefOrGetter } from 'vue'

import { queryKeys } from '@/services/queryKeys'

import {
  createTrackLock,
  deleteTrackLock,
  fetchTrackLock,
  fetchTrackLockEligibility,
  fetchTracksNear,
  previewTrackLock,
  type TrackLockInput,
} from '../services/activityTrack'

/** The lock of an activity the viewer owns; `null` when it is not locked. */
export function useTrackLockQuery(
  activityId: MaybeRefOrGetter<string | null>,
  enabled: MaybeRefOrGetter<boolean>,
) {
  return useQuery({
    queryKey: computed(() => queryKeys.activities.trackLock(toValue(activityId) ?? '')),
    queryFn: ({ signal }) => fetchTrackLock(toValue(activityId) ?? '', signal),
    enabled: () => !!toValue(activityId) && toValue(enabled),
  })
}

/** Whether the activity can be locked on a track. */
export function useTrackLockEligibilityQuery(
  activityId: MaybeRefOrGetter<string | null>,
  enabled: MaybeRefOrGetter<boolean>,
) {
  return useQuery({
    queryKey: computed(() => queryKeys.activities.trackLockEligibility(toValue(activityId) ?? '')),
    queryFn: ({ signal }) => fetchTrackLockEligibility(toValue(activityId) ?? '', signal),
    enabled: () => !!toValue(activityId) && toValue(enabled),
  })
}

/** The viewer's tracks the activity passes by, nearest first. */
export function useTracksNearQuery(
  activityId: MaybeRefOrGetter<string>,
  enabled: MaybeRefOrGetter<boolean>,
) {
  return useQuery({
    queryKey: computed(() => queryKeys.activities.tracksNear(toValue(activityId))),
    queryFn: ({ signal }) => fetchTracksNear(toValue(activityId), signal),
    enabled: () => toValue(enabled),
  })
}

/** What locking would give, for the track and lane chosen; refetched when either changes. */
export function useTrackLockPreviewQuery(
  activityId: MaybeRefOrGetter<string>,
  input: MaybeRefOrGetter<TrackLockInput | null>,
) {
  return useQuery({
    queryKey: computed(() =>
      queryKeys.activities.trackLockPreview(toValue(activityId), toValue(input)),
    ),
    queryFn: ({ signal }) => {
      const body = toValue(input)
      if (!body) {
        throw new Error('No track chosen')
      }
      return previewTrackLock(toValue(activityId), body, signal)
    },
    enabled: () => toValue(input) !== null,
    retry: false,
  })
}

/** Locking or unlocking changes what the activity page and the training status read. */
function useTrackLockInvalidation(activityId: MaybeRefOrGetter<string>) {
  const client = useQueryClient()
  return () => {
    void client.invalidateQueries({ queryKey: queryKeys.activities.trackLock(toValue(activityId)) })
    void client.invalidateQueries({
      queryKey: queryKeys.activities.tracksNear(toValue(activityId)),
    })
    void client.invalidateQueries({ queryKey: queryKeys.trainingStatus.all() })
  }
}

/** Locks the activity on a lane. */
export function useCreateTrackLockMutation(activityId: MaybeRefOrGetter<string>) {
  const invalidate = useTrackLockInvalidation(activityId)
  return useMutation({
    mutationFn: (input: TrackLockInput) => createTrackLock(toValue(activityId), input),
    onSettled: invalidate,
  })
}

/** Removes the activity's lock. */
export function useDeleteTrackLockMutation(activityId: MaybeRefOrGetter<string>) {
  const invalidate = useTrackLockInvalidation(activityId)
  return useMutation({
    mutationFn: () => deleteTrackLock(toValue(activityId)),
    onSettled: invalidate,
  })
}
