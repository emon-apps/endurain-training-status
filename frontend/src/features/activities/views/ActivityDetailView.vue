<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'
import { RouterLink, useRoute } from 'vue-router'
import { ArrowLeft } from '@lucide/vue'

import type { ActivityOwner, HrZoneBucket } from '@/features/activities/types'
import type { StreamChart, StreamStat, TimeSpan } from '@/features/activities/utils/streams'

import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { ErrorState } from '@/components/ui/error-state'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useUnitFormat } from '@/composables/useUnitFormat'
import { useCurrentUser } from '@/features/auth/composables/useCurrentUser'
import ActivityDetailHeader from '@/features/activities/components/ActivityDetailHeader.vue'
import ActivityGallery from '@/features/activities/components/ActivityGallery.vue'
import ActivityGearCard from '@/features/activities/components/ActivityGearCard.vue'
import ActivityHrZones from '@/features/activities/components/ActivityHrZones.vue'
import ActivityLapsTable from '@/features/activities/components/ActivityLapsTable.vue'
import ActivityMetricsGrid from '@/features/activities/components/ActivityMetricsGrid.vue'
import ActivityPrivacyAlerts from '@/features/activities/components/ActivityPrivacyAlerts.vue'
import ActivityStreamChart from '@/features/activities/components/ActivityStreamChart.vue'
import ActivityTrackLockCard from '@/features/activities/components/ActivityTrackLockCard.vue'
import ActivityTrackLockDialog from '@/features/activities/components/ActivityTrackLockDialog.vue'
import ActivityWorkoutSets from '@/features/activities/components/ActivityWorkoutSets.vue'
import {
  useActivityExerciseTitlesQuery,
  useActivityLapsQuery,
  useActivityOwnerQuery,
  useActivityQuery,
  useActivitySetsQuery,
  useActivityStreamsQuery,
  useActivityWorkoutStepsQuery,
  useDisplayUnits,
} from '@/features/activities/composables/useActivityDetail'
import {
  useTrackLockEligibilityQuery,
  useTrackLockQuery,
} from '@/features/activities/composables/useActivityTrack'
import {
  buildMetricVisibility,
  canViewField,
  isActivityOwner,
  streamMetricVisibility,
} from '@/features/activities/utils/privacy'
import { activityTypeIsRunning } from '@/features/activities/utils/activityType'
import { extractHrZones } from '@/features/activities/utils/hrZones'
import { labelFastLaps } from '@/features/activities/utils/laps'
import {
  buildSpanStats,
  buildStreamCharts,
  extractTrackPoints,
  firstSampleTime,
  lapSpan,
} from '@/features/activities/utils/streams'
import { lapsOnTrack, streamsOnTrack } from '@/features/activities/utils/trackLock'
import { useActivityDetailQuery } from '@/features/trainingStatus/composables/useTrainingStatus'
import { fetchLapLabels } from '@/features/trainingStatus/services/trainingStatus'
import { queryKeys } from '@/services/queryKeys'
import { isUuid } from '@/utils/validation'

const route = useRoute()
const { t } = useI18n()
const { unitLabel } = useUnitFormat()
const { data: currentUser } = useCurrentUser()
const units = useDisplayUnits()

const activityId = computed(() => {
  const raw = route.params.id
  return typeof raw === 'string' && isUuid(raw) ? raw.toLowerCase() : null
})

// `isLoading` (not `isPending`) so a malformed id, whose query never runs, shows not-found instead of the skeleton.
const { data: activity, isLoading, isError, refetch } = useActivityQuery(activityId)

const activityLoaded = computed(() => !!activity.value)
const { data: recordedStreams } = useActivityStreamsQuery(activityId, activityLoaded)
const { data: recordedLaps } = useActivityLapsQuery(activityId, activityLoaded)

const currentUserId = computed(() => currentUser.value?.id ?? null)

// Only the owner manages gear; non-owners (incl. public viewers) never see the
// gear card.
const isOwner = computed(
  () => !!activity.value && isActivityOwner(activity.value, currentUserId.value),
)

// A run on an athletics track, locked on its lane by the owner: shown on the lane unless they ask for the GPS.
const isOwnRun = computed(
  () => isOwner.value && !!activity.value && activityTypeIsRunning(activity.value.activityType),
)
const { data: trackLock } = useTrackLockQuery(activityId, isOwnRun)
const showOnTrack = ref(true)
const lockingTrack = ref(false)
const shownLock = computed(() => (showOnTrack.value ? (trackLock.value ?? null) : null))
const streams = computed(() =>
  shownLock.value && recordedStreams.value
    ? streamsOnTrack(recordedStreams.value, shownLock.value, activity.value?.startTime ?? null)
    : recordedStreams.value,
)
const laps = computed(() =>
  shownLock.value && recordedLaps.value
    ? lapsOnTrack(recordedLaps.value, shownLock.value)
    : recordedLaps.value,
)

// Runs without a programmed workout: the laps run fast for the level of that day.
const lapLabels = useQuery({
  queryKey: computed(() => queryKeys.trainingStatus.laps(activityId.value ?? '')),
  queryFn: ({ signal }) => fetchLapLabels(activityId.value ?? '', signal),
  enabled: computed(
    () =>
      isOwner.value &&
      !!activity.value &&
      activityTypeIsRunning(activity.value.activityType) &&
      (laps.value?.length ?? 0) > 1 &&
      !laps.value?.some((lap) => lap.intensity !== null),
  ),
  retry: false,
  staleTime: 5 * 60_000,
})
// Same id and query key as the analysis page, which then opens from the cache.
const { data: analysis } = useActivityDetailQuery(
  computed(() => activityId.value ?? ''),
  () => isOwner.value && activityId.value !== null,
)

const shownLaps = computed(() =>
  labelFastLaps(
    laps.value ?? [],
    (lapLabels.data.value?.laps ?? []).filter((lap) => lap.fast).map((lap) => lap.lap_id),
  ),
)
const fastPace = computed(() => lapLabels.data.value?.fast_pace ?? null)

const ownerQuery = useActivityOwnerQuery(activity)
const owner = computed<ActivityOwner | null>(() => {
  if (!activity.value) {
    return null
  }
  // Self: build the identity from the cached current user.
  if (currentUser.value && isActivityOwner(activity.value, currentUserId.value)) {
    return {
      name: currentUser.value.name,
      username: currentUser.value.username,
      avatarUrl: currentUser.value.avatarUrl,
    }
  }
  // Other viewers (authenticated or public): the fetched owner, or null when
  // the "show user info on public links" setting withholds it.
  return ownerQuery.data.value ?? null
})

const metricVisibility = computed(() =>
  activity.value ? buildMetricVisibility(activity.value, currentUserId.value) : null,
)

const trackPoints = computed(() => extractTrackPoints(streams.value ?? []))
const mayLockTrack = computed(
  () =>
    isOwnRun.value &&
    trackLock.value === null &&
    extractTrackPoints(recordedStreams.value ?? []).length > 0,
)
const { data: trackLockEligibility } = useTrackLockEligibilityQuery(activityId, mayLockTrack)
// `mayLockTrack` stays in: a disabled query keeps the answer read before the lock was set.
const canLockTrack = computed(
  () => mayLockTrack.value && trackLockEligibility.value?.eligible === true,
)
const showMap = computed(
  () =>
    !!activity.value &&
    canViewField(activity.value, 'hideMap', currentUserId.value) &&
    trackPoints.value.length > 0,
)

const streamCharts = computed(() => {
  if (!activity.value) {
    return []
  }
  return buildStreamCharts(
    streams.value ?? [],
    activity.value,
    units.value,
    unitLabel,
    streamMetricVisibility(activity.value, currentUserId.value),
  )
})

const showLaps = computed(
  () =>
    !!activity.value &&
    canViewField(activity.value, 'hideLaps', currentUserId.value) &&
    (laps.value?.length ?? 0) > 0,
)

// Workout steps/sets. Fetched for every activity (like laps/streams); the
// section self-hides when there is no data, mirroring v1 which fetches these
// regardless of activity type and lets data presence drive display.
const { data: workoutSteps } = useActivityWorkoutStepsQuery(activityId, activityLoaded)
const { data: workoutSets } = useActivitySetsQuery(activityId, activityLoaded)
const hasWorkoutData = computed(
  () => (workoutSteps.value?.length ?? 0) > 0 || (workoutSets.value?.length ?? 0) > 0,
)
// The exercise-name catalogue is only needed once we know workout data exists.
const { data: exerciseTitles } = useActivityExerciseTitlesQuery(hasWorkoutData)

const showWorkout = computed(
  () =>
    !!activity.value &&
    canViewField(activity.value, 'hideWorkoutSetsSteps', currentUserId.value) &&
    hasWorkoutData.value,
)

// Active tab when both laps and workout sets are available (v1's pill switch).
const splitsTab = ref('laps')

// HR zones live on the HR stream; gate them by the same HR visibility as the
// HR chart so a privacy-restricted viewer never sees them.
const hrZones = computed(() => extractHrZones(streams.value ?? []))
const showHrZones = computed(
  () =>
    !!activity.value &&
    canViewField(activity.value, 'hideHr', currentUserId.value) &&
    (hrZones.value?.length ?? 0) > 0,
)

// Laps pointed out by the table, shaded on every chart.
const highlightedLaps = ref<string[]>([])
const lapBands = computed<TimeSpan[]>(() => {
  const ids = new Set(highlightedLaps.value)
  const start = activity.value?.startTime ?? null
  const first = firstSampleTime(streamCharts.value)
  return shownLaps.value
    .filter((lap) => ids.has(lap.id))
    .flatMap((lap) => lapSpan(lap, start, first) ?? [])
})
// The stretch every chart is zoomed on, null for the whole activity.
const zoomSpan = ref<TimeSpan | null>(null)
watch(activityId, () => {
  zoomSpan.value = null
  highlightedLaps.value = []
})

// Figures under a chart follow what is looked at: the zoom, else the laps pointed out, else everything.
function chartStats(chart: StreamChart): { stats: StreamStat[]; scope: string | null } {
  if (activity.value && (zoomSpan.value || lapBands.value.length > 0)) {
    const spans = zoomSpan.value ? [zoomSpan.value] : lapBands.value
    const stats = buildSpanStats(chart, spans, activity.value, units.value)
    if (stats.length > 0) {
      const scope = zoomSpan.value
        ? t('activities.streams.scopeZoom')
        : t('activities.laps.summary', { count: spans.length }, spans.length)
      return { stats, scope }
    }
  }
  return { stats: chart.stats, scope: null }
}

// One chart-grid panel: either a metric chart or the HR-zones card. The HR
// zones are inserted immediately after the HR chart so they sit side by side
// in the two-column grid.
type ChartGridPanel =
  | { kind: 'chart'; key: string; chart: StreamChart }
  | { kind: 'hr-zones'; key: string; zones: HrZoneBucket[] }

const chartPanels = computed<ChartGridPanel[]>(() => {
  const panels: ChartGridPanel[] = []
  const zones = showHrZones.value ? hrZones.value : null
  let zonesInserted = false
  for (const chart of streamCharts.value) {
    panels.push({ kind: 'chart', key: chart.metric, chart })
    if (chart.metric === 'hr' && zones) {
      panels.push({ kind: 'hr-zones', key: 'hr-zones', zones })
      zonesInserted = true
    }
  }
  // HR zones present but no HR chart (unlikely) — still surface them.
  if (zones && !zonesInserted) {
    panels.push({ kind: 'hr-zones', key: 'hr-zones', zones })
  }
  return panels
})

// `data` is `null` (not `undefined`) once a fetch resolves to a missing or
// non-shareable activity; distinguish that from the still-loading state.
const notFound = computed(() => !isLoading.value && !isError.value && !activity.value)
</script>

<template>
  <div class="flex flex-col gap-3">
    <Button variant="ghost" size="sm" class="self-start" @click="$router.back()">
      <ArrowLeft class="size-4" />
      {{ t('activities.back') }}
    </Button>

    <!-- Loading: mirror the summary (athlete header + metrics), the map, the
         charts grid, and the splits table so the placeholder matches the load. -->
    <template v-if="isLoading">
      <!-- Summary: athlete header + at-a-glance metrics (one card, as loaded). -->
      <Card class="flex flex-col gap-3" aria-busy="true">
        <div class="flex items-start justify-between gap-3">
          <div class="flex min-w-0 items-center gap-3">
            <Skeleton class="size-14 shrink-0 rounded-full" />
            <div class="space-y-2">
              <Skeleton class="h-4 w-32" />
              <Skeleton class="h-5 w-40 rounded-full" />
              <Skeleton class="h-3 w-48" />
            </div>
          </div>
          <Skeleton class="size-8 shrink-0 rounded-input" />
        </div>
        <Skeleton class="h-7 w-2/3" />
        <div class="border-t border-border pt-4">
          <div class="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
            <Skeleton v-for="n in 6" :key="n" class="h-16 rounded-input" />
          </div>
        </div>
      </Card>

      <!-- Map zone: matches the gallery's height. -->
      <Skeleton class="h-72 w-full rounded-card lg:h-150" />

      <!-- Charts grid: two-column stream-chart placeholders. -->
      <div class="grid gap-3 lg:grid-cols-2" aria-busy="true">
        <Card v-for="n in 4" :key="n" class="flex min-w-0 flex-col gap-3">
          <div class="flex items-center gap-2">
            <Skeleton class="size-2.5 rounded-full" />
            <Skeleton class="h-5 w-32" />
          </div>
          <Skeleton class="h-56 w-full rounded-input" />
          <div class="flex flex-wrap gap-x-6 gap-y-2">
            <div class="space-y-1">
              <Skeleton class="h-3 w-12" />
              <Skeleton class="h-4 w-16" />
            </div>
            <div class="space-y-1">
              <Skeleton class="h-3 w-12" />
              <Skeleton class="h-4 w-16" />
            </div>
          </div>
        </Card>
      </div>

      <!-- Splits/laps table. -->
      <Card class="flex flex-col gap-3" aria-busy="true">
        <Skeleton class="h-5 w-24" />
        <div class="space-y-2">
          <Skeleton v-for="n in 4" :key="n" class="h-8 w-full" />
        </div>
      </Card>
    </template>

    <!-- Network error -->
    <ErrorState
      v-else-if="isError"
      :title="t('activities.error.title')"
      :description="t('activities.error.description')"
    >
      <template #action="{ retry }">
        <Button
          variant="outline"
          size="sm"
          @click="
            () => {
              retry()
              refetch()
            }
          "
        >
          {{ t('activities.error.retry') }}
        </Button>
      </template>
    </ErrorState>

    <!-- Not found / not shareable -->
    <Card v-else-if="notFound" class="flex flex-col items-center gap-3 py-12 text-center">
      <p class="text-item-title">{{ t('activities.notFound.title') }}</p>
      <p class="max-w-sm text-body">
        {{ t('activities.notFound.description') }}
      </p>
      <Button as-child variant="outline" size="sm">
        <RouterLink :to="{ name: 'home' }">{{ t('activities.notFound.action') }}</RouterLink>
      </Button>
    </Card>

    <!-- Content -->
    <template v-else-if="activity && metricVisibility">
      <!-- Summary: title/user + at-a-glance metrics, before the map (v1 order). -->
      <Card class="flex flex-col gap-3">
        <ActivityDetailHeader
          :activity="activity"
          :units="units"
          :current-user-id="currentUserId"
          :owner="owner"
        />
        <div class="border-t border-border pt-4">
          <ActivityMetricsGrid :activity="activity" :units="units" :visibility="metricVisibility" />
        </div>
        <div
          v-if="canLockTrack || analysis"
          class="flex flex-wrap gap-2 border-t border-border pt-3"
        >
          <Button v-if="canLockTrack" variant="outline" size="sm" @click="lockingTrack = true">
            {{ t('activities.track.open') }}
          </Button>
          <Button v-if="analysis" as-child variant="outline" size="sm">
            <RouterLink :to="{ name: 'training-status-activity', params: { id: activity.id } }">
              {{ t('activities.trainingAnalysis') }}
            </RouterLink>
          </Button>
        </div>
      </Card>

      <ActivityTrackLockCard
        v-if="trackLock"
        v-model:on-track="showOnTrack"
        :activity="activity"
        :lock="trackLock"
        :units="units"
      />
      <ActivityTrackLockDialog
        v-if="canLockTrack"
        v-model:open="lockingTrack"
        :activity="activity"
      />

      <ActivityPrivacyAlerts :activity="activity" :current-user-id="currentUserId" />

      <ActivityGallery
        :points="showMap ? trackPoints : []"
        :activity-id="activity.id"
        :is-owner="isOwner"
      />

      <ActivityGearCard v-if="isOwner" :activity="activity" />

      <div v-if="streamCharts.length > 0" class="flex min-h-8 items-center justify-between gap-3">
        <p class="text-hint">{{ t('activities.streams.zoomHint') }}</p>
        <Button v-if="zoomSpan" variant="outline" size="sm" @click="zoomSpan = null">
          {{ t('activities.streams.resetZoom') }}
        </Button>
      </div>

      <div v-if="chartPanels.length > 0" class="grid gap-3 lg:grid-cols-2">
        <template v-for="panel in chartPanels" :key="panel.key">
          <ActivityStreamChart
            v-if="panel.kind === 'chart'"
            :title="t(panel.chart.titleKey)"
            :metric="panel.chart.metric"
            v-model:zoom-span="zoomSpan"
            :render="panel.chart.render"
            :stats="chartStats(panel.chart).stats"
            :scope="chartStats(panel.chart).scope"
            :times="panel.chart.times"
            :bands="lapBands"
          />
          <Card v-else class="flex min-w-0 flex-col gap-3">
            <div class="flex items-center gap-2">
              <span class="bg-hr size-2.5 rounded-full" aria-hidden="true" />
              <h3 class="text-card-heading">{{ t('activities.hrZones.title') }}</h3>
            </div>
            <div class="flex flex-1 items-center">
              <ActivityHrZones :zones="panel.zones" class="w-full" />
            </div>
          </Card>
        </template>
      </div>

      <Card v-if="showLaps || showWorkout" class="flex flex-col gap-3">
        <!-- Both available → switch between Laps and Sets (mirrors v1's pills). -->
        <Tabs v-if="showLaps && showWorkout" v-model="splitsTab">
          <TabsList>
            <TabsTrigger value="laps">{{ t('activities.laps.title') }}</TabsTrigger>
            <TabsTrigger value="sets">{{ t('activities.workout.title') }}</TabsTrigger>
          </TabsList>
          <TabsContent value="laps">
            <ActivityLapsTable
              :laps="shownLaps"
              :activity="activity"
              :units="units"
              :fast-pace="fastPace"
              @highlight="highlightedLaps = $event"
            />
          </TabsContent>
          <TabsContent value="sets">
            <ActivityWorkoutSets
              :workout-steps="workoutSteps ?? []"
              :workout-sets="workoutSets ?? []"
              :exercise-titles="exerciseTitles ?? []"
            />
          </TabsContent>
        </Tabs>

        <!-- Only one available → a plain titled table. -->
        <template v-else-if="showLaps">
          <h2 class="text-card-heading">{{ t('activities.laps.title') }}</h2>
          <ActivityLapsTable
            :laps="shownLaps"
            :activity="activity"
            :units="units"
            :fast-pace="fastPace"
            @highlight="highlightedLaps = $event"
          />
        </template>
        <template v-else>
          <h2 class="text-card-heading">{{ t('activities.workout.title') }}</h2>
          <ActivityWorkoutSets
            :workout-steps="workoutSteps ?? []"
            :workout-sets="workoutSets ?? []"
            :exercise-titles="exerciseTitles ?? []"
          />
        </template>
      </Card>
    </template>
  </div>
</template>
