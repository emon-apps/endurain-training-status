import { createHash } from 'node:crypto'
import { existsSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import { describe, expect, it } from 'vitest'

import { pluralForms } from '@/i18n'

/**
 * Guards against locale drift: every non-English locale folder must carry the
 * same set of namespace files as the English source of truth, so a new feature
 * namespace can't ship translated for some locales and missing for others.
 */
const localesDir = resolve(dirname(fileURLToPath(import.meta.url)), '../i18n/locales')

/**
 * Lists the JSON namespace files in a locale folder, sorted for a stable,
 * order-independent comparison.
 *
 * @param locale - Locale folder name.
 * @returns Sorted namespace file names.
 */
function namespaceFiles(locale: string): string[] {
  return readdirSync(resolve(localesDir, locale))
    .filter((file) => file.endsWith('.json'))
    .sort()
}

const englishFiles = namespaceFiles('en')
const otherLocales = readdirSync(localesDir, { withFileTypes: true })
  .filter((entry) => entry.isDirectory() && entry.name !== 'en')
  .map((entry) => entry.name)
  .sort()

describe('i18n locale parity', () => {
  it('has English namespace files and non-English locales to check', () => {
    expect(englishFiles.length).toBeGreaterThan(0)
    expect(otherLocales.length).toBeGreaterThan(0)
  })

  it.each(otherLocales)('locale "%s" carries every English namespace file', (locale) => {
    expect(namespaceFiles(locale)).toEqual(englishFiles)
  })
})

/**
 * Flattens a locale's namespace files into `namespace.key.path` to string leaves.
 * The JSON is read from disk: importing it goes through the vue-i18n plugin,
 * which compiles each leaf into an AST object.
 *
 * @param locale - Locale folder name.
 * @returns Leaf messages by dotted key.
 */
function flatMessages(locale: string): Map<string, string> {
  const out = new Map<string, string>()
  const walk = (value: unknown, path: string) => {
    if (typeof value === 'string') {
      out.set(path, value)
    } else if (value && typeof value === 'object') {
      for (const [key, child] of Object.entries(value)) {
        walk(child, `${path}.${key}`)
      }
    }
  }
  for (const file of namespaceFiles(locale)) {
    const json = JSON.parse(readFileSync(resolve(localesDir, locale, file), 'utf8'))
    walk(json, file.replace(/\.json$/, ''))
  }
  return out
}

type Catalog = Map<string, string>

const FORK_PREFIXES = [
  'trainingStatus.',
  'activities.track.',
  'activities.laps.intensities.',
  'activities.laps.cadenceUnits.',
]
// `activities.laps.` and `activities.streams.` also hold upstream keys, so the fork's are named.
const FORK_KEYS = new Set([
  'nav.trainingStatus',
  ...[
    'cadence',
    'maxHr',
    'allLaps',
    'summary',
    'fastNote',
    'avgHr',
    'summaryPicked',
    'picked',
    'clearPicked',
    'pickAll',
    'pickLap',
    'distanceShort',
    'cadenceShort',
  ].map((key) => `activities.laps.${key}`),
  ...['resetZoom', 'zoomHint', 'scopeZoom'].map((key) => `activities.streams.${key}`),
])

function isForkKey(key: string): boolean {
  return FORK_KEYS.has(key) || FORK_PREFIXES.some((prefix) => key.startsWith(prefix))
}

const VARIABLE = /\{([A-Za-z_]\w*)\}/g

// union over the forms of a plural: a form may spell the number out
function variables(message: string): string[] {
  return [...new Set([...message.matchAll(VARIABLE)].map((match) => match[1] ?? ''))].sort()
}

function forkTextDefects(english: Catalog, messages: Catalog): string[] {
  const defects: string[] = []
  for (const [key, source] of english) {
    if (!isForkKey(key)) continue
    const message = messages.get(key)
    if (message === undefined) {
      defects.push(`${key}: missing`)
      continue
    }
    if (message.trim() === '') defects.push(`${key}: empty`)
    if (message.includes('@')) defects.push(`${key}: contains @`)
    if (message.includes('<')) defects.push(`${key}: contains <`)
    if (message.includes(' | ') && !source.includes(' | ')) defects.push(`${key}: plural forms`)
    if (/[{}]/.test(message.replace(VARIABLE, ''))) defects.push(`${key}: orphan brace`)
    const expected = variables(source).join(', ')
    const actual = variables(message).join(', ')
    if (actual !== expected) defects.push(`${key}: variables [${actual}], expected [${expected}]`)
  }
  return defects
}

function strayForkKeys(english: Catalog, messages: Catalog): string[] {
  return [...messages.keys()].filter((key) => isForkKey(key) && !english.has(key))
}

function pluralFormDefects(english: Catalog, messages: Catalog, formCount: number): string[] {
  const defects: string[] = []
  for (const [key, source] of english) {
    if (!source.includes(' | ')) continue
    const message = messages.get(key)
    if (message === undefined) {
      if (isForkKey(key)) defects.push(`${key}: missing`)
      continue
    }
    const actual = message.split(' | ').length
    if (actual !== formCount) defects.push(`${key}: ${actual} forms, expected ${formCount}`)
  }
  return defects
}

const englishMessages = flatMessages('en')

describe('i18n plural forms', () => {
  it('gives every plural message the forms its locale uses', () => {
    expect([...englishMessages.values()].some((message) => message.includes(' | '))).toBe(true)

    const mismatches: string[] = []
    for (const locale of otherLocales) {
      const expected = pluralForms(locale).length
      for (const defect of pluralFormDefects(englishMessages, flatMessages(locale), expected)) {
        mismatches.push(`${locale} ${defect}`)
      }
    }
    expect(mismatches).toEqual([])
  })

  it('skips a missing upstream plural but not a missing fork plural', () => {
    const english = new Map([
      ['activities.list.count', '{n} activity | {n} activities'],
      ['activities.track.laps', '{count} lap | {count} laps'],
    ])
    expect(pluralFormDefects(english, new Map(), 2)).toEqual(['activities.track.laps: missing'])
  })
})

describe('i18n fork texts', () => {
  it('recognises the fork keys and leaves upstream keys alone', () => {
    expect(isForkKey('trainingStatus.fitness.title')).toBe(true)
    expect(isForkKey('nav.trainingStatus')).toBe(true)
    expect(isForkKey('activities.laps.intensities.fast')).toBe(true)
    expect(isForkKey('activities.laps.cadence')).toBe(true)
    expect(isForkKey('activities.streams.zoomHint')).toBe(true)
    expect(isForkKey('activities.laps.title')).toBe(false)
    expect(isForkKey('activities.streams.pace')).toBe(false)
    expect(isForkKey('nav.home')).toBe(false)
  })

  it.each<[string, string | undefined, string, string]>([
    ['a missing key', undefined, 'Track', 'missing'],
    ['an empty value', ' ', 'Track', 'empty'],
    ['an @', 'Piste @:x', 'Track', 'contains @'],
    ['a <', 'Piste <b>', 'Track', 'contains <'],
    ['plural forms in a plain message', 'Piste | Pistes', 'Track', 'plural forms'],
    ['an orphan brace', '{name} }', '{name}', 'orphan brace'],
    ['an extra variable', '{name} {lap}', '{name}', 'variables [lap, name], expected [name]'],
    ['a missing variable', 'Piste', '{name}', 'variables [], expected [name]'],
  ])('flags %s', (_case, message, source, defect) => {
    const english: Catalog = new Map([['activities.track.track', source]])
    const messages: Catalog = new Map()
    if (message !== undefined) messages.set('activities.track.track', message)
    expect(forkTextDefects(english, messages)).toEqual([`activities.track.track: ${defect}`])
  })

  it('accepts a plural whose forms share out the variables', () => {
    const english: Catalog = new Map([['trainingStatus.n', '{n} day | {n} days']])
    const messages: Catalog = new Map([['trainingStatus.n', 'one day | {n} days | {n} days']])
    expect(forkTextDefects(english, messages)).toEqual([])
  })

  it('leaves upstream texts unchecked', () => {
    const english = new Map([
      ['activities.laps.title', 'Laps'],
      ['activities.streams.pace', '{unit}'],
    ])
    const messages = new Map([
      ['activities.streams.pace', '<b>'],
      ['activities.laps.extra', 'x'],
    ])
    expect(forkTextDefects(english, messages)).toEqual([])
    expect(strayForkKeys(english, messages)).toEqual([])
  })

  it('flags a fork key English does not have', () => {
    const english = new Map([['trainingStatus.title', 'Training status']])
    const messages = new Map([
      ['trainingStatus.title', 'Forme'],
      ['trainingStatus.old', 'Ancien'],
    ])
    expect(strayForkKeys(english, messages)).toEqual(['trainingStatus.old'])
  })

  it.each(otherLocales)('locale "%s" carries every fork text, sound', (locale) => {
    const messages = flatMessages(locale)
    expect(forkTextDefects(englishMessages, messages)).toEqual([])
    expect(strayForkKeys(englishMessages, messages)).toEqual([])
  })
})

function untranslatedLocales(): string[] {
  return JSON.parse(readFileSync(resolve(localesDir, '../untranslated-locales.json'), 'utf8'))
}

const I18N_RULE = '.agents/skills/endurain-frontend/references/i18n.md'
const BORROWED_PREFIX = 'trainingStatus.strength.exercises.'

function wordCount(message: string): number {
  return message.replace(/\{[^{}]*\}/g, ' ').match(/\p{L}{2,}/gu)?.length ?? 0
}

function unknownRegistryCodes(registry: string[], locales: string[]): string[] {
  return registry.filter((code) => !locales.includes(code))
}

function englishSentences(
  english: Catalog,
  messages: Catalog,
  locale: string,
  registry: string[],
): string[] {
  if (registry.includes(locale)) return []
  const defects: string[] = []
  for (const [key, source] of english) {
    if (!isForkKey(key) || key.startsWith(BORROWED_PREFIX)) continue
    if (messages.get(key) === source && wordCount(source) >= 3) {
      defects.push(`${locale} ${key}: same as English, see ${I18N_RULE}`)
    }
  }
  return defects
}

describe('i18n untranslated locales', () => {
  const english: Catalog = new Map([
    ['trainingStatus.fitness.title', 'Your fitness today'],
    ['trainingStatus.week.title', 'This week'],
    ['trainingStatus.pace', '{pace} at {hr}'],
    ['trainingStatus.strength.exercises.side_plank', 'Side plank with reach'],
  ])

  it('flags a sentence left in English in a translated locale', () => {
    expect(englishSentences(english, english, 'fr', [])).toEqual([
      `fr trainingStatus.fitness.title: same as English, see ${I18N_RULE}`,
    ])
  })

  it('lets an exercise name stay in English', () => {
    const exercise: Catalog = new Map([
      ['trainingStatus.strength.exercises.side_plank', 'Side plank with reach'],
    ])
    expect(englishSentences(exercise, exercise, 'fr', [])).toEqual([])
  })

  it('leaves a locale of the registry alone', () => {
    expect(englishSentences(english, english, 'de', ['de'])).toEqual([])
  })

  it('flags a registry code that is not a locale of the site', () => {
    expect(unknownRegistryCodes(['de', 'xx'], ['de', 'fr'])).toEqual(['xx'])
  })

  it('names only locales of the site in the real registry', () => {
    expect(untranslatedLocales().length).toBeGreaterThan(0)
    expect(unknownRegistryCodes(untranslatedLocales(), otherLocales)).toEqual([])
  })

  it.each(otherLocales)('locale "%s" leaves no fork sentence in English', (locale) => {
    const registry = untranslatedLocales()
    expect(englishSentences(englishMessages, flatMessages(locale), locale, registry)).toEqual([])
  })
})

// The lock proves a translation was revisited after its English changed, not that it is right.
// `mobile/web/src/locales/messages/` is outside the lock: this suite does not see `mobile/`.
const LOCK_FILE = resolve(localesDir, '../fork-source.lock.json')
// The `--mode` that the `i18n:lock` script of package.json passes to vitest.
const LOCK_MODE = 'i18n-lock'
const LOCK_COMMAND = 'cd frontend && npm run i18n:lock'

type Lock = Record<string, string>

function fingerprint(value: string): string {
  return createHash('sha256').update(value, 'utf8').digest('hex').slice(0, 12)
}

function forkLock(english: Catalog): Lock {
  const lock: Lock = {}
  for (const key of [...english.keys()].filter(isForkKey).sort()) {
    lock[key] = fingerprint(english.get(key) ?? '')
  }
  return lock
}

function lockFileContent(lock: Lock): string {
  const sorted = Object.fromEntries(Object.entries(lock).sort(([a], [b]) => (a < b ? -1 : 1)))
  return `${JSON.stringify(sorted, null, 2)}\n`
}

function lockedLocales(locales: string[], registry: string[]): string[] {
  return locales.filter((locale) => locale !== 'fr' && !registry.includes(locale))
}

function lockDefects(english: Catalog, lock: Lock | undefined, locked: string[]): string[] {
  const write = `\`${LOCK_COMMAND}\`, see ${I18N_RULE}`
  const update = `update the lock with ${write}`
  const retranslate = 'translation in every translated locale'
  if (lock === undefined) {
    if (locked.length === 0) return []
    return [`no lock file while ${locked.join(', ')} is translated: write it with ${write}`]
  }
  const defects: string[] = []
  for (const [key, source] of english) {
    if (!isForkKey(key)) continue
    const pinned = lock[key]
    if (pinned === undefined) {
      defects.push(`${key}: not in the lock: write its ${retranslate}, then ${update}`)
    } else if (pinned !== fingerprint(source)) {
      defects.push(
        `the English text of \`${key}\` changed: rewrite its ${retranslate}, then ${update}`,
      )
    }
  }
  for (const key of Object.keys(lock)) {
    if (!english.has(key)) defects.push(`${key}: in the lock but gone from English: ${update}`)
  }
  return defects
}

describe('i18n fork source lock', () => {
  const before: Catalog = new Map([
    ['trainingStatus.title', 'Training status'],
    ['trainingStatus.week.title', 'This week'],
    ['activities.laps.title', 'Laps'],
  ])
  const lock = forkLock(before)

  it('fingerprints a value in 12 hex digits', () => {
    expect(fingerprint('Training status')).toBe('69801072c634')
    expect(fingerprint('Training status')).not.toBe(fingerprint('Training load'))
  })

  it('writes the fork keys sorted, two spaces, final newline', () => {
    expect(lockFileContent({ b: '2', a: '1' })).toBe('{\n  "a": "1",\n  "b": "2"\n}\n')
    expect(Object.keys(lock)).toEqual(['trainingStatus.title', 'trainingStatus.week.title'])
  })

  it('flags a fork text whose English changed', () => {
    const after = new Map(before).set('trainingStatus.week.title', 'Your week')
    expect(lockDefects(after, lock, ['de'])).toEqual([
      'the English text of `trainingStatus.week.title` changed: rewrite its translation in every ' +
        `translated locale, then update the lock with \`${LOCK_COMMAND}\`, see ${I18N_RULE}`,
    ])
  })

  it('flags a fork text missing from the lock', () => {
    const after = new Map(before).set('trainingStatus.week.days', 'Days')
    expect(lockDefects(after, lock, ['de'])).toEqual([
      'trainingStatus.week.days: not in the lock: write its translation in every translated ' +
        `locale, then update the lock with \`${LOCK_COMMAND}\`, see ${I18N_RULE}`,
    ])
  })

  it('flags a lock key English no longer has', () => {
    const after = new Map(before)
    after.delete('trainingStatus.week.title')
    expect(lockDefects(after, lock, ['de'])).toEqual([
      'trainingStatus.week.title: in the lock but gone from English: ' +
        `update the lock with \`${LOCK_COMMAND}\`, see ${I18N_RULE}`,
    ])
  })

  it('leaves the upstream texts out of the lock', () => {
    const after = new Map(before).set('activities.laps.title', 'Lap list')
    expect(lockDefects(after, lock, ['de'])).toEqual([])
  })

  it('locks every translated locale but French', () => {
    expect(lockedLocales(['de', 'fr', 'it'], ['it'])).toEqual(['de'])
    expect(lockedLocales(['de', 'fr'], ['de'])).toEqual([])
  })

  it('wants the lock once a locale other than French is translated', () => {
    expect(lockDefects(before, undefined, ['de'])).toEqual([
      `no lock file while de is translated: write it with \`${LOCK_COMMAND}\`, see ${I18N_RULE}`,
    ])
  })

  it('needs no lock while only French is translated', () => {
    expect(lockDefects(before, undefined, [])).toEqual([])
  })

  it('accepts the lock built from the current English', () => {
    const roundTrip = JSON.parse(lockFileContent(forkLock(englishMessages)))
    expect(lockDefects(englishMessages, roundTrip, ['de'])).toEqual([])
  })

  it('holds the English fork texts to the lock', () => {
    if (import.meta.env.MODE === LOCK_MODE) {
      writeFileSync(LOCK_FILE, lockFileContent(forkLock(englishMessages)))
    }
    const lock = existsSync(LOCK_FILE) ? JSON.parse(readFileSync(LOCK_FILE, 'utf8')) : undefined
    const locked = lockedLocales(otherLocales, untranslatedLocales())
    expect(lockDefects(englishMessages, lock, locked)).toEqual([])
  })
})
