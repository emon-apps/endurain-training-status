<script setup lang="ts">
import { watch } from 'vue'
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

// A finger that started in a field or in a `data-swipe` zone already moves something sideways there.
const swipe = useSwipe(
  (start) => start.closest('[data-swipe]') === null,
  (direction) => {
    const index = TRAINING_STATUS_ZONES.findIndex((zone) => zone.name === route.name)
    // A page without a tab is not in the list, and `-1 + 1` would open the first tab.
    if (index < 0) return
    const tab = TRAINING_STATUS_ZONES[index + (direction === 'next' ? 1 : -1)]
    // `replace`, as the weeks turn: the app's back button walks `history.back()`.
    if (tab) void router.replace({ name: tab.name })
  },
)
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
      <!-- Literal, as on the week's pager. -->
      <div
        class="min-w-0 [touch-action:pan-y_pinch-zoom]"
        @pointerdown="swipe.onDown"
        @pointermove="swipe.onMove"
        @pointerup="swipe.onUp"
        @pointercancel="swipe.onCancel"
      >
        <RouterView />
      </div>
    </div>
  </section>
</template>
