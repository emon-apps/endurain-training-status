<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { LockOpen } from '@lucide/vue'

import type { Activity } from '@/features/activities/types'
import type { TrackLock } from '@/features/activities/services/activityTrack'
import type { Units } from '@/features/activities/utils/format'

import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import { useToasts } from '@/composables/useToasts'
import { useDeleteTrackLockMutation } from '@/features/activities/composables/useActivityTrack'
import { formatDistance, formatHmsDuration } from '@/features/activities/utils/format'

const onTrack = defineModel<boolean>('onTrack', { required: true })
const props = defineProps<{
  /** The locked activity. */
  activity: Activity
  /** Its lock. */
  lock: TrackLock
  /** The viewer's unit system. */
  units: Units
}>()

const { t } = useI18n()
const toasts = useToasts()
const remove = useDeleteTrackLockMutation(() => props.activity.id)
const confirming = ref(false)

function distance(metres: number): string {
  const formatted = formatDistance(metres, props.activity.activityType, props.units)
  return `${formatted.value} ${formatted.unit}`
}

async function unlock(): Promise<void> {
  try {
    await remove.mutateAsync()
    confirming.value = false
    onTrack.value = false
    toasts.success(t('activities.track.removed'))
  } catch {
    toasts.error(t('activities.track.removeError'))
  }
}
</script>

<template>
  <Card class="flex flex-col gap-3" data-testid="track-lock-card">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <h2 class="text-card-heading">
        {{ t('activities.track.lockedOn', { name: lock.track.name, lane: lock.lane }) }}
      </h2>
      <Button variant="outline" size="sm" @click="confirming = true">
        <LockOpen class="size-4" aria-hidden="true" />
        {{ t('activities.track.remove') }}
      </Button>
    </div>

    <div class="flex items-center gap-2" role="group" :aria-label="t('activities.track.show')">
      <span class="text-hint">{{ t('activities.track.show') }}</span>
      <Button
        size="sm"
        :variant="onTrack ? 'outline' : 'default'"
        :aria-pressed="!onTrack"
        @click="onTrack = false"
      >
        {{ t('activities.track.showGps') }}
      </Button>
      <Button
        size="sm"
        :variant="onTrack ? 'default' : 'outline'"
        :aria-pressed="onTrack"
        @click="onTrack = true"
      >
        {{ t('activities.track.showTrack') }}
      </Button>
    </div>

    <p class="text-body">
      {{
        t('activities.track.summary', {
          total: distance(lock.total_distance_m),
          track: distance(lock.distance_m),
          gps: distance(lock.gps_distance_m),
        })
      }}
    </p>
    <p class="text-hint tabular-nums">
      {{
        t(
          'activities.track.lapTimes',
          {
            count: lock.lap_seconds.length,
            times: lock.lap_seconds.map(formatHmsDuration).join(' · '),
          },
          lock.lap_seconds.length,
        )
      }}
    </p>

    <ConfirmDialog
      v-model:open="confirming"
      :title="t('activities.track.removeTitle')"
      :description="t('activities.track.removeDescription')"
      :confirm-label="t('activities.track.remove')"
      :cancel-label="t('activities.track.cancel')"
      :close-label="t('activities.track.close')"
      :pending="remove.isPending.value"
      confirm-variant="destructive"
      @confirm="unlock"
    />
  </Card>
</template>
