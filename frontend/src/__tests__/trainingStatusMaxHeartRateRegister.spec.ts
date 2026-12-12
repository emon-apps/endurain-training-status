import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import { describe, expect, it } from 'vitest'

const localesDir = resolve(dirname(fileURLToPath(import.meta.url)), '../i18n/locales')

// These locales speak informally everywhere else in `trainingStatus.json`; each list holds the
// formal-address words that would break that register. `fr` and other formal locales are absent.
const formalWords: Record<string, string[]> = {
  de: ['Sie', 'Ihnen', 'Ihr', 'Ihrem', 'Ihre', 'Ihren', 'Ihres', 'Ihrer'],
  nl: ['u', 'uw'],
  es: ['usted', 'su', 'sus'],
  gl: ['vostede', 'súa', 'seu', 'súas', 'seus'],
  ca: ['vós', 'vostra', 'vostre', 'vostres', 'vostè'],
  'pt-PT': ['si', 'sua', 'seu', 'suas', 'seus', 'você'],
  ro: ['dvs', 'dumneavoastră'],
  et: ['teie', 'teid', 'teil'],
  hu: ['Ön', 'Önnek', 'Önt', 'életkora'],
  sl: ['vi', 'ste', 'vaš', 'vaša', 'vašo', 'vaše', 'vas', 'vam'],
}

function maxHeartRateMessages(locale: string): Record<string, string> {
  const catalog = JSON.parse(
    readFileSync(resolve(localesDir, locale, 'trainingStatus.json'), 'utf8'),
  )
  return catalog.maxHeartRate
}

describe('maximum heart rate card register', () => {
  it.each(Object.entries(formalWords))('%s does not switch to formal address', (locale, words) => {
    const formal = new RegExp(`(?<!\\p{L})(${words.join('|')})(?!\\p{L})`, 'iu')
    const faulty = Object.entries(maxHeartRateMessages(locale))
      .filter(([, message]) => formal.test(message))
      .map(([key, message]) => `${key}: ${message}`)
    expect(faulty).toEqual([])
  })
})
