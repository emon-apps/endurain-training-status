import type { DataFlag } from '@/features/trainingStatus/types'

import { formatShortDuration } from '@/features/trainingStatus/utils/format'

type Translate = (key: string, named: Record<string, unknown>) => string

/** One label per data fault the engine found worth showing, the same on every screen. */
export function flagLabels(flags: DataFlag[], t: Translate): string[] {
  return flags.map((flag) =>
    t(`trainingStatus.data.flags.${flag.channel}.${flag.name}`, {
      time: formatShortDuration(flag.seconds),
    }),
  )
}
