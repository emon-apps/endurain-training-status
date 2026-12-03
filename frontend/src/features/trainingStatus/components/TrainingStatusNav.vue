<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink, useRoute } from 'vue-router'
import { Check, ChevronDown, Menu } from '@lucide/vue'

import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import {
  TRAINING_STATUS_ZONES,
  trainingStatusPageFor,
} from '@/features/trainingStatus/trainingStatusNav'

const { t } = useI18n()
const route = useRoute()

const currentPage = computed(() => trainingStatusPageFor(route.name))

const ACTIVE_CLASS =
  'bg-brand-light font-medium text-brand-mid hover:bg-brand-light hover:text-brand-mid dark:bg-brand-dark-surface dark:text-brand-dark-foreground dark:hover:bg-brand-dark-surface dark:hover:text-brand-dark-foreground'
</script>

<template>
  <div class="min-w-0">
    <nav class="lg:hidden" :aria-label="t('trainingStatus.nav.label')">
      <DropdownMenu>
        <DropdownMenuTrigger as-child>
          <Button variant="outline" class="w-full justify-between">
            <span class="flex min-w-0 items-center gap-2">
              <component
                :is="currentPage?.icon ?? Menu"
                class="size-4 shrink-0"
                aria-hidden="true"
              />
              <span class="truncate">
                {{ currentPage ? t(currentPage.labelKey) : t('trainingStatus.nav.label') }}
              </span>
            </span>
            <ChevronDown class="size-4 shrink-0 opacity-60" aria-hidden="true" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" class="w-56">
          <DropdownMenuItem v-for="zone in TRAINING_STATUS_ZONES" :key="zone.name" as-child>
            <RouterLink
              :to="{ name: zone.name }"
              :aria-current="zone.name === currentPage?.name ? 'page' : undefined"
            >
              <component :is="zone.icon" class="size-4 shrink-0" aria-hidden="true" />
              <span class="truncate">{{ t(zone.labelKey) }}</span>
              <Check
                v-if="zone.name === currentPage?.name"
                class="ml-auto size-4 shrink-0"
                aria-hidden="true"
              />
            </RouterLink>
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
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
