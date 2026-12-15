<script setup lang="ts">
import { computed, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'
import { ChevronRight, Flag } from '@lucide/vue'

import type { SentWorkout } from '@/features/integrations/types'
import type { PlanningWeek, SessionRole, Suggestion } from '@/features/trainingStatus/types'

import { Badge } from '@/components/ui/badge'
import { Card } from '@/components/ui/card'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import {
  DRAGGABLE_ROW,
  PRESSABLE_ROW,
  useDragToMove,
} from '@/features/trainingStatus/composables/useDragToMove'
import { LIFTED_LOOK } from '@/features/trainingStatus/composables/useHoldToLift'
import { useSuggestionText } from '@/features/trainingStatus/composables/useSuggestionText'
import CardStack from '@/features/trainingStatus/components/CardStack.vue'
import DayTag from '@/features/trainingStatus/components/DayTag.vue'
import MoreInfo from '@/features/trainingStatus/components/MoreInfo.vue'
import MoveMenu from '@/features/trainingStatus/components/MoveMenu.vue'
import StrengthRow from '@/features/trainingStatus/components/StrengthRow.vue'
import WatchLeftovers from '@/features/trainingStatus/components/WatchLeftovers.vue'
import WatchUpdateMark from '@/features/trainingStatus/components/WatchUpdateMark.vue'
import WeekCalendarButton from '@/features/trainingStatus/components/WeekCalendarButton.vue'
import WeekChart from '@/features/trainingStatus/components/WeekChart.vue'
import {
  type DayTone,
  type FiguredWeek,
  type WeekDay,
  type WeekModel,
  type WeekTotals,
  LOAD_LINE,
  dayTone,
  isDayRun,
  strengthOn,
  strengthRole,
  weekLoad,
  weekTotals,
} from '@/features/trainingStatus/utils/suggestion'
import { formatMinutes, formatNumber } from '@/features/trainingStatus/utils/format'
import { isRunDay, opensRaceDay } from '@/features/trainingStatus/utils/goal'
import { strengthKind, weekWatch } from '@/features/trainingStatus/utils/watch'

// `sends`: the sessions sent to the watch, once read; this week's rows alone show them. `plan`: the weeks of the
// planning tab, absent from a status kept before it was served.
const props = defineProps<{
  week: WeekModel
  suggestion: Suggestion
  sends?: SentWorkout[]
  plan?: PlanningWeek[]
}>()
const metric = defineModel<'km' | 'load'>('metric', { default: 'km' })
const metricTab = computed<string>({
  get: () => metric.value,
  set: (value) => {
    if (value === 'km' || value === 'load') metric.value = value
  },
})

const { t, locale } = useI18n()
const text = useSuggestionText()
const { lifted, onPointerDown, onTouchMove, preventOnRow, onClickCapture } = useDragToMove()

const STRIPE: Record<DayTone, string> = {
  easy: 'bg-brand',
  quality: 'bg-effort',
  long: 'bg-info',
  race: 'bg-goal',
  none: 'bg-muted',
}

const loadTitle = useId()
// Moves, strength, the session page, the race and the replanning belong to this week alone.
const current = computed(() => props.week.kind === 'current')
const figured = computed(() => (props.week.kind === 'outline' ? null : props.week))
const totals = computed(() => (figured.value ? weekTotals(figured.value) : null))
const target = computed(() => figured.value?.figures?.target ?? null)
// A week after the next takes its figures from the planning tab, so that both write the same; the target is not
// what the plan runs.
const farPlanned = computed<{ km: number; load: number } | null>(() => {
  if (props.week.kind !== 'outline') return null
  const w = props.plan?.find((p) => p.start_date === props.week.start)
  if (!w || w.is_paused || w.planned_km == null || w.planned_load == null) return null
  return { km: w.planned_km, load: w.planned_load }
})
const mode = computed(() => figured.value?.figures?.mode)
// The goal's phase and countdown are today's: no week but this one is placed by them.
const block = computed(() =>
  text.block(props.week.block, current.value ? props.suggestion.goal : null),
)
const forecast = computed(() => props.week.kind === 'next' || props.week.kind === 'outline')
// A week ahead holds only a forecast, and in a race phase the badge names the phase: no link. Nor on a week the
// planning tab does not hold, which would open on this one instead.
const blockLink = computed(() => {
  const { block: name, block_week: n } = props.week.block
  const held = props.plan?.some((w) => w.start_date === props.week.start)
  if (!name || !n || forecast.value || !held) return null
  if (current.value && text.raceSets(props.suggestion.goal)) return null
  return { name: 'training-status-planning', query: { week: props.week.start } }
})
const goalLine = computed(() => (current.value ? text.goalLine(props.suggestion.goal) : null))
// The line lasts through the easy days after the race; a body kept before the weeks existed has none to open.
const opensRace = computed(() => !!goalLine.value && !!props.suggestion.goal?.weeks?.length)
const predicted = computed(() => (current.value ? text.predicted(props.suggestion.goal) : null))
const past = computed(() => props.week.kind === 'past')
const notKept = computed(() => past.value && !props.week.days.some((d) => d.planned))

// The screen states what was run beside what Monday planned and grades nothing: the athlete
// decides for their own body.
const review = computed(() => {
  const r = figured.value && text.reviewFigures(figured.value)
  if (!r) return null
  const rows = [
    { label: t('trainingStatus.week.review.km'), ...r.km },
    { label: t('trainingStatus.week.review.sessions'), ...r.sessions },
  ]
  if (r.longest) rows.push({ label: t('trainingStatus.week.review.longest'), ...r.longest })
  return rows
})

type Headline = { value: string; hint: string }

function plannedHeadline(planned: { km: number; load: number }, shown: 'km' | 'load'): Headline {
  return shown === 'km'
    ? { value: text.km(planned.km), hint: t('trainingStatus.week.kmAhead') }
    : { value: formatNumber(planned.load), hint: t('trainingStatus.week.loadAhead') }
}

function headline(totals: WeekTotals, shown: 'km' | 'load'): Headline {
  const km = shown === 'km'
  if (props.week.kind === 'next') {
    return {
      value: km ? text.km(totals.projectedKm ?? 0) : formatNumber(totals.projectedLoad ?? 0),
      hint: km
        ? t('trainingStatus.week.kmAhead')
        : target.value != null
          ? t('trainingStatus.week.loadAheadHint', { target: formatNumber(target.value) })
          : t('trainingStatus.week.loadAhead'),
    }
  }
  if (km) {
    const planned = totals.projectedKm == null ? null : text.km(totals.projectedKm)
    return {
      value: text.km(totals.doneKm),
      hint: current.value
        ? planned
          ? t('trainingStatus.week.kmHint', { planned })
          : t('trainingStatus.week.doneHint')
        : t('trainingStatus.week.kmDone'),
    }
  }
  return {
    value: formatNumber(totals.doneLoad),
    hint:
      target.value != null
        ? t('trainingStatus.week.loadHint', { target: formatNumber(target.value) })
        : t(current.value ? 'trainingStatus.week.doneHint' : 'trainingStatus.week.loadDone'),
  }
}

/** The head of the figures card, the metric shown first; null on a week that has no figure. */
const heads = computed(() => {
  const order = metric.value === 'km' ? (['km', 'load'] as const) : (['load', 'km'] as const)
  const planned = farPlanned.value
  const sums = totals.value
  if (planned) return order.map((shown) => ({ shown, ...plannedHeadline(planned, shown) }))
  if (sums) return order.map((shown) => ({ shown, ...headline(sums, shown) }))
  return null
})

// A past week holds only what was run, the next one only what is planned.
const CHART: Record<FiguredWeek['kind'], Record<'km' | 'load', string>> = {
  current: { km: 'trainingStatus.week.chartKm', load: 'trainingStatus.week.chartLoad' },
  past: { km: 'trainingStatus.week.chartKmDone', load: 'trainingStatus.week.chartLoadDone' },
  next: { km: 'trainingStatus.week.chartKmAhead', load: 'trainingStatus.week.chartLoadAhead' },
}

/** Shares of the load bar: done, still planned, and where the target sits, against the larger end. */
const loadBar = computed(() => {
  const week = figured.value
  if (!week) return null
  const { done, projected, target: aim } = weekLoad(week)
  if (aim == null) return null
  const end = Math.max(projected, aim, 1)
  return {
    done: `${(done / end) * 100}%`,
    planned: `${(Math.max(projected - done, 0) / end) * 100}%`,
    target: `${(aim / end) * 100}%`,
    line: t(LOAD_LINE[week.kind], {
      done: formatNumber(done),
      projected: formatNumber(projected),
    }),
  }
})

/** The sends a day of this week flags, none until they are read. */
function watchOf(day: string) {
  return current.value && props.sends ? weekWatch(props.sends, day, props.suggestion) : []
}

function toUpdate(day: string, kind: SentWorkout['kind']): boolean {
  return watchOf(day).some((w) => w.look === 'update' && w.sent.kind === kind)
}

function leftovers(day: string): SentWorkout[] {
  return watchOf(day)
    .filter((w) => w.look === 'leftover')
    .map((w) => w.sent)
}

/** Which session a planned day holds, for the move menu; none for easy and done days. */
function roleOf(d: WeekDay): SessionRole | null {
  if (d.done || !d.plan || d.plan.is_done) return null
  if (d.plan.kind === 'long') return 'long'
  if (d.plan.kind === 'quality' && d.plan.session) return d.plan.session.main ? 'main' : 'upkeep'
  return null
}

/** A day while a session is lifted: faded if it cannot take it. */
function dropTone(day: string): string {
  const l = lifted.value
  return l && day !== l.from && !l.targets.includes(day) ? 'opacity-50' : ''
}

/** The hole a lifted row leaves and the place a day opens for it share one look. */
const VOID = 'rounded-card border-2 border-dashed border-border bg-background'
const PLACE = [
  'block shrink-0 overflow-hidden transition-[height] duration-200 ease-out',
  'motion-reduce:transition-none',
]

function isLifted(day: string, role: SessionRole | null): boolean {
  return lifted.value?.from === day && lifted.value.role === role
}

const liftedHeight = computed(() => `${lifted.value?.height ?? 0}px`)
// Drawn over the lifted row's own box, which stays in the flow: the day keeps its height.
const holeStyle = computed(() => ({
  height: liftedHeight.value,
  marginTop: `-${liftedHeight.value}`,
}))

/**
 * Where a row of this week leads: the session of a run still to do, or the race day not yet run. A ride alone
 * leaves today's run to do, and a warm-up alone the race. Today's row names no day, so that its address is the one
 * of the card.
 */
function sessionLink(d: WeekDay) {
  if (!current.value || !d.plan) return null
  const race = opensRaceDay(d.plan, props.suggestion.goal)
  if (!race && (!isRunDay(d.plan) || isDayRun(d))) return null
  return { name: 'training-status-session', query: d.today ? {} : { day: d.day } }
}

/** Where a day run leads: its heaviest run, when the answer names it. */
function activityLink(d: WeekDay) {
  const id = d.done?.activity_id
  if (id == null || !isDayRun(d)) return null
  return { name: 'training-status-activity', params: { id } }
}

/** `empty`: the row would only say that nothing is held, and leads nowhere. */
function row(d: WeekDay) {
  const r = rowOf(d)
  return { ...r, empty: r.nothing && !r.planned && !r.link && !r.role }
}

function rowOf(d: WeekDay) {
  const date = new Date(`${d.day}T12:00:00`)
  const role = current.value ? roleOf(d) : null
  const base = {
    day: d.day,
    dow: date.toLocaleDateString(locale.value, { weekday: 'short' }),
    num: date.getDate(),
    stripe: !d.done && (d.plan?.optional || d.shape?.optional) ? 'bg-brand/40' : STRIPE[dayTone(d)],
    today: d.today,
    // `sessionLink` first: on the race day not yet run, a warm-up recorded leads to the race, not to itself.
    link: sessionLink(d) ?? activityLink(d),
    role,
    planned: d.planned
      ? t('trainingStatus.today.planned', {
          title: [text.title(d.planned), text.figures(d.planned)].filter(Boolean).join(' · '),
        })
      : null,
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
      nothing: !ran,
    }
  }
  if (d.plan) {
    return {
      ...base,
      ran: false,
      title: text.title(d.plan),
      meta: text.figures(d.plan),
      tag: d.today
        ? t('trainingStatus.today.title')
        : props.suggestion.moves.some((m) => m.role === role && m.day === d.day)
          ? t('trainingStatus.week.moved')
          : d.plan.optional
            ? t('trainingStatus.week.optional')
            : null,
      nothing: false,
    }
  }
  return {
    ...base,
    ran: false,
    title: d.shape ? text.title(d.shape) : t('trainingStatus.week.nothing'),
    meta: '',
    tag: d.shape?.optional ? t('trainingStatus.week.optional') : null,
    nothing: !d.shape,
  }
}
</script>

<template>
  <p v-if="forecast" class="text-body">{{ t('trainingStatus.week.forecast') }}</p>

  <div class="flex flex-wrap items-center gap-2 empty:hidden">
    <RouterLink
      v-if="block && blockLink"
      :to="blockLink"
      class="flex min-h-11 w-full items-center gap-2 rounded-md text-item-title focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/30"
    >
      <span class="min-w-0 flex-1">{{ block }}</span>
      <ChevronRight class="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
    </RouterLink>
    <Badge v-else-if="block" variant="secondary">{{ block }}</Badge>
    <Badge v-if="mode && mode !== 'normal'" variant="outline">
      {{ t(`trainingStatus.week.modes.${mode}`) }}
    </Badge>
  </div>

  <div v-if="goalLine" class="flex flex-col gap-0.5">
    <RouterLink
      v-if="opensRace"
      :to="{ name: 'training-status-planning' }"
      :aria-label="t('trainingStatus.raceGoal.openWeeks', { line: goalLine })"
      class="flex min-h-11 items-center gap-2 rounded-md text-item-title focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/30"
    >
      <Flag class="size-4 shrink-0 text-goal" aria-hidden="true" />
      {{ goalLine }}
      <ChevronRight class="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
    </RouterLink>
    <span v-else class="flex items-center gap-2 text-item-title">
      <Flag class="size-4 shrink-0 text-goal" aria-hidden="true" />
      {{ goalLine }}
    </span>
    <span v-if="predicted" class="text-body tabular-nums">{{ predicted }}</span>
  </div>

  <CardStack screen="week">
    <template #figures>
      <Card v-if="heads" data-card-key="figures" :class="['flex flex-col gap-4', LIFTED_LOOK]">
        <!-- Both figures share one cell, so its height and its narrowest width are the larger figure's in either view:
             the tabs go down a line when that figure does not fit beside them, and nothing moves on a switch. -->
        <div class="flex flex-wrap items-start justify-between gap-3">
          <div class="grid flex-1">
            <div
              v-for="head in heads"
              :key="head.shown"
              class="col-start-1 row-start-1 flex flex-col gap-0.5"
              :class="{ invisible: head.shown !== metric }"
            >
              <span
                class="text-display font-medium leading-none tabular-nums whitespace-nowrap text-foreground"
              >
                {{ head.value }}
              </span>
              <span class="text-body">{{ head.hint }}</span>
            </div>
          </div>
          <Tabs v-model="metricTab" class="ml-auto shrink-0">
            <TabsList>
              <TabsTrigger value="km">{{ t('trainingStatus.week.km') }}</TabsTrigger>
              <TabsTrigger value="load">{{ t('trainingStatus.week.load') }}</TabsTrigger>
            </TabsList>
          </Tabs>
        </div>

        <template v-if="figured">
          <WeekChart :days="week.days" :metric="metric" :label="t(CHART[figured.kind][metric])" />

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
              v-if="week.days.some((d) => dayTone(d) === 'race')"
              class="flex items-center gap-1.5"
            >
              <span class="size-3 rounded-sm bg-goal" aria-hidden="true" />
              {{ t('trainingStatus.week.legend.race') }}
            </li>
          </ul>
        </template>
      </Card>
    </template>

    <template #review>
      <Card
        v-if="review"
        data-card-key="review"
        padding="none"
        :class="['overflow-hidden', LIFTED_LOOK]"
      >
        <table class="w-full text-body">
          <thead>
            <tr class="border-b border-border text-caption">
              <td class="px-4 py-2" />
              <th scope="col" class="px-3 py-2 text-end align-bottom font-medium">
                {{ t('trainingStatus.week.review.run') }}
              </th>
              <th scope="col" class="px-4 py-2 text-end align-bottom font-medium">
                {{ t('trainingStatus.week.review.planned') }}
              </th>
            </tr>
          </thead>
          <tbody class="divide-y divide-border">
            <tr v-for="r in review" :key="r.label">
              <th scope="row" class="px-4 py-2 text-start font-normal">{{ r.label }}</th>
              <td class="px-3 py-2 text-end whitespace-nowrap tabular-nums text-foreground">
                {{ r.done }}
              </td>
              <td class="px-4 py-2 text-end whitespace-nowrap tabular-nums">{{ r.planned }}</td>
            </tr>
          </tbody>
        </table>
      </Card>
    </template>

    <template #days>
      <section data-card-key="days" :class="['flex flex-col gap-2', LIFTED_LOOK]">
        <h3 class="text-item-title">{{ t('trainingStatus.week.days') }}</h3>
        <ol
          class="flex flex-col gap-2"
          data-no-card-lift
          @pointerdown="onPointerDown($event, suggestion)"
          @touchmove="onTouchMove"
          @contextmenu="preventOnRow"
          @dragstart="preventOnRow"
          @click.capture="onClickCapture"
        >
          <li
            v-for="r in week.days.map(row)"
            :key="r.day"
            :data-day="r.day"
            class="flex flex-col rounded-card border bg-card"
            :class="[r.today ? 'border-effort' : 'border-transparent', dropTone(r.day)]"
            :data-place="lifted?.place === r.day ? '' : undefined"
            :data-hole="lifted?.from === r.day ? '' : undefined"
          >
            <!-- At the head of the day: lower, it would be under where the day is aimed at. -->
            <span
              v-if="lifted?.targets.includes(r.day)"
              data-test="place"
              aria-hidden="true"
              :class="PLACE"
              :style="{ height: lifted?.place === r.day ? liftedHeight : '0px' }"
            >
              <span :class="['block', VOID]" :style="{ height: liftedHeight }" />
            </span>
            <div
              v-if="r.empty"
              class="flex min-h-12 min-w-0 items-center gap-3 px-3 py-1 text-hint"
              data-test="day-empty"
            >
              <span
                class="shrink-0 whitespace-nowrap capitalize tabular-nums"
                data-test="day-label"
              >
                {{ r.dow }} {{ r.num }}
              </span>
              <span class="min-w-0 truncate">{{ r.title }}</span>
            </div>
            <div
              v-else
              class="flex items-center gap-1 pe-1"
              :class="r.role ? DRAGGABLE_ROW : r.link ? PRESSABLE_ROW : ''"
              :data-move-role="r.role ?? undefined"
              :data-move-from="r.role ? r.day : undefined"
            >
              <component
                :is="r.link ? RouterLink : 'div'"
                v-bind="r.link ? { to: r.link } : {}"
                class="flex min-w-0 flex-1 items-center gap-3 p-3"
              >
                <div
                  class="flex w-10 shrink-0 flex-col items-center"
                  :class="{ invisible: isLifted(r.day, r.role) }"
                  data-test="day-label"
                >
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
                  <span v-if="r.planned" class="text-body tabular-nums">{{ r.planned }}</span>
                </div>
                <WatchUpdateMark v-if="toUpdate(r.day, 'run')" />
                <DayTag v-if="r.tag" :label="r.tag" :done="r.ran" :today="r.today" />
              </component>
              <MoveMenu v-if="r.role" :suggestion="suggestion" :day="r.day" :role="r.role" />
            </div>
            <span
              v-if="isLifted(r.day, r.role)"
              data-test="hole"
              aria-hidden="true"
              :class="['flex shrink-0 items-center px-2.5', VOID]"
              :style="holeStyle"
            >
              <span class="flex w-10 shrink-0 flex-col items-center">
                <span class="text-hint capitalize">{{ r.dow }}</span>
                <span class="text-section-heading tabular-nums">{{ r.num }}</span>
              </span>
            </span>
            <template v-if="current">
              <template v-for="session in strengthOn(suggestion, r.day)" :key="session.slot">
                <StrengthRow
                  :session="session"
                  :suggestion="suggestion"
                  :to-update="toUpdate(r.day, strengthKind(session))"
                />
                <span
                  v-if="isLifted(r.day, strengthRole(session))"
                  data-test="hole"
                  aria-hidden="true"
                  :class="['block shrink-0', VOID]"
                  :style="holeStyle"
                />
              </template>
              <WatchLeftovers v-if="sends && r.day >= suggestion.day" :sends="leftovers(r.day)" />
            </template>
          </li>
        </ol>
        <p v-if="notKept" class="text-hint">{{ t('trainingStatus.week.notKept') }}</p>
      </section>
    </template>

    <template #load>
      <Card
        v-if="loadBar"
        data-card-key="load"
        padding="none"
        :class="['flex flex-col', LIFTED_LOOK]"
      >
        <!-- `MoreInfo` stays beside the link: a fold inside an <a> is invalid HTML. -->
        <RouterLink
          :to="{ name: 'training-status-load' }"
          :aria-labelledby="loadTitle"
          class="flex flex-col gap-3 rounded-card p-4 transition-colors hover:bg-accent focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/30"
        >
          <div class="flex items-baseline justify-between gap-2">
            <h3 :id="loadTitle" class="text-item-title">
              {{ t('trainingStatus.week.loadTitle') }}
            </h3>
            <span class="text-body tabular-nums">
              {{ t('trainingStatus.week.target', { target: formatNumber(target!) }) }}
            </span>
          </div>
          <div class="relative h-3.5 rounded-full bg-muted">
            <div class="absolute inset-y-0 left-0 flex w-full overflow-hidden rounded-full">
              <div class="bg-brand" :style="{ width: loadBar.done }" />
              <div class="bg-brand/40" :style="{ width: loadBar.planned }" />
            </div>
            <div
              class="absolute -inset-y-1 w-0.5 rounded-full bg-foreground"
              :style="{ left: loadBar.target }"
              aria-hidden="true"
            />
          </div>
          <p class="text-body text-foreground">{{ loadBar.line }}</p>
        </RouterLink>
        <MoreInfo
          v-if="current && text.targetWhy(suggestion.week)"
          class="px-4 pb-4"
          :label="t('trainingStatus.week.why')"
        >
          <p>{{ text.targetWhy(suggestion.week) }}</p>
          <p v-if="text.intentWhy(suggestion.week)">{{ text.intentWhy(suggestion.week) }}</p>
        </MoreInfo>
      </Card>
    </template>
  </CardStack>

  <WeekCalendarButton v-if="current" :suggestion="suggestion" />
</template>
