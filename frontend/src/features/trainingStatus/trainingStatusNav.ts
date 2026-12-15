import {
  Activity,
  CalendarDays,
  ChartColumn,
  Gauge,
  LayoutDashboard,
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
  { name: 'training-status-week', labelKey: 'trainingStatus.nav.week', icon: CalendarDays },
  { name: 'training-status-planning', labelKey: 'trainingStatus.nav.planning', icon: ChartColumn },
  { name: 'training-status-load', labelKey: 'trainingStatus.nav.load', icon: Activity },
  { name: 'training-status-predictions', labelKey: 'trainingStatus.nav.predictions', icon: Timer },
  { name: 'training-status-fitness', labelKey: 'trainingStatus.nav.fitness', icon: TrendingUp },
]

export const TRAINING_STATUS_ICON = Gauge

// Pages without a tab, and the tab marked when one is the first page opened.
const FALLBACK_TAB: Record<string, string> = {
  'training-status-session': 'training-status-overview',
  'training-status-strength': 'training-status-week',
  'training-status-settings': 'training-status-week',
  'training-status-activity': 'training-status-load',
  'training-status-data': 'training-status-fitness',
}

/**
 * The tab marked for a route: its own, or for a page without a tab the tab it was opened from, or
 * its fallback when it was opened first; `null` outside the module.
 */
export function trainingStatusTabFor(
  routeName: unknown,
  openedFrom: string | null,
): TrainingStatusZone | null {
  const fallback = typeof routeName === 'string' ? FALLBACK_TAB[routeName] : undefined
  const name = fallback ? (openedFrom ?? fallback) : routeName
  return TRAINING_STATUS_ZONES.find((zone) => zone.name === name) ?? null
}
