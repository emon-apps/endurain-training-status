<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'
import { SlidersHorizontal } from '@lucide/vue'

import { Button } from '@/components/ui/button'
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
    <template #header-action>
      <Button as-child variant="ghost" size="sm" class="ms-auto">
        <RouterLink :to="{ name: 'training-status-settings' }">
          <SlidersHorizontal class="size-4" aria-hidden="true" />
          {{ t('trainingStatus.settings.title') }}
        </RouterLink>
      </Button>
    </template>
    <template #default="{ data }">
      <template v-if="data.suggestion">
        <WeekPager :suggestion="data.suggestion">
          <template #default>
            <WeekBody
              v-model:metric="metric"
              :week="weekFromSuggestion(data.suggestion)"
              :suggestion="data.suggestion"
              :sends="sends"
            />
          </template>
          <template #other="{ week }">
            <WeekBody v-model:metric="metric" :week="week" :suggestion="data.suggestion" />
          </template>
        </WeekPager>
      </template>
    </template>
  </StatusGate>
</template>
