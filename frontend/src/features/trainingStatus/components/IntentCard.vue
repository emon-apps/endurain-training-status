<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { Intent } from '@/features/trainingStatus/types'

import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import {
  useIntentMutation,
  useIntentQuery,
} from '@/features/trainingStatus/composables/useTrainingStatus'
import { isStaleWrite, rowVersion } from '@/services/ifMatch'

const INTENTS: Intent['intent'][] = ['maintain', 'normal', 'performance']

const { t } = useI18n()
const query = useIntentQuery()
const save = useIntentMutation()

const stored = computed(() => query.data.value?.intent ?? null)
// Not before the version is read, nor while it is read again after a failure: a tap would go out at a wrong one.
const busy = computed(() => !query.data.value || query.isFetching.value || save.isPending.value)

const error = computed(() => {
  if (!save.error.value) return null
  return isStaleWrite(save.error.value) ? t('app.staleError') : t('trainingStatus.intent.error')
})

function pick(intent: Intent['intent']): void {
  const read = query.data.value
  if (read && intent !== read.intent) save.mutate({ intent, version: rowVersion(read.version) })
}
</script>

<template>
  <Card v-if="query.data.value || !query.isError.value" class="flex flex-col gap-3">
    <span class="text-item-title">{{ t('trainingStatus.intent.title') }}</span>
    <div
      class="flex self-start rounded-input bg-muted p-0.5"
      role="group"
      :aria-label="t('trainingStatus.intent.title')"
    >
      <Button
        v-for="intent in INTENTS"
        :key="intent"
        size="sm"
        :variant="stored === intent ? 'outline' : 'ghost'"
        :aria-pressed="stored === intent"
        :disabled="busy"
        @click="pick(intent)"
      >
        {{ t(`trainingStatus.intent.options.${intent}.label`) }}
      </Button>
    </div>
    <p v-if="stored" class="text-hint">{{ t(`trainingStatus.intent.options.${stored}.text`) }}</p>
    <p v-if="error" class="text-body text-destructive" role="alert">{{ error }}</p>
  </Card>
</template>
