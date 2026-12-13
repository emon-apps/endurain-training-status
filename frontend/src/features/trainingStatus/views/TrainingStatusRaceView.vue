<script setup lang="ts">
import { computed, watchEffect } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'

import type { GoalWeekPhase } from '@/features/trainingStatus/types'

import StatusGate from '@/features/trainingStatus/components/StatusGate.vue'
import { useSuggestionText } from '@/features/trainingStatus/composables/useSuggestionText'
import { useTrainingStatusQuery } from '@/features/trainingStatus/composables/useTrainingStatus'
import { useWeekdays } from '@/features/trainingStatus/composables/useWeekdays'
import { lightMondays, racePhaseLines } from '@/features/trainingStatus/utils/goal'
import { formatDay, formatNumber } from '@/features/trainingStatus/utils/format'

const { t, locale } = useI18n()
const text = useSuggestionText()
const { capital } = useWeekdays()
const router = useRouter()
const query = useTrainingStatusQuery()

const suggestion = computed(() => query.data.value?.suggestion)
const goal = computed(() => suggestion.value?.goal)
const weeks = computed(() => goal.value?.weeks ?? [])

// Without a race, or once it is run, the weeks are gone: My week is where the race line was.
watchEffect(() => {
  if (suggestion.value && !weeks.value.length) void router.replace({ name: 'training-status-week' })
})

const title = computed(() =>
  goal.value
    ? t('trainingStatus.raceGoal.line', {
        race: text.race(goal.value.kind, goal.value.distance_m),
        day: formatDay(goal.value.day, locale.value),
      })
    : t('trainingStatus.raceGoal.title'),
)

// The colours of `WeekChart`: the long runs' for the lengthening of the long run, the work's for the specific weeks.
const PHASE_LOOK: Record<GoalWeekPhase, string> = {
  general: 'bg-brand',
  lead: 'bg-info',
  specific: 'bg-effort',
  taper: 'bg-muted-foreground',
  race: 'bg-goal',
}

const bars = computed(() =>
  weeks.value.map((week, i) => ({
    start: week.start_date,
    look: PHASE_LOOK[week.phase],
    height: week.is_light || week.phase === 'taper' ? '55%' : '100%',
    current: i === 0,
  })),
)

const phases = computed(() =>
  goal.value
    ? racePhaseLines(goal.value).map((line) => {
        const day = line.day ? formatDay(line.day, locale.value) : null
        const parts =
          line.phase === 'race'
            ? [capital(t('trainingStatus.raceGoal.phases.raceDay')), day]
            : [
                capital(t(`trainingStatus.raceGoal.phases.${line.phase}`)),
                t('trainingStatus.raceGoal.weekCount', { n: formatNumber(line.weeks) }, line.weeks),
                day && t('trainingStatus.raceGoal.from', { day }),
              ]
        return {
          phase: line.phase,
          look: PHASE_LOOK[line.phase],
          text: parts.filter(Boolean).join(' · '),
        }
      })
    : [],
)

const light = computed(() => (goal.value ? lightMondays(goal.value) : []))
const lightLine = computed(() =>
  t('trainingStatus.raceGoal.lightWeeks', {
    days: light.value.map((day) => formatDay(day, locale.value)).join(', '),
  }),
)
</script>

<template>
  <StatusGate :title="title" sub-page>
    <template #default>
      <template v-if="goal && weeks.length">
        <p v-if="goal.days_left > 0" class="text-body tabular-nums">
          {{
            t(
              'trainingStatus.raceGoal.countdown',
              { days: formatNumber(goal.days_left) },
              goal.days_left,
            )
          }}
        </p>

        <!-- One column per week, sharing the width: no bar has a size of its own, however many weeks there are. -->
        <div
          data-frieze
          aria-hidden="true"
          class="flex h-20 items-stretch"
          :class="bars.length > 26 ? 'gap-px' : 'gap-1'"
        >
          <div
            v-for="bar in bars"
            :key="bar.start"
            :data-week="bar.start"
            class="flex min-w-0 flex-1 flex-col gap-1"
          >
            <div class="flex flex-1 items-end">
              <div
                data-fill
                class="w-full rounded-t-sm"
                :class="bar.look"
                :style="{ height: bar.height }"
              />
            </div>
            <div v-if="bar.current" data-current class="h-1 w-full rounded-full bg-foreground" />
            <div v-else class="h-1" />
          </div>
        </div>

        <ul class="flex flex-col gap-2 text-body">
          <li
            v-for="line in phases"
            :key="line.phase"
            :data-phase="line.phase"
            class="flex items-center gap-2"
          >
            <span class="size-3 shrink-0 rounded-sm" :class="line.look" aria-hidden="true" />
            {{ line.text }}
          </li>
        </ul>

        <p v-if="light.length" data-light class="text-body">{{ lightLine }}</p>
      </template>
    </template>
  </StatusGate>
</template>
