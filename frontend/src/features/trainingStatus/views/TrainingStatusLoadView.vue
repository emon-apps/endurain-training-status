<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'
import { TriangleAlert } from '@lucide/vue'

import type { TrainingStatus } from '@/features/trainingStatus/types'

import { Card } from '@/components/ui/card'
import { Select } from '@/components/ui/select'
import BalanceGauges from '@/features/trainingStatus/components/BalanceGauges.vue'
import MethodNote from '@/features/trainingStatus/components/MethodNote.vue'
import MoreInfo from '@/features/trainingStatus/components/MoreInfo.vue'
import RangeBar from '@/features/trainingStatus/components/RangeBar.vue'
import StatTile from '@/features/trainingStatus/components/StatTile.vue'
import StatusGate from '@/features/trainingStatus/components/StatusGate.vue'
import TimeChart from '@/features/trainingStatus/components/TimeChart.vue'
import ZoneBar from '@/features/trainingStatus/components/ZoneBar.vue'
import {
  formatDay,
  formatHours,
  formatKm,
  formatMinutes,
  formatNumber,
  formatPercent,
  formatSigned,
  toTime,
  last,
  withUnit,
} from '@/features/trainingStatus/utils/format'

const { t, locale } = useI18n()

const RANGES = { '90': 90, '180': 180, '365': 365, all: 0 } as const
const range = ref<keyof typeof RANGES>('180')
const RECENT_ACTIVITIES = 5
// Share of the days whose bar is drawn whole; the few above are cut and labelled.
const LOAD_CAP = 0.98

function chart(data: TrainingStatus) {
  const all = data.load!.days
  const days = RANGES[range.value] ? all.slice(-RANGES[range.value]) : all
  return {
    times: days.map((d) => toTime(d.day)),
    series: [
      {
        key: 'daily',
        label: t('trainingStatus.load.daily'),
        color: 'var(--muted-foreground)',
        type: 'bars' as const,
        values: days.map((d) => d.load),
      },
      {
        key: 'band',
        label: '',
        color: 'var(--primary)',
        type: 'band' as const,
        values: [],
        low: days.map((d) => d.long_low),
        high: days.map((d) => d.long_high),
        silent: true,
      },
      {
        key: 'short',
        label: t('trainingStatus.load.short'),
        color: 'var(--color-effort)',
        type: 'line' as const,
        values: days.map((d) => d.short),
      },
      {
        key: 'long',
        label: t('trainingStatus.load.long'),
        color: 'var(--primary)',
        type: 'line' as const,
        values: days.map((d) => d.long),
      },
    ],
  }
}

/** Where this week sits against the four before it. Descriptive only: it is a habit, not an optimum. */
function habit(data: TrainingStatus) {
  const previous = data.load!.previous_weeks
  if (previous.length < 2) return null
  const low = Math.min(...previous)
  const high = Math.max(...previous)
  return { low, high, max: Math.max(high, data.load!.week) * 1.2 || 1 }
}

function zoneLabels(): [string, string, string] {
  return [
    t('trainingStatus.intensity.z1'),
    t('trainingStatus.intensity.z2'),
    t('trainingStatus.intensity.z3'),
  ]
}
</script>

<template>
  <StatusGate :title="t('trainingStatus.load.title')" :subtitle="t('trainingStatus.load.subtitle')">
    <template #default="{ data }">
      <div class="grid gap-3 sm:grid-cols-3">
        <StatTile
          :label="t('trainingStatus.load.thisWeek')"
          :value="
            data.load!.previous_mean
              ? formatSigned(data.load!.week / data.load!.previous_mean - 1)
              : formatNumber(data.load!.week)
          "
          :hint="
            data.load!.previous_mean
              ? t('trainingStatus.load.vsHabit', { load: formatNumber(data.load!.week) })
              : undefined
          "
        >
          <template v-if="habit(data)">
            <RangeBar
              class="mt-1.5"
              :low="habit(data)!.low"
              :high="habit(data)!.high"
              :value="data.load!.week"
              :min="0"
              :max="habit(data)!.max"
            />
            <span class="text-hint tabular-nums">
              {{
                t('trainingStatus.load.habitRange', {
                  low: formatNumber(habit(data)!.low),
                  high: formatNumber(habit(data)!.high),
                })
              }}
            </span>
          </template>
        </StatTile>
        <StatTile
          :label="t('trainingStatus.load.trend')"
          :value="
            data.status.long_change === undefined ? '–' : formatSigned(data.status.long_change)
          "
          :hint="
            t('trainingStatus.load.trendHint', {
              load: formatNumber(last(data.load!.days)?.long ?? 0),
            })
          "
        />
        <StatTile
          :label="t('trainingStatus.load.weeklyKm')"
          :value="withUnit(formatNumber(data.load!.weekly_km), 'km')"
          :hint="t('trainingStatus.load.weeklyKmHint')"
        />
      </div>

      <Card
        v-for="spike in data.load!.long_run_spikes"
        :key="spike.activity_id"
        padding="sm"
        class="flex items-start gap-2 text-hint"
      >
        <TriangleAlert class="mt-0.5 size-4 shrink-0 text-warning" aria-hidden="true" />
        <span>
          {{
            t('trainingStatus.load.spike', {
              day: formatDay(spike.day, locale),
              distance: formatKm(spike.distance),
              change: formatSigned(spike.distance / spike.previous_longest - 1),
              days: data.load!.spike_rule.days,
            })
          }}
        </span>
      </Card>

      <Card v-if="data.balance" class="flex flex-col gap-3">
        <h3 class="text-card-heading">{{ t('trainingStatus.balance.title') }}</h3>
        <BalanceGauges :balance="data.balance">
          <div
            v-for="window in [data.intensity!.four_weeks, data.intensity!.twelve_weeks]"
            :key="window.weeks"
            class="flex flex-col gap-1.5"
          >
            <span class="font-medium text-foreground">
              {{
                t('trainingStatus.intensity.window', {
                  weeks: window.weeks,
                  hours: formatHours(window.seconds[0] + window.seconds[1] + window.seconds[2]),
                })
              }}
            </span>
            <ZoneBar :share="window.share" :labels="zoneLabels()" />
          </div>
          <p>
            {{
              t('trainingStatus.intensity.thresholds', {
                lt1: Math.round(data.intensity!.thresholds.lt1_hr),
                lt2: Math.round(data.intensity!.thresholds.lt2_hr),
              })
            }}
            {{
              data.intensity!.thresholds.lt2_personal
                ? t('trainingStatus.intensity.personal')
                : t('trainingStatus.intensity.default')
            }}
          </p>
        </BalanceGauges>
      </Card>

      <Card class="flex flex-col gap-3">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h3 class="text-card-heading">{{ t('trainingStatus.load.chartTitle') }}</h3>
          <div class="w-40 max-w-full">
            <Select v-model="range" :aria-label="t('trainingStatus.range.label')">
              <option v-for="key in Object.keys(RANGES)" :key="key" :value="key">
                {{ t(`trainingStatus.range.${key}`) }}
              </option>
            </Select>
          </div>
        </div>
        <TimeChart
          :times="chart(data).times"
          :series="chart(data).series"
          :height="300"
          :cap-quantile="LOAD_CAP"
          zero
          :label="t('trainingStatus.load.chartTitle')"
        />
        <MoreInfo>
          <p>{{ t('trainingStatus.load.chartHint') }}</p>
          <p>
            {{
              t('trainingStatus.load.estimatedShare', {
                share: formatPercent(data.load!.estimated_share_28d),
              })
            }}
          </p>
        </MoreInfo>
      </Card>

      <Card v-if="data.activities?.length" padding="none" class="overflow-hidden">
        <div class="flex items-baseline justify-between gap-2 px-4 pt-4">
          <h3 class="text-card-heading">{{ t('trainingStatus.load.recent') }}</h3>
          <RouterLink
            :to="{ name: 'training-status-data' }"
            class="text-caption text-primary hover:underline"
          >
            {{ t('trainingStatus.load.allActivities') }}
          </RouterLink>
        </div>
        <ul class="mt-2 divide-y divide-border">
          <li
            v-for="activity in data.activities.slice(0, RECENT_ACTIVITIES)"
            :key="activity.activity_id"
          >
            <RouterLink
              :to="{ name: 'training-status-activity', params: { id: activity.activity_id } }"
              class="flex items-center gap-3 px-4 py-2.5 transition-colors hover:bg-accent"
            >
              <span class="flex min-w-0 flex-1 flex-col">
                <span class="truncate text-item-title">{{ activity.name }}</span>
                <span class="text-hint tabular-nums">
                  {{ formatDay(activity.day, locale) }} · {{ formatMinutes(activity.minutes) }}
                  <template v-if="activity.distance > 0">
                    · {{ withUnit(formatKm(activity.distance), 'km') }}</template
                  >
                </span>
              </span>
              <span class="text-item-title tabular-nums">{{ formatNumber(activity.load) }}</span>
            </RouterLink>
          </li>
        </ul>
      </Card>

      <MethodNote :title="t('trainingStatus.method.title')">
        <p>{{ t('trainingStatus.method.load1') }}</p>
        <p>
          {{
            t('trainingStatus.method.load2', {
              pace: formatPercent(data.load!.uncertainty.pace),
              typical: formatPercent(data.load!.uncertainty.typical),
            })
          }}
        </p>
        <p>{{ t('trainingStatus.method.load3', { days: data.status.rules?.hold_days ?? '' }) }}</p>
        <p>{{ t('trainingStatus.method.intensity') }}</p>
        <p>
          {{
            t('trainingStatus.method.spike', {
              percent: formatPercent(data.load!.spike_rule.ratio),
              days: data.load!.spike_rule.days,
            })
          }}
        </p>
      </MethodNote>
    </template>
  </StatusGate>
</template>
