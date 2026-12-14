<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'

import { type WeekModel, LOAD_LINE, weekLoad } from '@/features/trainingStatus/utils/suggestion'
import { formatDay, formatFarTarget, formatNumber } from '@/features/trainingStatus/utils/format'
import { addDays } from '@/features/trainingStatus/utils/weeks'

// `weeks`: the four of the block, null where nothing is drawn.
const props = defineProps<{ start: string; weeks: (WeekModel | null)[]; label: string }>()

const { t, locale } = useI18n()

// A week after the next has no load of its own, only the plan's target, drawn as a line.
const loads = computed(() =>
  props.weeks.map((w) => (w && w.kind !== 'outline' ? weekLoad(w) : null)),
)
const aims = computed(() => props.weeks.map((w) => (w?.kind === 'outline' ? w.target : null)))
const top = computed(() =>
  Math.max(
    ...loads.value.flatMap((l) => (l ? [l.done, l.projected, l.target ?? 0] : [])),
    ...aims.value.map((aim) => aim ?? 0),
    1,
  ),
)

const share = (value: number) => `${(value / top.value) * 80}%`

// The screen writes what was run beside what was aimed at and grades nothing: no colour says a
// week fell short of its target or went over it.
const columns = computed(() =>
  props.weeks.map((week, n) => {
    const monday = addDays(props.start, 7 * n)
    const label = formatDay(monday, locale.value)
    const load = loads.value[n]
    const period = t('trainingStatus.week.range', {
      start: formatDay(monday, locale.value),
      end: formatDay(addDays(monday, 6), locale.value),
    })
    if (week?.kind === 'outline' && week.target != null) {
      const figure = formatFarTarget(week.target)
      return {
        monday,
        label,
        week,
        name: t('trainingStatus.block.columnAhead', { period, target: figure }),
        figure,
        figureAt: share(week.target),
        done: null,
        rest: null,
        target: share(week.target),
      }
    }
    if (!week || week.kind === 'outline' || !load) {
      const empty = { name: '', figure: '', figureAt: null, done: null, rest: null, target: null }
      return { monday, label, week: null, ...empty }
    }
    const line = t(LOAD_LINE[week.kind], {
      done: formatNumber(load.done),
      projected: formatNumber(load.projected),
    })
    const rest = Math.max(load.projected - load.done, 0)
    const target = load.target == null ? null : formatNumber(load.target)
    return {
      monday,
      label,
      week,
      name: target
        ? t('trainingStatus.block.columnTarget', { period, line, target })
        : t('trainingStatus.block.column', { period, line }),
      figure:
        week.kind === 'next' ? `≈\u00a0${formatNumber(load.projected)}` : formatNumber(load.done),
      // Above the highest mark of its column: under it, a target line a little above the bar cuts it.
      figureAt: share(Math.max(load.done, load.projected, load.target ?? 0)),
      done: week.kind === 'next' || load.done <= 0 ? null : share(load.done),
      rest: rest > 0 ? share(rest) : null,
      target: load.target == null ? null : share(load.target),
    }
  }),
)
</script>

<template>
  <figure class="grid grid-cols-4 gap-3" :aria-label="label" data-test="block-chart">
    <template v-for="c in columns" :key="c.monday">
      <RouterLink
        v-if="c.week"
        :to="{ name: 'training-status-week', query: { week: c.monday } }"
        :aria-label="c.name"
        data-test="block-column"
        class="flex flex-col gap-1.5 rounded-md focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/30"
      >
        <div class="relative flex h-40 flex-col justify-end">
          <span
            class="absolute inset-x-0 mb-1 text-center text-caption font-medium tabular-nums text-foreground"
            :style="{ bottom: c.figureAt }"
            data-test="figure"
          >
            {{ c.figure }}
          </span>
          <div
            v-if="c.rest"
            class="w-full rounded-t-md border-2 border-brand"
            :class="c.done ? 'border-b-0' : 'rounded-b-sm'"
            :style="{ height: c.rest }"
            data-test="planned"
          />
          <div
            v-if="c.done"
            class="min-h-1 w-full rounded-b-sm bg-brand"
            :class="{ 'rounded-t-md': !c.rest }"
            :style="{ height: c.done }"
            data-test="done"
          />
          <div
            v-if="c.target"
            class="absolute -inset-x-1 h-0.5 rounded-full bg-foreground"
            :style="{ bottom: c.target }"
            data-test="target"
          />
        </div>
        <span class="text-center text-caption text-muted-foreground" data-test="label">
          {{ c.label }}
        </span>
      </RouterLink>
      <div v-else data-test="block-column" class="flex flex-col gap-1.5">
        <div class="h-40 border-b border-border" />
        <span class="text-center text-caption text-muted-foreground" data-test="label">
          {{ c.label }}
        </span>
      </div>
    </template>
  </figure>
</template>
