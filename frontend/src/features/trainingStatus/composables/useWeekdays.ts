import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

/** The days of the week to pick from, Monday first, as the server counts them from 0. */
export function useWeekdays() {
  const { locale } = useI18n()

  const capital = (text: string) => text.charAt(0).toLocaleUpperCase(locale.value) + text.slice(1)

  /** Monday to Sunday in the reader's language; 2026-11-30 is a Monday. */
  const weekdays = computed(() =>
    Array.from({ length: 7 }, (_, i) =>
      capital(new Date(2026, 10, 30 + i).toLocaleDateString(locale.value, { weekday: 'long' })),
    ),
  )

  return { capital, weekdays }
}
