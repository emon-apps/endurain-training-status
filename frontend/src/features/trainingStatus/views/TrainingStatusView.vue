<script setup lang="ts">
import { watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { onBeforeRouteLeave, RouterView, useRoute } from 'vue-router'

import TrainingStatusNav from '@/features/trainingStatus/components/TrainingStatusNav.vue'
import { useTrainingStatusTabStore } from '@/features/trainingStatus/stores/trainingStatusTab'
import { TRAINING_STATUS_ZONES } from '@/features/trainingStatus/trainingStatusNav'

const { t } = useI18n()
const route = useRoute()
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
      <RouterView />
    </div>
  </section>
</template>
