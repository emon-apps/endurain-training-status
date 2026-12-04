<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'
import { ArrowLeft, Check } from '@lucide/vue'

import type { SuggestedDay, SuggestedSession } from '@/features/trainingStatus/types'

import { Card } from '@/components/ui/card'
import { useCurrentUser } from '@/features/auth/composables/useCurrentUser'
import { useSuggestionText } from '@/features/trainingStatus/composables/useSuggestionText'
import SendToWatch from '@/features/trainingStatus/components/SendToWatch.vue'
import SessionProfile from '@/features/trainingStatus/components/SessionProfile.vue'
import StatTile from '@/features/trainingStatus/components/StatTile.vue'
import StatusGate from '@/features/trainingStatus/components/StatusGate.vue'
import { canSendToWatch } from '@/features/trainingStatus/utils/goal'
import {
  formatDay,
  formatMinutes,
  formatNumber,
  formatSeconds,
} from '@/features/trainingStatus/utils/format'

const { t, locale } = useI18n()
const text = useSuggestionText()
const { data: currentUser } = useCurrentUser()

/** Marks of the time axis, one every ten minutes. */
function ticks(s: SuggestedSession): string[] {
  const out: string[] = []
  for (let m = 0; m * 60 < s.seconds; m += 10) out.push(String(m))
  return out
}

function steps(day: SuggestedDay, s: SuggestedSession) {
  const work = text.pace(s) ?? t('trainingStatus.session.uphill')
  const between =
    s.type === 'hills' || s.type === 'uphill_long'
      ? t('trainingStatus.today.recoveryDown')
      : t('trainingStatus.today.recovery', { duration: formatSeconds(s.recovery_seconds ?? 0) })
  const repsSeconds = s.reps * s.rep_seconds + (s.reps - 1) * (s.recovery_seconds ?? 0)
  const long = day.kind === 'long'
  const tail = day.distance_km
    ? t('trainingStatus.session.longTail', { km: text.km(day.distance_km) })
    : t('trainingStatus.session.longEasy')
  return [
    {
      key: 'warmup',
      look: 'bg-info',
      title: long ? t('trainingStatus.session.longEasy') : t('trainingStatus.session.warmup'),
      time: text.duration(s.warmup_seconds),
      what: long ? null : t('trainingStatus.session.warmupWhat'),
    },
    {
      key: 'work',
      look: 'bg-hr',
      title: text.sessionTitle(s),
      time: text.duration(repsSeconds),
      what: work,
      more: between,
    },
    {
      key: 'cooldown',
      look: 'bg-info',
      title: long ? tail : t('trainingStatus.session.cooldown'),
      time: text.duration(s.cooldown_seconds),
      what: long ? null : t('trainingStatus.session.cooldownWhat'),
    },
  ]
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
  >
    <template #default="{ data }">
      <template v-if="data.suggestion?.days[0]">
        <RouterLink
          :to="{ name: 'training-status-overview' }"
          class="flex items-center gap-1.5 self-start text-hint hover:underline"
        >
          <ArrowLeft class="size-4" aria-hidden="true" />
          {{ t('trainingStatus.week.back') }}
        </RouterLink>

        <header class="flex flex-col gap-1">
          <span class="text-caption">
            {{ t('trainingStatus.today.title') }} ·
            {{ formatDay(data.suggestion.days[0].day, locale) }}
          </span>
          <h3 class="text-card-heading">{{ text.title(data.suggestion.days[0]) }}</h3>
        </header>

        <Card
          v-if="text.done(data.suggestion)"
          as="p"
          padding="sm"
          class="flex items-center gap-2 text-item-title"
          role="status"
        >
          <Check class="size-5 shrink-0 text-brand" aria-hidden="true" />
          {{ text.done(data.suggestion) }}
        </Card>

        <div
          v-if="!['pause', 'rest', 'race'].includes(data.suggestion.days[0].kind)"
          class="grid grid-cols-3 gap-3"
        >
          <StatTile
            :label="t('trainingStatus.session.duration')"
            :value="formatMinutes(data.suggestion.days[0].minutes)"
          />
          <StatTile
            :label="t('trainingStatus.session.distance')"
            :value="distance(data.suggestion.days[0])"
          />
          <StatTile
            :label="t('trainingStatus.session.load')"
            :value="data.suggestion.days[0].load ? formatNumber(data.suggestion.days[0].load) : '–'"
          />
        </div>

        <SendToWatch
          v-if="currentUser?.isGarminConnectLinked && canSendToWatch(data.suggestion.days[0])"
        />

        <template v-if="data.suggestion.days[0].session">
          <Card class="flex flex-col gap-2">
            <h3 class="text-item-title">{{ t('trainingStatus.session.profileTitle') }}</h3>
            <SessionProfile
              :session="data.suggestion.days[0].session"
              :easy-pace="data.suggestion.paces.easy"
            />
            <div class="flex gap-2">
              <span class="w-24 shrink-0" aria-hidden="true" />
              <div class="relative h-4 flex-1 text-hint tabular-nums" aria-hidden="true">
                <span
                  v-for="tick in ticks(data.suggestion.days[0].session)"
                  :key="tick"
                  class="absolute -translate-x-1/2 first:translate-x-0"
                  :style="{
                    left: `${((Number(tick) * 60) / data.suggestion.days[0].session.seconds) * 100}%`,
                  }"
                  >{{ tick }}</span
                >
              </div>
            </div>
            <div class="flex items-baseline justify-between gap-3 text-hint">
              <span>{{ t('trainingStatus.session.unpaced') }}</span>
              <span class="shrink-0">{{ t('trainingStatus.session.axis') }}</span>
            </div>
          </Card>

          <ol class="flex flex-col gap-2">
            <Card
              v-for="step in steps(data.suggestion.days[0], data.suggestion.days[0].session)"
              :key="step.key"
              as="li"
              padding="sm"
              class="flex gap-3"
            >
              <span class="w-2 shrink-0 rounded-full" :class="step.look" aria-hidden="true" />
              <div class="flex min-w-0 flex-1 flex-col gap-1">
                <div class="flex items-baseline justify-between gap-2">
                  <span class="text-item-title">{{ step.title }}</span>
                  <span class="shrink-0 text-item-title tabular-nums">{{ step.time }}</span>
                </div>
                <span v-if="step.what" class="text-body text-foreground">{{ step.what }}</span>
                <span v-if="step.more" class="text-body">{{ step.more }}</span>
              </div>
            </Card>
          </ol>
          <p v-if="data.suggestion.days[0].kind === 'long'" class="text-body">
            {{ t('trainingStatus.session.longByFeel') }}
          </p>
        </template>

        <Card v-if="data.suggestion.days[0].reasons.length" class="flex flex-col gap-2">
          <h3 class="text-item-title">{{ t('trainingStatus.session.why') }}</h3>
          <ul class="flex flex-col gap-1 text-body text-foreground">
            <li v-for="r in data.suggestion.days[0].reasons" :key="r.code">
              {{ text.reason(r) }}
            </li>
          </ul>
          <p v-if="data.suggestion.days[0].session?.type === 'vo2max'" class="text-body">
            {{ t('trainingStatus.today.provisional') }}
          </p>
        </Card>
      </template>
    </template>
  </StatusGate>
</template>
