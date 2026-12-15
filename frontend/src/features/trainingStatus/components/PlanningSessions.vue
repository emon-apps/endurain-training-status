<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'
import { ChevronRight } from '@lucide/vue'

import type { RunSession } from '@/features/trainingStatus/types'

import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { useRunSessionsQuery } from '@/features/trainingStatus/composables/useTrainingStatus'
import { useSuggestionText } from '@/features/trainingStatus/composables/useSuggestionText'
import { formatMinutes } from '@/features/trainingStatus/utils/format'
import { isUnreachable } from '@/services/problems'

/** The sessions run from `start` to `end`, each line opening the analysis of its run. */
const props = defineProps<{ start: string; end: string }>()

const { t, locale } = useI18n()
const text = useSuggestionText()
const query = useRunSessionsQuery(() => ({ start: props.start, end: props.end }))

type Repetitions = Extract<RunSession, { kind: 'repetitions' }>

/** One length when the shortest and the longest write alike, else both, under the name of the session. */
function sessionName(s: Repetitions): string {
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

function lineOf(s: RunSession) {
  const day = new Date(`${s.date}T12:00:00`).toLocaleDateString(locale.value, {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
  })
  const to = { name: 'training-status-activity', params: { id: String(s.activity_id) } }
  const key = `${s.kind}-${s.activity_id}`
  if (s.kind === 'repetitions') return { key, day, title: sessionName(s), figures: '', to }
  const figures = `${formatMinutes(s.duration_minutes)} · ${text.km(s.distance_km)}`
  return { key, day, title: t('trainingStatus.today.titles.quality'), figures, to }
}

const lines = computed(() => (query.data.value ?? []).map(lineOf))

function failure(): string {
  if (isUnreachable(query.error.value)) return t('trainingStatus.planning.sessionsOffline')
  return t('trainingStatus.block.error')
}
</script>

<template>
  <Skeleton v-if="query.isPending.value" class="h-11 w-full" aria-busy="true" />
  <div v-else-if="query.isError.value" class="flex flex-wrap items-center gap-2">
    <p class="text-body">{{ failure() }}</p>
    <Button variant="outline" size="sm" @click="query.refetch()">
      {{ t('trainingStatus.error.retry') }}
    </Button>
  </div>
  <ul v-else-if="lines.length" class="flex flex-col divide-y divide-border">
    <li v-for="l in lines" :key="l.key">
      <RouterLink
        :to="l.to"
        class="flex min-h-11 w-full items-center gap-2 rounded-md py-1.5 focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/30"
        data-test="planning-session"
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
        <ChevronRight class="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
      </RouterLink>
    </li>
  </ul>
</template>
