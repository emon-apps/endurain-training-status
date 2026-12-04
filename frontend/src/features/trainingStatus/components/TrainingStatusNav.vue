<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { RouterLink, useRoute } from 'vue-router'

import { Card } from '@/components/ui/card'
import { useMarkedTab } from '@/features/trainingStatus/composables/useMarkedTab'
import { TRAINING_STATUS_ZONES } from '@/features/trainingStatus/trainingStatusNav'

const { t } = useI18n()
const route = useRoute()
const marked = useMarkedTab()

// `page` belongs to the route shown; a page without a tab marks its tab as merely current.
function ariaCurrent(name: string): 'page' | 'true' | undefined {
  if (name === route.name) return 'page'
  return name === marked.value?.name ? 'true' : undefined
}

const ACTIVE_CLASS =
  'bg-brand-light font-medium text-brand-mid hover:bg-brand-light hover:text-brand-mid dark:bg-brand-dark-surface dark:text-brand-dark-foreground dark:hover:bg-brand-dark-surface dark:hover:text-brand-dark-foreground'
</script>

<template>
  <div class="min-w-0">
    <!-- `1fr`, not `grid-cols-5`: a tab never gets narrower than its longest word, so no label is cut inside one -->
    <nav
      class="grid grid-cols-[repeat(5,1fr)] border-b border-border lg:hidden"
      :aria-label="t('trainingStatus.nav.label')"
    >
      <!-- the lit tab keeps the weight of the others: a bolder label is wider and "Ma semaine" wraps at 360 px -->
      <RouterLink
        v-for="zone in TRAINING_STATUS_ZONES"
        :key="zone.name"
        :to="{ name: zone.name }"
        class="-mb-px flex flex-col items-center gap-1 border-b-2 px-0.5 pt-1 pb-1.5 text-center text-micro transition-colors"
        :class="
          zone.name === marked?.name
            ? 'border-primary text-foreground'
            : 'border-transparent text-muted-foreground hover:text-foreground'
        "
        :aria-current="ariaCurrent(zone.name)"
      >
        <component :is="zone.icon" class="size-5 shrink-0" aria-hidden="true" />
        <span>{{ t(zone.labelKey) }}</span>
      </RouterLink>
    </nav>

    <Card padding="none" class="hidden lg:block">
      <nav class="flex flex-col gap-1 p-3" :aria-label="t('trainingStatus.nav.label')">
        <RouterLink
          v-for="zone in TRAINING_STATUS_ZONES"
          :key="zone.name"
          :to="{ name: zone.name }"
          class="flex items-center gap-3 rounded-input px-3 py-2 text-body transition-colors hover:bg-accent hover:text-accent-foreground"
          :class="zone.name === marked?.name ? ACTIVE_CLASS : ''"
          :aria-current="ariaCurrent(zone.name)"
        >
          <component :is="zone.icon" class="size-4 shrink-0" aria-hidden="true" />
          {{ t(zone.labelKey) }}
        </RouterLink>
      </nav>
    </Card>
  </div>
</template>
