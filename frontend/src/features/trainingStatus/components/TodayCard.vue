<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'
import { Check, Dumbbell, Flag } from '@lucide/vue'

import type { Pause, Suggestion } from '@/features/trainingStatus/types'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import {
  useEndPauseMutation,
  useStartPauseMutation,
} from '@/features/trainingStatus/composables/useTrainingStatus'
import { useStrengthText } from '@/features/trainingStatus/composables/useStrengthText'
import { useSuggestionText } from '@/features/trainingStatus/composables/useSuggestionText'
import MoreInfo from '@/features/trainingStatus/components/MoreInfo.vue'
import SessionProfile from '@/features/trainingStatus/components/SessionProfile.vue'
import {
  type DayTone,
  dayTone,
  easyMark,
  ranTodayLink,
  strengthOn,
  weekDays,
  weekFromSuggestion,
  weekTotals,
} from '@/features/trainingStatus/utils/suggestion'
import { formatDay } from '@/features/trainingStatus/utils/format'
import { isRunDay, opensRaceDay } from '@/features/trainingStatus/utils/goal'

const props = defineProps<{ suggestion: Suggestion; pause?: Pause | null }>()

const { t, locale } = useI18n()
const text = useSuggestionText()
const strength = useStrengthText()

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
const opensRace = computed(() => !!today.value && opensRaceDay(today.value, props.suggestion.goal))
const opens = computed(() => !!today.value && (isRunDay(today.value) || opensRace.value))
const LINK =
  '-m-2 rounded-card p-2 transition-colors hover:bg-accent focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/30'
const strengthToday = computed(() => strengthOn(props.suggestion, props.suggestion.day))
const block = computed(() => text.block(props.suggestion.week, props.suggestion.goal))
const goalLine = computed(() => text.goalLine(props.suggestion.goal))
const predicted = computed(() => text.predicted(props.suggestion.goal))

const done = computed(() => text.done(props.suggestion))
const ranTo = computed(() => ranTodayLink(props.suggestion))

const DOT: Record<DayTone, string> = {
  easy: 'bg-brand border-brand',
  quality: 'bg-effort border-effort',
  long: 'bg-info border-info',
  race: 'bg-goal border-goal',
  none: 'bg-muted border-muted',
}
const RING: Record<DayTone, string> = {
  easy: 'border-brand',
  quality: 'border-effort',
  long: 'border-info',
  race: 'border-goal',
  none: 'border-border',
}

const dots = computed(() =>
  weekDays(props.suggestion).map((d) => {
    const tone = dayTone(d)
    return {
      day: d.day,
      label: new Date(`${d.day}T12:00:00`).toLocaleDateString(locale.value, { weekday: 'narrow' }),
      today: d.today,
      done: Boolean(d.done && d.done.km > 0),
      look: d.done
        ? DOT[tone]
        : d.plan?.optional
          ? 'border-dashed border-brand/60'
          : `${RING[tone]} ${d.today ? 'border-4' : ''}`,
    }
  }),
)

const weekKm = computed(() => {
  const totals = weekTotals(weekFromSuggestion(props.suggestion))
  if (totals.projectedKm == null) return text.km(totals.doneKm)
  return t('trainingStatus.today.weekKm', {
    done: text.km(totals.doneKm),
    planned: text.km(totals.projectedKm),
  })
})
</script>

<template>
  <Card v-if="today" class="flex flex-col gap-4">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <span class="text-caption">
        {{ t('trainingStatus.today.title') }} · {{ formatDay(today.day, locale) }}
      </span>
      <Badge v-if="block" variant="secondary">{{ block }}</Badge>
    </div>

    <RouterLink
      v-if="goalLine"
      :to="{ name: 'training-status-settings', hash: '#race' }"
      class="flex flex-col gap-0.5 hover:underline"
    >
      <span class="flex items-center gap-2 text-body text-foreground">
        <Flag class="size-4 shrink-0 text-goal" aria-hidden="true" />
        {{ goalLine }}
      </span>
      <span v-if="predicted" class="text-body tabular-nums">{{ predicted }}</span>
    </RouterLink>

    <!-- Beside the session link, never inside it: a link in a link is no place to press. -->
    <RouterLink
      v-if="done && ranTo"
      :to="ranTo"
      class="flex items-start gap-2 text-card-heading"
      :class="LINK"
    >
      <Check class="mt-1.5 size-5 shrink-0 text-brand" aria-hidden="true" />
      {{ done }}
    </RouterLink>

    <component
      :is="opens ? RouterLink : 'div'"
      v-bind="opens ? { to: { name: 'training-status-session' } } : {}"
      class="flex flex-col gap-4"
      :class="opens ? LINK : ''"
    >
      <div v-if="done" class="flex flex-col gap-1">
        <span v-if="!ranTo" class="flex items-start gap-2 text-card-heading">
          <Check class="mt-1.5 size-5 shrink-0 text-brand" aria-hidden="true" />
          {{ done }}
        </span>
        <p class="text-body">
          {{ t('trainingStatus.today.planned', { title: text.title(today) }) }}
        </p>
      </div>
      <div v-else class="flex flex-col gap-1">
        <span class="text-card-heading">{{ text.title(today) }}</span>
        <p v-if="text.figures(today)" class="text-body tabular-nums">{{ text.figures(today) }}</p>
        <p v-if="text.dayPace(today, suggestion.paces)" class="text-body tabular-nums">
          {{ text.dayPace(today, suggestion.paces) }}
        </p>
        <p v-if="pausedSince" class="text-body">
          {{ t('trainingStatus.today.pause.since', { day: pausedSince }) }}
        </p>
      </div>

      <SessionProfile
        v-if="today.session && !done"
        :session="today.session"
        :easy-paces="easyMark(suggestion.paces)"
        compact
      />
      <!-- A button's look inside the link: a second control would be two stops for one place. -->
      <Button v-if="opens" as="span" :variant="done ? 'outline' : 'default'">
        {{ t('trainingStatus.today.openSession') }}
      </Button>
    </component>
    <MoreInfo
      v-if="!opensRace && !today.session && today.reasons.length"
      :label="t('trainingStatus.today.why')"
    >
      <ul class="flex flex-col gap-1">
        <li v-for="r in today.reasons" :key="r.code" class="flex gap-2">
          <span aria-hidden="true">·</span>
          <span>{{ text.reason(r, suggestion.goal) }}</span>
        </li>
      </ul>
    </MoreInfo>

    <RouterLink
      v-for="session in strengthToday"
      :key="session.slot"
      :to="{ name: 'training-status-strength', params: { slot: session.slot } }"
      class="flex items-center gap-2 text-body text-foreground hover:underline"
      data-test="strength-tonight"
    >
      <Dumbbell class="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
      {{ strength.today(session) }}
    </RouterLink>

    <div class="flex flex-col gap-3 border-t border-border pt-4">
      <div class="flex items-baseline justify-between gap-2">
        <h3 class="text-item-title">{{ t('trainingStatus.week.title') }}</h3>
        <span class="text-body tabular-nums">{{ weekKm }}</span>
      </div>
      <ol class="grid grid-cols-7 gap-1.5">
        <li v-for="dot in dots" :key="dot.day" class="flex flex-col items-center gap-1">
          <span
            class="text-hint capitalize"
            :class="dot.today ? 'font-medium text-foreground' : ''"
            >{{ dot.label }}</span
          >
          <span
            class="flex size-8 items-center justify-center rounded-full border-2 text-white"
            :class="dot.look"
          >
            <Check v-if="dot.done" class="size-4" :aria-label="t('trainingStatus.week.done')" />
          </span>
        </li>
      </ol>
      <div class="flex flex-wrap gap-2">
        <Button as-child variant="outline" class="flex-1">
          <RouterLink :to="{ name: 'training-status-week' }">
            {{ t('trainingStatus.today.openWeek') }}
          </RouterLink>
        </Button>
        <Button v-if="!goalLine" as-child variant="ghost">
          <RouterLink :to="{ name: 'training-status-settings', hash: '#race' }">
            <Flag class="size-4" aria-hidden="true" />
            {{ t('trainingStatus.raceGoal.set') }}
          </RouterLink>
        </Button>
      </div>
    </div>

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
