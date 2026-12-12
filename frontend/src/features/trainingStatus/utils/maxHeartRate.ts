import type { Athlete } from '@/features/trainingStatus/types'

import { maxHeartRateValidator } from '@/features/users/utils/userFieldOptions'
import { toNumberOrNull } from '@/utils/number'

/** The anchor of the max heart rate card on the settings page. */
export const MAX_HEART_RATE_ANCHOR = 'hr-max'

/**
 * The max heart rate the status takes and where it comes from, as far as the profile read allows.
 *
 * The status is recomputed some seconds after a profile write: until then it may still name the
 * profile for a value the profile no longer holds, or the age for a value just entered.
 *
 * @param athlete - The athlete block of the status.
 * @param entered - The max heart rate the profile holds, or `null`.
 * @returns The source and the value in bpm, or `null` while the status has not caught up.
 */
export function maxHeartRateTaken(
  athlete: Athlete,
  entered: number | null,
): { source: Athlete['hr_max_source']; hr: number } | null {
  if (entered !== null) return { source: 'profile', hr: entered }
  if (athlete.hr_max_source === 'profile') return null
  return { source: athlete.hr_max_source, hr: Math.round(athlete.hr_max) }
}

/**
 * The chest strap reading to offer in place of the max heart rate taken, or `null`.
 *
 * Offered only while the status agrees with the profile read: right after a write it still flags
 * the value just replaced, and a second tap would write again.
 *
 * @param athlete - The athlete block of the status.
 * @param entered - The max heart rate the profile holds, or `null`.
 * @returns The reading in bpm, as the status serves it, or `null`.
 */
export function maxHeartRateOffer(athlete: Athlete, entered: number | null): number | null {
  if (!athlete.hr_max_exceeded) return null
  const read = maxHeartRateTaken(athlete, entered)
  if (read?.source !== athlete.hr_max_source || read.hr !== Math.round(athlete.hr_max)) return null
  return athlete.hr_max_observed
}

/**
 * Why a max heart rate field cannot be saved, or `null` when it can (an empty field included).
 *
 * @param value - The field value, as `v-model.number` gives it.
 * @param field - The number input, read for `validity.badInput`.
 * @param message - The message to give for any defect.
 * @returns The message, or `null`.
 */
export function maxHeartRateError(
  value: number | string,
  field: HTMLInputElement | null,
  message: string,
): string | null {
  const hr = toNumberOrNull(value)
  // A number field holding text reads as empty: only `badInput` tells it from a field left blank.
  if (field?.validity.badInput || (hr !== null && !Number.isInteger(hr))) return message
  return maxHeartRateValidator(message)(value)
}
