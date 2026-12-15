<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'

import type {
  GoalKind,
  RaceGoalFields,
  RaceKey,
  RacePrediction,
  SuggestionGoal,
} from '@/features/trainingStatus/types'

import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import {
  useGoalMutation,
  useGoalQuery,
} from '@/features/trainingStatus/composables/useTrainingStatus'
import { useSuggestionText } from '@/features/trainingStatus/composables/useSuggestionText'
import {
  GOAL_KINDS,
  NO_GOAL,
  ROAD_METRES,
  ROAD_RANGE,
  currentGoal,
  goalBody,
  goalDraft,
  opensPastRace,
  racePlanLine,
  serverGoalErrors,
  trailKm,
  type GoalDraft,
  type GoalErrors,
  type GoalField,
} from '@/features/trainingStatus/utils/goal'
import {
  formatDay,
  formatKm,
  formatNumber,
  formatRaceTime,
  roundPredicted,
  withUnit,
} from '@/features/trainingStatus/utils/format'
import { mondayOf } from '@/features/trainingStatus/utils/weeks'
import { isStaleWrite, rowVersion } from '@/services/ifMatch'

/**
 * `today` is the day of the plan, `shown` the race as it reads it, `readAt` when the plan was last read, and
 * `predictions` today's predicted times, greyed in the empty planned time.
 */
const props = defineProps<{
  today: string
  shown?: SuggestionGoal | null
  readAt: number
  predictions?: Record<RaceKey, RacePrediction> | null
}>()

const { t, locale } = useI18n()
const text = useSuggestionText()
const query = useGoalQuery()
const save = useGoalMutation()

const goal = computed(() => currentGoal(query.data.value, props.today, props.shown))
const past = computed(() => {
  const read = query.data.value
  return read?.day && read.kind && !goal.value ? read.day : null
})
const pastWeeks = computed(() => opensPastRace(query.data.value, props.today, props.shown))
const pastLink = computed(() => {
  if (!past.value) return null
  return { name: 'training-status-planning', query: { week: mondayOf(past.value) } }
})

const draft = ref<GoalDraft>(goalDraft(null))
const editing = ref(false)
const checked = ref<GoalErrors>({})
watch(
  goal,
  (read) => {
    draft.value = goalDraft(read)
    editing.value = false
    checked.value = {}
  },
  { immediate: true },
)

const open = computed(() => editing.value || !goal.value)
// Not while the race is read again after a 412: a send would go out at the version just refused.
const busy = computed(() => !query.data.value || query.isFetching.value || save.isPending.value)

const summary = computed(() => {
  const read = goal.value
  if (!read?.kind || !read.day) return null
  const line = t('trainingStatus.raceGoal.line', {
    race: text.race(read.kind, read.distance_m),
    day: formatDay(read.day, locale.value, true),
  })
  if (read.kind !== 'trail' || read.distance_m == null) return line
  return `${line} · ${withUnit(trailKm(read.distance_m / 1000), 'km')} · ${withUnit(formatNumber(read.ascent_m ?? 0), 'm')}`
})

const targetLine = computed(() => {
  const seconds = goal.value?.target_seconds
  if (seconds == null || goal.value?.kind === 'trail') return null
  return t('trainingStatus.raceGoal.targetLine', { time: formatRaceTime(seconds) })
})

// The race just saved on this page, as the server answered it (a road race within 3 % of a named distance comes back
// as that race), and `readAt` when the save answered: until the plan is read again, `shown` is the plan from before
// the save, maybe of the same race. Two reads in the same millisecond would hide the line, never show the wrong one.
interface SavedRace {
  day: string
  kind: GoalKind
  distance_m: number | null
  readAt: number
}
const saved = ref<SavedRace | null>(null)

const planLine = computed(() => {
  const race = saved.value
  if (!race || props.readAt <= race.readAt) return null
  const line = racePlanLine(race, props.shown)
  if (!line) return null
  if ('days' in line) {
    return t('trainingStatus.raceGoal.taperOnly', { n: formatNumber(line.days) }, line.days)
  }
  return t(
    'trainingStatus.raceGoal.specificLeft',
    { left: formatNumber(line.left), total: formatNumber(line.total) },
    line.left,
  )
})

const named = computed(() => serverGoalErrors(save.error.value))
const errors = computed<GoalErrors>(() => ({ ...named.value, ...checked.value }))

const message = computed(() => {
  const error = save.error.value
  if (!error) return null
  if (isStaleWrite(error)) return t('trainingStatus.raceGoal.stale')
  if (named.value) {
    return Object.keys(named.value).length ? null : t('trainingStatus.raceGoal.errors.invalid')
  }
  return t('trainingStatus.raceGoal.errors.failed')
})

function send(fields: RaceGoalFields): void {
  const read = query.data.value
  if (!read) return
  saved.value = null
  save.mutate(
    { goal: fields, version: rowVersion(read.version) },
    {
      onSuccess: ({ day, kind, distance_m }) => {
        if (day && kind) saved.value = { day, kind, distance_m, readAt: props.readAt }
      },
    },
  )
}

function edit(): void {
  saved.value = null
  editing.value = true
}

function submit(): void {
  const result = goalBody(draft.value, props.today)
  if ('errors' in result) {
    checked.value = result.errors
    return
  }
  checked.value = {}
  send(result.body)
}

// What was refused was refused for the kind it was sent as: kept, it would sit under a field it no longer fits.
function changeKind(): void {
  checked.value = {}
  save.reset()
}

function cancel(): void {
  draft.value = goalDraft(goal.value)
  editing.value = false
  checked.value = {}
  save.reset()
}

function fieldError(field: Exclude<GoalField, 'bounds'>): string | null {
  return errors.value[field] ? t(`trainingStatus.raceGoal.errors.${field}`) : null
}

// The server refuses the distance of a road race at another distance only outside its bounds.
const distanceError = computed(() => {
  const outside =
    checked.value.bounds ||
    (draft.value.kind === 'road' && !checked.value.distance && named.value?.distance)
  if (!outside) return fieldError('distance')
  return t('trainingStatus.raceGoal.errors.bounds', {
    min: formatNumber(ROAD_RANGE.min / 1000),
    max: formatNumber(ROAD_METRES.marathon / 1000, 1),
  })
})

const road = computed(() => {
  const kind = draft.value.kind
  return kind && kind !== 'trail' ? kind : null
})

/** A named road race: a race at another distance has no official distance, and `predictions` has none for it. */
const standard = computed(() => {
  const kind = road.value
  return kind && kind !== 'road' ? kind : null
})

const predictedTarget = computed(() => {
  const kind = standard.value
  if (!kind) return undefined
  const seconds = props.predictions?.[kind]?.seconds
  if (seconds == null) return undefined
  return formatRaceTime(roundPredicted(seconds, kind))
})

const official = computed(() => {
  const kind = standard.value
  if (!kind) return null
  const metres = ROAD_METRES[kind]
  return withUnit(formatKm(metres, metres % 1000 ? 1 : 0), 'km')
})
</script>

<template>
  <Card id="race" class="flex scroll-mt-safe-nav flex-col gap-3">
    <h3 class="text-item-title">{{ t('trainingStatus.raceGoal.title') }}</h3>

    <template v-if="goal && !open">
      <p class="text-body text-foreground">{{ summary }}</p>
      <p v-if="targetLine" class="text-body tabular-nums">{{ targetLine }}</p>
      <p v-if="planLine" class="text-body">{{ planLine }}</p>
      <div class="flex flex-wrap gap-2">
        <Button size="sm" variant="outline" :disabled="busy" @click="edit">
          {{ t('trainingStatus.raceGoal.change') }}
        </Button>
        <Button size="sm" variant="ghost" :disabled="busy" @click="send(NO_GOAL)">
          {{ t('trainingStatus.raceGoal.remove') }}
        </Button>
      </div>
    </template>

    <form v-else class="flex flex-col gap-3" novalidate @submit.prevent="submit">
      <p v-if="past" class="text-body">
        {{ t('trainingStatus.raceGoal.past', { day: formatDay(past, locale, true) }) }}
      </p>
      <RouterLink
        v-if="pastWeeks && pastLink"
        :to="pastLink"
        data-test="past-race-weeks"
        class="flex min-h-11 items-center self-start text-body text-foreground underline underline-offset-4"
      >
        {{ t('trainingStatus.raceGoal.openPast') }}
      </RouterLink>
      <div class="grid gap-3 sm:grid-cols-2">
        <div class="flex flex-col gap-1.5">
          <label for="training-status-race-day" class="text-caption font-medium text-foreground">
            {{ t('trainingStatus.raceGoal.day') }}
          </label>
          <Input
            id="training-status-race-day"
            v-model="draft.day"
            type="date"
            :min="today"
            :aria-invalid="Boolean(fieldError('day'))"
          />
          <p v-if="fieldError('day')" class="text-field-error" aria-live="polite">
            {{ fieldError('day') }}
          </p>
        </div>
        <div class="flex flex-col gap-1.5">
          <label for="training-status-race-kind" class="text-caption font-medium text-foreground">
            {{ t('trainingStatus.raceGoal.kind') }}
          </label>
          <Select
            id="training-status-race-kind"
            v-model="draft.kind"
            :aria-invalid="Boolean(fieldError('kind'))"
            @update:model-value="changeKind"
          >
            <option value="" disabled>{{ t('trainingStatus.raceGoal.pick') }}</option>
            <option v-for="kind in GOAL_KINDS" :key="kind" :value="kind">
              {{ text.race(kind) }}
            </option>
          </Select>
          <p v-if="fieldError('kind')" class="text-field-error" aria-live="polite">
            {{ fieldError('kind') }}
          </p>
          <p v-else-if="official" class="text-hint">
            {{ t('trainingStatus.raceGoal.official', { km: official }) }}
          </p>
        </div>
        <div v-if="draft.kind === 'trail' || draft.kind === 'road'" class="flex flex-col gap-1.5">
          <label for="training-status-race-km" class="text-caption font-medium text-foreground">
            {{ t('trainingStatus.raceGoal.distance') }}
          </label>
          <div class="flex items-center gap-2">
            <Input
              id="training-status-race-km"
              v-model="draft.km"
              type="text"
              inputmode="decimal"
              class="w-28"
              :aria-invalid="Boolean(distanceError)"
            />
            <span class="text-hint">km</span>
          </div>
          <p v-if="distanceError" class="text-field-error" aria-live="polite">
            {{ distanceError }}
          </p>
        </div>
        <div v-if="road" class="flex flex-col gap-1.5">
          <label for="training-status-race-target" class="text-caption font-medium text-foreground">
            {{ t('trainingStatus.raceGoal.target') }}
          </label>
          <div class="flex items-center gap-2">
            <Input
              id="training-status-race-target"
              v-model="draft.target"
              type="text"
              class="w-28 tabular-nums"
              :placeholder="predictedTarget"
              :aria-invalid="Boolean(fieldError('target'))"
            />
            <Button
              v-if="draft.target"
              type="button"
              size="sm"
              variant="ghost"
              @click="draft.target = ''"
            >
              {{ t('trainingStatus.raceGoal.targetReset') }}
            </Button>
          </div>
          <p v-if="fieldError('target')" class="text-field-error" aria-live="polite">
            {{ fieldError('target') }}
          </p>
          <p v-else-if="!draft.target" class="text-hint">
            {{ t('trainingStatus.raceGoal.targetAuto') }}
          </p>
        </div>
        <div v-if="draft.kind === 'trail'" class="flex flex-col gap-1.5">
          <label for="training-status-race-ascent" class="text-caption font-medium text-foreground">
            {{ t('trainingStatus.raceGoal.ascent') }}
          </label>
          <div class="flex items-center gap-2">
            <Input
              id="training-status-race-ascent"
              v-model="draft.ascent"
              type="text"
              inputmode="numeric"
              class="w-28"
              :aria-invalid="Boolean(fieldError('ascent'))"
            />
            <span class="text-hint">m</span>
          </div>
          <p v-if="fieldError('ascent')" class="text-field-error" aria-live="polite">
            {{ fieldError('ascent') }}
          </p>
        </div>
      </div>
      <div class="flex flex-wrap gap-2">
        <Button type="submit" size="sm" :disabled="busy">
          {{ goal ? t('trainingStatus.raceGoal.save') : t('trainingStatus.raceGoal.set') }}
        </Button>
        <Button v-if="goal" type="button" size="sm" variant="ghost" @click="cancel">
          {{ t('trainingStatus.raceGoal.cancel') }}
        </Button>
      </div>
    </form>

    <p v-if="query.isError.value" class="text-body text-destructive" role="alert">
      {{ t('trainingStatus.raceGoal.errors.read') }}
    </p>
    <p v-if="message" class="text-body text-destructive" role="alert">{{ message }}</p>
  </Card>
</template>
