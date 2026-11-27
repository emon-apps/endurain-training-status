import {
  ArrowUpRight,
  BatteryCharging,
  CircleHelp,
  CirclePause,
  Equal,
  RotateCcw,
  Thermometer,
  TrendingDown,
  TrendingUp,
  TriangleAlert,
} from '@lucide/vue'
import type { LucideIcon } from '@lucide/vue'

import type { StatusCode, StatusLabel } from '@/features/trainingStatus/types'

import { formatPercent } from '@/features/trainingStatus/utils/format'

export type Tone = 'good' | 'neutral' | 'warn' | 'alert'

/** One colour per meaning across the module: neutral is normal, amber needs attention, red is an alert. */
export const TONE_CLASS: Record<Tone, string> = {
  good: 'bg-primary/10 text-primary',
  neutral: 'bg-muted text-foreground',
  warn: 'bg-effort/10 text-effort',
  alert: 'bg-destructive/10 text-destructive',
}

export const TONE_DOT: Record<Tone, string> = {
  good: 'bg-primary',
  neutral: 'bg-muted-foreground',
  warn: 'bg-effort',
  alert: 'bg-destructive',
}

/** Icon and everyday colour of each status. The engine says when it turns amber or red. */
export const STATUS_LOOK: Record<StatusCode, { tone: 'good' | 'neutral'; icon: LucideIcon }> = {
  productive: { tone: 'good', icon: TrendingUp },
  building: { tone: 'good', icon: ArrowUpRight },
  maintaining: { tone: 'neutral', icon: Equal },
  easing: { tone: 'neutral', icon: TrendingDown },
  recovery: { tone: 'neutral', icon: BatteryCharging },
  returning: { tone: 'neutral', icon: RotateCcw },
  insufficient_data: { tone: 'neutral', icon: CircleHelp },
  detraining: { tone: 'neutral', icon: TrendingDown },
  paused: { tone: 'neutral', icon: CirclePause },
  strain_signals: { tone: 'neutral', icon: TriangleAlert },
  possible_illness: { tone: 'neutral', icon: Thermometer },
}

export function statusTone(status: StatusLabel): Tone {
  if (status.tone === 'alert') return 'alert'
  if (status.tone === 'watch') return 'warn'
  return STATUS_LOOK[status.code].tone
}

/** Figures quoted by a reason: those of the day that gave the status, and the rules the engine applied. */
export function reasonParams(status: StatusLabel, reason: string): Record<string, string | number> {
  const { rules, basis } = status
  if (!rules) return {}
  switch (reason) {
    case 'load_above_usual':
    case 'load_below_usual':
      return basis ? { percent: formatPercent(Math.abs(basis.short_ratio - 1)) } : {}
    case 'load_rising':
    case 'load_falling':
      return basis ? { percent: formatPercent(Math.abs(basis.long_change)) } : {}
    case 'load_very_low':
      return {
        share: formatPercent(rules.load_very_low),
        lowDays: rules.very_low_days,
        days: rules.idle_days,
      }
    case 'after_break':
      return { days: rules.break_days }
    case 'status_held':
      return { days: rules.hold_days }
    case 'sleep_below_usual':
      return { minutes: rules.sleep_deficit_minutes }
    default:
      return {}
  }
}
