import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'

import { describe, expect, it } from 'vitest'

import { mount } from '@vue/test-utils'
import { defineComponent } from 'vue'

import i18n, { loadLocaleMessages } from '@/i18n'
import { useSuggestionText } from '@/features/trainingStatus/composables/useSuggestionText'

function suggestionText(): ReturnType<typeof useSuggestionText> {
  let text!: ReturnType<typeof useSuggestionText>
  mount(
    defineComponent({
      setup() {
        text = useSuggestionText()
        return () => null
      },
    }),
    { global: { plugins: [i18n] } },
  )
  return text
}

/** Read from disk: the vue-i18n plugin compiles each leaf of an imported file into an AST. */
function catalog(locale: string): unknown {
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

const LOCALES = readdirSync(join(process.cwd(), 'src/i18n/locales'), { withFileTypes: true })
  .filter((entry) => entry.isDirectory())
  .map((entry) => entry.name)

describe('the VO2max session kept for an enduring profile', () => {
  it('names the block in English', () => {
    const text = suggestionText()

    expect(text.reason({ code: 'profile_upkeep', block: 'hills' })).toBe(
      'Your pace holds well over distance: the VO2max session stays during the Speed and hills block.',
    )
  })

  it('names the block in French', async () => {
    await loadLocaleMessages('fr')
    i18n.global.locale.value = 'fr'
    try {
      const text = suggestionText()

      expect(text.reason({ code: 'profile_upkeep', block: 'hills' })).toBe(
        'Votre allure tient bien sur la distance : la séance de VMA reste pendant le bloc vitesse et côtes.',
      )
    } finally {
      i18n.global.locale.value = 'en'
    }
  })

  it('is worded in every locale', () => {
    expect(LOCALES).toHaveLength(30)

    const unworded = LOCALES.filter((locale) => {
      const text = lookup(catalog(locale), 'today.reasons.profile_upkeep')
      return typeof text !== 'string' || text.trim() === '' || !text.includes('{block}')
    })

    expect(unworded).toEqual([])
  })
})

describe('a race pace kept short of the planned time', () => {
  const capped = {
    code: 'goal_pace_capped' as const,
    goal_pace_s_km: 233.4,
    kept_pace_s_km: 240.6,
    bound_share: 0.03,
  }

  it('gives the pace kept, its share of the prediction and the pace of the planned time, in English', () => {
    expect(suggestionText().reason(capped)).toBe(
      "Race pace kept: 4:01 /km, 3 % faster than today's prediction; your planned time gives 3:53 /km.",
    )
  })

  it('gives them in French', async () => {
    await loadLocaleMessages('fr')
    i18n.global.locale.value = 'fr'
    try {
      expect(suggestionText().reason(capped)).toBe(
        'Allure de course retenue : 4:01 /km, 3 % plus rapide que la prédiction du jour ; votre chrono prévu donne 3:53 /km.',
      )
    } finally {
      i18n.global.locale.value = 'en'
    }
  })
})
