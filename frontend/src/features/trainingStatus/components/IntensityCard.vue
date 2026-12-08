<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'

import type { Balance, TrainingStatus } from '@/features/trainingStatus/types'

import { Card } from '@/components/ui/card'
import ZoneBar from '@/features/trainingStatus/components/ZoneBar.vue'
import {
  EASY_THRESHOLD_ANCHOR,
  easyThresholdNote,
} from '@/features/trainingStatus/utils/easyThreshold'
import {
  formatDay,
  formatHours,
  formatNumber,
  formatPercent,
} from '@/features/trainingStatus/utils/format'
import { ZONES } from '@/features/trainingStatus/utils/zones'

const props = defineProps<{
  intensity: NonNullable<TrainingStatus['intensity']>
  balance?: Balance | null
}>()
const { t, locale } = useI18n()

const rows = computed(() => {
  const { four_weeks: window, usual } = props.intensity
  return ZONES.map((zone, i) => ({
    key: zone.key,
    cls: zone.cls,
    label: t(`trainingStatus.intensity.${zone.key}`),
    time: formatHours(window.seconds[i]!),
    share: formatPercent(window.share[i]!),
    usual: usual ? formatHours(usual.seconds[i]!) : null,
  }))
})

const sessions = computed(() => {
  const days = props.intensity.session_days
  if (!days) return null
  const count = formatNumber(days.count)
  if (!days.last_day) return t('trainingStatus.intensity.sessions', { count })
  const day = formatDay(days.last_day, locale.value)
  return t('trainingStatus.intensity.sessionsLast', { count, day })
})
</script>

<template>
  <Card class="flex flex-col gap-3">
    <h3 class="text-card-heading">{{ t('trainingStatus.intensity.title') }}</h3>
    <ZoneBar :share="intensity.four_weeks.share" />
    <ul class="flex flex-col gap-1.5 text-hint">
      <li v-for="row in rows" :key="row.key" class="flex flex-wrap items-center gap-x-2 gap-y-0.5">
        <span
          class="inline-block size-2.5 shrink-0 rounded-xs"
          :class="row.cls"
          aria-hidden="true"
        />
        <span class="font-medium text-foreground">{{ row.label }}</span>
        <span class="tabular-nums">{{ row.time }}</span>
        <span class="text-hint tabular-nums">{{ row.share }}</span>
        <span v-if="row.usual !== null" class="ms-auto text-hint tabular-nums">
          {{ t('trainingStatus.intensity.usual', { time: row.usual }) }}
        </span>
      </li>
    </ul>
    <div class="flex flex-col gap-1 text-hint">
      <p v-if="sessions" class="tabular-nums">{{ sessions }}</p>
      <p>
        {{
          t('trainingStatus.intensity.thresholds', {
            lt1: Math.round(intensity.thresholds.lt1_hr),
            lt2: Math.round(intensity.thresholds.lt2_hr),
          })
        }}
        {{
          intensity.thresholds.lt2_personal
            ? t('trainingStatus.intensity.personal')
            : t('trainingStatus.intensity.default')
        }}
      </p>
      <div v-if="balance" class="flex flex-wrap items-baseline gap-x-2">
        <p>{{ easyThresholdNote(balance, t) }}</p>
        <RouterLink
          :to="{ name: 'training-status-settings', hash: `#${EASY_THRESHOLD_ANCHOR}` }"
          class="text-primary hover:underline"
        >
          {{ t('trainingStatus.balance.easy.change') }}
        </RouterLink>
      </div>
    </div>
  </Card>
</template>
