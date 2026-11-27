import { createApp } from 'vue'
import { createPinia } from 'pinia'

import i18n, { getInitialLocale, loadLocaleMessages, setI18nLocale } from '@/i18n'
import { VueQueryPlugin, vueQueryOptions } from '@/plugins/vueQuery'

import { installMobileMessages } from '~/locales'
import { firstViewReady, initNative } from '~/native'

import ServerSetup from './ServerSetup.vue'

/** First launch: no server yet, so only the address form is shown. */
export async function mountSetup(): Promise<void> {
  const locale = getInitialLocale()
  await loadLocaleMessages(locale)
  setI18nLocale(locale)
  installMobileMessages()
  // upstream's theme and language switches read stores and queries
  createApp(ServerSetup).use(createPinia()).use(i18n).use(VueQueryPlugin, vueQueryOptions).mount('#app')
  initNative(null)
  firstViewReady()
}
