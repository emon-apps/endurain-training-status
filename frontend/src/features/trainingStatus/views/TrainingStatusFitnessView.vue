<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'
import { ChevronRight } from '@lucide/vue'

import type { TrainingStatus } from '@/features/trainingStatus/types'

import { Card } from '@/components/ui/card'
import CardStack from '@/features/trainingStatus/components/CardStack.vue'
import PeriodTabs from '@/features/trainingStatus/components/PeriodTabs.vue'
import RecoverySection from '@/features/trainingStatus/components/RecoverySection.vue'
import StatusGate from '@/features/trainingStatus/components/StatusGate.vue'
import TimeChart from '@/features/trainingStatus/components/TimeChart.vue'
import VerdictCard from '@/features/trainingStatus/components/VerdictCard.vue'
import { LIFTED_LOOK } from '@/features/trainingStatus/composables/useHoldToLift'
import { formatPace, formatPaceKm, last, toTime } from '@/features/trainingStatus/utils/format'
import { knownHeldPaces, levelUnknown } from '@/features/trainingStatus/utils/level'
import { recoverySummary } from '@/features/trainingStatus/utils/recovery'

const { t } = useI18n()

const RANGES = { '365': 365, '730': 730, all: 0 } as const
const range = ref<keyof typeof RANGES>('730')

function thresholdChart(data: TrainingStatus) {
  const cutoff = RANGES[range.value] ? Date.now() - RANGES[range.value] * 86_400_000 : 0
  const points = data.fitness!.threshold_history.filter((p) => toTime(p.day) >= cutoff)
  return {
    times: points.map((p) => toTime(p.day)),
    series: [
      {
        key: 'band',
        label: '',
        color: 'var(--primary)',
        type: 'band' as const,
        values: [],
        low: points.map((p) => p['60_low']),
        high: points.map((p) => p['60_high']),
        silent: true,
      },
      {
        key: '60',
        label: t('trainingStatus.fitness.threshold60'),
        color: 'var(--primary)',
        type: 'line' as const,
        values: points.map((p) => p['60']),
      },
    ],
  }
}

function indexChart(data: TrainingStatus) {
  const points = data.fitness!.index
  return {
    times: points.map((p) => toTime(p.day)),
    series: [
      {
        key: 'band',
        label: '',
        color: 'var(--color-info)',
        type: 'band' as const,
        values: [],
        low: points.map((p) => p.pace_low),
        high: points.map((p) => p.pace_high),
        silent: true,
      },
      {
        key: 'pace',
        label: t('trainingStatus.fitness.series'),
        color: 'var(--color-info)',
        type: 'line' as const,
        values: points.map((p) => p.pace),
      },
    ],
  }
}

function verdict(data: TrainingStatus) {
  if (levelUnknown(data))
    return { tone: 'neutral' as const, title: t('trainingStatus.predictions.verdict.unknown') }
  const { code, weeks } = data.fitness!.verdict
  return {
    tone: code === 'rising' ? ('good' as const) : ('neutral' as const),
    // Without a count the plain wording is used, as plural forms differ by language.
    title:
      weeks || code === 'rising'
        ? t(`trainingStatus.fitness.verdict.${code}`, { weeks: weeks ?? 0 }, weeks ?? 0)
        : t(`trainingStatus.fitness.verdictPlain.${code}`),
    lines: [t(`trainingStatus.fitness.verdictLine.${code}`)],
  }
}

function latest(data: TrainingStatus) {
  return data.fitness!.index_ended ? null : (last(data.fitness!.index) ?? null)
}
</script>

<template>
  <StatusGate
    :title="t('trainingStatus.fitness.title')"
    :subtitle="t('trainingStatus.fitness.subtitle')"
  >
    <template #default="{ data }">
      <VerdictCard v-bind="verdict(data)" />

      <RouterLink
        :to="{ name: 'training-status-fitness', hash: '#recovery' }"
        replace
        class="rounded-card focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/30"
        data-test="recovery-line"
      >
        <Card padding="sm" class="flex items-center gap-3 transition-colors hover:bg-accent">
          <span class="flex min-w-0 flex-1 flex-wrap items-baseline gap-x-2">
            <span class="text-item-title">{{ t('trainingStatus.overview.recovery') }}</span>
            <span class="text-body">{{
              recoverySummary(data.recovery!, t) ?? t('trainingStatus.recovery.missing')
            }}</span>
          </span>
          <ChevronRight class="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
        </Card>
      </RouterLink>

      <CardStack screen="fitness">
        <template #thresholds>
          <div
            v-if="!levelUnknown(data)"
            data-card-key="thresholds"
            :class="['grid grid-cols-2 gap-3', LIFTED_LOOK]"
          >
            <Card
              v-for="held in knownHeldPaces(data)"
              :key="held.minutes"
              class="flex flex-col gap-2"
              data-test="threshold"
            >
              <div class="flex flex-1 flex-col">
                <span class="text-card-heading">{{
                  t(`trainingStatus.fitness.threshold${held.minutes}`)
                }}</span>
                <span class="text-hint">{{
                  t('trainingStatus.fitness.thresholdHint', { minutes: held.minutes })
                }}</span>
              </div>
              <span class="flex flex-wrap items-baseline gap-x-1" data-test="pace">
                <span class="text-display tabular-nums">{{ formatPace(held.pace) }}</span>
                <span class="text-body" data-test="unit">/km</span>
              </span>
              <div class="flex flex-wrap justify-between gap-x-3 text-hint tabular-nums">
                <span>
                  {{
                    t('trainingStatus.fitness.thresholdRange', {
                      low: formatPace(held.pace_low),
                      high: formatPace(held.pace_high),
                    })
                  }}
                </span>
                <span>
                  {{ t('trainingStatus.fitness.thresholdHrValue', { hr: Math.round(held.hr) }) }}
                </span>
              </div>
            </Card>
          </div>
        </template>

        <template #thresholdsChart>
          <Card
            v-if="!levelUnknown(data)"
            data-card-key="thresholdsChart"
            :class="['flex flex-col gap-3', LIFTED_LOOK]"
          >
            <div class="flex flex-wrap items-center justify-between gap-2">
              <h3 class="text-card-heading">{{ t('trainingStatus.fitness.thresholdsChart') }}</h3>
              <PeriodTabs v-model="range" :ranges="RANGES" />
            </div>
            <TimeChart
              :times="thresholdChart(data).times"
              :series="thresholdChart(data).series"
              :height="280"
              :format="formatPace"
              invert
              :label="t('trainingStatus.fitness.thresholdsChart')"
            />
          </Card>
        </template>

        <template #index>
          <Card data-card-key="index" :class="['flex flex-col gap-3', LIFTED_LOOK]">
            <h3 class="text-card-heading">
              {{
                t('trainingStatus.fitness.chartTitle', { hr: Math.round(data.fitness!.index_hr) })
              }}
            </h3>
            <div v-if="latest(data)" class="flex flex-col gap-0.5">
              <span class="text-metric tabular-nums">{{ formatPaceKm(latest(data)!.pace) }}</span>
              <span class="text-hint">{{
                t(
                  'trainingStatus.fitness.runsOnly',
                  { runs: latest(data)!.runs },
                  latest(data)!.runs,
                )
              }}</span>
            </div>
            <p v-else class="text-hint">{{ t('trainingStatus.fitness.noIndex') }}</p>
            <TimeChart
              v-if="data.fitness!.index.length > 1"
              :times="indexChart(data).times"
              :series="indexChart(data).series"
              :height="280"
              :format="formatPace"
              invert
              :max-gap-days="10"
              :label="
                t('trainingStatus.fitness.chartTitle', { hr: Math.round(data.fitness!.index_hr) })
              "
            />
          </Card>
        </template>

        <template #recovery>
          <RecoverySection data-card-key="recovery" :class="LIFTED_LOOK" :data="data" />
        </template>
      </CardStack>

      <RouterLink
        :to="{ name: 'training-status-data' }"
        class="self-start text-caption text-primary hover:underline"
      >
        {{ t('trainingStatus.nav.data') }}
      </RouterLink>
    </template>
  </StatusGate>
</template>
