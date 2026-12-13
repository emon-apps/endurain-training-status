<script setup lang="ts">
import { computed, watchEffect } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { Check } from '@lucide/vue'

import type { SuggestedDay, SuggestedSession } from '@/features/trainingStatus/types'

import { Card } from '@/components/ui/card'
import { useCurrentUser } from '@/features/auth/composables/useCurrentUser'
import { useSuggestionText } from '@/features/trainingStatus/composables/useSuggestionText'
import { useTrainingStatusQuery } from '@/features/trainingStatus/composables/useTrainingStatus'
import SendToWatch from '@/features/trainingStatus/components/SendToWatch.vue'
import SessionProfile from '@/features/trainingStatus/components/SessionProfile.vue'
import StatTile from '@/features/trainingStatus/components/StatTile.vue'
import StatusGate from '@/features/trainingStatus/components/StatusGate.vue'
import { ROAD_METRES, canSendToWatch } from '@/features/trainingStatus/utils/goal'
import {
  easyMark,
  type PhaseKind,
  ranTodayLink,
  sessionPhases,
} from '@/features/trainingStatus/utils/suggestion'
import {
  formatDay,
  formatKm,
  formatMinutes,
  formatNumber,
  formatPaceKm,
  formatRaceTime,
  formatWeekday,
  withUnit,
} from '@/features/trainingStatus/utils/format'

const { t, locale } = useI18n()
const text = useSuggestionText()
const { data: currentUser } = useCurrentUser()
const route = useRoute()
const router = useRouter()
const query = useTrainingStatusQuery()

const suggestion = computed(() => query.data.value?.suggestion)
const shown = computed(() => {
  const s = suggestion.value
  const wanted = typeof route.query.day === 'string' && route.query.day ? route.query.day : s?.day
  return s?.days.find((d) => d.day === wanted)
})
const today = computed(() => !!shown.value && shown.value.day === suggestion.value?.day)
const sendable = computed(
  () => !!shown.value && !!suggestion.value && canSendToWatch(shown.value, suggestion.value),
)
// Once run, the evening's prediction has read the race itself: its pace and marks no longer hold.
const race = computed(() => {
  const goal = suggestion.value?.goal
  if (shown.value?.kind !== 'race' || shown.value.is_done || goal?.pace == null) return null
  return { time: text.predicted(goal), pace: goal.pace, passages: goal.passages ?? [] }
})
const ranTo = computed(() => (suggestion.value ? ranTodayLink(suggestion.value) : null))

// A day past, of another week, or kept from yesterday's address is no longer planned.
watchEffect(() => {
  if (suggestion.value && !shown.value) void router.replace({ name: 'training-status-week' })
})

/** Marks of the time axis, one every ten minutes. */
function ticks(s: SuggestedSession): string[] {
  const out: string[] = []
  for (let m = 0; m * 60 < s.seconds; m += 10) out.push(String(m))
  return out
}

function uphill(s: SuggestedSession): boolean {
  return s.type === 'hills' || s.type === 'uphill_long'
}

function headline(s: SuggestedSession): string | null {
  return text.pace(s) ?? (uphill(s) ? t('trainingStatus.session.uphill') : null)
}

const paceLine = computed(() => {
  const day = shown.value
  if (!day || !suggestion.value) return null
  return day.session ? headline(day.session) : text.dayPace(day, suggestion.value.paces)
})

function steps(day: SuggestedDay, s: SuggestedSession) {
  const seconds = (kind: PhaseKind) => sessionPhases(s).find((p) => p.kind === kind)?.seconds
  const recovery = seconds('recovery')
  const long = day.kind === 'long'
  const tail = day.distance_km
    ? t('trainingStatus.session.longTail', { km: text.km(day.distance_km) })
    : t('trainingStatus.session.longEasy')
  const out = [
    {
      key: 'warmup',
      look: 'bg-brand',
      title: long ? t('trainingStatus.session.longEasy') : t('trainingStatus.session.warmup'),
      time: text.duration(seconds('warmup')!),
      what: long ? null : t('trainingStatus.session.warmupWhat'),
    },
    {
      key: 'work',
      look: 'bg-effort',
      title: text.reps(s),
      time: null,
      what: headline(s),
    },
  ]
  if (recovery !== undefined && (recovery > 0 || uphill(s)))
    out.push({
      key: 'recovery',
      look: 'border-2 border-dashed border-brand',
      // Off a hill the sentence carries its own duration; the jog back down has none in its words.
      title: uphill(s)
        ? t('trainingStatus.today.recoveryDown')
        : t('trainingStatus.today.recovery', { duration: text.duration(recovery) }),
      time: uphill(s) && recovery ? text.duration(recovery) : null,
      what: null,
    })
  out.push({
    key: 'cooldown',
    look: 'bg-brand',
    title: long ? tail : t('trainingStatus.session.cooldown'),
    time: text.duration(seconds('cooldown')!),
    what: long ? null : t('trainingStatus.session.cooldownWhat'),
  })
  return out
}

function mark(km: number): string {
  if (km * 1000 === ROAD_METRES.half) return t('trainingStatus.racesShort.half')
  return withUnit(formatKm(km * 1000, 0), 'km')
}

function distance(day: SuggestedDay): string {
  const km = day.distance_km ?? day.km
  return km ? `≈\u00a0${text.km(km)}` : '–'
}
</script>

<template>
  <StatusGate
    :title="t('trainingStatus.session.title')"
    :subtitle="t('trainingStatus.session.subtitle')"
    sub-page
  >
    <template #default>
      <template v-if="suggestion && shown">
        <header class="flex flex-col gap-1">
          <span v-if="today" class="text-caption">
            {{ t('trainingStatus.today.title') }} · {{ formatDay(shown.day, locale) }}
          </span>
          <span v-else class="text-caption">{{ formatWeekday(shown.day, locale) }}</span>
          <h3 class="text-card-heading">{{ text.title(shown) }}</h3>
          <p v-if="paceLine" class="text-body tabular-nums">{{ paceLine }}</p>
          <p v-if="shown.session?.type === 'vo2max'" class="text-body">
            {{ t('trainingStatus.today.provisional') }}
          </p>
          <p v-if="race?.time" class="text-body tabular-nums">{{ race.time }}</p>
        </header>

        <template v-if="today && text.done(suggestion)">
          <Card
            v-if="ranTo"
            as-child
            padding="sm"
            class="flex items-center gap-2 text-item-title transition-colors hover:bg-accent focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/30"
          >
            <RouterLink :to="ranTo">
              <Check class="size-5 shrink-0 text-brand" aria-hidden="true" />
              {{ text.done(suggestion) }}
            </RouterLink>
          </Card>
          <Card
            v-else
            as="p"
            padding="sm"
            class="flex items-center gap-2 text-item-title"
            role="status"
          >
            <Check class="size-5 shrink-0 text-brand" aria-hidden="true" />
            {{ text.done(suggestion) }}
          </Card>
        </template>

        <div v-if="!['pause', 'rest', 'race'].includes(shown.kind)" class="grid grid-cols-3 gap-3">
          <StatTile
            :label="t('trainingStatus.session.duration')"
            :value="formatMinutes(shown.minutes)"
          />
          <StatTile :label="t('trainingStatus.session.distance')" :value="distance(shown)" />
          <StatTile
            :label="t('trainingStatus.session.load')"
            :value="shown.load ? formatNumber(shown.load) : '–'"
          />
        </div>

        <template v-if="race">
          <div class="grid grid-cols-3 gap-3">
            <StatTile
              :label="t('trainingStatus.session.racePace')"
              :value="formatPaceKm(race.pace)"
            />
          </div>
          <Card v-if="race.passages.length" class="flex flex-col gap-2">
            <h3 class="text-item-title">{{ t('trainingStatus.session.passages') }}</h3>
            <ul class="flex flex-col gap-1 text-body text-foreground tabular-nums">
              <li
                v-for="p in race.passages"
                :key="p.km"
                data-test="passage"
                class="flex items-baseline justify-between gap-2"
              >
                <span>{{ mark(p.km) }}</span>
                <span>{{ formatRaceTime(p.seconds) }}</span>
              </li>
            </ul>
          </Card>
        </template>

        <SendToWatch
          v-if="currentUser?.isGarminConnectLinked && sendable"
          :key="shown.day"
          :date="shown.day"
          kind="run"
        />

        <template v-if="shown.session">
          <Card class="flex flex-col gap-2">
            <h3 class="text-item-title">{{ t('trainingStatus.session.profileTitle') }}</h3>
            <SessionProfile :session="shown.session" :easy-paces="easyMark(suggestion.paces)" />
            <div class="flex gap-2">
              <span class="w-24 shrink-0" aria-hidden="true" />
              <div class="relative h-4 flex-1 text-hint tabular-nums" aria-hidden="true">
                <span
                  v-for="tick in ticks(shown.session)"
                  :key="tick"
                  class="absolute -translate-x-1/2 first:translate-x-0"
                  :style="{ left: `${((Number(tick) * 60) / shown.session.seconds) * 100}%` }"
                  >{{ tick }}</span
                >
              </div>
            </div>
            <span class="self-end text-hint">{{ t('trainingStatus.session.axis') }}</span>
          </Card>

          <Card as="ol" padding="sm" class="flex flex-col gap-3">
            <li v-for="step in steps(shown, shown.session)" :key="step.key" class="flex gap-3">
              <span class="w-2 shrink-0 rounded-full" :class="step.look" aria-hidden="true" />
              <div class="flex min-w-0 flex-1 flex-col gap-1">
                <div class="flex items-baseline justify-between gap-2">
                  <span class="text-item-title">{{ step.title }}</span>
                  <span v-if="step.time" class="shrink-0 text-item-title tabular-nums">{{
                    step.time
                  }}</span>
                </div>
                <span v-if="step.what" class="text-body text-foreground">{{ step.what }}</span>
              </div>
            </li>
          </Card>
          <p v-if="shown.kind === 'long'" class="text-body">
            {{ t('trainingStatus.session.longByFeel') }}
          </p>
        </template>

        <Card v-if="shown.reasons.length" class="flex flex-col gap-2">
          <h3 class="text-item-title">{{ t('trainingStatus.session.why') }}</h3>
          <ul class="flex flex-col gap-1 text-body text-foreground">
            <li v-for="r in shown.reasons" :key="r.code">
              {{ text.reason(r, suggestion.goal) }}
            </li>
          </ul>
        </Card>
      </template>
    </template>
  </StatusGate>
</template>
