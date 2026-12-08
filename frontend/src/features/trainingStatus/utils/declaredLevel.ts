import type { DeclaredLevel, DeclaredLevelFields, RaceKey } from '@/features/trainingStatus/types'

import { formatRaceTime } from '@/features/trainingStatus/utils/format'
import { isProblem } from '@/services/problems'

export const LEVEL_KINDS: RaceKey[] = ['5k', '10k', 'half', 'marathon']

/** Every field null: the server clears the level. */
export const NO_LEVEL: DeclaredLevelFields = {
  race_kind: null,
  race_seconds: null,
  race_day: null,
  vma_kmh: null,
  vma_day: null,
}

/** The level form as typed: the time and the VMA are text until sent. */
export interface LevelDraft {
  kind: RaceKey | ''
  time: string
  raceDay: string
  vma: string
  vmaDay: string
}

export type LevelField = keyof LevelDraft

export type LevelErrors = Partial<Record<LevelField, true>>

/** Seconds of a time typed `h:mm:ss` or `mm:ss`; null when it is neither. */
export function parseRaceTime(text: string): number | null {
  const parts = text.trim().split(':')
  if (parts.length < 2 || parts.length > 3 || parts.some((part) => !/^\d+$/.test(part))) return null
  const [seconds, minutes, hours = 0] = parts.map(Number).reverse() as [number, number, number?]
  if (parts[parts.length - 1]!.length !== 2 || seconds > 59) return null
  if (parts.length === 3 && (parts[1]!.length !== 2 || minutes > 59)) return null
  return hours * 3600 + minutes * 60 + seconds
}

/** The form filled from the stored level, or empty. */
export function levelDraft(level: DeclaredLevel | null | undefined): LevelDraft {
  return {
    kind: level?.race_kind ?? '',
    time: level?.race_seconds != null ? formatRaceTime(level.race_seconds) : '',
    raceDay: level?.race_day ?? '',
    vma: level?.vma_kmh != null ? String(level.vma_kmh) : '',
    vmaDay: level?.vma_day ?? '',
  }
}

/** Whether anything is stored. */
export function hasLevel(level: DeclaredLevel | null | undefined): boolean {
  return Boolean(level && (level.race_kind || level.vma_kmh != null))
}

function number(text: string): number | null {
  // A comma or a point for the decimals, whatever the language the athlete types in.
  const value = Number(text.trim().replace(',', '.'))
  return text.trim() && Number.isFinite(value) ? value : null
}

/**
 * The body the server takes, or the fields to fix first. The race goes whole or not at all, the VMA with its day
 * or not at all; a day after today is refused. The speed of the race and the age of a day are the server's to judge.
 */
export function levelBody(
  draft: LevelDraft,
  today: string,
): { body: DeclaredLevelFields } | { errors: LevelErrors } {
  const errors: LevelErrors = {}
  const raceGiven = Boolean(draft.kind || draft.time.trim() || draft.raceDay)
  const seconds = parseRaceTime(draft.time)
  if (raceGiven) {
    if (!draft.kind) errors.kind = true
    if (seconds == null || seconds <= 0) errors.time = true
    if (!draft.raceDay || draft.raceDay > today) errors.raceDay = true
  }
  const vmaGiven = Boolean(draft.vma.trim() || draft.vmaDay)
  const vma = number(draft.vma)
  if (vmaGiven) {
    if (vma == null || vma < 8 || vma > 26) errors.vma = true
    if (!draft.vmaDay || draft.vmaDay > today) errors.vmaDay = true
  }
  if (Object.keys(errors).length) return { errors }
  return {
    body: {
      race_kind: raceGiven && draft.kind ? draft.kind : null,
      race_seconds: raceGiven ? seconds : null,
      race_day: raceGiven ? draft.raceDay : null,
      vma_kmh: vmaGiven ? vma : null,
      vma_day: vmaGiven ? draft.vmaDay : null,
    },
  }
}

const SERVER_FIELDS: Record<string, LevelField> = {
  race_kind: 'kind',
  race_seconds: 'time',
  race_day: 'raceDay',
  vma_kmh: 'vma',
  vma_day: 'vmaDay',
}

/**
 * The fields a 422 names. The rules that join fields (a race given whole, its speed, a day too old) are checked on
 * the whole body and name none: those come back empty, and the card says so in one line.
 */
export function serverLevelErrors(error: unknown): LevelErrors | null {
  if (!isProblem(error, 'validation-failed')) return null
  const named: LevelErrors = {}
  for (const failure of error.errors) {
    const [scope, name] = failure.field.split('.')
    const field = scope === 'body' && name ? SERVER_FIELDS[name] : undefined
    if (field) named[field] = true
  }
  return named
}
