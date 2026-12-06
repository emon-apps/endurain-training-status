import type { Balance } from '@/features/trainingStatus/types'

type Translate = (key: string, named: Record<string, unknown>) => string

/** The anchor of the first threshold card on the settings page, which the load page links to. */
export const EASY_THRESHOLD_ANCHOR = 'easy-hr'

/** Where the first threshold of the balance comes from: entered, ignored, or the default. */
export function easyThresholdNote(balance: Balance, t: Translate): string {
  const { easy_hr: hr, easy_hr_entered: entered, easy_hr_given: given } = balance
  if (entered) return t('trainingStatus.balance.easy.entered', { hr: Math.round(hr) })
  if (given !== null) return t('trainingStatus.balance.easy.ignored', { hr: given })
  return t('trainingStatus.balance.easy.default', { hr: Math.round(hr) })
}
