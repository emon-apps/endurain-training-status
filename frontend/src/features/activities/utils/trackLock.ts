import type { TrackLock } from '../services/activityTrack'
import type { ActivityLap, ActivityStream, ActivityStreamType, StreamWaypoint } from '../types'

import { toEpochSeconds } from './streams'

type LaidPoint = TrackLock['points'][number]

/** The value a stream takes from a position laid on the lane; streams the lock does not change are absent. */
const LAID_VALUE: Partial<Record<ActivityStreamType, (point: LaidPoint) => StreamWaypoint>> = {
  map: (point) => ({ lat: point.lat, lon: point.lon }),
  speed: (point) => ({ vel: point.speed_ms }),
  pace: (point) => ({ pace: point.speed_ms > 0 ? 1 / point.speed_ms : 0 }),
}

/**
 * The streams with the part run on the track laid on its lane: the map, the speed and the pace of that part come
 * from the lock, everything else stays as recorded.
 *
 * @param streams - The activity's streams.
 * @param lock - The activity's track lock.
 * @param activityStart - The activity start, for streams timed in seconds from it.
 * @returns The streams as read on the lane.
 */
export function streamsOnTrack(
  streams: ActivityStream[],
  lock: TrackLock,
  activityStart: string | null,
): ActivityStream[] {
  const first = toEpochSeconds(lock.started_at)
  const last = toEpochSeconds(lock.ended_at)
  const origin = toEpochSeconds(activityStart)
  return streams.map((stream) => {
    const laid = LAID_VALUE[stream.streamType]
    if (!laid) {
      return stream
    }
    const inSeconds = stream.waypoints.some((waypoint) => typeof waypoint.time === 'number')
    const at = (waypoint: StreamWaypoint): number =>
      typeof waypoint.time === 'number' ? origin + waypoint.time : toEpochSeconds(waypoint.time)
    const part = lock.points.map((point) => {
      const seconds = toEpochSeconds(point.time)
      // streams carry UTC times without an offset, or seconds from the start
      const time = inSeconds
        ? seconds - origin
        : new Date(seconds * 1000).toISOString().slice(0, 19)
      return { time, ...laid(point) }
    })
    return {
      ...stream,
      waypoints: [
        ...stream.waypoints.filter((waypoint) => at(waypoint) < first),
        ...part,
        ...stream.waypoints.filter((waypoint) => at(waypoint) > last),
      ],
    }
  })
}

/**
 * The laps with the distance and the pace of those run on the track measured on the lane.
 *
 * @param laps - The activity's laps.
 * @param lock - The activity's track lock.
 * @returns The laps as read on the lane.
 */
export function lapsOnTrack(laps: ActivityLap[], lock: TrackLock): ActivityLap[] {
  const distances = new Map(lock.laps.map((lap) => [lap.lap_id, lap.distance_m]))
  return laps.map((lap) => {
    const distance = distances.get(lap.id)
    const seconds = lap.totalTimerTime ?? lap.totalElapsedTime
    if (distance === undefined || !seconds) {
      return lap
    }
    const speed = distance / seconds
    return {
      ...lap,
      totalDistance: distance,
      enhancedAvgSpeed: speed,
      enhancedAvgPace: speed > 0 ? 1 / speed : null,
    }
  })
}
