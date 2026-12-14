<script setup lang="ts">
import { computed, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { CloudOff } from '@lucide/vue'

import type { BlockSession, PastWeek } from '@/features/trainingStatus/types'

import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { ErrorState } from '@/components/ui/error-state'
import { Skeleton } from '@/components/ui/skeleton'
import SubPageHeader from '@/features/trainingStatus/components/SubPageHeader.vue'
import { useBlockQuery } from '@/features/trainingStatus/composables/useTrainingStatus'
import { useSuggestionText } from '@/features/trainingStatus/composables/useSuggestionText'
import { formatDay, formatPace, formatSeconds } from '@/features/trainingStatus/utils/format'
import { weekFromPast } from '@/features/trainingStatus/utils/suggestion'
import { addDays } from '@/features/trainingStatus/utils/weeks'
import { isProblem, isUnreachable } from '@/services/problems'

const { t, locale } = useI18n()
const text = useSuggestionText()
const route = useRoute()
const router = useRouter()

const query = useBlockQuery(() => String(route.params.start))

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
const legend = computed(() => {
  const run = t('trainingStatus.week.review.run')
  return `${run} / ${t('trainingStatus.week.review.planned')}`
})

function weekRow(w: PastWeek) {
  const r = text.reviewFigures(weekFromPast(w))
  return {
    start: w.start_date,
    period: period(w.start_date, addDays(w.start_date, 6)),
    cells: [r?.sessions ?? null, r?.km ?? null, r?.longest ?? null],
  }
}

/** One length when the shortest and the longest write alike to the second, else both. */
function repetitions(s: BlockSession): string {
  const shortest = formatSeconds(s.shortest_seconds)
  const longest = formatSeconds(s.longest_seconds)
  const length =
    shortest === longest
      ? shortest
      : t('trainingStatus.predictions.range', { low: shortest, high: longest })
  return `${s.repetitions} × ${length}`
}

function sessionRow(s: BlockSession) {
  return {
    id: s.activity_id,
    day: new Date(`${s.date}T12:00:00`).toLocaleDateString(locale.value, {
      weekday: 'short',
      day: 'numeric',
      month: 'short',
    }),
    repetitions: repetitions(s),
    // A hill is run by feel: the server gives it no distance.
    pace: s.work_metres ? formatPace(s.work_seconds / (s.work_metres / 1000)) : '',
    hr: s.max_bpm == null ? '' : String(Math.round(s.max_bpm)),
  }
}

const weeks = computed(() => query.data.value?.weeks.map(weekRow) ?? [])
const sessions = computed(() => query.data.value?.sessions.map(sessionRow) ?? [])
const withPace = computed(() => sessions.value.some((s) => s.pace))
const withHr = computed(() => sessions.value.some((s) => s.hr))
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

      <Card v-if="weeks.length > 0" padding="none" class="overflow-hidden">
        <div class="flex flex-col gap-1 px-4 pt-4">
          <h3 class="text-card-heading">{{ t('trainingStatus.week.pager') }}</h3>
          <p class="text-caption">{{ legend }}</p>
        </div>
        <table class="mt-2 w-full text-body" data-test="block-weeks">
          <thead>
            <tr class="border-b border-border text-caption">
              <td class="px-2 py-2 first:ps-4" />
              <th scope="col" class="px-2 py-2 text-end align-bottom font-medium">
                {{ t('trainingStatus.week.review.sessions') }}
              </th>
              <th scope="col" class="px-2 py-2 text-end align-bottom font-medium">
                {{ t('trainingStatus.week.review.km') }}
              </th>
              <th scope="col" class="px-2 py-2 text-end align-bottom font-medium last:pe-4">
                {{ t('trainingStatus.week.review.longest') }}
              </th>
            </tr>
          </thead>
          <tbody class="divide-y divide-border">
            <tr v-for="w in weeks" :key="w.start">
              <th scope="row" class="px-2 py-1 text-start font-normal first:ps-4">
                <RouterLink
                  :to="{ name: 'training-status-week', query: { week: w.start } }"
                  class="flex min-h-11 items-center text-foreground underline underline-offset-4"
                >
                  {{ w.period }}
                </RouterLink>
              </th>
              <!-- At 360 dp the pair wraps after its slash. The space between the two spans stays on one
                   line of the source: Vue drops a blank holding a newline between two elements. -->
              <td
                v-for="(cell, i) in w.cells"
                :key="i"
                class="px-2 py-1 text-end tabular-nums text-foreground *:whitespace-nowrap last:pe-4"
              >
                <template v-if="cell">
                  <span>{{ cell.done }} /</span> <span>{{ cell.planned }}</span>
                </template>
                <template v-else>–</template>
              </td>
            </tr>
          </tbody>
        </table>
      </Card>

      <Card v-if="sessions.length > 0" padding="none" class="overflow-hidden">
        <h3 class="px-4 pt-4 text-card-heading">{{ t('trainingStatus.block.sessions') }}</h3>
        <table class="mt-2 w-full text-body" data-test="block-sessions">
          <thead>
            <tr class="border-b border-border text-caption">
              <td class="px-2 py-2 first:ps-4" />
              <th scope="col" class="px-2 py-2 text-end align-bottom font-medium last:pe-4">
                {{ t('trainingStatus.activity.held.rep') }}
              </th>
              <th
                v-if="withPace"
                scope="col"
                class="px-2 py-2 text-end align-bottom font-medium last:pe-4"
              >
                {{ t('trainingStatus.activity.col.pace') }}
              </th>
              <th
                v-if="withHr"
                scope="col"
                class="px-2 py-2 text-end align-bottom font-medium last:pe-4"
              >
                {{ t('trainingStatus.activity.col.hr') }}
              </th>
            </tr>
          </thead>
          <tbody class="divide-y divide-border">
            <tr v-for="s in sessions" :key="s.id">
              <th scope="row" class="px-2 py-1 text-start font-normal first:ps-4">
                <RouterLink
                  :to="{ name: 'training-status-activity', params: { id: s.id } }"
                  class="flex min-h-11 items-center text-foreground underline underline-offset-4"
                >
                  {{ s.day }}
                </RouterLink>
              </th>
              <!-- Each length holds no-break spaces: at 360 dp a range wraps between them. -->
              <td class="px-2 py-1 text-end tabular-nums text-foreground last:pe-4">
                {{ s.repetitions }}
              </td>
              <td
                v-if="withPace"
                class="px-2 py-1 text-end whitespace-nowrap tabular-nums last:pe-4"
              >
                {{ s.pace }}
              </td>
              <td v-if="withHr" class="px-2 py-1 text-end whitespace-nowrap tabular-nums last:pe-4">
                {{ s.hr }}
              </td>
            </tr>
          </tbody>
        </table>
      </Card>

      <p v-if="weeks.length === 0 && sessions.length === 0" class="text-body">
        {{ t('trainingStatus.block.empty') }}
      </p>
    </template>
  </section>
</template>
