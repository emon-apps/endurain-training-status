<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { SessionDays } from '@/features/trainingStatus/types'

import { Card } from '@/components/ui/card'
import { Select } from '@/components/ui/select'
import {
  useSessionDaysMutation,
  useSessionDaysQuery,
} from '@/features/trainingStatus/composables/useTrainingStatus'
import { useWeekdays } from '@/features/trainingStatus/composables/useWeekdays'
import { isStaleWrite } from '@/services/ifMatch'

type Kind = 'vo2max' | 'threshold' | 'hills'
type Field = Kind | 'runs_per_week'

const { t } = useI18n()
const { capital, weekdays } = useWeekdays()
const query = useSessionDaysQuery()
const save = useSessionDaysMutation()

const KINDS: Kind[] = ['vo2max', 'threshold', 'hills']
const RUNS_PER_WEEK = [1, 2, 3, 4, 5, 6, 7]

function value(days: SessionDays, field: Field): string {
  const picked = days[field]
  return picked == null ? '' : String(picked)
}

function change(days: SessionDays, field: Field, picked: string) {
  save.mutate({ ...days, [field]: picked === '' ? null : Number(picked) })
}

const error = computed(() => {
  if (!save.error.value) return null
  return isStaleWrite(save.error.value)
    ? t('trainingStatus.sessionDays.stale')
    : t('trainingStatus.sessionDays.error')
})
</script>

<template>
  <Card v-if="query.data.value" class="flex flex-col gap-3">
    <h3 class="text-item-title">{{ t('trainingStatus.sessionDays.title') }}</h3>
    <div class="flex flex-col gap-1.5">
      <label for="training-status-runs-per-week" class="text-caption font-medium text-foreground">
        {{ t('trainingStatus.sessionDays.runsPerWeek') }}
      </label>
      <Select
        id="training-status-runs-per-week"
        name="runs-per-week"
        :model-value="value(query.data.value, 'runs_per_week')"
        :disabled="save.isPending.value"
        @update:model-value="(picked: string) => change(query.data.value!, 'runs_per_week', picked)"
      >
        <option value="">{{ t('trainingStatus.sessionDays.runsPerWeekAuto') }}</option>
        <option v-for="n in RUNS_PER_WEEK" :key="n" :value="String(n)">{{ n }}</option>
      </Select>
    </div>
    <p class="text-body">{{ t('trainingStatus.sessionDays.hint') }}</p>
    <div v-for="kind in KINDS" :key="kind" class="flex flex-col gap-1.5">
      <label :for="`training-status-day-${kind}`" class="text-caption font-medium text-foreground">
        {{ capital(t(`trainingStatus.today.week.blocks.${kind}`)) }}
      </label>
      <Select
        :id="`training-status-day-${kind}`"
        :model-value="value(query.data.value, kind)"
        :disabled="save.isPending.value"
        @update:model-value="(picked: string) => change(query.data.value!, kind, picked)"
      >
        <option value="">{{ t('trainingStatus.sessionDays.none') }}</option>
        <option v-for="(name, i) in weekdays" :key="i" :value="String(i)">{{ name }}</option>
      </Select>
    </div>
    <p v-if="error" class="text-body text-destructive" role="alert">{{ error }}</p>
  </Card>
</template>
