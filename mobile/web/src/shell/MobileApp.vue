<script setup lang="ts">
import { useT } from '~/locales'
import { computed, ref } from 'vue'
import { RouterView, useRoute } from 'vue-router'
import { ArrowDown, CloudOff } from '@lucide/vue'

import ErrorBoundary from '@/components/layout/ErrorBoundary.vue'
import ToastHost from '@/components/layout/ToastHost.vue'
import { Card } from '@/components/ui/card'
import { useAuthStore } from '@/features/auth/stores/auth'

import { isOffline } from '~/offline/state'

import AppPanel from './AppPanel.vue'
import BottomNav from './BottomNav.vue'
import LoginServerLine from './LoginServerLine.vue'
import TopBar from './TopBar.vue'

const t = useT()
const route = useRoute()
const auth = useAuthStore()

const showChrome = computed(() => !route.meta.bare)
const showCard = computed(() => showChrome.value && !route.meta.cardless)

// pages whose every action talks to the server: greyed out when it is away
const SERVER_ONLY_ROUTES = new Set([
  'settings-integrations',
  'settings-import',
  'settings-security',
  'settings-users',
  'settings-user-detail',
  'settings-idp',
  'settings-server',
])
const needsServerPage = computed(
  () => isOffline() && typeof route.name === 'string' && SERVER_ONLY_ROUTES.has(route.name),
)

// ---- pull to refresh ------------------------------------------------------
const PULL_TRIGGER = 72
const topBar = ref<InstanceType<typeof TopBar> | null>(null)
const pull = ref(0)
let startY: number | null = null

function onTouchStart(event: TouchEvent): void {
  const target = event.target as HTMLElement | null
  // maps, charts and scrolling tables keep their own gestures
  const busy = target?.closest('.leaflet-container, canvas, [role="dialog"], .overflow-x-auto')
  startY =
    window.scrollY <= 0 && !busy && auth.isAuthenticated
      ? (event.touches[0]?.clientY ?? null)
      : null
}

function onTouchMove(event: TouchEvent): void {
  if (startY === null) return
  // a touch whose move was cancelled belongs to what cancelled it, such as a lifted session row
  if (event.defaultPrevented) {
    startY = null
    pull.value = 0
    return
  }
  const delta = (event.touches[0]?.clientY ?? startY) - startY
  if (delta <= 0 || window.scrollY > 0) {
    pull.value = 0
    return
  }
  pull.value = Math.min(delta * 0.5, PULL_TRIGGER * 1.4)
}

function onTouchEnd(): void {
  if (pull.value >= PULL_TRIGGER) void topBar.value?.refresh()
  pull.value = 0
  startY = null
}
</script>

<template>
  <div
    class="flex min-h-svh flex-col bg-background text-foreground"
    @touchstart.passive="onTouchStart"
    @touchmove.passive="onTouchMove"
    @touchend.passive="onTouchEnd"
    @touchcancel.passive="onTouchEnd"
  >
    <TopBar v-if="showChrome" ref="topBar" />

    <div
      v-if="pull > 8"
      class="pointer-events-none flex items-center justify-center gap-2 overflow-hidden text-hint"
      :style="{ height: `${pull}px` }"
      aria-hidden="true"
    >
      <ArrowDown
        class="size-4 transition-transform"
        :class="{ 'rotate-180': pull >= PULL_TRIGGER }"
      />
      {{ pull >= PULL_TRIGGER ? t('mobile.status.release') : t('mobile.status.pull') }}
    </div>

    <main class="flex min-w-0 flex-1 flex-col">
      <div class="mx-auto w-full max-w-3xl min-w-0 px-3 py-3" :class="{ 'my-auto': !showChrome }">
        <p
          v-if="needsServerPage"
          class="mb-3 flex items-center gap-2 rounded-card border border-warning/30 bg-warning/10 px-3 py-2 text-meta"
          role="status"
          data-testid="needs-server"
        >
          <CloudOff class="size-4 shrink-0 text-warning" />
          {{ t('mobile.needsServerPage') }}
        </p>
        <ErrorBoundary>
          <RouterView v-slot="{ Component }">
            <Transition name="page" appear>
              <div
                :key="String(route.matched[0]?.path ?? route.path)"
                :class="{ 'needs-server-page': needsServerPage }"
              >
                <Card v-if="showCard" padding="lg">
                  <component :is="Component" />
                </Card>
                <component :is="Component" v-else />
              </div>
            </Transition>
          </RouterView>
        </ErrorBoundary>
        <AppPanel v-if="route.name === 'menu'" class="mt-3" />
        <LoginServerLine v-if="route.name === 'login'" class="mt-4" />
      </div>
    </main>

    <BottomNav v-if="showChrome" />
    <ToastHost :below-navbar="showChrome" />
  </div>
</template>
