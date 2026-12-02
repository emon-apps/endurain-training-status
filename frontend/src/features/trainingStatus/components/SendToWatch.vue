<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { Watch } from '@lucide/vue'

import type { GarminSyncStatus, StrengthSlot } from '@/features/integrations/types'
import type { Severity } from '@/types'

import { Button } from '@/components/ui/button'
import { useJobQuery } from '@/composables/useJobQuery'
import { useToasts } from '@/composables/useToasts'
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

const said = (kind: Severity, text: string) => ({ kind, text })
const outcome = computed(() => {
  if (running.value) return null
  if (already.value) return said('info', t('trainingStatus.session.watch.already'))
  const status = jobId.value !== null ? job.data.value?.status : undefined
  if (status === 'succeeded') return said('success', t('trainingStatus.session.watch.sent'))
  if (status === 'failed') return said('error', t('trainingStatus.session.watch.failed'))
  const error = send.value.error.value
  if (!error) return null
  if (isProblem(error, 'invalid-input')) {
    return said('info', t('trainingStatus.session.watch.nothing'))
  }
  if (isProblem(error, 'conflict')) return said('info', t('trainingStatus.session.watch.busy'))
  return said('error', retryWaitMessage(error, t) ?? t('trainingStatus.session.watch.failed'))
})

// The strength button ends its page: an outcome written under it would grow behind the bottom bar.
const toasts = useToasts()
watch(outcome, (now, before) => {
  if (props.strength === undefined || !now || now.text === before?.text) return
  toasts.notify(now.kind, now.text)
})

const message = computed(() => {
  if (running.value) return t('trainingStatus.session.watch.sending')
  return props.strength === undefined ? (outcome.value?.text ?? null) : null
})
</script>

<template>
  <div class="flex gap-2" :class="strength === undefined ? 'flex-col' : 'flex-col-reverse'">
    <Button class="self-start" :disabled="running" @click="start">
      <Watch class="size-4" aria-hidden="true" />
      {{ t('trainingStatus.session.watch.send') }}
    </Button>
    <p v-if="message" class="text-body" role="status">{{ message }}</p>
  </div>
</template>
