<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'
import { ArrowLeft } from '@lucide/vue'

import IntentCard from '@/features/trainingStatus/components/IntentCard.vue'
import RaceGoalCard from '@/features/trainingStatus/components/RaceGoalCard.vue'
import SessionDaysCard from '@/features/trainingStatus/components/SessionDaysCard.vue'
import StatusGate from '@/features/trainingStatus/components/StatusGate.vue'
import StrengthSettingsCard from '@/features/trainingStatus/components/StrengthSettingsCard.vue'
import WeekBody from '@/features/trainingStatus/components/WeekBody.vue'
import WeekPager from '@/features/trainingStatus/components/WeekPager.vue'
import { weekFromSuggestion } from '@/features/trainingStatus/utils/suggestion'

const { t } = useI18n()

const metric = ref<'km' | 'load'>('km')
</script>

<template>
  <StatusGate :title="t('trainingStatus.week.title')" :subtitle="t('trainingStatus.week.subtitle')">
    <template #default="{ data }">
      <template v-if="data.suggestion">
        <RouterLink
          :to="{ name: 'training-status-overview' }"
          class="flex items-center gap-1.5 self-start text-hint hover:underline"
        >
          <ArrowLeft class="size-4" aria-hidden="true" />
          {{ t('trainingStatus.week.back') }}
        </RouterLink>

        <WeekPager :suggestion="data.suggestion">
          <template #default>
            <WeekBody
              v-model:metric="metric"
              :week="weekFromSuggestion(data.suggestion)"
              :suggestion="data.suggestion"
            />

            <RaceGoalCard :today="data.suggestion.day" :shown="data.suggestion.goal" />

            <IntentCard />

            <SessionDaysCard />
            <StrengthSettingsCard />
          </template>
          <template #other="{ week }">
            <WeekBody v-model:metric="metric" :week="week" :suggestion="data.suggestion" />
          </template>
        </WeekPager>
      </template>
    </template>
  </StatusGate>
</template>
