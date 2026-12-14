<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import type { Focus, FocusChoice } from '@/features/trainingStatus/types'

import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { inputFieldClass } from '@/components/ui/input/fieldClasses'
import {
  useFocusMutation,
  useFocusQuery,
} from '@/features/trainingStatus/composables/useTrainingStatus'
import { useWeekdays } from '@/features/trainingStatus/composables/useWeekdays'
import { formatLongDay } from '@/features/trainingStatus/utils/format'
import { cn } from '@/lib/utils'
import { isStaleWrite, rowVersion } from '@/services/ifMatch'

type Quality = NonNullable<Focus['quality']>

const QUALITIES: Quality[] = ['threshold', 'vo2max', 'hills']
// the server's bounds on `weeks`
const MIN_WEEKS = 1
const MAX_WEEKS = 12

const { t, locale } = useI18n()
const { capital } = useWeekdays()
const query = useFocusQuery()
const save = useFocusMutation()

const quality = ref<Quality | null>(null)
const weeks = ref<number | string>('')
watch(
  () => query.data.value,
  (read) => {
    quality.value = read?.quality ?? null
    weeks.value = read?.weeks ?? ''
  },
  { immediate: true },
)

const running = computed(() => query.data.value?.quality ?? null)
const lastDay = computed(() => {
  const day = query.data.value?.last_day
  return running.value && day ? formatLongDay(day, locale.value) : null
})
const busy = computed(() => !query.data.value || query.isFetching.value || save.isPending.value)
const count = computed(() => {
  const value = weeks.value
  if (typeof value !== 'number' || !Number.isInteger(value)) return null
  return value >= MIN_WEEKS && value <= MAX_WEEKS ? value : null
})
const ready = computed(() => !busy.value && quality.value !== null && count.value !== null)

const error = computed(() => {
  if (!save.error.value) return null
  return isStaleWrite(save.error.value) ? t('app.staleError') : t('trainingStatus.focus.error')
})

function send(choice: FocusChoice): void {
  const read = query.data.value
  if (read) save.mutate({ choice, version: rowVersion(read.version) })
}

function submit(): void {
  if (ready.value) send({ quality: quality.value, weeks: count.value })
}
</script>

<template>
  <Card v-if="query.data.value || !query.isError.value">
    <form class="flex flex-col gap-3" novalidate @submit.prevent="submit">
      <h3 class="text-item-title">{{ t('trainingStatus.focus.title') }}</h3>
      <div class="flex flex-wrap gap-2" role="group" :aria-label="t('trainingStatus.focus.title')">
        <Button
          v-for="option in QUALITIES"
          :key="option"
          type="button"
          size="sm"
          :variant="quality === option ? 'default' : 'outline'"
          :aria-pressed="quality === option"
          :disabled="busy"
          @click="quality = option"
        >
          {{ capital(t(`trainingStatus.today.week.blocks.${option}`)) }}
        </Button>
      </div>
      <div class="flex flex-wrap items-center gap-2">
        <label for="training-status-focus-weeks" class="text-caption text-foreground">
          {{ t('trainingStatus.focus.weeks') }}
        </label>
        <input
          id="training-status-focus-weeks"
          v-model.number="weeks"
          type="number"
          inputmode="numeric"
          :min="MIN_WEEKS"
          :max="MAX_WEEKS"
          step="1"
          :class="cn(inputFieldClass, 'w-20')"
        />
        <Button type="submit" size="sm" variant="outline" :disabled="!ready">
          {{ t('trainingStatus.focus.save') }}
        </Button>
      </div>
      <div v-if="running" class="flex flex-wrap items-center gap-2">
        <p v-if="lastDay" class="text-hint">
          {{ t('trainingStatus.focus.until', { day: lastDay }) }}
        </p>
        <Button
          type="button"
          size="sm"
          variant="ghost"
          :disabled="busy"
          @click="send({ quality: null, weeks: null })"
        >
          {{ t('trainingStatus.focus.back') }}
        </Button>
      </div>
      <p v-if="error" class="text-body text-destructive" role="alert">{{ error }}</p>
    </form>
  </Card>
</template>
