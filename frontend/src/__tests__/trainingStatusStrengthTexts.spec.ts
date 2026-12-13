import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'

import { describe, expect, it } from 'vitest'

import type {
  StrengthBlock,
  StrengthExercise,
  StrengthReason,
  StrengthSettings,
} from '@/features/trainingStatus/types'

// Each list is checked against the generated type: a code the server adds fails the type-check until it is
// listed here, and so until its texts are written.
const EXERCISES = {
  leg_swings: true,
  air_squat: true,
  hip_raise: true,
  lateral_band_walk: true,
  jump_rope: true,
  jump_squat: true,
  lateral_leap_and_hop: true,
  jump_lunge: true,
  bulgarian_split_squat: true,
  split_squat: true,
  step_up: true,
  reverse_lunge: true,
  walking_lunge: true,
  deadlift: true,
  single_leg_deadlift: true,
  kettlebell_swing: true,
  single_leg_hip_raise: true,
  single_leg_calf_raise: true,
  runners_lunge_to_balance: true,
  t_rotation_balance: true,
  side_plank: true,
  side_plank_feet_on_bench: true,
  dead_bug: true,
  hanging_knee_raise: true,
  swiss_ball_rollout: true,
  quadruped_leg_lift: true,
  mountain_climber: true,
} satisfies Record<StrengthExercise['code'], true>

const BLOCKS = {
  warmup: true,
  plyometric: true,
  strength: true,
  calf: true,
  ankle: true,
  core: true,
} satisfies Record<StrengthBlock['kind'], true>

const EQUIPMENT = {
  dumbbells: true,
  heavy_dumbbells: true,
  kettlebell: true,
  barbell: true,
  pull_up_bar: true,
  bench: true,
  gym_ball: true,
  jump_rope: true,
} satisfies Record<StrengthSettings['equipment'][number], true>

/** `bodyweight` is the one load with no text: an exercise done with the body alone names no equipment. */
const LOADS = {
  bodyweight: false,
  bands: true,
  dumbbells: true,
  heavy_dumbbells: true,
  kettlebell: true,
  barbell: true,
} satisfies Record<StrengthExercise['load'], boolean>

/** `no_heavy_load` is served but never shown: the page explains nothing. */
const REASONS = {
  moved: true,
  preferred: true,
  after_quality: true,
  eve_of_quality: true,
  lead_in: true,
  return: true,
  light_week: true,
  no_heavy_load: false,
} satisfies Record<StrengthReason['code'], boolean>

/**
 * A locale's file read from disk: `t()` and `te()` would fall back to English, and the vue-i18n plugin
 * compiles each leaf of an imported file into an AST object.
 */
function messages(locale: string): unknown {
  const path = join(process.cwd(), 'src/i18n/locales', locale, 'trainingStatus.json')
  return JSON.parse(readFileSync(path, 'utf8'))
}

function lookup(root: unknown, key: string): unknown {
  let node = root
  for (const part of key.split('.')) {
    if (typeof node !== 'object' || node === null) return undefined
    node = (node as Record<string, unknown>)[part]
  }
  return node
}

/** Every leaf key of a locale's file, dotted. */
function leaves(node: unknown, path = ''): string[] {
  if (typeof node !== 'object' || node === null) return [path]
  return Object.entries(node).flatMap(([key, child]) =>
    leaves(child, path === '' ? key : `${path}.${key}`),
  )
}

const LOCALES = readdirSync(join(process.cwd(), 'src/i18n/locales'), { withFileTypes: true })
  .filter((entry) => entry.isDirectory() && entry.name !== 'en')
  .map((entry) => entry.name)

function keys(prefix: string, codes: Record<string, boolean>): string[] {
  return Object.entries(codes)
    .filter(([, worded]) => worded)
    .map(([code]) => `${prefix}.${code}`)
}

const REQUIRED = [
  ...keys('strength.exercises', EXERCISES),
  ...keys('strength.cues', EXERCISES),
  ...keys('strength.blocks', BLOCKS),
  ...keys('strengthSettings.equipment', EQUIPMENT),
  ...keys('strength.loads', LOADS),
  ...keys('strength.reasons', REASONS),
  'strength.label',
  'strength.duringRest',
]

describe('the strength texts', () => {
  it.each(['en', 'fr'])(
    'word every exercise, cue, block, equipment, load and reason in %s',
    (locale) => {
      const root = messages(locale)
      const missing = REQUIRED.filter((key) => {
        const text = lookup(root, key)
        return typeof text !== 'string' || text.trim() === ''
      })

      expect(missing).toEqual([])
    },
  )

  it.each(LOCALES)('exist in %s for every key English has', (locale) => {
    const present = new Set(leaves(messages(locale)))

    expect(leaves(messages('en')).filter((key) => !present.has(key))).toEqual([])
  })

  it.each(['en', 'fr'])('give no load text to the body alone in %s', (locale) => {
    expect(lookup(messages(locale), 'strength.loads.bodyweight')).toBeUndefined()
  })

  it.each(['en', 'fr'])('keep every cue to one line with no figure in %s', (locale) => {
    const cues = Object.values(lookup(messages(locale), 'strength.cues') ?? {}) as string[]

    expect(cues.length).toBeGreaterThan(0)
    expect(cues.filter((cue) => /\d|\n/.test(cue))).toEqual([])
  })
})
