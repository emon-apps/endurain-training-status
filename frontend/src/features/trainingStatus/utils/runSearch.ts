/** The query of the run search: a part of a name, or the first and last day of a date. */
export type RunSearchFilters = { name_contains: string } | { start_date: string; end_date: string }

// `core.date_range.WindowDate` refuses a year outside these with a 422, so such a year is looked for as a name.
const FIRST_YEAR = 1900
const LAST_YEAR = 9998

const pad = (value: number): string => String(value).padStart(2, '0')

/**
 * Read what was typed in the run search: `YYYY-MM-DD` is that day, `YYYY-MM` that month, `YYYY` that
 * year, and anything else, an impossible date included, a part of the run's name.
 */
export function runSearchFilters(text: string): RunSearchFilters {
  const value = text.trim()
  const match = /^(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?$/.exec(value)
  const year = Number(match?.[1])
  if (!match || year < FIRST_YEAR || year > LAST_YEAR) return { name_contains: value }
  if (match[2] === undefined) return { start_date: `${year}-01-01`, end_date: `${year}-12-31` }
  const month = Number(match[2])
  if (month < 1 || month > 12) return { name_contains: value }
  const lastDay = new Date(Date.UTC(year, month, 0)).getUTCDate()
  if (match[3] === undefined) {
    return { start_date: `${year}-${pad(month)}-01`, end_date: `${year}-${pad(month)}-${lastDay}` }
  }
  const day = Number(match[3])
  if (day < 1 || day > lastDay) return { name_contains: value }
  return { start_date: value, end_date: value }
}
