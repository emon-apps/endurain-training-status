<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { onBeforeRouteLeave, RouterView, useRoute, useRouter } from 'vue-router'

import TrainingStatusNav from '@/features/trainingStatus/components/TrainingStatusNav.vue'
import { useSwipe } from '@/features/trainingStatus/composables/useSwipe'
import { useTrainingStatusTabStore } from '@/features/trainingStatus/stores/trainingStatusTab'
import { TRAINING_STATUS_ZONES } from '@/features/trainingStatus/trainingStatusNav'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const tabs = useTrainingStatusTabStore()

// Kept in a store so that a shell drawn again inside the module keeps the tab.
watch(
  () => route.name,
  (name) => {
    const tab = TRAINING_STATUS_ZONES.find((zone) => zone.name === name)
    if (tab) tabs.openedFrom = tab.name
  },
  { immediate: true },
)
onBeforeRouteLeave(() => {
  tabs.openedFrom = null
})

function neighbour(direction: 'next' | 'previous') {
  const index = TRAINING_STATUS_ZONES.findIndex((zone) => zone.name === route.name)
  // A page without a tab is not in the list, and `-1 + 1` would open the first tab.
  if (index < 0) return undefined
  return TRAINING_STATUS_ZONES[index + (direction === 'next' ? 1 : -1)]
}

// Where the page stays once the finger has let go of a swipe, until the next tab replaces it.
const held = ref<number | null>(null)
// The side the next tab comes in from, while it is drawn there.
const entering = ref<'next' | 'previous' | null>(null)

// A finger that started in a field or in a `data-swipe` zone already moves something sideways there.
const swipe = useSwipe(
  (start) => start.closest('[data-swipe]') === null,
  async (direction) => {
    const tab = neighbour(direction)
    if (!tab) return
    held.value = offset.value
    try {
      // `replace`, as the weeks turn: the app's back button walks `history.back()`.
      await router.replace({ name: tab.name })
    } finally {
      held.value = null
    }
    entering.value = direction
    await nextTick()
    // Two frames: the side position must be painted once for the slide to start from it.
    requestAnimationFrame(() =>
      requestAnimationFrame(() => {
        entering.value = null
      }),
    )
  },
)

// The page follows a finger only toward a tab it can open.
const offset = computed(() => {
  const dx = swipe.offset.value
  return dx !== 0 && neighbour(dx < 0 ? 'next' : 'previous') ? dx : 0
})

const shift = computed(() => {
  if (entering.value) return entering.value === 'next' ? '100%' : '-100%'
  const px = held.value ?? offset.value
  return px ? `${px}px` : null
})
</script>

<template>
  <section class="flex flex-col gap-3">
    <div class="grid gap-3 lg:grid-cols-[16rem_minmax(0,1fr)] lg:items-start">
      <aside class="flex min-w-0 flex-col gap-3 lg:sticky lg:top-6">
        <header class="flex flex-col gap-1">
          <h1 class="text-page-title">{{ t('trainingStatus.title') }}</h1>
          <p class="hidden text-body lg:block">{{ t('trainingStatus.subtitle') }}</p>
        </header>
        <TrainingStatusNav />
      </aside>
      <!-- `pan-y pinch-zoom` leaves scroll and zoom to the browser, which cancels the pointer when it takes it. -->
      <!-- Literal: on WebView 113 the composed touch utilities computed `auto`, and no swipe got through. -->
      <!-- The margin keeps focus rings clear of the clip a sliding page needs. -->
      <div
        class="-mx-2 min-w-0 overflow-x-clip px-2 [touch-action:pan-y_pinch-zoom]"
        @pointerdown="swipe.onDown"
        @pointermove="swipe.onMove"
        @pointerup="swipe.onUp"
        @pointercancel="swipe.onCancel"
      >
        <!-- Eased only on its way back to rest; no transform at rest, where it would anchor `fixed` descendants. -->
        <div
          data-testid="tab-page"
          :class="{
            'motion-safe:transition-transform motion-safe:duration-200 motion-safe:ease-out':
              !shift,
          }"
          :style="shift ? { transform: `translateX(${shift})` } : undefined"
        >
          <RouterView />
        </div>
      </div>
    </div>
  </section>
</template>
