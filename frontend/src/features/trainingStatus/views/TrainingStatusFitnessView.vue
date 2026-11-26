<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'

import type { TrainingStatus } from '@/features/trainingStatus/types'

import { Card } from '@/components/ui/card'
import { Select } from '@/components/ui/select'
import MethodNote from '@/features/trainingStatus/components/MethodNote.vue'
import MoreInfo from '@/features/trainingStatus/components/MoreInfo.vue'
import StatTile from '@/features/trainingStatus/components/StatTile.vue'
import StatusGate from '@/features/trainingStatus/components/StatusGate.vue'
import TimeChart from '@/features/trainingStatus/components/TimeChart.vue'
import VerdictCard from '@/features/trainingStatus/components/VerdictCard.vue'
import {
  formatPace,
  formatPaceKm,
  formatPercent,
  last,
  toTime,
} from '@/features/trainingStatus/utils/format'

const { t } = useI18n()

const THRESHOLDS = ['30', '60'] as const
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
  const { code, weeks } = data.fitness!.verdict
  const pace = data.fitness!.thresholds['60']
  return {
    tone: code === 'rising' ? ('good' as const) : ('neutral' as const),
    // Without a count the plain wording is used, as plural forms differ by language.
    title:
      weeks || code === 'rising'
        ? t(`trainingStatus.fitness.verdict.${code}`, { weeks: weeks ?? 0 }, weeks ?? 0)
        : t(`trainingStatus.fitness.verdictPlain.${code}`),
    lines: [
      t('trainingStatus.fitness.verdictPace', {
        pace: formatPaceKm(pace.pace),
        low: formatPace(pace.pace_low),
        high: formatPace(pace.pace_high),
      }),
      t(`trainingStatus.fitness.verdictLine.${code}`),
    ],
  }
}

function latest(data: TrainingStatus) {
  return last(data.fitness!.index) ?? null
}
</script>

<template>
  <StatusGate
    :title="t('trainingStatus.fitness.title')"
    :subtitle="t('trainingStatus.fitness.subtitle')"
  >
    <template #default="{ data }">
      <VerdictCard v-bind="verdict(data)" />

      <div class="grid gap-3 sm:grid-cols-2">
        <Card v-for="minutes in THRESHOLDS" :key="minutes" class="flex flex-col gap-2">
          <div class="flex flex-col">
            <span class="text-card-heading">{{
              t(`trainingStatus.fitness.threshold${minutes}`)
            }}</span>
            <span class="text-hint">{{
              t('trainingStatus.fitness.thresholdHint', { minutes })
            }}</span>
          </div>
          <span class="text-display tabular-nums">
            {{ formatPace(data.fitness!.thresholds[minutes].pace) }}&nbsp;<span class="text-body"
              >/km</span
            >
          </span>
          <div class="flex flex-wrap justify-between gap-x-3 text-hint tabular-nums">
            <span>
              {{
                t('trainingStatus.fitness.thresholdRange', {
                  low: formatPace(data.fitness!.thresholds[minutes].pace_low),
                  high: formatPace(data.fitness!.thresholds[minutes].pace_high),
                })
              }}
            </span>
            <span>
              {{
                t('trainingStatus.fitness.thresholdHrValue', {
                  hr: Math.round(data.fitness!.thresholds[minutes].hr),
                })
              }}
            </span>
          </div>
        </Card>
      </div>

      <Card class="flex flex-col gap-3">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h3 class="text-card-heading">{{ t('trainingStatus.fitness.thresholdsChart') }}</h3>
          <div class="w-40 max-w-full">
            <Select v-model="range" :aria-label="t('trainingStatus.range.label')">
              <option v-for="key in Object.keys(RANGES)" :key="key" :value="key">
                {{ t(`trainingStatus.range.${key}`) }}
              </option>
            </Select>
          </div>
        </div>
        <TimeChart
          :times="thresholdChart(data).times"
          :series="thresholdChart(data).series"
          :height="280"
          :format="formatPace"
          invert
          :label="t('trainingStatus.fitness.thresholdsChart')"
        />
        <MoreInfo>
          <p>{{ t('trainingStatus.fitness.thresholdsChartHint') }}</p>
        </MoreInfo>
      </Card>

      <div class="flex flex-col gap-1 pt-2">
        <h3 class="text-section-heading">{{ t('trainingStatus.fitness.trendTitle') }}</h3>
        <p class="text-hint">{{ t('trainingStatus.fitness.trendIntro') }}</p>
      </div>

      <div class="grid gap-3">
        <StatTile
          :label="t('trainingStatus.fitness.indexNow')"
          :value="latest(data) ? formatPaceKm(latest(data)!.pace) : '–'"
          :hint="
            latest(data)
              ? t('trainingStatus.fitness.runs', {
                  hr: Math.round(data.fitness!.index_hr),
                  runs: latest(data)!.runs,
                })
              : t('trainingStatus.fitness.noIndex')
          "
        />
      </div>

      <Card class="flex flex-col gap-3">
        <h3 class="text-card-heading">
          {{ t('trainingStatus.fitness.chartTitle', { hr: Math.round(data.fitness!.index_hr) }) }}
        </h3>
        <TimeChart
          v-if="data.fitness!.index.length > 1"
          :times="indexChart(data).times"
          :series="indexChart(data).series"
          :height="280"
          :format="formatPace"
          invert
          :max-gap-days="35"
          :label="
            t('trainingStatus.fitness.chartTitle', { hr: Math.round(data.fitness!.index_hr) })
          "
        />
        <p v-else class="text-hint">{{ t('trainingStatus.fitness.noIndex') }}</p>
        <MoreInfo>
          <p>{{ t('trainingStatus.fitness.chartHint') }}</p>
          <p>
            {{
              t('trainingStatus.fitness.anchors', {
                hr: Math.round(data.fitness!.index_hr),
                share: formatPercent(data.fitness!.fraction),
                rest: Math.round(data.athlete!.hr_rest),
                max: Math.round(data.athlete!.hr_max),
              })
            }}
            {{
              data.athlete!.hr_rest_measured
                ? t('trainingStatus.fitness.restMeasured')
                : t('trainingStatus.fitness.restDefault')
            }}
          </p>
        </MoreInfo>
      </Card>

      <MethodNote :title="t('trainingStatus.method.title')">
        <p>{{ t('trainingStatus.method.fitness0') }}</p>
        <p>{{ t('trainingStatus.method.fitness1') }}</p>
        <p>{{ t('trainingStatus.method.fitness2') }}</p>
      </MethodNote>
    </template>
  </StatusGate>
</template>
