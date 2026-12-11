/**
 * Mobile counterpart of upstream `src/main.ts`: same start sequence, with the
 * offline layer opened first and the mobile shell mounted instead of App.vue.
 */
import { createApp } from 'vue'
import { createPinia } from 'pinia'

import router from '@/router'
import i18n, { getInitialLocale, loadLocaleMessages, setI18nLocale } from '@/i18n'
import { loadAppConfig, useAppConfig } from '@/features/config/composables/useAppConfig'
import { useTelemetry } from '@/composables/useTelemetry'
import { useToasts } from '@/composables/useToasts'
import { VueQueryPlugin, queryClient, vueQueryOptions } from '@/plugins/vueQuery'
import { registerRenderProviders } from '@/providers'
import { onSessionEndedElsewhere } from '@/lib/sessionChannel'
import { onMfaEnrolmentRequired } from '@/services/mfaEnrolment'
import { onSessionExpired } from '@/services/sessionExpiry'
import { useAuthStore } from '@/features/auth/stores/auth'

import { installMobileMessages, tr } from './locales'
import { firstViewReady, initNative } from './native'
import { onReminderTap, reminderTexts, restoreReminder } from './native/reminder'
import { openCache } from './offline/cache'
import { watchMedia } from './offline/media'
import { OfflineError, probe } from './offline/net'
import { onWritesDropped, openOutbox } from './offline/outbox'
import { onViewDataChanged, resetView } from './offline/reads'
import { syncState } from './offline/state'
import { setViewRefresher, startSync } from './offline/sync'
import { onNeedsServer, onQueued } from './overrides/http'
import MobileApp from './shell/MobileApp.vue'

function configureQueries(): void {
  const defaults = queryClient.getDefaultOptions()
  queryClient.setDefaultOptions({
    queries: {
      ...defaults.queries,
      // the offline layer answers without a network: never pause on "offline"
      networkMode: 'always',
      retry: (failures, error) => !(error instanceof OfflineError) && failures < 1,
    },
    mutations: { ...defaults.mutations, networkMode: 'always' },
  })
}

function wireRefresh(): void {
  let timer: ReturnType<typeof setTimeout> | null = null
  const refresh = () => {
    timer ??= setTimeout(() => {
      timer = null
      void queryClient.invalidateQueries({ refetchType: 'active' })
    }, 250)
  }
  setViewRefresher(refresh)
  onViewDataChanged(refresh)
}

function wireToasts(): void {
  const toasts = useToasts()
  let lastNeedsServer = 0
  onNeedsServer(() => {
    if (Date.now() - lastNeedsServer < 2500) return
    lastNeedsServer = Date.now()
    toasts.warning(tr('mobile.needsServer'))
  })
  onQueued(() => toasts.info(tr('mobile.queued')))
  onWritesDropped((count) => {
    toasts.warning(tr('mobile.dropped', { count }, count))
  })
}

export async function bootstrap(): Promise<void> {
  await Promise.all([openCache(), watchMedia()])
  await openOutbox()
  configureQueries()

  const initialLocale = getInitialLocale()
  await Promise.all([loadAppConfig(), loadLocaleMessages(initialLocale)])
  setI18nLocale(initialLocale)
  installMobileMessages()

  const { config } = useAppConfig()
  void registerRenderProviders({
    tileUrl: config.value.map.tileUrl,
    attribution: config.value.map.attribution,
  }).catch((error: unknown) => {
    useTelemetry().captureError(error, { scope: 'registerRenderProviders' })
  })

  const app = createApp(MobileApp)
  const pinia = createPinia()

  app.config.errorHandler = (error, _instance, info) => {
    useTelemetry().captureError(error, { info })
    useToasts().error(i18n.global.t('app.error.toast'))
  }

  app.use(pinia)
  app.use(i18n)
  app.use(VueQueryPlugin, vueQueryOptions)

  wireRefresh()
  wireToasts()

  const authStore = useAuthStore()
  onSessionExpired(() => {
    if (authStore.expireSession() && router.currentRoute.value.name !== 'login') {
      void router.replace({ name: 'login', query: { sessionExpired: 'true' } })
    }
  })
  onMfaEnrolmentRequired(() => {
    authStore.requireMfaEnrolment()
    if (router.currentRoute.value.name !== 'mfa-enrolment') {
      void router.replace({ name: 'mfa-enrolment' })
    }
  })
  onSessionEndedElsewhere(() => {
    if (authStore.handleSessionExpired() && router.currentRoute.value.name !== 'login') {
      void router.replace({ name: 'login', query: { sessionExpired: 'true' } })
    }
  })

  startSync()
  await authStore.restoreSession()

  router.afterEach(() => resetView())
  app.use(router)
  await router.isReady()

  void onReminderTap(() => void router.push({ name: 'training-status-overview' }))
  app.mount('#app')
  void restoreReminder(reminderTexts(tr))
  initNative(router, (online) => {
    syncState.online = online
    if (online) void probe()
    else syncState.reachable = false
  })
  firstViewReady()
}
