import {
  Activity,
  BedDouble,
  CalendarDays,
  Gauge,
  LayoutDashboard,
  ShieldCheck,
  Timer,
  TrendingUp,
} from '@lucide/vue'
import type { LucideIcon } from '@lucide/vue'

export interface TrainingStatusZone {
  name: string
  labelKey: string
  icon: LucideIcon
}

export const TRAINING_STATUS_ZONES: readonly TrainingStatusZone[] = [
  {
    name: 'training-status-overview',
    labelKey: 'trainingStatus.nav.overview',
    icon: LayoutDashboard,
  },
  { name: 'training-status-load', labelKey: 'trainingStatus.nav.load', icon: Activity },
  { name: 'training-status-predictions', labelKey: 'trainingStatus.nav.predictions', icon: Timer },
  { name: 'training-status-fitness', labelKey: 'trainingStatus.nav.fitness', icon: TrendingUp },
  { name: 'training-status-recovery', labelKey: 'trainingStatus.nav.recovery', icon: BedDouble },
  { name: 'training-status-data', labelKey: 'trainingStatus.nav.data', icon: ShieldCheck },
]

export const TRAINING_STATUS_ICON = Gauge

// Pages outside the section list: the week names itself, the others the section that links to them.
const WEEK_PAGE: TrainingStatusZone = {
  name: 'training-status-week',
  labelKey: 'trainingStatus.week.title',
  icon: CalendarDays,
}
const PARENT_ZONE: Record<string, string> = {
  'training-status-session': 'training-status-overview',
  'training-status-strength': 'training-status-overview',
  'training-status-activity': 'training-status-data',
}

/** The page the small-screen menu names and marks for a route, or `null` outside the module. */
export function trainingStatusPageFor(routeName: unknown): TrainingStatusZone | null {
  if (routeName === 'training-status-week') return WEEK_PAGE
  const name = typeof routeName === 'string' ? (PARENT_ZONE[routeName] ?? routeName) : null
  return TRAINING_STATUS_ZONES.find((zone) => zone.name === name) ?? null
}
