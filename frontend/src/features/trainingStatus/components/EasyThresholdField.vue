<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import type { Balance } from '@/features/trainingStatus/types'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  useSettingsMutation,
  useSettingsQuery,
} from '@/features/trainingStatus/composables/useTrainingStatus'
import { isStaleWrite } from '@/services/ifMatch'

const props = defineProps<{ balance: Balance }>()
const { t } = useI18n()
const query = useSettingsQuery()
const settings = useSettingsMutation()

const given = computed(() => props.balance.easy_hr_given)
const stored = computed(() => query.data.value?.easy_hr ?? null)
const value = ref('')
watch(
  () => query.data.value,
  (read) => (value.value = read?.easy_hr == null ? '' : String(read.easy_hr)),
  { immediate: true },
)
const busy = computed(() => !query.data.value || settings.isPending.value)

const note = computed(() => {
  const { easy_hr: hr, easy_hr_entered: entered } = props.balance
  if (settings.isError.value)
    return isStaleWrite(settings.error.value)
      ? t('app.staleError')
      : t('trainingStatus.balance.easy.error')
  if (entered) return t('trainingStatus.balance.easy.entered', { hr: Math.round(hr) })
  if (given.value !== null) return t('trainingStatus.balance.easy.ignored', { hr: given.value })
  return t('trainingStatus.balance.easy.default', { hr: Math.round(hr) })
})

function send(easyHr: number | null): void {
  const read = query.data.value
  if (read) settings.mutate({ easy_hr: easyHr, version: read.version })
}

function save(): void {
  const hr = Number(value.value)
  if (String(value.value).trim() && Number.isFinite(hr)) send(Math.round(hr))
}
</script>

<template>
  <form class="flex flex-col gap-1.5 border-t border-border pt-3" @submit.prevent="save">
    <label for="training-status-easy-hr" class="text-caption font-medium text-foreground">
      {{ t('trainingStatus.balance.easy.label') }}
    </label>
    <p class="text-hint">{{ t('trainingStatus.balance.easy.hint') }}</p>
    <div class="flex flex-wrap items-center gap-2">
      <Input
        id="training-status-easy-hr"
        v-model="value"
        type="number"
        inputmode="numeric"
        class="w-24"
        :placeholder="String(Math.round(balance.easy_hr))"
      />
      <span class="text-hint">{{ t('trainingStatus.balance.easy.unit') }}</span>
      <Button type="submit" size="sm" variant="outline" :disabled="busy">
        {{ t('trainingStatus.balance.easy.save') }}
      </Button>
      <Button
        v-if="stored !== null"
        type="button"
        size="sm"
        variant="ghost"
        :disabled="busy"
        @click="send(null)"
      >
        {{ t('trainingStatus.balance.easy.clear') }}
      </Button>
    </div>
    <p class="text-hint" :class="settings.isError.value ? 'text-destructive' : ''">{{ note }}</p>
  </form>
</template>
