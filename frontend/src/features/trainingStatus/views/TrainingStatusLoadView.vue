<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'
import { TriangleAlert } from '@lucide/vue'

import type { TrainingStatus } from '@/features/trainingStatus/types'

import { Card } from '@/components/ui/card'
import CardStack from '@/features/trainingStatus/components/CardStack.vue'
import IntensityCard from '@/features/trainingStatus/components/IntensityCard.vue'
import PeriodTabs from '@/features/trainingStatus/components/PeriodTabs.vue'
import RangeBar from '@/features/trainingStatus/components/RangeBar.vue'
import StatTile from '@/features/trainingStatus/components/StatTile.vue'
import StatusGate from '@/features/trainingStatus/components/StatusGate.vue'
import TimeChart from '@/features/trainingStatus/components/TimeChart.vue'
import { LIFTED_LOOK } from '@/features/trainingStatus/composables/useHoldToLift'
import {
  formatDay,
  formatKm,
  formatMinutes,
  formatNumber,
  formatPercent,
  formatSigned,
  last,
  withUnit,
} from '@/features/trainingStatus/utils/format'
import { loadChart } from '@/features/trainingStatus/utils/loadChart'

const { t, locale } = useI18n()

const RANGES = { '90': 90, '180': 180, '365': 365, all: 0 } as const
const range = ref<keyof typeof RANGES>('180')
const RECENT_ACTIVITIES = 5
// Share of the days whose bar is drawn whole; the few above are cut and labelled. Weeks are not cut.
const LOAD_CAP = 0.98

function chart(data: TrainingStatus) {
  return loadChart(data.load!, RANGES[range.value], t)
}

function chartTitle(data: TrainingStatus): string {
  return chart(data).weekly
    ? t('trainingStatus.load.chartTitleWeekly')
    : t('trainingStatus.load.chartTitle')
}

/** Where this week sits against the four before it. Descriptive only: it is a habit, not an optimum. */
function habit(data: TrainingStatus) {
  const previous = data.load!.previous_weeks
  if (previous.length < 2) return null
  const low = Math.min(...previous)
  const high = Math.max(...previous)
  return { low, high, max: Math.max(high, data.load!.week) * 1.2 || 1 }
}
</script>

<template>
  <StatusGate :title="t('trainingStatus.load.title')" :subtitle="t('trainingStatus.load.subtitle')">
    <template #default="{ data }">
      <CardStack screen="load">
        <template #tiles>
          <div
            data-card-key="tiles"
            :class="['grid grid-cols-2 gap-3 sm:grid-cols-3', LIFTED_LOOK]"
          >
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
              class="col-span-2 sm:col-span-1"
              :label="t('trainingStatus.load.weeklyKm')"
              :value="withUnit(formatNumber(data.load!.weekly_km), 'km')"
              :hint="t('trainingStatus.load.weeklyKmHint')"
            />
          </div>
        </template>

        <template #spikes>
          <div
            v-if="data.load!.long_run_spikes.length"
            data-card-key="spikes"
            :class="['flex flex-col gap-3', LIFTED_LOOK]"
          >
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
          </div>
        </template>

        <template #chart>
          <Card data-card-key="chart" :class="['flex flex-col gap-3', LIFTED_LOOK]">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <h3 class="text-card-heading">{{ chartTitle(data) }}</h3>
              <PeriodTabs v-model="range" :ranges="RANGES" />
            </div>
            <TimeChart
              :times="chart(data).times"
              :series="chart(data).series"
              :height="300"
              :cap-quantile="chart(data).weekly ? undefined : LOAD_CAP"
              zero
              :label="chartTitle(data)"
            />
            <p v-if="data.load!.estimated_share_28d > 0" class="text-hint tabular-nums">
              {{
                t('trainingStatus.load.estimatedShare', {
                  share: formatPercent(data.load!.estimated_share_28d),
                })
              }}
            </p>
          </Card>
        </template>

        <template #intensity>
          <IntensityCard
            v-if="data.intensity"
            data-card-key="intensity"
            :class="LIFTED_LOOK"
            :intensity="data.intensity"
            :balance="data.balance"
          />
        </template>

        <template #recent>
          <Card
            v-if="data.activities?.length"
            data-card-key="recent"
            padding="none"
            :class="['overflow-hidden', LIFTED_LOOK]"
          >
            <div class="flex flex-wrap items-baseline justify-between gap-x-2 gap-y-1 px-4 pt-4">
              <h3 class="text-card-heading">{{ t('trainingStatus.load.recent') }}</h3>
              <RouterLink
                :to="{ name: 'training-status-data' }"
                class="text-caption text-primary hover:underline"
              >
                {{ t('trainingStatus.data.title') }}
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
                  <span class="text-item-title tabular-nums">{{
                    formatNumber(activity.load)
                  }}</span>
                </RouterLink>
              </li>
            </ul>
          </Card>
        </template>
      </CardStack>
    </template>
  </StatusGate>
</template>
