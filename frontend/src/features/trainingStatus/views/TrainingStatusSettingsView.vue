<script setup lang="ts">
import { computed, onBeforeUnmount, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'

import DeclaredLevelCard from '@/features/trainingStatus/components/DeclaredLevelCard.vue'
import { Button } from '@/components/ui/button'
import EasyThresholdCard from '@/features/trainingStatus/components/EasyThresholdCard.vue'
import FocusCard from '@/features/trainingStatus/components/FocusCard.vue'
import IntentCard from '@/features/trainingStatus/components/IntentCard.vue'
import MaxHeartRateCard from '@/features/trainingStatus/components/MaxHeartRateCard.vue'
import RaceGoalCard from '@/features/trainingStatus/components/RaceGoalCard.vue'
import SessionDaysCard from '@/features/trainingStatus/components/SessionDaysCard.vue'
import StatusGate from '@/features/trainingStatus/components/StatusGate.vue'
import StrengthSettingsCard from '@/features/trainingStatus/components/StrengthSettingsCard.vue'
import {
  useDeclaredLevelQuery,
  useFocusQuery,
  useGoalQuery,
  useIntentQuery,
  useSessionDaysQuery,
  useStrengthSettingsQuery,
  useTrainingStatusQuery,
} from '@/features/trainingStatus/composables/useTrainingStatus'
import { useCardOrderStore } from '@/features/trainingStatus/stores/cardOrder'
import { useProfileQuery } from '@/features/profile/composables/useProfile'
import { todayIsoDate } from '@/utils/datetime'

const { t } = useI18n()
const route = useRoute()
const cardOrder = useCardOrderStore()

// The router scrolls to the anchor once, on arrival, while the anchor may not exist yet or cards
// still loading may move it as they fill, so the page scrolls again once they all have. With
// nothing loading on arrival, the router's scroll (or the position a back navigation restores)
// stands.
const status = useTrainingStatusQuery()
const queries = [
  status,
  useSessionDaysQuery(),
  useStrengthSettingsQuery(),
  useIntentQuery(),
  useFocusQuery(),
  useGoalQuery(),
  useDeclaredLevelQuery(),
  useProfileQuery(),
]
const loading = computed(() => queries.some((query) => query.isPending.value))
const GESTURES = ['touchstart', 'wheel', 'keydown'] as const
let stopWaiting = (): void => {}
if (route.hash && loading.value) {
  const stopWatch = watch(
    loading,
    (stillLoading) => {
      if (stillLoading) return
      stopWaiting()
      document.getElementById(route.hash.slice(1))?.scrollIntoView()
    },
    { flush: 'post' },
  )
  // a reader who has started to move the page keeps it where they left it
  stopWaiting = () => {
    stopWatch()
    for (const gesture of GESTURES) window.removeEventListener(gesture, stopWaiting)
  }
  for (const gesture of GESTURES) window.addEventListener(gesture, stopWaiting, { passive: true })
}
onBeforeUnmount(() => stopWaiting())
</script>

<template>
  <StatusGate :title="t('trainingStatus.settings.title')" sub-page>
    <template #always>
      <RaceGoalCard
        :today="status.data.value?.suggestion?.day ?? todayIsoDate()"
        :shown="status.data.value?.suggestion?.goal"
        :read-at="status.dataUpdatedAt.value"
        :predictions="status.data.value?.predictions?.races"
      />
      <DeclaredLevelCard />
      <SessionDaysCard />
      <MaxHeartRateCard :athlete="status.data.value?.athlete" />
    </template>
    <template #default="{ data }">
      <template v-if="data.suggestion">
        <EasyThresholdCard v-if="data.balance" :balance="data.balance" />
        <IntentCard />
        <FocusCard />
        <StrengthSettingsCard />
      </template>
      <Button
        v-if="cardOrder.arranged"
        type="button"
        size="sm"
        variant="ghost"
        class="self-start"
        @click="cardOrder.reset()"
      >
        {{ t('trainingStatus.settings.resetCards') }}
      </Button>
    </template>
  </StatusGate>
</template>
