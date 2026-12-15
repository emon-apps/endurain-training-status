<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink, useRoute } from 'vue-router'
import { ChevronDown, ChevronRight, CloudOff, Flag } from '@lucide/vue'

import type { GoalKind, GoalPhase, PlanningWeek } from '@/features/trainingStatus/types'

import { Card } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import PlanningChart from '@/features/trainingStatus/components/PlanningChart.vue'
import PlanningSessions from '@/features/trainingStatus/components/PlanningSessions.vue'
import StatusGate from '@/features/trainingStatus/components/StatusGate.vue'
import {
  useGoalQuery,
  useTrainingStatusQuery,
} from '@/features/trainingStatus/composables/useTrainingStatus'
import { useSuggestionText } from '@/features/trainingStatus/composables/useSuggestionText'
import { formatDay, formatNumber } from '@/features/trainingStatus/utils/format'
import { currentGoal } from '@/features/trainingStatus/utils/goal'
import {
  type PlanningMetric,
  type PlanningSegment,
  isNamedPhase,
  planningSegments,
  planningWeekIndex,
  segmentAt,
  segmentLongRun,
  segmentRange,
  segmentSessionDays,
} from '@/features/trainingStatus/utils/planning'
import { addDays, shownWeek, weeksAhead } from '@/features/trainingStatus/utils/weeks'

const { t, locale } = useI18n()
const text = useSuggestionText()
const route = useRoute()
const query = useTrainingStatusQuery()
const goalQuery = useGoalQuery()

const status = computed(() => query.data.value)
const suggestion = computed(() => status.value?.suggestion ?? null)
// Absent from a status kept from before the plan was served; null without a suggestion.
const planning = computed(() => status.value?.planning)
const weeks = computed(() => planning.value?.weeks ?? [])
const current = computed(() => suggestion.value?.week.start ?? '')

const metric = ref<PlanningMetric>('km')
const metricTab = computed<string>({
  get: () => metric.value,
  set: (value) => {
    if (value === 'km' || value === 'load') metric.value = value
  },
})

// The race of the plan; while the level is unknown the plan has none, and the race the athlete declared stands.
const race = computed<{ kind: GoalKind; distance_m?: number | null; day: string } | null>(() => {
  const s = suggestion.value
  if (!s) return null
  if (s.goal && s.goal.phase !== 'after') return s.goal
  const declared = currentGoal(goalQuery.data.value, s.day, s.goal)
  if (!declared?.kind || !declared.day) return null
  return { kind: declared.kind, distance_m: declared.distance_m, day: declared.day }
})
const raceName = computed(() =>
  race.value ? text.race(race.value.kind, race.value.distance_m) : null,
)
const title = computed(() =>
  race.value
    ? t('trainingStatus.raceGoal.line', {
        race: raceName.value,
        day: formatDay(race.value.day, locale.value),
      })
    : t('trainingStatus.planning.upkeep'),
)

const line = computed(() => {
  const s = suggestion.value
  if (!s) return null
  const pause = status.value?.pause
  if (pause) {
    return t('trainingStatus.today.pause.since', { day: formatDay(pause.first_day, locale.value) })
  }
  const days = s.goal && s.goal.phase !== 'after' ? s.goal.days_left : 0
  const countdown = t('trainingStatus.raceGoal.countdown', { days: formatNumber(days) }, days)
  return [days > 0 ? countdown : null, text.block(s.week, s.goal)].filter(Boolean).join(' · ')
})

const segments = computed(() => planningSegments(weeks.value, current.value))

// The lead-in is named by the run it lengthens: its phase in full would not fit under its weeks.
function phaseName(phase: GoalPhase): string {
  return phase === 'lead'
    ? t('trainingStatus.week.legend.long')
    : text.capital(t(`trainingStatus.raceGoal.phases.${phase}`))
}

// `race` carries no name: a week holding a race takes the name of the race aimed at now only if it holds its day.
function holdsRaceDay(week: PlanningWeek | undefined): boolean {
  const day = race.value?.day
  return !!week && !!day && week.start_date <= day && day < addDays(week.start_date, 7)
}

function segmentName(segment: PlanningSegment): string {
  if (segment.kind === 'race') {
    const named = holdsRaceDay(weeks.value[segment.first]) ? raceName.value : null
    return named ?? phaseName('race')
  }
  if (segment.kind === 'general') return phaseName('general')
  if (segment.kind === 'phase' && segment.phase) return phaseName(segment.phase)
  return text.capital(t(`trainingStatus.today.week.blocks.${segment.block}`))
}
const names = computed(() => segments.value.map(segmentName))

const selected = ref(0)
watch(
  [() => route.query.week, () => weeks.value.map((w) => w.start_date).join(), current],
  () => {
    selected.value = planningWeekIndex(route.query.week, weeks.value, current.value)
  },
  { immediate: true },
)
const week = computed<PlanningWeek | undefined>(() => weeks.value[selected.value])

const caption = computed(() => {
  const w = week.value
  if (!w) return ''
  if (w.start_date === current.value) return t('trainingStatus.week.relative.current')
  return t('trainingStatus.planning.dates', {
    start: formatDay(w.start_date, locale.value),
    end: formatDay(addDays(w.start_date, 6), locale.value),
  })
})

// Before this week what was run, this week what was run of what is planned, after it what is planned.
const figure = computed<{ value: string; hint: string } | null>(() => {
  const w = week.value
  if (!w) return null
  if (w.is_paused) return { value: t('trainingStatus.today.titles.pause'), hint: '' }
  const km = metric.value === 'km'
  const planned = km ? w.planned_km : w.planned_load
  const done = km ? w.done_km : w.done_load
  const bare = (v: number) => (km ? text.kmFigure(v) : formatNumber(v))
  const full = (v: number) => (km ? text.km(v) : formatNumber(v))
  if (w.start_date > current.value) {
    if (planned == null) return null
    const hint = t(km ? 'trainingStatus.week.kmAhead' : 'trainingStatus.week.loadAhead')
    return { value: full(planned), hint }
  }
  if (w.start_date === current.value && planned != null) {
    return {
      value: bare(done ?? 0),
      hint: t('trainingStatus.planning.of', { planned: full(planned) }),
    }
  }
  return { value: full(done ?? 0), hint: '' }
})

const weekBlock = computed(() => {
  const w = week.value
  if (!w) return null
  if (w.race || w.phase === 'race') return holdsRaceDay(w) ? title.value : phaseName('race')
  return isNamedPhase(w.phase) ? phaseName(w.phase) : text.block(w)
})

// My week opens a week behind, this one and the weeks ahead the suggestion carries: on any other it shows this one.
const weekLink = computed(() => {
  const start = week.value?.start_date
  const s = suggestion.value
  if (!start || !s || shownWeek(start, current.value, weeksAhead(s)) !== start) return null
  return { name: 'training-status-week', query: { week: start } }
})

const facts = computed(() => {
  const p = suggestion.value?.goal?.preparation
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

function dates(first: string, last: string): string {
  return t('trainingStatus.planning.dates', {
    start: formatDay(first, locale.value),
    end: formatDay(addDays(last, 6), locale.value),
  })
}

// One figure when the lowest and the highest week write alike.
function perWeek(range: { low: number; high: number }): string {
  const km = metric.value === 'km'
  const figure = (v: number) => (km ? text.kmFigure(v) : formatNumber(v))
  const low = figure(range.low)
  const high = km ? text.km(range.high) : figure(range.high)
  const alike = low === figure(range.high)
  const span = alike ? high : t('trainingStatus.predictions.range', { low, high })
  const key = km ? 'trainingStatus.planning.perWeek' : 'trainingStatus.planning.loadPerWeek'
  return t(key, { range: span })
}

function raceLine(w: PlanningWeek): { name: string; day: string } {
  const day = race.value?.day
  if (day && holdsRaceDay(w)) return { name: raceName.value!, day: formatDay(day, locale.value) }
  return { name: phaseName('race'), day: dates(w.start_date, w.start_date) }
}

const nowWeek = computed(() => weeks.value.findIndex((w) => w.start_date === current.value))
const nowSegment = computed(() => segmentAt(segments.value, nowWeek.value))

// The block under way and the one before list their sessions; an older one once opened, a later one none.
const opened = ref(new Set<number>())
function toggle(first: number) {
  const next = new Set(opened.value)
  if (!next.delete(first)) next.add(first)
  opened.value = next
}

const rows = computed(() =>
  segments.value.map((segment, i) => {
    const all = weeks.value.slice(segment.first, segment.first + segment.count)
    const range = segmentRange(weeks.value, segment, metric.value, current.value)
    const long = segmentLongRun(weeks.value, segment)
    const longRun = long == null ? null : t('trainingStatus.planning.long', { km: text.km(long) })
    const raceWeek = all.find((w) => w.race || w.phase === 'race')
    const sessions = segmentSessionDays(weeks.value, segment, current.value)
    const folded = !!sessions && i < nowSegment.value - 1
    return {
      key: segment.first,
      name: names.value[i],
      isRace: segment.kind === 'race',
      current: i === nowSegment.value,
      dates: dates(all[0]!.start_date, all[all.length - 1]!.start_date),
      figures: [range && perWeek(range), longRun].filter(Boolean).join(' · '),
      race: segment.kind !== 'race' && raceWeek ? raceLine(raceWeek) : null,
      sessions,
      folded,
      shown: !!sessions && (!folded || opened.value.has(segment.first)),
    }
  }),
)

const valueText = computed(() =>
  [caption.value, figure.value?.value, figure.value?.hint].filter(Boolean).join(', '),
)
</script>

<template>
  <StatusGate :title="t('trainingStatus.nav.planning')">
    <template v-if="suggestion">
      <div data-test="planning-head" class="flex flex-col gap-0.5">
        <p class="text-section-heading">{{ title }}</p>
        <p v-if="line" class="text-body">{{ line }}</p>
      </div>

      <EmptyState v-if="planning === undefined" :title="t('trainingStatus.planning.offline')">
        <template #icon>
          <CloudOff class="size-8" aria-hidden="true" />
        </template>
      </EmptyState>

      <Card v-else-if="week" data-test="planning-week" class="flex flex-col gap-3">
        <div class="flex items-start justify-between gap-2">
          <div class="flex min-w-0 flex-col gap-1">
            <span class="text-caption">{{ caption }}</span>
            <p class="flex flex-wrap items-baseline gap-x-1.5">
              <span
                data-test="planning-figure"
                class="text-metric font-medium text-foreground tabular-nums"
              >
                {{ figure?.value }}
              </span>
              <span v-if="figure?.hint" class="text-body">{{ figure.hint }}</span>
            </p>
          </div>
          <Tabs v-model="metricTab" class="shrink-0">
            <TabsList>
              <TabsTrigger value="km">{{ t('trainingStatus.week.km') }}</TabsTrigger>
              <TabsTrigger value="load">{{ t('trainingStatus.week.load') }}</TabsTrigger>
            </TabsList>
          </Tabs>
        </div>
        <RouterLink
          v-if="weekBlock && weekLink"
          :to="weekLink"
          data-test="planning-block"
          class="flex min-h-11 items-center gap-2 rounded-md text-body text-foreground focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/30"
        >
          <span class="min-w-0 flex-1">{{ weekBlock }}</span>
          <ChevronRight class="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
        </RouterLink>
        <p v-else-if="weekBlock" data-test="planning-block" class="text-body">{{ weekBlock }}</p>

        <PlanningChart
          v-model:selected="selected"
          :weeks="weeks"
          :metric="metric"
          :current="current"
          :segments="segments"
          :names="names"
          :label="t('trainingStatus.nav.week')"
          :value-text="valueText"
        />
      </Card>

      <Card v-if="week" data-test="planning-blocks" class="flex flex-col gap-3">
        <h3 class="text-card-heading">{{ t('trainingStatus.planning.blocks') }}</h3>

        <!-- The figure first: labels that wrap apart would leave the three figures on three heights. -->
        <dl v-if="facts.length" class="grid grid-cols-3 gap-3">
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

        <ul class="flex flex-col divide-y divide-border border-t border-border">
          <li
            v-for="row in rows"
            :key="row.key"
            data-test="planning-row"
            class="flex flex-col gap-1 py-3"
            :aria-current="row.current ? 'true' : undefined"
          >
            <component
              :is="row.folded ? 'button' : 'div'"
              :type="row.folded ? 'button' : undefined"
              :aria-expanded="row.folded ? String(opened.has(row.key)) : undefined"
              :data-test="row.folded ? 'row-toggle' : undefined"
              class="flex min-h-11 w-full items-center gap-2 rounded-md text-start focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/30"
              @click="row.folded && toggle(row.key)"
            >
              <span
                data-test="row-name"
                class="flex min-w-0 flex-1 items-center gap-1.5 text-item-title text-foreground"
                :class="{ 'font-medium': row.current }"
              >
                <Flag v-if="row.isRace" class="size-4 shrink-0 text-goal" aria-hidden="true" />
                {{ row.name }}
              </span>
              <span data-test="row-dates" class="shrink-0 text-caption tabular-nums">
                {{ row.dates }}
              </span>
              <ChevronDown
                v-if="row.folded"
                class="size-4 shrink-0 self-center text-muted-foreground transition-transform"
                :class="{ 'rotate-180': opened.has(row.key) }"
                aria-hidden="true"
              />
            </component>
            <p v-if="row.figures" data-test="row-figures" class="text-body tabular-nums">
              {{ row.figures }}
            </p>
            <p
              v-if="row.race"
              data-test="planning-race"
              class="flex items-baseline gap-2 text-item-title text-foreground"
            >
              <Flag class="size-4 shrink-0 self-center text-goal" aria-hidden="true" />
              <span class="min-w-0 flex-1">{{ row.race.name }}</span>
              <span class="shrink-0 text-caption tabular-nums">{{ row.race.day }}</span>
            </p>
            <PlanningSessions
              v-if="row.sessions && row.shown"
              :start="row.sessions.start"
              :end="row.sessions.end"
            />
          </li>
        </ul>
      </Card>
    </template>
  </StatusGate>
</template>
