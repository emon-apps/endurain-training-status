<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, useTemplateRef } from 'vue'
import { useI18n } from 'vue-i18n'

export interface ChartSeries {
  key: string
  label: string
  color: string
  type: 'line' | 'bars' | 'band' | 'dots'
  values: (number | null)[]
  /** Band only: lower and upper edges. */
  low?: (number | null)[]
  high?: (number | null)[]
  dashed?: boolean
  /** Leave the series out of the legend and tooltip (e.g. a band belonging to a line). */
  silent?: boolean
  /** Dots only: few points that matter one by one, drawn larger and over the lines. */
  strong?: boolean
}

const props = withDefaults(
  defineProps<{
    /** One timestamp (ms) per point, ascending. */
    times: number[]
    series: ChartSeries[]
    height?: number
    format?: (value: number) => string
    /** Smaller values at the top, for paces and race times. */
    invert?: boolean
    /** Start the value axis at zero. */
    zero?: boolean
    label: string
    /** Break lines and bands across gaps longer than this many days. */
    maxGapDays?: number
    /** Steps allowed between graduations, ascending (e.g. whole minutes for race times). */
    steps?: number[]
    /** Cut the bars above this share of their values, so that one huge day does not flatten the rest. */
    capQuantile?: number
  }>(),
  {
    height: 240,
    format: (value: number) => String(Math.round(value)),
    invert: false,
    zero: false,
    maxGapDays: 0,
    steps: undefined,
    capQuantile: undefined,
  },
)

const { locale } = useI18n()
const container = useTemplateRef<HTMLElement>('container')
const width = ref(640)
const hover = ref<number | null>(null)
let observer: ResizeObserver | null = null

onMounted(() => {
  if (!container.value) return
  width.value = container.value.clientWidth || 640
  observer = new ResizeObserver(([entry]) => {
    width.value = entry?.contentRect.width || width.value
  })
  observer.observe(container.value)
})
onBeforeUnmount(() => observer?.disconnect())

const MARGIN = { top: 10, right: 12, bottom: 24, left: 46 }
const plotWidth = computed(() => Math.max(40, width.value - MARGIN.left - MARGIN.right))
const plotHeight = computed(() => props.height - MARGIN.top - MARGIN.bottom)

function finite(list: (number | null)[] | undefined): number[] {
  return (list ?? []).filter((v): v is number => v !== null && !Number.isNaN(v))
}

/** Height at which taller bars are cut, or null when nothing is cut. */
const cap = computed(() => {
  if (props.capQuantile === undefined) return null
  const bars = props.series
    .filter((s) => s.type === 'bars')
    .flatMap((s) => finite(s.values))
    .sort((a, b) => a - b)
  if (bars.length === 0) return null
  const others = props.series
    .filter((s) => s.type !== 'bars')
    .flatMap((s) => [...finite(s.values), ...finite(s.high)])
  const at = Math.max(bars[Math.floor(props.capQuantile * (bars.length - 1))] ?? 0, ...others)
  return at < (bars[bars.length - 1] ?? 0) ? at : null
})

const extent = computed(() => {
  let min = Infinity
  let max = -Infinity
  for (const s of props.series) {
    for (const list of [s.values, s.low, s.high]) {
      for (const v of finite(list)) {
        if (v < min) min = v
        if (v > max) max = v
      }
    }
  }
  if (min === Infinity) return { min: 0, max: 1 }
  if (cap.value !== null) max = cap.value
  if (props.zero) min = Math.min(0, min)
  if (min === max) max = min + 1
  // Room above a cut bar for its value.
  const pad = (max - min) * (cap.value !== null ? 0.12 : 0.06)
  return { min: props.zero ? min : min - pad, max: max + pad }
})

function niceStep(span: number, target: number): number {
  if (props.steps?.length) {
    return (
      props.steps.find((step) => span / step <= target + 1) ?? props.steps[props.steps.length - 1]!
    )
  }
  const raw = span / target
  const power = 10 ** Math.floor(Math.log10(raw))
  const ratio = raw / power
  const factor = ratio >= 5 ? 5 : ratio >= 2 ? 2 : 1
  return factor * power
}

const yTicks = computed(() => {
  const { min, max } = extent.value
  const step = niceStep(max - min, 4)
  const ticks: number[] = []
  for (let v = Math.ceil(min / step) * step; v <= max; v += step) ticks.push(v)
  return ticks
})

function at(i: number): number {
  return props.times[i] ?? 0
}

const t0 = computed(() => props.times[0] ?? 0)
const t1 = computed(() => props.times[props.times.length - 1] ?? 1)

function x(time: number): number {
  const span = t1.value - t0.value || 1
  return MARGIN.left + ((time - t0.value) / span) * plotWidth.value
}

function y(value: number): number {
  const { min, max } = extent.value
  const ratio = (value - min) / (max - min)
  return MARGIN.top + (props.invert ? ratio : 1 - ratio) * plotHeight.value
}

const allXTicks = computed(() => {
  const days = (t1.value - t0.value) / 86_400_000
  const ticks: { at: number; label: string }[] = []
  const start = new Date(t0.value)
  if (days > 800) {
    for (let year = start.getFullYear() + 1; ; year += 1) {
      const at = new Date(year, 0, 1).getTime()
      if (at > t1.value) break
      ticks.push({ at, label: String(year) })
    }
    return ticks
  }
  const stepMonths = days > 420 ? 3 : days > 200 ? 2 : days > 75 ? 1 : 0
  if (stepMonths === 0) {
    const stepDays = days > 30 ? 14 : 7
    for (let at = t0.value; at <= t1.value; at += stepDays * 86_400_000) {
      ticks.push({
        at,
        label: new Date(at).toLocaleDateString(locale.value, { day: 'numeric', month: 'short' }),
      })
    }
    return ticks
  }
  const cursor = new Date(start.getFullYear(), start.getMonth() + 1, 1)
  while (cursor.getTime() <= t1.value) {
    if (cursor.getMonth() % stepMonths === 0) {
      ticks.push({
        at: cursor.getTime(),
        label: cursor.toLocaleDateString(locale.value, {
          month: 'short',
          ...(cursor.getMonth() === 0 ? { year: '2-digit' } : {}),
        }),
      })
    }
    cursor.setMonth(cursor.getMonth() + 1)
  }
  return ticks
})

// Thin the date labels out when they would run into each other on a narrow chart.
const xTicks = computed(() => {
  const ticks = allXTicks.value
  const step = Math.ceil((ticks.length * 52) / plotWidth.value)
  return step > 1 ? ticks.filter((_, i) => i % step === 0) : ticks
})

function gapBefore(i: number): boolean {
  return props.maxGapDays > 0 && i > 0 && at(i) - at(i - 1) > props.maxGapDays * 86_400_000
}

function linePath(values: (number | null)[]): string {
  let path = ''
  let pen = false
  values.forEach((v, i) => {
    if (v === null || Number.isNaN(v)) {
      pen = false
      return
    }
    if (gapBefore(i)) pen = false
    path += `${pen ? 'L' : 'M'}${x(at(i)).toFixed(1)},${y(v).toFixed(1)}`
    pen = true
  })
  return path
}

function bandPath(low: (number | null)[], high: (number | null)[]): string {
  const parts: string[] = []
  let run: number[] = []
  const flush = () => {
    if (run.length > 1) {
      const top = run.map((i) => `${x(at(i)).toFixed(1)},${y(high[i] as number).toFixed(1)}`)
      const bottom = run
        .slice()
        .reverse()
        .map((i) => `${x(at(i)).toFixed(1)},${y(low[i] as number).toFixed(1)}`)
      parts.push(`M${top.join('L')}L${bottom.join('L')}Z`)
    }
    run = []
  }
  low.forEach((v, i) => {
    if (v === null || high[i] === null) {
      flush()
      return
    }
    if (gapBefore(i)) flush()
    run.push(i)
  })
  flush()
  return parts.join('')
}

function shown(value: number): number {
  return cap.value !== null ? Math.min(value, cap.value) : value
}

const CUT_LABEL_WIDTH = 36

/** Value of each cut bar, written above it. Of neighbours too close to both fit, the tallest stays. */
const cutLabels = computed(() => {
  const marks: { left: number; value: number }[] = []
  if (cap.value === null) return marks
  for (const s of props.series.filter((s) => s.type === 'bars')) {
    s.values.forEach((v, i) => {
      if (v === null || v <= cap.value!) return
      const half = CUT_LABEL_WIDTH / 2
      const left = Math.min(
        Math.max(x(at(i)), MARGIN.left + half),
        width.value - MARGIN.right - half,
      )
      const previous = marks[marks.length - 1]
      if (previous && left - previous.left < CUT_LABEL_WIDTH) {
        if (v > previous.value) marks[marks.length - 1] = { left, value: v }
      } else marks.push({ left, value: v })
    })
  }
  return marks
})

const barWidth = computed(() => {
  const slot = plotWidth.value / Math.max(1, props.times.length)
  return Math.max(1, Math.min(24, slot - (slot > 4 ? 2 : 0.5)))
})

const legend = computed(() => props.series.filter((s) => !s.silent))

function onMove(event: PointerEvent): void {
  if (!container.value || props.times.length === 0) return
  const rect = container.value.getBoundingClientRect()
  const px = event.clientX - rect.left
  const span = t1.value - t0.value || 1
  const time = t0.value + ((px - MARGIN.left) / plotWidth.value) * span
  let best = 0
  let distance = Infinity
  // Times are sorted, so a binary search would do; the lists are short enough for a scan.
  for (let i = 0; i < props.times.length; i += 1) {
    const d = Math.abs(at(i) - time)
    if (d < distance) {
      distance = d
      best = i
    }
  }
  hover.value = best
}

const tooltip = computed(() => {
  if (hover.value === null) return null
  const i = hover.value
  const rows = legend.value
    .map((s) => ({ label: s.label, color: s.color, value: s.values[i] }))
    .filter((row) => row.value !== null && !Number.isNaN(row.value))
  const left = x(at(i))
  return {
    left,
    flip: left > width.value * 0.6,
    date: new Date(at(i)).toLocaleDateString(locale.value, {
      day: 'numeric',
      month: 'short',
      year: 'numeric',
    }),
    rows,
  }
})
</script>

<template>
  <div class="flex flex-col gap-2">
    <ul v-if="legend.length > 1" class="flex flex-wrap gap-x-4 gap-y-1 text-caption">
      <li v-for="s in legend" :key="s.key" class="flex items-center gap-1.5">
        <span
          class="inline-block shrink-0"
          :class="
            s.type === 'bars'
              ? 'size-2.5 rounded-xs'
              : s.type === 'dots'
                ? 'size-2 rounded-full'
                : 'h-0.5 w-4 rounded-full'
          "
          :style="{ backgroundColor: s.color }"
          aria-hidden="true"
        />
        <span>{{ s.label }}</span>
      </li>
    </ul>

    <div
      ref="container"
      class="relative w-full min-w-0 touch-pan-y"
      data-swipe="chart"
      :style="{ height: `${height}px` }"
      @pointerdown="onMove"
      @pointermove="onMove"
      @pointerleave="hover = null"
    >
      <svg :width="width" :height="height" role="img" :aria-label="label" class="block">
        <g class="text-muted-foreground" font-size="11">
          <template v-for="tick in yTicks" :key="`y${tick}`">
            <line
              :x1="MARGIN.left"
              :x2="width - MARGIN.right"
              :y1="y(tick)"
              :y2="y(tick)"
              class="stroke-border"
              stroke-width="1"
            />
            <text :x="MARGIN.left - 6" :y="y(tick) + 4" text-anchor="end" fill="currentColor">
              {{ format(tick) }}
            </text>
          </template>
          <text
            v-for="tick in xTicks"
            :key="`x${tick.at}`"
            :x="x(tick.at)"
            :y="height - 6"
            text-anchor="middle"
            fill="currentColor"
          >
            {{ tick.label }}
          </text>
        </g>

        <template v-for="s in series" :key="s.key">
          <path
            v-if="s.type === 'band' && s.low && s.high"
            :d="bandPath(s.low, s.high)"
            :fill="s.color"
            fill-opacity="0.14"
          />
          <g v-else-if="s.type === 'bars'">
            <template v-for="(v, i) in s.values" :key="i">
              <rect
                v-if="v"
                :x="x(at(i)) - barWidth / 2"
                :y="Math.min(y(shown(v)), y(0))"
                :width="barWidth"
                :height="Math.abs(y(0) - y(shown(v)))"
                :rx="Math.min(4, barWidth / 2)"
                :fill="s.color"
                :fill-opacity="hover === i ? 1 : 0.75"
              />
            </template>
          </g>
          <path
            v-else-if="s.type === 'line'"
            :d="linePath(s.values)"
            fill="none"
            :stroke="s.color"
            stroke-width="2"
            stroke-linejoin="round"
            stroke-linecap="round"
            :stroke-dasharray="s.dashed ? '5 4' : undefined"
          />
          <g v-else-if="s.type === 'dots'">
            <template v-for="(v, i) in s.values" :key="i">
              <circle
                v-if="v !== null"
                :cx="x(at(i))"
                :cy="y(v)"
                :r="s.strong ? 4 : 2.5"
                :fill="s.color"
                :fill-opacity="s.strong ? 1 : 0.55"
                :stroke="s.strong ? 'var(--background)' : undefined"
                stroke-width="1.5"
              />
            </template>
          </g>
        </template>

        <text
          v-for="mark in cutLabels"
          :key="`cut${mark.left}`"
          :x="mark.left"
          :y="y(cap ?? 0) - 4"
          text-anchor="middle"
          font-size="10"
          class="fill-muted-foreground"
        >
          {{ format(mark.value) }} ↑
        </text>

        <g v-if="tooltip">
          <line
            :x1="tooltip.left"
            :x2="tooltip.left"
            :y1="MARGIN.top"
            :y2="height - MARGIN.bottom"
            class="stroke-muted-foreground"
            stroke-width="1"
            stroke-opacity="0.5"
          />
          <template v-for="s in legend" :key="`h${s.key}`">
            <circle
              v-if="s.type !== 'bars' && hover !== null && s.values[hover] !== null"
              :cx="tooltip.left"
              :cy="y(s.values[hover] as number)"
              r="4"
              :fill="s.color"
              class="stroke-card"
              stroke-width="2"
            />
          </template>
        </g>
      </svg>

      <div
        v-if="tooltip"
        class="pointer-events-none absolute top-1 z-10 rounded-md border border-border bg-popover px-2.5 py-1.5 text-caption shadow-md"
        :style="
          tooltip.flip
            ? { right: `${width - tooltip.left + 10}px` }
            : { left: `${tooltip.left + 10}px` }
        "
      >
        <div class="font-medium text-foreground">{{ tooltip.date }}</div>
        <div v-for="row in tooltip.rows" :key="row.label" class="flex items-center gap-1.5">
          <span
            class="inline-block size-2 shrink-0 rounded-full"
            :style="{ backgroundColor: row.color }"
            aria-hidden="true"
          />
          <span class="text-muted-foreground">{{ row.label }}</span>
          <span class="ms-auto ps-3 font-medium text-foreground tabular-nums">
            {{ format(row.value as number) }}
          </span>
        </div>
      </div>
    </div>
  </div>
</template>
