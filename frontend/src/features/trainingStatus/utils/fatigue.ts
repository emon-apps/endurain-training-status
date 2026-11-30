import type { FatigueRating } from '@/features/trainingStatus/types'

import { rowVersion } from '@/services/ifMatch'

/**
 * What a tap on a fatigue rating sends for `day`: a tap on the rating the day already has clears it. That
 * rating and the version come from one copy, the day's read when it is the one of `day`, else the rating the
 * status shows at version 0; a toggle decided on another copy than the `If-Match` would clear a rating given
 * elsewhere and never seen here.
 */
export function fatigueTap(
  tapped: number,
  day: string,
  read: FatigueRating | undefined,
  shown: number | null,
): { rating: number | null; version: number } {
  const current = read?.date === day ? read : { rating: shown, version: 0 }
  return { rating: current.rating === tapped ? null : tapped, version: rowVersion(current.version) }
}
