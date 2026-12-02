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
      'You lose less pace than an average runner as the distance grows. So the week keeps its ' +
        'VO2max session during the Speed and hills block, in place of the threshold one.',
    )
  })

  it('names the block in French', async () => {
    await loadLocaleMessages('fr')
    i18n.global.locale.value = 'fr'
    try {
      const text = suggestionText()

      expect(text.reason({ code: 'profile_upkeep', block: 'hills' })).toBe(
        "Vous perdez moins d'allure qu'un coureur moyen quand la distance s'allonge. La semaine " +
          'garde donc sa séance de VMA pendant le bloc vitesse et côtes, à la place du seuil.',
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
