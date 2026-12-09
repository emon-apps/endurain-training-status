<script setup lang="ts">
import { computed, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useIsMutating, useMutationState } from '@tanstack/vue-query'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import DeclaredLevelCard from '@/features/trainingStatus/components/DeclaredLevelCard.vue'
import HeartRateCard from '@/features/trainingStatus/components/HeartRateCard.vue'
import RaceGoalCard from '@/features/trainingStatus/components/RaceGoalCard.vue'
import SessionDaysCard from '@/features/trainingStatus/components/SessionDaysCard.vue'
import {
  useDeclaredLevelMutation,
  useDeclaredLevelQuery,
  useTrainingStatusQuery,
} from '@/features/trainingStatus/composables/useTrainingStatus'
import { NO_LEVEL } from '@/features/trainingStatus/utils/declaredLevel'
import { queryKeys } from '@/services/queryKeys'
import { todayIsoDate } from '@/utils/datetime'

// A panel above the page, never a page or a dialog: an answer helps, none is owed, so the verdict
// and the day's session stay readable below it.

const { t } = useI18n()
const titleId = useId()
const status = useTrainingStatusQuery()
const query = useDeclaredLevelQuery()
const done = useDeclaredLevelMutation()

// Read on every answer of the server, the app's offline copy included: a copy at version 0 that the
// server has since moved on hides the panel once read again.
const neverSaved = computed(() => query.data.value?.version === 0)

// A level saved in its card moves the version to 1 while the other questions are still to answer.
const mountedAt = Date.now()
const savesHere = useMutationState({
  filters: {
    mutationKey: queryKeys.trainingStatus.declaredLevel(),
    status: 'success',
    predicate: (mutation) => mutation.state.submittedAt >= mountedAt,
  },
})
// Kept once seen: the cache drops a mutation its card has reset once its garbage-collection delay ends.
const savedHere = ref(false)
watch(
  () => savesHere.value.length > 0,
  (saved) => (savedHere.value ||= saved),
  { immediate: true },
)
const closed = ref(false)
const shown = computed(() => !closed.value && (neverSaved.value || savedHere.value))

// The card's save and "Done" would both go out at version 0: the second one would be refused.
const levelSaving = useIsMutating({ mutationKey: queryKeys.trainingStatus.declaredLevel() })

function finish(): void {
  const read = query.data.value
  if (!read || read.version !== 0) {
    closed.value = true
    return
  }
  done.mutate(
    { level: NO_LEVEL, version: read.version },
    { onSuccess: () => (closed.value = true) },
  )
}
</script>

<template>
  <section
    v-if="shown"
    data-test="welcome"
    :aria-labelledby="titleId"
    class="flex min-w-0 flex-col gap-3"
  >
    <div class="flex flex-wrap items-center gap-2">
      <h3 :id="titleId" class="text-card-heading">{{ t('trainingStatus.welcome.title') }}</h3>
      <Badge variant="outline">{{ t('trainingStatus.welcome.optional') }}</Badge>
    </div>
    <DeclaredLevelCard />
    <RaceGoalCard
      :today="status.data.value?.suggestion?.day ?? todayIsoDate()"
      :shown="status.data.value?.suggestion?.goal"
      :read-at="status.dataUpdatedAt.value"
      :predictions="status.data.value?.predictions?.races"
    />
    <SessionDaysCard />
    <HeartRateCard />
    <div>
      <Button :disabled="levelSaving > 0" @click="finish">
        {{ t('trainingStatus.welcome.done') }}
      </Button>
    </div>
    <p v-if="done.isError.value" class="text-body text-destructive" role="alert">
      {{ t('trainingStatus.sessionDays.error') }}
    </p>
  </section>
</template>
