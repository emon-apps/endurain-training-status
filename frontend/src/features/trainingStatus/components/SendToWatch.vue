<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { Watch } from '@lucide/vue'

import type { GarminSyncStatus, StrengthSlot } from '@/features/integrations/types'

import { Button } from '@/components/ui/button'
import { useJobQuery } from '@/composables/useJobQuery'
import {
  useSendTodaysStrengthMutation,
  useSendTodaysWorkoutMutation,
} from '@/features/integrations/composables/useIntegrations'
import { isProblem, retryWaitMessage } from '@/services/problems'

// Without `strength` the button sends today's run.
const props = defineProps<{ strength?: StrengthSlot }>()

const { t } = useI18n()
const sendRun = useSendTodaysWorkoutMutation()
const sendStrength = useSendTodaysStrengthMutation()
const send = computed(() => (props.strength === undefined ? sendRun : sendStrength))
const jobId = ref<string | null>(null)
const already = ref(false)
const job = useJobQuery<'garmin_sync_workout'>(jobId, { intervalMs: 3000 })

function start() {
  already.value = false
  jobId.value = null
  const callbacks = {
    // A 409 names the running send, which may carry another session: it is not followed.
    onSuccess: (sent: GarminSyncStatus | null) => {
      if (sent) jobId.value = sent.id
      else already.value = true
    },
  }
  if (props.strength === undefined) sendRun.mutate(undefined, callbacks)
  else sendStrength.mutate(props.strength, callbacks)
}

const running = computed(
  () =>
    send.value.isPending.value ||
    (jobId.value !== null && !['succeeded', 'failed'].includes(job.data.value?.status ?? 'queued')),
)

const message = computed(() => {
  if (running.value) return t('trainingStatus.session.watch.sending')
  if (already.value) return t('trainingStatus.session.watch.already')
  const status = jobId.value !== null ? job.data.value?.status : undefined
  if (status === 'succeeded') return t('trainingStatus.session.watch.sent')
  if (status === 'failed') return t('trainingStatus.session.watch.failed')
  const error = send.value.error.value
  if (!error) return null
  if (isProblem(error, 'invalid-input')) return t('trainingStatus.session.watch.nothing')
  if (isProblem(error, 'conflict')) return t('trainingStatus.session.watch.busy')
  return retryWaitMessage(error, t) ?? t('trainingStatus.session.watch.failed')
})
</script>

<template>
  <div class="flex flex-col gap-2">
    <Button class="self-start" :disabled="running" @click="start">
      <Watch class="size-4" aria-hidden="true" />
      {{ t('trainingStatus.session.watch.send') }}
    </Button>
    <p v-if="message" class="text-body" role="status">{{ message }}</p>
  </div>
</template>
