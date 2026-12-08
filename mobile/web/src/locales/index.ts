import { watch } from 'vue'
import { useI18n } from 'vue-i18n'

import i18n from '@/i18n'

import en from './messages/en.json'

/**
 * Upstream types `t()` against its own English messages; the `mobile.*` keys
 * live outside that schema, so this layer uses a loosely typed `t`.
 */
export type LooseT = (key: string, named?: Record<string, unknown>, plural?: number) => string

export function useT(): LooseT {
  return useI18n().t as unknown as LooseT
}

export const tr = i18n.global.t as unknown as LooseT

const MESSAGES: Record<string, typeof en> = Object.fromEntries(
  Object.entries(
    import.meta.glob<typeof en>('./messages/*.json', { eager: true, import: 'default' }),
  ).map(([path, messages]) => [path.slice('./messages/'.length, -'.json'.length), messages]),
)

/**
 * Adds the app's own strings under `mobile.*`. Upstream replaces a locale's
 * messages when it loads them, so ours are merged again after each switch.
 */
export function installMobileMessages(): void {
  const merge = (locale: string) => {
    const messages = MESSAGES[locale]
    if (messages) i18n.global.mergeLocaleMessage(locale, { mobile: messages } as never)
  }
  merge('en')
  watch(i18n.global.locale, (locale) => merge(locale), { immediate: true, flush: 'sync' })
}
