import { createApp } from 'vue'

import i18n, { getInitialLocale, loadLocaleMessages, setI18nLocale } from '@/i18n'

import { installMobileMessages } from '~/locales'
import { firstViewReady, initNative } from '~/native'

import ServerSetup from './ServerSetup.vue'

/** First launch: no server yet, so only the address form is shown. */
export async function mountSetup(): Promise<void> {
  const locale = getInitialLocale()
  await loadLocaleMessages(locale)
  setI18nLocale(locale)
  installMobileMessages()
  createApp(ServerSetup).use(i18n).mount('#app')
  initNative(null)
  firstViewReady()
}
