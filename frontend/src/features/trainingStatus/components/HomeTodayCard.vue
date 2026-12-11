<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'

import { Card } from '@/components/ui/card'
import { useTrainingStatusQuery } from '@/features/trainingStatus/composables/useTrainingStatus'
import { useSuggestionText } from '@/features/trainingStatus/composables/useSuggestionText'
import {
  STATUS_LOOK,
  TONE_CLASS,
  hasStatus,
  statusTone,
} from '@/features/trainingStatus/utils/verdicts'
import { todayIsoDate } from '@/utils/datetime'

const { t } = useI18n()
const text = useSuggestionText()
const query = useTrainingStatusQuery()

// Nothing at all until there is a verdict and a day to show: the home page keeps no place for it.
const shown = computed(() => {
  const data = query.data.value
  if (query.isPending.value || query.isError.value || !hasStatus(data)) return null
  const suggestion = data.suggestion
  const today = suggestion?.days[0]
  if (!suggestion || !today) return null
  // `day` is the server's date: a past day is stale only if `generated_at` is before today too
  const now = todayIsoDate()
  const stale = today.day < now && new Date(data.generated_at) < new Date(`${now}T00:00`)
  return stale ? null : { status: data.status, suggestion, today }
})

// A day on a break has no figures, so the title stands alone as on the today card.
const lines = computed(() => {
  if (!shown.value) return []
  const { suggestion, today } = shown.value
  const done = text.done(suggestion)
  if (done) return [done]
  return [text.title(today), text.figures(today)].filter(Boolean)
})
</script>

<template>
  <Card
    v-if="shown"
    as-child
    class="flex min-w-0 flex-col gap-3 transition-colors hover:bg-accent focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/30"
  >
    <RouterLink :to="{ name: 'training-status' }">
      <h2 class="text-card-heading">{{ t('nav.trainingStatus') }}</h2>
      <div class="flex min-w-0 items-center gap-3">
        <span
          class="flex size-9 shrink-0 items-center justify-center rounded-full"
          :class="TONE_CLASS[statusTone(shown.status)]"
        >
          <component :is="STATUS_LOOK[shown.status.code].icon" class="size-4" aria-hidden="true" />
        </span>
        <span class="min-w-0 break-words text-item-title">
          {{ t(`trainingStatus.status.${shown.status.code}.label`) }}
        </span>
      </div>
      <div data-test="home-today-session" class="flex min-w-0 flex-col gap-0.5 break-words">
        <span class="text-body text-foreground">{{ lines[0] }}</span>
        <span v-if="lines[1]" class="text-body tabular-nums">{{ lines[1] }}</span>
      </div>
    </RouterLink>
  </Card>
</template>
