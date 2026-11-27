<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { CalendarCheck } from '@lucide/vue'

import type {
  Pause,
  SuggestedDay,
  SuggestedSession,
  Suggestion,
  SuggestionReason,
  SuggestionSignal,
} from '@/features/trainingStatus/types'

import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import {
  useEndPauseMutation,
  useStartPauseMutation,
} from '@/features/trainingStatus/composables/useTrainingStatus'
import MoreInfo from '@/features/trainingStatus/components/MoreInfo.vue'
import {
  formatDay,
  formatMinutes,
  formatNumber,
  formatPaceKm,
  formatSeconds,
  withUnit,
} from '@/features/trainingStatus/utils/format'

const props = defineProps<{ suggestion: Suggestion; pause?: Pause | null }>()

const { t, locale } = useI18n()

const startPause = useStartPauseMutation()
const endPause = useEndPauseMutation()
// A pause is asked for twice, so that a stray tap does not silence the plan.
const asking = ref(false)
const pauseError = computed(() =>
  startPause.isError.value || endPause.isError.value ? t('trainingStatus.today.pause.error') : null,
)
const pausedSince = computed(() =>
  props.pause ? formatDay(props.pause.first_day, locale.value) : null,
)

function confirmPause() {
  startPause.mutate(undefined, { onSuccess: () => (asking.value = false) })
}

const today = computed(() => props.suggestion.days[0])
const later = computed(() => props.suggestion.days.slice(1))

function km(value: number): string {
  return withUnit(formatNumber(value, value < 10 ? 1 : 0), 'km')
}

function signals(list: SuggestionSignal[] | null | undefined): string {
  return (list ?? []).map((s) => t(`trainingStatus.today.signals.${s}`)).join(', ')
}

function session(s: SuggestedSession): string {
  const rep = formatSeconds(s.rep_seconds)
  if (s.type === 'threshold' && s.pace_slow) {
    return t('trainingStatus.today.sessions.threshold', {
      reps: s.reps,
      rep,
      pace: formatPaceKm(s.pace_slow),
    })
  }
  if (s.type === 'vo2max' && s.pace_slow && s.pace_fast) {
    return t('trainingStatus.today.sessions.vo2max', {
      reps: s.reps,
      rep,
      slow: formatPaceKm(s.pace_slow),
      fast: formatPaceKm(s.pace_fast),
    })
  }
  return t('trainingStatus.today.sessions.hills', { reps: s.reps, rep })
}

function headline(day: SuggestedDay): string {
  const minutes = formatMinutes(day.minutes)
  if (day.kind === 'quality' && day.session) {
    return t('trainingStatus.today.kinds.quality', { session: session(day.session) })
  }
  if (day.kind === 'long' && day.distance_km) {
    return t('trainingStatus.today.kinds.long', { km: km(day.distance_km) })
  }
  if (day.kind === 'easy') {
    return day.optional
      ? t('trainingStatus.today.kinds.easyOptional', { minutes })
      : t('trainingStatus.today.kinds.easy', { minutes })
  }
  return t(`trainingStatus.today.kinds.${day.kind}`)
}

function reason(r: SuggestionReason): string {
  const day = r.day ? formatDay(r.day, locale.value) : ''
  return t(`trainingStatus.today.reasons.${r.code}`, {
    days: r.days_off ?? r.easy_days ?? 0,
    day,
    signals: signals(r.signals),
    block: r.block ? t(`trainingStatus.today.week.blocks.${r.block}`) : '',
    recent: r.recent_km ? km(r.recent_km) : '',
    cap: r.cap_km ? km(r.cap_km) : '',
  })
}

const details = computed(() => {
  const day = today.value
  if (!day) return []
  const out: string[] = []
  const s = day.session
  if (s) {
    out.push(
      s.recovery_seconds
        ? t('trainingStatus.today.recovery', { duration: formatSeconds(s.recovery_seconds) })
        : t('trainingStatus.today.recoveryDown'),
    )
    out.push(t('trainingStatus.today.whole', { minutes: formatMinutes(day.minutes) }))
    if (s.type === 'vo2max') out.push(t('trainingStatus.today.provisional'))
  } else if (day.kind === 'long') {
    out.push(t('trainingStatus.today.about', { minutes: formatMinutes(day.minutes) }))
  }
  return out
})

const done = computed(() => {
  const d = props.suggestion.done_today
  if (!d || d.minutes < 10) return null
  return t(d.hard ? 'trainingStatus.today.doneHard' : 'trainingStatus.today.done', {
    minutes: formatMinutes(d.minutes),
    km: km(d.km),
  })
})

const weekLines = computed(() => {
  const w = props.suggestion.week
  const out: string[] = []
  if (w.block && w.block_week) {
    out.push(
      t('trainingStatus.today.week.block', {
        block: t(`trainingStatus.today.week.blocks.${w.block}`),
        week: w.block_week,
      }),
    )
  }
  if (w.target != null) {
    out.push(
      t('trainingStatus.today.week.load', {
        target: formatNumber(w.target),
        done: formatNumber(w.done ?? 0),
      }),
    )
  }
  const why = w.target_why
  if (why) {
    out.push(
      t(`trainingStatus.today.week.why.${why.code}`, {
        signals: signals(why.signals),
        usual: formatNumber(why.usual ?? 0),
        best: formatNumber(why.best_recent ?? 0),
      }),
    )
  }
  return out
})

function weekday(day: string): string {
  return new Date(`${day}T12:00:00`).toLocaleDateString(locale.value, { weekday: 'short' })
}
</script>

<template>
  <Card v-if="today" class="flex flex-col gap-3">
    <div class="flex items-start gap-3">
      <span
        class="flex size-11 shrink-0 items-center justify-center rounded-full bg-primary/10 text-primary"
      >
        <CalendarCheck class="size-5" aria-hidden="true" />
      </span>
      <div class="flex min-w-0 flex-col gap-1">
        <span class="text-caption">{{ t('trainingStatus.today.title') }}</span>
        <span class="text-card-heading">{{ headline(today) }}</span>
        <p v-if="pausedSince" class="text-body">
          {{ t('trainingStatus.today.pause.since', { day: pausedSince }) }}
        </p>
        <p v-for="line in details" :key="line" class="text-body">{{ line }}</p>
        <p v-if="done" class="text-body font-medium text-foreground">{{ done }}</p>
      </div>
    </div>

    <MoreInfo v-if="today.reasons.length" :label="t('trainingStatus.today.why')">
      <ul class="flex flex-col gap-1">
        <li v-for="r in today.reasons" :key="r.code" class="flex gap-2">
          <span aria-hidden="true">·</span>
          <span>{{ reason(r) }}</span>
        </li>
      </ul>
    </MoreInfo>

    <MoreInfo v-if="later.length" :label="t('trainingStatus.today.week.title')">
      <ul class="flex flex-col gap-1">
        <li v-for="day in later" :key="day.day" class="flex gap-2">
          <span class="w-10 shrink-0 capitalize text-muted-foreground">{{ weekday(day.day) }}</span>
          <span>{{ headline(day) }}</span>
        </li>
      </ul>
      <p v-for="line in weekLines" :key="line">{{ line }}</p>
      <p>{{ t('trainingStatus.today.disclaimer') }}</p>
    </MoreInfo>

    <div v-if="pause" class="flex flex-wrap items-center gap-2">
      <Button
        size="sm"
        variant="outline"
        :disabled="endPause.isPending.value"
        @click="endPause.mutate(pause.id)"
      >
        {{ t('trainingStatus.today.pause.end') }}
      </Button>
    </div>
    <div v-else-if="asking" class="flex flex-col gap-2">
      <p class="text-body">{{ t('trainingStatus.today.pause.explain') }}</p>
      <div class="flex flex-wrap gap-2">
        <Button size="sm" :disabled="startPause.isPending.value" @click="confirmPause">
          {{ t('trainingStatus.today.pause.confirm') }}
        </Button>
        <Button size="sm" variant="ghost" @click="asking = false">
          {{ t('trainingStatus.today.pause.cancel') }}
        </Button>
      </div>
    </div>
    <div v-else>
      <Button size="sm" variant="ghost" @click="asking = true">
        {{ t('trainingStatus.today.pause.start') }}
      </Button>
    </div>
    <p v-if="pauseError" role="alert" class="text-body text-destructive">{{ pauseError }}</p>
  </Card>
</template>
