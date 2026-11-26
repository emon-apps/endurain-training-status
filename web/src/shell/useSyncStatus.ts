import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useT } from '~/locales'
import { isOffline, syncState } from '~/offline/state'

/** Sync status in words, shared by the top bar and the menu panel. */
export function useSyncStatus() {
  const t = useT()
  const { locale } = useI18n()

  /** "17:02" for today, "26 nov. 17:02" otherwise. */
  function formatMoment(at: number | null): string {
    if (at === null) return ''
    const date = new Date(at)
    const sameDay = date.toDateString() === new Date().toDateString()
    return new Intl.DateTimeFormat(locale.value, {
      ...(sameDay ? {} : { day: 'numeric', month: 'short' }),
      hour: '2-digit',
      minute: '2-digit',
    }).format(date)
  }

  const offline = computed(() => isOffline())
  const dataAt = computed(() => syncState.viewDataAt ?? syncState.lastSyncAt)

  const offlineText = computed(() => {
    const when = dataAt.value
    const detail =
      when === null
        ? t('mobile.status.noData')
        : t('mobile.status.dataFrom', { date: formatMoment(when) })
    return `${t('mobile.status.offline')} · ${detail}`
  })

  const pendingText = computed(() =>
    t('mobile.status.pending', { count: syncState.pending }, syncState.pending),
  )

  return { offline, offlineText, pendingText, formatMoment }
}
