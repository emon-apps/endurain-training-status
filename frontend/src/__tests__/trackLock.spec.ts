import { describe, expect, it } from 'vitest'

import type { TrackLock } from '@/features/activities/services/activityTrack'
import type { ActivityLap, ActivityStream } from '@/features/activities/types'

import { lapsOnTrack, streamsOnTrack } from '@/features/activities/utils/trackLock'

const LAP_ID = '00000000-0000-4000-8000-0000000000b1'

const lock: TrackLock = {
  id: '00000000-0000-4000-8000-0000000000c1',
  activity_id: '00000000-0000-4000-8000-000000000001',
  created_at: '2026-10-09T11:00:00Z',
  track: { id: '00000000-0000-4000-8000-0000000000a1', name: 'Orsay', lap_m: 333.3 },
  lane: 4,
  started_at: '2026-10-09T10:00:02Z',
  ended_at: '2026-10-09T10:00:03Z',
  distance_m: 8,
  gps_distance_m: 9,
  total_distance_m: 19,
  lap_seconds: [],
  laps: [{ lap_id: LAP_ID, distance_m: 360 }],
  points: [
    { time: '2026-10-09T10:00:02Z', lat: 48.7, lon: 2.2, speed_ms: 4 },
    { time: '2026-10-09T10:00:03Z', lat: 48.70001, lon: 2.2, speed_ms: 5 },
  ],
}

function stream(streamType: ActivityStream['streamType'], key: string): ActivityStream {
  return {
    id: streamType,
    streamType,
    hrZones: null,
    waypoints: [0, 1, 2, 3, 4].map((s) => ({ time: `2026-10-09T10:00:0${s}`, [key]: s })),
  }
}

describe('streamsOnTrack', () => {
  it('takes the map, speed and pace of the track part from the lock', () => {
    const [map, speed, pace] = streamsOnTrack(
      [stream('map', 'lat'), stream('speed', 'vel'), stream('pace', 'pace')],
      lock,
      '2026-10-09T10:00:00Z',
    )
    expect(map?.waypoints.map((w) => w.lat)).toEqual([0, 1, 48.7, 48.70001, 4])
    expect(speed?.waypoints.map((w) => w.vel)).toEqual([0, 1, 4, 5, 4])
    expect(pace?.waypoints[2]).toEqual({ time: '2026-10-09T10:00:02', pace: 0.25 })
  })

  it('leaves the heart rate as recorded', () => {
    const hr = stream('heart_rate', 'hr')
    expect(streamsOnTrack([hr], lock, null)[0]).toBe(hr)
  })

  it('keeps streams timed in seconds from the start in seconds', () => {
    const map: ActivityStream = {
      id: 'map',
      streamType: 'map',
      hrZones: null,
      waypoints: [0, 1, 2, 3, 4].map((s) => ({ time: s, lat: s, lon: s })),
    }
    const [laid] = streamsOnTrack([map], lock, '2026-10-09T10:00:00Z')
    expect(laid?.waypoints.map((w) => w.time)).toEqual([0, 1, 2, 3, 4])
  })
})

function makeLap(id: string, totalDistance: number, seconds: number): ActivityLap {
  return {
    id,
    startTime: null,
    totalDistance,
    totalElapsedTime: seconds,
    totalTimerTime: seconds,
    enhancedAvgPace: seconds / totalDistance,
    enhancedAvgSpeed: totalDistance / seconds,
    totalAscent: null,
    avgHeartRate: null,
    maxHeartRate: null,
    avgCadence: null,
    totalCycles: null,
    intensity: null,
  }
}

describe('lapsOnTrack', () => {
  it('measures a lap on the track on the lane, and its pace with it', () => {
    const lap = makeLap(LAP_ID, 370, 90)
    const other = makeLap('other', 1000, 300)
    const [onTrack, away] = lapsOnTrack([lap, other], lock)
    expect(onTrack?.totalDistance).toBe(360)
    expect(onTrack?.enhancedAvgSpeed).toBeCloseTo(4)
    expect(onTrack?.enhancedAvgPace).toBeCloseTo(0.25)
    expect(away).toBe(other)
  })
})
