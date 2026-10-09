<script setup lang="ts">
import { nextTick, onMounted, useTemplateRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink, useRoute } from 'vue-router'

import { Card } from '@/components/ui/card'
import { TRAINING_STATUS_ZONES } from '@/features/trainingStatus/trainingStatusNav'

const { t } = useI18n()
const route = useRoute()
const row = useTemplateRef<HTMLElement>('row')

// On a phone the row scrolls sideways: the current page must not sit off screen.
async function showActive(): Promise<void> {
  await nextTick()
  row.value
    ?.querySelector('[aria-current="page"]')
    ?.scrollIntoView({ inline: 'center', block: 'nearest' })
}
onMounted(showActive)
watch(() => route.name, showActive)

const ACTIVE_CLASS =
  'bg-brand-light font-medium text-brand-mid hover:bg-brand-light hover:text-brand-mid dark:bg-brand-dark-surface dark:text-brand-dark-foreground dark:hover:bg-brand-dark-surface dark:hover:text-brand-dark-foreground'
</script>

<template>
  <div class="min-w-0">
    <!-- Small screens: every section stays visible in one scrollable row. -->
    <nav
      ref="row"
      class="-mx-1 flex gap-1.5 overflow-x-auto px-1 pb-1 lg:hidden"
      :aria-label="t('trainingStatus.nav.label')"
    >
      <RouterLink
        v-for="zone in TRAINING_STATUS_ZONES"
        :key="zone.name"
        :to="{ name: zone.name }"
        class="flex shrink-0 items-center gap-1.5 rounded-full border px-3 py-1.5 text-caption whitespace-nowrap transition-colors"
        :class="
          zone.name === route.name
            ? `border-transparent ${ACTIVE_CLASS}`
            : 'border-border text-foreground hover:bg-accent'
        "
        :aria-current="zone.name === route.name ? 'page' : undefined"
      >
        <component :is="zone.icon" class="size-3.5 shrink-0" aria-hidden="true" />
        {{ t(zone.labelKey) }}
      </RouterLink>
    </nav>

    <Card padding="none" class="hidden lg:block">
      <nav class="flex flex-col gap-1 p-3" :aria-label="t('trainingStatus.nav.label')">
        <RouterLink
          v-for="zone in TRAINING_STATUS_ZONES"
          :key="zone.name"
          :to="{ name: zone.name }"
          class="flex items-center gap-3 rounded-input px-3 py-2 text-body transition-colors hover:bg-accent hover:text-accent-foreground"
          :class="zone.name === route.name ? ACTIVE_CLASS : ''"
          :aria-current="zone.name === route.name ? 'page' : undefined"
        >
          <component :is="zone.icon" class="size-4 shrink-0" aria-hidden="true" />
          {{ t(zone.labelKey) }}
        </RouterLink>
      </nav>
    </Card>
  </div>
</template>
