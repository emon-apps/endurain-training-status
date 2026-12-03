<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { ChevronLeft, ChevronRight, CloudOff } from '@lucide/vue'

import type { Suggestion } from '@/features/trainingStatus/types'

import { Button } from '@/components/ui/button'
import { EmptyState } from '@/components/ui/empty-state'
import { ErrorState } from '@/components/ui/error-state'
import { Skeleton } from '@/components/ui/skeleton'
import { usePastWeekQuery } from '@/features/trainingStatus/composables/useTrainingStatus'
import { formatDay } from '@/features/trainingStatus/utils/format'
import {
  type SwipeTrace,
  startsInField,
  swipeDirection,
} from '@/features/trainingStatus/utils/swipe'
import { type WeekModel, weekAhead, weekFromPast } from '@/features/trainingStatus/utils/suggestion'
import {
  addDays,
  nextWeek,
  previousWeek,
  shownWeek,
  weeksAhead,
} from '@/features/trainingStatus/utils/weeks'
import { isProblem, isUnreachable } from '@/services/problems'

const props = defineProps<{ suggestion: Suggestion }>()

const { t, locale } = useI18n()
const route = useRoute()
const router = useRouter()

const current = computed(() => props.suggestion.week.start)
const ahead = computed(() => weeksAhead(props.suggestion))
const shown = computed(() => shownWeek(route.query.week, current.value, ahead.value))
const query = usePastWeekQuery(() => (shown.value < current.value ? shown.value : null))
// A week the server answered 404 for: the account has nothing up to it.
const missing = ref<string | null>(null)

const previous = computed(() =>
  previousWeek(shown.value, current.value, query.data.value, missing.value),
)
const next = computed(() => nextWeek(shown.value, current.value, ahead.value))
// Any week but this one, once it can be read; this one is the default slot's, in full.
const other = computed<WeekModel | null>(() => {
  if (shown.value < current.value) return query.data.value ? weekFromPast(query.data.value) : null
  return shown.value > current.value ? weekAhead(props.suggestion, shown.value) : null
})
const range = computed(() =>
  t('trainingStatus.week.range', {
    start: formatDay(shown.value, locale.value),
    end: formatDay(addDays(shown.value, 6), locale.value),
  }),
)

function go(week: string | null) {
  // `replace`, never `push`: the app's back button walks `history.back()` (`mobile/web/src/native/index.ts`), and
  // every week pushed would take one more press before it leaves the screen.
  void router.replace({
    query: { ...route.query, week: week === null || week === current.value ? undefined : week },
  })
}

let trace: (SwipeTrace & { id: number }) | null = null

// Listened to on `window`: the second finger of a pinch may land outside the week.
function onOtherDown(e: PointerEvent) {
  if (trace && e.pointerId !== trace.id) trace.pointers += 1
}

function stop() {
  trace = null
  window.removeEventListener('pointerdown', onOtherDown, true)
}

// A mouse or a stylus selects text, and a drag in a field moves its caret: the swipe is a finger's, elsewhere.
function onDown(e: PointerEvent) {
  if (e.pointerType !== 'touch' || !e.isPrimary || startsInField(e.target)) return
  stop()
  trace = {
    id: e.pointerId,
    points: [{ x: e.clientX, y: e.clientY }],
    width: window.innerWidth,
    pointers: 1,
  }
  window.addEventListener('pointerdown', onOtherDown, true)
}

function onMove(e: PointerEvent) {
  if (trace?.id === e.pointerId) trace.points.push({ x: e.clientX, y: e.clientY })
}

function onUp(e: PointerEvent) {
  if (trace?.id !== e.pointerId) return
  // A row lifted by this pointer still carries `data-lifted` here: its drag ends on `window`, after us.
  if (e.target instanceof Element && e.target.closest('[data-lifted]')) return stop()
  trace.points.push({ x: e.clientX, y: e.clientY })
  const direction = swipeDirection(trace)
  stop()
  const week = direction === 'next' ? next.value : direction ? previous.value : null
  // `go(null)` means this week: at either end a swipe does nothing, as the disabled arrow.
  if (week !== null) go(week)
}

// The browser took the finger, to scroll or to zoom: no pointerup follows.
function onCancel(e: PointerEvent) {
  if (trace?.id === e.pointerId) stop()
}

onBeforeUnmount(stop)

// An address naming a week that cannot be shown loses it, as any turn of the week does.
watch(
  () => route.query.week !== undefined && shown.value === current.value,
  (unusable) => {
    if (unusable) go(null)
  },
  { immediate: true },
)

watch(query.error, (error) => {
  if (!isProblem(error, 'not-found')) return
  missing.value = shown.value
  go(null)
})
</script>

<template>
  <div
    class="flex min-w-0 [touch-action:pan-y_pinch-zoom] flex-col gap-3"
    @pointerdown="onDown"
    @pointermove="onMove"
    @pointerup="onUp"
    @pointercancel="onCancel"
  >
    <!-- `pan-y pinch-zoom` leaves scroll and zoom to the browser, which cancels the pointer when it takes it. -->
    <!-- Literal: on WebView 113 the composed touch utilities computed `auto`, and no swipe got through. -->
    <!-- Arrows hold both ends: a button showing beside one would slide it under a quick tap. -->
    <nav class="flex items-start gap-1" :aria-label="t('trainingStatus.week.pager')">
      <Button
        variant="ghost"
        size="icon"
        class="size-12 shrink-0"
        :aria-label="t('trainingStatus.week.previous')"
        :disabled="previous === null"
        @click="go(previous)"
      >
        <ChevronLeft class="size-5" aria-hidden="true" />
      </Button>
      <div class="flex min-w-0 flex-1 flex-col items-center">
        <span class="flex min-h-12 items-center text-center text-body">{{ range }}</span>
        <Button v-if="shown !== current" variant="link" class="h-12" @click="go(null)">
          {{ t('trainingStatus.week.thisWeek') }}
        </Button>
      </div>
      <Button
        variant="ghost"
        size="icon"
        class="size-12 shrink-0"
        :aria-label="t('trainingStatus.week.next')"
        :disabled="next === null"
        @click="go(next)"
      >
        <ChevronRight class="size-5" aria-hidden="true" />
      </Button>
    </nav>

    <slot v-if="shown === current" />
    <slot v-else-if="other" name="other" :week="other" />
    <template v-else-if="shown < current">
      <div v-if="query.isPending.value" class="flex flex-col gap-3" aria-busy="true">
        <Skeleton class="h-28 w-full" />
        <Skeleton class="h-64 w-full" />
      </div>
      <EmptyState
        v-else-if="query.isError.value && isUnreachable(query.error.value)"
        :title="t('trainingStatus.week.pastOffline')"
      >
        <template #icon>
          <CloudOff class="size-8" aria-hidden="true" />
        </template>
        <template #action>
          <Button variant="outline" @click="query.refetch()">
            {{ t('trainingStatus.error.retry') }}
          </Button>
        </template>
      </EmptyState>
      <ErrorState
        v-else-if="query.isError.value && !isProblem(query.error.value, 'not-found')"
        :title="t('trainingStatus.week.pastError')"
        @retry="query.refetch()"
      >
        <template #action="{ retry }">
          <Button variant="outline" @click="retry">{{ t('trainingStatus.error.retry') }}</Button>
        </template>
      </ErrorState>
    </template>
  </div>
</template>
