<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { StrengthSettings } from '@/features/trainingStatus/types'

import { Card } from '@/components/ui/card'
import { Select } from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import {
  useStrengthSettingsMutation,
  useStrengthSettingsQuery,
} from '@/features/trainingStatus/composables/useTrainingStatus'
import { useWeekdays } from '@/features/trainingStatus/composables/useWeekdays'
import { isStaleWrite } from '@/services/ifMatch'

type Equipment = StrengthSettings['equipment'][number]
type Slot = 'day_a' | 'day_b'

const { t } = useI18n()
const { weekdays } = useWeekdays()
const query = useStrengthSettingsQuery()
const save = useStrengthSettingsMutation()

const SLOTS: Slot[] = ['day_a', 'day_b']

const EQUIPMENT: Equipment[] = [
  'dumbbells',
  'heavy_dumbbells',
  'kettlebell',
  'barbell',
  'pull_up_bar',
  'bench',
  'gym_ball',
  'jump_rope',
]

/**
 * The server replaces the whole settings, so every change sends all four fields. A copy kept
 * offline can still hold an item no longer offered, which the server refuses: only the items
 * offered are sent.
 */
function store(next: StrengthSettings) {
  const { enabled, equipment, day_a, day_b, version } = next
  save.mutate({
    enabled,
    equipment: equipment.filter((e) => EQUIPMENT.includes(e)),
    day_a,
    day_b,
    version,
  })
}

function turn(settings: StrengthSettings, on: boolean) {
  store({ ...settings, enabled: on })
}

function toggle(settings: StrengthSettings, item: Equipment, on: boolean) {
  store({
    ...settings,
    equipment: EQUIPMENT.filter((e) => (e === item ? on : settings.equipment.includes(e))),
  })
}

function value(settings: StrengthSettings, slot: Slot): string {
  const day = settings[slot]
  return day == null ? '' : String(day)
}

/**
 * The server refuses both sessions on one day or on two days running, Sunday then Monday
 * included, so neither the other session's day nor its two neighbours are offered.
 */
function taken(settings: StrengthSettings, slot: Slot, day: number): boolean {
  const other = settings[slot === 'day_a' ? 'day_b' : 'day_a']
  if (other === null) return false
  return [0, 1, 6].includes((day - other + 7) % 7)
}

function pick(settings: StrengthSettings, slot: Slot, picked: string) {
  store({ ...settings, [slot]: picked === '' ? null : Number(picked) })
}

const error = computed(() => {
  if (!save.error.value) return null
  return isStaleWrite(save.error.value)
    ? t('trainingStatus.strengthSettings.stale')
    : t('trainingStatus.strengthSettings.error')
})
</script>

<template>
  <Card v-if="query.data.value" class="flex flex-col gap-3">
    <div class="flex flex-col gap-1">
      <h3 class="text-item-title">{{ t('trainingStatus.strengthSettings.title') }}</h3>
      <p v-if="query.data.value.enabled" class="text-body">
        {{ t('trainingStatus.strengthSettings.hint') }}
      </p>
    </div>
    <Switch
      :model-value="query.data.value.enabled"
      :disabled="save.isPending.value"
      @update:model-value="(on: boolean) => turn(query.data.value!, on)"
    >
      {{ t('trainingStatus.strengthSettings.enabled') }}
    </Switch>
    <div v-if="query.data.value.enabled" class="flex flex-col gap-2">
      <label v-for="slot in SLOTS" :key="slot" class="flex items-center justify-between gap-3">
        <span class="text-body text-foreground">
          {{ t(`trainingStatus.strengthSettings.days.${slot}`) }}
        </span>
        <Select
          class="w-52 shrink-0"
          :model-value="value(query.data.value, slot)"
          :disabled="save.isPending.value"
          @update:model-value="(picked: string) => pick(query.data.value!, slot, picked)"
        >
          <option value="">{{ t('trainingStatus.strengthSettings.none') }}</option>
          <option
            v-for="(name, i) in weekdays"
            :key="i"
            :value="String(i)"
            :disabled="taken(query.data.value, slot, i)"
          >
            {{ name }}
          </option>
        </Select>
      </label>
    </div>
    <div v-if="query.data.value.enabled" class="flex flex-col gap-1">
      <span class="text-body text-foreground">
        {{ t('trainingStatus.strengthSettings.equipmentTitle') }}
      </span>
      <Switch
        v-for="item in EQUIPMENT"
        :key="item"
        :model-value="query.data.value.equipment.includes(item)"
        :disabled="save.isPending.value"
        @update:model-value="(on: boolean) => toggle(query.data.value!, item, on)"
      >
        {{ t(`trainingStatus.strengthSettings.equipment.${item}`) }}
      </Switch>
      <p class="text-hint">{{ t('trainingStatus.strengthSettings.bodyweight') }}</p>
    </div>
    <p v-if="error" class="text-body text-destructive" role="alert">{{ error }}</p>
  </Card>
</template>
