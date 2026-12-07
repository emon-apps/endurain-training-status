import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import { describe, expect, it } from 'vitest'

const localesDir = resolve(dirname(fileURLToPath(import.meta.url)), '../i18n/locales')
const etat = /(?<!\p{L})états?(?!\p{L})/iu

function flatMessages(): Map<string, string> {
  const out = new Map<string, string>()
  const walk = (value: unknown, path: string) => {
    if (typeof value === 'string') {
      out.set(path, value)
    } else if (value && typeof value === 'object') {
      for (const [key, child] of Object.entries(value)) {
        walk(child, path ? `${path}.${key}` : key)
      }
    }
  }
  walk(JSON.parse(readFileSync(resolve(localesDir, 'fr', 'trainingStatus.json'), 'utf8')), '')
  return out
}

describe('training status French name', () => {
  it('calls the feature "statut", never "état"', () => {
    const messages = flatMessages()
    // `intent.title` is « État d'esprit », another notion.
    const faulty = [...messages]
      .filter(([key, message]) => key !== 'intent.title' && etat.test(message))
      .map(([key, message]) => `${key}: ${message}`)
    expect(faulty).toEqual([])
    expect(messages.get('title')).toBe("Statut d'entraînement")
  })
})
