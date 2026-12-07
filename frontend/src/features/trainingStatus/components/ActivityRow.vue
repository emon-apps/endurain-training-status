<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'

import type { ActivitySummary } from '@/features/trainingStatus/types'

import { Badge } from '@/components/ui/badge'
import {
  formatDay,
  formatKm,
  formatMinutes,
  formatNumber,
  withUnit,
} from '@/features/trainingStatus/utils/format'
import { flagLabels } from '@/features/trainingStatus/utils/flags'

const props = defineProps<{ activity: ActivitySummary }>()

const { t, locale } = useI18n()

function methodVariant() {
  if (props.activity.method === 'strap') return 'secondary' as const
  if (props.activity.method === 'optical' || props.activity.method === 'repaired') {
    return 'info' as const
  }
  return 'warning' as const
}
</script>

<template>
  <RouterLink
    :to="{ name: 'training-status-activity', params: { id: activity.activity_id } }"
    class="flex flex-col gap-1 px-4 py-2.5 transition-colors hover:bg-accent"
  >
    <span class="flex flex-wrap items-center gap-x-3 gap-y-1">
      <span class="min-w-0 flex-1 basis-full truncate text-item-title sm:basis-0">
        {{ activity.name }}
      </span>
      <Badge v-if="activity.race" variant="default">{{ t('trainingStatus.data.race') }}</Badge>
      <Badge :variant="methodVariant()">{{
        t(`trainingStatus.data.methods.${activity.method}`)
      }}</Badge>
      <span class="text-item-title tabular-nums">{{ formatNumber(activity.load) }}</span>
    </span>
    <span class="text-hint tabular-nums">
      {{ formatDay(activity.day, locale, true) }} ·
      {{ t(`trainingStatus.sports.${activity.sport}`, activity.sport) }} ·
      {{ formatMinutes(activity.minutes) }}
      <template v-if="activity.distance > 0">
        · {{ withUnit(formatKm(activity.distance), 'km') }}</template
      >
    </span>
    <ul v-if="activity.flags.length" class="flex flex-wrap gap-1.5">
      <li v-for="flag in flagLabels(activity.flags, t)" :key="flag">
        <Badge variant="outline" class="font-normal">{{ flag }}</Badge>
      </li>
    </ul>
  </RouterLink>
</template>
