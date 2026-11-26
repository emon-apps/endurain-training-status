<script setup lang="ts">
import { useT } from '~/locales'
import { computed } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { Bike, Gauge, Heart, House, Menu, type LucideIcon } from '@lucide/vue'

import { useAuthStore } from '@/features/auth/stores/auth'

interface Tab {
  name: string
  label: string
  icon: LucideIcon
  /** Route path prefixes that light this tab up. */
  match: string[]
}

const t = useT()
const auth = useAuthStore()
const route = useRoute()

const tabs = computed<Tab[]>(() => [
  { name: 'home', label: t('nav.home'), icon: House, match: ['/activit'] },
  {
    name: 'training-status',
    label: t('nav.trainingStatus'),
    icon: Gauge,
    match: ['/training-status'],
  },
  { name: 'health', label: t('nav.health'), icon: Heart, match: ['/health'] },
  { name: 'gears', label: t('nav.gear'), icon: Bike, match: ['/gear'] },
  {
    name: 'menu',
    label: t('nav.menu'),
    icon: Menu,
    match: ['/menu', '/settings', '/search', '/summary', '/user'],
  },
])

function isActive(tab: Tab): boolean {
  if (route.path === '/') return tab.name === 'home'
  return tab.match.some((prefix) => route.path.startsWith(prefix))
}
</script>

<template>
  <nav
    v-if="auth.isAuthenticated"
    class="sticky bottom-0 z-40 flex items-stretch justify-around border-t border-border bg-card pb-safe"
    :aria-label="t('nav.primary')"
  >
    <RouterLink
      v-for="tab in tabs"
      :key="tab.name"
      :to="{ name: tab.name }"
      class="flex min-h-14 min-w-0 flex-1 flex-col items-center justify-center gap-1 px-1 text-micro"
      :class="isActive(tab) ? 'text-brand dark:text-brand-dark-foreground' : 'text-muted-foreground'"
      :aria-current="isActive(tab) ? 'page' : undefined"
    >
      <span
        class="flex h-7 w-14 items-center justify-center rounded-full transition-colors"
        :class="isActive(tab) ? 'bg-secondary' : ''"
      >
        <component :is="tab.icon" class="size-5" />
      </span>
      <span class="max-w-full truncate">{{ tab.label }}</span>
    </RouterLink>
  </nav>
</template>
