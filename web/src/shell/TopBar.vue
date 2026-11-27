<script setup lang="ts">
import { useT } from '~/locales'
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { Bell, CloudOff, RefreshCw } from '@lucide/vue'

import AppLogo from '@/components/AppLogo.vue'
import { useAppConfig } from '@/features/config/composables/useAppConfig'
import { useCurrentUser } from '@/features/auth/composables/useCurrentUser'
import { useRefreshActivitiesMutation } from '@/features/home/composables/useHome'
import { useAuthStore } from '@/features/auth/stores/auth'
import { useUnreadNotificationsCount } from '@/features/notifications/composables/useNotifications'
import { useToasts } from '@/composables/useToasts'

import { bumpWriteEpoch } from '~/offline/reads'
import { syncState } from '~/offline/state'
import { syncNow } from '~/offline/sync'

import { useSyncStatus } from './useSyncStatus'

const t = useT()
const { config } = useAppConfig()
const auth = useAuthStore()
const toasts = useToasts()
const { data: unreadCount } = useUnreadNotificationsCount()
const { data: currentUser } = useCurrentUser()
const pullActivities = useRefreshActivitiesMutation()
const { offline, offlineText, pendingText, formatMoment } = useSyncStatus()

const refreshing = ref(false)
const spinning = computed(() => refreshing.value || syncState.busy > 0)
const hasUnread = computed(() => (unreadCount.value ?? 0) > 0)

const refreshLabel = computed(() => {
  if (offline.value) return `${offlineText.value}. ${t('mobile.status.refresh')}`
  if (syncState.lastSyncAt === null) return t('mobile.status.refresh')
  return `${t('mobile.status.synced', { date: formatMoment(syncState.lastSyncAt) })}. ${t('mobile.status.refresh')}`
})

async function refresh(): Promise<void> {
  if (refreshing.value) return
  refreshing.value = true
  try {
    const hadPending = syncState.pending > 0
    // ask the server again even for answers that are a few seconds old
    bumpWriteEpoch()
    const reachable = await syncNow()
    if (!reachable) {
      toasts.info(t('mobile.stillOffline'))
      return
    }
    if (hadPending && syncState.pending === 0) {
      toasts.success(t('mobile.sent'))
    }
    if (currentUser.value?.isGarminConnectLinked || currentUser.value?.isStravaLinked) {
      // pull new activities from the watch's service, then read again what they changed
      try {
        await pullActivities.mutateAsync()
      } catch {
        toasts.error(t('mobile.pullFailed'))
      }
      bumpWriteEpoch()
      await syncNow()
    }
  } finally {
    refreshing.value = false
  }
}

defineExpose({ refresh })
</script>

<template>
  <header class="sticky top-0 z-40 border-b border-border bg-card pt-safe">
    <div class="flex h-14 items-center gap-2 ps-3 pe-1">
      <RouterLink :to="{ name: 'home' }" class="flex min-h-11 items-center gap-2 font-medium">
        <AppLogo width="24" height="24" class="size-6" />
        <span>{{ config.branding.appName }}</span>
      </RouterLink>

      <div v-if="auth.isAuthenticated" class="ms-auto flex items-center">
        <button
          type="button"
          class="flex size-11 items-center justify-center rounded-full text-muted-foreground active:bg-accent"
          :class="{ 'text-warning': offline }"
          :aria-label="refreshLabel"
          :title="refreshLabel"
          data-testid="sync-button"
          @click="refresh"
        >
          <CloudOff v-if="offline && !spinning" class="size-5" />
          <RefreshCw v-else class="size-5" :class="{ 'sync-spin': spinning }" />
        </button>
        <RouterLink
          :to="{ name: 'notifications' }"
          class="flex size-11 items-center justify-center rounded-full text-muted-foreground active:bg-accent"
          active-class="text-foreground"
          :aria-label="t('mobile.status.notifications')"
        >
          <span class="relative">
            <Bell class="size-5" />
            <span
              v-if="hasUnread"
              class="absolute -end-0.5 -top-0.5 size-2 rounded-full bg-brand"
              aria-hidden="true"
            />
          </span>
        </RouterLink>
      </div>
    </div>

    <!-- status line: only when there is something to say -->
    <div
      v-if="auth.isAuthenticated && (offline || syncState.pending > 0 || syncState.prefetch)"
      class="flex flex-wrap items-center gap-x-3 gap-y-0.5 border-t border-border px-3 py-1.5 text-hint"
      :class="offline ? 'bg-warning/10 text-foreground' : 'bg-muted'"
      role="status"
      data-testid="sync-status"
    >
      <span v-if="offline" class="flex items-center gap-1.5" data-testid="offline-banner">
        <CloudOff class="size-3.5 shrink-0 text-warning" />
        {{ offlineText }}
      </span>
      <span v-if="syncState.pending > 0" class="font-medium" data-testid="pending-count">
        {{ pendingText }}
      </span>
      <span v-if="!offline && syncState.prefetch" data-testid="prefetch-progress">
        {{ t('mobile.status.preparing', syncState.prefetch) }}
      </span>
    </div>
  </header>
</template>
