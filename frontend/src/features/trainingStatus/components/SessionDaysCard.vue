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
import { isStaleWrite } from '@/services/ifMatch'

type Kind = 'vo2max' | 'threshold' | 'hills'

const { t, locale } = useI18n()
const query = useSessionDaysQuery()
const save = useSessionDaysMutation()

const KINDS: Kind[] = ['vo2max', 'threshold', 'hills']

const capital = (text: string) => text.charAt(0).toLocaleUpperCase(locale.value) + text.slice(1)

/** Monday to Sunday in the reader's language; 2026-11-30 is a Monday. */
const weekdays = computed(() =>
  Array.from({ length: 7 }, (_, i) =>
    capital(new Date(2026, 10, 30 + i).toLocaleDateString(locale.value, { weekday: 'long' })),
  ),
)

function value(days: SessionDays, kind: Kind): string {
  const day = days[kind]
  return day == null ? '' : String(day)
}

function change(days: SessionDays, kind: Kind, picked: string) {
  save.mutate({ ...days, [kind]: picked === '' ? null : Number(picked) })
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
    <div class="flex flex-col gap-1">
      <span class="text-item-title">{{ t('trainingStatus.sessionDays.title') }}</span>
      <p class="text-body">{{ t('trainingStatus.sessionDays.hint') }}</p>
    </div>
    <div class="flex flex-col gap-2">
      <label v-for="kind in KINDS" :key="kind" class="flex items-center justify-between gap-3">
        <span class="text-body text-foreground">
          {{ capital(t(`trainingStatus.today.week.blocks.${kind}`)) }}
        </span>
        <Select
          class="w-52 shrink-0"
          :model-value="value(query.data.value, kind)"
          :disabled="save.isPending.value"
          @update:model-value="(picked: string) => change(query.data.value!, kind, picked)"
        >
          <option value="">{{ t('trainingStatus.sessionDays.none') }}</option>
          <option v-for="(name, i) in weekdays" :key="i" :value="String(i)">{{ name }}</option>
        </Select>
      </label>
    </div>
    <p v-if="error" class="text-body text-destructive" role="alert">{{ error }}</p>
  </Card>
</template>
