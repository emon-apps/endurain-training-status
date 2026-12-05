<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { type DayTone, type WeekDay, dayTone } from '@/features/trainingStatus/utils/suggestion'
import { formatNumber } from '@/features/trainingStatus/utils/format'

const props = defineProps<{ days: WeekDay[]; metric: 'km' | 'load'; label: string }>()

const { locale } = useI18n()

const DONE: Record<DayTone, string> = {
  easy: 'bg-brand',
  quality: 'bg-effort',
  long: 'bg-info',
  race: 'bg-goal',
  none: 'bg-muted',
}
const OUTLINE: Record<Exclude<DayTone, 'none'>, string> = {
  easy: 'border-brand',
  quality: 'border-effort',
  long: 'border-info',
  race: 'border-goal',
}

function value(d: WeekDay): number {
  if (d.done) return props.metric === 'km' ? d.done.km : d.done.load
  if (!d.plan) return 0
  return props.metric === 'km' ? (d.plan.km ?? 0) : d.plan.load
}

/** A day holding only `planned` is a past day not run: it stays neutral, never shown as missed. */
function look(d: WeekDay, tone: DayTone): string {
  if (d.done) return DONE[tone]
  if (!d.plan || tone === 'none') return 'bg-muted'
  if (d.plan.optional) return 'border-2 border-dashed border-muted-foreground'
  return `border-2 ${OUTLINE[tone]}`
}

const top = computed(() => Math.max(...props.days.map(value), 1))

const bars = computed(() =>
  props.days.map((d) => {
    const v = value(d)
    const tone = dayTone(d)
    const digits = props.metric === 'km' && v < 10 ? 1 : 0
    return {
      day: d.day,
      today: d.today,
      label: new Date(`${d.day}T12:00:00`).toLocaleDateString(locale.value, { weekday: 'narrow' }),
      text: v > 0 ? `${d.done ? '' : '≈\u00a0'}${formatNumber(v, digits)}` : '',
      height: `${(v / top.value) * 80}%`,
      look: look(d, tone),
    }
  }),
)
</script>

<template>
  <figure class="flex flex-col gap-1.5" :aria-label="label">
    <div class="grid h-40 grid-cols-7 items-end gap-2">
      <div v-for="bar in bars" :key="bar.day" class="flex h-full flex-col justify-end gap-1">
        <span class="text-center text-caption font-medium tabular-nums text-foreground">
          {{ bar.text }}
        </span>
        <div
          class="min-h-1 w-full rounded-t-md rounded-b-sm"
          :class="bar.look"
          :style="{ height: bar.height }"
        />
      </div>
    </div>
    <div class="grid grid-cols-7 gap-2">
      <span
        v-for="bar in bars"
        :key="bar.day"
        class="text-center text-caption capitalize"
        :class="bar.today ? 'font-medium text-foreground' : 'text-muted-foreground'"
      >
        {{ bar.label }}
      </span>
    </div>
  </figure>
</template>
