<script setup lang="ts">
import { computed, ref, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import {
  useDeclaredLevelMutation,
  useDeclaredLevelQuery,
} from '@/features/trainingStatus/composables/useTrainingStatus'
import { NO_LEVEL } from '@/features/trainingStatus/utils/declaredLevel'

// Nothing blocks: an invitation, neither page nor dialog; an answer helps, none is owed.

const { t } = useI18n()
const titleId = useId()
const query = useDeclaredLevelQuery()
const dismissal = useDeclaredLevelMutation()

const closed = ref(false)
// Read on every answer of the server, the app's offline copy included: a copy at version 0 that the
// server has since moved on hides the invitation once read again.
const shown = computed(() => !closed.value && query.data.value?.version === 0)

function dismiss(): void {
  const read = query.data.value
  if (!read || read.version !== 0) {
    closed.value = true
    return
  }
  dismissal.mutate(
    { level: NO_LEVEL, version: read.version },
    { onSuccess: () => (closed.value = true) },
  )
}
</script>

<template>
  <Card
    v-if="shown"
    as="section"
    data-test="welcome"
    :aria-labelledby="titleId"
    class="flex flex-col gap-3"
  >
    <div class="flex flex-wrap items-center gap-2">
      <h3 :id="titleId" class="text-card-heading">{{ t('trainingStatus.welcome.title') }}</h3>
      <Badge variant="outline">{{ t('trainingStatus.welcome.optional') }}</Badge>
    </div>
    <div class="flex flex-wrap gap-2">
      <Button as-child>
        <RouterLink :to="{ name: 'training-status-settings' }">
          {{ t('trainingStatus.welcome.openSettings') }}
        </RouterLink>
      </Button>
      <Button variant="ghost" :disabled="dismissal.isPending.value" @click="dismiss">
        {{ t('trainingStatus.welcome.dismiss') }}
      </Button>
    </div>
    <p v-if="dismissal.isError.value" class="text-body text-destructive" role="alert">
      {{ t('trainingStatus.sessionDays.error') }}
    </p>
  </Card>
</template>
