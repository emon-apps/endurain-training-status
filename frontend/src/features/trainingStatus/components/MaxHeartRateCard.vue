<script setup lang="ts">
import { computed, ref, useTemplateRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import type { Athlete } from '@/features/trainingStatus/types'

import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { inputFieldClass } from '@/components/ui/input/fieldClasses'
import {
  useProfileQuery,
  useUpdateProfileMutation,
} from '@/features/profile/composables/useProfile'
import {
  MAX_HEART_RATE_ANCHOR,
  maxHeartRateError,
  maxHeartRateOffer,
  maxHeartRateTaken,
} from '@/features/trainingStatus/utils/maxHeartRate'
import { cn } from '@/lib/utils'
import { isStaleWrite } from '@/services/ifMatch'
import { toNumberOrNull } from '@/utils/number'

const props = defineProps<{ athlete: Athlete }>()
const { t } = useI18n()
const query = useProfileQuery()
const save = useUpdateProfileMutation()
const field = useTemplateRef<HTMLInputElement>('field')

const entered = computed(() => query.data.value?.maxHeartRate ?? null)
const value = ref<number | string>('')
const invalid = ref<string | null>(null)
watch(
  () => query.data.value,
  (read) => {
    value.value = read?.maxHeartRate ?? ''
    invalid.value = null
  },
  { immediate: true },
)
const busy = computed(() => !query.data.value || query.isFetching.value || save.isPending.value)

const taken = computed(() => {
  if (!query.data.value) return null
  return maxHeartRateTaken(props.athlete, entered.value)
})
const offer = computed(() => {
  const observed = query.data.value ? maxHeartRateOffer(props.athlete, entered.value) : null
  return observed === null ? null : Math.round(observed)
})
const line = computed(() => {
  const shown = taken.value
  if (!shown) return null
  if (shown.source === 'profile') return t('trainingStatus.maxHeartRate.entered', { hr: shown.hr })
  if (shown.source === 'age') return t('trainingStatus.maxHeartRate.age', { hr: shown.hr })
  return t('trainingStatus.maxHeartRate.default', { hr: shown.hr })
})

const error = computed(() => {
  if (!save.isError.value) return null
  if (isStaleWrite(save.error.value)) return t('app.staleError')
  return t('trainingStatus.sessionDays.error')
})

function send(maxHeartRate: number | null): void {
  const read = query.data.value
  if (read) save.mutate({ input: { maxHeartRate }, version: read.version })
}

function submit(): void {
  invalid.value = maxHeartRateError(
    value.value,
    field.value,
    t('settings.users.form.maxHeartRateInvalid'),
  )
  const hr = toNumberOrNull(value.value)
  if (invalid.value === null && hr !== null) send(hr)
}
</script>

<template>
  <Card :id="MAX_HEART_RATE_ANCHOR" class="scroll-mt-safe-nav">
    <form class="flex flex-col gap-1.5" novalidate @submit.prevent="submit">
      <h3 class="text-item-title">
        <label for="training-status-max-hr">{{ t('trainingStatus.maxHeartRate.title') }}</label>
      </h3>
      <div class="flex flex-wrap items-center gap-2">
        <input
          id="training-status-max-hr"
          ref="field"
          v-model.number="value"
          type="number"
          inputmode="numeric"
          :class="cn(inputFieldClass, 'w-24')"
          :placeholder="taken ? String(taken.hr) : undefined"
          :aria-invalid="Boolean(invalid)"
        />
        <span class="text-hint">{{ t('units.bpm') }}</span>
        <Button type="submit" size="sm" variant="outline" :disabled="busy">
          {{ t('trainingStatus.maxHeartRate.save') }}
        </Button>
        <Button
          v-if="entered !== null"
          type="button"
          size="sm"
          variant="ghost"
          :disabled="busy"
          @click="send(null)"
        >
          {{ t('trainingStatus.maxHeartRate.clear') }}
        </Button>
      </div>
      <p v-if="invalid" class="text-field-error" aria-live="polite">{{ invalid }}</p>
      <p v-if="line" class="text-hint">{{ line }}</p>
      <div v-if="offer !== null" class="flex flex-wrap items-center gap-2">
        <p class="text-hint">
          {{ t('trainingStatus.maxHeartRate.observed', { observed: offer }) }}
        </p>
        <Button type="button" size="sm" variant="outline" :disabled="busy" @click="send(offer)">
          {{ t('trainingStatus.maxHeartRate.adopt', { observed: offer }) }}
        </Button>
      </div>
      <p v-if="error" class="text-hint text-destructive" role="alert">{{ error }}</p>
    </form>
  </Card>
</template>
