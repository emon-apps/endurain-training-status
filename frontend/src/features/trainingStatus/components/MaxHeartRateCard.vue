<script setup lang="ts">
import { computed, ref, useTemplateRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import type { ProfileEditInput } from '@/features/profile/types'
import type { Athlete } from '@/features/trainingStatus/types'

import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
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
import { todayIsoDate } from '@/utils/datetime'
import { toNumberOrNull } from '@/utils/number'

// Without an athlete only the profile is read and written: no source to name, no reading to offer.
const props = defineProps<{ athlete?: Athlete }>()
const { t } = useI18n()
const query = useProfileQuery()
const save = useUpdateProfileMutation()
const field = useTemplateRef<HTMLInputElement>('field')
const today = todayIsoDate()

const entered = computed(() => query.data.value?.maxHeartRate ?? null)
const born = computed(() => query.data.value?.birthdate ?? null)
const birthdate = ref('')
const value = ref<number | string>('')
const invalid = ref<string | null>(null)
const birthdateInvalid = ref<string | null>(null)
watch(
  () => query.data.value,
  (read) => {
    birthdate.value = read?.birthdate ?? ''
    value.value = read?.maxHeartRate ?? ''
    invalid.value = null
    birthdateInvalid.value = null
  },
  { immediate: true },
)
const busy = computed(() => !query.data.value || query.isFetching.value || save.isPending.value)

// The status follows a birth date write some seconds late: age without a date, or the default
// with one, is a status still behind the profile read.
const taken = computed(() => {
  if (!query.data.value || !props.athlete) return null
  const shown = maxHeartRateTaken(props.athlete, entered.value)
  if (shown?.source === 'age' && born.value === null) return null
  if (shown?.source === 'default' && born.value !== null) return null
  return shown
})
const offer = computed(() => {
  const observed =
    taken.value && props.athlete ? maxHeartRateOffer(props.athlete, entered.value) : null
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
  const read = query.data.value
  if (!read) return
  invalid.value = maxHeartRateError(
    value.value,
    field.value,
    t('settings.users.form.maxHeartRateInvalid'),
  )
  birthdateInvalid.value =
    birthdate.value > today ? t('trainingStatus.welcome.birthdateFuture') : null
  const hr = toNumberOrNull(value.value)
  const input: Partial<ProfileEditInput> = {}
  // An emptied date is left out: clearing it is the profile's to do, not this card's.
  if (birthdate.value && birthdate.value !== read.birthdate) input.birthdate = birthdate.value
  if (hr !== null) input.maxHeartRate = hr
  // The `watch` refires only on a new read: an emptied field would otherwise stay empty.
  if (!birthdate.value) birthdate.value = read.birthdate ?? ''
  if (invalid.value || birthdateInvalid.value || !Object.keys(input).length) return
  save.mutate({ input, version: read.version })
}
</script>

<template>
  <Card :id="MAX_HEART_RATE_ANCHOR" class="scroll-mt-safe-nav">
    <form class="flex flex-col gap-1.5" novalidate @submit.prevent="submit">
      <h3 class="text-item-title">{{ t('trainingStatus.maxHeartRate.title') }}</h3>
      <label for="training-status-birthdate" class="text-caption text-foreground">
        {{ t('settings.users.form.birthdate') }}
      </label>
      <Input
        id="training-status-birthdate"
        v-model="birthdate"
        type="date"
        :max="today"
        class="w-44"
        :aria-invalid="Boolean(birthdateInvalid)"
      />
      <p v-if="birthdateInvalid" class="text-field-error" aria-live="polite">
        {{ birthdateInvalid }}
      </p>
      <label for="training-status-max-hr" class="text-caption text-foreground">
        {{ t('settings.users.form.maxHeartRate') }}
      </label>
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
