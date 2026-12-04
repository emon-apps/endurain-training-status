<script setup lang="ts">
import { useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'
import { TriangleAlert } from '@lucide/vue'

import type { RaceKey, StatusLabel, TrainingStatus } from '@/features/trainingStatus/types'

import { Badge } from '@/components/ui/badge'
import { Card } from '@/components/ui/card'
import BalanceGauges from '@/features/trainingStatus/components/BalanceGauges.vue'
import StatTile from '@/features/trainingStatus/components/StatTile.vue'
import StatusGate from '@/features/trainingStatus/components/StatusGate.vue'
import TimeChart from '@/features/trainingStatus/components/TimeChart.vue'
import TodayCard from '@/features/trainingStatus/components/TodayCard.vue'
import WhyFigures from '@/features/trainingStatus/components/WhyFigures.vue'
import {
  daysSince,
  formatPredicted,
  formatSigned,
  toTime,
} from '@/features/trainingStatus/utils/format'
import { STATUS_LOOK, TONE_CLASS, statusTone } from '@/features/trainingStatus/utils/verdicts'

const { t, te } = useI18n()

const balanceTitle = useId()
const predictionsTitle = useId()
const CARD_LINK =
  'rounded-card focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/30'

const RACES: RaceKey[] = ['5k', '10k', 'half', 'marathon']
const WINDOW_DAYS = 120
// Share of the days whose bar is drawn whole; the few above are cut and labelled.
const LOAD_CAP = 0.98

function recentLoad(data: TrainingStatus) {
  const days = data.load!.days.slice(-WINDOW_DAYS)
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

function weekChange(data: TrainingStatus): string {
  const mean = data.load!.previous_mean
  return mean ? formatSigned(data.load!.week / mean - 1) : '–'
}

function recoveryValue(data: TrainingStatus): string {
  const { unusual, tracked } = data.recovery!
  if (tracked === 0) return '–'
  return unusual.length === 0
    ? t('trainingStatus.recovery.allNormal')
    : t('trainingStatus.recovery.someOff', unusual.length)
}

function recoveryHint(data: TrainingStatus): string {
  const { unusual, tracked } = data.recovery!
  if (tracked === 0) return t('trainingStatus.recovery.missing')
  if (unusual.length === 0) return t('trainingStatus.recovery.markersChecked', tracked)
  return unusual.map((key) => t(`trainingStatus.recovery.names.${key}`)).join(', ')
}

function action(status: StatusLabel): string | null {
  if (status.caution) return t('trainingStatus.overview.cautionAction')
  const key = `trainingStatus.status.${status.code}.action`
  return te(key) ? t(key) : null
}
</script>

<template>
  <StatusGate
    :title="t('trainingStatus.overview.title')"
    :subtitle="t('trainingStatus.overview.subtitle')"
  >
    <template #default="{ data }">
      <Card class="flex flex-col gap-3">
        <div class="flex items-start gap-3">
          <span
            class="flex size-11 shrink-0 items-center justify-center rounded-full"
            :class="TONE_CLASS[statusTone(data.status)]"
          >
            <component :is="STATUS_LOOK[data.status.code].icon" class="size-5" aria-hidden="true" />
          </span>
          <div class="flex min-w-0 flex-col gap-1">
            <div class="flex flex-wrap items-center gap-2">
              <span class="text-page-title sm:text-display">{{
                t(`trainingStatus.status.${data.status.code}.label`)
              }}</span>
              <Badge variant="outline">
                {{ t(`trainingStatus.confidence.${data.status.confidence}`) }}
              </Badge>
            </div>
            <p class="text-body">
              {{ t(`trainingStatus.status.${data.status.code}.description`) }}
              <span v-if="action(data.status)" class="font-medium text-foreground">
                {{ action(data.status) }}
              </span>
            </p>
          </div>
        </div>
        <WhyFigures :data="data" />
      </Card>

      <TodayCard v-if="data.suggestion" :suggestion="data.suggestion" :pause="data.pause" />

      <div class="grid grid-cols-2 gap-3 sm:grid-cols-3">
        <RouterLink :to="{ name: 'training-status-load' }" :class="['min-w-0', CARD_LINK]">
          <StatTile
            :label="t('trainingStatus.overview.weekLoad')"
            :value="weekChange(data)"
            :hint="t('trainingStatus.overview.weekLoadHint')"
            class="h-full transition-colors hover:bg-accent"
          />
        </RouterLink>
        <RouterLink :to="{ name: 'training-status-load' }" :class="['min-w-0', CARD_LINK]">
          <StatTile
            :label="t('trainingStatus.overview.longLoad')"
            :value="
              data.status.long_change === undefined ? '–' : formatSigned(data.status.long_change)
            "
            :hint="t('trainingStatus.overview.longLoadHint')"
            class="h-full transition-colors hover:bg-accent"
          />
        </RouterLink>
        <RouterLink
          :to="{ name: 'training-status-fitness', hash: '#recovery' }"
          :class="['col-span-2 min-w-0 sm:col-span-1', CARD_LINK]"
        >
          <StatTile
            :label="t('trainingStatus.overview.recovery')"
            :value="recoveryValue(data)"
            :hint="recoveryHint(data)"
            class="h-full transition-colors hover:bg-accent"
          />
        </RouterLink>
      </div>

      <Card
        v-if="data.athlete?.hr_max_exceeded"
        padding="sm"
        class="flex items-start gap-2 text-hint"
      >
        <TriangleAlert class="mt-0.5 size-4 shrink-0 text-warning" aria-hidden="true" />
        <span>
          {{
            t('trainingStatus.overview.hrMaxWarning', {
              observed: data.athlete.hr_max_observed,
              configured: Math.round(data.athlete.hr_max),
            })
          }}
        </span>
      </Card>

      <Card
        v-if="data.balance"
        as-child
        :class="['flex flex-col gap-3 transition-colors hover:bg-accent', CARD_LINK]"
      >
        <RouterLink :to="{ name: 'training-status-load' }" :aria-labelledby="balanceTitle">
          <div class="flex items-baseline justify-between gap-2">
            <h3 :id="balanceTitle" class="text-card-heading">
              {{ t('trainingStatus.balance.title') }}
            </h3>
            <span class="text-caption text-primary">{{
              t('trainingStatus.overview.details')
            }}</span>
          </div>
          <BalanceGauges :balance="data.balance" compact />
        </RouterLink>
      </Card>

      <Card as-child :class="['flex flex-col gap-3 transition-colors hover:bg-accent', CARD_LINK]">
        <RouterLink
          :to="{ name: 'training-status-predictions' }"
          :aria-labelledby="predictionsTitle"
        >
          <div class="flex items-baseline justify-between gap-2">
            <h3 :id="predictionsTitle" class="text-card-heading">
              {{ t('trainingStatus.predictions.title') }}
            </h3>
            <span class="text-caption text-primary">{{
              t('trainingStatus.overview.details')
            }}</span>
          </div>
          <div class="grid grid-cols-2 gap-4 xl:grid-cols-4">
            <div v-for="race in RACES" :key="race" class="flex flex-col gap-0.5">
              <span class="text-caption">{{ t(`trainingStatus.races.${race}`) }}</span>
              <span class="text-metric tabular-nums">{{
                formatPredicted(data.predictions!.races[race].seconds, race)
              }}</span>
              <span class="text-hint tabular-nums">
                {{
                  t('trainingStatus.predictions.range', {
                    low: formatPredicted(data.predictions!.races[race].low, race),
                    high: formatPredicted(data.predictions!.races[race].high, race),
                  })
                }}
              </span>
            </div>
          </div>
          <p v-if="data.predictions!.evidence_day" class="text-hint">
            {{
              t('trainingStatus.predictions.evidenceAge', {
                days: daysSince(data.predictions!.evidence_day),
              })
            }}
          </p>
        </RouterLink>
      </Card>

      <Card class="flex flex-col gap-3">
        <div class="flex items-baseline justify-between gap-2">
          <h3 class="text-card-heading">{{ t('trainingStatus.overview.loadChart') }}</h3>
          <RouterLink
            :to="{ name: 'training-status-load' }"
            class="text-caption text-primary hover:underline"
          >
            {{ t('trainingStatus.overview.details') }}
          </RouterLink>
        </div>
        <TimeChart
          :times="recentLoad(data).times"
          :series="recentLoad(data).series"
          :height="220"
          :cap-quantile="LOAD_CAP"
          zero
          :label="t('trainingStatus.overview.loadChart')"
        />
      </Card>
    </template>
  </StatusGate>
</template>
