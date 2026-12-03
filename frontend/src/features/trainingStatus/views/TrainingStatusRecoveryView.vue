<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'

import type { Marker, SeriesPoint, TrainingStatus } from '@/features/trainingStatus/types'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import StatTile from '@/features/trainingStatus/components/StatTile.vue'
import StatusGate from '@/features/trainingStatus/components/StatusGate.vue'
import TimeChart from '@/features/trainingStatus/components/TimeChart.vue'
import VerdictCard from '@/features/trainingStatus/components/VerdictCard.vue'
import {
  useFatigueMutation,
  useFatigueQuery,
} from '@/features/trainingStatus/composables/useTrainingStatus'
import { fatigueTap } from '@/features/trainingStatus/utils/fatigue'
import { formatHours, formatNumber, toTime, withUnit } from '@/features/trainingStatus/utils/format'
import { useToasts } from '@/composables/useToasts'
import { isStaleWrite } from '@/services/ifMatch'
import { todayIsoDate } from '@/utils/datetime'

const { t, te } = useI18n()
const toasts = useToasts()
// set again on each tap: a page left open past midnight reads and rates the new day
const day = ref(todayIsoDate())
const read = useFatigueQuery(day)
const fatigue = useFatigueMutation()

const RATINGS = [1, 2, 3, 4, 5]

function todayRating(data: TrainingStatus): number | null {
  return data.recovery!.series.fatigue.find((p) => p.day === todayIsoDate())?.value ?? null
}

// Not held back until the day is read: offline or never opened, version 0 is right for a day never rated.
function rate(data: TrainingStatus, rating: number): void {
  day.value = todayIsoDate()
  fatigue.mutate(
    {
      day: day.value,
      ...fatigueTap(rating, day.value, read.data.value, todayRating(data)),
    },
    {
      onError: (error) => {
        if (isStaleWrite(error)) toasts.error(t('app.staleError'))
      },
    },
  )
}

/** The advice is the one of the status, so that the two pages never disagree. */
function advice(data: TrainingStatus): string[] {
  const { caution, tone, code } = data.status
  if (caution) return [t('trainingStatus.overview.cautionAction')]
  const key = `trainingStatus.status.${code}.action`
  return tone !== 'ok' && te(key) ? [t(key)] : []
}

function verdict(data: TrainingStatus) {
  const { unusual, tracked, hrv } = data.recovery!
  if (tracked === 0)
    return { tone: 'neutral' as const, title: t('trainingStatus.recovery.missing'), lines: [] }
  if (unusual.length === 0)
    return {
      tone: 'good' as const,
      title: t('trainingStatus.recovery.allNormal'),
      lines: [t('trainingStatus.recovery.markersChecked', tracked), ...advice(data)],
    }
  const [first] = unusual
  const side = first === 'hrv' && hrv?.above ? 'hrvAbove' : first
  return {
    tone: 'warn' as const,
    title:
      unusual.length === 1
        ? t(`trainingStatus.recovery.off.${side}`)
        : t('trainingStatus.recovery.someOff', unusual.length),
    lines: [
      ...(unusual.length > 1
        ? [unusual.map((key) => t(`trainingStatus.recovery.names.${key}`)).join(', ')]
        : []),
      ...advice(data),
    ],
  }
}

function hours(points: SeriesPoint[]): SeriesPoint[] {
  return points.map((p) => ({ day: p.day, value: p.value / 3600 }))
}

/** Seven-day rolling mean, the form in which these markers are meaningful. */
function rolling(points: SeriesPoint[], transform = (v: number) => v): (number | null)[] {
  return points.map((point, i) => {
    const from = toTime(point.day) - 6.5 * 86_400_000
    const window = points.slice(Math.max(0, i - 6), i + 1).filter((p) => toTime(p.day) >= from)
    if (window.length < 3) return null
    return window.reduce((sum, p) => sum + transform(p.value), 0) / window.length
  })
}

function chart(points: SeriesPoint[], label: string, color: string, log = false) {
  const back = (v: number) => (log ? Math.exp(v) : v)
  const mean = rolling(points, log ? Math.log : (v) => v).map((v) => (v === null ? null : back(v)))
  const series = []
  if (points.some((p) => p.low != null && p.high != null)) {
    series.push({
      key: 'band',
      label: '',
      color: 'var(--muted-foreground)',
      type: 'band' as const,
      values: [],
      low: points.map((p) => p.low ?? null),
      high: points.map((p) => p.high ?? null),
      silent: true,
    })
  }
  series.push(
    {
      key: 'night',
      label: t('trainingStatus.recovery.nightly'),
      color: 'var(--muted-foreground)',
      type: 'dots' as const,
      values: points.map((p) => p.value),
    },
    { key: 'mean', label, color, type: 'line' as const, values: mean },
  )
  return { times: points.map((p) => toTime(p.day)), series }
}

function hrvRange(marker: Marker): string {
  if (marker.low == null || marker.high == null) return t('trainingStatus.recovery.hrvNoRange')
  return t('trainingStatus.recovery.hrvRange', {
    low: Math.round(Math.exp(marker.low)),
    high: Math.round(Math.exp(marker.high)),
  })
}

function hrvPlace(marker: Marker): string {
  if (marker.below) return t('trainingStatus.recovery.below')
  if (marker.above) return t('trainingStatus.recovery.above')
  return t('trainingStatus.recovery.inside')
}
</script>

<template>
  <StatusGate
    :title="t('trainingStatus.recovery.title')"
    :subtitle="t('trainingStatus.recovery.subtitle')"
  >
    <template #default="{ data }">
      <VerdictCard v-bind="verdict(data)" />

      <div class="grid grid-cols-2 gap-3 sm:grid-cols-3">
        <StatTile
          :label="t('trainingStatus.recovery.hrv')"
          :value="
            data.recovery!.hrv
              ? withUnit(formatNumber(Math.exp(data.recovery!.hrv.recent)), 'ms')
              : '–'
          "
          :hint="
            data.recovery!.hrv ? hrvRange(data.recovery!.hrv) : t('trainingStatus.recovery.missing')
          "
        >
          <Badge
            v-if="data.recovery!.hrv && data.recovery!.hrv.low != null"
            :variant="data.recovery!.unusual.includes('hrv') ? 'warning' : 'secondary'"
            class="mt-1 self-start"
          >
            {{ hrvPlace(data.recovery!.hrv) }}
          </Badge>
        </StatTile>
        <StatTile
          :label="t('trainingStatus.recovery.restingHr')"
          :value="
            data.recovery!.resting_hr
              ? withUnit(formatNumber(data.recovery!.resting_hr.recent), 'bpm')
              : '–'
          "
          :hint="
            data.recovery!.resting_hr
              ? t('trainingStatus.recovery.baseline', {
                  value: withUnit(formatNumber(data.recovery!.resting_hr.baseline!), 'bpm'),
                })
              : t('trainingStatus.recovery.missing')
          "
        >
          <Badge
            v-if="data.recovery!.resting_hr"
            :variant="data.recovery!.unusual.includes('resting_hr') ? 'warning' : 'secondary'"
            class="mt-1 self-start"
          >
            {{
              data.recovery!.unusual.includes('resting_hr')
                ? t('trainingStatus.recovery.elevated')
                : t('trainingStatus.recovery.usual')
            }}
          </Badge>
        </StatTile>
        <StatTile
          class="col-span-2 sm:col-span-1"
          :label="t('trainingStatus.recovery.sleep')"
          :value="data.recovery!.sleep ? formatHours(data.recovery!.sleep.recent) : '–'"
          :hint="
            data.recovery!.sleep
              ? t('trainingStatus.recovery.baseline', {
                  value: formatHours(data.recovery!.sleep.baseline!),
                })
              : t('trainingStatus.recovery.missing')
          "
        >
          <Badge
            v-if="data.recovery!.sleep"
            :variant="data.recovery!.unusual.includes('sleep') ? 'warning' : 'secondary'"
            class="mt-1 self-start"
          >
            {{
              data.recovery!.sleep.below_usual
                ? t('trainingStatus.recovery.belowUsual')
                : data.recovery!.sleep.short
                  ? t('trainingStatus.recovery.short', {
                      hours: data.recovery!.sleep.short_hours,
                    })
                  : t('trainingStatus.recovery.usual')
            }}
          </Badge>
        </StatTile>
      </div>

      <Card class="flex flex-col gap-2">
        <h3 class="text-card-heading">{{ t('trainingStatus.fatigue.title') }}</h3>
        <!-- not `grid-cols-5`: its `minmax(0,1fr)` lets a column shrink below its longest word and cut it -->
        <div class="grid grid-cols-[repeat(5,1fr)] gap-1.5" data-test="fatigue-levels">
          <Button
            v-for="rating in RATINGS"
            :key="rating"
            :variant="todayRating(data) === rating ? 'default' : 'outline'"
            class="h-auto flex-col justify-start gap-0 px-1 py-1.5"
            :class="{ 'border border-primary': todayRating(data) === rating }"
            :disabled="fatigue.isPending.value"
            @click="rate(data, rating)"
          >
            <span class="font-medium">{{ rating }}</span>
            <span class="text-center text-micro font-normal whitespace-normal">{{
              t(`trainingStatus.fatigue.levels.${rating}.label`)
            }}</span>
          </Button>
        </div>
        <p v-if="todayRating(data)" class="text-hint">
          {{ t(`trainingStatus.fatigue.levels.${todayRating(data)}.description`) }}
        </p>
      </Card>

      <Card v-if="data.recovery!.series.hrv.length > 3" class="flex flex-col gap-3">
        <h3 class="text-card-heading">{{ t('trainingStatus.recovery.hrvChart') }}</h3>
        <TimeChart
          v-bind="
            chart(
              data.recovery!.series.hrv,
              t('trainingStatus.recovery.mean7'),
              'var(--color-info)',
              true,
            )
          "
          :height="240"
          :format="(v: number) => withUnit(formatNumber(v), 'ms')"
          :label="t('trainingStatus.recovery.hrvChart')"
        />
      </Card>

      <Card v-if="data.recovery!.series.resting_hr.length > 3" class="flex flex-col gap-3">
        <h3 class="text-card-heading">{{ t('trainingStatus.recovery.restingChart') }}</h3>
        <TimeChart
          v-bind="
            chart(
              data.recovery!.series.resting_hr,
              t('trainingStatus.recovery.mean7'),
              'var(--color-hr)',
            )
          "
          :height="220"
          :format="(v: number) => withUnit(formatNumber(v), 'bpm')"
          :label="t('trainingStatus.recovery.restingChart')"
        />
      </Card>

      <Card v-if="data.recovery!.series.sleep.length > 3" class="flex flex-col gap-3">
        <h3 class="text-card-heading">{{ t('trainingStatus.recovery.sleepChart') }}</h3>
        <TimeChart
          v-bind="
            chart(
              hours(data.recovery!.series.sleep),
              t('trainingStatus.recovery.mean7'),
              'var(--primary)',
            )
          "
          :height="220"
          :format="(v: number) => formatHours(v * 3600)"
          :label="t('trainingStatus.recovery.sleepChart')"
        />
      </Card>
    </template>
  </StatusGate>
</template>
