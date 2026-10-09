<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import type { Activity, ActivityLap } from '@/features/activities/types'
import type { Units } from '@/features/activities/utils/format'

import { activityTypeIsSwimming, lapCyclesLabelKey } from '@/features/activities/utils/activityType'
import {
  cadenceUnitLabel,
  combineMetric,
  formatDistance,
  formatElevation,
  formatHmsDuration,
  presentCadence,
} from '@/features/activities/utils/format'
import {
  FAST_INTENSITY,
  lapIntensities,
  normalizeLaps,
  summarizeActiveLaps,
  summarizeLaps,
} from '@/features/activities/utils/laps'
import { formatLapTempo } from '@/features/activities/utils/metrics'

const props = defineProps<{
  laps: ActivityLap[]
  activity: Activity
  units: Units
  /** Flat pace (s/km) from which laps were labelled fast, when they were. */
  fastPace?: number | null
}>()

const { t, te } = useI18n()

const isSwimming = computed(() => activityTypeIsSwimming(props.activity.activityType))
// Swimming hides elevation and shows stroke rate in its place (v1 parity).
const showElevation = computed(() => !isSwimming.value)
const showStrokeRate = computed(() => isSwimming.value)
const showCadence = computed(() => !isSwimming.value && props.laps.some((lap) => lap.avgCadence))
const showMaxHr = computed(() => props.laps.some((lap) => lap.maxHeartRate !== null))
// FIT total_cycles means different things per sport (strokes, revolutions,
// strides, jumps); label the column accordingly.
const cyclesLabelKey = computed(() => lapCyclesLabelKey(props.activity.activityType))

const normalized = computed(() => normalizeLaps(props.laps, props.activity.activityType))
const hasIntensity = computed(() => normalized.value.some((entry) => entry.lap.intensity !== null))
// Any rest lap, whether flagged via FIT intensity or the swim heuristic. Swim
// rests carry no intensity field, so gating on hasIntensity alone would hide the
// active-total breakdown for swims — use this instead.
const hasRest = computed(() => normalized.value.some((entry) => entry.isRest))

// One filter per kind of lap, offered once the activity has at least two.
const intensities = computed(() => lapIntensities(props.laps))
const selected = ref<string | null>(null)

function intensityLabel(intensity: string | null): string {
  if (intensity === null) {
    return '--'
  }
  const key = `activities.laps.intensities.${intensity}`
  return te(key) ? t(key) : intensity
}

// Says where the "fast" label comes from, since the watch did not give it.
const fastNote = computed(() => {
  if (!props.fastPace || !intensities.value.includes(FAST_INTENSITY)) {
    return null
  }
  const type = props.activity.activityType
  return t('activities.laps.fastNote', {
    pace: formatLapTempo(props.fastPace / 1000, 1000 / props.fastPace, type, props.units),
  })
})

function formatCadence(raw: number | null): string {
  if (!raw) {
    return '--'
  }
  const type = props.activity.activityType
  return `${Math.round(presentCadence(raw, type))} ${cadenceUnitLabel(type)}`
}

function formatHr(bpm: number | null): string {
  return bpm === null ? '--' : `${Math.round(bpm)} bpm`
}

// Active-only totals, shown only when the activity distinguishes rest laps
// (otherwise the header already covers the same numbers).
const activeSummary = computed(() => {
  if (!hasRest.value || intensities.value.length > 1) {
    return null
  }
  const summary = summarizeActiveLaps(props.laps, props.activity.activityType)
  if (summary === null) {
    return null
  }
  return {
    distance: combineMetric(
      formatDistance(summary.totalDistance, props.activity.activityType, props.units),
    ),
    time: formatHmsDuration(summary.totalElapsedTime),
    tempo: formatLapTempo(
      summary.avgPace,
      summary.avgSpeed,
      props.activity.activityType,
      props.units,
    ),
  }
})

interface LapRow {
  id: number
  index: number
  intensity: string | null
  distance: string
  time: string
  tempo: string
  /** Relative-pace score (0–100), or `null` when the lap has no pace. */
  tempoScore: number | null
  elevation: string
  strokeRate: string
  cycles: string
  cadence: string
  hr: string
  maxHr: string
  isRest: boolean
}

const allRows = computed<LapRow[]>(() =>
  normalized.value.map((entry, index) => {
    const lap = entry.lap
    return {
      id: lap.id,
      index: index + 1,
      intensity: lap.intensity,
      distance: combineMetric(
        formatDistance(lap.totalDistance, props.activity.activityType, props.units),
      ),
      time: formatHmsDuration(lap.totalElapsedTime),
      // Rest laps record idle drift, so their pace is meaningless — blank it.
      tempo: entry.isRest
        ? '--'
        : formatLapTempo(
            lap.enhancedAvgPace,
            lap.enhancedAvgSpeed,
            props.activity.activityType,
            props.units,
          ),
      tempoScore: entry.isRest ? null : entry.normalizedScore,
      elevation:
        lap.totalAscent === null
          ? '--'
          : combineMetric(formatElevation(lap.totalAscent, props.units)),
      strokeRate: lap.avgCadence === null ? '--' : `${Math.round(lap.avgCadence)}`,
      cycles: lap.totalCycles === null ? '--' : `${lap.totalCycles}`,
      cadence: formatCadence(lap.avgCadence),
      hr: formatHr(lap.avgHeartRate),
      maxHr: formatHr(lap.maxHeartRate),
      isRest: entry.isRest,
    }
  }),
)

const rows = computed(() =>
  selected.value === null
    ? allRows.value
    : allRows.value.filter((row) => row.intensity === selected.value),
)

const footer = computed(() => {
  if (rows.value.length < 2) {
    return null
  }
  const shown = new Set(rows.value.map((row) => row.id))
  const summary = summarizeLaps(props.laps.filter((lap) => shown.has(lap.id)))
  const type = props.activity.activityType
  return {
    count: rows.value.length,
    distance:
      summary.totalDistance === null
        ? '--'
        : combineMetric(formatDistance(summary.totalDistance, type, props.units)),
    time: summary.totalElapsedTime === null ? '--' : formatHmsDuration(summary.totalElapsedTime),
    tempo: formatLapTempo(summary.avgPace, summary.avgSpeed, type, props.units),
    elevation:
      summary.totalAscent === null
        ? '--'
        : combineMetric(formatElevation(summary.totalAscent, props.units)),
    strokeRate: summary.avgCadence === null ? '--' : `${Math.round(summary.avgCadence)}`,
    cycles: summary.totalCycles === null ? '--' : `${summary.totalCycles}`,
    cadence: formatCadence(summary.avgCadence),
    hr: formatHr(summary.avgHeartRate),
    maxHr: formatHr(summary.maxHeartRate),
  }
})
</script>

<template>
  <div>
    <p v-if="activeSummary" class="text-caption mb-2 text-muted-foreground">
      {{ t('activities.laps.activeSummary') }}:
      <span class="text-foreground">{{ activeSummary.distance }}</span>
      · <span class="text-foreground">{{ activeSummary.time }}</span> ·
      <span class="text-foreground">{{ activeSummary.tempo }}</span>
    </p>
    <div v-if="intensities.length > 1" class="mb-3 flex flex-wrap gap-2">
      <button
        v-for="option in [null, ...intensities]"
        :key="option ?? 'all'"
        type="button"
        class="text-caption rounded-full border px-3 py-1 transition-colors"
        :class="
          selected === option
            ? 'border-primary bg-primary text-primary-foreground'
            : 'border-border text-muted-foreground hover:text-foreground'
        "
        :aria-pressed="selected === option"
        @click="selected = option"
      >
        {{ option === null ? t('activities.laps.allLaps') : intensityLabel(option) }}
      </button>
    </div>
    <p v-if="fastNote" class="text-caption mb-2 text-muted-foreground">{{ fastNote }}</p>
    <div class="overflow-x-auto">
      <table class="w-full min-w-[28rem] border-collapse text-meta">
        <thead>
          <tr class="text-caption border-b border-border text-left">
            <th class="py-2 pe-3 font-medium">{{ t('activities.laps.lap') }}</th>
            <th v-if="hasIntensity" class="py-2 pe-3 font-medium">
              {{ t('activities.laps.intensity') }}
            </th>
            <th class="py-2 pe-3 font-medium">{{ t('activities.laps.distance') }}</th>
            <th class="py-2 pe-3 font-medium">{{ t('activities.laps.time') }}</th>
            <th class="py-2 pe-3 font-medium">{{ t('activities.laps.tempo') }}</th>
            <th v-if="showElevation" class="py-2 pe-3 font-medium">
              {{ t('activities.laps.elevation') }}
            </th>
            <th v-if="showStrokeRate" class="py-2 pe-3 font-medium">
              {{ t('activities.laps.strokeRate') }}
            </th>
            <th class="py-2 pe-3 font-medium">{{ t(cyclesLabelKey) }}</th>
            <th v-if="showCadence" class="py-2 pe-3 font-medium">
              {{ t('activities.laps.cadence') }}
            </th>
            <th class="py-2 pe-3 font-medium">{{ t('activities.laps.hr') }}</th>
            <th v-if="showMaxHr" class="py-2 font-medium">{{ t('activities.laps.maxHr') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in rows"
            :key="row.id"
            class="border-b border-border/60 last:border-0"
            :class="row.isRest ? 'text-muted-foreground opacity-60' : ''"
          >
            <td class="py-2 pe-3 font-medium text-foreground">{{ row.index }}</td>
            <td v-if="hasIntensity" class="py-2 pe-3 text-muted-foreground">
              {{ intensityLabel(row.intensity) }}
            </td>
            <td class="py-2 pe-3 text-foreground">{{ row.distance }}</td>
            <td class="py-2 pe-3 text-foreground">{{ row.time }}</td>
            <td class="py-2 pe-3 text-foreground">
              <span>{{ row.tempo }}</span>
              <span
                v-if="row.tempoScore !== null"
                class="mt-1 block h-1 w-16 overflow-hidden rounded-full bg-muted"
                role="progressbar"
                :aria-valuenow="Math.round(row.tempoScore)"
                aria-valuemin="0"
                aria-valuemax="100"
              >
                <span
                  class="block h-full rounded-full bg-brand"
                  :style="{ width: `${row.tempoScore}%` }"
                />
              </span>
            </td>
            <td v-if="showElevation" class="py-2 pe-3 text-muted-foreground">
              {{ row.elevation }}
            </td>
            <td v-if="showStrokeRate" class="py-2 pe-3 text-muted-foreground">
              {{ row.strokeRate }}
            </td>
            <td class="py-2 pe-3 text-muted-foreground">{{ row.cycles }}</td>
            <td v-if="showCadence" class="py-2 pe-3 text-muted-foreground">{{ row.cadence }}</td>
            <td class="py-2 pe-3 text-muted-foreground">{{ row.hr }}</td>
            <td v-if="showMaxHr" class="py-2 text-muted-foreground">{{ row.maxHr }}</td>
          </tr>
        </tbody>
        <tfoot v-if="footer">
          <tr class="border-t border-border font-medium text-foreground">
            <td class="py-2 pe-3">{{ t('activities.laps.summary', { count: footer.count }) }}</td>
            <td v-if="hasIntensity" class="py-2 pe-3" />
            <td class="py-2 pe-3">{{ footer.distance }}</td>
            <td class="py-2 pe-3">{{ footer.time }}</td>
            <td class="py-2 pe-3">{{ footer.tempo }}</td>
            <td v-if="showElevation" class="py-2 pe-3">{{ footer.elevation }}</td>
            <td v-if="showStrokeRate" class="py-2 pe-3">{{ footer.strokeRate }}</td>
            <td class="py-2 pe-3">{{ footer.cycles }}</td>
            <td v-if="showCadence" class="py-2 pe-3">{{ footer.cadence }}</td>
            <td class="py-2 pe-3">{{ footer.hr }}</td>
            <td v-if="showMaxHr" class="py-2">{{ footer.maxHr }}</td>
          </tr>
        </tfoot>
      </table>
    </div>
  </div>
</template>
