<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import type { DeclaredLevelFields } from '@/features/trainingStatus/types'

import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import {
  useDeclaredLevelMutation,
  useDeclaredLevelQuery,
} from '@/features/trainingStatus/composables/useTrainingStatus'
import { useSuggestionText } from '@/features/trainingStatus/composables/useSuggestionText'
import {
  LEVEL_KINDS,
  NO_LEVEL,
  hasLevel,
  levelBody,
  levelDraft,
  serverLevelErrors,
  type LevelDraft,
  type LevelErrors,
  type LevelField,
} from '@/features/trainingStatus/utils/declaredLevel'
import {
  formatDay,
  formatNumber,
  formatRaceTime,
  withUnit,
} from '@/features/trainingStatus/utils/format'
import { isStaleWrite, rowVersion } from '@/services/ifMatch'
import { todayIsoDate } from '@/utils/datetime'

const { t, locale } = useI18n()
const text = useSuggestionText()
const query = useDeclaredLevelQuery()
const save = useDeclaredLevelMutation()
const today = todayIsoDate()

const stored = computed(() => (hasLevel(query.data.value) ? query.data.value! : null))

const draft = ref<LevelDraft>(levelDraft(null))
const editing = ref(false)
const checked = ref<LevelErrors>({})
watch(
  () => query.data.value,
  (read) => {
    draft.value = levelDraft(read)
    editing.value = false
    checked.value = {}
  },
  { immediate: true },
)

const open = computed(() => editing.value || !stored.value)
// Not while the level is read again after a 412: a send would go out at the version just refused.
const busy = computed(() => !query.data.value || query.isFetching.value || save.isPending.value)

const lines = computed(() => {
  const read = stored.value
  if (!read) return []
  const out = []
  if (read.race_kind && read.race_seconds != null && read.race_day) {
    out.push(
      t('trainingStatus.declaredLevel.raceLine', {
        race: text.race(read.race_kind),
        time: formatRaceTime(read.race_seconds),
        day: formatDay(read.race_day, locale.value, true),
      }),
    )
  }
  if (read.vma_kmh != null && read.vma_day) {
    out.push(
      t('trainingStatus.declaredLevel.vmaLine', {
        speed: withUnit(formatNumber(read.vma_kmh, 1), 'km/h'),
        day: formatDay(read.vma_day, locale.value, true),
      }),
    )
  }
  return out
})

const named = computed(() => serverLevelErrors(save.error.value))
const errors = computed<LevelErrors>(() => ({ ...named.value, ...checked.value }))

const message = computed(() => {
  const error = save.error.value
  if (!error) return null
  if (isStaleWrite(error)) return t('trainingStatus.declaredLevel.stale')
  if (named.value) {
    return Object.keys(named.value).length ? null : t('trainingStatus.declaredLevel.errors.invalid')
  }
  return t('trainingStatus.declaredLevel.errors.failed')
})

function send(fields: DeclaredLevelFields): void {
  const read = query.data.value
  if (read) save.mutate({ level: fields, version: rowVersion(read.version) })
}

function submit(): void {
  const result = levelBody(draft.value, today)
  if ('errors' in result) {
    checked.value = result.errors
    return
  }
  checked.value = {}
  send(result.body)
}

function cancel(): void {
  draft.value = levelDraft(query.data.value)
  editing.value = false
  checked.value = {}
  save.reset()
}

function fieldError(field: LevelField): string | null {
  return errors.value[field] ? t(`trainingStatus.declaredLevel.errors.${field}`) : null
}
</script>

<template>
  <Card id="level" class="flex scroll-mt-safe-nav flex-col gap-3">
    <h3 class="text-item-title">{{ t('trainingStatus.declaredLevel.title') }}</h3>

    <template v-if="stored && !open">
      <p v-for="line in lines" :key="line" class="text-body text-foreground">{{ line }}</p>
      <div class="flex flex-wrap gap-2">
        <Button size="sm" variant="outline" :disabled="busy" @click="editing = true">
          {{ t('trainingStatus.declaredLevel.change') }}
        </Button>
        <Button size="sm" variant="ghost" :disabled="busy" @click="send(NO_LEVEL)">
          {{ t('trainingStatus.declaredLevel.clear') }}
        </Button>
      </div>
    </template>

    <form v-else class="flex flex-col gap-3" novalidate @submit.prevent="submit">
      <p class="text-caption font-medium text-foreground">
        {{ t('trainingStatus.declaredLevel.race') }}
      </p>
      <div class="grid gap-3 sm:grid-cols-3">
        <div class="flex flex-col gap-1.5">
          <label for="training-status-level-race-kind" class="text-caption text-foreground">
            {{ t('trainingStatus.declaredLevel.kind') }}
          </label>
          <Select
            id="training-status-level-race-kind"
            v-model="draft.kind"
            :aria-invalid="Boolean(fieldError('kind'))"
          >
            <option value="">{{ t('trainingStatus.declaredLevel.pick') }}</option>
            <option v-for="kind in LEVEL_KINDS" :key="kind" :value="kind">
              {{ text.race(kind) }}
            </option>
          </Select>
          <p v-if="fieldError('kind')" class="text-field-error" aria-live="polite">
            {{ fieldError('kind') }}
          </p>
        </div>
        <div class="flex flex-col gap-1.5">
          <label for="training-status-level-race-time" class="text-caption text-foreground">
            {{ t('trainingStatus.declaredLevel.time') }}
          </label>
          <Input
            id="training-status-level-race-time"
            v-model="draft.time"
            type="text"
            inputmode="numeric"
            :placeholder="t('trainingStatus.declaredLevel.timeHint')"
            :aria-invalid="Boolean(fieldError('time'))"
          />
          <p v-if="fieldError('time')" class="text-field-error" aria-live="polite">
            {{ fieldError('time') }}
          </p>
        </div>
        <div class="flex flex-col gap-1.5">
          <label for="training-status-level-race-day" class="text-caption text-foreground">
            {{ t('trainingStatus.declaredLevel.raceDay') }}
          </label>
          <Input
            id="training-status-level-race-day"
            v-model="draft.raceDay"
            type="date"
            :max="today"
            :aria-invalid="Boolean(fieldError('raceDay'))"
          />
          <p v-if="fieldError('raceDay')" class="text-field-error" aria-live="polite">
            {{ fieldError('raceDay') }}
          </p>
        </div>
      </div>
      <div class="grid gap-3 sm:grid-cols-3">
        <div class="flex flex-col gap-1.5">
          <label for="training-status-level-vma" class="text-caption font-medium text-foreground">
            {{ t('trainingStatus.declaredLevel.vma') }}
          </label>
          <div class="flex items-center gap-2">
            <Input
              id="training-status-level-vma"
              v-model="draft.vma"
              type="text"
              inputmode="decimal"
              class="w-28"
              :aria-invalid="Boolean(fieldError('vma'))"
            />
            <span class="text-hint">km/h</span>
          </div>
          <p v-if="fieldError('vma')" class="text-field-error" aria-live="polite">
            {{ fieldError('vma') }}
          </p>
        </div>
        <div class="flex flex-col gap-1.5">
          <label for="training-status-level-vma-day" class="text-caption text-foreground">
            {{ t('trainingStatus.declaredLevel.vmaDay') }}
          </label>
          <Input
            id="training-status-level-vma-day"
            v-model="draft.vmaDay"
            type="date"
            :max="today"
            :aria-invalid="Boolean(fieldError('vmaDay'))"
          />
          <p v-if="fieldError('vmaDay')" class="text-field-error" aria-live="polite">
            {{ fieldError('vmaDay') }}
          </p>
        </div>
      </div>
      <div class="flex flex-wrap gap-2">
        <Button type="submit" size="sm" :disabled="busy">
          {{ t(`trainingStatus.declaredLevel.${stored ? 'save' : 'set'}`) }}
        </Button>
        <Button v-if="stored" type="button" size="sm" variant="ghost" @click="cancel">
          {{ t('trainingStatus.declaredLevel.cancel') }}
        </Button>
      </div>
    </form>

    <p v-if="query.isError.value" class="text-body text-destructive" role="alert">
      {{ t('trainingStatus.declaredLevel.errors.read') }}
    </p>
    <p v-if="message" class="text-body text-destructive" role="alert">{{ message }}</p>
  </Card>
</template>
