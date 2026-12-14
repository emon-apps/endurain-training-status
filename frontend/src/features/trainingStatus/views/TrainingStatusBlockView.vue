<script setup lang="ts">
import { computed, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { ChevronRight, CloudOff } from '@lucide/vue'

import type { BlockSession } from '@/features/trainingStatus/types'

import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { ErrorState } from '@/components/ui/error-state'
import { Skeleton } from '@/components/ui/skeleton'
import BlockLoadChart from '@/features/trainingStatus/components/BlockLoadChart.vue'
import SubPageHeader from '@/features/trainingStatus/components/SubPageHeader.vue'
import {
  useBlockQuery,
  useTrainingStatusQuery,
} from '@/features/trainingStatus/composables/useTrainingStatus'
import { useSuggestionText } from '@/features/trainingStatus/composables/useSuggestionText'
import { formatDay, formatMinutes, formatNumber } from '@/features/trainingStatus/utils/format'
import {
  type BlockLine,
  blockLines,
  blockTotals,
  blockWeeks,
} from '@/features/trainingStatus/utils/suggestion'
import { isProblem, isUnreachable } from '@/services/problems'

const { t, locale } = useI18n()
const text = useSuggestionText()
const route = useRoute()
const router = useRouter()

const query = useBlockQuery(() => String(route.params.start))
// This week and the next come from the status; while it cannot be read, the finished weeks stand
// alone.
const status = useTrainingStatusQuery()

watch(query.error, (error) => {
  if (isProblem(error, 'not-found')) void router.replace({ name: 'training-status-week' })
})

function period(start: string, end: string): string {
  return t('trainingStatus.week.range', {
    start: formatDay(start, locale.value),
    end: formatDay(end, locale.value),
  })
}

const span = computed(() => {
  const b = query.data.value
  return b ? period(b.start_date, b.end_date) : undefined
})
const title = computed(() => {
  const name = query.data.value?.block
  if (!name) return span.value
  return t('trainingStatus.block.title', { block: t(`trainingStatus.today.week.blocks.${name}`) })
})

const weeks = computed(() => {
  const b = query.data.value
  return b ? blockWeeks(b, status.data.value?.suggestion) : []
})
const drawn = computed(() => weeks.value.some((w) => w))

const total = computed(() => {
  const sum = blockTotals(weeks.value)
  if (!sum) return null
  const load =
    sum.target == null
      ? t('trainingStatus.block.load', { done: formatNumber(sum.load) })
      : t('trainingStatus.block.loadFor', {
          done: formatNumber(sum.load),
          target: formatNumber(sum.target),
        })
  const km =
    sum.plannedKm == null
      ? text.km(sum.km)
      : t('trainingStatus.block.kmFor', { done: text.km(sum.km), planned: text.km(sum.plannedKm) })
  return `${load} · ${km}`
})

/** One length when the shortest and the longest write alike, else both, under the name of the session. */
function sessionName(s: BlockSession): string {
  const shortest = text.duration(Math.round(s.shortest_seconds))
  const longest = text.duration(Math.round(s.longest_seconds))
  const rep =
    shortest === longest
      ? shortest
      : t('trainingStatus.predictions.range', { low: shortest, high: longest })
  // A run read on a hill has no distance: that names it even when no session was kept for its day.
  const type = s.type ?? (s.work_metres == null ? 'hills' : null)
  const key = type ? `trainingStatus.today.titles.${type}` : 'trainingStatus.block.repetitions'
  return t(key, { reps: s.repetitions, rep })
}

function analysis(id: BlockSession['activity_id']) {
  return { name: 'training-status-activity', params: { id } }
}

function lineOf(line: BlockLine) {
  const day = new Date(`${line.day}T12:00:00`).toLocaleDateString(locale.value, {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
  })
  if ('session' in line) {
    const s = line.session
    const to = analysis(s.activity_id)
    return { key: String(s.activity_id), day, title: sessionName(s), figures: '', to }
  }
  const done = line.done
  return {
    key: line.day,
    day,
    title: t('trainingStatus.today.titles.quality'),
    figures: `${formatMinutes(done.minutes)} · ${text.km(done.km)}`,
    to: done.activity_id == null ? null : analysis(done.activity_id),
  }
}

const lines = computed(() => {
  const b = query.data.value
  return b ? blockLines(b.sessions, weeks.value).map(lineOf) : []
})
</script>

<template>
  <section class="flex min-w-0 flex-col gap-3">
    <SubPageHeader :title="title" />

    <div v-if="query.isPending.value" class="flex flex-col gap-3" aria-busy="true">
      <Skeleton class="h-40 w-full" />
      <Skeleton class="h-56 w-full" />
    </div>
    <EmptyState
      v-else-if="query.isError.value && isUnreachable(query.error.value)"
      :title="t('trainingStatus.block.offline')"
    >
      <template #icon>
        <CloudOff class="size-8" aria-hidden="true" />
      </template>
      <template #action>
        <Button variant="outline" @click="query.refetch()">
          {{ t('trainingStatus.error.retry') }}
        </Button>
      </template>
    </EmptyState>
    <ErrorState
      v-else-if="query.isError.value && !isProblem(query.error.value, 'not-found')"
      :title="t('trainingStatus.block.error')"
      @retry="query.refetch()"
    >
      <template #action="{ retry }">
        <Button variant="outline" @click="retry">{{ t('trainingStatus.error.retry') }}</Button>
      </template>
    </ErrorState>
    <template v-else-if="query.data.value">
      <p v-if="title !== span" class="text-body tabular-nums">{{ span }}</p>

      <Card v-if="drawn" class="flex flex-col gap-4">
        <h3 class="text-card-heading">{{ t('trainingStatus.block.chart') }}</h3>
        <BlockLoadChart
          :start="query.data.value.start_date"
          :weeks="weeks"
          :label="t('trainingStatus.block.chart')"
        />
        <div v-if="total" class="flex flex-col gap-0.5" data-test="block-total">
          <span class="text-caption">{{ t('trainingStatus.block.finished') }}</span>
          <span class="text-body tabular-nums text-foreground" data-test="block-total-figures">
            {{ total }}
          </span>
        </div>
      </Card>

      <Card v-if="lines.length > 0" class="flex flex-col gap-2">
        <h3 class="text-card-heading">{{ t('trainingStatus.block.sessions') }}</h3>
        <ul class="flex flex-col divide-y divide-border" data-test="block-sessions">
          <li v-for="l in lines" :key="l.key">
            <component
              :is="l.to ? RouterLink : 'div'"
              v-bind="l.to ? { to: l.to } : {}"
              class="flex min-h-11 w-full items-center gap-2 rounded-md py-1.5 focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/30"
              data-test="block-session"
            >
              <span class="flex min-w-0 flex-1 flex-col">
                <span class="text-caption" data-test="day">{{ l.day }}</span>
                <!-- Each length holds no-break spaces: at 360 dp a range wraps between them. -->
                <span class="text-item-title text-foreground tabular-nums" data-test="title">
                  {{ l.title }}
                </span>
                <span v-if="l.figures" class="text-caption tabular-nums" data-test="figures">
                  {{ l.figures }}
                </span>
              </span>
              <ChevronRight
                v-if="l.to"
                class="size-4 shrink-0 text-muted-foreground"
                aria-hidden="true"
              />
            </component>
          </li>
        </ul>
      </Card>

      <p v-if="!drawn && lines.length === 0" class="text-body">
        {{ t('trainingStatus.block.empty') }}
      </p>
    </template>
  </section>
</template>
