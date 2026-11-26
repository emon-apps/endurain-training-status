<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import type { Activity, ActivityLap } from '@/features/activities/types'
import type { FormattedMetric, Units } from '@/features/activities/utils/format'

import { activityTypeIsSwimming, lapCyclesLabelKey } from '@/features/activities/utils/activityType'
import {
  cadenceUnitLabel,
  formatDistance,
  formatElevation,
  formatHmsDuration,
} from '@/features/activities/utils/format'
import {
  FAST_INTENSITY,
  lapIntensities,
  normalizeLaps,
  summarizeActiveLaps,
  summarizeLaps,
} from '@/features/activities/utils/laps'
import { formatLapTempo } from '@/features/activities/utils/metrics'

import { useUnitFormat } from '@/composables/useUnitFormat'
import { formatNumber } from '@/utils/formatNumber'

const props = defineProps<{
  laps: ActivityLap[]
  activity: Activity
  units: Units
  /** Flat pace (s/km) from which laps were labelled fast, when they were. */
  fastPace?: number | null
}>()

const emit = defineEmits<{
  /** Laps to point out elsewhere on the page: the picked ones, else those of the kind on screen. */
  highlight: [ids: string[]]
}>()

const { t, te } = useI18n()
const { unitLabel, formatMetric } = useUnitFormat()

/** Renders a split metric as `value unit`, or `--` when the lap has no reading. */
function metricLabel(metric: FormattedMetric | null): string {
  return metric === null ? '--' : formatMetric(metric)
}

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

// The view is everything, one kind of lap, or the laps picked by hand.
const PICKED = Symbol('picked')
const intensities = computed(() => lapIntensities(props.laps))
const view = ref<string | typeof PICKED | null>(null)
const picked = ref(new Set<string>())

watch(
  () => props.activity.id,
  () => {
    view.value = null
    picked.value = new Set()
  },
)

function togglePicked(id: string) {
  const next = new Set(picked.value)
  if (!next.delete(id)) {
    next.add(id)
  }
  picked.value = next
  if (next.size === 0 && view.value === PICKED) {
    view.value = null
  }
}

function clearPicked() {
  picked.value = new Set()
  if (view.value === PICKED) {
    view.value = null
  }
}

// Naming the kind on every row only helps while several kinds are shown.
const showIntensity = computed(
  () => hasIntensity.value && (view.value === null || view.value === PICKED),
)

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
    distance: metricLabel(
      formatDistance(summary.totalDistance, props.activity.activityType, props.units),
    ),
    time: formatHmsDuration(summary.totalElapsedTime),
    tempo: metricLabel(
      formatLapTempo(summary.avgPace, summary.avgSpeed, props.activity.activityType, props.units),
    ),
  }
})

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
    pace: metricLabel(
      formatLapTempo(props.fastPace / 1000, 1000 / props.fastPace, type, props.units),
    ),
  })
})

/** A figure and its unit, kept apart so that narrow screens can drop the unit. */
interface Cell {
  value: string
  unit: string
}

function cell(metric: FormattedMetric | null): Cell {
  if (metric === null) {
    return { value: '--', unit: '' }
  }
  return { value: metric.value, unit: metric.unit ? ` ${unitLabel(metric.unit)}` : '' }
}

function cadenceCell(raw: number | null): Cell {
  if (!raw) {
    return { value: '--', unit: '' }
  }
  const type = props.activity.activityType
  const unit = t(`activities.laps.cadenceUnits.${cadenceUnitLabel(type)}`)
  return { value: formatNumber(raw), unit: ` ${unit}` }
}

function hrCell(bpm: number | null): Cell {
  return bpm === null
    ? { value: '--', unit: '' }
    : { value: `${Math.round(bpm)}`, unit: ` ${unitLabel('bpm')}` }
}

interface LapRow {
  id: string
  index: number
  intensity: string | null
  distance: Cell
  time: string
  tempo: Cell
  /** Relative-pace score (0–100), or `null` when the lap has no pace. */
  tempoScore: number | null
  elevation: string
  strokeRate: string
  cycles: string
  cadence: Cell
  hr: Cell
  maxHr: Cell
  isRest: boolean
}

const allRows = computed<LapRow[]>(() =>
  normalized.value.map((entry, index) => {
    const lap = entry.lap
    return {
      id: lap.id,
      index: index + 1,
      intensity: lap.intensity,
      distance: cell(formatDistance(lap.totalDistance, props.activity.activityType, props.units)),
      time: formatHmsDuration(lap.totalElapsedTime),
      // Rest laps record idle drift, so their pace is meaningless — blank it.
      tempo: cell(
        entry.isRest
          ? null
          : formatLapTempo(
              lap.enhancedAvgPace,
              lap.enhancedAvgSpeed,
              props.activity.activityType,
              props.units,
            ),
      ),
      tempoScore: entry.isRest ? null : entry.normalizedScore,
      elevation:
        lap.totalAscent === null
          ? '--'
          : metricLabel(formatElevation(lap.totalAscent, props.units)),
      strokeRate: lap.avgCadence === null ? '--' : formatNumber(lap.avgCadence),
      cycles: lap.totalCycles === null ? '--' : `${lap.totalCycles}`,
      cadence: cadenceCell(lap.avgCadence),
      hr: hrCell(lap.avgHeartRate),
      maxHr: hrCell(lap.maxHeartRate),
      isRest: entry.isRest,
    }
  }),
)

const rows = computed(() => {
  if (view.value === null) {
    return allRows.value
  }
  if (view.value === PICKED) {
    return allRows.value.filter((row) => picked.value.has(row.id))
  }
  return allRows.value.filter((row) => row.intensity === view.value)
})

const highlighted = computed(() => {
  if (picked.value.size > 0) {
    return allRows.value.filter((row) => picked.value.has(row.id)).map((row) => row.id)
  }
  return view.value === null ? [] : rows.value.map((row) => row.id)
})
watch(highlighted, (ids) => emit('highlight', ids), { immediate: true })

const allShownPicked = computed(
  () => rows.value.length > 0 && rows.value.every((row) => picked.value.has(row.id)),
)

function toggleAllShown() {
  const next = new Set(picked.value)
  const remove = allShownPicked.value
  for (const row of rows.value) {
    if (remove) {
      next.delete(row.id)
    } else {
      next.add(row.id)
    }
  }
  picked.value = next
  if (next.size === 0 && view.value === PICKED) {
    view.value = null
  }
}

// Totals follow what is on screen, and narrow to the picked laps as soon as there are some.
const footer = computed(() => {
  const pickedShown = rows.value.filter((row) => picked.value.has(row.id))
  const onPicked = pickedShown.length > 0
  const counted = onPicked ? pickedShown : rows.value
  if (counted.length < (onPicked ? 1 : 2)) {
    return null
  }
  const ids = new Set(counted.map((row) => row.id))
  const summary = summarizeLaps(props.laps.filter((lap) => ids.has(lap.id)))
  const type = props.activity.activityType
  return {
    label: t(
      onPicked ? 'activities.laps.summaryPicked' : 'activities.laps.summary',
      { count: counted.length },
      counted.length,
    ),
    distance: cell(
      summary.totalDistance === null
        ? null
        : formatDistance(summary.totalDistance, type, props.units),
    ),
    time: summary.totalElapsedTime === null ? '--' : formatHmsDuration(summary.totalElapsedTime),
    tempo: cell(formatLapTempo(summary.avgPace, summary.avgSpeed, type, props.units)),
    elevation:
      summary.totalAscent === null
        ? '--'
        : metricLabel(formatElevation(summary.totalAscent, props.units)),
    strokeRate: summary.avgCadence === null ? '--' : `${Math.round(summary.avgCadence)}`,
    cycles: summary.totalCycles === null ? '--' : `${summary.totalCycles}`,
    cadence: cadenceCell(summary.avgCadence),
    hr: hrCell(summary.avgHeartRate),
    maxHr: hrCell(summary.maxHeartRate),
  }
})

const chipClass = (active: boolean) =>
  active
    ? 'border-primary bg-primary text-primary-foreground'
    : 'border-border text-muted-foreground hover:text-foreground'
</script>

<template>
  <div>
    <p v-if="activeSummary" class="text-caption mb-2 text-muted-foreground">
      {{ t('activities.laps.activeSummary') }}:
      <span class="text-foreground">{{ activeSummary.distance }}</span>
      · <span class="text-foreground">{{ activeSummary.time }}</span> ·
      <span class="text-foreground">{{ activeSummary.tempo }}</span>
    </p>
    <div
      v-if="intensities.length > 1 || picked.size > 0"
      class="mb-3 flex flex-wrap items-center gap-2"
    >
      <button
        v-for="option in [null, ...intensities]"
        :key="option ?? 'all'"
        type="button"
        class="text-caption rounded-full border px-3 py-1 transition-colors"
        :class="chipClass(view === option)"
        :aria-pressed="view === option"
        @click="view = option"
      >
        {{ option === null ? t('activities.laps.allLaps') : intensityLabel(option) }}
      </button>
      <template v-if="picked.size > 0">
        <button
          type="button"
          class="text-caption rounded-full border px-3 py-1 transition-colors"
          :class="chipClass(view === PICKED)"
          :aria-pressed="view === PICKED"
          @click="view = PICKED"
        >
          {{ t('activities.laps.picked', { count: picked.size }) }}
        </button>
        <button
          type="button"
          class="text-hint underline underline-offset-2 hover:text-foreground"
          @click="clearPicked"
        >
          {{ t('activities.laps.clearPicked') }}
        </button>
      </template>
    </div>
    <p v-if="fastNote" class="text-hint mb-2">{{ fastNote }}</p>
    <div class="overflow-x-auto">
      <table class="w-full border-collapse text-meta sm:min-w-[28rem]">
        <thead>
          <tr class="text-caption border-b border-border text-left">
            <th class="w-6 py-2 pe-2">
              <input
                type="checkbox"
                class="size-4 align-middle accent-primary"
                :checked="allShownPicked"
                :aria-label="t('activities.laps.pickAll')"
                @change="toggleAllShown"
              />
            </th>
            <th class="py-2 pe-2 font-medium sm:pe-3">{{ t('activities.laps.lap') }}</th>
            <th v-if="showIntensity" class="hidden py-2 pe-3 font-medium sm:table-cell">
              {{ t('activities.laps.intensity') }}
            </th>
            <th class="py-2 pe-2 font-medium sm:pe-3">
              <span class="sm:hidden">{{ t('activities.laps.distanceShort') }}</span>
              <span class="hidden sm:inline">{{ t('activities.laps.distance') }}</span>
            </th>
            <th class="py-2 pe-2 font-medium sm:pe-3">{{ t('activities.laps.time') }}</th>
            <th class="py-2 pe-2 font-medium sm:pe-3">{{ t('activities.laps.tempo') }}</th>
            <th v-if="showElevation" class="hidden py-2 pe-3 font-medium sm:table-cell">
              {{ t('activities.laps.elevation') }}
            </th>
            <th v-if="showStrokeRate" class="py-2 pe-2 font-medium sm:pe-3">
              {{ t('activities.laps.strokeRate') }}
            </th>
            <th class="hidden py-2 pe-3 font-medium sm:table-cell">{{ t(cyclesLabelKey) }}</th>
            <th v-if="showCadence" class="py-2 pe-2 font-medium sm:pe-3">
              <span class="sm:hidden">{{ t('activities.laps.cadenceShort') }}</span>
              <span class="hidden sm:inline">{{ t('activities.laps.cadence') }}</span>
            </th>
            <th class="py-2 pe-2 font-medium sm:pe-3">{{ t('activities.laps.avgHr') }}</th>
            <th v-if="showMaxHr" class="py-2 font-medium">{{ t('activities.laps.maxHr') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in rows"
            :key="row.id"
            class="cursor-pointer border-b border-border/60 last:border-0"
            :class="[
              row.isRest ? 'text-muted-foreground opacity-60' : '',
              picked.has(row.id) ? 'bg-muted/60' : '',
            ]"
            @click="togglePicked(row.id)"
          >
            <td class="py-2 pe-2">
              <input
                type="checkbox"
                class="size-4 align-middle accent-primary"
                :checked="picked.has(row.id)"
                :aria-label="t('activities.laps.pickLap', { lap: row.index })"
                @click.stop
                @change="togglePicked(row.id)"
              />
            </td>
            <td class="py-2 pe-2 font-medium text-foreground sm:pe-3">
              {{ row.index }}
              <span
                v-if="showIntensity"
                class="text-micro block font-normal text-muted-foreground sm:hidden"
              >
                {{ intensityLabel(row.intensity) }}
              </span>
            </td>
            <td v-if="showIntensity" class="hidden py-2 pe-3 text-muted-foreground sm:table-cell">
              {{ intensityLabel(row.intensity) }}
            </td>
            <td class="py-2 pe-2 whitespace-nowrap text-foreground sm:pe-3">
              {{ row.distance.value }}<span class="hidden sm:inline">{{ row.distance.unit }}</span>
            </td>
            <td class="py-2 pe-2 text-foreground sm:pe-3">{{ row.time }}</td>
            <td class="py-2 pe-2 whitespace-nowrap text-foreground sm:pe-3">
              <span>
                {{ row.tempo.value }}<span class="hidden sm:inline">{{ row.tempo.unit }}</span>
              </span>
              <span
                v-if="row.tempoScore !== null"
                class="mt-1 block h-1 w-10 overflow-hidden rounded-full bg-muted sm:w-16"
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
            <td v-if="showElevation" class="hidden py-2 pe-3 text-muted-foreground sm:table-cell">
              {{ row.elevation }}
            </td>
            <td v-if="showStrokeRate" class="py-2 pe-2 text-muted-foreground sm:pe-3">
              {{ row.strokeRate }}
            </td>
            <td class="hidden py-2 pe-3 text-muted-foreground sm:table-cell">{{ row.cycles }}</td>
            <td
              v-if="showCadence"
              class="py-2 pe-2 whitespace-nowrap text-muted-foreground sm:pe-3"
            >
              {{ row.cadence.value }}<span class="hidden sm:inline">{{ row.cadence.unit }}</span>
            </td>
            <td class="py-2 pe-2 whitespace-nowrap text-muted-foreground sm:pe-3">
              {{ row.hr.value }}<span class="hidden sm:inline">{{ row.hr.unit }}</span>
            </td>
            <td v-if="showMaxHr" class="py-2 whitespace-nowrap text-muted-foreground">
              {{ row.maxHr.value }}<span class="hidden sm:inline">{{ row.maxHr.unit }}</span>
            </td>
          </tr>
        </tbody>
        <tfoot v-if="footer">
          <tr class="border-t border-border font-medium text-foreground">
            <td class="py-2 pe-2 sm:pe-3" colspan="2">{{ footer.label }}</td>
            <td v-if="showIntensity" class="hidden py-2 pe-3 sm:table-cell" />
            <td class="py-2 pe-2 whitespace-nowrap sm:pe-3">
              {{ footer.distance.value
              }}<span class="hidden sm:inline">{{ footer.distance.unit }}</span>
            </td>
            <td class="py-2 pe-2 sm:pe-3">{{ footer.time }}</td>
            <td class="py-2 pe-2 whitespace-nowrap sm:pe-3">
              {{ footer.tempo.value }}<span class="hidden sm:inline">{{ footer.tempo.unit }}</span>
            </td>
            <td v-if="showElevation" class="hidden py-2 pe-3 sm:table-cell">
              {{ footer.elevation }}
            </td>
            <td v-if="showStrokeRate" class="py-2 pe-2 sm:pe-3">{{ footer.strokeRate }}</td>
            <td class="hidden py-2 pe-3 sm:table-cell">{{ footer.cycles }}</td>
            <td v-if="showCadence" class="py-2 pe-2 whitespace-nowrap sm:pe-3">
              {{ footer.cadence.value
              }}<span class="hidden sm:inline">{{ footer.cadence.unit }}</span>
            </td>
            <td class="py-2 pe-2 whitespace-nowrap sm:pe-3">
              {{ footer.hr.value }}<span class="hidden sm:inline">{{ footer.hr.unit }}</span>
            </td>
            <td v-if="showMaxHr" class="py-2 whitespace-nowrap">
              {{ footer.maxHr.value }}<span class="hidden sm:inline">{{ footer.maxHr.unit }}</span>
            </td>
          </tr>
        </tfoot>
      </table>
    </div>
  </div>
</template>
