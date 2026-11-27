<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { Watch } from '@lucide/vue'

import { Button } from '@/components/ui/button'
import { useJobQuery } from '@/composables/useJobQuery'
import { useSendTodaysWorkoutMutation } from '@/features/integrations/composables/useIntegrations'
import { isProblem, retryWaitMessage } from '@/services/problems'
import { runningJobId } from '@/services/jobStatus'

const { t } = useI18n()
const send = useSendTodaysWorkoutMutation()
const jobId = ref<string | null>(null)
const already = ref(false)
const job = useJobQuery<'garmin_sync_workout'>(jobId, { intervalMs: 3000 })

function start() {
  already.value = false
  jobId.value = null
  send.mutate(undefined, {
    onSuccess: (sent) => {
      if (sent) jobId.value = sent.id
      else already.value = true
    },
    onError: (error) => {
      jobId.value = runningJobId(error)
    },
  })
}

const running = computed(
  () =>
    send.isPending.value ||
    (jobId.value !== null && !['succeeded', 'failed'].includes(job.data.value?.status ?? 'queued')),
)

const message = computed(() => {
  if (running.value) return t('trainingStatus.session.watch.sending')
  if (already.value) return t('trainingStatus.session.watch.already')
  const status = jobId.value !== null ? job.data.value?.status : undefined
  if (status === 'succeeded') return t('trainingStatus.session.watch.sent')
  if (status === 'failed') return t('trainingStatus.session.watch.failed')
  const error = send.error.value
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
