<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import type { Activity } from '@/features/activities/types'
import type { TrackLockInput } from '@/features/activities/services/activityTrack'

import { FormDialog } from '@/components/ui/form-dialog'
import { FormField } from '@/components/ui/form-field'
import { Input } from '@/components/ui/input'
import { LoadingState } from '@/components/ui/loading-state'
import { Select } from '@/components/ui/select'
import { useToasts } from '@/composables/useToasts'
import {
  useCreateTrackLockMutation,
  useTrackLockPreviewQuery,
  useTracksNearQuery,
} from '@/features/activities/composables/useActivityTrack'
import { formatHmsDuration } from '@/features/activities/utils/format'
import { formatZonedDateTime } from '@/utils/datetime'

const open = defineModel<boolean>('open', { required: true })
const props = defineProps<{
  /** The activity to lock, owned by the viewer. */
  activity: Activity
}>()

const { t, locale } = useI18n()
const toasts = useToasts()

const LANES = [1, 2, 3, 4, 5, 6, 7, 8]
const NEW_TRACK = 'new'
const MIN_LAP_M = 150
const MAX_LAP_M = 500

const tracks = useTracksNearQuery(() => props.activity.id, open)
const choice = ref<string>(NEW_TRACK)
const lane = ref(1)
// What is typed, and what the preview is worked out from: the latter follows once a field is left, not on
// every key, since each preview lays the whole run again.
const name = ref('')
const lapM = ref('400')
const chosenName = ref('')
const chosenLapM = ref('400')

// A known track nearby is proposed first, with the lane run there last.
watch(
  () => tracks.data.value,
  (found) => {
    const nearest = found?.[0]
    if (nearest) {
      choice.value = nearest.id
      lane.value = nearest.last_lane ?? 1
    }
  },
  { immediate: true },
)

const lapValue = computed(() => Number(chosenLapM.value.replace(',', '.')))
const lapValid = computed(
  () =>
    Number.isFinite(lapValue.value) && lapValue.value >= MIN_LAP_M && lapValue.value <= MAX_LAP_M,
)
const input = computed<TrackLockInput | null>(() => {
  if (choice.value !== NEW_TRACK) {
    return { track_id: choice.value, lane: lane.value }
  }
  const trimmed = chosenName.value.trim()
  return trimmed && lapValid.value
    ? { new_track: { name: trimmed, lap_m: lapValue.value }, lane: lane.value }
    : null
})

const preview = useTrackLockPreviewQuery(() => props.activity.id, input)
const create = useCreateTrackLockMutation(() => props.activity.id)

function clock(iso: string): string {
  return formatZonedDateTime(iso, props.activity.timezone, locale.value, { timeStyle: 'short' })
}

const metres = (value: number) => Math.round(value).toLocaleString(locale.value)

async function submit(): Promise<void> {
  if (!input.value) {
    return
  }
  try {
    await create.mutateAsync(input.value)
    toasts.success(t('activities.track.locked'))
    open.value = false
  } catch {
    toasts.error(t('activities.track.lockError'))
  }
}
</script>

<template>
  <FormDialog
    v-model:open="open"
    :title="t('activities.track.title')"
    :description="t('activities.track.description')"
    :submit-label="t('activities.track.submit')"
    :cancel-label="t('activities.track.cancel')"
    :close-label="t('activities.track.close')"
    :submitting="create.isPending.value"
    :can-submit="!!preview.data.value"
    @submit="submit"
  >
    <div class="flex flex-col gap-4">
      <FormField :label="t('activities.track.track')">
        <template #default="{ fieldId }">
          <Select :id="fieldId" v-model="choice">
            <option v-for="track in tracks.data.value ?? []" :key="track.id" :value="track.id">
              {{
                t('activities.track.known', {
                  name: track.name,
                  lap: track.lap_m.toLocaleString(locale, { maximumFractionDigits: 1 }),
                })
              }}
            </option>
            <option :value="NEW_TRACK">{{ t('activities.track.new') }}</option>
          </Select>
        </template>
      </FormField>

      <template v-if="choice === NEW_TRACK">
        <FormField :label="t('activities.track.name')" required>
          <template #default="{ fieldId }">
            <Input
              :id="fieldId"
              v-model="name"
              maxlength="100"
              autocomplete="off"
              @change="chosenName = name"
            />
          </template>
        </FormField>
        <FormField
          :label="t('activities.track.lapLength')"
          :hint="t('activities.track.lapLengthHint')"
          :error="lapValid ? undefined : t('activities.track.lapLengthError')"
        >
          <template #default="{ fieldId, describedBy, invalid }">
            <Input
              :id="fieldId"
              v-model="lapM"
              inputmode="decimal"
              :aria-describedby="describedBy"
              :aria-invalid="invalid"
              @change="chosenLapM = lapM"
            />
          </template>
        </FormField>
      </template>

      <FormField :label="t('activities.track.lane')">
        <template #default="{ fieldId }">
          <Select :id="fieldId" v-model="lane">
            <option v-for="n in LANES" :key="n" :value="n">{{ n }}</option>
          </Select>
        </template>
      </FormField>

      <section
        class="flex flex-col gap-1 rounded-input border border-border p-3"
        aria-live="polite"
      >
        <h3 class="text-item-title">{{ t('activities.track.preview') }}</h3>
        <LoadingState v-if="preview.isFetching.value" :label="t('activities.track.computing')" />
        <p v-else-if="preview.isError.value" class="text-body text-destructive">
          {{
            choice === NEW_TRACK ? t('activities.track.notLearned') : t('activities.track.noLap')
          }}
        </p>
        <template v-else-if="preview.data.value">
          <p class="text-body">
            {{
              t('activities.track.onTrack', {
                from: clock(preview.data.value.started_at),
                to: clock(preview.data.value.ended_at),
              })
            }}
          </p>
          <p class="text-body">
            {{
              t(
                'activities.track.laps',
                { count: preview.data.value.lap_seconds.length, lane: preview.data.value.lane },
                preview.data.value.lap_seconds.length,
              )
            }}
          </p>
          <p class="text-body">
            {{
              t('activities.track.distance', {
                track: metres(preview.data.value.distance_m),
                gps: metres(preview.data.value.gps_distance_m),
              })
            }}
          </p>
          <p class="text-hint tabular-nums">
            {{ preview.data.value.lap_seconds.map(formatHmsDuration).join(' · ') }}
          </p>
        </template>
        <p v-else class="text-hint">{{ t('activities.track.choose') }}</p>
      </section>
    </div>
  </FormDialog>
</template>
