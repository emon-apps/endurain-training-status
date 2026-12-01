<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'
import { ChevronRight, Flag } from '@lucide/vue'

import type { ActivitySummary, RaceKey, TrainingStatus } from '@/features/trainingStatus/types'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import MethodNote from '@/features/trainingStatus/components/MethodNote.vue'
import MoreInfo from '@/features/trainingStatus/components/MoreInfo.vue'
import StatusGate from '@/features/trainingStatus/components/StatusGate.vue'
import TimeChart from '@/features/trainingStatus/components/TimeChart.vue'
import VerdictCard from '@/features/trainingStatus/components/VerdictCard.vue'
import { useSuggestionText } from '@/features/trainingStatus/composables/useSuggestionText'
import {
  useEffortFlagMutation,
  useRaceFlagMutation,
  useRunSearchQuery,
} from '@/features/trainingStatus/composables/useTrainingStatus'
import {
  formatDay,
  formatKm,
  formatMinutes,
  formatNumber,
  formatPace,
  formatPaceKm,
  formatPredicted,
  formatRaceTime,
  toTime,
  withUnit,
} from '@/features/trainingStatus/utils/format'
import { rowVersion } from '@/services/ifMatch'

const { t, locale } = useI18n()
const text = useSuggestionText()
const raceFlag = useRaceFlagMutation()
const effortFlag = useEffortFlagMutation()
// the two flags of a run share its version: neither goes out while the other is being saved and read again
const flagging = computed(() => raceFlag.isPending.value || effortFlag.isPending.value)

const RACES: RaceKey[] = ['5k', '10k', 'half', 'marathon']
const selected = ref<RaceKey>('half')
const RANGES = { '365': 365, '730': 730, all: 0 } as const
const range = ref<keyof typeof RANGES>('730')
// Graduations of the time axis fall on whole minutes.
const MINUTE_STEPS = [60, 120, 300, 600, 900, 1800, 3600]

function verdict(data: TrainingStatus) {
  const { reference_age_days: days, reference_fresh: fresh } = data.predictions!
  if (days === null)
    return { tone: 'neutral' as const, title: t('trainingStatus.predictions.verdict.none') }
  return {
    tone: fresh ? ('good' as const) : ('neutral' as const),
    title: t(`trainingStatus.predictions.verdict.${fresh ? 'fresh' : 'stale'}`),
    lines: [t(`trainingStatus.predictions.verdictLine.${fresh ? 'fresh' : 'stale'}`, { days })],
  }
}

/** Confirmed races first; what was only detected stays folded. */
function raceGroups(data: TrainingStatus) {
  const races = data.races ?? []
  return [
    { key: 'confirmed', folded: false, races: races.filter((a) => a.is_race === true) },
    { key: 'detected', folded: true, races: races.filter((a) => a.is_race !== true) },
  ].filter((group) => group.races.length > 0)
}

function history(data: TrainingStatus) {
  const all = data.predictions!.history
  const cutoff = RANGES[range.value] ? Date.now() - RANGES[range.value] * 86_400_000 : 0
  const points = all.filter((p) => toTime(p.day) >= cutoff)
  const value = (p: (typeof points)[number]) => p[selected.value]
  return {
    times: points.map((p) => toTime(p.day)),
    series: [
      {
        key: 'band',
        label: '',
        color: 'var(--primary)',
        type: 'band' as const,
        values: [],
        low: points.map((p) => p.low[selected.value]),
        high: points.map((p) => p.high[selected.value]),
        silent: true,
      },
      {
        key: 'time',
        label: t(`trainingStatus.races.${selected.value}`),
        color: 'var(--primary)',
        type: 'line' as const,
        values: points.map(value),
      },
      {
        key: 'ran',
        label: t('trainingStatus.predictions.ran'),
        color: 'var(--foreground)',
        type: 'dots' as const,
        values: points.map((p) => p.ran[selected.value] ?? null),
        strong: true,
      },
    ],
  }
}

// Races older than the detected list are found by name or date.
const search = ref('')
const settled = ref('')
let timer: ReturnType<typeof setTimeout> | undefined
watch(search, (value) => {
  clearTimeout(timer)
  timer = setTimeout(() => (settled.value = value), 300)
})
const found = useRunSearchQuery(settled)

// A dismissed effort leaves the list at once, so keep it at hand to allow undoing.
const dismissed = ref<ActivitySummary | null>(null)

function setRace(activity: ActivitySummary, isRace: boolean | null): void {
  dismissed.value = null
  raceFlag.mutate(
    { activityId: activity.activity_id, isRace, version: rowVersion(activity.version) },
    {
      // the run leaves the list: undoing goes out at the version this write gave it
      onSuccess: (saved) => {
        if (isRace === false) dismissed.value = { ...activity, version: saved.version }
      },
    },
  )
}

function undoDismiss(): void {
  if (!dismissed.value) return
  const undone = dismissed.value
  raceFlag.mutate({
    activityId: undone.activity_id,
    isRace: undone.is_race,
    version: rowVersion(undone.version),
  })
  dismissed.value = null
}

function setEffort(activity: ActivitySummary, ignored: boolean): void {
  effortFlag.mutate({
    activityId: activity.activity_id,
    ignored,
    version: rowVersion(activity.version),
  })
}

function averagePace(activity: ActivitySummary): string {
  return activity.distance > 0
    ? formatPaceKm((activity.minutes * 60) / (activity.distance / 1000))
    : '–'
}
</script>

<template>
  <StatusGate
    :title="t('trainingStatus.predictions.title')"
    :subtitle="t('trainingStatus.predictions.subtitle')"
  >
    <template #default="{ data }">
      <VerdictCard v-bind="verdict(data)" />

      <Card v-if="text.goalLine(data.suggestion?.goal)" class="flex flex-col gap-1">
        <span class="flex items-center gap-2 text-item-title">
          <Flag class="size-4 shrink-0 text-goal" aria-hidden="true" />
          {{ text.goalLine(data.suggestion?.goal) }}
        </span>
        <template v-if="text.predicted(data.suggestion?.goal)">
          <span class="text-body tabular-nums">{{ text.predicted(data.suggestion?.goal) }}</span>
          <span class="text-hint">{{ t('trainingStatus.raceGoal.predictedNote') }}</span>
        </template>
      </Card>

      <div class="grid grid-cols-2 gap-3">
        <Card v-for="race in RACES" :key="race" class="flex min-w-0 flex-col gap-1">
          <span class="text-card-heading">
            <span class="sm:hidden">{{ t(`trainingStatus.racesShort.${race}`) }}</span>
            <span class="hidden sm:inline">{{ t(`trainingStatus.races.${race}`) }}</span>
          </span>
          <span class="text-metric tabular-nums sm:text-display">{{
            formatPredicted(data.predictions!.races[race].seconds, race)
          }}</span>
          <div class="flex flex-wrap justify-between gap-x-3 text-hint tabular-nums">
            <span>
              {{
                t('trainingStatus.predictions.range', {
                  low: formatPredicted(data.predictions!.races[race].low, race),
                  high: formatPredicted(data.predictions!.races[race].high, race),
                })
              }}
            </span>
            <span>{{ formatPaceKm(data.predictions!.races[race].pace) }}</span>
          </div>
        </Card>
      </div>

      <Card padding="none" class="overflow-hidden">
        <div class="flex flex-col gap-1 px-4 pt-4">
          <h3 class="text-card-heading">{{ t('trainingStatus.predictions.keyTitle') }}</h3>
          <p class="text-hint">{{ t('trainingStatus.predictions.keyHint') }}</p>
        </div>
        <ul v-if="data.predictions!.key_sessions.length" class="mt-2 divide-y divide-border">
          <li
            v-for="session in data.predictions!.key_sessions"
            :key="session.activity_id"
            class="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5 px-4 py-2.5"
          >
            <RouterLink
              :to="{ name: 'training-status-activity', params: { id: session.activity_id } }"
              class="text-item-title tabular-nums hover:underline"
            >
              {{ formatDay(session.day, locale) }} ·
              {{
                t('trainingStatus.predictions.keyEffort', {
                  duration: formatMinutes(session.effort_seconds / 60),
                  pace: formatPace(session.effort_pace),
                })
              }}
            </RouterLink>
            <span class="text-body tabular-nums">
              {{
                t('trainingStatus.predictions.keyWorth', {
                  time: formatPredicted(session.worth_5k, '5k'),
                })
              }}
            </span>
            <span v-if="session.sets_level" class="basis-full text-hint">
              {{ t('trainingStatus.predictions.referenceHint') }}
            </span>
          </li>
        </ul>
        <p v-else class="px-4 pt-2 pb-4 text-hint">{{ t('trainingStatus.predictions.keyNone') }}</p>
      </Card>

      <Card padding="sm" class="flex flex-col gap-2">
        <MoreInfo :label="t('trainingStatus.predictions.basis')">
          <p>
            {{
              t(
                data.predictions!.gamma_personal
                  ? 'trainingStatus.predictions.gammaPersonal'
                  : 'trainingStatus.predictions.gammaDefault',
              )
            }}
          </p>
          <p>
            {{
              t(
                data.predictions!.marathon.cost > 0.005
                  ? 'trainingStatus.predictions.marathonUnready'
                  : 'trainingStatus.predictions.marathonReady',
                {
                  own: formatRaceTime(data.predictions!.marathon.parts.own ?? 0),
                  cost: Math.round(data.predictions!.marathon.cost * 100),
                },
              )
            }}
          </p>
        </MoreInfo>
      </Card>

      <Card class="flex flex-col gap-3">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h3 class="text-card-heading">{{ t('trainingStatus.predictions.historyTitle') }}</h3>
          <div class="flex flex-wrap gap-2">
            <div class="w-40 max-w-full">
              <Select v-model="selected" :aria-label="t('trainingStatus.predictions.distance')">
                <option v-for="race in RACES" :key="race" :value="race">
                  {{ t(`trainingStatus.races.${race}`) }}
                </option>
              </Select>
            </div>
            <div class="w-40 max-w-full">
              <Select v-model="range" :aria-label="t('trainingStatus.range.label')">
                <option v-for="key in Object.keys(RANGES)" :key="key" :value="key">
                  {{ t(`trainingStatus.range.${key}`) }}
                </option>
              </Select>
            </div>
          </div>
        </div>
        <TimeChart
          :times="history(data).times"
          :series="history(data).series"
          :height="280"
          :format="formatRaceTime"
          :steps="MINUTE_STEPS"
          invert
          :label="t('trainingStatus.predictions.historyTitle')"
        />
        <p class="text-hint">{{ t('trainingStatus.predictions.historyHint') }}</p>
      </Card>

      <Card padding="none" class="overflow-hidden">
        <div class="flex flex-col gap-1 px-4 pt-4">
          <h3 class="text-card-heading">{{ t('trainingStatus.predictions.racesTitle') }}</h3>
          <p class="text-hint">{{ t('trainingStatus.predictions.racesHint') }}</p>
          <MoreInfo>
            <p>{{ t('trainingStatus.predictions.racesMore') }}</p>
          </MoreInfo>
        </div>
        <p
          v-if="dismissed"
          class="mx-4 mt-2 flex flex-wrap items-center justify-between gap-2 rounded-input bg-muted px-3 py-2 text-hint"
          role="status"
        >
          <span>{{ t('trainingStatus.predictions.dismissed', { name: dismissed.name }) }}</span>
          <Button size="sm" variant="outline" @click="undoDismiss">
            {{ t('trainingStatus.undo') }}
          </Button>
        </p>
        <ul class="mt-2">
          <li
            v-if="data.predictions!.reference"
            class="flex flex-wrap items-center gap-x-3 gap-y-1 bg-muted/40 px-4 py-2.5"
          >
            <div class="flex min-w-0 flex-1 basis-full flex-col sm:basis-0">
              <RouterLink
                :to="{ name: 'activity', params: { id: data.predictions!.reference.activity_id } }"
                class="line-clamp-2 text-item-title hover:underline"
              >
                {{ data.predictions!.reference.name }}
              </RouterLink>
              <span class="text-hint tabular-nums">
                {{ formatDay(data.predictions!.reference.day, locale, true) }} ·
                {{
                  t('trainingStatus.predictions.referenceEffort', {
                    duration: formatMinutes(data.predictions!.reference.effort_seconds / 60),
                    pace: formatPace(data.predictions!.reference.effort_pace),
                  })
                }}
              </span>
              <span class="text-hint">{{ t('trainingStatus.predictions.referenceHint') }}</span>
            </div>
            <Badge variant="outline">{{ t('trainingStatus.predictions.referenceBadge') }}</Badge>
            <Button
              size="sm"
              variant="ghost"
              :disabled="flagging"
              @click="setEffort(data.predictions!.reference, true)"
            >
              {{ t('trainingStatus.predictions.ignore') }}
            </Button>
          </li>
        </ul>
        <component
          :is="group.folded ? 'details' : 'div'"
          v-for="group in raceGroups(data)"
          :key="group.key"
          class="group border-t border-border"
        >
          <summary
            v-if="group.folded"
            class="flex cursor-pointer list-none items-center gap-1 px-4 py-2.5 text-caption text-primary hover:underline"
          >
            <ChevronRight
              class="size-3.5 shrink-0 transition-transform group-open:rotate-90"
              aria-hidden="true"
            />
            {{ t('trainingStatus.predictions.detectedTitle', group.races.length) }}
          </summary>
          <ul class="divide-y divide-border">
            <li
              v-for="activity in group.races"
              :key="activity.activity_id"
              class="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5"
            >
              <div class="flex min-w-0 flex-1 basis-full flex-col sm:basis-0">
                <RouterLink
                  :to="{ name: 'activity', params: { id: activity.activity_id } }"
                  class="line-clamp-2 text-item-title hover:underline"
                >
                  {{ activity.name }}
                </RouterLink>
                <span class="text-hint tabular-nums">
                  {{ formatDay(activity.day, locale, true) }} ·
                  {{ withUnit(formatKm(activity.distance, 2), 'km') }} ·
                  {{ formatRaceTime(activity.minutes * 60) }} · {{ averagePace(activity) }}
                </span>
              </div>
              <Badge :variant="activity.is_race === true ? 'default' : 'outline'">
                {{
                  activity.is_race === true
                    ? t('trainingStatus.predictions.confirmed')
                    : t('trainingStatus.predictions.detected')
                }}
              </Badge>
              <div class="flex flex-wrap gap-1">
                <Button
                  v-if="activity.is_race !== true"
                  size="sm"
                  variant="outline"
                  :disabled="flagging"
                  @click="setRace(activity, true)"
                >
                  <Flag class="size-3.5" aria-hidden="true" />
                  {{ t('trainingStatus.predictions.confirm') }}
                </Button>
                <Button
                  v-else
                  size="sm"
                  variant="ghost"
                  :disabled="flagging"
                  @click="setRace(activity, null)"
                >
                  {{ t('trainingStatus.predictions.unconfirm') }}
                </Button>
                <Button
                  v-if="activity.is_race !== true"
                  size="sm"
                  variant="ghost"
                  :disabled="flagging"
                  @click="setRace(activity, false)"
                >
                  {{ t('trainingStatus.predictions.notARace') }}
                </Button>
              </div>
            </li>
          </ul>
        </component>
        <div v-if="data.predictions!.ignored.length" class="border-t border-border px-4 py-2.5">
          <h4 class="text-caption font-medium text-foreground">
            {{ t('trainingStatus.predictions.ignoredTitle') }}
          </h4>
          <ul>
            <li
              v-for="activity in data.predictions!.ignored"
              :key="activity.activity_id"
              class="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 py-1"
            >
              <span class="min-w-0 truncate text-hint tabular-nums">
                {{ formatDay(activity.day, locale, true) }} · {{ activity.name }}
              </span>
              <Button
                size="sm"
                variant="ghost"
                :disabled="flagging"
                @click="setEffort(activity, false)"
              >
                {{ t('trainingStatus.predictions.restore') }}
              </Button>
            </li>
          </ul>
        </div>
      </Card>

      <Card class="flex flex-col gap-2">
        <div class="flex flex-col gap-1">
          <h3 class="text-card-heading">{{ t('trainingStatus.predictions.addTitle') }}</h3>
          <p class="text-hint">{{ t('trainingStatus.predictions.addHint') }}</p>
        </div>
        <Input
          v-model="search"
          type="search"
          :placeholder="t('trainingStatus.predictions.addPlaceholder')"
          :aria-label="t('trainingStatus.predictions.addTitle')"
        />
        <p
          v-if="search.trim().length >= 2 && found.data.value && found.data.value.length === 0"
          class="text-hint"
        >
          {{ t('trainingStatus.predictions.addNone') }}
        </p>
        <ul v-else-if="search.trim().length >= 2" class="divide-y divide-border">
          <li
            v-for="activity in found.data.value ?? []"
            :key="activity.activity_id"
            class="flex flex-wrap items-center gap-x-3 gap-y-1 py-2"
          >
            <div class="flex min-w-0 flex-1 basis-full flex-col sm:basis-0">
              <span class="line-clamp-2 text-item-title">{{ activity.name }}</span>
              <span class="text-hint tabular-nums">
                {{ formatDay(activity.day, locale, true) }} ·
                {{ withUnit(formatKm(activity.distance, 2), 'km') }} ·
                {{ formatRaceTime(activity.minutes * 60) }}
              </span>
            </div>
            <Badge v-if="activity.is_race === true" variant="default">
              {{ t('trainingStatus.predictions.confirmed') }}
            </Badge>
            <Button
              v-if="activity.is_race !== true"
              size="sm"
              variant="outline"
              :disabled="flagging"
              @click="setRace(activity, true)"
            >
              <Flag class="size-3.5" aria-hidden="true" />
              {{ t('trainingStatus.predictions.confirm') }}
            </Button>
            <Button
              v-else
              size="sm"
              variant="ghost"
              :disabled="flagging"
              @click="setRace(activity, null)"
            >
              {{ t('trainingStatus.predictions.unconfirm') }}
            </Button>
          </li>
        </ul>
      </Card>

      <MethodNote :title="t('trainingStatus.method.title')">
        <p>{{ t('trainingStatus.method.predict1') }}</p>
        <p>{{ t('trainingStatus.method.predict2') }}</p>
        <p>{{ t('trainingStatus.method.predict3') }}</p>
        <p>{{ t('trainingStatus.method.predict4') }}</p>
        <p v-if="data.predictions!.accuracy.races >= 3">
          {{
            t(
              2 * data.predictions!.accuracy.too_slow >= data.predictions!.accuracy.races
                ? 'trainingStatus.method.predictAccuracySlow'
                : 'trainingStatus.method.predictAccuracyFast',
              {
                n: data.predictions!.accuracy.races,
                error: formatNumber(100 * (data.predictions!.accuracy.mean_error ?? 0), 0),
              },
            )
          }}
        </p>
      </MethodNote>
    </template>
  </StatusGate>
</template>
