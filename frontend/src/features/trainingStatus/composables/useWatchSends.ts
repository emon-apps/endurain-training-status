import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuery, useQueryClient } from '@tanstack/vue-query'

import type {
  GarminSyncStatus,
  SentWorkout,
  SentWorkoutPage,
  WorkoutKind,
} from '@/features/integrations/types'

import { useJobQuery } from '@/composables/useJobQuery'
import { useCurrentUser } from '@/features/auth/composables/useCurrentUser'
import {
  useRemoveSentWorkoutMutation,
  useSendWorkoutMutation,
} from '@/features/integrations/composables/useIntegrations'
import { listSentWorkouts } from '@/features/integrations/services/garmin'
import { isProblem, retryWaitMessage } from '@/services/problems'
import { queryKeys } from '@/services/queryKeys'

/**
 * Reads the sessions sent to the watch from today to Sunday. Without a linked Garmin Connect
 * account nothing is asked.
 *
 * @returns The TanStack Query result; `data` stays undefined until the server answered.
 */
export function useWatchSendsQuery() {
  const { data: user } = useCurrentUser()
  return useQuery<SentWorkoutPage, Error>({
    queryKey: queryKeys.trainingStatus.watchSends(),
    queryFn: ({ signal }) => listSentWorkouts(signal),
    enabled: computed(() => !!user.value?.isGarminConnectLinked),
  })
}

/**
 * The sessions on the watch to show, or undefined when none may be shown: Garmin Connect is not
 * linked, or the last read has not answered or failed.
 *
 * TanStack Query keeps the last answer through a failed read and once the query is disabled: an
 * account unlinked, or a send removed elsewhere, would otherwise still show.
 *
 * @returns The sends from today to Sunday, or undefined.
 */
export function useWatchSends() {
  const { data: user } = useCurrentUser()
  const query = useWatchSendsQuery()
  return computed<SentWorkout[] | undefined>(() =>
    user.value?.isGarminConnectLinked && !query.isError.value ? query.data.value?.items : undefined,
  )
}

/**
 * Sends a session to the watch or removes one, follows the job, and says how it went in one line.
 * The sends are read again once the job ends, whatever its outcome.
 *
 * @returns `send` and `remove` start the work; `running` holds while it is under way; `message` is
 *   the line to show, or null.
 */
export function useWatchActions() {
  const { t } = useI18n()
  const client = useQueryClient()
  const sendMutation = useSendWorkoutMutation()
  const removeMutation = useRemoveSentWorkoutMutation()
  const action = ref<'send' | 'remove' | null>(null)
  const jobId = ref<string | null>(null)
  const already = ref(false)
  const job = useJobQuery<'garmin_sync_workout'>(jobId, { intervalMs: 3000 })
  const mutation = computed(() => (action.value === 'remove' ? removeMutation : sendMutation))

  const reread = () => client.invalidateQueries({ queryKey: queryKeys.trainingStatus.watchSends() })
  watch(
    () => job.data.value?.status,
    (status) => {
      if (status === 'succeeded' || status === 'failed') void reread()
    },
  )

  function begin(next: 'send' | 'remove') {
    action.value = next
    already.value = false
    jobId.value = null
  }

  // A 409 names the running job, which may hold another session: it is not followed.
  const follow = (started: GarminSyncStatus) => {
    jobId.value = started.id
  }

  function send(date: string, kind: WorkoutKind) {
    begin('send')
    sendMutation.mutate(
      { date, kind },
      {
        onSuccess: (started) => {
          if (started) follow(started)
          else {
            already.value = true
            void reread()
          }
        },
      },
    )
  }

  function remove(id: string) {
    begin('remove')
    removeMutation.mutate(id, {
      onSuccess: follow,
      // The send may already be gone: what is left is read again.
      onError: (error) => {
        if (isProblem(error, 'not-found')) void reread()
      },
    })
  }

  const running = computed(
    () =>
      sendMutation.isPending.value ||
      removeMutation.isPending.value ||
      (jobId.value !== null &&
        !['succeeded', 'failed'].includes(job.data.value?.status ?? 'queued')),
  )

  const message = computed(() => {
    const removing = action.value === 'remove'
    if (running.value) {
      return t(`trainingStatus.session.watch.${removing ? 'removing' : 'sending'}`)
    }
    if (already.value) return t('trainingStatus.session.watch.already')
    const failed = t(`trainingStatus.session.watch.${removing ? 'removeFailed' : 'failed'}`)
    const status = jobId.value !== null ? job.data.value?.status : undefined
    if (status === 'succeeded') {
      return t(`trainingStatus.session.watch.${removing ? 'removed' : 'sent'}`)
    }
    if (status === 'failed') return failed
    const error = action.value === null ? null : mutation.value.error.value
    if (!error) return null
    if (!removing && isProblem(error, 'invalid-input')) {
      return t('trainingStatus.session.watch.nothing')
    }
    if (isProblem(error, 'conflict')) return t('trainingStatus.session.watch.busy')
    return retryWaitMessage(error, t) ?? failed
  })

  return { send, remove, running, message }
}
