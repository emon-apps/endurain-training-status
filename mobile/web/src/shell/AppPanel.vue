<script setup lang="ts">
import { useT } from '~/locales'
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { DownloadCloud, RefreshCw, Server, Trash2 } from '@lucide/vue'

import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import { useAuthStore } from '@/features/auth/stores/auth'
import { useToasts } from '@/composables/useToasts'

import { cacheCount, cacheSize, clearCache } from '~/offline/cache'
import { clearMedia, mediaBytes, mediaCount } from '~/offline/media'
import { prefetchOffline } from '~/offline/prefetch'
import { bumpWriteEpoch } from '~/offline/reads'
import { setServerUrl } from '~/offline/session'
import { isOffline, syncState } from '~/offline/state'
import { syncNow } from '~/offline/sync'
import {
  changeReminderTime,
  disableReminder,
  enableReminder,
  isReminderTime,
  readReminder,
  reminderAvailable,
  reminderTexts,
  type ReminderSetting,
} from '~/native/reminder'
import { currentServer, restartApp } from '~/setup/server'

import { useSyncStatus } from './useSyncStatus'

const t = useT()
const auth = useAuthStore()
const router = useRouter()
const toasts = useToasts()
const { pendingText, formatMoment } = useSyncStatus()

const version = __APP_VERSION__
const server = currentServer()
// answers are counted in characters, pictures in bytes: close enough for a summary
const countStored = () => ({
  count: cacheCount() + mediaCount(),
  size: cacheSize() + mediaBytes(),
})
const stored = ref(countStored())
const working = ref(false)

function formatSize(chars: number): string {
  const megabytes = chars / 1_000_000
  return megabytes >= 1 ? `${megabytes.toFixed(1)} Mo` : `${Math.ceil(chars / 1000)} ko`
}

function refreshStored(): void {
  stored.value = countStored()
}

async function sync(): Promise<void> {
  working.value = true
  bumpWriteEpoch()
  const reachable = await syncNow()
  if (!reachable) toasts.info(t('mobile.stillOffline'))
  working.value = false
  refreshStored()
}

async function prepare(): Promise<void> {
  if (isOffline()) {
    toasts.info(t('mobile.stillOffline'))
    return
  }
  working.value = true
  await prefetchOffline(true)
  working.value = false
  refreshStored()
}

async function emptyCache(): Promise<void> {
  // queued edits live next to the cache: send them first
  if (syncState.pending > 0) {
    toasts.info(pendingText.value)
    return
  }
  if (!window.confirm(t('mobile.app.clearCacheConfirm'))) return
  await Promise.all([clearCache(), clearMedia()])
  refreshStored()
}

async function changeServer(): Promise<void> {
  if (!window.confirm(t('mobile.app.changeServerConfirm'))) return
  await auth.logout()
  await setServerUrl(null)
  await router.replace({ name: 'login' }).catch(() => undefined)
  restartApp()
}

const reminder = ref<ReminderSetting | null>(null)
const reminderBlocked = ref(false)
// the field edits a draft: the setting only ever takes an hour Android can schedule
const reminderTime = ref('')

onMounted(async () => {
  if (!reminderAvailable) return
  const read = await readReminder()
  reminder.value = read.setting
  reminderTime.value = read.setting.time
  reminderBlocked.value = read.blocked
})

async function switchReminder(on: boolean): Promise<void> {
  const current = reminder.value
  if (!current) return
  current.enabled = on
  if (!on) return disableReminder()
  let allowed = false
  try {
    allowed = await enableReminder(current.time, reminderTexts(t))
    reminderBlocked.value = !allowed
  } finally {
    if (!allowed) current.enabled = false
  }
}

async function saveReminderTime(): Promise<void> {
  const current = reminder.value
  if (!current) return
  if (!isReminderTime(reminderTime.value)) {
    reminderTime.value = current.time
    return
  }
  current.time = reminderTime.value
  await changeReminderTime(current.time, reminderTexts(t))
}

const rowClass =
  'flex min-h-12 w-full items-center gap-3 px-4 py-3 text-start text-sm text-foreground active:bg-accent disabled:opacity-50'
</script>

<template>
  <section class="flex flex-col gap-1" data-testid="app-panel">
    <p class="mb-1 px-1 text-caption">{{ t('mobile.app.title') }}</p>
    <Card padding="none" class="overflow-hidden">
      <dl class="flex flex-col gap-2 px-4 py-3 text-sm">
        <div class="flex flex-wrap justify-between gap-x-3">
          <dt class="text-muted-foreground">{{ t('mobile.app.version') }}</dt>
          <dd>{{ version }}</dd>
        </div>
        <div class="flex flex-wrap justify-between gap-x-3">
          <dt class="text-muted-foreground">{{ t('mobile.app.server') }}</dt>
          <dd class="break-all">{{ server }}</dd>
        </div>
        <div class="flex flex-wrap justify-between gap-x-3">
          <dt class="text-muted-foreground">{{ t('mobile.app.lastSync') }}</dt>
          <dd>
            {{
              syncState.lastSyncAt === null
                ? t('mobile.app.never')
                : formatMoment(syncState.lastSyncAt)
            }}
          </dd>
        </div>
        <div class="flex flex-wrap justify-between gap-x-3">
          <dt class="text-muted-foreground">{{ t('mobile.app.stored') }}</dt>
          <dd>
            {{
              t('mobile.app.storedValue', { count: stored.count, size: formatSize(stored.size) })
            }}
          </dd>
        </div>
        <p v-if="syncState.pending > 0" class="font-medium">{{ pendingText }}</p>
        <p
          v-if="syncState.prefetch"
          class="text-muted-foreground"
          data-testid="prefetch-count"
        >
          {{ t('mobile.status.preparing', syncState.prefetch) }}
        </p>
      </dl>
      <hr class="border-border" />
      <button type="button" :class="rowClass" :disabled="working" @click="sync">
        <RefreshCw class="size-4" />
        <span>{{ t('mobile.app.syncNow') }}</span>
      </button>
      <hr class="border-border" />
      <button type="button" :class="rowClass" :disabled="working" @click="prepare">
        <DownloadCloud class="size-4" />
        <span>{{ t('mobile.app.prepare') }}</span>
      </button>
      <hr class="border-border" />
      <button type="button" :class="rowClass" @click="emptyCache">
        <Trash2 class="size-4" />
        <span>{{ t('mobile.app.clearCache') }}</span>
      </button>
      <template v-if="reminder">
        <hr class="border-border" />
        <div class="flex flex-col gap-2 px-4 py-3 text-sm">
          <Switch
            :model-value="reminder.enabled"
            data-testid="reminder-switch"
            @update:model-value="switchReminder"
          >
            {{ t('mobile.reminder.toggle') }}
          </Switch>
          <label v-if="reminder.enabled" class="flex items-center justify-between gap-3">
            <span class="text-muted-foreground">{{ t('mobile.reminder.time') }}</span>
            <Input
              v-model="reminderTime"
              type="time"
              class="w-32"
              data-testid="reminder-time"
              @change="saveReminderTime"
            />
          </label>
          <p v-if="reminderBlocked" class="text-muted-foreground" data-testid="reminder-blocked">
            {{ t('mobile.reminder.blocked') }}
          </p>
        </div>
      </template>
      <hr class="border-border" />
      <button type="button" :class="rowClass" data-testid="change-server" @click="changeServer">
        <Server class="size-4" />
        <span>{{ t('mobile.app.changeServer') }}</span>
      </button>
    </Card>
    <p class="px-1 pt-1 text-hint">{{ t('mobile.app.licence') }}</p>
  </section>
</template>
