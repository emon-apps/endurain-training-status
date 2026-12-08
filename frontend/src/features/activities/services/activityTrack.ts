import type { Schemas } from '@/types'

import { apiFetch } from '@/services/http'

/** A track the user has run on. */
export type Track = Schemas['TrackRead']
/** What locking an activity on a lane gives. */
export type TrackLockPreview = Schemas['TrackLockPreview']
/** An activity locked on a lane. */
export type TrackLock = Schemas['TrackLockRead']
/** Whether the activity can be locked on a track. */
export type TrackLockEligibility = Schemas['TrackLockEligibility']
/** The track and the lane, for a preview or a lock. */
export type TrackLockInput = Schemas['TrackLockCreate']

/** The user's tracks that the activity passes by, nearest first. */
export async function fetchTracksNear(activityId: string, signal?: AbortSignal): Promise<Track[]> {
  const page = await apiFetch<Schemas['Page_TrackRead_']>(
    `/activity-tracks?near_activity_id=${encodeURIComponent(activityId)}`,
    { signal },
  )
  return page.items
}

/** The lock of an activity, or `null` when it is not locked. */
export function fetchTrackLock(
  activityId: string,
  signal?: AbortSignal,
): Promise<TrackLock | null> {
  return apiFetch<TrackLock | null>(`/activities/${activityId}/track-lock`, { signal })
}

/** Whether the server finds a lap on a track in the activity, and no lock yet. */
export function fetchTrackLockEligibility(
  activityId: string,
  signal?: AbortSignal,
): Promise<TrackLockEligibility> {
  return apiFetch<TrackLockEligibility>(`/activities/${activityId}/track-lock/eligibility`, {
    signal,
  })
}

/** What locking would give, stored nowhere. */
export function previewTrackLock(
  activityId: string,
  input: TrackLockInput,
  signal?: AbortSignal,
): Promise<TrackLockPreview> {
  return apiFetch<TrackLockPreview>(`/activities/${activityId}/track-lock/preview`, {
    method: 'POST',
    body: JSON.stringify(input),
    signal,
  })
}

/** Locks the activity; a new track is learned from it first. */
export function createTrackLock(activityId: string, input: TrackLockInput): Promise<TrackLock> {
  return apiFetch<TrackLock>(`/activities/${activityId}/track-lock`, {
    method: 'POST',
    body: JSON.stringify(input),
  })
}

/** Removes the lock: the activity reads as recorded again. */
export function deleteTrackLock(activityId: string): Promise<unknown> {
  return apiFetch(`/activities/${activityId}/track-lock`, { method: 'DELETE' })
}
