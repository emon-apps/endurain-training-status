<script setup lang="ts">
import { useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink, type RouteLocationRaw } from 'vue-router'
import { ChevronRight, TriangleAlert } from '@lucide/vue'

import type { StatusLabel, TrainingStatus } from '@/features/trainingStatus/types'

import { Badge } from '@/components/ui/badge'
import { Card } from '@/components/ui/card'
import CardStack from '@/features/trainingStatus/components/CardStack.vue'
import StatusGate from '@/features/trainingStatus/components/StatusGate.vue'
import TimeChart from '@/features/trainingStatus/components/TimeChart.vue'
import TodayCard from '@/features/trainingStatus/components/TodayCard.vue'
import WhyFigures from '@/features/trainingStatus/components/WhyFigures.vue'
import ZoneBar from '@/features/trainingStatus/components/ZoneBar.vue'
import { LIFTED_LOOK } from '@/features/trainingStatus/composables/useHoldToLift'
import { formatPredicted, formatSigned } from '@/features/trainingStatus/utils/format'
import { knownRaces, levelUnknown } from '@/features/trainingStatus/utils/level'
import { loadChart } from '@/features/trainingStatus/utils/loadChart'
import { MAX_HEART_RATE_ANCHOR } from '@/features/trainingStatus/utils/maxHeartRate'
import { recoverySummary } from '@/features/trainingStatus/utils/recovery'
import { STATUS_LOOK, TONE_CLASS, statusTone } from '@/features/trainingStatus/utils/verdicts'

const { t, te } = useI18n()

const intensityTitle = useId()
const predictionsTitle = useId()
const CARD_LINK =
  'rounded-card focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/30'

// The intensity and the chart repeat the load tab, one swipe away on a phone. Last in
// the class list: `cn` keeps the later of `flex` and `hidden`.
const FROM_LARGE = 'hidden lg:flex'

const WINDOW_DAYS = 120
// Share of the days whose bar is drawn whole; the few above are cut and labelled. Weeks are not.
const LOAD_CAP = 0.98

function recentLoad(data: TrainingStatus) {
  return loadChart(data.load!, WINDOW_DAYS, t)
}

function weekChange(data: TrainingStatus): string {
  const mean = data.load!.previous_mean
  return mean ? formatSigned(data.load!.week / mean - 1) : '–'
}

function recoveryValue(data: TrainingStatus): string {
  return recoverySummary(data.recovery!, t) ?? '–'
}

function figures(data: TrainingStatus): { label: string; value: string; to: RouteLocationRaw }[] {
  const load = { name: 'training-status-load' }
  return [
    { label: t('trainingStatus.overview.weekLoad'), value: weekChange(data), to: load },
    {
      label: t('trainingStatus.overview.longLoad'),
      value: data.status.long_change === undefined ? '–' : formatSigned(data.status.long_change),
      to: load,
    },
    {
      label: t('trainingStatus.overview.recovery'),
      value: recoveryValue(data),
      to: { name: 'training-status-fitness', hash: '#recovery' },
    },
  ]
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
    welcome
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
        <div class="flex flex-wrap gap-x-6 gap-y-3">
          <RouterLink
            v-for="figure in figures(data)"
            :key="figure.label"
            :to="figure.to"
            :class="[
              '-m-1 flex min-w-0 flex-col gap-0.5 p-1 transition-colors hover:bg-accent',
              CARD_LINK,
            ]"
          >
            <span class="text-caption">{{ figure.label }}</span>
            <span class="text-metric tabular-nums">{{ figure.value }}</span>
          </RouterLink>
        </div>
        <WhyFigures :data="data" />
      </Card>

      <CardStack screen="overview">
        <template #today>
          <TodayCard
            v-if="data.suggestion"
            data-card-key="today"
            :class="LIFTED_LOOK"
            :suggestion="data.suggestion"
            :pause="data.pause"
          />
        </template>

        <template #hrMax>
          <Card
            v-if="data.athlete?.hr_max_exceeded"
            as-child
            data-card-key="hrMax"
            padding="sm"
            :class="[
              'flex items-start gap-2 text-hint transition-colors hover:bg-accent',
              CARD_LINK,
              LIFTED_LOOK,
            ]"
          >
            <RouterLink
              :to="{ name: 'training-status-settings', hash: `#${MAX_HEART_RATE_ANCHOR}` }"
            >
              <TriangleAlert class="mt-0.5 size-4 shrink-0 text-warning" aria-hidden="true" />
              <span class="flex-1">
                {{
                  t('trainingStatus.overview.hrMaxWarning', {
                    observed: data.athlete.hr_max_observed,
                    configured: Math.round(data.athlete.hr_max),
                  })
                }}
              </span>
              <ChevronRight
                class="mt-0.5 size-4 shrink-0 text-muted-foreground"
                aria-hidden="true"
              />
            </RouterLink>
          </Card>
        </template>

        <template #intensity>
          <Card
            v-if="data.intensity"
            as-child
            data-card-key="intensity"
            :class="[
              'flex flex-col gap-3 transition-colors hover:bg-accent',
              CARD_LINK,
              LIFTED_LOOK,
              FROM_LARGE,
            ]"
          >
            <RouterLink :to="{ name: 'training-status-load' }" :aria-labelledby="intensityTitle">
              <div class="flex items-baseline justify-between gap-2">
                <h3 :id="intensityTitle" class="text-card-heading">
                  {{ t('trainingStatus.intensity.title') }}
                </h3>
                <span class="text-caption text-primary">{{
                  t('trainingStatus.overview.details')
                }}</span>
              </div>
              <ZoneBar :share="data.intensity.four_weeks.share" legend />
            </RouterLink>
          </Card>
        </template>

        <template #predictions>
          <Card
            as-child
            data-card-key="predictions"
            :class="[
              'flex flex-col gap-3 transition-colors hover:bg-accent',
              CARD_LINK,
              LIFTED_LOOK,
            ]"
          >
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
              <p v-if="levelUnknown(data)" class="text-body">
                {{ t('trainingStatus.predictions.verdict.unknown') }}
              </p>
              <div v-else class="grid grid-cols-2 gap-4">
                <div
                  v-for="race in knownRaces(data)"
                  :key="race.race"
                  class="flex flex-col gap-0.5"
                >
                  <span class="text-caption">{{ t(`trainingStatus.races.${race.race}`) }}</span>
                  <span class="text-metric tabular-nums">{{
                    formatPredicted(race.seconds, race.race)
                  }}</span>
                  <span class="text-hint tabular-nums">
                    {{
                      t('trainingStatus.predictions.range', {
                        low: formatPredicted(race.low, race.race),
                        high: formatPredicted(race.high, race.race),
                      })
                    }}
                  </span>
                </div>
              </div>
              <p v-if="data.predictions!.reference_age_days !== null" class="text-hint">
                {{
                  t('trainingStatus.predictions.evidenceAge', {
                    days: data.predictions!.reference_age_days,
                  })
                }}
              </p>
            </RouterLink>
          </Card>
        </template>

        <template #loadChart>
          <Card data-card-key="loadChart" :class="['flex flex-col gap-3', LIFTED_LOOK, FROM_LARGE]">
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
              :cap-quantile="recentLoad(data).weekly ? undefined : LOAD_CAP"
              zero
              :label="t('trainingStatus.overview.loadChart')"
            />
          </Card>
        </template>
      </CardStack>
    </template>
  </StatusGate>
</template>
