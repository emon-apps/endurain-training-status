import {
  Activity,
  BedDouble,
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
