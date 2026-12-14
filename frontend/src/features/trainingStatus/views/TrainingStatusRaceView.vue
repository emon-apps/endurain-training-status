<script setup lang="ts">
import { computed, watchEffect } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink, useRouter } from 'vue-router'
import { Check } from '@lucide/vue'

import type { GoalWeekPhase } from '@/features/trainingStatus/types'

import { Card } from '@/components/ui/card'
import StatusGate from '@/features/trainingStatus/components/StatusGate.vue'
import { useSuggestionText } from '@/features/trainingStatus/composables/useSuggestionText'
import { useTrainingStatusQuery } from '@/features/trainingStatus/composables/useTrainingStatus'
import { useWeekdays } from '@/features/trainingStatus/composables/useWeekdays'
import {
  lightMondays,
  preparationWeeks,
  racePhaseLines,
} from '@/features/trainingStatus/utils/goal'
import { formatDay, formatNumber } from '@/features/trainingStatus/utils/format'

const { t, locale } = useI18n()
const text = useSuggestionText()
const { capital } = useWeekdays()
const router = useRouter()
const query = useTrainingStatusQuery()

const suggestion = computed(() => query.data.value?.suggestion)
const goal = computed(() => suggestion.value?.goal)
const weeks = computed(() => goal.value?.weeks ?? [])
const monday = computed(() => suggestion.value?.week.start ?? '')

// Without a race, or once the plan is back to its cycle, the weeks are gone: My week is where the race line was.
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
// As `WeekChart` draws a day ahead: a week not run yet is only its outline.
const PHASE_OUTLINE: Record<GoalWeekPhase, string> = {
  general: 'border-2 border-brand',
  lead: 'border-2 border-info',
  specific: 'border-2 border-effort',
  taper: 'border-2 border-muted-foreground',
  race: 'border-2 border-goal',
}

const bars = computed(() =>
  weeks.value.map((week) => ({
    start: week.start_date,
    look: week.done ? PHASE_LOOK[week.phase] : PHASE_OUTLINE[week.phase],
    height: week.is_light || week.phase === 'taper' ? '55%' : '100%',
    current: week.start_date === monday.value,
  })),
)

const facts = computed(() => {
  const p = goal.value?.preparation
  if (!p) return []
  const out: { name: string; label: string; value: string; unit?: string; day?: string }[] = []
  if (p.longest_run_km != null)
    out.push({
      name: 'longest',
      label: t('trainingStatus.week.review.longest'),
      value: text.kmFigure(p.longest_run_km),
      unit: '\u00a0km',
      day: p.longest_run_date ? formatDay(p.longest_run_date, locale.value) : undefined,
    })
  if (p.weekly_run_km != null)
    out.push({
      name: 'weekly',
      label: t('trainingStatus.raceGoal.facts.weekly'),
      value: text.kmFigure(p.weekly_run_km),
      unit: '\u00a0km',
    })
  out.push({
    name: 'sessions',
    label: t('trainingStatus.raceGoal.facts.sessions'),
    value: formatNumber(p.main_sessions_run),
  })
  return out
})

// Only a finished week opens My week on itself: this one is still being run.
const rows = computed(() =>
  goal.value
    ? preparationWeeks(goal.value).map((week) => ({
        start: week.start_date,
        day: formatDay(week.start_date, locale.value),
        finished: week.start_date < monday.value,
        km: text.km(week.done.run_km),
        longest: week.done.longest_run_km > 0 ? text.km(week.done.longest_run_km) : '–',
        main: week.done.is_main_session_run,
      }))
    : [],
)

const phases = computed(() =>
  goal.value
    ? racePhaseLines(goal.value, monday.value).map((line) => {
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

        <!-- The figure first: labels that wrap apart would leave the three figures on three heights. -->
        <dl v-if="facts.length" data-facts class="grid grid-cols-3 gap-3">
          <div
            v-for="fact in facts"
            :key="fact.name"
            :data-fact="fact.name"
            class="flex min-w-0 flex-col gap-1"
          >
            <dt class="text-caption">{{ fact.label }}</dt>
            <dd
              class="order-first text-metric font-medium leading-tight tabular-nums text-foreground"
            >
              {{ fact.value
              }}<span v-if="fact.unit" class="text-hint font-normal">{{ fact.unit }}</span>
            </dd>
            <dd v-if="fact.day" class="text-hint">{{ fact.day }}</dd>
          </div>
        </dl>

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

        <Card v-if="rows.length" padding="none" class="overflow-hidden">
          <h3 class="px-4 pt-4 text-card-heading">{{ t('trainingStatus.week.pager') }}</h3>
          <table class="mt-2 w-full text-body" data-test="race-weeks">
            <thead>
              <tr class="border-b border-border text-caption">
                <td class="px-2 py-2 first:ps-4" />
                <th scope="col" class="px-2 py-2 text-end align-bottom font-medium">
                  {{ t('trainingStatus.week.review.km') }}
                </th>
                <th scope="col" class="px-2 py-2 text-end align-bottom font-medium">
                  {{ t('trainingStatus.week.review.longest') }}
                </th>
                <th scope="col" class="px-2 py-2 text-center align-bottom font-medium last:pe-4">
                  {{ t('trainingStatus.raceGoal.specificSession') }}
                </th>
              </tr>
            </thead>
            <tbody class="divide-y divide-border">
              <tr v-for="row in rows" :key="row.start" :data-row="row.start">
                <th scope="row" class="px-2 py-1 text-start font-normal first:ps-4">
                  <RouterLink
                    v-if="row.finished"
                    :to="{ name: 'training-status-week', query: { week: row.start } }"
                    class="flex min-h-11 items-center whitespace-nowrap text-foreground underline underline-offset-4"
                  >
                    {{ row.day }}
                  </RouterLink>
                  <span v-else class="flex min-h-11 items-center whitespace-nowrap text-foreground">
                    {{ row.day }}
                  </span>
                </th>
                <td class="px-2 py-1 text-end whitespace-nowrap tabular-nums text-foreground">
                  {{ row.km }}
                </td>
                <td class="px-2 py-1 text-end whitespace-nowrap tabular-nums text-foreground">
                  {{ row.longest }}
                </td>
                <td class="px-2 py-1 text-center whitespace-nowrap last:pe-4">
                  <template v-if="row.main">
                    <Check data-main class="inline size-4 text-goal" aria-hidden="true" />
                    <span class="sr-only">{{ t('trainingStatus.week.review.run') }}</span>
                  </template>
                </td>
              </tr>
            </tbody>
          </table>
        </Card>
      </template>
    </template>
  </StatusGate>
</template>
