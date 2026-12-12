<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { CalendarPlus } from '@lucide/vue'

import type { Suggestion } from '@/features/trainingStatus/types'

import { Button } from '@/components/ui/button'
import { useToasts } from '@/composables/useToasts'
import { useDownloadWeekCalendarMutation } from '@/features/trainingStatus/composables/useTrainingStatus'
import { hasCalendarEntries } from '@/features/trainingStatus/utils/suggestion'
import { downloadBlob } from '@/lib/download'

// The app's layer swaps this file for an empty one: `OVERRIDES` of `mobile/web/vite.config.ts`.
const props = defineProps<{ suggestion: Suggestion }>()

const { t } = useI18n()
const toasts = useToasts()
const download = useDownloadWeekCalendarMutation()

const shown = computed(() => hasCalendarEntries(props.suggestion))
const saved = ref(false)

function save() {
  saved.value = false
  download.mutate(undefined, {
    onSuccess: (blob) => {
      // A fixed name: nothing of the athlete in what their downloads show.
      downloadBlob(blob, 'week.ics')
      saved.value = true
    },
    onError: () => toasts.error(t('app.error.toast')),
  })
}
</script>

<template>
  <div v-if="shown" class="flex flex-col gap-2">
    <Button variant="outline" class="self-start" :disabled="download.isPending.value" @click="save">
      <CalendarPlus class="size-4" aria-hidden="true" />
      {{ t('trainingStatus.week.calendar.add') }}
    </Button>
    <p v-if="saved" class="text-body" role="status">
      {{ t('trainingStatus.week.calendar.saved') }}
    </p>
  </div>
</template>
