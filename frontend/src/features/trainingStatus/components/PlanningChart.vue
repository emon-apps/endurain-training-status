<script setup lang="ts">
import { computed, useTemplateRef } from 'vue'
import { useI18n } from 'vue-i18n'
import { Flag } from '@lucide/vue'

import type { PlanningWeek } from '@/features/trainingStatus/types'

import { useSuggestionText } from '@/features/trainingStatus/composables/useSuggestionText'
import { formatDay, formatNumber } from '@/features/trainingStatus/utils/format'
import {
  FAR_WEEKS,
  type PlanningMetric,
  type PlanningSegment,
  columnAt,
  planningColumns,
  segmentAt,
  touchIntent,
} from '@/features/trainingStatus/utils/planning'

/** `names` names each of `segments`; `label` and `valueText` read the slider aloud. */
const props = defineProps<{
  weeks: PlanningWeek[]
  metric: PlanningMetric
  current: string
  segments: PlanningSegment[]
  names: string[]
  label: string
  valueText: string
}>()
const selected = defineModel<number>('selected', { required: true })

const { locale } = useI18n()
const text = useSuggestionText()

const columns = computed(() => planningColumns(props.weeks, props.metric, props.current))
const far = computed(() => props.weeks.length > FAR_WEEKS)
const now = computed(() => props.weeks.findIndex((w) => w.start_date === props.current))
const nowSegment = computed(() => segmentAt(props.segments, now.value))

// Beyond `FAR_WEEKS`, a name under every segment would overlap: the one under way and the last keep theirs.
function named(i: number): boolean {
  return !far.value || i === nowSegment.value || i === props.segments.length - 1
}

// The initial of a month over the first Monday in it; none over the first column, which starts no month.
const months = computed(() =>
  props.weeks.map((w, i) =>
    i > 0 && Number(w.start_date.slice(8)) <= 7
      ? new Date(`${w.start_date}T12:00:00`).toLocaleDateString(locale.value, { month: 'narrow' })
      : '',
  ),
)

function figure(value: number): string {
  return props.metric === 'km' ? text.kmFigure(value) : formatNumber(value)
}

function share(value: number): string {
  return `${value * 100}%`
}

const plot = useTemplateRef('plot')

function pick(event: PointerEvent) {
  const box = plot.value?.getBoundingClientRect()
  if (box) selected.value = columnAt(event.clientX, box.left, box.width, props.weeks.length)
}

// A finger that goes down to scroll the page must not change the week on its way: it chooses once its trace is a
// tap or a slide sideways, never once the browser took it. A mouse chooses where it presses and drags.
let finger: { id: number; x: number; y: number; intent: 'slide' | 'scroll' | null } | null = null

function press(event: PointerEvent) {
  if (event.pointerType !== 'touch') return pick(event)
  finger = { id: event.pointerId, x: event.clientX, y: event.clientY, intent: null }
}

function follow(event: PointerEvent) {
  if (event.pointerType !== 'touch') {
    if (event.buttons > 0) pick(event)
    return
  }
  if (finger?.id !== event.pointerId) return
  finger.intent ??= touchIntent(event.clientX - finger.x, event.clientY - finger.y)
  if (finger.intent === 'slide') pick(event)
}

function release(event: PointerEvent) {
  if (finger?.id === event.pointerId && finger.intent === null) pick(event)
  finger = null
}

function drop() {
  finger = null
}

const STEPS: Record<string, (i: number) => number> = {
  ArrowLeft: (i) => i - 1,
  ArrowDown: (i) => i - 1,
  PageDown: (i) => i - 1,
  ArrowRight: (i) => i + 1,
  ArrowUp: (i) => i + 1,
  PageUp: (i) => i + 1,
  Home: () => 0,
  End: () => props.weeks.length - 1,
}

function step(event: KeyboardEvent) {
  const to = STEPS[event.key]
  if (!to) return
  event.preventDefault()
  selected.value = Math.min(props.weeks.length - 1, Math.max(0, to(selected.value)))
}
</script>

<template>
  <div class="flex flex-col gap-1.5">
    <!-- `data-swipe`: a finger across the chart moves through the weeks, and the module's swipe leaves it alone. -->
    <!-- Literal `touch-action`: on WebView 113 the composed touch utilities computed `auto`. -->
    <div
      ref="plot"
      role="slider"
      tabindex="0"
      data-swipe="planning"
      :aria-label="label"
      aria-valuemin="0"
      :aria-valuemax="weeks.length - 1"
      :aria-valuenow="selected"
      :aria-valuetext="valueText"
      class="-mx-2 flex h-52 cursor-pointer items-end rounded-md select-none [touch-action:pan-y] focus-visible:ring-3 focus-visible:ring-ring/30 focus-visible:outline-none"
      @pointerdown="press"
      @pointermove="follow"
      @pointerup="release"
      @pointercancel="drop"
      @keydown="step"
    >
      <div
        v-for="(column, i) in columns"
        :key="column.start"
        data-test="planning-column"
        class="flex h-full min-w-0 flex-1 basis-0 flex-col items-center justify-end px-px"
      >
        <span
          v-if="i === now"
          class="mb-1 size-1.5 rounded-full bg-foreground"
          aria-hidden="true"
        />
        <Flag v-if="weeks[i]?.race" class="mb-0.5 size-3 shrink-0 text-goal" aria-hidden="true" />
        <span
          v-if="column.figure !== null"
          class="mb-0.5 text-micro font-medium tracking-tight whitespace-nowrap tabular-nums"
          :class="column.figureDone ? 'text-foreground' : 'text-muted-foreground'"
        >
          {{ figure(column.figure) }}
        </span>
        <div
          v-if="column.height > 0"
          data-test="bar"
          class="relative w-full overflow-hidden rounded-t-sm"
          :class="[
            column.planned !== null ? 'bg-brand/30' : '',
            i === selected && i !== now ? 'outline-2 outline-offset-1 outline-foreground' : '',
          ]"
          :style="{ height: share(column.height * 0.75) }"
        >
          <div
            v-if="column.done !== null"
            data-test="done"
            class="absolute inset-x-0 bottom-0 bg-brand"
            :style="{ height: share(column.done) }"
          />
          <div
            v-if="column.surplus && column.planned !== null"
            data-test="surplus"
            class="absolute inset-x-0 top-0 bg-brand-mid dark:bg-brand-dark-foreground"
            :style="{ bottom: share(column.planned) }"
          />
          <div
            v-if="column.race > 0"
            data-test="race"
            class="absolute inset-x-0 top-0 bg-goal"
            :style="{ height: share(column.race) }"
          />
        </div>
      </div>
    </div>

    <div v-if="far" data-test="planning-months" class="-mx-2 flex" aria-hidden="true">
      <span
        v-for="(month, i) in months"
        :key="weeks[i]?.start_date"
        class="w-0 flex-1 text-micro whitespace-nowrap text-muted-foreground"
      >
        {{ month }}
      </span>
    </div>

    <ol class="-mx-2 flex">
      <li
        v-for="(segment, i) in segments"
        :key="segment.first"
        data-test="planning-segment"
        class="flex min-w-0 flex-col gap-1 px-0.5"
        :class="far && i === segments.length - 1 ? 'items-end' : ''"
        :style="{ flexGrow: segment.count, flexBasis: 0 }"
        :aria-current="i === nowSegment ? 'true' : undefined"
      >
        <span
          class="h-1 w-full rounded-full"
          :class="i === nowSegment ? 'bg-foreground' : 'bg-muted-foreground/30'"
          aria-hidden="true"
        />
        <span
          v-if="named(i)"
          class="text-micro"
          :class="[
            i === nowSegment ? 'font-medium text-foreground' : 'text-muted-foreground',
            { 'whitespace-nowrap': far },
          ]"
        >
          {{ names[i] }}
        </span>
        <span v-if="!far" class="text-micro whitespace-nowrap text-muted-foreground">
          {{ formatDay(weeks[segment.first]?.start_date ?? current, locale) }}
        </span>
      </li>
    </ol>
  </div>
</template>
