import type { RaceKey, TrainingStatus } from '@/features/trainingStatus/types'

const RACES: RaceKey[] = ['5k', '10k', 'half', 'marathon']
const HELD_MINUTES = ['30', '60'] as const

/** Whether nothing places the level yet. A body from a server older than the field has a level. */
export function levelUnknown(data: TrainingStatus): boolean {
  return data.predictions?.level_known === false
}

/** The predicted time of each race distance; none while the level is not known. */
export function knownRaces(data: TrainingStatus) {
  if (levelUnknown(data)) return []
  return RACES.flatMap((race) => {
    const { seconds, low, high, pace } = data.predictions!.races[race]
    if (seconds === null || low === null || high === null || pace === null) return []
    return [{ race, seconds, low, high, pace }]
  })
}

/** The paces held for 30 and for 60 minutes; none while the level is not known. */
export function knownHeldPaces(data: TrainingStatus) {
  if (levelUnknown(data)) return []
  return HELD_MINUTES.flatMap((minutes) => {
    const { pace, pace_low, pace_high, hr } = data.fitness!.thresholds[minutes]
    if (pace === null || pace_low === null || pace_high === null || hr === null) return []
    return [{ minutes, pace, pace_low, pace_high, hr }]
  })
}
