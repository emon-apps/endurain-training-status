<script setup lang="ts">
import { computed, ref, useTemplateRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import type { ProfileEditInput } from '@/features/profile/types'

import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { inputFieldClass } from '@/components/ui/input/fieldClasses'
import {
  useProfileQuery,
  useUpdateProfileMutation,
} from '@/features/profile/composables/useProfile'
import { maxHeartRateValidator } from '@/features/users/utils/userFieldOptions'
import { cn } from '@/lib/utils'
import { isStaleWrite } from '@/services/ifMatch'
import { todayIsoDate } from '@/utils/datetime'
import { toNumberOrNull } from '@/utils/number'

const { t } = useI18n()
const query = useProfileQuery()
const save = useUpdateProfileMutation()
const today = todayIsoDate()
const maxHrField = useTemplateRef<HTMLInputElement>('maxHrField')

const birthdate = ref('')
const maxHr = ref<number | string>('')
const checked = ref<{ birthdate?: string; maxHr?: string }>({})
watch(
  () => query.data.value,
  (read) => {
    birthdate.value = read?.birthdate ?? ''
    maxHr.value = read?.maxHeartRate ?? ''
    checked.value = {}
  },
  { immediate: true },
)

const busy = computed(() => !query.data.value || query.isFetching.value || save.isPending.value)

const message = computed(() => {
  if (!save.error.value) return null
  return isStaleWrite(save.error.value)
    ? t('trainingStatus.strengthSettings.stale')
    : t('trainingStatus.sessionDays.error')
})

function submit(): void {
  const read = query.data.value
  if (!read) return
  const hrInvalidMessage = t('settings.users.form.maxHeartRateInvalid')
  const hr = toNumberOrNull(maxHr.value)
  // A number field holding text reads as empty: only `badInput` tells it from a field left blank.
  const unreadable = Boolean(maxHrField.value?.validity.badInput)
  const hrInvalid =
    unreadable || (hr !== null && !Number.isInteger(hr))
      ? hrInvalidMessage
      : maxHeartRateValidator(hrInvalidMessage)(maxHr.value)
  checked.value = {
    birthdate: birthdate.value > today ? t('trainingStatus.welcome.birthdateFuture') : undefined,
    maxHr: hrInvalid ?? undefined,
  }
  if (checked.value.birthdate || checked.value.maxHr) return
  // An empty field is left out: clearing a stored value is the profile's to do, not this card's.
  const input: Partial<ProfileEditInput> = {}
  if (birthdate.value) input.birthdate = birthdate.value
  if (hr !== null) input.maxHeartRate = hr
  if (!Object.keys(input).length) return
  save.mutate({ input, version: read.version })
}
</script>

<template>
  <Card class="flex flex-col gap-3">
    <h3 class="text-item-title">{{ t('trainingStatus.welcome.heartRate') }}</h3>
    <form class="flex flex-col gap-3" novalidate @submit.prevent="submit">
      <div class="grid gap-3 sm:grid-cols-2">
        <div class="flex flex-col gap-1.5">
          <label for="training-status-welcome-birthdate" class="text-caption text-foreground">
            {{ t('settings.users.form.birthdate') }}
          </label>
          <Input
            id="training-status-welcome-birthdate"
            v-model="birthdate"
            type="date"
            :max="today"
            :aria-invalid="Boolean(checked.birthdate)"
          />
          <p v-if="checked.birthdate" class="text-field-error" aria-live="polite">
            {{ checked.birthdate }}
          </p>
        </div>
        <div class="flex flex-col gap-1.5">
          <label for="training-status-welcome-max-hr" class="text-caption text-foreground">
            {{ t('settings.users.form.maxHeartRate') }}
          </label>
          <div class="flex items-center gap-2">
            <input
              id="training-status-welcome-max-hr"
              ref="maxHrField"
              v-model.number="maxHr"
              type="number"
              inputmode="numeric"
              :class="cn(inputFieldClass, 'w-28')"
              :aria-invalid="Boolean(checked.maxHr)"
            />
            <span class="text-hint">{{ t('units.bpm') }}</span>
          </div>
          <p v-if="checked.maxHr" class="text-field-error" aria-live="polite">
            {{ checked.maxHr }}
          </p>
        </div>
      </div>
      <div>
        <Button type="submit" size="sm" :disabled="busy">
          {{ t('trainingStatus.welcome.save') }}
        </Button>
      </div>
    </form>
    <p v-if="message" class="text-body text-destructive" role="alert">{{ message }}</p>
  </Card>
</template>
