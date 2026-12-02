<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'
import { ArrowLeft, Flag } from '@lucide/vue'

import type { SessionRole, Suggestion } from '@/features/trainingStatus/types'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { useSuggestionText } from '@/features/trainingStatus/composables/useSuggestionText'
import DayTag from '@/features/trainingStatus/components/DayTag.vue'
import IntentCard from '@/features/trainingStatus/components/IntentCard.vue'
import MoreInfo from '@/features/trainingStatus/components/MoreInfo.vue'
import MoveMenu from '@/features/trainingStatus/components/MoveMenu.vue'
import RaceGoalCard from '@/features/trainingStatus/components/RaceGoalCard.vue'
import SessionDaysCard from '@/features/trainingStatus/components/SessionDaysCard.vue'
import StatusGate from '@/features/trainingStatus/components/StatusGate.vue'
import StrengthRow from '@/features/trainingStatus/components/StrengthRow.vue'
import StrengthSettingsCard from '@/features/trainingStatus/components/StrengthSettingsCard.vue'
import WeekChart from '@/features/trainingStatus/components/WeekChart.vue'
import {
  type DayTone,
  type WeekDay,
  dayTone,
  isDayRun,
  strengthOn,
  weekDays,
  weekTotals,
} from '@/features/trainingStatus/utils/suggestion'
import { formatDay, formatMinutes, formatNumber } from '@/features/trainingStatus/utils/format'

const { t, locale } = useI18n()
const text = useSuggestionText()

const metric = ref<'km' | 'load'>('km')

const STRIPE: Record<DayTone, string> = {
  easy: 'bg-brand',
  quality: 'bg-effort',
  long: 'bg-info',
  race: 'bg-goal',
  none: 'bg-muted',
}

function range(s: Suggestion): string {
  const end = new Date(`${s.week.start}T12:00:00`)
  end.setDate(end.getDate() + 6)
  return t('trainingStatus.week.range', {
    start: formatDay(s.week.start, locale.value),
    end: formatDay(end.toISOString().slice(0, 10), locale.value),
  })
}

function headline(s: Suggestion): { value: string; hint: string } {
  const totals = weekTotals(s)
  if (metric.value === 'km') {
    return {
      value: text.km(totals.doneKm),
      hint:
        totals.projectedKm != null
          ? t('trainingStatus.week.kmHint', { planned: text.km(totals.projectedKm) })
          : t('trainingStatus.week.doneHint'),
    }
  }
  return {
    value: formatNumber(totals.doneLoad),
    hint:
      s.week.target != null
        ? t('trainingStatus.week.loadHint', { target: formatNumber(s.week.target) })
        : t('trainingStatus.week.doneHint'),
  }
}

/** Shares of the load bar: done, still planned, and where the target sits, against the larger end. */
function loadBar(s: Suggestion) {
  const totals = weekTotals(s)
  const done = totals.doneLoad
  const projected = totals.projectedLoad ?? done
  const end = Math.max(projected, s.week.target ?? 0, 1)
  return {
    done: `${(done / end) * 100}%`,
    planned: `${(Math.max(projected - done, 0) / end) * 100}%`,
    target: s.week.target != null ? `${(s.week.target / end) * 100}%` : null,
    doneText: formatNumber(done),
    projectedText: formatNumber(projected),
  }
}

/** Which session a planned day holds, for the move menu; none for easy and done days. */
function roleOf(d: WeekDay): SessionRole | null {
  if (d.done || !d.plan || d.plan.is_done) return null
  if (d.plan.kind === 'long') return 'long'
  if (d.plan.kind === 'quality' && d.plan.session) return d.plan.session.main ? 'main' : 'upkeep'
  return null
}

function row(d: WeekDay, s: Suggestion) {
  const date = new Date(`${d.day}T12:00:00`)
  const role = roleOf(d)
  const base = {
    day: d.day,
    dow: date.toLocaleDateString(locale.value, { weekday: 'short' }),
    num: date.getDate(),
    stripe: d.plan?.optional ? 'bg-brand/40' : STRIPE[dayTone(d)],
    today: d.today,
    session: Boolean(d.today && d.plan?.session),
    role,
  }
  if (d.done) {
    const ran = isDayRun(d)
    return {
      ...base,
      ran,
      title: ran
        ? t(d.done.hard ? 'trainingStatus.week.doneHard' : 'trainingStatus.week.doneEasy')
        : t('trainingStatus.week.nothing'),
      meta: ran ? `${formatMinutes(d.done.minutes)} · ${text.km(d.done.km)}` : '',
      tag: ran ? t('trainingStatus.week.done') : null,
    }
  }
  const plan = d.plan!
  return {
    ...base,
    ran: false,
    title: text.title(plan),
    meta: text.figures(plan),
    tag: d.today
      ? t('trainingStatus.today.title')
      : s.moves.some((m) => m.role === role && m.day === d.day)
        ? t('trainingStatus.week.moved')
        : plan.optional
          ? t('trainingStatus.week.optional')
          : null,
  }
}
</script>

<template>
  <StatusGate :title="t('trainingStatus.week.title')" :subtitle="t('trainingStatus.week.subtitle')">
    <template #default="{ data }">
      <template v-if="data.suggestion">
        <RouterLink
          :to="{ name: 'training-status-overview' }"
          class="flex items-center gap-1.5 self-start text-hint hover:underline"
        >
          <ArrowLeft class="size-4" aria-hidden="true" />
          {{ t('trainingStatus.week.back') }}
        </RouterLink>

        <div class="flex flex-wrap items-center gap-2">
          <span class="text-body">{{ range(data.suggestion) }}</span>
          <Badge v-if="text.block(data.suggestion.week, data.suggestion.goal)" variant="secondary">
            {{ text.block(data.suggestion.week, data.suggestion.goal) }}
          </Badge>
          <Badge
            v-if="data.suggestion.week.mode && data.suggestion.week.mode !== 'normal'"
            variant="outline"
          >
            {{ t(`trainingStatus.week.modes.${data.suggestion.week.mode}`) }}
          </Badge>
        </div>

        <div v-if="text.goalLine(data.suggestion.goal)" class="flex flex-col gap-0.5">
          <span class="flex items-center gap-2 text-item-title">
            <Flag class="size-4 shrink-0 text-goal" aria-hidden="true" />
            {{ text.goalLine(data.suggestion.goal) }}
          </span>
          <span v-if="text.predicted(data.suggestion.goal)" class="text-body tabular-nums">
            {{ text.predicted(data.suggestion.goal) }}
          </span>
        </div>

        <Card class="flex flex-col gap-4">
          <div class="flex flex-wrap items-start justify-between gap-3">
            <div class="flex flex-col gap-0.5">
              <span class="text-display font-medium leading-none tabular-nums text-foreground">
                {{ headline(data.suggestion).value }}
              </span>
              <span class="text-body">{{ headline(data.suggestion).hint }}</span>
            </div>
            <div class="flex rounded-input bg-muted p-0.5" role="group">
              <Button
                size="sm"
                :variant="metric === 'km' ? 'outline' : 'ghost'"
                :aria-pressed="metric === 'km'"
                @click="metric = 'km'"
              >
                {{ t('trainingStatus.week.km') }}
              </Button>
              <Button
                size="sm"
                :variant="metric === 'load' ? 'outline' : 'ghost'"
                :aria-pressed="metric === 'load'"
                @click="metric = 'load'"
              >
                {{ t('trainingStatus.week.load') }}
              </Button>
            </div>
          </div>

          <WeekChart :days="weekDays(data.suggestion)" :metric="metric" />

          <ul class="flex flex-wrap gap-x-4 gap-y-1 text-hint">
            <li class="flex items-center gap-1.5">
              <span class="size-3 rounded-sm bg-brand" aria-hidden="true" />
              {{ t('trainingStatus.week.legend.easy') }}
            </li>
            <li class="flex items-center gap-1.5">
              <span class="size-3 rounded-sm bg-effort" aria-hidden="true" />
              {{ t('trainingStatus.week.legend.quality') }}
            </li>
            <li class="flex items-center gap-1.5">
              <span class="size-3 rounded-sm bg-info" aria-hidden="true" />
              {{ t('trainingStatus.week.legend.long') }}
            </li>
            <li
              v-if="weekDays(data.suggestion).some((d) => dayTone(d) === 'race')"
              class="flex items-center gap-1.5"
            >
              <span class="size-3 rounded-sm bg-goal" aria-hidden="true" />
              {{ t('trainingStatus.week.legend.race') }}
            </li>
            <li class="flex items-center gap-1.5">
              <span class="size-3 rounded-sm bg-muted-foreground/40" aria-hidden="true" />
              {{ t('trainingStatus.week.legend.planned') }}
            </li>
          </ul>
        </Card>

        <Card v-if="data.suggestion.week.target != null" class="flex flex-col gap-3">
          <div class="flex items-baseline justify-between gap-2">
            <span class="text-item-title">{{ t('trainingStatus.week.loadTitle') }}</span>
            <span class="text-body tabular-nums">
              {{
                t('trainingStatus.week.target', {
                  target: formatNumber(data.suggestion.week.target),
                })
              }}
            </span>
          </div>
          <div class="relative h-3.5 rounded-full bg-muted">
            <div class="absolute inset-y-0 left-0 flex w-full overflow-hidden rounded-full">
              <div class="bg-brand" :style="{ width: loadBar(data.suggestion).done }" />
              <div class="bg-brand/40" :style="{ width: loadBar(data.suggestion).planned }" />
            </div>
            <div
              v-if="loadBar(data.suggestion).target"
              class="absolute -inset-y-1 w-0.5 rounded-full bg-foreground"
              :style="{ left: loadBar(data.suggestion).target! }"
              aria-hidden="true"
            />
          </div>
          <p class="text-body text-foreground">
            {{
              t('trainingStatus.week.loadLine', {
                done: loadBar(data.suggestion).doneText,
                projected: loadBar(data.suggestion).projectedText,
              })
            }}
          </p>
          <MoreInfo
            v-if="text.targetWhy(data.suggestion.week)"
            :label="t('trainingStatus.week.why')"
          >
            <p>{{ text.targetWhy(data.suggestion.week) }}</p>
            <p v-if="text.intentWhy(data.suggestion.week)">
              {{ text.intentWhy(data.suggestion.week) }}
            </p>
            <p>{{ t('trainingStatus.today.disclaimer') }}</p>
          </MoreInfo>
        </Card>

        <section class="flex flex-col gap-2">
          <h3 class="text-item-title">{{ t('trainingStatus.week.days') }}</h3>
          <ol class="flex flex-col gap-2">
            <li
              v-for="r in weekDays(data.suggestion).map((d) => row(d, data.suggestion!))"
              :key="r.day"
              class="flex flex-col rounded-card border bg-card"
              :class="r.today ? 'border-effort' : 'border-transparent'"
            >
              <div class="flex items-center gap-1 pe-1">
                <component
                  :is="r.session ? RouterLink : 'div'"
                  v-bind="r.session ? { to: { name: 'training-status-session' } } : {}"
                  class="flex min-w-0 flex-1 items-center gap-3 p-3"
                >
                  <div class="flex w-10 shrink-0 flex-col items-center">
                    <span class="text-hint capitalize">{{ r.dow }}</span>
                    <span class="text-section-heading tabular-nums">{{ r.num }}</span>
                  </div>
                  <span
                    class="w-1.5 self-stretch rounded-full"
                    :class="r.stripe"
                    aria-hidden="true"
                  />
                  <div class="flex min-w-0 flex-1 flex-col gap-0.5">
                    <span class="text-item-title">{{ r.title }}</span>
                    <span v-if="r.meta" class="text-body tabular-nums">{{ r.meta }}</span>
                  </div>
                  <DayTag v-if="r.tag" :label="r.tag" :done="r.ran" :today="r.today" />
                </component>
                <MoveMenu v-if="r.role" :suggestion="data.suggestion" :day="r.day" :role="r.role" />
              </div>
              <StrengthRow
                v-for="session in strengthOn(data.suggestion, r.day)"
                :key="session.slot"
                :session="session"
                :suggestion="data.suggestion"
              />
            </li>
          </ol>
          <p class="text-hint">{{ t('trainingStatus.week.replan') }}</p>
        </section>

        <RaceGoalCard :today="data.suggestion.day" :shown="data.suggestion.goal" />

        <IntentCard />

        <SessionDaysCard />
        <StrengthSettingsCard />
      </template>
    </template>
  </StatusGate>
</template>
