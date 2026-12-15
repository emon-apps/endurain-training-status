<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'

import StatusGate from '@/features/trainingStatus/components/StatusGate.vue'
import WeekBody from '@/features/trainingStatus/components/WeekBody.vue'
import WeekPager from '@/features/trainingStatus/components/WeekPager.vue'
import { useWatchSends } from '@/features/trainingStatus/composables/useWatchSends'
import { weekFromSuggestion } from '@/features/trainingStatus/utils/suggestion'

const { t } = useI18n()
const sends = useWatchSends()

const metric = ref<'km' | 'load'>('km')
</script>

<template>
  <StatusGate :title="t('trainingStatus.week.title')" :subtitle="t('trainingStatus.week.subtitle')">
    <template #default="{ data }">
      <template v-if="data.suggestion">
        <WeekPager :suggestion="data.suggestion">
          <template #default>
            <WeekBody
              v-model:metric="metric"
              :week="weekFromSuggestion(data.suggestion)"
              :suggestion="data.suggestion"
              :sends="sends"
              :plan="data.planning?.weeks"
            />
          </template>
          <template #other="{ week }">
            <WeekBody
              v-model:metric="metric"
              :week="week"
              :suggestion="data.suggestion"
              :plan="data.planning?.weeks"
            />
          </template>
        </WeekPager>
      </template>
    </template>
  </StatusGate>
</template>
