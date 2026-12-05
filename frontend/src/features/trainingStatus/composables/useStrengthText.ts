import { useI18n } from 'vue-i18n'

import type {
  StrengthBlock,
  StrengthExercise,
  StrengthReason,
  StrengthSession,
} from '@/features/trainingStatus/types'

import { useSuggestionText } from '@/features/trainingStatus/composables/useSuggestionText'
import { formatMinutes, formatNumber } from '@/features/trainingStatus/utils/format'
import type { StrengthVerdict } from '@/features/trainingStatus/utils/suggestion'

/** How the strength sessions are worded on every screen that shows them. */
export function useStrengthText() {
  const { t, te } = useI18n()
  const { duration } = useSuggestionText()

  function title(s: StrengthSession): string {
    return t(`trainingStatus.strength.titles.${s.slot}`)
  }

  /**
   * Sets by length, with the repetitions they stand for when there are some. A copy kept offline
   * with repetitions and no length gives sets by repetitions.
   */
  function dose(e: StrengthExercise): string {
    const sets = formatNumber(e.sets)
    if (e.seconds !== null) {
      const key = e.is_per_side ? 'secondsPerSide' : 'seconds'
      const timed = t(`trainingStatus.strength.dose.${key}`, { sets, seconds: duration(e.seconds) })
      if (e.reps === null) return timed
      return t('trainingStatus.strength.dose.aboutReps', {
        dose: timed,
        reps: formatNumber(e.reps),
      })
    }
    const key = e.is_per_side ? 'repsPerSide' : 'reps'
    return t(`trainingStatus.strength.dose.${key}`, { sets, reps: formatNumber(e.reps ?? 0) })
  }

  function reserve(e: StrengthExercise): string | null {
    if (e.reserve === null) return null
    return t('trainingStatus.strength.reserve', { n: formatNumber(e.reserve) }, e.reserve)
  }

  function hold(e: StrengthExercise): string | null {
    if (e.hold_seconds === null) return null
    return t('trainingStatus.strength.hold', { seconds: duration(e.hold_seconds) })
  }

  function rest(e: StrengthExercise): string | null {
    if (e.rest_seconds === 0) return null
    return t('trainingStatus.strength.rest', { duration: duration(e.rest_seconds) })
  }

  /** Null for an exercise the texts do not know yet: the page then shows its dose alone. */
  function name(e: StrengthExercise): string | null {
    const key = `trainingStatus.strength.exercises.${e.code}`
    return te(key) ? t(key) : null
  }

  function cue(e: StrengthExercise): string | null {
    const key = `trainingStatus.strength.cues.${e.code}`
    return te(key) ? t(key) : null
  }

  function load(e: StrengthExercise): string | null {
    if (e.load === 'bodyweight') return null
    return t(`trainingStatus.strength.loads.${e.load}`)
  }

  /** The exercise and what carries its load; null for an exercise the texts do not know. */
  function label(e: StrengthExercise): string | null {
    const named = name(e)
    if (!named) return null
    const carried = load(e)
    return carried ? t('trainingStatus.strength.label', { name: named, load: carried }) : named
  }

  function block(b: StrengthBlock): string {
    return t(`trainingStatus.strength.blocks.${b.kind}`)
  }

  function verdict(v: StrengthVerdict): string {
    if (typeof v === 'object') return reason(v)
    if (v === 'light') return reason({ code: 'light_week', left: null })
    return t(`trainingStatus.strength.stage.${v}`)
  }

  function reason(r: StrengthReason): string {
    const left = r.left ?? 0
    return t(`trainingStatus.strength.reasons.${r.code}`, { left: formatNumber(left) }, left)
  }

  /** The line under today's run. */
  function today(s: StrengthSession): string {
    if (s.is_done) return t('trainingStatus.strength.today.done')
    return t('trainingStatus.strength.today.tonight', {
      title: title(s),
      duration: formatMinutes(s.minutes),
    })
  }

  return { title, dose, reserve, hold, rest, name, cue, load, label, block, reason, verdict, today }
}
