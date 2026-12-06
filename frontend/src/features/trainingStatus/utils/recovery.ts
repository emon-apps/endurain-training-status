import type { TrainingStatus } from '@/features/trainingStatus/types'

type Translate = (key: string, plural?: number) => string

/** The short recovery verdict, the same on every screen; `null` without a night to read. */
export function recoverySummary(
  recovery: Pick<NonNullable<TrainingStatus['recovery']>, 'unusual' | 'tracked'>,
  t: Translate,
): string | null {
  if (recovery.tracked === 0) return null
  return recovery.unusual.length === 0
    ? t('trainingStatus.recovery.allNormal')
    : t('trainingStatus.recovery.someOff', recovery.unusual.length)
}
