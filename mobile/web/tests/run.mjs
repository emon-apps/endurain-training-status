// End-to-end checks at phone size against tests/mock-server.mjs.
// Run inside the Playwright image, see README ("Checks").
// TESTS_SELECTION, a JavaScript regular expression, plays only the checks whose name matches, after
// the login ones. The checks are not independent: they share the session, the offline cache, the
// mock server's memory and the zoom. Those that say "never opened", those of the home cache and those
// that chain versions mean something only after what ran before them: select their whole family with
// a wider pattern. A selection is never the suite.
import { spawn } from 'node:child_process'
import { existsSync, mkdirSync, readdirSync, readFileSync } from 'node:fs'
import { createRequire } from 'node:module'

const require = createRequire(import.meta.url)
const { chromium } = require(process.env.PLAYWRIGHT_MODULE ?? 'playwright-core')

const BASE = 'http://localhost:4180'
const SHOTS = new URL('../screenshots/', import.meta.url).pathname
mkdirSync(SHOTS, { recursive: true })

const results = []
let failed = false

// the login every other check runs behind, played whatever the selection
const PREAMBLE = new Set([
  'first launch asks for the server',
  'a valid server leads to the login screen',
  'login reaches home with activities',
])
let selection = null
if (process.env.TESTS_SELECTION) {
  try {
    selection = new RegExp(process.env.TESTS_SELECTION)
  } catch (error) {
    console.log(`-- TESTS_SELECTION is not a JavaScript regular expression: ${error.message}`)
    process.exit(4)
  }
}
let selected = 0

async function check(name, fn) {
  if (selection && !PREAMBLE.has(name)) {
    if (!selection.test(name)) return
    selected += 1
  }
  const started = Date.now()
  try {
    await fn()
    results.push(`ok    ${name} (${Date.now() - started} ms)`)
  } catch (error) {
    failed = true
    results.push(`FAIL  ${name}: ${String(error.message ?? error).split('\n')[0]}`)
  }
}

// Only web/ is mounted in this container: the site's languages and registry are read from the copy
// of frontend/src that the build mirrors into upstream/.
const APP_MESSAGES = new URL('../src/locales/messages/', import.meta.url)
const SITE_I18N = new URL('../upstream/src/i18n/', import.meta.url)
const I18N_RULE = '.agents/skills/endurain-frontend/references/i18n.md'
const MESSAGE_VARIABLE = /\{([A-Za-z_]\w*)\}/g

function flatMessages(value, path = '', out = new Map()) {
  if (typeof value === 'string') out.set(path, value)
  else if (value && typeof value === 'object') {
    for (const [key, child] of Object.entries(value)) flatMessages(child, path ? `${path}.${key}` : key, out)
  }
  return out
}

// union over the forms of a plural: a form may spell the number out
const messageVariables = (message) =>
  [...new Set([...message.matchAll(MESSAGE_VARIABLE)].map((match) => match[1]))].sort().join(', ')

// must count as `pluralForms` of frontend/src/i18n/index.ts
function pluralFormCount(locale) {
  const rules = new Intl.PluralRules(locale)
  const used = new Set()
  for (let n = 0; n <= 1000; n++) used.add(rules.select(n))
  return used.size
}

const wordCount = (message) => message.replace(/\{[^{}]*\}/g, ' ').match(/\p{L}{2,}/gu)?.length ?? 0

function appMessageDefects(messages, locales, registry) {
  const defects = []
  const english = flatMessages(messages.en ?? {})
  for (const [locale, file] of Object.entries(messages)) {
    if (!locales.includes(locale)) defects.push(`${locale}: not a language of the site`)
    const flat = flatMessages(file)
    const forms = pluralFormCount(locale)
    const translated = locale !== 'en' && !registry.includes(locale)
    for (const key of flat.keys()) if (!english.has(key)) defects.push(`${locale} ${key}: not in en.json`)
    for (const [key, source] of english) {
      const at = `${locale} ${key}`
      const message = flat.get(key)
      if (message === undefined) {
        defects.push(`${at}: missing`)
        continue
      }
      if (message.trim() === '') defects.push(`${at}: empty`)
      if (message.includes('@')) defects.push(`${at}: contains @`)
      if (message.includes('<')) defects.push(`${at}: contains <`)
      if (source.includes(' | ')) {
        const count = message.split(' | ').length
        if (count !== forms) defects.push(`${at}: ${count} forms, expected ${forms}`)
      } else if (message.includes(' | ')) defects.push(`${at}: plural forms`)
      if (/[{}]/.test(message.replace(MESSAGE_VARIABLE, ''))) defects.push(`${at}: orphan brace`)
      const expected = messageVariables(source)
      const actual = messageVariables(message)
      if (actual !== expected) defects.push(`${at}: variables [${actual}], expected [${expected}]`)
      if (translated && message === source && wordCount(source) >= 3) defects.push(`${at}: same as English`)
    }
  }
  for (const locale of locales) {
    if (!registry.includes(locale) && !(locale in messages)) defects.push(`${locale}: no file in src/locales/messages/`)
  }
  return defects
}

function readAppMessages() {
  const files = readdirSync(APP_MESSAGES).filter((file) => file.endsWith('.json'))
  return Object.fromEntries(
    files.map((file) => [file.slice(0, -'.json'.length), JSON.parse(readFileSync(new URL(file, APP_MESSAGES), 'utf8'))]),
  )
}

const siteLocales = () =>
  readdirSync(new URL('locales/', SITE_I18N), { withFileTypes: true })
    .filter((entry) => entry.isDirectory())
    .map((entry) => entry.name)

const setMode = (mode) => fetch(`${BASE}/__mock/mode?m=${mode}`).then((r) => r.text())
const mockLog = () => fetch(`${BASE}/__mock/log`).then((r) => r.json())
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

const server = spawn(process.execPath, [new URL('./mock-server.mjs', import.meta.url).pathname], {
  stdio: 'inherit',
  env: { ...process.env, PORT: '4180' },
})
await sleep(800)

const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH || undefined,
})
const context = await browser.newContext({
  viewport: { width: 390, height: 844 },
  deviceScaleFactor: 2,
  isMobile: true,
  hasTouch: true,
  locale: 'fr-FR',
  timezoneId: 'Europe/Paris',
  colorScheme: 'light',
})
const page = await context.newPage()
// every address the page showed, in-app moves included: a check that needs a page never opened reads it here
const visited = []
page.on('framenavigated', (frame) => {
  if (frame === page.mainFrame()) visited.push(frame.url())
})
const consoleErrors = []
page.on('pageerror', (error) => consoleErrors.push(String(error)))
page.on('console', (message) => {
  if (message.type() === 'error' && !/Failed to load resource|net::ERR/.test(message.text())) {
    consoleErrors.push(message.text().slice(0, 300))
  }
})

const shot = (name) => page.screenshot({ path: `${SHOTS}${name}.png` })
// The tabs drawn beside the tab shown are `inert`: a check reads and taps the tab shown, never one beside it.
const shownOnly = (selector) => `${selector}:not([inert] *)`
const text = (value) => page.getByText(value, { exact: false }).and(page.locator(shownOnly('*'))).first()
const watchState = () => page.locator(shownOnly('[data-test="watch-state"]')).first()

// upstream's ErrorBoundary replaces a crashed page with an alert block
async function pageRendered(label) {
  if ((await page.locator('main [role="alert"] h2').count()) > 0) {
    throw new Error(`${label}: the page crashed (error boundary shown)`)
  }
}

// on a page longer than the screen, both bars must stay on screen
async function barsPinned(label) {
  await page.evaluate(() => window.scrollTo(0, 300))
  await sleep(200)
  const boxes = await page.evaluate(() => {
    const top = document.querySelector('header').getBoundingClientRect()
    const bottom = document.querySelector('nav[aria-label]').getBoundingClientRect()
    return { top: top.top, bottom: bottom.bottom, height: window.innerHeight, scrolled: window.scrollY }
  })
  await page.evaluate(() => window.scrollTo(0, 0))
  if (boxes.scrolled < 100) throw new Error(`${label}: page did not scroll, cannot check the bars`)
  if (Math.abs(boxes.top) > 1 || Math.abs(boxes.bottom - boxes.height) > 1) {
    throw new Error(`${label}: bars not pinned (${JSON.stringify(boxes)})`)
  }
}

// images served by the backend (map previews, avatar): shown, and none broken
async function serverImagesShown(label, pattern, atLeast) {
  const deadline = Date.now() + 6000
  let state = { shown: 0, broken: [] }
  for (;;) {
    state = await page.evaluate((needle) => {
      const images = [...document.querySelectorAll('img')].filter((image) =>
        (image.dataset.serverSrc ?? image.getAttribute('src') ?? '').includes(needle),
      )
      images[0]?.scrollIntoView({ block: 'center' })
      return {
        shown: images.filter((image) => image.complete && image.naturalWidth > 0).length,
        broken: images
          .filter((image) => image.complete && image.naturalWidth === 0)
          .map((image) => image.getAttribute('src')),
      }
    }, pattern)
    if (state.shown >= atLeast && state.broken.length === 0) break
    if (Date.now() > deadline) {
      throw new Error(`${label}: ${state.shown} shown, ${state.broken.length} broken (${state.broken[0] ?? '-'})`)
    }
    await sleep(300)
  }
  await page.evaluate(() => window.scrollTo(0, 0))
}

// the strength sessions of the week, their settings card, and the PUTs of those settings
const strengthRows = () => page.locator(shownOnly('a[href*="#/training-status/strength/"]'))
const strengthRow = (slot) => page.locator(shownOnly(`a[href$="#/training-status/strength/${slot}"]`))
const strengthBlocks = () => page.locator(shownOnly('[data-test="block"]'))
const renfoCard = () => page.locator('[data-slot="card"]', { hasText: 'Mon renfo' })
const mockRecord = (key) => fetch(`${BASE}/__mock/record?key=${key}`).then((r) => r.json())
const strengthPuts = async (since) =>
  (await mockLog()).filter((e) => e.method === 'PUT' && e.path === '/training_status/strength-settings' && e.at >= since)
const putLine = (writes) =>
  writes.map((e) => `PUT ${e.body} If-Match ${e.headers?.['if-match'] ?? 'none'} -> ${e.status}`).join('; ') || 'none'

async function twoStrengthRows(label) {
  try {
    await strengthRows().first().waitFor({ timeout: 10_000 })
  } catch {
    throw new Error(`${label}: no strength row in the week`)
  }
  const count = await strengthRows().count()
  if (count !== 2) throw new Error(`${label}: ${count} strength rows in the week, not 2`)
}

async function strengthPageShown(label) {
  try {
    await strengthBlocks().first().waitFor({ timeout: 10_000 })
  } catch {
    const main = (await page.locator('main').innerText().catch(() => '')).replace(/\s+/g, ' ').slice(0, 160)
    throw new Error(`${label}: no block on ${page.url()} (page: "${main}")`)
  }
  const blocks = await strengthBlocks().count()
  if (blocks !== 5) throw new Error(`${label}: ${blocks} blocks, not the 5 of session B`)
}

// ---- real touch gestures, and the weeks around this one turned by their arrows ------------
// `page.touchscreen` only taps: a swipe or a pinch goes through the browser's own touch input.
const cdp = await context.newCDPSession(page)
const touches = (type, points) =>
  cdp.send('Input.dispatchTouchEvent', { type, touchPoints: points.map(([x, y], id) => ({ x, y, id })) })

/** Fingers put down one after the other, moved together in small steps, then lifted. */
async function gesture(fingers) {
  const steps = 10
  const at = (k) => fingers.map(({ from, to }) => [from[0] + ((to[0] - from[0]) * k) / steps, from[1] + ((to[1] - from[1]) * k) / steps])
  for (let n = 1; n <= fingers.length; n += 1) await touches('touchStart', at(0).slice(0, n))
  for (let k = 1; k <= steps; k += 1) {
    await touches('touchMove', at(k))
    await sleep(16)
  }
  await touches('touchEnd', [])
  await sleep(300)
}

const weekNav = () => page.locator(shownOnly('nav[aria-label="Semaines"]'))
const weekPager = () => page.locator(shownOnly('div:has(> nav[aria-label="Semaines"])'))

/** One tap on the arrow of the row of weeks, `'next'` or `'previous'`, once it can be tapped. */
async function tapWeekArrow(direction) {
  await weekNav().waitFor({ timeout: 10_000 })
  const name = direction === 'next' ? 'Semaine suivante' : 'Semaine précédente'
  await weekNav().getByRole('button', { name }).tap({ timeout: 10_000 })
}

/** Waits for the address to name `week`, or no week at all for null. */
async function weekShown(week, label) {
  const started = Date.now()
  for (;;) {
    const url = page.url()
    if (week ? url.includes(`week=${week}`) : !url.includes('week=')) return
    if (Date.now() - started > 6000) throw new Error(`${label}: the address is ${url}, not week ${week ?? '(this one)'}`)
    await sleep(200)
  }
}

const addDays = (day, days) => {
  const date = new Date(`${day}T00:00:00Z`)
  date.setUTCDate(date.getUTCDate() + days)
  return date.toISOString().slice(0, 10)
}
// This week as the status gives it: the fixture's, not today's.
const thisMonday = (() => {
  const fixture = process.env.TRAINING_STATUS_FIXTURE ?? ''
  return existsSync(fixture) ? JSON.parse(readFileSync(fixture, 'utf8')).suggestion?.week?.start : null
})()
const weekOf = (n) => addDays(thisMonday, 7 * n)
const setAhead = (m) => fetch(`${BASE}/__mock/ahead?m=${m}`).then((r) => r.text())

// Each box's last child: on how many lines it is laid; and each of its words: on how many lines, and whether it leaves
// the box's content.
function labelWords(boxes) {
  return boxes.evaluateAll((all) =>
    all.map((box) => {
      const rect = box.getBoundingClientRect()
      const style = getComputedStyle(box)
      const left = rect.left + parseFloat(style.borderLeftWidth) + parseFloat(style.paddingLeft)
      const right = rect.right - parseFloat(style.borderRightWidth) - parseFloat(style.paddingRight)
      const node = box.lastElementChild.firstChild
      const words = [...node.data.matchAll(/\S+/g)].map((match) => {
        const range = document.createRange()
        range.setStart(node, match.index)
        range.setEnd(node, match.index + match[0].length)
        const rects = [...range.getClientRects()]
        return {
          word: match[0],
          lines: new Set(rects.map((r) => Math.round(r.top))).size,
          width: Math.round(range.getBoundingClientRect().width),
          outside: rects.some((r) => r.left < left - 0.5 || r.right > right + 0.5),
        }
      })
      const whole = document.createRange()
      whole.selectNodeContents(node)
      const lines = new Set([...whole.getClientRects()].map((r) => Math.round(r.top))).size
      return { text: node.data.trim(), room: Math.round(right - left), lines, words }
    }),
  )
}

function cutWords(boxes) {
  const faults = []
  for (const box of boxes) {
    for (const w of box.words) {
      if (w.lines > 1) faults.push(`"${w.word}" on ${w.lines} lines (${w.width}px in ${box.room}px)`)
      else if (w.outside) faults.push(`"${w.word}" leaves its box (${w.width}px in ${box.room}px)`)
    }
  }
  return faults
}

// The six tab labels of a language as its file of the site names them, in the order of `trainingStatusNav.ts`.
const TAB_KEYS = ['overview', 'week', 'planning', 'load', 'predictions', 'fitness']
function tabLabels(language) {
  const { nav } = JSON.parse(readFileSync(new URL(`locales/${language}/trainingStatus.json`, SITE_I18N), 'utf8'))
  return TAB_KEYS.map((key) => nav[key])
}

// The training status tabs on a small screen, with each tab lit in turn: these labels, side by side on one row
// inside the screen, each on one line, no word cut, and a row whose height does not change with the lit tab.
async function tabsFit(labels, label) {
  await page.goto(`${BASE}/index.html#/training-status/overview`)
  const tabs = page.locator('main nav[aria-label]').first().locator('a')
  await tabs.first().waitFor({ timeout: 10_000 }).catch(() => {})
  await page.evaluate(() => document.fonts.ready)
  const heights = []
  for (const [lit, litLabel] of labels.entries()) {
    const where = `${label}, "${litLabel}" lit`
    await tabs.nth(lit).click()
    const litTab = page.locator('main nav[aria-label]').first().locator('a[aria-current="page"]', { hasText: litLabel })
    await litTab.waitFor({ timeout: 10_000 }).catch(() => {
      throw new Error(`${where}: the tab is not lit after a tap`)
    })
    await page.evaluate(() => document.fonts.ready)
    const shown = await labelWords(tabs)
    const texts = shown.map((tab) => tab.text)
    if (texts.join('|') !== labels.join('|')) throw new Error(`${where}: tabs [${texts.join(', ')}], not [${labels.join(', ')}]`)
    const boxes = await tabs.evaluateAll((all) => all.map((a) => a.getBoundingClientRect()).map((r) => ({ top: Math.round(r.top), left: r.left, right: r.right })))
    const viewport = page.viewportSize().width
    const faults = cutWords(shown)
    for (const tab of shown) if (tab.lines > 1) faults.push(`"${tab.text}" on ${tab.lines} lines (${tab.room}px)`)
    if (new Set(boxes.map((b) => b.top)).size > 1) faults.push(`tabs at top ${boxes.map((b) => b.top).join('/')}px`)
    const outside = boxes.findIndex((b) => b.left < 0 || b.right > viewport + 0.5)
    if (outside >= 0) faults.push(`"${texts[outside]}" outside the ${viewport}px screen`)
    if (faults.length) throw new Error(`${where}: ${faults.join('; ')}`)
    await noSideScroll(where)
    heights.push(await page.locator('main nav[aria-label]').first().evaluate((nav) => Math.round(nav.getBoundingClientRect().height)))
  }
  if (new Set(heights).size > 1) {
    throw new Error(`${label}: the row is ${heights.map((h, i) => `${h}px with "${labels[i]}" lit`).join(', ')}`)
  }
}

async function noSideScroll(label) {
  const width = await page.evaluate(() => document.documentElement.scrollWidth)
  const viewport = page.viewportSize().width
  if (width > viewport) throw new Error(`${label}: page is ${width}px wide in a ${viewport}px viewport`)
}

// offline before the prefetch is done, it would not run again for 30 min
async function prefetchDone() {
  const started = Date.now()
  for (;;) {
    const warmed = (await mockLog()).some(
      (e) => e.path.split('?')[0] === '/activities/0b7a0c1e-0000-4000-8000-000000000101/streams',
    )
    if (warmed && (await page.locator('header[data-prefetching]').count()) === 0) return
    if (Date.now() - started > 60_000) throw new Error('the prefetch did not finish')
    await sleep(500)
  }
}

// the home card of the day: the fixture's verdict, and a line for its first day
const homeCard = () => page.locator(shownOnly('main a:has([data-test="home-today-session"])'))
async function homeCardShown(where) {
  const card = homeCard()
  try {
    await card.waitFor({ timeout: 10_000 })
  } catch {
    const asked = (await mockLog()).filter((e) => e.method === 'GET' && e.path === '/training_status').length
    throw new Error(`${where}: no card of the day on the home page (GET /training_status seen ${asked} time(s))`)
  }
  if (!(await card.getByText('Charge en hausse', { exact: true }).isVisible())) {
    throw new Error(`${where}: the card does not show the verdict "Charge en hausse": "${(await card.innerText()).replace(/\s+/g, ' ')}"`)
  }
  const session = card.locator('[data-test="home-today-session"]')
  if (!(await session.isVisible()) || !(await session.innerText()).trim()) {
    throw new Error(`${where}: the card shows no session of the day`)
  }
}

// The day the app rates, in the page's time zone; today's rating is versioned per day by the simulator.
const ratingDay = await page.evaluate(() => {
  const now = new Date()
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
})
const fatigueKey = `fatigue/${ratingDay}`
const fatiguePath = `/training_status/fatigue/${ratingDay}`

// ---- the state of mind: one versioned record, written at once, never queued -------------
const intentCard = () =>
  page.locator('[data-slot="card"]', { has: page.getByRole('group', { name: "État d'esprit" }) })
const intentLog = async (method, since = 0) =>
  (await mockLog()).filter((e) => e.method === method && e.path === '/training_status/intent' && e.at >= since)
const pressedIntent = async () =>
  (await intentCard().locator('button[aria-pressed="true"]').allInnerTexts()).join(', ') || 'none'

async function intentShows(label, what) {
  const started = Date.now()
  for (;;) {
    if ((await intentCard().count()) && (await pressedIntent()) === label) return
    if (Date.now() - started > 8000) {
      const shown = (await intentCard().count()) ? `"${await pressedIntent()}" pressed` : 'no card'
      throw new Error(`${what}: the state of mind card shows ${shown}, not "${label}"`)
    }
    await sleep(200)
  }
}

async function intentButton(label) {
  const button = intentCard().getByRole('button', { name: label, exact: true })
  await button.waitFor({ timeout: 8000 })
  await button.scrollIntoViewIfNeeded()
  const ready = Date.now()
  while (!(await button.isEnabled())) {
    if (Date.now() - ready > 8000) throw new Error(`"${label}" stayed disabled`)
    await sleep(100)
  }
  return button
}

// taps a choice and returns the one PUT it sent, with the answer
async function chooseIntent(label) {
  const button = await intentButton(label)
  const started = Date.now()
  const answered = page.waitForResponse(
    (r) => r.request().method() === 'PUT' && r.url().endsWith('/training_status/intent'),
    { timeout: 8000 },
  )
  await button.click()
  const response = await answered
  await sleep(300)
  const writes = await intentLog('PUT', started)
  const sent = writes.at(-1)
  return {
    status: response.status(),
    count: writes.length,
    ifMatch: sent?.headers?.['if-match'] ?? 'none',
    intent: JSON.parse(sent?.body || '{}').intent,
  }
}

// a half 45 days after the status's day sits in its specific weeks, whatever the weekday
const goalDay = (() => {
  const fixture = process.env.TRAINING_STATUS_FIXTURE ?? ''
  const day = existsSync(fixture) ? JSON.parse(readFileSync(fixture, 'utf8')).suggestion?.day : null
  if (!day) return null
  const race = new Date(`${day}T12:00:00Z`)
  race.setUTCDate(race.getUTCDate() + 45)
  return race.toISOString().slice(0, 10)
})()
const NEVER_OPENED =
  'offline: "Mon renfo", the state of mind, the session days, the race and the first threshold show on a settings page never opened online'
// the first threshold the fixture's balance was split with, which the simulated server holds
const givenEasyHr = (() => {
  const fixture = process.env.TRAINING_STATUS_FIXTURE ?? ''
  return existsSync(fixture) ? JSON.parse(readFileSync(fixture, 'utf8')).balance?.easy_hr_given : null
})()

try {
  // a rating another device gave today before this phone signs in: the phone learns it from the prefetch alone
  await fetch(`${BASE}/__mock/advance?key=${fatigueKey}`, { method: 'POST', body: JSON.stringify({ rating: 2 }) })
  // the same for the state of mind, which the settings page alone shows
  await fetch(`${BASE}/__mock/advance?key=intent`, { method: 'POST', body: JSON.stringify({ intent: 'maintain' }) })
  // and for a race, taken off again by that check: left on, it would stand in the way of the later race checks
  if (goalDay && (!selection || selection.test(NEVER_OPENED))) {
    const half = { day: goalDay, kind: 'half', distance_m: 21097.5, ascent_m: null, target_seconds: null }
    await fetch(`${BASE}/__mock/advance?key=goal`, { method: 'POST', body: JSON.stringify(half) })
  }

  await check('first launch asks for the server', async () => {
    await page.goto(`${BASE}/index.html`)
    await page.getByTestId('server-setup').waitFor({ timeout: 10_000 })
    await shot('01-setup-light')
    await page.locator('#server-address').fill('http://localhost:4199')
    await page.locator('button[type=submit]').click()
    await page.getByTestId('server-error').waitFor({ timeout: 15_000 })
  })

  await check('a valid server leads to the login screen', async () => {
    // the API on another site than the page, as on the phone (see mock-server.mjs)
    await page.locator('#server-address').fill('http://127.0.0.1:4181/')
    await page.locator('button[type=submit]').click()
    await page.locator('#login-username').waitFor({ timeout: 20_000 })
    await shot('02-login-light')
  })

  await check('login reaches home with activities', async () => {
    await page.locator('#login-username').fill('Test')
    await page.locator('#login-password').fill('secret')
    await page.locator('button[type=submit]').click()
    await text('Sortie du matin').waitFor({ timeout: 15_000 })
    await noSideScroll('home')
    await barsPinned('home')
    await shot('03-home-online-light')
  })

  await check('home card: after login, the home shows the verdict and the session of the day', async () => {
    await page.goto(`${BASE}/index.html#/`)
    await homeCardShown('online')
    await noSideScroll('home')
    await barsPinned('home')
  })

  await check('home card: offline, the home opened from the cache still shows it', async () => {
    await prefetchDone()
    await setMode('refuse')
    try {
      await page.goto(`${BASE}/index.html#/`)
      await page.reload()
      await text('Sortie du matin').waitFor({ timeout: 4000 })
      await page.getByTestId('offline-banner').waitFor({ timeout: 9000 })
      await homeCardShown('offline')
      await noSideScroll('home offline')
    } finally {
      await setMode('ok')
      await page.reload()
      await page.getByTestId('offline-banner').waitFor({ state: 'detached', timeout: 10_000 })
    }
  })

  {
    const english = { app: { title: 'Connect your server', pending: '{count} change | {count} changes' }, sync: 'Sync' }
    const french = { app: { title: 'Connecter le serveur', pending: '{count} modification | {count} modifications' }, sync: 'Sync' }
    const defects = (fr, locales = ['en', 'fr', 'de']) => appMessageDefects({ en: english, fr }, locales, ['de'])
    // on one line: `check` reports only the first line of an error
    const sameDefects = (actual, expected) => {
      if (JSON.stringify(actual) !== JSON.stringify(expected)) {
        throw new Error(`defects ${JSON.stringify(actual)}, expected ${JSON.stringify(expected)}`)
      }
    }
    const withApp = (app) => ({ ...french, app: { ...french.app, ...app } })

    await check('app messages: sound files give no defect', () => {
      sameDefects(defects(french), [])
    })
    await check('app messages: a key missing', () => {
      sameDefects(defects({ ...french, app: { pending: french.app.pending } }), ['fr app.title: missing'])
    })
    await check('app messages: a variable misspelt', () => {
      sameDefects(defects(withApp({ pending: '{cuont} modification | {count} modifications' })), [
        'fr app.pending: variables [count, cuont], expected [count]',
      ])
    })
    await check('app messages: three plural forms in a two-form language', () => {
      sameDefects(defects(withApp({ pending: '{count} a | {count} b | {count} c' })), [
        'fr app.pending: 3 forms, expected 2',
      ])
    })
    await check('app messages: no file for a language outside the registry', () => {
      sameDefects(defects(french, ['en', 'fr', 'de', 'it']), ['it: no file in src/locales/messages/'])
    })
    await check('app messages: a three-word sentence left in English', () => {
      sameDefects(defects(withApp({ title: english.app.title })), ['fr app.title: same as English'])
    })
    await check('app messages: a file that is not a language of the site', () => {
      sameDefects(appMessageDefects({ en: english, xx: english }, ['en'], ['xx']), ['xx: not a language of the site'])
    })
    await check('app messages: the real files hold to the rule', () => {
      const messages = readAppMessages()
      const locales = siteLocales()
      if (!messages.en || !locales.includes('en')) throw new Error(`no en.json, or no site languages under ${SITE_I18N.pathname}`)
      const registry = JSON.parse(readFileSync(new URL('untranslated-locales.json', SITE_I18N), 'utf8'))
      const found = appMessageDefects(messages, locales, registry)
      if (found.length) throw new Error(`${found.join('; ')} (see ${I18N_RULE})`)
    })
  }

  await check('home: map previews and avatar from the server are shown', async () => {
    await serverImagesShown('previews online', '/thumbnail', 1)
    await serverImagesShown('avatar online', '/photo', 1)
    await page.evaluate(() => document.querySelector('img[data-server-src*="/thumbnail"]')?.scrollIntoView({ block: 'center' }))
    await sleep(300)
    await shot('03b-home-previews-online-light')
    await page.evaluate(() => window.scrollTo(0, 0))
  })

  await check('activity detail renders online', async () => {
    await text('Sortie du matin').click()
    await page.waitForURL(/#\/activity\/0b7a0c1e-0000-4000-8000-000000000103/, { timeout: 10_000 })
    await page.locator('canvas').first().waitFor({ timeout: 15_000 })
    await sleep(800)
    await noSideScroll('activity')
    await shot('04-activity-online-light')
    await page.screenshot({ path: `${SHOTS}04b-activity-online-light-full.png`, fullPage: true })
  })

  await check('activity detail: "Piste…" shows once the server says the run can be locked on a track', async () => {
    const id = '0b7a0c1e-0000-4000-8000-000000000103'
    await page.goto(`${BASE}/index.html#/activity/${id}`)
    await page.reload()
    await page.locator('canvas').first().waitFor({ timeout: 15_000 })
    try {
      await page.getByRole('button', { name: 'Piste…', exact: true }).waitFor({ timeout: 10_000 })
    } catch {
      const asked = (await mockLog()).filter((e) => e.path === `/activities/${id}/track-lock/eligibility`)
      throw new Error(`no "Piste…" button (eligibility reads: ${asked.map((e) => e.status).join(', ') || 'none'})`)
    }
  })

  await check('activity detail: the training analysis link opens the analysis, and its back arrow returns to the activity', async () => {
    // The mock analyses only the run of the fixture's day, which has no activity page: this activity borrows its analysis.
    const id = '0b7a0c1e-0000-4000-8000-000000000103'
    const fixture = process.env.TRAINING_STATUS_FIXTURE ?? ''
    const day = existsSync(fixture) ? JSON.parse(readFileSync(fixture, 'utf8')).suggestion?.day : null
    if (!day) throw new Error(`no suggestion day in the training status fixture at '${fixture}'`)
    const analysed = `0b7a0c1e-0000-4000-8000-0000${day.replaceAll('-', '')}`
    const path = `/training_status/activities/${id}`
    const isAnalysis = (url) => url.pathname.endsWith(path)
    const served = []
    const borrow = async (route) => {
      const response = await route.fetch({ url: route.request().url().replace(id, analysed) })
      served.push(response.status())
      const json = await response.json()
      await route.fulfill({ response, json: { ...json, activity_id: id } })
    }
    await page.route(isAnalysis, borrow)
    try {
      await page.goto(`${BASE}/index.html#/activity/${id}`)
      await page.reload()
      await page.locator('canvas').first().waitFor({ timeout: 15_000 })
      const link = page.locator(shownOnly('main a'), { hasText: "Analyse d'entraînement" })
      await link.waitFor({ timeout: 10_000 }).catch(() => {
        throw new Error(`no "Analyse d'entraînement" link (analysis reads: ${served.join(', ') || 'none'})`)
      })
      await link.tap()
      await page.waitForURL((url) => url.hash === `#/training-status/activity/${id}`, { timeout: 8000 }).catch(() => {
        throw new Error(`the link led to ${page.url()}`)
      })
      await page.locator(shownOnly('main button[aria-label="Retour"]')).first().tap()
      await page.waitForURL((url) => url.hash === `#/activity/${id}`, { timeout: 8000 }).catch(() => {
        throw new Error(`the back arrow from the analysis led to ${page.url()}`)
      })
    } finally {
      await page.unroute(isAnalysis, borrow)
      // the borrowed analysis, stored on the phone, would show where later checks expect this activity unanalysed
      await dropStoredAnswers([path])
      await page.reload()
    }
  })

  await check('training status renders online', async () => {
    await page.locator('nav a[href="#/training-status"]').click()
    await page.waitForURL(/#\/training-status\/overview/, { timeout: 10_000 })
    await page.locator(shownOnly('main h2')).first().waitFor({ timeout: 15_000 })
    await sleep(1500)
    await pageRendered('training status online')
    await page.locator(shownOnly('main h1'), { hasText: "Statut d'entraînement" }).waitFor({ timeout: 3000 }).catch(() => {
      throw new Error('the page is not titled "Statut d\'entraînement"')
    })
    await noSideScroll('training status')
    await shot('05-training-online-light')
    await page.evaluate(() => window.scrollTo(0, 760))
    await sleep(300)
    await shot('05b-training-online-light-scrolled')
    await page.evaluate(() => window.scrollTo(0, 0))
    // the day's suggestion, when the fixture carries one: open its week and its reasons
    const week = page.locator(shownOnly('summary'), { hasText: /dimanche|Sunday/ })
    if (await week.count()) {
      await week.first().click()
      await page.locator(shownOnly('summary'), { hasText: /Pourquoi|Why/ }).nth(1).click().catch(() => {})
      await week.first().scrollIntoViewIfNeeded()
      await sleep(300)
      await noSideScroll('suggestion opened')
      await page.screenshot({ path: `${SHOTS}05c-suggestion-week.png`, fullPage: true })
    }
  })

  // the search this check makes stays in the page's memory, at the versions it was read with
  let searchedEarlier = null
  await check('predictions page: an older run is found by its name', async () => {
    const fixture = process.env.TRAINING_STATUS_FIXTURE ?? ''
    if (!fixture || !existsSync(fixture)) throw new Error(`no training status fixture at '${fixture}'`)
    const status = JSON.parse(readFileSync(fixture, 'utf8'))
    const names = [...new Set([...(status.activities ?? []), ...(status.races ?? [])]
      .filter((s) => s.sport === 'running')
      .map((s) => s.name))]
    await page.goto(`${BASE}/index.html#/training-status/predictions`)
    const card = page.locator(shownOnly('[data-slot="card"] > div'), { has: page.locator('input[type=search]') })
    await card.waitFor({ timeout: 10_000 })
    // a name already listed on the page would be seen without any search
    let name = null
    for (const candidate of names) {
      if ((await page.getByText(candidate, { exact: true }).and(page.locator(shownOnly('*'))).count()) === 0) {
        name = candidate
        break
      }
    }
    if (!name) throw new Error(`none of the ${names.length} run names of the fixture is absent from the page`)
    searchedEarlier = name
    await card.locator('input[type=search]').fill(name)
    try {
      await card.locator('li', { hasText: name }).first().waitFor({ timeout: 8000 })
    } catch {
      const sent = (await mockLog()).filter((e) => e.path.startsWith('/training_status/activities?')).map((e) => e.path)
      throw new Error(`no result named '${name}' (requests: ${sent.join(', ') || 'none'})`)
    }
    const wanted = `/training_status/activities?${new URLSearchParams({ name_contains: name })}`
    if (!(await mockLog()).some((e) => e.path.startsWith(wanted))) {
      throw new Error(`the result was not asked for by ${wanted}`)
    }
    await noSideScroll('predictions search')
    await shot('05c2-predictions-search')
  })

  await check('predictions page: a first marathon says what it adds to the time', async () => {
    const fixture = JSON.parse(readFileSync(process.env.TRAINING_STATUS_FIXTURE ?? '', 'utf8'))
    const { experience, marathons_run: run } = fixture.predictions.marathon
    // gen_status.py's runner has never run a marathon: the line this check reads is that of a first one
    if (experience !== 0.015 || run !== 0) throw new Error(`the fixture's marathon is not a first one (${experience}, ${run})`)
    await page.goto(`${BASE}/index.html#/training-status/predictions`)
    const line = page.locator(shownOnly('main p'), { hasText: /^1er marathon\s*:\s*\+1,5\s*%$/ })
    await line.first().waitFor({ timeout: 10_000 }).catch(async () => {
      const shown = (await page.locator(shownOnly('main')).first().innerText()).replace(/\s+/g, ' ')
      throw new Error(`no "1er marathon : +1,5 %" line on the predictions page: ${shown.slice(0, 400)}`)
    })
  })

  await check('session page: the run of the day is sent to the watch, which then says it is on it', async () => {
    await page.goto(`${BASE}/index.html#/training-status/session`)
    await text('Pourquoi cette séance').waitFor({ timeout: 10_000 })
    await noSideScroll('session page')
    await page.screenshot({ path: `${SHOTS}05d-session-send.png`, fullPage: true })
    const send = page.getByRole('button', { name: 'Envoyer sur ma montre' })
    // a run recorded today: the session is done and nothing is left to send
    if ((await send.count()) === 0) {
      await text('Séance faite').waitFor({ timeout: 2000 })
      return
    }
    const started = Date.now()
    await send.click()
    await text('Séance envoyée').waitFor({ timeout: 10_000 })
    await watchState().waitFor({ timeout: 10_000 }).catch(() => {
      throw new Error('once sent, the page does not say the session is on the watch')
    })
    const said = (await watchState().innerText()).replace(/\s+/g, ' ').trim()
    if (said !== 'Sur votre montre') throw new Error(`once sent, the page says "${said}"`)
    if (await send.count()) throw new Error('once on the watch, the page still offers to send it')
    await page.getByRole('button', { name: 'Retirer de la montre' }).waitFor({ timeout: 2000 })
    await shot('05e-session-sent')
    const posted = (await mockLog()).filter((e) => e.method === 'POST' && e.path.startsWith('/garmin/workouts') && e.at >= started)
    const { day } = JSON.parse(readFileSync(process.env.TRAINING_STATUS_FIXTURE ?? '', 'utf8')).suggestion
    const wanted = [{ path: '/garmin/workouts', body: { date: day, kind: 'run' } }]
    const sent = posted.map((e) => ({ path: e.path, body: JSON.parse(e.body) }))
    if (JSON.stringify(sent) !== JSON.stringify(wanted)) throw new Error(`the tap sent ${JSON.stringify(sent)}, expected ${JSON.stringify(wanted)}`)
  })

  // before any visit of the week and settings pages: what they show can only come from the prefetch
  await check(NEVER_OPENED, async () => {
    if (!goalDay) throw new Error('the fixture carries no suggestion day to set a race from')
    await prefetchDone()
    const asked = (await mockLog()).filter((e) => e.method === 'GET' && e.path === '/training_status/strength-settings').length
    if (!(await intentLog('GET')).length) throw new Error('the state of mind was not prefetched (no GET /training_status/intent)')
    if (!(await mockLog()).some((e) => e.method === 'GET' && e.path === '/training_status/focus')) {
      throw new Error('the quality to work on was not prefetched (no GET /training_status/focus)')
    }
    const read = async (path) => (await mockLog()).filter((e) => e.method === 'GET' && e.path === path).length
    const daysAsked = await read('/training_status/session-days')
    const goalAsked = await read('/training_status/goal')
    const levelAsked = await read('/training_status/declared-level')
    if (!levelAsked) throw new Error('the declared level was not prefetched (no GET /training_status/declared-level)')
    const opened = visited.filter((url) => url.includes('#/training-status/settings'))
    if (opened.length) throw new Error(`the settings page was opened online before this check: ${opened.join(', ')}`)
    await setMode('refuse')
    try {
      await page.goto(`${BASE}/index.html#/training-status/week`)
      await page.reload()
      await page.getByTestId('offline-banner').waitFor({ timeout: 9000 })
      await twoStrengthRows('offline week')
      await page.goto(`${BASE}/index.html#/training-status/settings`)
      try {
        await renfoCard().getByText('Haltères', { exact: true }).waitFor({ timeout: 8000 })
      } catch {
        throw new Error(`no "Mon renfo" card offline (GET /training_status/strength-settings seen ${asked} time(s) online)`)
      }
      await intentShows('Entretien', 'offline, the state of mind chosen elsewhere')
      // both looked at before failing, so that each one missing from the prefetch shows on its own
      const missing = []
      const runsPerWeek = page.locator(shownOnly('[data-slot="card"]'), { hasText: 'Ma semaine de course' }).locator('select[name="runs-per-week"]')
      try {
        await runsPerWeek.waitFor({ timeout: 8000 })
        const value = await runsPerWeek.inputValue()
        // the simulated server holds no number of days, which the card shows as "Automatique"
        if (value !== '') missing.push(`the session days card shows ${value} running days a week, the server holds none`)
      } catch {
        missing.push(`no session days card (GET /training_status/session-days seen ${daysAsked} time(s) online)`)
      }
      const race = page.locator('#race')
      const raceShown = async () =>
        (await race.count()) > 0 &&
        (await race.getByRole('button', { name: 'Modifier' }).count()) > 0 &&
        (await race.locator('#training-status-race-day').count()) === 0 &&
        (await race.innerText()).includes('Semi du')
      const looked = Date.now()
      while (!(await raceShown()) && Date.now() - looked < 8000) await sleep(200)
      if (!(await raceShown())) {
        const shown = (await race.innerText().catch(() => 'no race card')).replace(/\s+/g, ' ').slice(0, 160)
        missing.push(`the race card does not show the half set on the server: "${shown}" (GET /training_status/goal seen ${goalAsked} time(s) online)`)
      }
      const levelForm = page.locator(shownOnly('#level #training-status-level-race-kind'))
      try {
        await levelForm.waitFor({ timeout: 8000 })
      } catch {
        missing.push(`no level card ready to fill (GET /training_status/declared-level seen ${levelAsked} time(s) online)`)
      }
      if (await page.locator(shownOnly('#level')).getByText("n'a pas pu être lu").count()) {
        missing.push(`the level card could not be read offline (GET /training_status/declared-level seen ${levelAsked} time(s) online)`)
      }
      if (givenEasyHr == null) missing.push('the fixture carries no first threshold to show')
      else {
        const easyHrField = page.locator(shownOnly('#easy-hr #training-status-easy-hr'))
        const shownEasyHr = async () => ((await easyHrField.count()) ? easyHrField.inputValue() : 'no field')
        const looked = Date.now()
        while ((await shownEasyHr()) !== String(givenEasyHr) && Date.now() - looked < 5000) await sleep(300)
        const shown = await shownEasyHr()
        if (shown !== String(givenEasyHr)) missing.push(`the first threshold card shows '${shown}', not the saved ${givenEasyHr}`)
      }
      if (missing.length) throw new Error(missing.join('; '))
    } finally {
      await fetch(`${BASE}/__mock/advance?key=goal`, {
        method: 'POST',
        body: JSON.stringify({ day: null, kind: null, distance_m: null, ascent_m: null, target_seconds: null }),
      })
      await setMode('ok')
      await page.reload()
      await page.getByTestId('offline-banner').waitFor({ state: 'detached', timeout: 10_000 })
    }
  })

  // Past weeks are read here first, after the check above that needs a week page never opened.
  await check('week: "next" shows the next week and its forecast, then a later week with the figures of the planning tab and no figure on its days', async () => {
    if (!thisMonday) throw new Error('the fixture has no week')
    await page.goto(`${BASE}/index.html#/training-status/week`)
    await tapWeekArrow('next')
    await weekShown(weekOf(1), 'one tap on "next"')
    await text("C'est une prévision").waitFor({ timeout: 6000 })
    const next = await weekPager().innerText()
    if (!/\d\s?km/.test(next)) throw new Error('the next week shows no kilometres')
    await shot('19a-week-next')
    const flat = (value) => value.replace(/[\s  ]+/g, ' ').trim()
    // The head of the week shown: the figure and its line, of km or of load.
    const head = async () => {
      const figure = weekPager().locator('[data-card-key="figures"] .text-display:visible').first()
      return flat(`${await figure.innerText()} ${await figure.locator('xpath=following-sibling::*[1]').innerText()}`)
    }
    // The served target of a later week is far from its load planned: the head must be the plan's, as the tab's.
    const { suggestion, planning } = await (
      await fetch(`${BASE}/api/v1/training_status`, { headers: { Authorization: 'Bearer at-check' } })
    ).json()
    for (const n of [2, 3]) {
      await tapWeekArrow('next')
      await weekShown(weekOf(n), `${n} taps on "next"`)
      await weekPager().getByText('Sortie longue').first().waitFor({ timeout: 6000 })
      const sketched = await weekPager().innerText()
      if (!sketched.includes("C'est une prévision")) throw new Error(`week +${n} does not say it is a forecast`)
      const planned = planning.weeks.find((week) => week.start_date === weekOf(n))
      const target = suggestion.ahead.outline.find((week) => week.start === weekOf(n)).target
      if (!planned || Math.round(planned.planned_load) === Math.round(target)) {
        throw new Error(`week +${n}: the simulated plan serves ${planned?.planned_load} beside a target of ${target}: nothing told apart`)
      }
      const shown = { km: await head() }
      await weekPager().getByRole('tab', { name: 'Charge' }).tap()
      shown.load = await head()
      const wanted = { km: `${Math.round(planned.planned_km)} km prévus`, load: `${Math.round(planned.planned_load)} de charge prévue` }
      for (const metric of ['km', 'load']) {
        if (shown[metric] !== wanted[metric]) throw new Error(`week +${n} heads "${shown[metric]}" in ${metric}, not "${wanted[metric]}"`)
      }
      const days = await weekPager().locator('section > ol > li').evaluateAll((all) =>
        all.map((li) => {
          const copy = li.cloneNode(true)
          for (const label of copy.querySelectorAll('[data-test="day-label"]')) label.remove()
          return copy.textContent.replace(/\s+/g, ' ').trim()
        }),
      )
      const figured = days.find((day) => /\d/.test(day))
      if (figured) throw new Error(`week +${n} gives a day a figure: "${figured}"`)
      if (n === 2) await shot('19b-week-outline')
      await weekPager().getByRole('tab', { name: 'km' }).tap()

      // the planning tab writes the same figure for the same week
      await page.goto(`${BASE}/index.html#/training-status/planning?week=${weekOf(n)}`)
      const figure = page.locator(shownOnly('main [data-test="planning-figure"]'))
      await figure.waitFor({ timeout: 8000 })
      const tab = flat(`${await figure.innerText()} ${await figure.locator('xpath=following-sibling::*[1]').innerText()}`)
      if (tab !== shown.km) throw new Error(`week +${n}: the planning tab writes "${tab}", My week "${shown.km}"`)
      await page.goto(`${BASE}/index.html#/training-status/week?week=${weekOf(n)}`)
      await weekShown(weekOf(n), `back on week +${n}`)
    }
  })

  await check('week: "previous" shows last week with what was planned, then a week whose plan was not kept', async () => {
    await page.goto(`${BASE}/index.html#/training-status/week`)
    await weekShown(null, 'this week')
    await tapWeekArrow('previous')
    await weekShown(weekOf(-1), 'one tap on "previous"')
    await weekPager().getByText('Prévu :').first().waitFor({ timeout: 8000 })
    const planned = await weekPager().getByText('Prévu :').count()
    if (planned !== 7) throw new Error(`last week shows ${planned} "Prévu" lines, not one a day`)
    await shot('19c-week-past')
    await tapWeekArrow('previous')
    await weekShown(weekOf(-2), 'two taps on "previous"')
    await weekPager().getByText("Le plan de cette semaine n'a pas été gardé.").waitFor({ timeout: 8000 })
    if (await weekPager().getByText('Prévu :').count()) throw new Error('a week whose plan was not kept shows "Prévu"')
  })

  await check('week: a past week shows what was run beside what its Monday planned, in three rows', async () => {
    await page.goto(`${BASE}/index.html#/training-status/week?week=${weekOf(-1)}`)
    await weekShown(weekOf(-1), 'last week')
    await weekPager().getByText('Prévu :').first().waitFor({ timeout: 8000 })
    const table = weekPager().locator('table')
    await table.waitFor({ timeout: 4000 }).catch(() => {
      throw new Error('last week shows no table of what was run beside what was planned')
    })
    const heads = (await table.locator('thead th').allTextContents()).map((h) => h.trim()).join(' | ')
    if (heads !== 'Couru | Prévu lundi') throw new Error(`the table's columns are "${heads}"`)
    const rows = await table.locator('tbody tr').evaluateAll((all) =>
      all.map((row) => [...row.children].map((cell) => cell.textContent.replace(/\s+/g, ' ').trim())),
    )
    const labels = rows.map(([label]) => label).join(' | ')
    if (labels !== 'Kilomètres | Séances | Plus longue sortie') throw new Error(`the table's rows are "${labels}"`)
    const empty = rows.find((row) => row.slice(1).some((cell) => !/\d/.test(cell)))
    if (empty) throw new Error(`a row has no figure: ${empty.join(' | ')}`)
  })

  await check('week: a week without its Monday line shows no table', async () => {
    await page.goto(`${BASE}/index.html#/training-status/week?week=${weekOf(-2)}`)
    await weekShown(weekOf(-2), 'two weeks ago')
    await weekPager().getByText("Le plan de cette semaine n'a pas été gardé.").waitFor({ timeout: 8000 })
    if (await weekPager().locator('table').count()) throw new Error('a week whose plan was not kept shows the table')
  })

  await check('week: this week offers no calendar file in the app', async () => {
    const calendar = JSON.parse(readFileSync(new URL('locales/fr/trainingStatus.json', SITE_I18N), 'utf8')).week.calendar
    if (!calendar?.add || !calendar?.saved) throw new Error('the site has no text for the calendar button')
    // The site offers the file while a session is left this week: without one, no button would prove nothing.
    const { suggestion } = JSON.parse(readFileSync(process.env.TRAINING_STATUS_FIXTURE ?? '', 'utf8'))
    const runLeft = suggestion.days.some(
      (d) => !d.is_done && !d.optional && ['easy', 'quality', 'long'].includes(d.kind) && d.day >= suggestion.day,
    )
    const strengthLeft = suggestion.strength.sessions.some((s) => !s.is_done && s.day >= suggestion.day)
    if (!runLeft && !strengthLeft) throw new Error('the fixture leaves no session this week, so the check proves nothing')
    await page.goto(`${BASE}/index.html#/training-status/week`)
    await weekShown(null, 'this week')
    await weekPager().locator('section > ol > li').first().waitFor({ timeout: 10_000 })
    if (await weekPager().getByRole('button', { name: calendar.add }).count()) {
      throw new Error(`this week shows "${calendar.add}"`)
    }
    if (await weekPager().getByText(calendar.saved).count()) throw new Error('this week shows the line of the calendar file')
  })

  await check('week: switching between km and load moves neither the tabs nor the chart, at 360 and 411 px', async () => {
    try {
      for (const width of [360, 411]) {
        await page.setViewportSize({ width, height: 844 })
        await page.goto(`${BASE}/index.html#/training-status/week`)
        await weekShown(null, 'this week')
        const tabs = weekPager().getByRole('tablist')
        const chart = weekPager().locator('figure')
        await tabs.waitFor({ timeout: 10_000 })
        await page.evaluate(() => window.scrollTo(0, 0))
        const places = async (selected) => {
          await tabs.getByRole('tab', { name: selected, selected: true }).waitFor({ timeout: 3000 })
          const [t, c] = [await tabs.boundingBox(), await chart.boundingBox()]
          return { tabs: [t.x, t.y], chart: [c.x, c.y] }
        }
        const km = await places('km')
        await tabs.getByRole('tab', { name: 'Charge' }).tap()
        const load = await places('Charge')
        await tabs.getByRole('tab', { name: 'km' }).tap()
        const back = await places('km')
        for (const [what, seen] of [['load', load], ['km again', back]]) {
          for (const part of ['tabs', 'chart']) {
            const moved = seen[part].some((v, i) => Math.abs(v - km[part][i]) > 1)
            if (moved) {
              throw new Error(`at ${width}px the ${part} moved from (${km[part]}) to (${seen[part]}) on ${what}`)
            }
          }
        }
      }
    } finally {
      await page.setViewportSize({ width: 390, height: 844 })
    }
  })

  await check('week: the widest head figure stays on one line clear of the tabs, at 360 and 411 px', async () => {
    await fetch(`${BASE}/__mock/heavy?on=1`)
    try {
      // the status stays fresh for 60 s, and the phone shows its copy until then
      await sleep(61_000)
      for (const width of [360, 411]) {
        await page.setViewportSize({ width, height: 844 })
        for (const [week, label] of [[null, 'this week'], [weekOf(1), 'next week'], [weekOf(-1), 'last week']]) {
          await page.goto(`${BASE}/index.html#/training-status/week${week ? `?week=${week}` : ''}`)
          await page.reload()
          await weekShown(week, label)
          const tabs = weekPager().getByRole('tablist')
          await tabs.waitFor({ timeout: 10_000 })
          await page.evaluate(() => window.scrollTo(0, 0))
          let tabsAtKm = null
          for (const [name, widest] of [['km', /\d{3}\s?km/], ['Charge', /\d[\s ]?\d{3}/]]) {
            await tabs.getByRole('tab', { name, exact: true }).tap()
            await tabs.getByRole('tab', { name, selected: true }).waitFor({ timeout: 3000 })
            // The span is stretched to its cell, which hides the overflow: the text's own boxes are measured.
            const measure = () =>
              tabs.evaluate((list) => {
                const cell = list.parentElement.parentElement.firstElementChild
                const item = [...cell.children].find((c) => getComputedStyle(c).visibility !== 'hidden')
                const figure = item.firstElementChild
                const range = document.createRange()
                range.selectNodeContents(figure)
                const boxes = [...range.getClientRects()]
                const box = list.getBoundingClientRect()
                return {
                  text: figure.textContent.trim(),
                  right: Math.max(...boxes.map((b) => b.right)),
                  bottom: Math.max(...boxes.map((b) => b.bottom)),
                  lines: new Set(boxes.map((b) => Math.round(b.top))).size,
                  tabs: { left: box.left, top: box.top, x: box.x, y: box.y },
                }
              })
            const started = Date.now()
            let seen = await measure()
            while (!widest.test(seen.text)) {
              if (Date.now() - started > 8000) throw new Error(`${label} at ${width}px shows "${seen.text}" in ${name}, not the widest figure`)
              await sleep(200)
              seen = await measure()
            }
            const where = `${label} at ${width}px in ${name}, "${seen.text}"`
            if (seen.lines !== 1) throw new Error(`${where} runs over ${seen.lines} lines`)
            const beside = seen.right < seen.tabs.left
            const above = seen.bottom <= seen.tabs.top
            if (!beside && !above) {
              throw new Error(`${where} ends at ${seen.right} and ${seen.bottom}, under the tabs at ${seen.tabs.left} and ${seen.tabs.top}`)
            }
            if (tabsAtKm && (Math.abs(seen.tabs.x - tabsAtKm.x) > 1 || Math.abs(seen.tabs.y - tabsAtKm.y) > 1)) {
              throw new Error(`${label} at ${width}px: the tabs moved from (${tabsAtKm.x}, ${tabsAtKm.y}) to (${seen.tabs.x}, ${seen.tabs.y}) in ${name}`)
            }
            tabsAtKm ??= seen.tabs
          }
        }
      }
    } finally {
      await fetch(`${BASE}/__mock/heavy?on=0`)
      await page.setViewportSize({ width: 390, height: 844 })
      // the checks after this one read the fixture's own figures
      await sleep(61_000)
      await page.reload()
    }
  })

  await check('week: the back button leaves the week in one press after three taps on "next"', async () => {
    await page.goto(`${BASE}/index.html#/training-status/overview`)
    const link = page.locator(shownOnly(':not(nav) > a[href$="#/training-status/week"]')).first()
    await link.waitFor({ timeout: 10_000 })
    await link.tap()
    await weekShown(null, 'the week opened')
    await weekNav().waitFor({ timeout: 10_000 })
    for (const n of [1, 2, 3]) {
      await tapWeekArrow('next')
      await weekShown(weekOf(n), `tap ${n}`)
    }
    // what the phone's back button does on a page that is not a root
    await page.evaluate(() => window.history.back())
    const started = Date.now()
    while (!page.url().includes('#/training-status/overview')) {
      if (Date.now() - started > 5000) throw new Error(`one press of back leads to ${page.url()}`)
      await sleep(200)
    }
  })

  await check('offline: a week already opened shows, one never opened says so and the arrows still work', async () => {
    await setMode('refuse')
    try {
      await page.goto(`${BASE}/index.html#/training-status/week?week=${weekOf(-1)}`)
      // from the phone's copy, not from the memory of the page
      await page.reload()
      await page.getByTestId('offline-banner').waitFor({ timeout: 9000 })
      const shows = (locator, what) =>
        locator.waitFor({ timeout: 8000 }).catch(async () => {
          throw new Error(`no ${what}; the week shows: ${(await weekPager().innerText()).replace(/\s+/g, ' ').slice(0, 160)}`)
        })
      await shows(weekPager().getByText('Prévu :').first(), '"Prévu" on the week already opened')
      await page.goto(`${BASE}/index.html#/training-status/week?week=${weekOf(-3)}`)
      await shows(weekPager().getByText("Cette semaine n'a pas encore été chargée.", { exact: false }), 'sentence on the week never opened')
      if (await text('Semaine indisponible').count()) throw new Error('the week never opened shows "Semaine indisponible"')
      if (await text("Statut d'entraînement indisponible").count()) throw new Error('the whole page says it is unavailable')
      await weekPager().getByRole('button', { name: 'Réessayer' }).waitFor({ timeout: 2000 })
      await shot('19d-week-offline-never-opened')
      await weekPager().getByRole('button', { name: 'Semaine suivante' }).tap({ timeout: 3000 })
      await weekShown(weekOf(-2), 'the next arrow offline')
      await weekPager().getByText("Le plan de cette semaine n'a pas été gardé.").waitFor({ timeout: 8000 })
    } finally {
      await setMode('ok')
      await page.reload()
      await page.getByTestId('offline-banner').waitFor({ state: 'detached', timeout: 10_000 })
    }
  })

  await check('offline: a past week cached before its review was sent shows without a table and without an error', async () => {
    // `cachedGet` keeps one answer per path: a week read from a server that did not send the review yet stays
    // as it was, without the key, until a read online refreshes it. A week no other check opens, so nothing cached it with one.
    const week = weekOf(-4)
    const isWeek = (url) => url.pathname.endsWith(`/training_status/weeks/${week}`)
    let keylessServed
    const served = new Promise((resolve) => (keylessServed = resolve))
    const keyless = async (route) => {
      const response = await route.fetch()
      const json = await response.json()
      delete json.review
      await route.fulfill({ response, json })
      keylessServed(true)
    }
    const errorsBefore = consoleErrors.length
    await page.route(isWeek, keyless)
    try {
      await page.goto(`${BASE}/index.html#/training-status/week?week=${week}`)
      if (!(await Promise.race([served, sleep(10_000).then(() => false)]))) throw new Error(`the week ${week} was not asked`)
      // shown online, so stored on the phone before the server goes
      await weekPager().getByText('Prévu :').first().waitFor({ timeout: 8000 })
      await page.unroute(isWeek, keyless)
      await setMode('refuse')
      await page.reload()
      await page.getByTestId('offline-banner').waitFor({ timeout: 9000 })
      await weekPager().getByText('Prévu :').first().waitFor({ timeout: 8000 }).catch(async () => {
        await pageRendered('the week cached without its review')
        throw new Error(`the week cached without its review shows no "Prévu"; it shows: ${(await page.locator('main').innerText()).replace(/\s+/g, ' ').slice(0, 160)}`)
      })
      const planned = await weekPager().getByText('Prévu :').count()
      if (planned !== 7) throw new Error(`the week cached without its review shows ${planned} "Prévu" lines, not one a day`)
      await pageRendered('the week cached without its review')
      if (await weekPager().locator('table').count()) throw new Error('the week cached without its review shows a table')
      // the server out of reach is logged as an error by the app itself, at every read offline
      const errors = consoleErrors.slice(errorsBefore).filter((error) => !/OfflineError/.test(error))
      if (errors.length) throw new Error(`page errors: ${errors.join(' / ').slice(0, 300)}`)
    } finally {
      await page.unroute(isWeek, keyless)
      await setMode('ok')
      await page.reload()
      await page.getByTestId('offline-banner').waitFor({ state: 'detached', timeout: 10_000 })
    }
  })

  // The mock names the run of a day by its date, as `runOf` does there.
  const runOfDay = (day) => `0b7a0c1e-0000-4000-8000-0000${day.replaceAll('-', '')}`
  const runLinks = () => page.locator('main section ol:not([inert] *) > li a[href*="#/training-status/activity/"]')

  await check('week: a day run opens its run under "Semaine", and back returns to the same week', async () => {
    for (const week of [weekOf(-1), null]) {
      const where = week ? `week ${week}` : 'this week'
      await page.goto(`${BASE}/index.html#/training-status/week${week ? `?week=${week}` : ''}`)
      await weekShown(week, where)
      const monday = week ?? thisMonday
      const days = Array.from({ length: 7 }, (_, i) => addDays(monday, i))
      await runLinks().first().waitFor({ timeout: 10_000 }).catch(() => {
        throw new Error(`${where}: no day opens its run`)
      })
      let day = null
      for (const d of days) {
        if (await page.locator(`main section ol:not([inert] *) > li[data-day="${d}"] a[href*="#/training-status/activity/"]`).count()) {
          day = d
          break
        }
      }
      if (!day) throw new Error(`${where}: no day of ${monday} to ${days[6]} opens its run`)
      const link = page.locator(`main section ol:not([inert] *) > li[data-day="${day}"] a`)
      if ((await link.count()) !== 1) throw new Error(`${where}: the row of ${day} holds ${await link.count()} links, not 1`)
      const wanted = `#/training-status/activity/${runOfDay(day)}`
      const href = await link.getAttribute('href')
      if (!href.endsWith(wanted)) throw new Error(`${where}: the run of ${day} links to ${href}, not ${wanted}`)
      await link.scrollIntoViewIfNeeded()
      await link.tap()
      await page.waitForURL((url) => url.hash === wanted, { timeout: 8000 }).catch(() => {
        throw new Error(`${where}: the tap on ${day} stayed on ${page.url()}`)
      })
      // a page without a tab marks the tab it was opened from as current, not as the page
      await page
        .locator('main nav[aria-label]')
        .first()
        .locator('a[aria-current="true"]', { hasText: 'Semaine' })
        .waitFor({ timeout: 8000 })
        .catch(async () => {
          const lit = await page.locator('main nav[aria-label]').first().locator('a[aria-current]').allInnerTexts()
          throw new Error(`${where}: the run's page lights [${lit.join(', ')}], not "Semaine"`)
        })
      await page.getByRole('button', { name: 'Retour', exact: true }).first().tap()
      await page.waitForURL((url) => url.hash.startsWith('#/training-status/week'), { timeout: 8000 }).catch(() => {
        throw new Error(`${where}: back from the run of ${day} leads to ${page.url()}`)
      })
      await weekShown(week, `${where}, back from the run of ${day}`)
    }
  })

  await check('offline: a past week cached before its days named their run shows them, none of them a link', async () => {
    // A week no other check opens, so nothing cached it with the field.
    const week = weekOf(-3)
    const isWeek = (url) => url.pathname.endsWith(`/training_status/weeks/${week}`)
    let unnamedServed
    const served = new Promise((resolve) => (unnamedServed = resolve))
    const unnamed = async (route) => {
      const response = await route.fetch()
      const json = await response.json()
      for (const day of json.days ?? []) delete day.done.activity_id
      await route.fulfill({ response, json })
      unnamedServed(true)
    }
    const errorsBefore = consoleErrors.length
    await page.route(isWeek, unnamed)
    try {
      await page.goto(`${BASE}/index.html#/training-status/week?week=${week}`)
      if (!(await Promise.race([served, sleep(10_000).then(() => false)]))) throw new Error(`the week ${week} was not asked`)
      const done = weekPager().getByText('Fait', { exact: true })
      await done.first().waitFor({ timeout: 8000 })
      await page.unroute(isWeek, unnamed)
      await setMode('refuse')
      await page.reload()
      await page.getByTestId('offline-banner').waitFor({ timeout: 9000 })
      await done.first().waitFor({ timeout: 8000 }).catch(async () => {
        await pageRendered('the week cached without the runs named')
        throw new Error(`the week cached without the runs named shows no day run; it shows: ${(await page.locator('main').innerText()).replace(/\s+/g, ' ').slice(0, 160)}`)
      })
      await pageRendered('the week cached without the runs named')
      const opened = await runLinks().count()
      if (opened) throw new Error(`the week cached without the runs named shows ${opened} link(s) to a run`)
      const errors = consoleErrors.slice(errorsBefore).filter((error) => !/OfflineError/.test(error))
      if (errors.length) throw new Error(`page errors: ${errors.join(' / ').slice(0, 300)}`)
    } finally {
      await page.unroute(isWeek, unnamed)
      await setMode('ok')
      await page.reload()
      await page.getByTestId('offline-banner').waitFor({ state: 'detached', timeout: 10_000 })
    }
  })

  // ---- the planning tab: the block of the past weeks and its sessions ---------------------------
  // The simulator's past weeks all belong to the block of `weekOf(-4)`, the block before this week's: its row lists
  // the sessions of its Tuesdays, the last a hard day with no repetitions read.
  const BLOCK_START = thisMonday && weekOf(-4)
  const planningPart = (name) => page.locator(shownOnly(`main [data-test="planning-${name}"]`))
  const mainLine = async () => (await page.locator('main').innerText().catch(() => '')).replace(/\s+/g, ' ').slice(0, 200)
  const BLOCK_WORDS = {
    fr: [/^VMA : 6 × 3 min$/, /^Séance : 5 × \d.* à \d.*$/, /^Côtes : 10 × 38 s à 45 s$/, /^Séance$/],
    de: [/^VO2max: 6 × 3 min$/, /^Einheit: 5 × \d.* bis \d.*$/, /^Hügelläufe: 10 × 38 s bis 45 s$/, /^Einheit$/],
  }

  async function blockSessionsShown(label) {
    await planningPart('session').first().waitFor({ timeout: 10_000 }).catch(async () => {
      await pageRendered(label)
      throw new Error(`${label}: no session listed under the blocks; the page shows: ${await mainLine()}`)
    })
  }

  /** The address of the block opens the tab on its first week; its sessions are named, each a link, all inside. */
  async function blockSessionsFit(label, titles) {
    await page.setViewportSize({ width: 360, height: 760 })
    await page.goto(`${BASE}/index.html#/training-status/block/${BLOCK_START}`)
    const wanted = `#/training-status/planning?week=${BLOCK_START}`
    await page.waitForURL((url) => url.hash === wanted, { timeout: 8000 }).catch(() => {
      throw new Error(`${label}: the address of the block leads to ${page.url()}, not ${wanted}`)
    })
    // a goto to the URL already shown changes nothing: what is measured is drawn at this width
    await page.reload()
    await blockSessionsShown(label)
    await page.evaluate(() => document.fonts.ready)
    const lines = await planningPart('session').evaluateAll((all) =>
      all.map((el) => ({
        link: el.getAttribute('href')?.includes('#/training-status/activity/') ?? false,
        title: el.querySelector('[data-test="title"]').textContent.replace(/\s+/g, ' ').trim(),
        figures: el.querySelector('[data-test="figures"]')?.textContent.replace(/\s+/g, ' ').trim() ?? '',
      })),
    )
    const shown = lines.map((l) => `${l.title} ${l.figures}`.trim()).join(' | ')
    if (lines.length !== 4) throw new Error(`${label}: ${lines.length} sessions listed, not 4: ${shown}`)
    const named = lines.findIndex((l, i) => !titles[i].test(l.title))
    if (named !== -1) throw new Error(`${label}: session ${named + 1} is "${lines[named].title}", not ${titles[named]}`)
    if (lines.slice(0, 3).some((l) => l.figures)) throw new Error(`${label}: a session read in repetitions has figures: ${shown}`)
    if (!/^\d.* · \d+(,\d+)? km$/.test(lines[3].figures)) throw new Error(`${label}: the hard day reads "${lines[3].figures}"`)
    const dead = lines.findIndex((l) => !l.link)
    if (dead !== -1) throw new Error(`${label}: session ${dead + 1} opens no analysis`)

    // a card hides what passes its edge: `noSideScroll` cannot see a part wider than its card, nor a word cut in it
    const parts = await page
      .locator('main [data-test="planning-week"], main [data-test="planning-row"], main [data-test="planning-row"] [data-test], main [data-test="planning-session"] [data-test]')
      .evaluateAll((all) =>
        all.map((el) => {
          const card = el.closest('[data-slot="card"]').getBoundingClientRect()
          const box = el.getBoundingClientRect()
          return { name: el.dataset.test, text: el.textContent.trim().slice(0, 40), left: Math.round(box.left), right: Math.round(box.right), card: [Math.round(card.left), Math.round(card.right)], cut: el.tagName === 'SPAN' && el.scrollWidth > el.clientWidth }
        }),
      )
    const faults = parts.flatMap((p) => [
      ...(p.left < p.card[0] || p.right > p.card[1] ? [`${p.name} "${p.text}" at ${p.left}-${p.right}px, out of its card at ${p.card.join('-')}px`] : []),
      ...(p.cut ? [`${p.name} "${p.text}" cut`] : []),
    ])
    if (faults.length) throw new Error(`${label}: ${faults.join('; ')}`)
    await noSideScroll(label)
    await shot(`22-planning-block-${label.replace(/\W+/g, '-')}`)
  }

  await check('planning tab: the address of a block at 360 px in French opens the tab on its week, each session of the block named and inside its card', async () => {
    try {
      await blockSessionsFit('fr 360', BLOCK_WORDS.fr)
    } finally {
      await page.setViewportSize({ width: 390, height: 844 })
    }
  })

  await check('planning tab: the full-width row of the block of a past week opens the tab on that week, and back returns to that week', async () => {
    const week = weekOf(-1)
    await page.goto(`${BASE}/index.html#/training-status/week?week=${week}`)
    await weekShown(week, 'last week')
    const row = page.locator(shownOnly('main a[href*="#/training-status/planning?week="]'))
    await row.first().waitFor({ timeout: 10_000 }).catch(() => {
      throw new Error('the row of the block of last week opens no planning')
    })
    if ((await row.count()) !== 1) throw new Error(`last week shows ${await row.count()} links to the planning, not 1`)
    const wanted = `#/training-status/planning?week=${week}`
    const href = await row.getAttribute('href')
    if (!href.endsWith(wanted)) throw new Error(`the row of the block of last week links to ${href}, not ${wanted}`)
    const widths = await row.evaluate((el) => ({ row: Math.round(el.getBoundingClientRect().width), box: Math.round(el.parentElement.getBoundingClientRect().width) }))
    if (widths.row !== widths.box) throw new Error(`the row of the block is ${widths.row}px wide in its ${widths.box}px box`)
    await row.tap()
    await page.waitForURL((url) => url.hash === wanted, { timeout: 8000 }).catch(() => {
      throw new Error(`the tap on the row of the block stayed on ${page.url()}`)
    })
    await blockSessionsShown('the planning opened from the row of the block')
    await page.goBack()
    await page.waitForURL((url) => url.hash.startsWith('#/training-status/week'), { timeout: 8000 }).catch(() => {
      throw new Error(`back from the planning leads to ${page.url()}`)
    })
    await weekShown(week, 'back from the planning')
  })

  await check('planning tab: offline, the sessions of a block already read show, those never read say so without an error', async () => {
    await page.goto(`${BASE}/index.html#/training-status/planning?week=${BLOCK_START}`)
    await blockSessionsShown('the planning online')
    const errorsBefore = consoleErrors.length
    await setMode('refuse')
    try {
      // the row of this week's block read its sessions too: forgotten, they were never read
      await dropStoredAnswers([`/training_status/sessions?start_date=${thisMonday}*`])
      await page.reload()
      await page.getByTestId('offline-banner').waitFor({ timeout: 9000 })
      await blockSessionsShown('the sessions already read, offline')
      const lines = await planningPart('session').count()
      if (lines !== 4) throw new Error(`the block already read shows ${lines} sessions offline, not 4`)
      await text("Ce bloc n'a pas encore été chargé.").waitFor({ timeout: 8000 }).catch(async () => {
        await pageRendered('the sessions never read, offline')
        throw new Error(`the block never read does not say so; it shows: ${await mainLine()}`)
      })
      await pageRendered('the sessions never read, offline')
      // the server out of reach is logged as an error by the app itself, at every read offline
      const errors = consoleErrors.slice(errorsBefore).filter((error) => !/OfflineError/.test(error))
      if (errors.length) throw new Error(`page errors: ${errors.join(' / ').slice(0, 300)}`)
    } finally {
      await setMode('ok')
      await page.reload()
      await page.getByTestId('offline-banner').waitFor({ state: 'detached', timeout: 10_000 })
    }
  })

  // The simulator's first past week ran more than planned and the one two back kept no plan.
  await check('planning tab: at 360 px the week run past its plan shows the surplus, the week with no plan no planned part, and each column figure whole inside the card', async () => {
    await page.setViewportSize({ width: 360, height: 760 })
    try {
      const answer = await fetch(`${BASE}/api/v1/training_status`, { headers: { Authorization: 'Bearer at-check' } })
      const weeks = (await answer.json()).planning?.weeks ?? []
      const over = weeks.findIndex((week) => week.start_date === weekOf(-4))
      const unplanned = weeks.findIndex((week) => week.start_date === weekOf(-2))
      const planned = weeks.findIndex((week) => week.start_date === weekOf(-1))
      if (over === -1 || unplanned === -1 || planned === -1) throw new Error(`the simulated plan lacks a past week: ${weeks.map((w) => w.start_date).join(' ')}`)
      await page.goto(`${BASE}/index.html#/training-status/planning?week=${weekOf(-1)}`)
      await page.reload()
      const columns = planningPart('column')
      for (const started = Date.now(); (await columns.count()) !== weeks.length; await sleep(200)) {
        if (Date.now() - started > 10_000) throw new Error(`the planning draws ${await columns.count()} weeks, not the ${weeks.length} served`)
      }
      await page.evaluate(() => document.fonts.ready)
      const tabs = page.locator(shownOnly('main [data-test="planning-week"] [role="tablist"]'))
      for (const name of ['km', 'Charge']) {
        await tabs.getByRole('tab', { name, exact: true }).tap()
        await tabs.getByRole('tab', { name, selected: true }).waitFor({ timeout: 3000 })
        const drawn = await columns.evaluateAll((all) =>
          all.map((column) => {
            const bar = column.querySelector('[data-test="bar"]')
            const card = column.closest('[data-slot="card"]').getBoundingClientRect()
            const figure = [...column.querySelectorAll(':scope > span')].find((span) => /\d/.test(span.textContent))
            const range = document.createRange()
            if (figure) range.selectNodeContents(figure)
            const boxes = figure ? [...range.getClientRects()] : []
            return {
              bar: !!bar,
              plannedPart: !!bar && bar.classList.contains('bg-brand/30'),
              surplus: !!column.querySelector('[data-test="surplus"]'),
              figure: figure?.textContent.trim() ?? null,
              left: boxes.length ? Math.min(...boxes.map((b) => b.left)) : null,
              right: boxes.length ? Math.max(...boxes.map((b) => b.right)) : null,
              lines: new Set(boxes.map((b) => Math.round(b.top))).size,
              cut: !!figure && figure.scrollWidth > figure.clientWidth,
              card: [card.left, card.right],
            }
          }),
        )
        const where = (i) => `${name}, the week of ${weeks[i].start_date}`
        if (!drawn[over].surplus) throw new Error(`${where(over)}, run past its plan, shows no surplus`)
        const others = drawn.slice(0, weeks.findIndex((w) => w.start_date === thisMonday)).flatMap((c, i) => (c.surplus && i !== over ? [i] : []))
        if (others.length) throw new Error(`${where(others[0])}, run below its plan, shows a surplus`)
        if (!drawn[unplanned].bar) throw new Error(`${where(unplanned)}, run without a plan, draws no column`)
        if (drawn[unplanned].plannedPart || drawn[unplanned].surplus) throw new Error(`${where(unplanned)}, with no plan, draws a planned part`)
        if (!drawn[planned].plannedPart) throw new Error(`${where(planned)}, with its plan, draws no planned part`)
        const figured = drawn.flatMap((c, i) => (c.figure === null ? [] : [{ ...c, i }]))
        if (!figured.length) throw new Error(`${name}: no column carries its figure`)
        const faults = figured.flatMap((c, k) => [
          ...(c.cut || c.lines !== 1 ? [`"${c.figure}" of ${weeks[c.i].start_date} cut`] : []),
          ...(c.left < c.card[0] || c.right > c.card[1] ? [`"${c.figure}" of ${weeks[c.i].start_date} at ${Math.round(c.left)}-${Math.round(c.right)}px, out of its card at ${c.card.map(Math.round).join('-')}px`] : []),
          ...(k > 0 && c.left < figured[k - 1].right ? [`"${c.figure}" of ${weeks[c.i].start_date} over "${figured[k - 1].figure}" of the week before`] : []),
        ])
        if (faults.length) throw new Error(`${name} at 360 px: ${faults.join('; ')}`)
      }
      await noSideScroll('the planning at 360 px')
    } finally {
      await page.setViewportSize({ width: 390, height: 844 })
    }
  })

  // ---- a Sunday long run as today's plan, with or without blocks ------------------------
  const setTodayRun = (kind) => fetch(`${BASE}/__mock/today-run?kind=${kind}`).then((r) => r.text())
  const spaced = (value) => value.replace(/\s+/g, ' ').trim()
  // The phone shows its stored status at once and asks the server again in the background only when that copy is
  // older than 20 s, then redraws. Waiting past that age makes the next read fetch the day the simulator now plans,
  // and the reload drops the minute the status stays fresh in memory.
  async function todayCard(kind) {
    await setTodayRun(kind)
    await sleep(21_000)
    await page.goto(`${BASE}/index.html#/training-status/overview`)
    await page.reload()
    const card = page.locator(shownOnly('[data-slot="card"]'), { hasText: /Aujourd'hui ·/ }).first()
    await card.waitFor({ timeout: 15_000 })
    await pageRendered(`today card (${kind})`)
    return card
  }
  async function headingIs(locator, wanted, label) {
    const started = Date.now()
    for (;;) {
      const shown = (await locator.count()) ? spaced(await locator.first().innerText()) : '(none)'
      if (shown === wanted) return
      if (Date.now() - started > 15_000) throw new Error(`${label} is "${shown}", expected "${wanted}"`)
      await sleep(300)
    }
  }
  const BLOCKS_TITLE = "Sortie longue : 2 × 10 min à l'allure marathon"
  // The endurance range the fixture's server sent, as the French card words it; null when it sent none.
  const fixtureSuggestion = (() => {
    const fixture = process.env.TRAINING_STATUS_FIXTURE ?? ''
    return existsSync(fixture) ? JSON.parse(readFileSync(fixture, 'utf8')).suggestion ?? null : null
  })()
  const minutesKm = (seconds) => {
    const total = Math.round(seconds)
    return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')} /km`
  }
  function enduranceLine(between = 'Entre', and = 'et', at = 'À') {
    const slow = fixtureSuggestion?.paces?.endurance_slow
    const fast = fixtureSuggestion?.paces?.endurance_fast
    if (slow == null || fast == null) throw new Error('the fixture carries no endurance pace')
    return slow === fast ? `${at} ${minutesKm(slow)}` : `${between} ${minutesKm(slow)} ${and} ${minutesKm(fast)}`
  }
  async function showsEndurance(locator, label) {
    const shown = spaced(await locator.innerText())
    if (!shown.includes(enduranceLine())) throw new Error(`${label} shows no "${enduranceLine()}": "${shown.slice(0, 200)}"`)
  }

  // The sends a tap made since `started`: exactly one POST /garmin/workouts, of that day and kind.
  async function sentOnce(started, date, kind) {
    const posted = (await mockLog()).filter((e) => e.method === 'POST' && e.path.startsWith('/garmin/workouts') && e.at >= started)
    const sent = posted.map((e) => ({ path: e.path, body: JSON.parse(e.body || 'null') }))
    const wanted = [{ path: '/garmin/workouts', body: { date, kind } }]
    if (JSON.stringify(sent) !== JSON.stringify(wanted)) throw new Error(`the tap sent ${JSON.stringify(sent)}, expected ${JSON.stringify(wanted)}`)
  }

  await check('today card: a long run with blocks opens its session, which is sent to the watch', async () => {
    try {
      const card = await todayCard('long-blocks')
      await headingIs(card.locator('.text-card-heading'), BLOCKS_TITLE, 'the card title')
      const pace = 'Entre 4:50 /km et 4:40 /km'
      if (!spaced(await card.innerText()).includes(pace)) throw new Error(`the card shows no "${pace}"`)
      if (spaced(await card.innerText()).includes(enduranceLine())) throw new Error('the card of a session shows the endurance pace too')
      await noSideScroll('today long run with blocks')
      await shot('05d1-today-long-blocks')
      // reached from the card's own link, so that a card without it fails here
      const open = card.getByRole('link', { name: 'Voir la séance' })
      try {
        await open.click({ timeout: 5000 })
      } catch {
        throw new Error('the card offers no "Voir la séance" for a long run with blocks')
      }
      await page.waitForURL(/#\/training-status\/session/, { timeout: 10_000 })
      const steps = page.locator('main ol:not([inert] *) > li .text-item-title:first-child')
      await steps.first().waitFor({ timeout: 10_000 })
      await pageRendered('session page of a long run')
      const titles = (await steps.allInnerTexts()).map(spaced)
      const wanted = ['En facile', '2 × 10 min', '3 min de récupération entre les répétitions', "En facile jusqu'à 16 km"]
      if (JSON.stringify(titles) !== JSON.stringify(wanted)) {
        throw new Error(`the steps are ${JSON.stringify(titles)}, expected ${JSON.stringify(wanted)}`)
      }
      const firstStep = spaced(await page.locator('main ol:not([inert] *) > li').first().innerText())
      if (!firstStep.includes('30 min')) throw new Error(`the easy part shows no duration of 30 min: "${firstStep}"`)
      const workStep = spaced(await page.locator('main ol:not([inert] *) > li').nth(1).innerText())
      if (!workStep.includes(pace)) throw new Error(`the blocks show no "${pace}": "${workStep}"`)
      if (await page.locator('main ol[data-slot="card"]:not([inert] *)').count() !== 1) throw new Error('the steps are not in one card')
      const byFeel = "Courez les blocs à la sensation : plus lent que la fourchette, c'est très bien."
      if (!spaced(await page.locator('main').innerText()).includes(byFeel)) throw new Error('no line saying to run the blocks by feel')
      await noSideScroll('session page of a long run')
      await page.screenshot({ path: `${SHOTS}05d2-session-long-blocks.png`, fullPage: true })
      const send = page.getByRole('button', { name: /Envoyer sur ma montre/ })
      const started = Date.now()
      try {
        await send.click({ timeout: 5000 })
      } catch {
        throw new Error('the session page of a long run offers no sending to the watch')
      }
      await text('Séance envoyée').waitFor({ timeout: 10_000 })
      await sentOnce(started, fixtureSuggestion?.day, 'run')
    } finally {
      await setTodayRun('fixture')
    }
  })

  await check('today card: a long run without blocks, as cached before them, still shows', async () => {
    try {
      const card = await todayCard('long-plain')
      await headingIs(card.locator('.text-card-heading'), 'Sortie longue', 'the card title')
      if (!(await card.getByRole('link', { name: 'Voir la séance' }).count())) {
        throw new Error('the card offers no "Voir la séance" for a long run without blocks')
      }
      if (!(await card.getByText('Pourquoi ?').count())) throw new Error('the card does not fold its reasons under "Pourquoi ?"')
      await showsEndurance(card, 'the card of a long run without blocks')
      await shot('05d3-today-long-plain')
      await page.goto(`${BASE}/index.html#/training-status/session`)
      await headingIs(page.locator('main h3'), 'Sortie longue', 'the session page title')
      await pageRendered('session page of a long run without blocks')
      await showsEndurance(page.locator(shownOnly('main')).first(), 'the session page of a long run without blocks')
    } finally {
      // the checks after this one read the fixture's own day
      const card = await todayCard('fixture')
      const started = Date.now()
      while (spaced(await card.locator('.text-card-heading').first().innerText()) === 'Sortie longue') {
        if (Date.now() - started > 15_000) throw new Error("the fixture's day did not come back on the card")
        await sleep(300)
      }
    }
  })

  await check('today card: an easy run opens its session, which is sent to the watch', async () => {
    try {
      const card = await todayCard('easy')
      await headingIs(card.locator('.text-card-heading'), 'Footing facile', 'the card title')
      if (!(await card.getByText('Pourquoi ?').count())) throw new Error('the card does not fold its reasons under "Pourquoi ?"')
      await showsEndurance(card, 'the card of an easy run')
      await noSideScroll('today easy run')
      await shot('05d4-today-easy')
      await page.setViewportSize({ width: 1280, height: 900 })
      try {
        await showsEndurance(card, 'the card of an easy run on a wide screen')
        await noSideScroll('today easy run, wide screen')
        await shot('05d4b-today-easy-wide')
      } finally {
        await page.setViewportSize({ width: 390, height: 844 })
      }
      const open = card.getByRole('link', { name: 'Voir la séance' })
      try {
        await open.click({ timeout: 5000 })
      } catch {
        throw new Error('the card offers no "Voir la séance" for an easy run')
      }
      await page.waitForURL(/#\/training-status\/session/, { timeout: 10_000 })
      await headingIs(page.locator('main h3'), 'Footing facile', 'the session page title')
      await pageRendered('session page of an easy run')
      await showsEndurance(page.locator(shownOnly('main')).first(), 'the session page of an easy run')
      await page.screenshot({ path: `${SHOTS}05d5-session-easy.png`, fullPage: true })
      const send = page.getByRole('button', { name: /Envoyer sur ma montre/ })
      const started = Date.now()
      try {
        await send.click({ timeout: 5000 })
      } catch {
        throw new Error('the session page of an easy run offers no sending to the watch')
      }
      await text('Séance envoyée').waitFor({ timeout: 10_000 })
      await sentOnce(started, fixtureSuggestion?.day, 'run')
    } finally {
      // the checks after this one read the fixture's own day
      const card = await todayCard('fixture')
      const started = Date.now()
      while (spaced(await card.locator('.text-card-heading').first().innerText()) === 'Footing facile') {
        if (Date.now() - started > 15_000) throw new Error("the fixture's day did not come back on the card")
        await sleep(300)
      }
    }
  })

  await check("today card: the fixture's hilly long run carries no endurance pace", async () => {
    const days = fixtureSuggestion?.days ?? []
    const hilly = days.find((d) => d.kind === 'long' && !d.session && d.reasons.some((r) => r.code === 'long_hills'))
    if (!hilly) throw new Error('the fixture plans no hilly long run this week')
    await page.goto(`${BASE}/index.html#/training-status/session?day=${hilly.day}`)
    await headingIs(page.locator('main h3'), 'Sortie longue', 'the session page title')
    await pageRendered('session page of a hilly long run')
    const header = spaced(await page.locator(shownOnly('main')).first().innerText())
    if (header.includes(enduranceLine())) throw new Error(`a hilly long run shows "${enduranceLine()}"`)
  })

  const dayAhead = fixtureSuggestion?.days.find(
    (d) => d.day > fixtureSuggestion.day && !d.is_done && ['easy', 'quality', 'long'].includes(d.kind),
  )?.day
  const sendButton = () => page.getByRole('button', { name: 'Envoyer sur ma montre' })

  await check('offline: the page of a run to come needs the server to send it, and nothing is sent on return', async () => {
    if (!dayAhead) throw new Error('the fixture plans no run after its day')
    const left = []
    const leaving = (request) => {
      if (request.method() === 'POST' && new URL(request.url()).pathname.includes('/garmin/workouts')) left.push(request.url())
    }
    const started = Date.now()
    try {
      await page.goto(`${BASE}/index.html#/training-status/session?day=${dayAhead}`)
      await sendButton().waitFor({ timeout: 10_000 })
      await setMode('refuse')
      await page.reload()
      await page.getByTestId('offline-banner').waitFor({ timeout: 9000 })
      const needs = text('nécessite le serveur')
      await needs.waitFor({ state: 'detached', timeout: 10_000 })
      await sendButton().waitFor({ timeout: 8000 }).catch(() => {
        throw new Error(`offline, the page of ${dayAhead} offers no sending to the watch`)
      })
      page.on('request', leaving)
      await sendButton().click()
      await needs.waitFor({ timeout: 8000 }).catch(() => {
        throw new Error(`no "needs the server" message after a send offline from the page of ${dayAhead}`)
      })
      await sleep(500)
      const waiting = page.getByTestId('pending-count')
      if (await waiting.count()) throw new Error(`the send left a write waiting: "${await waiting.innerText()}"`)
      await shot('05m-session-ahead-offline')
      await setMode('ok')
      await page.getByTestId('sync-button').click()
      await sleep(3000)
      const reached = (await mockLog()).filter((e) => e.method === 'POST' && e.path.startsWith('/garmin/workouts') && e.at >= started)
      if (left.length || reached.length) {
        throw new Error(`offline: ${left.length} send(s) left the phone; back online: ${reached.length} reached the server`)
      }
    } finally {
      page.off('request', leaving)
      await setMode('ok')
      await page.reload()
      await page.getByTestId('offline-banner').waitFor({ state: 'detached', timeout: 10_000 })
    }
  })

  await check('session page of a run to come: sent to the watch for its own day', async () => {
    if (!dayAhead) throw new Error('the fixture plans no run after its day')
    await page.goto(`${BASE}/index.html#/training-status/session?day=${dayAhead}`)
    await pageRendered(`session page of ${dayAhead}`)
    await sendButton().waitFor({ timeout: 10_000 }).catch(() => {
      throw new Error(`the page of ${dayAhead}, to come this week, offers no sending to the watch`)
    })
    const started = Date.now()
    await sendButton().click()
    await text('Séance envoyée').waitFor({ timeout: 10_000 })
    await sentOnce(started, dayAhead, 'run')
    await watchState().waitFor({ timeout: 10_000 }).catch(() => {
      throw new Error(`once sent, the page of ${dayAhead} does not say the run is on the watch`)
    })
    await shot('05m2-session-ahead-sent')
  })

  // An old copy of the sends would call "on the watch" a session that changed or was removed since.
  await check('offline: what is on the watch is never read from the copy', async () => {
    try {
      if (!dayAhead) throw new Error('the fixture plans no run after its day')
      await page.goto(`${BASE}/index.html#/training-status/session?day=${dayAhead}`)
      await watchState().waitFor({ timeout: 10_000 }).catch(() => {
        throw new Error(`online, the page of ${dayAhead} does not say the run sent is on the watch`)
      })
      await setMode('refuse')
      await page.reload()
      await page.getByTestId('offline-banner').waitFor({ timeout: 9000 })
      await page.locator(shownOnly('main h3')).first().waitFor({ timeout: 10_000 })
      await pageRendered(`offline session page of ${dayAhead}`)
      // the send button shows until the sends are read: a read from the copy lands after it
      await sleep(2000)
      if (await watchState().count()) {
        throw new Error(`offline, the page of ${dayAhead} says "${(await watchState().innerText()).trim()}" from the copy`)
      }
      await sendButton().waitFor({ timeout: 8000 }).catch(() => {
        throw new Error(`offline, the page of ${dayAhead} offers no sending to the watch`)
      })
    } finally {
      await setMode('ok')
      await page.reload()
      await page.getByTestId('offline-banner').waitFor({ state: 'detached', timeout: 10_000 })
      await setTodayRun('fixture')
    }
  })

  await check('week page: a session moves and the preferred days are saved', async () => {
    await page.goto(`${BASE}/index.html#/training-status/week`)
    const menus = page.getByRole('button', { name: /Déplacer à/ })
    await menus.first().waitFor({ timeout: 10_000 })
    await menus.last().click()
    await page.getByRole('menuitem').first().waitFor({ timeout: 4000 })
    await shot('05g-week-move-menu')
    await page.getByRole('menuitem').first().click()
    // the mock does not replan the week, so the request is what is checked here
    const started = Date.now()
    for (;;) {
      const post = (await mockLog()).find((e) => e.method === 'POST' && e.path === '/training_status/moves')
      if (post) {
        if (JSON.parse(post.body).role !== 'long') throw new Error(`unexpected move ${post.body}`)
        break
      }
      if (Date.now() - started > 8000) throw new Error('no POST /training_status/moves')
      await sleep(300)
    }
    await page.goto(`${BASE}/index.html#/training-status/settings`)
    // the race card on the same page has a select of its own
    const card = page.locator(shownOnly('[data-slot="card"]'), { hasText: 'Ma semaine de course' })
    // the number of running days comes first in the card: the preferred days are the selects after it
    const preferredDays = card.locator('select:not([name="runs-per-week"])')
    await card.scrollIntoViewIfNeeded()
    await preferredDays.first().selectOption('1')
    const saved = Date.now()
    for (;;) {
      const put = (await mockLog()).find((e) => e.method === 'PUT' && e.path === '/training_status/session-days')
      if (put) {
        if (JSON.parse(put.body).vo2max !== 1) throw new Error(`unexpected body ${put.body}`)
        break
      }
      if (Date.now() - saved > 8000) throw new Error('no PUT /training_status/session-days')
      await sleep(300)
    }
    // a second change right after: it must be made against the version the first one returned
    await preferredDays.nth(1).selectOption('3')
    const second = Date.now()
    for (;;) {
      const puts = (await mockLog()).filter((e) => e.method === 'PUT' && e.path === '/training_status/session-days')
      if (puts.length >= 2) break
      if (Date.now() - second > 8000) throw new Error('no second PUT /training_status/session-days')
      await sleep(300)
    }
    await sleep(800)
    if (await text('autre appareil').count()) throw new Error('the second save was refused as stale')
    if (await text('Pas enregistré').count()) throw new Error('the second save failed')
    await noSideScroll('settings with plan')
    await page.screenshot({ path: `${SHOTS}05h-week-plan.png`, fullPage: true })
  })

  await check('settings: "Réglages" in the head of the week opens the settings, and its arrow goes back to the week', async () => {
    await page.goto(`${BASE}/index.html#/training-status/week`)
    const link = page.locator('main header').getByRole('link', { name: 'Réglages', exact: true })
    await link.waitFor({ timeout: 10_000 })
    await link.click()
    await page.waitForURL(/#\/training-status\/settings$/, { timeout: 10_000 })
    await renfoCard().waitFor({ timeout: 10_000 })
    await intentCard().waitFor({ timeout: 10_000 })
    await page.locator('#race').waitFor({ timeout: 10_000 })
    await page.locator('main header').getByRole('button', { name: 'Retour', exact: true }).click()
    await page.waitForURL(/#\/training-status\/week$/, { timeout: 10_000 })
  })

  // ---- a first visit to the settings at an anchor: the four cards above fill after the arrival -------------
  const cardPaths = [
    '/training_status/goal',
    '/training_status/declared-level',
    '/training_status/intent',
    '/training_status/session-days',
    '/training_status/strength-settings',
  ]
  const heldCards = /\/api\/v1\/training_status\/(goal|declared-level|intent|session-days|strength-settings)(\?|$)/
  const released = () => {
    let open
    const gate = new Promise((resolve) => (open = resolve))
    return { gate, open }
  }
  // holds each GET of the four cards on the gate its path names
  const holdCards = (gateOf) => {
    const passed = []
    const hold = async (route) => {
      const path = new URL(route.request().url()).pathname.replace(/^\/api\/v1/, '')
      if (route.request().method() === 'GET') {
        await gateOf(path)
        passed.push(path)
      }
      await route.continue().catch(() => {})
    }
    return { hold, passed }
  }
  const cardAnswered = (path) =>
    page.waitForResponse((r) => r.request().method() === 'GET' && new URL(r.url()).pathname.endsWith(path), { timeout: 10_000 })
  // the card's top against its own scroll margin, and against the top bar and the bottom bar really drawn
  const placeOf = (anchor) =>
    page.evaluate((anchor) => {
      const card = document.querySelector(`#${anchor}:not([inert] *)`)
      const bar = document.querySelector('header.sticky:not([inert] *)')
      return {
        card: card ? Math.round(card.getBoundingClientRect().top) : null,
        margin: card ? Math.round(parseFloat(getComputedStyle(card).scrollMarginTop)) : null,
        y: Math.round(window.scrollY),
        bar: bar ? Math.round(bar.getBoundingClientRect().bottom) : null,
        nav: Math.round(document.querySelector('nav.sticky:not([inert] *)')?.getBoundingClientRect().top ?? window.innerHeight),
        end: Math.round(document.documentElement.scrollHeight - window.innerHeight),
      }
    }, anchor)
  const stillAt = async (anchor) => {
    let seen = await placeOf(anchor)
    for (const started = Date.now(); Date.now() - started < 3000; ) {
      await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))))
      const now = await placeOf(anchor)
      if (now.card === seen.card && now.y === seen.y && now.end === seen.end) return now
      seen = now
    }
    return seen
  }
  const placeLine = (anchor) => (label, at) =>
    `${label}: #${anchor} ${at.card === null ? 'absent' : `at ${at.card}px, scroll margin ${at.margin}px`}, top bar ends at ${at.bar ?? 'no top bar'}px, scrollY ${at.y}/${at.end}`
  // a missing top bar fails here: compared with 0, a card hidden under it would pass
  const offScreen = (at) => at.bar === null || at.card < at.bar || at.card > at.nav - 120
  const settingsDaysCard = () => page.locator(shownOnly('[data-slot="card"]'), { hasText: 'Ma semaine de course' })
  // a relaunch with nothing of the four cards on the phone: the query cache dies with the reload, the stored answers here
  const relaunchWithoutCards = async (tab) => {
    await page.goto(`${BASE}/index.html#/training-status/${tab}`)
    await dropStoredAnswers(cardPaths)
    await page.reload()
  }
  /** Deletes the phone's stored answers to `paths`, a path ending in `*` naming those it starts; seen once reloaded. */
  function dropStoredAnswers(paths) {
    return page.evaluate(
      (paths) =>
        new Promise((resolve, reject) => {
          const open = indexedDB.open('endurain-responses')
          open.onerror = () => reject(open.error)
          open.onsuccess = () => {
            const db = open.result
            if (!db.objectStoreNames.contains('kv')) return resolve()
            const tx = db.transaction('kv', 'readwrite')
            const store = tx.objectStore('kv')
            const keys = store.getAllKeys()
            keys.onsuccess = () => {
              const named = (path) => paths.some((p) => (p.endsWith('*') ? path.startsWith(p.slice(0, -1)) : path === p))
              for (const key of keys.result) if (named(String(key).split('|')[1])) store.delete(key)
            }
            tx.oncomplete = () => (db.close(), resolve())
            tx.onerror = () => reject(tx.error)
          }
        }),
      paths,
    )
  }

  // ---- the race aimed at: a versioned record the plan reads ----------------------------
  const goalWrites = async (since) =>
    (await mockLog()).filter((e) => e.method === 'PUT' && e.path === '/training_status/goal' && e.at >= since)
  const goalLine = /Semi du .+ · J-45 · préparation spécifique/

  await check('race goal: "Fixer une course" on a first visit ends on the race, below the top bar, once the other cards have filled', async () => {
    // the race answers first, the three other cards after: the page scrolls again once they have filled
    const goalGate = released()
    const aboveGate = released()
    const { hold, passed } = holdCards((path) => (path === '/training_status/goal' ? goalGate : aboveGate).gate)
    const still = () => stillAt('race')
    const line = placeLine('race')
    await page.setViewportSize({ width: 390, height: 640 })
    await page.route(heldCards, hold)
    try {
      await relaunchWithoutCards('overview')
      const set = page.getByRole('link', { name: 'Fixer une course' }).and(page.locator(shownOnly('*')))
      await set.waitFor({ timeout: 10_000 })
      await set.click()
      await page.waitForURL(/#\/training-status\/settings#race$/, { timeout: 10_000 })
      await page.locator(shownOnly('main h2')).first().waitFor({ timeout: 10_000 })
      const arrival = await still()
      if ((await settingsDaysCard().count()) || (await renfoCard().count())) {
        throw new Error(`not a first visit: a settings card filled while its answer was held (${line('arrival', arrival)})`)
      }
      const goalIn = cardAnswered('/training_status/goal')
      goalGate.open()
      await goalIn
      const afterGoal = await still()
      const aboveIn = Promise.all(cardPaths.slice(1).map(cardAnswered))
      aboveGate.open()
      await aboveIn
      await settingsDaysCard().waitFor({ timeout: 10_000 })
      await renfoCard().waitFor({ timeout: 10_000 })
      await intentCard().locator('button:not([disabled])').first().waitFor({ timeout: 10_000 })
      const filled = await still()
      const trail = [line('arrival', arrival), line('race answered', afterGoal), line('all four filled', filled)].join('; ')
      const missing = cardPaths.filter((path) => !passed.includes(path))
      if (missing.length) throw new Error(`not read from the network: ${missing.join(', ')} (${trail})`)
      if (filled.card === null) throw new Error(`no race card (${trail})`)
      if (filled.end <= 0) throw new Error(`the filled page is too short to scroll (${trail})`)
      if (offScreen(filled)) {
        await shot('05i-settings-race-first-visit')
        throw new Error(`the race card is under the top bar or off screen, bottom bar at ${filled.nav}px (${trail})`)
      }
      await page.locator('main header').getByRole('button', { name: 'Retour', exact: true }).click()
      await page.waitForURL(/#\/training-status\/overview$/, { timeout: 10_000 }).catch(() => {
        throw new Error(`the back arrow from the race went to ${page.url()}, not to Today`)
      })
    } finally {
      goalGate.open()
      aboveGate.open()
      await page.unroute(heldCards, hold)
      await page.setViewportSize({ width: 390, height: 844 })
    }
  })

  await check('settings: the threshold line of Charge on a first visit ends on the threshold card at its scroll margin, once the cards above it have filled, with Charge lit and the arrow back to Charge', async () => {
    // the cards above the threshold card answer after the arrival: the page scrolls again once they have filled
    const cardsGate = released()
    const { hold, passed } = holdCards(() => cardsGate.gate)
    const still = () => stillAt('easy-hr')
    const line = placeLine('easy-hr')
    await page.setViewportSize({ width: 390, height: 640 })
    await page.route(heldCards, hold)
    try {
      await relaunchWithoutCards('load')
      const link = page.locator(shownOnly('a[href$="#/training-status/settings#easy-hr"]'))
      await link.waitFor({ timeout: 10_000 })
      if ((await link.innerText()).trim() !== 'Modifier') throw new Error(`the threshold line of Charge links as "${await link.innerText()}"`)
      await link.scrollIntoViewIfNeeded()
      await link.click()
      await page.waitForURL(/#\/training-status\/settings#easy-hr$/, { timeout: 10_000 })
      await page.locator(shownOnly('main h2')).first().waitFor({ timeout: 10_000 })
      const arrival = await still()
      if ((await settingsDaysCard().count()) || (await renfoCard().count())) {
        throw new Error(`not a first visit: a settings card filled while its answer was held (${line('arrival', arrival)})`)
      }
      const filledIn = Promise.all(cardPaths.map(cardAnswered))
      cardsGate.open()
      await filledIn
      await settingsDaysCard().waitFor({ timeout: 10_000 })
      await renfoCard().waitFor({ timeout: 10_000 })
      await page.locator(shownOnly('#race')).waitFor({ timeout: 10_000 })
      await intentCard().locator('button:not([disabled])').first().waitFor({ timeout: 10_000 })
      const filled = await still()
      const trail = [line('arrival', arrival), line('all four filled', filled)].join('; ')
      const missing = cardPaths.filter((path) => !passed.includes(path))
      if (missing.length) throw new Error(`not read from the network: ${missing.join(', ')} (${trail})`)
      if (filled.card === null) throw new Error(`no threshold card (${trail})`)
      if (Math.abs(filled.card - filled.margin) > 1) {
        await shot('05i-settings-easy-hr-first-visit')
        if (filled.y >= filled.end && filled.card > filled.margin) {
          throw new Error(`the page ends too soon for the threshold card to reach its scroll margin (${trail})`)
        }
        throw new Error(`the threshold card does not end at its scroll margin (${trail})`)
      }
      // at its own margin is not enough: a margin lost puts the card under the top bar, at 0
      if (offScreen(filled)) {
        await shot('05i-settings-easy-hr-first-visit')
        throw new Error(`the threshold card is under the top bar or off screen, bottom bar at ${filled.nav}px (${trail})`)
      }
      // a page without a tab marks the tab it was opened from as current
      const tabs = page.locator(shownOnly('main nav[aria-label]')).first()
      await tabs
        .locator('a[aria-current="true"]', { hasText: 'Charge' })
        .waitFor({ timeout: 8000 })
        .catch(async () => {
          const lit = await tabs.locator('a[aria-current]').allInnerTexts()
          throw new Error(`the settings opened from Charge light [${lit.join(', ')}], not "Charge"`)
        })
      await page.locator('main header').getByRole('button', { name: 'Retour', exact: true }).click()
      await page.waitForURL(/#\/training-status\/load$/, { timeout: 10_000 }).catch(() => {
        throw new Error(`the back arrow from the threshold card went to ${page.url()}, not to Charge`)
      })

      await page.goto(`${BASE}/index.html#/training-status/week`)
      const settings = page.locator('main header').getByRole('link', { name: 'Réglages', exact: true })
      await settings.waitFor({ timeout: 10_000 })
      await settings.click()
      await page.waitForURL(/#\/training-status\/settings$/, { timeout: 10_000 })
      await page.locator(shownOnly('#race')).waitFor({ timeout: 10_000 })
      const plain = await still()
      if (plain.y !== 0) throw new Error(`opened from the week without an anchor, the settings start at scrollY ${plain.y}, not at the top`)
    } finally {
      cardsGate.open()
      await page.unroute(heldCards, hold)
      await page.setViewportSize({ width: 390, height: 844 })
    }
  })

  await check('race goal: the simulated server keeps it versioned and checked like the real one', async () => {
    const url = `${BASE}/api/v1/training_status/goal`
    const auth = { Authorization: 'Bearer at-check', 'Content-Type': 'application/json' }
    const half = { day: goalDay, kind: 'half', distance_m: 21097.5, ascent_m: null, target_seconds: null }
    const read = await fetch(url, { headers: auth })
    const { version } = await read.json()
    const answers = []
    const put = async (label, ifMatch, goal) => {
      const headers = ifMatch === undefined ? auth : { ...auth, 'If-Match': ifMatch }
      const answer = await fetch(url, { method: 'PUT', headers, body: JSON.stringify(goal) })
      answers.push(`${label} -> ${answer.status}`)
    }
    await put('no If-Match', undefined, half)
    await put('*', '*', half)
    await put('stale', `"${version + 1}"`, half)
    await put('extra key', `"${version}"`, { ...half, version })
    await put('climb on a half', `"${version}"`, { ...half, ascent_m: 200 })
    const wanted = ['no If-Match -> 428', '* -> 400', 'stale -> 412', 'extra key -> 422', 'climb on a half -> 422']
    if (read.headers.get('etag') !== `"${version}"` || answers.join(', ') !== wanted.join(', ')) {
      throw new Error(`GET ETag ${read.headers.get('etag')} for version ${version}; PUT ${answers.join(', ')}`)
    }
  })

  await check('race goal: a half set on the settings from "Fixer une course" shows on the Today card and the week', async () => {
    if (!goalDay) throw new Error('the fixture carries no suggestion day to set a race from')
    await page.goto(`${BASE}/index.html#/training-status/overview`)
    const set = page.getByRole('link', { name: 'Fixer une course' })
    await set.waitFor({ timeout: 10_000 })
    await set.click()
    await page.waitForURL(/#\/training-status\/settings#race$/, { timeout: 10_000 })
    const card = page.locator('#race')
    const change = card.getByRole('button', { name: 'Modifier' })
    // sends the form with this kind and returns the answer, after checking the one PUT that went out
    const save = async (kind, metres, ifMatch) => {
      await card.locator('#training-status-race-kind').selectOption(kind)
      const started = Date.now()
      const answered = page.waitForResponse(
        (r) => r.request().method() === 'PUT' && r.url().endsWith('/training_status/goal'),
        { timeout: 8000 },
      )
      await card.locator('button[type=submit]').click()
      const response = await answered
      await sleep(300)
      const writes = await goalWrites(started)
      const sent = JSON.parse(writes[0]?.body || '{}')
      if (
        writes.length !== 1 ||
        response.status() !== 200 ||
        writes[0].headers?.['if-match'] !== ifMatch ||
        sent.day !== goalDay ||
        sent.kind !== kind ||
        sent.distance_m !== metres ||
        sent.target_seconds !== null
      ) {
        const seen = writes.map((e) => `${e.body} If-Match ${e.headers?.['if-match'] ?? 'none'} -> ${e.status}`)
        throw new Error(`expected one PUT of a ${kind} on ${goalDay} at If-Match ${ifMatch} answered 200, saw ${seen.join('; ') || 'none'}`)
      }
      return response
    }
    const day = card.locator('#training-status-race-day')
    await day.waitFor({ timeout: 10_000 })
    await day.fill(goalDay)
    // the race set before sign-in and taken off since left the record past version 0
    const { version } = await mockRecord('goal')
    const first = await save('10k', 10000, `"${version}"`)
    if (first.headers()['etag'] !== `"${version + 1}"`) throw new Error(`the saved race came back with ETag ${first.headers()['etag'] ?? 'none'}`)
    // changed again at once: the second write names the version the first returned
    await change.click({ timeout: 8000 })
    const second = await save('half', 21097.5, `"${version + 1}"`)
    if (second.headers()['etag'] !== `"${version + 2}"`) throw new Error(`the changed race came back with ETag ${second.headers()['etag'] ?? 'none'}`)
    await change.waitFor({ timeout: 8000 })
    await noSideScroll('settings with a race')
    await page.goto(`${BASE}/index.html#/training-status/week`)
    try {
      await text(goalLine).waitFor({ timeout: 10_000 })
    } catch {
      throw new Error(`the week does not show a line like ${goalLine}`)
    }
    await noSideScroll('week with a race')
    await page.screenshot({ path: `${SHOTS}05j-week-goal-light.png`, fullPage: true })

    await page.goto(`${BASE}/index.html#/training-status/overview`)
    const line = page.getByRole('link', { name: goalLine })
    try {
      await line.waitFor({ timeout: 10_000 })
    } catch {
      throw new Error(`the Today card does not show a line like ${goalLine}`)
    }
    const predicted = /Chrono prédit le jour J : .+ \(entre .+ et .+\)/
    if (!(await line.getByText(predicted).count())) {
      throw new Error(`the Today card shows no predicted time with its range: "${(await line.innerText()).replace(/\s+/g, ' ')}"`)
    }
    if (await set.count()) throw new Error('the Today card still offers "Fixer une course" with a race set')
    await noSideScroll('today with a race')
    await shot('05k-today-goal-light')
  })

  // ---- the weeks to the race: the planning tab, opened from the race line of the week ---------------------
  const planningPath = /#\/training-status\/planning$/
  const raceWeeksLink = () => page.locator(shownOnly('main a[href$="#/training-status/planning"]'))
  const statusAsked = async () => (await mockLog()).filter((e) => e.method === 'GET' && e.path === '/training_status').length
  const mainSlice = async () =>
    (await page.locator(shownOnly('main')).first().innerText().catch(() => '')).replace(/\s+/g, ' ').slice(0, 200)
  const servedStatus = async () => {
    const answer = await fetch(`${BASE}/api/v1/training_status`, { headers: { Authorization: 'Bearer at-check' } })
    return answer.json()
  }
  const servedGoal = async () => {
    const { suggestion } = await servedStatus()
    return suggestion?.goal ? { ...suggestion.goal, monday: suggestion.week?.start } : null
  }
  // kilometres as the screens round them: a tenth under 10 km, else whole
  const kmShown = (km) => (km > 0 && km < 10 ? Math.round(km * 10) / 10 : Math.round(km))
  const shownNumber = (value) => Number(value.replace(/[\s  ]|km/g, '').replace(',', '.'))
  const rowNames = () => planningPart('row').locator('[data-test="row-name"]').allInnerTexts()

  /** The tab drawn from `weeks`, the plan served: a column per week, the race in the head, its phases among the blocks. */
  async function racePlanningShown(label, weeks, phases) {
    if (!weeks.some((week) => week.race)) throw new Error(`${label}: the simulated plan serves no race week (${weeks.length} weeks)`)
    let columns = 0
    for (const started = Date.now(); ; await sleep(200)) {
      columns = await planningPart('column').count()
      if (columns === weeks.length) break
      if (Date.now() - started > 10_000) {
        throw new Error(`${label}: ${columns} column(s) on ${page.url()}, not the ${weeks.length} weeks served (GET /training_status seen ${await statusAsked()} time(s); page: "${await mainSlice()}")`)
      }
    }
    const head = (await planningPart('head').innerText()).replace(/\s+/g, ' ')
    if (!/^Semi du /.test(head)) throw new Error(`${label}: the head reads "${head}", not the race`)
    const names = await rowNames()
    const missing = phases.filter((phase) => !names.some((name) => name.trim() === phase))
    if (missing.length) throw new Error(`${label}: no row named ${missing.join(', ')} among [${names.join(', ')}]`)
    if (!(await planningPart('race').count())) throw new Error(`${label}: no row names the race`)
    await noSideScroll(label)
  }
  /** The facts of `goal.preparation` in the blocks card: what was run since it began. */
  async function preparationFaults(goal) {
    const prep = goal.preparation
    const facts = await page.locator(shownOnly('main [data-fact]')).evaluateAll((all) =>
      all.map((fact) => ({ name: fact.dataset.fact, parts: [...fact.querySelectorAll('dd')].map((dd) => dd.textContent.trim()) })),
    )
    const wanted = !prep
      ? []
      : [
          ...(prep.longest_run_km == null ? [] : [{ name: 'longest', value: kmShown(prep.longest_run_km) }]),
          ...(prep.weekly_run_km == null ? [] : [{ name: 'weekly', value: kmShown(prep.weekly_run_km) }]),
          { name: 'sessions', value: prep.main_sessions_run },
        ]
    if (facts.map((fact) => fact.name).join(',') !== wanted.map((fact) => fact.name).join(',')) {
      return [`facts [${facts.map((fact) => fact.name).join(', ')}], not [${wanted.map((fact) => fact.name).join(', ')}]`]
    }
    const faults = []
    wanted.forEach((fact, i) => {
      const shown = facts[i].parts[0] ?? ''
      if (Math.abs(shownNumber(shown) - fact.value) > 0.001) faults.push(`fact ${fact.name} "${shown}", not ${fact.value}`)
    })
    const longest = facts.find((fact) => fact.name === 'longest')
    if (longest && !longest.parts[1]) faults.push(`the longest run (${prep.longest_run_date}) shows no day`)
    return faults
  }
  // A restart forgets which stored answers the app's writes made stale: the race and status are read again.
  const restartWithServedRace = async () => {
    await dropStoredAnswers(['/training_status', '/training_status/goal'])
    await page.reload()
  }

  await check('race goal: the race line of the week opens the planning tab, the race in its head and its phases among the blocks, back and offline', async () => {
    await page.goto(`${BASE}/index.html#/training-status/week`)
    try {
      await text(goalLine).waitFor({ timeout: 10_000 })
    } catch {
      throw new Error(`the week does not show a line like ${goalLine} (page: "${await mainSlice()}")`)
    }
    if (!(await raceWeeksLink().count())) throw new Error('the race line of the week is not a link to #/training-status/planning')
    const link = page.getByRole('link', { name: /^Les semaines jusqu'à la course : Semi du / })
    if (!(await link.count())) throw new Error(`the link to the planning is not named after the race line: "${await raceWeeksLink().first().getAttribute('aria-label')}"`)
    await link.first().click()
    await page.waitForURL(planningPath, { timeout: 10_000 }).catch(() => {
      throw new Error(`the race line led to ${page.url()}`)
    })
    await pageRendered('the planning of the race')
    const weeks = (await servedStatus()).planning?.weeks ?? []
    await racePlanningShown('the planning of the race', weeks, ['Préparation spécifique', 'Affûtage'])
    await shot('05l-race-planning-light')
    try {
      await page.setViewportSize({ width: 360, height: 844 })
      await noSideScroll('the planning of the race at 360 px')
    } finally {
      await page.setViewportSize({ width: 390, height: 844 })
    }

    await page.goBack()
    await page.waitForURL(/#\/training-status\/week$/, { timeout: 10_000 }).catch(() => {
      throw new Error(`back from the planning led to ${page.url()}`)
    })
    await text(goalLine).waitFor({ timeout: 10_000 })

    await page.goto(`${BASE}/index.html#/training-status/planning`)
    await racePlanningShown('the planning of the race online again', weeks, ['Préparation spécifique', 'Affûtage'])
    await setMode('refuse')
    try {
      await page.reload()
      await page.getByTestId('offline-banner').waitFor({ timeout: 9000 })
      await pageRendered('the planning of the race offline')
      await racePlanningShown('the planning of the race offline', weeks, ['Préparation spécifique', 'Affûtage'])
      await shot('05l2-race-planning-offline')
    } finally {
      await setMode('ok')
      await restartWithServedRace()
      await page.getByTestId('offline-banner').waitFor({ state: 'detached', timeout: 10_000 }).catch(() => {})
    }
  })

  await check('race goal: the preparation so far shows in facts among the blocks, a finished week opens My week on it, nothing wider than the screen', async () => {
    const goal = await servedGoal()
    if (!goal?.preparation || !goal.weeks.some((week) => week.done && week.start_date < goal.monday)) {
      throw new Error(`the simulated race serves no finished week of its preparation (preparation ${JSON.stringify(goal?.preparation)})`)
    }
    const week = goal.weeks.filter((w) => w.done && w.start_date < goal.monday).at(-1).start_date
    await page.goto(`${BASE}/index.html#/training-status/planning?week=${week}`)
    await pageRendered('preparation so far')
    await page.locator(shownOnly('main [data-fact]')).first().waitFor({ timeout: 10_000 }).catch(async () => {
      throw new Error(`the planning shows no facts of the preparation (page: "${await mainSlice()}")`)
    })
    const faults = await preparationFaults(goal)
    if (faults.length) throw new Error(`preparation so far: ${faults.join('; ')}`)
    await noSideScroll('preparation so far at 390 px')
    await page.screenshot({ path: `${SHOTS}05l4-race-preparation-light.png`, fullPage: true })
    try {
      await page.setViewportSize({ width: 360, height: 844 })
      await noSideScroll('preparation so far at 360 px')
      await page.screenshot({ path: `${SHOTS}05l5-race-preparation-360.png`, fullPage: true })
    } finally {
      await page.setViewportSize({ width: 390, height: 844 })
    }
    await page.locator(shownOnly('main a[data-test="planning-block"]')).click()
    await page.waitForURL(new RegExp(`#/training-status/week\\?week=${week}$`), { timeout: 10_000 }).catch(() => {
      throw new Error(`the block of ${week} led to ${page.url()}`)
    })
    await weekPager().locator('section > ol > li').first().waitFor({ timeout: 10_000 }).catch(async () => {
      throw new Error(`the week ${week} opened from the planning shows no day (page: "${await mainSlice()}")`)
    })
  })

  await check('race goal: the weeks to the race typed as an address wait for the status, fit 360 px a year ahead, and draw no race once the plan drops it', async () => {
    const heldStatus = /\/api\/v1\/training_status(\?|$)/
    const gate = released()
    const hold = async (route) => {
      if (route.request().method() === 'GET') await gate.gate
      await route.continue().catch(() => {})
    }
    try {
      await fetch(`${BASE}/__mock/race?at=far`)
      const { planning } = await servedStatus()
      if ((planning?.weeks ?? []).length <= 30) {
        throw new Error(`the simulated far race serves ${(planning?.weeks ?? []).length} weeks of plan, not more than 30`)
      }
      await page.setViewportSize({ width: 360, height: 844 })
      await page.goto(`${BASE}/index.html#/training-status/week`)
      await dropStoredAnswers(['/training_status'])
      await page.route(heldStatus, hold)
      // the app's own telemetry logs to the console while a read waits; only an error the page did not catch counts
      const crashes = []
      const crashed = (error) => crashes.push(String(error).slice(0, 200))
      page.on('pageerror', crashed)
      await page.goto(`${BASE}/index.html#/training-status/race`)
      await page.reload()
      try {
        await page.locator(shownOnly('main [aria-busy="true"]')).first().waitFor({ timeout: 10_000 })
      } catch {
        throw new Error(`typed address, status held: no loading state on ${page.url()} (page: "${await mainSlice()}")`)
      }
      await pageRendered('typed address, status held')
      if (!planningPath.test(page.url())) throw new Error(`typed address, status held: on ${page.url()}, not the planning`)
      gate.open()
      await racePlanningShown('typed address, a year ahead', planning.weeks, ['Préparation générale', 'Préparation spécifique', 'Affûtage'])
      if (!(await planningPart('months').count())) throw new Error('a year ahead, the chart marks no month')
      await shot('05l3-race-planning-year-360')
      page.off('pageerror', crashed)
      if (crashes.length) throw new Error(`typed address: ${crashes.join(' | ')}`)
      if (await text("Statut d'entraînement indisponible").count()) throw new Error('typed address: the status is said unavailable')
      await page.unroute(heldStatus, hold)

      await fetch(`${BASE}/__mock/race?at=gone`)
      if (await servedGoal()) throw new Error('the simulated plan back to its cycle still serves the race')
      const cycle = (await servedStatus()).planning?.weeks ?? []
      await dropStoredAnswers(['/training_status'])
      await page.reload()
      for (const started = Date.now(); (await planningPart('column').count()) !== cycle.length; await sleep(200)) {
        if (Date.now() - started > 10_000) {
          throw new Error(`the planning of a race the plan dropped draws ${await planningPart('column').count()} weeks, not the ${cycle.length} served`)
        }
      }
      if (await planningPart('race').count()) throw new Error('the planning of a race the plan dropped still names a race')
      await pageRendered('the planning of a race the plan dropped')
    } finally {
      gate.open()
      await page.unroute(heldStatus, hold).catch(() => {})
      await fetch(`${BASE}/__mock/race?at=stored`).catch(() => {})
      await page.setViewportSize({ width: 390, height: 844 })
      await page.goto(`${BASE}/index.html#/training-status/week`).catch(() => {})
      await restartWithServedRace().catch(() => {})
      await text(goalLine).waitFor({ timeout: 10_000 }).catch(() => {})
    }
  })

  await check('race goal: a race run keeps its weeks while the plan keeps it, opened on its week from the race card of the settings, and offline', async () => {
    try {
      await fetch(`${BASE}/__mock/race?at=past`)
      const past = await servedGoal()
      if (past?.phase !== 'after' || !past.weeks.length || past.weeks.some((week) => !week.done || week.is_light)) {
        throw new Error(`the simulated past race serves phase ${past?.phase} and ${past?.weeks?.length ?? 0} weeks, not all run`)
      }
      const raceMonday = past.weeks.at(-1).start_date
      await page.goto(`${BASE}/index.html#/training-status/settings#race`)
      await restartWithServedRace()
      const open = page.locator(shownOnly('#race [data-test="past-race-weeks"]'))
      try {
        await open.waitFor({ timeout: 10_000 })
      } catch {
        const shown = (await page.locator('#race').innerText().catch(() => 'no race card')).replace(/\s+/g, ' ').slice(0, 200)
        throw new Error(`the race card of a race run offers no way to its weeks: "${shown}"`)
      }
      await open.click()
      const wanted = `#/training-status/planning?week=${raceMonday}`
      await page.waitForURL((url) => url.hash === wanted, { timeout: 10_000 }).catch(() => {
        throw new Error(`the race card led to ${page.url()}, not ${wanted}`)
      })
      await pageRendered('race run')
      await planningPart('week').waitFor({ timeout: 10_000 })
      if (!(await planningPart('column').count())) throw new Error('the planning of a race run draws no week')
      await noSideScroll('race run at 390 px')
      await page.screenshot({ path: `${SHOTS}05l6-race-after-light.png`, fullPage: true })
      await setMode('refuse')
      try {
        await page.reload()
        await page.getByTestId('offline-banner').waitFor({ timeout: 9000 })
        await pageRendered('race run offline')
        if (page.url().split('#')[1] !== wanted.slice(1)) throw new Error(`race run offline: left for ${page.url()}`)
        await planningPart('week').waitFor({ timeout: 10_000 })
        await page.screenshot({ path: `${SHOTS}05l7-race-after-offline.png`, fullPage: true })
      } finally {
        await setMode('ok')
      }
    } finally {
      await fetch(`${BASE}/__mock/race?at=stored`).catch(() => {})
      await page.goto(`${BASE}/index.html#/training-status/week`).catch(() => {})
      await restartWithServedRace().catch(() => {})
      await page.getByTestId('offline-banner').waitFor({ state: 'detached', timeout: 10_000 }).catch(() => {})
      await text(goalLine).waitFor({ timeout: 10_000 }).catch(() => {})
    }
  })

  await check('race goal: a planned time typed on the settings goes out to the second, shows on the Today card, then goes back to automatic', async () => {
    if (!goalDay) throw new Error('the fixture carries no suggestion day to set a race from')
    const card = page.locator('#race')
    const field = card.locator('#training-status-race-target')
    const planned = 'Chrono prévu : 1:24:30'
    const openRace = async () => {
      await page.goto(`${BASE}/index.html#/training-status/settings#race`)
      await card.getByRole('button', { name: 'Modifier' }).click({ timeout: 10_000 })
      await field.waitFor({ timeout: 8000 })
    }
    // sends the form and checks the one PUT that went out carries this planned time
    const send = async (seconds) => {
      const started = Date.now()
      const answered = page.waitForResponse(
        (r) => r.request().method() === 'PUT' && r.url().endsWith('/training_status/goal'),
        { timeout: 8000 },
      )
      await card.locator('button[type=submit]').click()
      const response = await answered
      await sleep(300)
      const writes = await goalWrites(started)
      const sent = JSON.parse(writes[0]?.body || '{}')
      if (writes.length !== 1 || response.status() !== 200 || sent.kind !== 'half' || sent.target_seconds !== seconds) {
        const seen = writes.map((e) => `${e.body} -> ${e.status}`)
        throw new Error(`expected one PUT of the half with target_seconds ${seconds} answered 200, saw ${seen.join('; ') || 'none'}`)
      }
    }
    const todayLine = async () => {
      await page.goto(`${BASE}/index.html#/training-status/overview`)
      const line = page.getByRole('link', { name: goalLine })
      await line.waitFor({ timeout: 10_000 }).catch(() => {
        throw new Error(`the Today card does not show a line like ${goalLine}`)
      })
      return line
    }

    await openRace()
    const grey = await field.getAttribute('placeholder')
    if (!/^\d+:\d{2}:00$/.test(grey ?? '')) {
      throw new Error(`the empty field of a half greys in "${grey}", not today's prediction to the minute`)
    }
    await field.fill('1:24:30')
    await send(5070)
    await card.getByText(planned, { exact: true }).waitFor({ timeout: 8000 }).catch(async () => {
      throw new Error(`the race card does not sum up "${planned}": "${(await card.innerText()).replace(/\s+/g, ' ')}"`)
    })
    await shot('05i2-settings-goal-target')
    const line = await todayLine()
    if (!(await line.getByText(planned, { exact: true }).count())) {
      throw new Error(`the Today card does not show "${planned}": "${(await line.innerText()).replace(/\s+/g, ' ')}"`)
    }
    await noSideScroll('today with a planned time')
    await shot('05k2-today-goal-target')

    await openRace()
    await card.getByRole('button', { name: 'Automatique', exact: true }).click({ timeout: 8000 })
    if ((await field.inputValue()) !== '') throw new Error(`"Automatique" left "${await field.inputValue()}" in the field`)
    await send(null)
    const back = await todayLine()
    await back.getByText(/Chrono prédit le jour J : .+ \(entre .+ et .+\)/).waitFor({ timeout: 8000 }).catch(async () => {
      throw new Error(`back to automatic, the Today card shows "${(await back.innerText()).replace(/\s+/g, ' ')}"`)
    })
  })

  await check('week page: two strength rows, and a strength session moved shows "Déplacé"', async () => {
    await page.goto(`${BASE}/index.html#/training-status/week`)
    await twoStrengthRows('week')
    await noSideScroll('week with strength')
    await strengthRow('b').scrollIntoViewIfNeeded()
    await shot('05j-week-strength')
    const started = Date.now()
    await page.getByRole('button', { name: /Déplacer Renfo B/ }).click()
    await page.getByRole('menuitem').last().click()
    let post
    for (;;) {
      post = (await mockLog()).find((e) => e.method === 'POST' && e.path === '/training_status/moves' && e.at >= started)
      if (post) break
      if (Date.now() - started > 8000) throw new Error('no POST /training_status/moves for Renfo B')
      await sleep(300)
    }
    if (JSON.parse(post.body).role !== 'strength_b' || post.status !== 201) {
      throw new Error(`unexpected move ${post.body} -> ${post.status}`)
    }
    try {
      await strengthRow('b').getByText('Déplacé', { exact: true }).waitFor({ timeout: 8000 })
    } catch {
      throw new Error(`no "Déplacé" on Renfo B after its move (row: "${(await strengthRow('b').innerText()).replace(/\s+/g, ' ')}")`)
    }
    await strengthRow('b').scrollIntoViewIfNeeded()
    await shot('05j2-week-strength-moved')
  })

  // ---- a session dragged to another day -------------------------------------------------
  // Touches go through the browser's own input pipeline, so scrolling, long press and pointercancel behave
  // as on a phone; `page.touchscreen` can only tap.
  const cdp = await context.newCDPSession(page)
  const finger = (type, point) =>
    cdp.send('Input.dispatchTouchEvent', { type, touchPoints: point ? [{ x: point.x, y: point.y }] : [] })
  async function slide(from, to, steps = 15) {
    for (let i = 1; i <= steps; i++) {
      await finger('touchMove', { x: from.x + ((to.x - from.x) * i) / steps, y: from.y + ((to.y - from.y) * i) / steps })
      await sleep(20)
    }
  }
  // held still past the long press (or not at all), slid to `to`, then lifted or cancelled
  async function drag(from, to, { hold = 650, end = 'touchEnd', whileHeld } = {}) {
    await finger('touchStart', from)
    await sleep(hold)
    await slide(from, to)
    const seen = whileHeld ? await whileHeld() : undefined
    await finger(end)
    return seen
  }
  async function centre(locator, label, share = 0.5) {
    const box = await locator.boundingBox()
    if (!box) throw new Error(`${label} is not on the page`)
    return { x: box.x + box.width * share, y: box.y + box.height / 2 }
  }
  // the days of the list in the fixture's order: the days run, then the days planned
  const weekOrder = (() => {
    const file = process.env.TRAINING_STATUS_FIXTURE ?? ''
    const s = existsSync(file) ? JSON.parse(readFileSync(file, 'utf8')).suggestion : null
    return s ? [...s.week.done_days, ...s.days].map((d) => d.day) : []
  })()
  const doneCount = (() => {
    const file = process.env.TRAINING_STATUS_FIXTURE ?? ''
    return existsSync(file) ? JSON.parse(readFileSync(file, 'utf8')).suggestion.week.done_days.length : 0
  })()
  const fixtureToday = (() => {
    const file = process.env.TRAINING_STATUS_FIXTURE ?? ''
    return existsSync(file) ? JSON.parse(readFileSync(file, 'utf8')).suggestion.day : null
  })()
  const dayItems = () => page.locator('main section ol:not([inert] *) > li')
  const liftedRows = () => page.locator('[data-lifted]').count()
  const movesSince = async (since) =>
    (await mockLog()).filter((e) => e.method === 'POST' && e.path === '/training_status/moves' && e.at >= since)
  const refreshesSince = async (since) =>
    (await mockLog()).filter((e) => e.method === 'POST' && e.path === '/activities/refresh' && e.at >= since)

  // The week at the top of a screen tall enough to show the whole list at once. Its scrolling bands are still
  // 15 % of that height, so a drag stays clear of them only if it starts and ends in the middle of the screen.
  // Returns the run that has a move menu: its day row, where a finger goes, and its place in the list.
  async function weekWithRun(height = 3000, width = 390) {
    await page.setViewportSize({ width, height })
    await page.goto(`${BASE}/index.html#/training-status/week`)
    await page.locator('button[aria-label^="Déplacer à"]').first().waitFor({ timeout: 10_000 })
    await page.evaluate(() => window.scrollTo(0, 0))
    const count = await dayItems().count()
    if (count !== weekOrder.length) throw new Error(`${count} days in the list, the fixture has ${weekOrder.length}`)
    const index = await dayItems().evaluateAll((items) =>
      items.findIndex((li) => li.querySelector(':scope > div button[aria-label^="Déplacer à"]')),
    )
    if (index < 1) throw new Error(`no run with a move menu below another day (index ${index})`)
    const row = dayItems().nth(index).locator(':scope > div').first()
    return { index, from: await centre(row, 'the run with a move menu', 0.35) }
  }
  const tallScreenDone = () => page.setViewportSize({ width: 390, height: 844 })
  // The run with a move menu is the last day of the fixture's week, and that list ends the page: a check that
  // scrolls it up the screen gets a screen of page below it, inside `main` so that both bars still stick.
  // Returns what takes it off.
  async function roomBelowWeek() {
    const rule = await page.addStyleTag({ content: 'main { padding-bottom: 100vh !important; }' })
    return () => rule.evaluate((el) => el.remove())
  }

  await check('week page: a session held then dragged to another day is moved there', async () => {
    try {
      const { index, from } = await weekWithRun()
      const day = weekOrder[index - 1]
      const started = Date.now()
      await drag(from, await centre(dayItems().nth(index - 1), `the day before the run (${day})`))
      let post
      for (;;) {
        post = (await movesSince(started))[0]
        if (post) break
        if (Date.now() - started > 8000) throw new Error('no POST /training_status/moves')
        await sleep(300)
      }
      const sent = JSON.parse(post.body)
      if (sent.role !== 'long' || sent.day !== day) throw new Error(`unexpected move ${post.body}, wanted long on ${day}`)
    } finally {
      await tallScreenDone()
    }
  })

  await check('week page: a session dropped in the gap between two days goes to the nearer one', async () => {
    let down = false
    try {
      const { index, from } = await weekWithRun()
      if (index - 2 < doneCount) throw new Error(`the two days above the run (index ${index}) are not both ahead of the days run`)
      const day = weekOrder[index - 2]
      const started = Date.now()
      await finger('touchStart', from)
      down = true
      await sleep(650)
      const at = await page.evaluate(
        ({ i, x }) => {
          const list = document.querySelector('main section ol:not([inert] *)')
          const items = list.querySelectorAll(':scope > li')
          const above = items[i - 2].getBoundingClientRect()
          const below = items[i - 1].getBoundingClientRect()
          const point = { x, y: above.bottom + 2 }
          const hit = document.elementFromPoint(point.x, point.y)
          return {
            point,
            gap: below.top - above.bottom,
            lifted: items[i].querySelector(':scope > div').hasAttribute('data-lifted'),
            targets: [items[i - 2], items[i - 1]].every((li) => !li.classList.contains('opacity-50')),
            onList: hit !== null && list.contains(hit),
            band:
              document.scrollingElement.scrollHeight > innerHeight &&
              (point.y < innerHeight * 0.15 || point.y > innerHeight * 0.85),
          }
        },
        { i: index, x: from.x },
      )
      if (!at.lifted) throw new Error('the run did not lift')
      if (!at.targets) throw new Error('the two days above the run do not both take it')
      if (at.gap < 6) throw new Error(`only ${at.gap} px between the two days above the run`)
      if (!at.onList) throw new Error('the gap between two days is not on the list')
      if (at.band) throw new Error(`the gap at ${at.point.y} px is in a scrolling band`)
      await slide(from, at.point)
      await finger('touchEnd')
      down = false
      let post
      for (;;) {
        post = (await movesSince(started))[0]
        if (post) break
        if (Date.now() - started > 8000) throw new Error(`no POST /training_status/moves for a drop in the gap below ${day}`)
        await sleep(300)
      }
      const sent = JSON.parse(post.body)
      if (sent.role !== 'long' || sent.day !== day) throw new Error(`unexpected move ${post.body}, wanted long on ${day}`)
    } finally {
      if (down) await finger('touchEnd')
      await tallScreenDone()
    }
  })

  // The run held just below the top scrolling band, then released on the top bar over the day before it.
  // The bar is inside that band, so the finger goes there in one move and lifts at once: the page scrolls
  // a frame or two at most, and the point stays over that same day.
  await check('week page: a session dropped on the top bar is not moved to the day under it', async () => {
    let down = false
    let room
    try {
      const { index } = await weekWithRun(600)
      room = await roomBelowWeek()
      const at = await page.evaluate((i) => {
        const items = document.querySelectorAll('main section ol:not([inert] *) > li')
        const row = items[i].querySelector(':scope > div')
        const band = innerHeight * 0.15
        const box = row.getBoundingClientRect()
        const wanted = scrollY + box.top + box.height / 2 - (band + 15)
        scrollTo(0, wanted)
        const r = row.getBoundingClientRect()
        const day = items[i - 1].getBoundingClientRect()
        const bar = document.querySelector('header').getBoundingClientRect()
        return {
          scrolls: document.scrollingElement.scrollHeight > innerHeight,
          landed: Math.abs(scrollY - wanted) <= 1,
          from: { x: r.left + r.width * 0.35, y: r.top + r.height / 2 },
          to: { x: r.left + r.width * 0.35, y: Math.min(bar.bottom, day.bottom) - 2 },
          dayTop: day.top,
          barTop: bar.top,
        }
      }, index)
      if (!at.scrolls) throw new Error('the week page does not scroll at 390x600')
      if (!at.landed) throw new Error('the run cannot be scrolled to just below the top band')
      if (at.to.y - at.dayTop < 30 || at.to.y <= at.barTop) {
        throw new Error(`the day before the run reaches only ${Math.round(at.to.y - at.dayTop)} px under the top bar`)
      }
      // where the finger lifts: over the bar, not on the list, and inside the box of the day before the run
      const spot = (point, i) =>
        page.evaluate(
          ({ point, i }) => {
            const list = document.querySelector('main section ol:not([inert] *)')
            const hit = document.elementFromPoint(point.x, point.y)
            const day = list.querySelectorAll(':scope > li')[i].getBoundingClientRect()
            return {
              onList: hit !== null && list.contains(hit),
              inDay: point.x >= day.left && point.x <= day.right && point.y >= day.top && point.y <= day.bottom,
            }
          },
          { point, i },
        )
      const before = await spot(at.to, index - 1)
      if (before.onList || !before.inDay) throw new Error(`the point is not over the bar and the day: ${JSON.stringify(before)}`)
      const started = Date.now()
      await finger('touchStart', at.from)
      down = true
      await sleep(650)
      const held = await page.evaluate(
        (i) => {
          const items = document.querySelectorAll('main section ol:not([inert] *) > li')
          return {
            lifted: items[i].querySelector(':scope > div').hasAttribute('data-lifted'),
            target: !items[i - 1].classList.contains('opacity-50'),
          }
        },
        index,
      )
      if (!held.lifted) throw new Error('the run did not lift')
      if (!held.target) throw new Error('the day before the run is not a target of the lifted run')
      await finger('touchMove', at.to)
      await finger('touchEnd')
      down = false
      const after = await spot(at.to, index - 1)
      let posts = []
      while (Date.now() - started < 3000 && !posts.length) {
        await sleep(300)
        posts = await movesSince(started)
      }
      if (posts.length) throw new Error(`a POST was sent for a drop on the top bar: ${posts.map((e) => e.body).join('; ')}`)
      if (after.onList || !after.inDay) throw new Error(`the page scrolled the day away from the bar before the drop: ${JSON.stringify(after)}`)
    } finally {
      if (down) await finger('touchEnd')
      await room?.()
      await tallScreenDone()
    }
  })

  await check('week page: a session held still in the bottom band does not scroll the page', async () => {
    let down = false
    let room
    try {
      const { index } = await weekWithRun(844)
      room = await roomBelowWeek()
      const at = await page.evaluate((i) => {
        const row = document.querySelectorAll('main section ol:not([inert] *) > li')[i].querySelector(':scope > div')
        const band = innerHeight * 0.85
        // the page has its own labelled nav above the list; the bar is the sticky one
        const nav = [...document.querySelectorAll('nav[aria-label]')].find((n) => getComputedStyle(n).position === 'sticky')
        const bar = nav.getBoundingClientRect().top
        const y = (band + bar) / 2
        const box = row.getBoundingClientRect()
        const wanted = scrollY + box.top + box.height / 2 - y
        scrollTo(0, wanted)
        const r = row.getBoundingClientRect()
        const max = document.scrollingElement.scrollHeight - innerHeight
        return {
          room: bar - band,
          landed: Math.abs(scrollY - wanted) <= 1,
          belowMax: scrollY < max - 50,
          from: { x: r.left + r.width * 0.35, y },
          onRow: y > r.top + 5 && y < r.bottom - 5,
        }
      }, index)
      if (at.room < 20) throw new Error(`only ${Math.round(at.room)} px between the bottom band and the bottom bar`)
      if (!at.landed || !at.belowMax || !at.onRow) throw new Error(`the run cannot be held in the bottom band: ${JSON.stringify(at)}`)
      const row = dayItems().nth(index).locator(':scope > div').first()
      const lifted = () => row.evaluate((el) => el.hasAttribute('data-lifted'))
      const before = await page.evaluate(() => window.scrollY)
      const started = Date.now()
      await finger('touchStart', at.from)
      down = true
      await sleep(650)
      if (!(await lifted())) throw new Error('the run did not lift')
      // a finger held still still trembles, within SLOP_PX
      await finger('touchMove', { x: at.from.x, y: at.from.y + 3 })
      await sleep(1500)
      const stillLifted = await lifted()
      const after = await page.evaluate(() => window.scrollY)
      await finger('touchEnd')
      down = false
      if (after !== before) throw new Error(`page scrolled by ${after - before} px while the lifted row was held still`)
      if (!stillLifted) throw new Error('the run did not stay lifted while held still')
      await sleep(1500)
      const posts = await movesSince(started)
      if (posts.length) throw new Error(`a POST was sent by a row held still: ${posts.map((e) => e.body).join('; ')}`)
    } finally {
      if (down) await finger('touchEnd')
      await room?.()
      await tallScreenDone()
    }
  })

  await check('week page: a session dropped on its own day or on a day already run is not moved', async () => {
    try {
      const { from } = await weekWithRun()
      const started = Date.now()
      const own = await drag(from, { x: from.x, y: from.y + 20 }, { whileHeld: liftedRows })
      if (own !== 1) throw new Error(`${own} row(s) lifted while held over its own day, not 1`)
      const ran = await drag(from, await centre(dayItems().nth(doneCount - 1), 'the last day run'), { whileHeld: liftedRows })
      if (ran !== 1) throw new Error(`${ran} row(s) lifted while held over a day run, not 1`)
      await sleep(1200)
      const posts = await movesSince(started)
      if (posts.length) throw new Error(`moved anyway: ${posts.map((e) => e.body).join('; ')}`)
    } finally {
      await tallScreenDone()
    }
  })

  // right after a drop, without reading the page again: the click a drag swallows is only the one it causes
  await check('week page: a short tap on the day of the session opens it', async () => {
    const menu = page.locator('button[aria-label^="Déplacer à"]').first()
    const link = dayItems().filter({ has: menu }).locator(':scope > div > a[href*="#/training-status/session"]')
    if ((await link.count()) !== 1) throw new Error(`the run with a move menu has ${await link.count()} link(s) to its session, not 1`)
    const href = await link.getAttribute('href')
    const wanted = href.slice(href.indexOf('#'))
    await link.scrollIntoViewIfNeeded()
    const at = await centre(link, 'the day of the session', 0.35)
    await page.touchscreen.tap(at.x, at.y)
    try {
      await page.waitForURL((url) => url.hash === wanted, { timeout: 8000 })
    } catch {
      throw new Error(`the tap stayed on ${page.url()}, not ${wanted}`)
    }
  })

  // A run planned after today: a row that is both a link and held by a long press.
  await check('week page: a session ahead lifts on a long press, and a tap opens its own page, which sends it to the watch', async () => {
    try {
      await weekWithRun()
      const index = await dayItems().evaluateAll(
        (items, today) => items.findIndex((li) => li.dataset.day > today && li.querySelector(':scope > div[data-move-role]')),
        fixtureToday,
      )
      if (index < 0) throw new Error(`no run with a move menu after ${fixtureToday}`)
      const day = weekOrder[index]
      const row = dayItems().nth(index).locator(':scope > div').first()
      const link = row.locator(':scope > a')
      if ((await link.count()) !== 1) throw new Error(`the run of ${day} is not a link`)
      const href = await link.getAttribute('href')
      if (!href.endsWith(`#/training-status/session?day=${day}`)) throw new Error(`the run of ${day} links to ${href}`)
      const title = spaced(await link.locator('.text-item-title').innerText())
      const from = await centre(row, `the run of ${day}`, 0.35)
      const started = Date.now()
      const held = await drag(from, { x: from.x, y: from.y + 20 }, { whileHeld: liftedRows })
      if (held !== 1) throw new Error(`${held} row(s) lifted by a long press on the run of ${day}, not 1`)
      await sleep(1200)
      if (!page.url().endsWith('#/training-status/week')) throw new Error(`putting the run down opened ${page.url()}`)
      const posts = await movesSince(started)
      if (posts.length) throw new Error(`moved by a drop on its own day: ${posts.map((e) => e.body).join('; ')}`)
      const at = await centre(link, `the run of ${day}`, 0.35)
      await page.touchscreen.tap(at.x, at.y)
      try {
        await page.waitForURL((url) => url.hash === `#/training-status/session?day=${day}`, { timeout: 8000 })
      } catch {
        throw new Error(`the tap stayed on ${page.url()}`)
      }
      await headingIs(page.locator('main h3.text-card-heading'), title, 'the session page title')
      await pageRendered(`session page of ${day}`)
      const caption = spaced(await page.locator('main header .text-caption').first().innerText())
      if (caption.includes("Aujourd'hui")) throw new Error(`the page of ${day} is dated "${caption}"`)
      await page.getByRole('button', { name: 'Envoyer sur ma montre' }).waitFor({ timeout: 5000 }).catch(() => {
        throw new Error(`the page of ${day}, still to come this week, offers no sending to the watch`)
      })
      await shot('05j3-session-ahead')
    } finally {
      await tallScreenDone()
    }
  })

  await check('week page: a finger that moves at once scrolls the page and moves nothing', async () => {
    await page.goto(`${BASE}/index.html#/training-status/week`)
    const menu = page.locator('button[aria-label^="Déplacer à"]').first()
    await menu.waitFor({ timeout: 10_000 })
    const room = await roomBelowWeek()
    try {
      const row = dayItems().filter({ has: menu }).locator(':scope > div').first()
      await row.evaluate((el) => el.scrollIntoView({ block: 'center' }))
      await sleep(300)
      const from = await centre(row, 'the run with a move menu', 0.35)
      const before = await page.evaluate(() => window.scrollY)
      const started = Date.now()
      const lifted = await drag(from, { x: from.x, y: from.y - 90 }, { hold: 0, whileHeld: liftedRows })
      await sleep(1200)
      const after = await page.evaluate(() => window.scrollY)
      const posts = await movesSince(started)
      if (lifted !== 0) throw new Error(`${lifted} row(s) lifted by a finger that did not hold`)
      if (posts.length) throw new Error(`moved by a scroll: ${posts.map((e) => e.body).join('; ')}`)
      if (after <= before) throw new Error(`the page did not scroll (scrollY ${before} -> ${after})`)
    } finally {
      await room()
    }
  })

  await check('week page: a session dragged down from the top of the page does not pull to refresh', async () => {
    try {
      const { from } = await weekWithRun()
      if ((await page.evaluate(() => window.scrollY)) !== 0) throw new Error('the week is not at the top of the page')
      const started = Date.now()
      const pulled = await drag(from, { x: from.x, y: from.y + 200 }, {
        whileHeld: async () =>
          (await page.getByText('Tirer pour actualiser').count()) + (await page.getByText('Relâcher pour actualiser').count()),
      })
      await sleep(1500)
      const refreshes = await refreshesSince(started)
      if (pulled) throw new Error('the pull to refresh showed while a session was dragged')
      if (refreshes.length) throw new Error(`${refreshes.length} refresh(es) sent by the drag`)
    } finally {
      await tallScreenDone()
    }
  })

  await check('week page: a drag the system cancels moves nothing', async () => {
    try {
      const { index, from } = await weekWithRun()
      const started = Date.now()
      const lifted = await drag(from, await centre(dayItems().nth(index - 1), 'the day before the run'), {
        end: 'touchCancel',
        whileHeld: liftedRows,
      })
      if (lifted !== 1) throw new Error(`${lifted} row(s) lifted while held, not 1`)
      await sleep(1200)
      const posts = await movesSince(started)
      if (posts.length) throw new Error(`moved by a cancelled drag: ${posts.map((e) => e.body).join('; ')}`)
      if (await liftedRows()) throw new Error('the row stays lifted after the cancel')
    } finally {
      await tallScreenDone()
    }
  })

  // Renfo B is put back where it was found: the strength page's check reads its day.
  const asChecks = { Authorization: 'Bearer at-checks', 'Content-Type': 'application/json' }
  const strengthBMove = async () => {
    const res = await fetch(`${BASE}/api/v1/training_status`, { headers: asChecks })
    return (await res.json()).suggestion.moves.find((m) => m.role === 'strength_b') ?? null
  }
  async function putBackStrengthB(found) {
    if (found) {
      const body = JSON.stringify({ role: found.role, day: found.day })
      await fetch(`${BASE}/api/v1/training_status/moves`, { method: 'POST', headers: asChecks, body })
      return
    }
    const made = await strengthBMove()
    if (made) await fetch(`${BASE}/api/v1/training_status/moves/${made.id}/cancel`, { method: 'POST', headers: asChecks })
  }

  await check('week page: a strength session dragged alone onto a day run is moved there', async () => {
    const found = await strengthBMove()
    try {
      await weekWithRun()
      const today = await dayItems().evaluateAll((items, day) => items.findIndex((li) => li.dataset.day === day), fixtureToday)
      if (today < 0) throw new Error(`no day row for ${fixtureToday}`)
      const from = await centre(strengthRow('b'), 'Renfo B', 0.35)
      const started = Date.now()
      const alone = await drag(from, await centre(dayItems().nth(today), 'the day of the session'), {
        whileHeld: async () => [await liftedRows(), await page.locator('[data-lifted] a[href$="/strength/b"]').count()],
      })
      if (alone[0] !== 1 || alone[1] !== 1) throw new Error(`lifted ${alone[0]} row(s), ${alone[1]} of them Renfo B`)
      let post
      for (;;) {
        post = (await movesSince(started))[0]
        if (post) break
        if (Date.now() - started > 8000) throw new Error('no POST /training_status/moves for Renfo B')
        await sleep(300)
      }
      const sent = JSON.parse(post.body)
      if (sent.role !== 'strength_b' || sent.day !== weekOrder[today]) {
        throw new Error(`unexpected move ${post.body}, wanted strength_b on ${weekOrder[today]}`)
      }
    } finally {
      await putBackStrengthB(found)
      await tallScreenDone()
    }
  })

  // A finger dragging down ends at the very bottom of the screen, over the bottom bar. The page scrolls to the
  // end it had before the lift and no further, both bars and the lifted row stay on screen, the row stays where
  // the finger holds it, and the last day the run can take, brought back by the top band, takes it.
  await check('week page: a session held at the bottom of a 360 dp screen scrolls the page to its end and no further', async () => {
    let down = false
    let room
    try {
      const { index } = await weekWithRun(640, 360)
      room = await roomBelowWeek()
      const start = await page.evaluate((i) => {
        const row = document.querySelectorAll('main section ol:not([inert] *) > li')[i].querySelector(':scope > div')
        const box = row.getBoundingClientRect()
        scrollTo(0, scrollY + box.top + box.height / 2 - innerHeight / 2)
        const r = row.getBoundingClientRect()
        const se = document.scrollingElement
        return { from: { x: r.left + r.width * 0.35, y: r.top + r.height / 2 }, y: scrollY, height: se.scrollHeight, end: se.scrollHeight - innerHeight }
      }, index)
      if (start.end - start.y < 100) throw new Error(`only ${start.end - start.y} px to scroll below the run at 360x640`)
      const liftedTop = () => page.evaluate(() => document.querySelector('[data-lifted]')?.getBoundingClientRect().top ?? null)
      await finger('touchStart', start.from)
      down = true
      await sleep(650)
      const topAtLift = await liftedTop()
      if (topAtLift === null) throw new Error('the run did not lift')
      // every frame of the hold, in the page: how far it scrolled and grew, and where the bars and the lifted row are
      await page.evaluate(() => {
        const seen = { maxY: scrollY, maxHeight: document.scrollingElement.scrollHeight, last: null, run: true }
        window.__edgeSeen = seen
        const frame = () => {
          if (!seen.run) return
          const r = document.querySelector('[data-lifted]')?.getBoundingClientRect()
          const bar = [...document.querySelectorAll('nav')].find((n) => getComputedStyle(n).position === 'sticky')
          seen.maxY = Math.max(seen.maxY, scrollY)
          seen.maxHeight = Math.max(seen.maxHeight, document.scrollingElement.scrollHeight)
          seen.last = {
            y: Math.round(scrollY),
            top: r ? Math.round(r.top) : null,
            bottom: r ? Math.round(r.bottom) : null,
            header: Math.round(document.querySelector('header').getBoundingClientRect().bottom),
            bar: Math.round(bar.getBoundingClientRect().top),
          }
          requestAnimationFrame(frame)
        }
        requestAnimationFrame(frame)
      })
      const bottom = { x: start.from.x, y: 640 - 6 }
      await slide(start.from, bottom)
      // 12 px a frame: three times what the way down takes
      await sleep(Math.ceil((start.end - start.y) / 12) * 17 * 3 + 500)
      const seen = await page.evaluate(() => {
        window.__edgeSeen.run = false
        return window.__edgeSeen
      })
      const last = seen.last ?? {}
      const gapAtLift = Math.round(start.from.y - topAtLift)
      const gapHeld = last.top === null ? null : bottom.y - last.top
      const figures =
        `scrollHeight ${start.height} before the lift, up to ${seen.maxHeight} while held; ` +
        `scrollY up to ${Math.round(seen.maxY)} (end of the page ${start.end}), ${last.y} at the end of the hold; ` +
        `lifted row at ${last.top}..${last.bottom} on a 640 px screen; finger to row top ${gapAtLift} px at the lift, ${gapHeld} px held; ` +
        `header bottom ${last.header}, bottom bar top ${last.bar}`
      if (seen.maxY > start.end + 1) throw new Error(`the page scrolled past its end: ${figures}`)
      if ((last.y ?? 0) < start.end - 1) throw new Error(`the page did not scroll to its end: ${figures}`)
      if (!(last.header > 0) || !(last.bar < 640) || !(last.top < 640)) throw new Error(`a bar or the lifted row left the screen: ${figures}`)
      if (gapHeld === null || Math.abs(gapHeld - gapAtLift) > 2) throw new Error(`the lifted row drifted from the finger: ${figures}`)

      // the last day the lifted run can take, as the page marks it, and where it is now
      const band = 640 * 0.15
      const targetBox = () =>
        page.evaluate((i) => {
          const items = [...document.querySelectorAll('main section ol:not([inert] *) > li')]
          const k = items.findLastIndex((li, n) => n !== i && !li.classList.contains('opacity-50'))
          if (k < 0) return null
          const r = items[k].getBoundingClientRect()
          return { day: items[k].dataset.day, top: r.top, bottom: r.bottom, x: r.left + r.width * 0.35 }
        }, index)
      let target = await targetBox()
      if (!target) throw new Error('no day takes the lifted run')
      if (target.top < band + 10) {
        // the finger up in the top band, below the header, until the day comes down past that band
        const up = { x: bottom.x, y: (last.header + band) / 2 }
        await slide(bottom, up, 5)
        const since = Date.now()
        while ((target = await targetBox()).top < band + 10) {
          if (Date.now() - since > 15_000) throw new Error(`the top band never brought back ${target.day} (top ${Math.round(target.top)})`)
          await sleep(30)
        }
        // off the list, beside it: the place of a day aimed at pushes the days below it down, and the day is
        // aimed at where it was when the run lifted, so it is measured with no place open
        await finger('touchMove', { x: 4, y: 320 })
        await sleep(400)
        target = await targetBox()
      }
      const at = { x: target.x, y: (target.top + target.bottom) / 2 }
      if (at.y < band || at.y > 640 - band) throw new Error(`${target.day} cannot be held out of both bands: ${JSON.stringify(target)}`)
      await finger('touchMove', at)
      await sleep(200)
      const under = await page.evaluate((pt) => {
        const hit = document.elementFromPoint(pt.x, pt.y)
        return !!hit?.closest('[data-lifted]')
      }, at)
      if (!under) throw new Error(`the lifted row is not drawn under the finger over ${target.day}`)
      const started = Date.now()
      await finger('touchEnd')
      down = false
      let post
      for (;;) {
        post = (await movesSince(started))[0]
        if (post) break
        if (Date.now() - started > 8000) throw new Error(`no POST /training_status/moves for a drop on ${target.day}`)
        await sleep(300)
      }
      const sent = JSON.parse(post.body)
      if (sent.role !== 'long' || sent.day !== target.day) throw new Error(`unexpected move ${post.body}, wanted long on ${target.day}`)
    } finally {
      if (down) await finger('touchCancel')
      await room?.()
      await tallScreenDone()
    }
  })

  const heldState = () =>
    page.evaluate(() => {
      const items = [...document.querySelectorAll('main section ol:not([inert] *) > li')]
      const placeOf = (li) => li.querySelector(':scope > [data-test="place"]')
      return {
        days: items.length,
        place: items.filter((li) => li.hasAttribute('data-place')).map((li) => li.dataset.day),
        open: items.filter((li) => (placeOf(li)?.getBoundingClientRect().height ?? 0) > 0.5).map((li) => li.dataset.day),
        heads: items.filter((li) => li.hasAttribute('data-place')).map((li) => li.firstElementChild?.dataset.test ?? null),
        hole: items.filter((li) => li.hasAttribute('data-hole')).map((li) => li.dataset.day),
        holeTexts: [...document.querySelectorAll('main [data-test="hole"]')].map((el) => el.textContent.replace(/\s+/g, ' ').trim()),
        places: document.querySelectorAll('main [data-test="place"]').length,
      }
    })
  async function watchFrames() {
    await page.evaluate(() => {
      const seen = { frames: [], y: null, run: true }
      window.__heldFrames = seen
      addEventListener('pointermove', (event) => (seen.y = event.clientY), { capture: true })
      const frame = () => {
        if (!seen.run) return
        const items = [...document.querySelectorAll('main section ol:not([inert] *) > li')]
        seen.frames.push({
          y: seen.y,
          top: document.querySelector('[data-lifted]')?.getBoundingClientRect().top ?? null,
          place: items.filter((li) => li.hasAttribute('data-place')).map((li) => li.dataset.day),
          heights: Object.fromEntries(
            items.map((li) => [li.dataset.day, li.querySelector(':scope > [data-test="place"]')?.getBoundingClientRect().height ?? 0]),
          ),
        })
        requestAnimationFrame(frame)
      }
      requestAnimationFrame(frame)
    })
    return () =>
      page.evaluate(() => {
        window.__heldFrames.run = false
        return window.__heldFrames.frames
      })
  }
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b)

  await check('week page: a held session opens a place in the day it aims at, one day at a time, none on a day run', async () => {
    let down = false
    try {
      const { index, from } = await weekWithRun()
      if (index - 2 < doneCount) throw new Error(`the two days above the run (index ${index}) are not both ahead of the days run`)
      const stops = [
        { day: weekOrder[index - 1], at: await centre(dayItems().nth(index - 1), 'the day before the run') },
        { day: weekOrder[index - 2], at: await centre(dayItems().nth(index - 2), 'two days before the run') },
        { day: null, at: await centre(dayItems().nth(doneCount - 1), 'the last day run') },
      ]
      await finger('touchStart', from)
      down = true
      await sleep(650)
      const seen = []
      let was = from
      for (const stop of stops) {
        await slide(was, stop.at)
        was = stop.at
        await sleep(400)
        seen.push({ over: stop.day, ...(await heldState()) })
      }
      await finger('touchCancel')
      down = false
      const own = weekOrder[index]
      const date = new RegExp(`\\b${Number(own.slice(8))}$`)
      for (const s of seen) {
        const where = `over ${s.over ?? 'the last day run'}: ${JSON.stringify(s)}`
        const wanted = s.over ? [s.over] : []
        if (s.days !== weekOrder.length) throw new Error(`${s.days} days in the list ${where}`)
        if (!same(s.place, wanted)) throw new Error(`the place is not on the day aimed at alone, ${where}`)
        if (!same(s.open, wanted)) throw new Error(`the places drawn open are not the day aimed at alone, ${where}`)
        if (s.heads.some((head) => head !== 'place')) throw new Error(`the place does not head its day, ${where}`)
        if (!same(s.hole, [own])) throw new Error(`the hole is not on the day of the run, ${where}`)
        if (s.holeTexts.length !== 1 || !date.test(s.holeTexts[0])) throw new Error(`the hole does not show the date of the run, ${where}`)
      }
    } finally {
      if (down) await finger('touchCancel')
      await tallScreenDone()
    }
  })

  await check('week page: a held session let go off the list leaves no place and no hole', async () => {
    let down = false
    try {
      const { index, from } = await weekWithRun()
      const day = weekOrder[index - 1]
      const over = await centre(dayItems().nth(index - 1), 'the day before the run')
      const left = await dayItems().first().evaluate((li) => li.parentElement.getBoundingClientRect().left)
      const off = { x: 4, y: over.y }
      if (!(off.x < left)) throw new Error(`the list starts at ${left} px: no room beside it`)
      const started = Date.now()
      await finger('touchStart', from)
      down = true
      await sleep(650)
      await slide(from, over)
      await sleep(400)
      const opened = await heldState()
      if (!same(opened.place, [day]) || !same(opened.hole, [weekOrder[index]])) {
        throw new Error(`over ${day} before the drop: ${JSON.stringify(opened)}`)
      }
      await slide(over, off, 5)
      await finger('touchEnd')
      down = false
      await sleep(600)
      const after = await heldState()
      if (after.places || after.holeTexts.length || after.place.length || after.hole.length) {
        throw new Error(`a place or a hole stays after a drop off the list: ${JSON.stringify(after)}`)
      }
      if (await liftedRows()) throw new Error('the row stays lifted after a drop off the list')
      const posts = await movesSince(started)
      if (posts.length) throw new Error(`moved by a drop off the list: ${posts.map((e) => e.body).join('; ')}`)
    } finally {
      if (down) await finger('touchEnd')
      await tallScreenDone()
    }
  })

  // The place opens in the day above the run, at its head: the run's own day goes down with it, and the row
  // held must not, frame after frame while the place grows.
  await check('week page: a place opened above the held session keeps the point held under the finger', async () => {
    let down = false
    try {
      const { index, from } = await weekWithRun()
      const over = await centre(dayItems().nth(index - 1), 'the day before the run')
      await finger('touchStart', from)
      down = true
      await sleep(650)
      const topAtLift = await page.evaluate(() => document.querySelector('[data-lifted]')?.getBoundingClientRect().top ?? null)
      if (topAtLift === null) throw new Error('the run did not lift')
      const stop = await watchFrames()
      await slide(from, over)
      await sleep(500)
      const frames = await stop()
      await finger('touchCancel')
      down = false
      const gapAtLift = Math.round(from.y - topAtLift)
      if (!frames.some((f) => same(f.place, [weekOrder[index - 1]]))) {
        throw new Error(`no place opened over ${weekOrder[index - 1]}: ${JSON.stringify(frames.at(-1))}`)
      }
      const gaps = frames.map((f) => (f.top === null ? null : Math.round((f.y ?? from.y) - f.top)))
      if (!gaps.length || gaps.some((gap) => gap === null || Math.abs(gap - gapAtLift) > 2)) {
        throw new Error(`the held row drifted from the finger: ${gapAtLift} px from the finger to its top at the lift, then ${gaps.join(', ')}`)
      }
    } finally {
      if (down) await finger('touchCancel')
      await tallScreenDone()
    }
  })

  await check('week page: a finger held still on a day that takes the session keeps the place there from frame to frame', async () => {
    let down = false
    try {
      const { index, from } = await weekWithRun()
      const day = weekOrder[index - 1]
      const over = await centre(dayItems().nth(index - 1), 'the day before the run')
      await finger('touchStart', from)
      down = true
      await sleep(650)
      const stop = await watchFrames()
      await slide(from, over)
      await sleep(800)
      const frames = await stop()
      await finger('touchCancel')
      down = false
      const first = frames.findIndex((f) => same(f.place, [day]))
      const held = first < 0 ? [] : frames.slice(first)
      const other = held.find((f) => !same(f.place, [day]))
      if (held.length < 20) throw new Error(`the place was on ${day} for ${held.length} frame(s) of ${frames.length}`)
      if (other) throw new Error(`the place left ${day} under a still finger: ${JSON.stringify(other.place)}`)
    } finally {
      if (down) await finger('touchCancel')
      await tallScreenDone()
    }
  })

  await check('week page: a place grows open, and under reduced motion opens at once', async () => {
    let down = false
    try {
      for (const reducedMotion of ['no-preference', 'reduce']) {
        await page.emulateMedia({ reducedMotion })
        const { index, from } = await weekWithRun()
        const day = weekOrder[index - 1]
        const over = await centre(dayItems().nth(index - 1), 'the day before the run')
        await finger('touchStart', from)
        down = true
        await sleep(650)
        const stop = await watchFrames()
        await slide(from, over)
        await sleep(500)
        const frames = await stop()
        await finger('touchCancel')
        down = false
        const heights = frames.map((f) => Math.round(f.heights[day] * 10) / 10)
        const full = Math.max(...heights)
        const between = heights.filter((h) => h > 0.5 && h < full - 0.5)
        if (!(full > 20)) throw new Error(`no place opened over ${day} (${reducedMotion}): ${heights.join(', ')}`)
        if (reducedMotion === 'reduce' && between.length) {
          throw new Error(`the place grew through ${between.length} frame(s) under reduced motion: ${heights.join(', ')}`)
        }
        if (reducedMotion !== 'reduce' && !between.length) throw new Error(`the place opened with no frame in between: ${heights.join(', ')}`)
      }
    } finally {
      if (down) await finger('touchCancel')
      await page.emulateMedia({ reducedMotion: null })
      await tallScreenDone()
    }
  })

  const DROPPED = 'week page: a session dropped on a day that takes it'
  const answerOf = (method, path) => (r) => r.request().method() === method && new URL(r.url()).pathname.endsWith(path)
  function holdMoves(answer) {
    const gate = released()
    let sent
    const moves = { held: false, opened: false }
    moves.seen = new Promise((resolve) => (sent = resolve))
    const isMoves = (url) => url.pathname.endsWith('/api/v1/training_status/moves')
    const handler = async (route) => {
      if (route.request().method() !== 'POST') return route.continue().catch(() => {})
      moves.held = true
      sent(true)
      await gate.gate
      await (answer ? route.fulfill(answer) : route.continue()).catch(() => {})
    }
    moves.open = () => {
      moves.opened = true
      gate.open()
    }
    moves.on = () => page.route(isMoves, handler)
    moves.off = () => page.unroute(isMoves, handler)
    return moves
  }
  // Renfo B put back by the checks' own requests, which the app does not see: it would show the plan it stored.
  async function putBackDropped(found) {
    await putBackStrengthB(found)
    await dropStoredAnswers(['/training_status'])
    await page.reload()
  }
  const storedStrengthB = () =>
    page.evaluate(
      () =>
        new Promise((resolve, reject) => {
          const open = indexedDB.open('endurain-responses')
          open.onerror = () => reject(open.error)
          open.onsuccess = () => {
            const db = open.result
            if (!db.objectStoreNames.contains('kv')) return db.close(), resolve(undefined)
            const tx = db.transaction('kv', 'readonly')
            const store = tx.objectStore('kv')
            const keys = store.getAllKeys()
            const values = store.getAll()
            tx.oncomplete = () => {
              db.close()
              const at = keys.result.findIndex((key) => String(key).split('|')[1] === '/training_status')
              if (at < 0) return resolve(undefined)
              const moves = JSON.parse(values.result[at].text).suggestion?.moves ?? []
              resolve(moves.find((m) => m.role === 'strength_b') ?? null)
            }
            tx.onerror = () => reject(tx.error)
          }
        }),
    )
  // Once its move is answered the app reads the plan again and stores that answer. Put back before the answer is
  // stored, the phone keeps a copy with Renfo B moved that `dropStoredAnswers` can miss, and that copy, younger
  // than `FRESH_MS` in the offline reads, is shown after the reload without asking.
  async function storedPlanCaughtUp() {
    const made = await strengthBMove()
    const started = Date.now()
    for (;;) {
      const stored = await storedStrengthB()
      if (stored === undefined || stored?.id === made?.id) return
      if (Date.now() - started > 8000) {
        throw new Error(`the phone's stored plan has Renfo B as ${JSON.stringify(stored)}, the server ${JSON.stringify(made)}`)
      }
      await sleep(50)
    }
  }
  async function letMoveThrough(moves) {
    if (moves.held && !moves.opened) {
      const answered = page.waitForResponse(answerOf('POST', '/training_status/moves'), { timeout: 8000 }).catch(() => null)
      moves.open()
      await answered
    }
    moves.open()
    await moves.off()
    if (moves.held) await storedPlanCaughtUp()
  }
  async function sent(moves) {
    if (!(await Promise.race([moves.seen, sleep(8000).then(() => false)]))) throw new Error('no POST /training_status/moves')
    await sleep(300)
  }
  const installPosedState = () =>
    page.evaluate(() => {
      window.__posedState = (to) => {
        const list = 'main section ol:not([inert] *) > li'
        const items = [...document.querySelectorAll(list)]
        const row = window.__dropped?.isConnected ? window.__dropped : null
        const place = document.querySelector(`${list}[data-day="${to}"] > [data-test="place"]`)
        const r = row?.getBoundingClientRect() ?? null
        const p = place?.getBoundingClientRect() ?? null
        const own = row?.closest('li')?.getBoundingClientRect() ?? null
        const b = document.querySelector('main section ol:not([inert] *) a[href$="#/training-status/strength/b"]')
        return {
          off: r && p ? Math.round(Math.abs(r.top - p.top) * 10) / 10 : null,
          place: p ? Math.round(p.height) : null,
          row: r ? Math.round(r.height) : null,
          home: r && own ? r.top >= own.top - 0.5 && r.bottom <= own.bottom + 0.5 : null,
          hole: items.filter((li) => li.hasAttribute('data-hole')).map((li) => li.dataset.day),
          placed: items.filter((li) => li.hasAttribute('data-place')).map((li) => li.dataset.day),
          places: document.querySelectorAll('main [data-test="place"]').length,
          lifted: document.querySelectorAll('[data-lifted]').length,
          posed: document.querySelectorAll('[data-posed]').length,
          moved: [...document.querySelectorAll(`${list} [data-move-role]`)].filter((el) => el.style.translate).length,
          b: b?.closest('li[data-day]')?.dataset.day ?? null,
          y: window.scrollY,
        }
      }
    })
  const posedState = (to) => page.evaluate((to) => window.__posedState(to), to)
  const onPlace = (s, from, to) =>
    s.off !== null && s.off <= 1 && s.place > 20 && Math.abs(s.place - s.row) <= 1 &&
    same(s.hole, [from]) && same(s.placed, [to]) && s.lifted === 0 && s.posed === 1
  const redrawn = (s, day) => s.b === day && !s.hole.length && !s.placed.length && !s.places && !s.posed && !s.moved
  async function dropStrengthBToday(beforeDrop) {
    await weekWithRun()
    await installPosedState()
    const today = await dayItems().evaluateAll((items, day) => items.findIndex((li) => li.dataset.day === day), fixtureToday)
    if (today < 0) throw new Error(`no day row for ${fixtureToday}`)
    const from = await strengthRow('b').evaluate((a) => {
      window.__dropped = a.closest('[data-move-role]')
      return window.__dropped?.dataset.moveFrom ?? null
    })
    if (!from || from === fixtureToday) throw new Error(`Renfo B is on ${from}, not on a day after today`)
    const start = await centre(strengthRow('b'), 'Renfo B', 0.35)
    const over = await centre(dayItems().nth(today), 'today')
    await finger('touchStart', start)
    try {
      await sleep(650)
      await slide(start, over)
      await sleep(400)
      const held = await posedState(fixtureToday)
      if (!same(held.placed, [fixtureToday]) || held.lifted !== 1) throw new Error(`Renfo B held over today: ${JSON.stringify(held)}`)
      if (beforeDrop) await beforeDrop(fixtureToday)
    } finally {
      await finger('touchEnd')
    }
    return { from, to: fixtureToday }
  }
  async function waitingOnPlace(from, to, when) {
    const s = await posedState(to)
    if (!onPlace(s, from, to)) throw new Error(`Renfo B is not drawn on the place of ${to}, the hole on ${from}, ${when}: ${JSON.stringify(s)}`)
    return s
  }
  const daysHeading = () => page.locator(shownOnly('main h3')).filter({ hasText: 'Jour par jour' }).first()
  const cardsLiftedOnHold = async () => {
    const at = await centre(daysHeading(), 'the heading of the days')
    return drag(at, { x: at.x, y: at.y + 3 }, { whileHeld: liftedRows, end: 'touchCancel' })
  }

  await check(`${DROPPED} is drawn on its place, the hole on its day, until the plan read after the move is drawn`, async () => {
    const found = await strengthBMove()
    const moves = holdMoves()
    const reads = released()
    let readsHeld = false
    let readSent
    const readSeen = new Promise((resolve) => (readSent = resolve))
    const isStatus = (url) => url.pathname.endsWith('/api/v1/training_status')
    const holdRead = async (route) => {
      if (readsHeld && route.request().method() === 'GET') {
        readSent(true)
        await reads.gate
      }
      await route.continue().catch(() => {})
    }
    await moves.on()
    await page.route(isStatus, holdRead)
    try {
      const { from, to } = await dropStrengthBToday((to) =>
        page.evaluate((to) => {
          const seen = { frames: [], run: true, dropped: false }
          window.__posedFrames = seen
          addEventListener('pointerup', () => (seen.dropped = true), { capture: true, once: true })
          const sample = () => {
            if (!seen.run) return
            if (seen.dropped) seen.frames.push(window.__posedState(to))
            requestAnimationFrame(sample)
          }
          requestAnimationFrame(sample)
        }, to),
      )
      await sent(moves)
      await waitingOnPlace(from, to, 'while the move is sent')
      readsHeld = true
      const answered = page.waitForResponse(answerOf('POST', '/training_status/moves'), { timeout: 8000 })
      moves.open()
      await answered
      if (!(await Promise.race([readSeen, sleep(8000).then(() => false)]))) throw new Error('the plan was not read again after the move')
      await sleep(300)
      await waitingOnPlace(from, to, 'once the move is answered, while the plan is read again')
      readsHeld = false
      reads.open()
      const started = Date.now()
      while (!redrawn(await posedState(to), to)) {
        if (Date.now() - started > 8000) throw new Error(`the week was not drawn again with Renfo B on ${to}: ${JSON.stringify(await posedState(to))}`)
        await sleep(100)
      }
      await sleep(300)
      const frames = await page.evaluate(() => {
        window.__posedFrames.run = false
        return window.__posedFrames.frames
      })
      const first = frames.findIndex((f) => redrawn(f, to))
      const before = first < 0 ? frames : frames.slice(0, first)
      const stray = before.findIndex((f) => !onPlace(f, from, to))
      if (frames.length < 20) throw new Error(`${frames.length} frame(s) seen after the drop`)
      if (first < 0) throw new Error(`no frame drew the week again: ${JSON.stringify(frames.at(-1))}`)
      if (stray >= 0) throw new Error(`frame ${stray} of ${first} before the redraw has Renfo B off its place: ${JSON.stringify(before[stray])}`)
      const after = frames.slice(first).findIndex((f) => !redrawn(f, to))
      if (after >= 0) throw new Error(`frame ${first + after}, after the redraw, is not the week drawn again: ${JSON.stringify(frames[first + after])}`)
    } finally {
      reads.open()
      await page.unroute(isStatus, holdRead)
      await letMoveThrough(moves)
      await putBackDropped(found)
      await tallScreenDone()
    }
  })

  await check(`${DROPPED}, while its move is sent, leaves a finger on the list to scroll the page and lifts no card held`, async () => {
    const found = await strengthBMove()
    const moves = holdMoves()
    let room
    await moves.on()
    try {
      const { from, to } = await dropStrengthBToday()
      room = await roomBelowWeek()
      await sent(moves)
      const before = await waitingOnPlace(from, to, 'once let go')
      const plain = dayItems().filter({ hasNot: page.locator('[data-move-role]') }).first()
      const start = await centre(plain, 'a day with no session to move')
      await drag(start, { x: start.x, y: start.y - 90 }, { hold: 0 })
      await sleep(600)
      const scrolled = await waitingOnPlace(from, to, 'after a finger slid on the list')
      if (!(scrolled.y > before.y)) throw new Error(`the page did not scroll under a finger on the list (scrollY ${before.y} -> ${scrolled.y})`)
      const lifted = await cardsLiftedOnHold()
      if (lifted) throw new Error(`${lifted} element(s) lifted by a finger held on the heading of the days while the move is sent`)
      await waitingOnPlace(from, to, 'after a card was held')
    } finally {
      await letMoveThrough(moves)
      room?.()
      await putBackDropped(found)
      await tallScreenDone()
    }
  })

  await check(`${DROPPED}, its move refused by the server, says so and puts the row back with nothing left open`, async () => {
    const moves = holdMoves({
      status: 500,
      contentType: 'application/problem+json',
      body: JSON.stringify({ type: 'about:blank', title: 'Internal Server Error', status: 500 }),
    })
    await moves.on()
    try {
      const { from, to } = await dropStrengthBToday()
      await sent(moves)
      await waitingOnPlace(from, to, 'while the move is sent')
      moves.open()
      await page.getByText("Le déplacement n'a pas été enregistré.").first().waitFor({ timeout: 8000 })
      await sleep(400)
      const after = await posedState(to)
      if (after.b !== from || !after.home || after.hole.length || after.places || after.posed || after.moved || after.lifted) {
        throw new Error(`Renfo B is not back on ${from} with nothing left open after a refusal: ${JSON.stringify(after)}`)
      }
      const lifted = await cardsLiftedOnHold()
      if (lifted !== 1) throw new Error(`${lifted} card(s) lifted by a finger held on the heading of the days after the refusal, not 1`)
    } finally {
      moves.open()
      await moves.off()
      await tallScreenDone()
    }
  })

  await check(`${DROPPED}, its list left for another tab while its move is sent, is drawn nowhere on the way back`, async () => {
    const found = await strengthBMove()
    const moves = holdMoves()
    await moves.on()
    try {
      const { from, to } = await dropStrengthBToday()
      await sent(moves)
      await waitingOnPlace(from, to, 'before the tab is left')
      await page.goto(`${BASE}/index.html#/training-status/predictions`)
      await page.waitForFunction(() => !window.__dropped?.isConnected, null, { timeout: 8000 }).catch(() => {
        throw new Error('the list of days stayed on the page with another tab shown two tabs away')
      })
      await page.goto(`${BASE}/index.html#/training-status/week`)
      await strengthRow('b').waitFor({ timeout: 10_000 })
      await sleep(400)
      const back = await posedState(to)
      if (back.b !== from || back.hole.length || back.places || back.posed || back.moved || back.lifted) {
        throw new Error(`something is left posed on the way back to the week: ${JSON.stringify(back)}`)
      }
      const lifted = await cardsLiftedOnHold()
      if (lifted !== 1) throw new Error(`${lifted} card(s) lifted by a finger held on the heading of the days on the way back, not 1`)
    } finally {
      await letMoveThrough(moves)
      await putBackDropped(found)
      await tallScreenDone()
    }
  })

  // ---- the cards of a tab, held and dragged to another place --------------------------------
  // Found by their heading, never by their key: before the cards could be moved, a check must still find them and fail.
  const CARD_ORDER = 'endurain:trainingStatusCardOrder'
  const tabCard = (heading) =>
    page
      .locator(shownOnly('main [data-slot="card"]'))
      .filter({ has: page.getByRole('heading', { name: heading, exact: true }) })
      .first()
  const tabHeading = (heading) => tabCard(heading).getByRole('heading', { name: heading, exact: true })
  const cardTop = async (heading) => (await tabCard(heading).boundingBox())?.y ?? NaN
  const keptOrder = () => page.evaluate((key) => localStorage.getItem(key), CARD_ORDER)
  // The tab on a screen tall enough to hold it whole, scrolled to its top, once `heading` shows.
  async function tallTab(tab, heading) {
    await page.setViewportSize({ width: 390, height: 3000 })
    await page.goto(`${BASE}/index.html#/training-status/${tab}`)
    await tabCard(heading).waitFor({ timeout: 10_000 })
    await page.evaluate(() => window.scrollTo(0, 0))
    await sleep(300)
  }
  // The order lives in the page as well as in storage: only a reload forgets it.
  async function forgetCardOrder() {
    await page.evaluate((key) => localStorage.removeItem(key), CARD_ORDER)
    await page.reload()
    await tallScreenDone()
  }
  const RECENT = 'Dernières activités'
  // day by day or week by week, after the period the tab opens on
  const LOAD_CHART = /^Charge (jour par jour|semaine par semaine)$/
  const PREDICTIONS = 'Prédictions de chronos'

  await check('cards: a card held then dragged above another takes its place, and keeps it after a reload', async () => {
    try {
      await tallTab('load', RECENT)
      const chart = await tabCard(LOAD_CHART).boundingBox()
      if (!(await cardTop(RECENT) > chart.y)) throw new Error('the recent activities are not below the chart to begin with')
      await drag(await centre(tabHeading(RECENT), 'the heading of the recent activities'), { x: 195, y: chart.y + 20 })
      await sleep(600)
      const [recent, below] = [await cardTop(RECENT), await cardTop(LOAD_CHART)]
      if (!(recent < below)) throw new Error(`the recent activities stayed below the chart (top ${recent} against ${below})`)
      await page.reload()
      await tabCard(RECENT).waitFor({ timeout: 10_000 })
      await sleep(300)
      const [kept, chartKept] = [await cardTop(RECENT), await cardTop(LOAD_CHART)]
      if (!(kept < chartKept)) throw new Error(`after a reload the recent activities are below the chart again (${kept} against ${chartKept})`)
    } finally {
      await forgetCardOrder()
    }
  })

  await check('cards: held on a chart, a button or a day of the week, nothing lifts', async () => {
    try {
      await tallTab('load', RECENT)
      const hold = async (point) => drag(point, { x: point.x, y: point.y + 3 }, { whileHeld: liftedRows, end: 'touchCancel' })
      const free = await hold(await centre(tabHeading(RECENT), 'the heading of the recent activities'))
      if (free !== 1) throw new Error(`${free} card(s) lifted by a finger held on a heading, not 1`)
      await sleep(300)
      const onChart = await hold(await centre(page.locator(shownOnly('main [data-swipe="chart"]')).first(), 'the load chart'))
      if (onChart) throw new Error(`${onChart} card(s) lifted by a finger held on the chart`)
      const onButton = await hold(await centre(tabCard(LOAD_CHART).locator('button').first(), 'a period button'))
      if (onButton) throw new Error(`${onButton} card(s) lifted by a finger held on a button`)

      await weekWithRun()
      const daysHeading = page.locator(shownOnly('main h3')).filter({ hasText: 'Jour par jour' }).first()
      const days = await hold(await centre(daysHeading, 'the heading of the days'))
      if (days !== 1) throw new Error(`${days} card(s) lifted by a finger held on the heading of the days, not 1`)
      await sleep(300)
      const plain = dayItems().filter({ hasNot: page.locator('[data-move-role]') }).first()
      const onDay = await hold(await centre(plain, 'a day with no session to move'))
      if (onDay) throw new Error(`${onDay} element(s) lifted by a finger held on a day of the week`)
      if (await keptOrder()) throw new Error(`an order was kept: ${await keptOrder()}`)
    } finally {
      await forgetCardOrder()
    }
  })

  await check('cards: a session held and carried moves alone, no card with it', async () => {
    try {
      const { index, from } = await weekWithRun()
      const started = Date.now()
      const seen = await drag(from, await centre(dayItems().nth(index - 1), 'the day before the run'), {
        whileHeld: () =>
          page.evaluate(() => ({
            lifted: [...document.querySelectorAll('[data-lifted]')].map((el) => el.hasAttribute('data-move-role')),
            carried: [...document.querySelectorAll('main *')].filter((el) => el.style.translate && !el.hasAttribute('data-lifted')).length,
          })),
        end: 'touchCancel',
      })
      if (seen.lifted.length !== 1 || !seen.lifted[0]) throw new Error(`lifted while held: ${JSON.stringify(seen.lifted)}, not the session alone`)
      if (seen.carried) throw new Error(`${seen.carried} element(s) moved aside by a session held`)
      await sleep(800)
      if ((await movesSince(started)).length) throw new Error('a cancelled drag moved the session')
      if (await keptOrder()) throw new Error(`an order was kept: ${await keptOrder()}`)
    } finally {
      await forgetCardOrder()
    }
  })

  await check('cards: the predictions card of today opens on a tap, not once held and let go, in place or moved', async () => {
    try {
      await tallTab('overview', PREDICTIONS)
      const link = tabCard(PREDICTIONS)
      const at = await centre(tabHeading(PREDICTIONS), 'the heading of the predictions card')
      const stays = async (what) => {
        await sleep(1000)
        if (!page.url().includes('#/training-status/overview')) throw new Error(`${what} opened ${page.url()}`)
      }
      const inPlace = await drag(at, { x: at.x, y: at.y + 3 }, { whileHeld: liftedRows })
      if (inPlace !== 1) throw new Error(`${inPlace} card(s) lifted by a finger held on the predictions card, not 1`)
      await stays('the card held then let go in place')
      const moved = await drag(at, { x: at.x, y: at.y - 160 }, { whileHeld: liftedRows })
      if (moved !== 1) throw new Error(`${moved} card(s) lifted while the predictions card was carried, not 1`)
      await stays('the card carried then let go')
      const box = await link.boundingBox()
      await page.touchscreen.tap(box.x + box.width / 2, box.y + 24)
      const started = Date.now()
      while (!page.url().includes('#/training-status/predictions')) {
        if (Date.now() - started > 5000) throw new Error(`a tap on the predictions card leads to ${page.url()}`)
        await sleep(200)
      }
    } finally {
      await forgetCardOrder()
    }
  })

  await check('cards: a touch cancelled while a card is lifted leaves the order as it was', async () => {
    try {
      await tallTab('load', RECENT)
      const chart = await tabCard(LOAD_CHART).boundingBox()
      const lifted = await drag(await centre(tabHeading(RECENT), 'the heading of the recent activities'), { x: 195, y: chart.y + 20 }, {
        whileHeld: liftedRows,
        end: 'touchCancel',
      })
      if (lifted !== 1) throw new Error(`${lifted} card(s) lifted while held, not 1`)
      await sleep(600)
      if (await liftedRows()) throw new Error('the card stays lifted after the cancel')
      if (!(await cardTop(RECENT) > await cardTop(LOAD_CHART))) throw new Error('a cancelled drag moved the recent activities above the chart')
      if (await keptOrder()) throw new Error(`a cancelled drag kept an order: ${await keptOrder()}`)
    } finally {
      await forgetCardOrder()
    }
  })

  await check('cards: a card dragged down from the top of the page does not pull to refresh', async () => {
    try {
      await tallTab('overview', PREDICTIONS)
      if ((await page.evaluate(() => window.scrollY)) !== 0) throw new Error('today is not at the top of the page')
      const at = await centre(tabHeading(PREDICTIONS), 'the heading of the predictions card')
      const started = Date.now()
      const seen = await drag(at, { x: at.x, y: at.y + 200 }, {
        whileHeld: async () => ({
          lifted: await liftedRows(),
          pulled: (await page.getByText('Tirer pour actualiser').count()) + (await page.getByText('Relâcher pour actualiser').count()),
        }),
      })
      await sleep(1500)
      if (seen.lifted !== 1) throw new Error(`${seen.lifted} card(s) lifted while held, not 1`)
      if (seen.pulled) throw new Error('the pull to refresh showed while a card was dragged')
      const refreshes = await refreshesSince(started)
      if (refreshes.length) throw new Error(`${refreshes.length} refresh(es) sent by the drag`)
    } finally {
      await forgetCardOrder()
    }
  })

  await check('cards: a card lifted then slid sideways does not change the tab', async () => {
    try {
      await tallTab('load', RECENT)
      const from = await centre(tabHeading(RECENT), 'the heading of the recent activities', 0.7)
      const lifted = await drag(from, { x: from.x - 150, y: from.y + 4 }, { whileHeld: liftedRows })
      await sleep(1200)
      if (lifted !== 1) throw new Error(`${lifted} card(s) lifted while held, not 1`)
      if (!page.url().includes('#/training-status/load')) throw new Error(`the tab changed under the lifted card: ${page.url()}`)
    } finally {
      await forgetCardOrder()
    }
  })

  await check('cards: a mouse dragged across a card lifts nothing', async () => {
    try {
      await tallTab('load', RECENT)
      const from = await centre(tabHeading(RECENT), 'the heading of the recent activities')
      const chart = await tabCard(LOAD_CHART).boundingBox()
      await page.mouse.move(from.x, from.y)
      await page.mouse.down()
      await sleep(700)
      await page.mouse.move(from.x, chart.y + 20, { steps: 15 })
      const lifted = await liftedRows()
      await page.mouse.up()
      await sleep(400)
      if (lifted) throw new Error(`${lifted} card(s) lifted by a mouse`)
      if (await keptOrder()) throw new Error(`a mouse kept an order: ${await keptOrder()}`)
    } finally {
      await forgetCardOrder()
    }
  })

  await check('cards: an order put back from the settings leaves every tab in its default order, without a reload', async () => {
    const reset = page.locator(shownOnly('main button')).filter({ hasText: /^Remettre les cartes dans l'ordre par défaut$/ })
    try {
      await tallTab('load', RECENT)
      const chart = await tabCard(LOAD_CHART).boundingBox()
      await drag(await centre(tabHeading(RECENT), 'the heading of the recent activities'), { x: 195, y: chart.y + 20 })
      await sleep(600)
      if (!(await cardTop(RECENT) < await cardTop(LOAD_CHART))) throw new Error('the recent activities did not move above the chart')
      await page.goto(`${BASE}/index.html#/training-status/settings`)
      await reset.waitFor({ timeout: 10_000 })
      await reset.click()
      await reset.waitFor({ state: 'detached', timeout: 5_000 })
      if (await keptOrder()) throw new Error(`the order is still kept after the reset: ${await keptOrder()}`)
      await page.goto(`${BASE}/index.html#/training-status/load`)
      await tabCard(RECENT).waitFor({ timeout: 10_000 })
      await sleep(300)
      const [recent, below] = [await cardTop(RECENT), await cardTop(LOAD_CHART)]
      if (!(recent > below)) throw new Error(`after the reset the recent activities are still above the chart (${recent} against ${below})`)
    } finally {
      await forgetCardOrder()
    }
  })

  const selectable = (locator) => locator.evaluate((el) => getComputedStyle(el).userSelect)
  const coarse = () => page.evaluate(() => matchMedia('(pointer: coarse)').matches)
  // the checks after these ones run in the touch state found here, whatever it is
  const touchBefore = await coarse()
  const predictionsVerdict = () =>
    page.locator(shownOnly('main [data-slot="card"]:not([data-card-key] *):not([data-card-key]) .text-item-title')).first()

  await check('cards: under a finger no text of a stack selects, the verdict and the predictions search still do', async () => {
    try {
      await cdp.send('Emulation.setTouchEmulationEnabled', { enabled: true })
      if (!(await coarse())) {
        throw new Error('the touch context does not match (pointer: coarse)')
      }
      await tallTab('load', RECENT)
      const chart = tabCard(LOAD_CHART)
      const kept = {
        'a card heading': tabHeading(RECENT),
        'a period button': chart.locator('button').first(),
        'a month of the axis': chart.locator('[data-swipe="chart"] svg text[text-anchor="middle"]').first(),
      }
      for (const [what, locator] of Object.entries(kept)) {
        const value = await selectable(locator)
        if (value !== 'none') throw new Error(`${what} on the load tab reads user-select ${value}, not none`)
      }

      // the fixture's week has no rest day: a day with no session to move leads nowhere either
      await weekWithRun()
      const plain = dayItems().filter({ hasNot: page.locator('[data-move-role]') }).first()
      const onDay = await selectable(plain)
      if (onDay !== 'none') throw new Error(`a day with no session to move reads user-select ${onDay}, not none`)

      await page.goto(`${BASE}/index.html#/training-status/predictions`)
      const search = page.locator(shownOnly('main input[type=search]')).first()
      await search.waitFor({ timeout: 10_000 })
      const verdict = await selectable(predictionsVerdict())
      if (verdict === 'none') throw new Error('the verdict of the predictions, outside the cards, reads user-select none')
      // the word is set without an input event: no search is sent, and the page keeps no result of it
      await search.evaluate((el) => (el.value = 'Marathon'))
      await search.dblclick()
      const picked = await search.evaluate((el) => ({ start: el.selectionStart, end: el.selectionEnd, style: getComputedStyle(el).userSelect }))
      await search.evaluate((el) => (el.value = ''))
      if (!(picked.end > picked.start)) {
        throw new Error(`a word typed in the predictions search does not select (user-select ${picked.style})`)
      }
      // Chromium selects in a field whatever it inherits; WebKit refuses it the caret
      if (picked.style === 'none') throw new Error('the predictions search inherits user-select none from its stack')
    } finally {
      await tallScreenDone()
    }
  })

  // Same page, touch switched off: a second browser context would refresh the mock's session and end the page's own.
  await check('cards: under a mouse the text of a card still selects', async () => {
    try {
      await cdp.send('Emulation.setTouchEmulationEnabled', { enabled: false })
      if (await coarse()) throw new Error('with touch switched off the page still matches (pointer: coarse)')
      await tallTab('load', RECENT)
      const value = await selectable(tabHeading(RECENT))
      if (value === 'none') throw new Error('a card heading reads user-select none under a mouse')
    } finally {
      await cdp.send('Emulation.setTouchEmulationEnabled', { enabled: touchBefore })
      await tallScreenDone()
    }
  })

  // the address typed or kept, not a click: the only check of the production router's route
  await check('strength page opens by its URL with its blocks, and is sent to the watch on its day to come, not once done', async () => {
    const setStrengthB = (day) => fetch(`${BASE}/__mock/strength-b?day=${day}`).then((r) => r.text())
    const when = page.locator('[data-test="when"]')
    const watch = page.getByRole('button', { name: 'Envoyer sur ma montre' })
    // the phone redraws once the status it stored is older than 20 s and asked again, as for the today card
    async function strengthB(day, wanted) {
      await setStrengthB(day)
      await sleep(21_000)
      await page.goto(`${BASE}/index.html#/training-status/strength/b`)
      await page.reload()
      await strengthPageShown(`strength page (${day})`)
      const started = Date.now()
      while (!wanted.test(spaced(await when.first().innerText()))) {
        if (Date.now() - started > 15_000) throw new Error(`strength page (${day}): its day reads "${spaced(await when.first().innerText())}"`)
        await sleep(300)
      }
    }
    try {
      await page.goto(`${BASE}/index.html#/training-status/strength/b`)
      await strengthPageShown('strength page')
      await text('Soulevé de terre sur une jambe avec haltères').waitFor({ timeout: 2000 })
      const day = spaced(await when.first().innerText())
      if (/^(Ce soir|Aujourd'hui)/i.test(day)) throw new Error(`session B is not on another day than today: "${day}"`)
      await watch.waitFor({ timeout: 5000 }).catch(() => {
        throw new Error(`no watch button for session B to come on another day of the week ("${day}")`)
      })
      await noSideScroll('strength page')
      await shot('05k-strength-page')
      await page.screenshot({ path: `${SHOTS}05k2-strength-page-full.png`, fullPage: true })

      await strengthB('done', /^Aujourd'hui/i)
      const anyWatch = page.getByRole('button', { name: /montre/i })
      if (await anyWatch.count()) throw new Error(`${await anyWatch.count()} watch button(s) for a session done today`)

      await strengthB('today', /^Ce soir/i)
      const started = Date.now()
      try {
        await watch.click({ timeout: 5000 })
      } catch {
        throw new Error("the strength page of today's session B offers no sending to the watch")
      }
      await text('Séance envoyée').waitFor({ timeout: 10_000 })
      await shot('05k3-strength-sent')
      await sentOnce(started, fixtureSuggestion?.day, 'strength_b')
    } finally {
      await setStrengthB('fixture')
    }
  })

  await check('week page: with Renfo B done today, Renfo A is offered neither today nor tomorrow', async () => {
    const weekday = (day) => new Date(`${day}T12:00:00`).toLocaleDateString('fr', { weekday: 'long', day: 'numeric' })
    const tomorrow = new Date(Date.parse(`${fixtureToday}T12:00:00Z`) + 86_400_000).toISOString().slice(0, 10)
    const banned = [fixtureToday, tomorrow].map((d) => weekday(d).toLowerCase())
    const moveA = page.getByRole('button', { name: /Déplacer Renfo A/ })
    const moveB = page.getByRole('button', { name: /Déplacer Renfo B/ })
    try {
      await fetch(`${BASE}/__mock/strength-b?day=done`)
      // the phone redraws once the status it stored is older than 20 s and asked again
      await sleep(21_000)
      await page.goto(`${BASE}/index.html#/training-status/week`)
      await page.reload()
      await twoStrengthRows('week with Renfo B done today')
      const started = Date.now()
      while ((await moveB.count()) || !(await moveA.count())) {
        if (Date.now() - started > 15_000) throw new Error('the week does not show Renfo B done and Renfo A to come')
        await sleep(300)
      }
      await moveA.click()
      await page.getByRole('menu').waitFor({ timeout: 4000 })
      const offered = (await page.getByRole('menuitem').allInnerTexts()).map((t) => spaced(t).toLowerCase())
      await shot('05k4-week-strength-a-menu')
      await page.keyboard.press('Escape')
      const wrong = offered.filter((t) => banned.includes(t))
      if (wrong.length) throw new Error(`Renfo A is offered ${wrong.join(', ')}, next to Renfo B done today (menu: ${offered.join(', ')})`)
    } finally {
      await fetch(`${BASE}/__mock/strength-b?day=fixture`)
    }
  })

  await check('"Mon renfo": an equipment then a day are saved, each at the version it found', async () => {
    await page.goto(`${BASE}/index.html#/training-status/settings`)
    const card = renfoCard()
    await card.getByText('Ballon de gym', { exact: true }).waitFor({ timeout: 10_000 })
    await card.scrollIntoViewIfNeeded()
    const { version } = await mockRecord('strength-settings')
    const started = Date.now()
    const answer = () =>
      page.waitForResponse(
        (r) => r.request().method() === 'PUT' && r.url().endsWith('/training_status/strength-settings'),
        { timeout: 8000 },
      )
    const first = answer()
    await card.getByText('Ballon de gym', { exact: true }).click()
    const firstBody = await (await first).json()
    const second = answer()
    await card.locator('select').first().selectOption('1')
    await second
    await sleep(500)
    const puts = await strengthPuts(started)
    if (
      puts.length !== 2 ||
      puts[0].headers?.['if-match'] !== `"${version}"` ||
      puts[1].headers?.['if-match'] !== `"${firstBody.version}"` ||
      puts.some((e) => e.status !== 200)
    ) {
      throw new Error(`expected two PUT answered 200 at If-Match "${version}" then "${firstBody.version}", saw ${putLine(puts)}`)
    }
    const [one, two] = puts.map((e) => JSON.parse(e.body))
    if (!one.equipment.includes('gym_ball') || !two.equipment.includes('gym_ball') || two.day_a !== 1) {
      throw new Error(`the bodies do not carry the gym ball then Tuesday: ${putLine(puts)}`)
    }
    const alert = await card.getByRole('alert').count()
    if (alert) throw new Error(`the card shows "${await card.getByRole('alert').innerText()}"`)
    await card.screenshot({ path: `${SHOTS}05l-strength-settings.png` })
  })

  await check('"Mon renfo": a switch after another device saved is refused, says so and shows what it saved', async () => {
    const card = renfoCard()
    const kettlebell = card.getByRole('switch', { name: 'Kettlebell', exact: true })
    if (!(await kettlebell.isChecked())) {
      const saved = page.waitForResponse(
        (r) => r.request().method() === 'PUT' && r.url().endsWith('/training_status/strength-settings'),
        { timeout: 8000 },
      )
      await card.getByText('Kettlebell', { exact: true }).click()
      if ((await saved).status() !== 200) throw new Error('the kettlebell could not be switched on first')
      await sleep(500)
    }
    await fetch(`${BASE}/__mock/advance?key=strength-settings`, {
      method: 'POST',
      body: JSON.stringify({ equipment: ['gym_ball'] }),
    })
    const started = Date.now()
    await card.getByText('Kettlebell', { exact: true }).click()
    const alert = card.getByRole('alert')
    try {
      await alert.getByText('Modifié depuis un autre appareil', { exact: false }).waitFor({ timeout: 8000 })
    } catch {
      const shown = (await alert.count()) ? `"${await alert.innerText()}"` : 'no message'
      throw new Error(`no conflict message after another device saved: ${shown}, ${putLine(await strengthPuts(started))}`)
    }
    const puts = await strengthPuts(started)
    if (puts.length !== 1 || puts[0].status !== 412) throw new Error(`expected one PUT refused 412, saw ${putLine(puts)}`)
    if (await kettlebell.isDisabled()) throw new Error('the switches stayed disabled after the conflict')
    const on = []
    for (const box of await card.getByRole('switch').all()) {
      if (await box.isChecked()) on.push(await box.getAttribute('aria-label') ?? await box.evaluate((e) => e.labels?.[0]?.textContent?.trim()))
    }
    if (on.join() !== 'Proposer le renfo,Ballon de gym') throw new Error(`after the conflict the card has ${on.join(', ') || 'nothing'} on, not the gym ball alone`)
    const inView = await alert.evaluate((e) => {
      const r = e.getBoundingClientRect()
      return r.top >= 0 && r.bottom <= window.innerHeight
    })
    console.log(`    conflict message within the ${page.viewportSize().height}px screen: ${inView}`)
    await card.screenshot({ path: `${SHOTS}05l3-strength-settings-conflict.png` })
  })

  // ---- the flags of a run: race and effort share the version of the run --------------
  // runs listed alone under their name, neither races nor kept out, so that their row is the only one shown
  const plainRuns = (() => {
    const fixture = process.env.TRAINING_STATUS_FIXTURE ?? ''
    if (!existsSync(fixture)) return []
    const status = JSON.parse(readFileSync(fixture, 'utf8'))
    const all = [...(status.activities ?? []), ...(status.races ?? [])]
    const races = new Set((status.races ?? []).map((s) => s.activity_id))
    const named = (name) => new Set(all.filter((s) => s.name.toLowerCase().includes(name.toLowerCase())).map((s) => s.activity_id))
    return (status.activities ?? []).filter(
      (s) =>
        s.sport === 'running' &&
        s.is_race !== true &&
        !s.ignored &&
        !races.has(s.activity_id) &&
        named(s.name).size === 1 &&
        s.name !== searchedEarlier,
    )
  })()
  const flagWrites = async (since) =>
    (await mockLog()).filter((e) => e.method === 'PUT' && /\/training_status\/activities\/[^/]+\/(race|effort)$/.test(e.path) && e.at >= since)
  const advanceRun = (run, changes) =>
    fetch(`${BASE}/__mock/advance?key=activity/${run.activity_id}`, { method: 'POST', body: JSON.stringify(changes) }).then((r) => r.json())
  // the search sits at the foot of the card listing the times taken: a run already listed there is not a result
  const searchCard = () => page.locator(shownOnly('[data-slot="card"] > div'), { has: page.locator('input[type=search]') })

  async function foundRow(run) {
    const card = searchCard()
    await card.waitFor({ timeout: 10_000 })
    // the server's answer to this search, read at the versions it holds now
    const answered = page.waitForResponse(
      (r) => r.request().method() === 'GET' && new URL(r.url()).searchParams.get('name_contains') === run.name,
      { timeout: 8000 },
    )
    await card.locator('input[type=search]').fill(run.name)
    await answered
    await sleep(300)
    const row = card.locator('li', { hasText: run.name }).first()
    await row.waitFor({ timeout: 8000 })
    return row
  }

  // clicks a flag button and returns the answer with the If-Match that went out
  async function flag(button, kind) {
    const started = Date.now()
    const answered = page.waitForResponse(
      (r) => r.request().method() === 'PUT' && r.url().endsWith(`/${kind}`),
      { timeout: 8000 },
    )
    await button.click()
    const response = await answered
    await sleep(200)
    const sent = (await flagWrites(started)).at(-1)
    return { status: response.status(), ifMatch: sent?.headers?.['if-match'] ?? 'none', body: await response.json() }
  }

  const [confirmed, twice, conflicted] = plainRuns
  await check('predictions page: confirming a race sends the version of its row', async () => {
    if (!conflicted) throw new Error(`the fixture has ${plainRuns.length} runs listed alone, 3 are needed`)
    // another device kept this one out: it is read with that new version, then the ignored list holds it
    await advanceRun(twice, { ignored: true })
    const { version } = await advanceRun(confirmed, {})
    await page.goto(`${BASE}/index.html#/training-status/predictions`)
    const row = await foundRow(confirmed)
    const sent = await flag(row.getByRole('button', { name: 'Marquer comme compétition' }), 'race')
    if (sent.status !== 200 || sent.ifMatch !== `"${version}"`) {
      throw new Error(`the confirmation answered ${sent.status} with If-Match ${sent.ifMatch}, not the "${version}" of the row`)
    }
    await row.getByRole('button', { name: 'Retirer la confirmation' }).waitFor({ timeout: 8000 })
  })

  await check('predictions page: a race then an effort on the same run both pass at the version each found', async () => {
    const row = await foundRow(twice)
    const race = await flag(row.getByRole('button', { name: 'Marquer comme compétition' }), 'race')
    if (race.status !== 200) throw new Error(`the race answered ${race.status} with If-Match ${race.ifMatch}`)
    const restore = page
      .locator('li', { hasText: twice.name })
      .filter({ has: page.getByRole('button', { name: 'Reprendre en compte' }) })
      .getByRole('button', { name: 'Reprendre en compte' })
    const effort = await flag(restore, 'effort')
    if (effort.status !== 200 || effort.ifMatch !== `"${race.body.version}"`) {
      throw new Error(`the effort answered ${effort.status} with If-Match ${effort.ifMatch}, not the "${race.body.version}" the race returned`)
    }
    await sleep(500)
    if (await text('modifié ailleurs').count()) throw new Error('a conflict message showed after two writes of this phone')
  })

  await check('predictions page: a run changed elsewhere shows the message, then the run read again', async () => {
    const row = await foundRow(conflicted)
    const button = row.getByRole('button', { name: 'Marquer comme compétition' })
    await button.waitFor({ timeout: 8000 })
    await advanceRun(conflicted, { is_race: true })
    const refused = await flag(button, 'race')
    if (refused.status !== 412) throw new Error(`a confirmation after another device's answered ${refused.status} (If-Match ${refused.ifMatch})`)
    await text('modifié ailleurs').waitFor({ timeout: 8000 })
    await row.getByRole('button', { name: 'Retirer la confirmation' }).waitFor({ timeout: 8000 })
    await shot('05c3-predictions-flag-conflict')
  })

  await check('refresh pulls new activities from the linked provider', async () => {
    await page.getByRole('button', { name: /Actualiser|Refresh/ }).first().click()
    const started = Date.now()
    for (;;) {
      const log = await mockLog()
      if (log.some((entry) => entry.method === 'POST' && entry.path === '/activities/refresh')) break
      if (Date.now() - started > 10_000) throw new Error('no POST /activities/refresh after a refresh')
      await sleep(300)
    }
  })

  await check('prefetch finishes', async () => {
    const started = Date.now()
    for (;;) {
      const log = await mockLog()
      const warmed = log.some((entry) => entry.path.split('?')[0] === '/activities/0b7a0c1e-0000-4000-8000-000000000101/streams')
      const busy = await page.locator('header[data-prefetching]').count()
      if (warmed && busy === 0) break
      if (Date.now() - started > 60_000) throw new Error('prefetch did not reach activity 101')
      await sleep(500)
    }
  })

  await check('menu: saving for offline use keeps the top bar silent and counts in the menu', async () => {
    await page.locator('nav a[href="#/menu"]').click()
    const panel = page.getByTestId('app-panel')
    await panel.waitFor({ timeout: 5000 })
    await page.getByTestId('pending-count').waitFor({ state: 'detached', timeout: 10_000 })
    await panel.getByRole('button', { name: 'Enregistrer pour le hors-ligne' }).click()
    // one DOM read per sample, null once the prefetch is over: it may end between two separate locator calls
    const read = () => {
      if (!document.querySelector('header[data-prefetching]')) return null
      const count = document.querySelector('[data-testid="prefetch-count"]')
      const box = count?.getBoundingClientRect()
      return {
        status: document.querySelectorAll('[data-testid="sync-status"]').length,
        count: count && box.width > 0 && box.height > 0 ? count.textContent.trim() : null,
      }
    }
    // the first sample is taken in the same read that sees the signal, so at least one falls inside the pass
    let seen = await (await page.waitForFunction(read, null, { polling: 'raf', timeout: 10_000 })).jsonValue()
    let samples = 0
    for (const started = Date.now(); seen; seen = await page.evaluate(read)) {
      samples += 1
      if (seen.status !== 0) throw new Error(`the top bar shows a status line while saving for offline use (sample ${samples})`)
      if (!/\d+\/\d+/.test(seen.count ?? '')) throw new Error(`the menu shows no n/N count while saving for offline use: ${seen.count}`)
      if (Date.now() - started > 60_000) throw new Error('the prefetch did not finish')
      await sleep(100)
    }
    if ((await page.getByTestId('sync-status').count()) !== 0) throw new Error('the top bar shows a status line after saving for offline use')
  })

  await check('menu: the app block opens on the version of the app', async () => {
    // mobile/package.json carries the release version; web/package.json and the site's carry others
    const { version } = JSON.parse(readFileSync(new URL('../../package.json', import.meta.url), 'utf8'))
    await page.goto(`${BASE}/index.html#/menu`)
    const panel = page.getByTestId('app-panel')
    await panel.waitFor({ timeout: 5000 })
    const row = panel.locator('dl > div').first()
    const label = (await row.locator('dt').textContent())?.trim()
    const value = (await row.locator('dd').textContent())?.trim()
    if (label !== 'Version') throw new Error(`the first row of the app block is "${label}", not "Version"`)
    if (value !== version) throw new Error(`the app block shows version "${value}", expected "${version}"`)
  })

  // ---- the easy heart rate: a versioned setting --------------------------------
  // values apart from the stored one, so a value read again cannot be mistaken for another
  const easyHr = (step) => (givenEasyHr ?? 140) + 2 * step
  const settingsLog = async (method) =>
    (await mockLog()).filter((e) => e.method === method && e.path === '/training_status/settings')

  async function easyHrForm() {
    await page.goto(`${BASE}/index.html#/training-status/settings`)
    const input = page.locator(shownOnly('#easy-hr #training-status-easy-hr'))
    await input.waitFor({ timeout: 10_000 })
    await input.scrollIntoViewIfNeeded()
    const form = page.locator(shownOnly('#easy-hr form'))
    const note = form.locator('p').last()
    const button = form.getByRole('button', { name: 'Enregistrer' })
    const save = async (hr) => {
      // typed before the setting is read, the value would be replaced by the one read
      const ready = Date.now()
      while (!(await button.isEnabled())) {
        if (Date.now() - ready > 8000) throw new Error('the save button stayed disabled')
        await sleep(100)
      }
      await input.fill(String(hr))
      const answered = page.waitForResponse(
        (r) => r.request().method() === 'PUT' && r.url().endsWith('/training_status/settings'),
        { timeout: 8000 },
      )
      await button.click()
      const response = await answered
      await sleep(500)
      const sent = (await settingsLog('PUT')).at(-1)
      if (JSON.parse(sent?.body || '{}').easy_hr !== hr) throw new Error(`typed ${hr}, sent ${sent?.body}`)
      return { response, ifMatch: sent?.headers?.['if-match'] ?? 'none', note: await note.innerText() }
    }
    const conflictShows = async (other) => {
      const started = Date.now()
      for (;;) {
        const [shown, said] = [await input.inputValue(), await note.innerText()]
        if (shown === String(other) && said.includes('modifié ailleurs')) return
        if (Date.now() - started > 8000) {
          throw new Error(`after the conflict the field shows ${shown || 'nothing'} (other device: ${other}), note: "${said}"`)
        }
        await sleep(300)
      }
    }
    return { input, button, save, conflictShows }
  }

  await check('settings page: the easy heart rate is saved twice, then a conflict shows the value read again', async () => {
    const { save, conflictShows } = await easyHrForm()
    const one = await save(easyHr(1))
    if (one.response.status() !== 200) {
      throw new Error(`first save answered ${one.response.status()} (If-Match ${one.ifMatch}), note: "${one.note}"`)
    }
    const { version } = await one.response.json()
    const two = await save(easyHr(2))
    if (two.response.status() !== 200 || two.ifMatch !== `"${version}"`) {
      throw new Error(
        `second save answered ${two.response.status()} with If-Match ${two.ifMatch}, not the "${version}" the first returned`,
      )
    }

    await fetch(`${BASE}/__mock/advance?key=settings`, { method: 'POST', body: JSON.stringify({ easy_hr: easyHr(3) }) })
    const three = await save(easyHr(4))
    if (three.response.status() !== 412) throw new Error(`a save after another device's answered ${three.response.status()}`)
    await conflictShows(easyHr(3))
    await shot('05i-settings-easy-hr-conflict')
  })

  await check('settings page: a conflict as the first save after a fresh read is read again from the server', async () => {
    // the phone's copy must be older than 20 s for the reopened page to ask the server again
    const last = Math.max(0, ...(await settingsLog('GET')).map((e) => e.at))
    await sleep(Math.max(0, last + 21_000 - Date.now()))
    const reopened = Date.now()
    await page.reload()
    const { save, conflictShows } = await easyHrForm()
    const asked = Date.now()
    while (!(await settingsLog('GET')).some((e) => e.at > reopened)) {
      if (Date.now() - asked > 8000) throw new Error('the reopened page did not ask the server for the setting')
      await sleep(200)
    }
    await sleep(500)

    await fetch(`${BASE}/__mock/advance?key=settings`, { method: 'POST', body: JSON.stringify({ easy_hr: easyHr(5) }) })
    const refused = await save(easyHr(6))
    if (refused.response.status() !== 412) throw new Error(`a save after another device's answered ${refused.response.status()}`)
    await conflictShows(easyHr(5))
    const again = await save(easyHr(7))
    if (again.response.status() !== 200) {
      throw new Error(`the save after the conflict answered ${again.response.status()} (If-Match ${again.ifMatch})`)
    }
  })

  // ---- the tabs, changed by a finger swiped across the page ---------------------------------
  const tabShown = async (tab, label) => {
    const started = Date.now()
    while (!page.url().includes(`#/training-status/${tab}`)) {
      if (Date.now() - started > 6000) throw new Error(`${label}: the address is ${page.url()}, not the ${tab} tab`)
      await sleep(200)
    }
  }
  // Where a swipe to the left starts: far enough from the edge to travel 200 px and stay clear of both bands.
  const swipeX = () => Math.round(page.viewportSize().width * 0.75)
  // A point on the page shown where a swipe may start, clear of the bars and of anything a finger already uses, the
  // page scrolled `down` pixels (as far as it goes).
  async function freePoint(label, down = 0) {
    await page.evaluate((y) => window.scrollTo(0, y), down)
    const point = await page.evaluate((x) => {
      for (let y = Math.round(window.innerHeight * 0.3); y < window.innerHeight * 0.75; y += 20) {
        const el = document.elementFromPoint(x, y)
        const taken = 'header, nav, figure, svg, input, textarea, select, button, a, [contenteditable], li'
        if (el?.closest('main') && !el.closest(taken)) return { x, y }
      }
      return null
    }, swipeX())
    if (!point) throw new Error(`${label}: no free point mid-screen`)
    return point
  }
  // One finger from `point`, `dx` pixels across, after checking it goes down on `expected`.
  async function swipeOn(point, dx, expected, label) {
    const hit = await page.evaluate(
      ({ x, y, selector }) => !!document.elementFromPoint(x, y)?.closest(selector),
      { ...point, selector: expected },
    )
    if (!hit) throw new Error(`${label}: the finger would not go down on ${expected}`)
    await gesture([{ from: [point.x, point.y], to: [point.x + dx, point.y] }])
  }
  // Every address the router writes in place of the current one, from now on.
  const recordReplaced = () =>
    page.evaluate(() => {
      const replace = history.replaceState.bind(history)
      window.__replaced = []
      history.replaceState = (state, unused, url) => {
        window.__replaced.push(String(url))
        return replace(state, unused, url)
      }
    })

  await check('tabs swipe: to the left Today gives way to the week, and one back leaves the tab', async () => {
    await page.goto(`${BASE}/index.html#/`)
    await page.locator('nav a[href="#/training-status"]').click()
    await tabShown('overview', 'the tab opened')
    await page.locator(shownOnly('main h2')).first().waitFor({ timeout: 15_000 })
    await sleep(800)
    await swipeOn(await freePoint('Today'), -200, 'main', 'Today')
    await tabShown('week', 'one swipe to the left')
    // what the phone's back button does on a page that is not a root
    await page.evaluate(() => window.history.back())
    const started = Date.now()
    while (page.url().includes('#/training-status')) {
      if (Date.now() - started > 5000) throw new Error(`one press of back leads to ${page.url()}`)
      await sleep(200)
    }
  })

  await check('tabs swipe: the page follows the finger, goes back when it lets go short, and the next tab slides in', async () => {
    await page.goto(`${BASE}/index.html#/training-status/overview`)
    await page.locator(shownOnly('main h2')).first().waitFor({ timeout: 15_000 })
    await sleep(800)
    const at = await freePoint('Today', 400)
    // scrolled down: the tab beside still shows its top
    const scrolled = await page.evaluate(() => window.scrollY)
    const shift = () => page.getByTestId('tab-band').evaluate((el) => getComputedStyle(el).transform)
    const besides = () => page.getByTestId('tab-peer').count()
    // Where the title of the tab beside is, against the screen below the pinned top bar.
    const besideTitle = () =>
      page.evaluate(() => {
        const title = document.querySelector('[data-testid="tab-peer"] h2')
        if (!title) return null
        const box = title.getBoundingClientRect()
        const bar = document.querySelector('header.sticky')?.getBoundingClientRect().bottom ?? 0
        return { left: box.left, right: box.right, top: box.top, bar, width: innerWidth, height: innerHeight }
      })
    const tall = () => page.evaluate(() => document.documentElement.scrollHeight)
    const height = await tall()
    const hidden = await page.evaluate(() => {
      const top = document.querySelector('[data-testid="tab-band"]').getBoundingClientRect().top
      const bar = document.querySelector('header.sticky')?.getBoundingClientRect().bottom ?? 0
      return top < bar
    })
    if (!hidden) throw new Error(`scrolled ${scrolled} px, the top of the page is not under the bar: nothing to align`)
    await touches('touchStart', [[at.x, at.y]])
    for (let k = 1; k <= 5; k += 1) {
      await touches('touchMove', [[at.x - 8 * k, at.y]])
      await sleep(16)
    }
    const during = await shift()
    const wide = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)
    // further, without lifting, then back short of a swipe
    for (let k = 1; k <= 10; k += 1) {
      await touches('touchMove', [[at.x - 40 - 16 * k, at.y]])
      await sleep(16)
    }
    const title = await besideTitle()
    const grown = (await tall()) !== height
    for (let k = 1; k <= 10; k += 1) {
      await touches('touchMove', [[at.x - 200 + 17 * k, at.y]])
      await sleep(16)
    }
    await touches('touchEnd', [])
    if (during !== 'matrix(1, 0, 0, 1, -40, 0)') throw new Error(`under the finger the page is drawn at ${during}, not 40 px left`)
    if (wide) throw new Error('the page under the finger widens the screen')
    if (!title) throw new Error('under the finger, no tab is drawn beside the page')
    if (title.right <= 0 || title.left >= title.width) throw new Error(`the title of the tab beside stays off the screen, from ${title.left} to ${title.right}`)
    if (title.top < title.bar - 1 || title.top >= title.height) throw new Error(`scrolled ${scrolled} px, the title of the tab beside is at ${title.top}, the bar ends at ${title.bar}`)
    if (grown) throw new Error('the tab beside makes the page taller')
    await sleep(400)
    if ((await shift()) !== 'none') throw new Error(`let go short, the page stays at ${await shift()}`)
    // Today has one tab beside it, which stays drawn and out of reach.
    if ((await besides()) !== 1) throw new Error(`let go short, ${await besides()} tabs are drawn beside Today, not the week alone`)
    if (!page.url().includes('#/training-status/overview')) throw new Error(`a short drag changed the tab: ${page.url()}`)
    await swipeOn(at, -200, 'main', 'Today')
    await tabShown('week', 'a swipe after the short drag')
    await sleep(400)
    if ((await shift()) !== 'none') throw new Error(`the week stays drawn at ${await shift()} once in`)
    const weeks = await page.locator('[data-testid="tab-band"] nav[aria-label="Semaines"]').count()
    if (weeks !== 1) throw new Error(`once in, the week is drawn ${weeks} times`)
    if ((await weekNav().count()) !== 1) throw new Error('once in, the week drawn is out of reach')
  })

  await check('tabs swipe: the tabs either side are drawn before the finger, and nothing is added under it until it lifts', async () => {
    await page.goto(`${BASE}/index.html#/training-status/load`)
    await page.locator(shownOnly('main h2')).first().waitFor({ timeout: 15_000 })
    const besides = () => page.getByTestId('tab-peer').count()
    const started = Date.now()
    while ((await besides()) !== 2) {
      if (Date.now() - started > 5000) throw new Error(`before the finger, ${await besides()} of the 2 tabs either side are drawn`)
      await sleep(200)
    }
    await sleep(500)
    // At rest the tabs beside show nothing, not even in the margin left for focus rings.
    for (const beside of await page.getByTestId('tab-peer').all()) {
      if (await beside.isVisible()) throw new Error('at rest, a tab drawn beside the load shows')
    }
    const at = await freePoint('the load')
    await page.evaluate(() => {
      const added = []
      const note = (records) => {
        for (const record of records) {
          for (const node of record.addedNodes) if (node.nodeType === Node.ELEMENT_NODE) added.push(node.tagName.toLowerCase())
        }
      }
      const observer = new MutationObserver(note)
      observer.observe(document.querySelector('[data-testid="tab-band"]'), { childList: true, subtree: true })
      window.__addedUnderFinger = () => {
        note(observer.takeRecords())
        observer.disconnect()
        return added
      }
    })
    await touches('touchStart', [[at.x, at.y]])
    for (let k = 1; k <= 10; k += 1) {
      await touches('touchMove', [[at.x - 20 * k, at.y]])
      await sleep(16)
    }
    const added = await page.evaluate(() => window.__addedUnderFinger())
    await touches('touchEnd', [])
    if (added.length) throw new Error(`under the finger, ${added.length} element(s) added to the page: ${added.slice(0, 6).join(', ')}`)
    await tabShown('predictions', 'the swipe on the load')
  })

  // The tabs either side are out of the flow and clipped to the tab shown: the document ends where the page does,
  // whichever of the three is the tallest.
  await check('tabs swipe: a tab between two taller tabs keeps the height of the page shown', async () => {
    const between = []
    for (const tab of ['week', 'load', 'predictions']) {
      await page.goto(`${BASE}/index.html#/training-status/${tab}`)
      await page.locator(shownOnly('main h2')).first().waitFor({ timeout: 15_000 })
      const started = Date.now()
      while ((await page.getByTestId('tab-peer').count()) !== 2) {
        if (Date.now() - started > 5000) throw new Error(`${tab}: the tabs either side are not drawn`)
        await sleep(200)
      }
      // Real heights move with every branch; the bound is CSS (`BESIDE`), which holds an added block like real content.
      await page.evaluate(() => {
        const extra = Math.round(document.querySelector('[data-testid="tab-open"]').getBoundingClientRect().height) + 600
        for (const peer of document.querySelectorAll('[data-testid="tab-peer"]')) {
          const block = document.createElement('div')
          block.dataset.test = 'taller-beside'
          block.style.height = `${extra}px`
          peer.firstElementChild.append(block)
        }
      })
      await sleep(800)
      await page.evaluate(() => window.scrollTo(0, 0))
      const m = await page.evaluate(() => {
        const bottom = (el) => el.getBoundingClientRect().bottom + scrollY
        const open = document.querySelector('[data-testid="tab-open"]')
        const besides = [...document.querySelectorAll('[data-testid="tab-peer"]')]
        const rest = [...document.body.querySelectorAll('*')].filter(
          (el) => !el.closest('[data-testid="tab-peer"]') && getComputedStyle(el).position !== 'fixed',
        )
        return {
          open: Math.round(open.getBoundingClientRect().height),
          openBottom: Math.round(bottom(open)),
          besides: besides.map((el) => ({
            bottom: Math.round(bottom(el)),
            content: Math.round(el.firstElementChild?.getBoundingClientRect().height ?? 0),
          })),
          lowest: Math.round(Math.max(innerHeight, ...rest.map(bottom))),
          document: document.documentElement.scrollHeight,
        }
      })
      console.log(`-- ${tab}: shown ${m.open} px, beside ${m.besides.map((b) => b.content).join(' and ')} px`)
      if (m.besides.every((b) => b.content > m.open + 100)) between.push(tab)
      const low = m.besides.find((b) => b.bottom > m.openBottom + 1)
      if (low) throw new Error(`${tab}: a tab beside ends at ${low.bottom}, below the page shown at ${m.openBottom}`)
      if (m.document > m.lowest + 2) throw new Error(`${tab}: the document is ${m.document} px tall, the page ends at ${m.lowest}`)
    }
    if (!between.length) throw new Error('no tab is shorter than both tabs beside it: nothing was measured')
  })

  await check('tabs swipe: a second swipe while the first still slides goes on from the tab it reached', async () => {
    await page.goto(`${BASE}/index.html#/training-status/overview`)
    await page.locator(shownOnly('main h2')).first().waitFor({ timeout: 15_000 })
    await sleep(800)
    const at = await freePoint('Today')
    const entries = await page.evaluate(() => history.length)
    const stroke = async () => {
      await touches('touchStart', [[at.x, at.y]])
      for (let k = 1; k <= 10; k += 1) {
        await touches('touchMove', [[at.x - 20 * k, at.y]])
        await sleep(16)
      }
      await touches('touchEnd', [])
    }
    await stroke()
    // within the 200 ms the band slides
    await stroke()
    await tabShown('planning', 'two swipes, the second before the first slide ended')
    const added = (await page.evaluate(() => history.length)) - entries
    if (added) throw new Error(`the two swipes added ${added} entries to the history`)
  })

  await check('tabs swipe: on the week, the list of days gives way to the planning without turning the week', async () => {
    try {
      await page.setViewportSize({ width: 390, height: 3000 })
      await page.goto(`${BASE}/index.html#/training-status/week`)
      await dayItems().first().waitFor({ timeout: 10_000 })
      await page.evaluate(() => window.scrollTo(0, 0))
      await recordReplaced()
      const day = await centre(dayItems().last(), 'the last day of the list')
      await swipeOn({ x: swipeX(), y: day.y }, -200, 'main section ol:not([inert] *) > li', 'the list')
      await tabShown('planning', 'a swipe on the list')
      const turned = (await page.evaluate(() => window.__replaced)).filter((url) => url.includes('week='))
      if (turned.length) throw new Error(`the week turned on the way: ${turned.join(', ')}`)
    } finally {
      await tallScreenDone()
    }
  })

  await check('tabs swipe: on the week, the chart of the seven days gives way to the planning without turning the week', async () => {
    await page.goto(`${BASE}/index.html#/training-status/week`)
    const chart = weekPager().locator('figure').first()
    await chart.waitFor({ timeout: 10_000 })
    await chart.scrollIntoViewIfNeeded()
    await recordReplaced()
    const at = await centre(chart, 'the chart of the seven days')
    await swipeOn({ x: swipeX(), y: at.y }, -200, 'figure', 'the chart')
    await tabShown('planning', 'a swipe on the chart')
    const turned = (await page.evaluate(() => window.__replaced)).filter((url) => url.includes('week='))
    if (turned.length) throw new Error(`the week turned on the way: ${turned.join(', ')}`)
  })

  await check('tabs swipe: on the week, the row of weeks gives way to Today without turning the week', async () => {
    await page.goto(`${BASE}/index.html#/training-status/week`)
    await weekNav().waitFor({ timeout: 10_000 })
    // at the top, the row is clear of the pinned bars
    await page.evaluate(() => window.scrollTo(0, 0))
    await recordReplaced()
    const box = await weekNav().boundingBox()
    // centred on the screen: a swipe to the right from `swipeX()` would leave it
    const at = { x: Math.round(page.viewportSize().width / 2 - 100), y: box.y + box.height / 2 }
    await swipeOn(at, 200, 'nav[aria-label="Semaines"]', 'the row of weeks')
    await tabShown('overview', 'a swipe on the row of weeks')
    const turned = (await page.evaluate(() => window.__replaced)).filter((url) => url.includes('week='))
    if (turned.length) throw new Error(`the week turned on the way: ${turned.join(', ')}`)
  })

  await check('tabs swipe: on the load, the chart keeps the tab and a swipe beside it does not', async () => {
    await page.goto(`${BASE}/index.html#/training-status/load`)
    const chart = page.locator(shownOnly('main div:has(> svg[role="img"])')).first()
    await chart.waitFor({ timeout: 10_000 })
    await chart.scrollIntoViewIfNeeded()
    const at = await centre(chart, 'the load chart')
    await swipeOn({ x: swipeX(), y: at.y }, -200, 'svg[role="img"]', 'the load chart')
    await sleep(500)
    if (!page.url().includes('#/training-status/load')) throw new Error(`a swipe on the chart changed the tab: ${page.url()}`)
    await swipeOn(await freePoint('the load'), -200, 'main', 'the load')
    await tabShown('predictions', 'a swipe beside the chart')
  })

  await check('tabs swipe: a session lifted then slid sideways does not change the tab, a quick swipe on it does', async () => {
    try {
      const { index } = await weekWithRun()
      const row = () => dayItems().nth(index).locator(':scope > div').first()
      const from = await centre(row(), 'the run with a move menu', 0.7)
      const lifted = await drag(from, { x: from.x - 150, y: from.y + 4 }, { whileHeld: liftedRows })
      await sleep(1200)
      if (lifted !== 1) throw new Error(`${lifted} row(s) lifted while held, not 1`)
      if (!page.url().includes('#/training-status/week')) throw new Error(`the tab changed under the lifted run: ${page.url()}`)
      const again = await centre(row(), 'the run with a move menu')
      await swipeOn({ x: swipeX(), y: again.y }, -200, 'main section ol:not([inert] *) > li', 'the run')
      await tabShown('planning', 'a quick swipe on the run')
    } finally {
      await tallScreenDone()
    }
  })

  // ---- server away: connection refused ------------------------------------
  await check('offline (refused): home opens from the cache with the banner', async () => {
    await setMode('refuse')
    await page.goto(`${BASE}/index.html#/`)
    await page.reload()
    await text('Sortie du matin').waitFor({ timeout: 4000 })
    await page.getByTestId('offline-banner').waitFor({ timeout: 8000 })
    await shot('06-home-offline-light')
  })

  await check('offline: map previews and avatar come from the phone', async () => {
    await serverImagesShown('previews offline', '/thumbnail', 1)
    await serverImagesShown('avatar offline', '/photo', 1)
    await page.evaluate(() => document.querySelector('img[data-server-src*="/thumbnail"]')?.scrollIntoView({ block: 'center' }))
    await sleep(300)
    await shot('06b-home-previews-offline-light')
    await page.evaluate(() => window.scrollTo(0, 0))
  })

  await check('offline: an activity that was only prefetched opens', async () => {
    await text('Sortie longue').click()
    await page.waitForURL(/#\/activity\/0b7a0c1e-0000-4000-8000-000000000101/, { timeout: 5000 })
    await page.locator('canvas').first().waitFor({ timeout: 8000 })
    await sleep(800)
    await shot('07-activity-offline-light')
  })

  await check('offline: training status opens', async () => {
    await page.locator('nav a[href="#/training-status"]').click()
    await page.waitForURL(/#\/training-status\/overview/, { timeout: 5000 })
    await page.locator(shownOnly('main h2')).first().waitFor({ timeout: 8000 })
    await sleep(1200)
    await pageRendered('training status offline')
    await shot('08-training-offline-light')
    await page.evaluate(() => window.scrollTo(0, 760))
    await sleep(300)
    await shot('08b-training-offline-light-scrolled')
    await page.evaluate(() => window.scrollTo(0, 0))
  })

  // ---- server away: black hole (the real case off the LAN) -----------------
  await check('offline (no answer): home shows within 2 s, banner follows', async () => {
    await setMode('hang')
    await page.goto(`${BASE}/index.html#/`)
    await page.reload()
    await text('Sortie du matin').waitFor({ timeout: 2000 })
    await page.getByTestId('offline-banner').waitFor({ timeout: 9000 })
  })

  // ---- the day's fatigue rating: offline edit, replayed later ---------------------
  const fatigueWrites = async (since) =>
    (await mockLog()).filter((e) => e.method === 'PUT' && e.path.startsWith('/training_status/fatigue') && e.at >= since)
  const sentLine = (writes) =>
    writes
      .map((e) => `PUT ${e.path} ${e.body} If-Match ${e.headers?.['if-match'] ?? 'none'} -> ${e.status}`)
      .join('; ') || 'none'
  const serverRating = () => fetch(`${BASE}/__mock/record?key=${fatigueKey}`).then((r) => r.json())
  const advanceRating = (rating) =>
    fetch(`${BASE}/__mock/advance?key=${fatigueKey}`, { method: 'POST', body: JSON.stringify({ rating }) })
  // a rating other than the one given, so that a tap never clears the day
  const otherThan = (rating) => ((rating ?? 0) % 5) + 1

  async function fatigueCard({ offline }) {
    await page.goto(`${BASE}/index.html#/training-status/recovery`)
    // a recovery address kept from before opens the fitness page at the recovery section
    await page.waitForURL(/#\/training-status\/fitness#recovery$/, { timeout: 8000 })
    // reloaded, the app starts away from the server; online it keeps the reachability it has
    if (offline) await page.reload()
    const banner = page.getByTestId('offline-banner')
    await (offline ? banner.waitFor({ timeout: 9000 }) : banner.waitFor({ state: 'detached', timeout: 10_000 }))
    const buttons = page.locator('[data-test="fatigue-levels"] button')
    await buttons.first().waitFor({ timeout: 8000 })
    await buttons.first().scrollIntoViewIfNeeded()
    // the day's read answers from the phone or the server: a tap before it would go out at version 0
    await sleep(1000)
    const shown = async () => {
      const selected = await buttons.evaluateAll((all) => all.findIndex((b) => b.classList.contains('bg-primary')))
      return selected < 0 ? null : selected + 1
    }
    const tap = (rating) => buttons.nth(rating - 1).click()
    const save = async (rating) => {
      const answered = page.waitForResponse(
        (r) => r.request().method() === 'PUT' && r.url().includes('/training_status/fatigue'),
        { timeout: 8000 },
      )
      await tap(rating)
      const response = await answered
      await sleep(300)
      const sent = (await fatigueWrites(0)).at(-1)
      if (sent?.path !== fatiguePath || JSON.parse(sent.body || '{}').rating !== rating) {
        throw new Error(`tapped ${rating}, sent ${sentLine([sent].filter(Boolean))}`)
      }
      return { response, ifMatch: sent.headers?.['if-match'] ?? 'none' }
    }
    const shows = async (rating, what, alsoText) => {
      const started = Date.now()
      for (;;) {
        const said = alsoText ? await text(alsoText).count() : 1
        if ((await shown()) === rating && said > 0) return
        if (Date.now() - started > 8000) {
          throw new Error(`${what}: the card shows ${await shown()}, not ${rating}${said ? '' : `, no "${alsoText}"`}`)
        }
        await sleep(200)
      }
    }
    return { shown, tap, save, shows }
  }

  const pending = page.getByTestId('pending-count')
  async function replay() {
    await setMode('ok')
    await page.getByTestId('sync-button').click()
    await pending.waitFor({ state: 'detached', timeout: 10_000 })
  }
  // one red check must not leave the next one offline or with a queue
  async function settle() {
    await setMode('ok')
    if (await pending.count()) await replay().catch(() => {})
  }

  await check('offline: a rating given elsewhere and never shown here is changed at its version', async () => {
    try {
      const prefetched = (await mockLog()).some((e) => e.method === 'GET' && e.path === fatiguePath)
      if (!prefetched) throw new Error(`the day's rating was not prefetched (no GET ${fatiguePath})`)
      const { version } = await serverRating()
      await setMode('refuse')
      const card = await fatigueCard({ offline: true })
      await card.shows(2, 'offline, the rating given elsewhere')
      const started = Date.now()
      await card.tap(4)
      await pending.waitFor({ timeout: 5000 })
      await replay()
      const writes = await fatigueWrites(started)
      const [sent] = writes
      if (writes.length !== 1 || sent.path !== fatiguePath || sent.headers?.['if-match'] !== `"${version}"` || sent.status !== 200) {
        throw new Error(`expected one PUT ${fatiguePath} at If-Match "${version}" answered 200, saw ${sentLine(writes)}`)
      }
      await card.shows(4, 'after the replay')
      await sleep(1000)
    } finally {
      await settle()
    }
  })

  await check('offline edit is queued, then replayed when the server is back', async () => {
    const started = Date.now()
    await setMode('refuse')
    const before = (await mockLog()).filter((entry) => entry.method === 'PUT').length
    await page.goto(`${BASE}/index.html#/training-status/recovery`)
    await page.reload()
    await page.getByTestId('offline-banner').waitFor({ timeout: 9000 })
    const rating = page.locator('[data-test="fatigue-levels"] button').nth(2)
    await rating.waitFor({ timeout: 8000 })
    await rating.scrollIntoViewIfNeeded()
    await rating.click()
    await page.getByTestId('pending-count').waitFor({ timeout: 5000 })
    await page.evaluate(() => window.scrollTo(0, 0))
    await shot('09-pending-offline-light')
    if ((await mockLog()).filter((entry) => entry.method === 'PUT').length !== before) {
      throw new Error('the edit reached the server while offline')
    }
    await setMode('ok')
    await page.getByTestId('sync-button').click()
    await page.getByTestId('pending-count').waitFor({ state: 'detached', timeout: 10_000 })
    const puts = (await fatigueWrites(started)).filter((entry) => entry.path === fatiguePath)
    if (puts.length !== 1) {
      throw new Error(`expected 1 replayed PUT ${fatiguePath}, saw ${puts.length} (sent: ${sentLine(await fatigueWrites(started))})`)
    }
    await sleep(600)
    await shot('10-replayed-online-light')
  })

  await check('recovery page: two ratings in a row, then a conflict shows the message and the rating read again', async () => {
    try {
      const card = await fatigueCard({ offline: false })
      const first = otherThan(await card.shown())
      const one = await card.save(first)
      if (one.response.status() !== 200) {
        throw new Error(`the first rating answered ${one.response.status()} (If-Match ${one.ifMatch})`)
      }
      const { version } = await one.response.json()
      const two = await card.save(otherThan(first))
      if (two.response.status() !== 200 || two.ifMatch !== `"${version}"`) {
        throw new Error(`the second rating answered ${two.response.status()} with If-Match ${two.ifMatch}, not the "${version}" the first returned`)
      }

      const elsewhere = otherThan(otherThan(first))
      await advanceRating(elsewhere)
      const three = await card.save(otherThan(elsewhere))
      if (three.response.status() !== 412) throw new Error(`a rating after another device's answered ${three.response.status()}`)
      await card.shows(elsewhere, 'after the conflict', 'modifié ailleurs')
      await shot('10b-fatigue-conflict')
    } finally {
      await settle()
    }
  })

  await check('offline: two ratings of the day leave one write, replayed with the second at its version', async () => {
    try {
      const { version } = await serverRating()
      await setMode('refuse')
      const card = await fatigueCard({ offline: true })
      const first = otherThan(await card.shown())
      const second = otherThan(first)
      const started = Date.now()
      await card.tap(first)
      await pending.waitFor({ timeout: 5000 })
      await card.shows(first, 'offline, the first rating')
      const one = await pending.innerText()
      if (one !== '1 modification en attente') throw new Error(`one rating left "${one}"`)
      await card.tap(second)
      await card.shows(second, 'offline, the second rating')
      const waiting = await pending.innerText()
      if (waiting !== '1 modification en attente') throw new Error(`two ratings of the day left "${waiting}"`)
      await replay()
      const writes = await fatigueWrites(started)
      const [sent] = writes
      if (
        writes.length !== 1 ||
        JSON.parse(sent.body).rating !== second ||
        sent.headers?.['if-match'] !== `"${version}"` ||
        sent.status !== 200
      ) {
        throw new Error(`expected one PUT of ${second} at If-Match "${version}" answered 200, saw ${sentLine(writes)}`)
      }
    } finally {
      await settle()
    }
  })

  await check('offline: a rating changed elsewhere meanwhile is refused at the replay, the server one shows', async () => {
    try {
      await setMode('refuse')
      const card = await fatigueCard({ offline: true })
      const mine = otherThan(await card.shown())
      const started = Date.now()
      await card.tap(mine)
      await pending.waitFor({ timeout: 5000 })
      const elsewhere = otherThan(mine)
      await advanceRating(elsewhere)
      await replay()
      const writes = await fatigueWrites(started)
      if (writes.length !== 1 || writes[0].status !== 412) {
        throw new Error(`expected one PUT refused with 412, saw ${sentLine(writes)}`)
      }
      await card.shows(elsewhere, 'after the refused replay', 'abandonnée')
      await shot('10c-fatigue-dropped')
    } finally {
      await settle()
    }
  })

  await check('offline: changing the race needs the server, nothing is queued nor sent on return', async () => {
    const started = Date.now()
    try {
      // A write online does not store its answer in the phone's cache, and the epoch that makes the next read
      // ask the server again is lost when the app restarts: offline, the card would then show the race as read
      // before the save. Known defect, not wanted; the race is read once from the server so that this check tests
      // the refusal alone. That read goes out only once the app's copy (30 s from the save) and the phone's (20 s from
      // the last read) are both stale, which no earlier check guarantees.
      const card = page.locator('#race')
      const change = card.getByRole('button', { name: 'Modifier' })
      const goalSeen = (await mockLog()).filter((e) => e.path === '/training_status/goal').map((e) => e.at)
      await sleep(Math.max(0, Math.max(0, ...goalSeen) + 31_000 - Date.now()))
      const read = page.waitForResponse(
        (r) => r.request().method() === 'GET' && r.url().endsWith('/training_status/goal'),
        { timeout: 10_000 },
      )
      await page.goto(`${BASE}/index.html#/training-status/settings`)
      await page.reload()
      try {
        await read
      } catch {
        throw new Error('the settings did not read the race from the server before going offline')
      }
      await change.waitFor({ timeout: 10_000 })
      await setMode('refuse')
      await page.reload()
      await page.getByTestId('offline-banner').waitFor({ timeout: 9000 })
      try {
        await change.click({ timeout: 8000 })
      } catch {
        const shown = (await card.innerText().catch(() => 'no race card')).replace(/\s+/g, ' ').slice(0, 200)
        throw new Error(`offline the race card offers no enabled "Modifier": ${shown}`)
      }
      await card.locator('#training-status-race-kind').selectOption('10k')
      await card.locator('button[type=submit]').click()
      const refusal = text('nécessite le serveur')
      const tapped = Date.now()
      while (!(await refusal.count()) && !(await pending.count()) && Date.now() - tapped < 10_000) await sleep(200)
      const refused = (await refusal.count()) > 0
      const queued = (await pending.count()) > 0
      await shot('10d-goal-offline-refused')
      // the refused entry must not have replaced the saved race on the phone
      const cancel = card.getByRole('button', { name: 'Annuler' })
      if (await cancel.count()) await cancel.click()
      const looked = Date.now()
      let shown = ''
      let kept = false
      while (!kept && Date.now() - looked < 5000) {
        shown = (await card.innerText()).replace(/\s+/g, ' ')
        kept = shown.includes('Semi du') && !shown.includes('10 km du')
        if (!kept) await sleep(200)
      }
      await setMode('ok')
      await page.getByTestId('sync-button').click()
      await (queued ? pending.waitFor({ state: 'detached', timeout: 10_000 }).catch(() => {}) : sleep(3000))
      const writes = await goalWrites(started)
      if (!refused || queued || !kept || writes.length) {
        throw new Error(
          `offline: "needs the server" ${refused ? 'shown' : 'not shown'}, ${queued ? 'queued' : 'not queued'}, ` +
            `card ${kept ? 'keeps the saved half' : `shows "${shown.slice(0, 160)}"`}; ` +
            `back online: ${writes.length} PUT /training_status/goal (${writes.map((e) => `${e.body} -> ${e.status}`).join('; ') || 'none'})`,
        )
      }
    } finally {
      await settle()
    }
  })

  await check('offline: the week and a strength page open from the cache, a switch of "Mon renfo" needs the server', async () => {
    try {
      await setMode('refuse')
      await page.goto(`${BASE}/index.html#/training-status/week`)
      await page.reload()
      await page.getByTestId('offline-banner').waitFor({ timeout: 9000 })
      await twoStrengthRows('offline week')
      await page.goto(`${BASE}/index.html#/training-status/strength/b`)
      await strengthPageShown('offline strength page')
      await page.goto(`${BASE}/index.html#/training-status/settings`)
      const card = renfoCard()
      await card.getByText('Kettlebell', { exact: true }).waitFor({ timeout: 8000 })
      await card.scrollIntoViewIfNeeded()
      const box = card.getByRole('switch', { name: 'Kettlebell', exact: true })
      const was = await box.isChecked()
      const needs = text('nécessite le serveur')
      // a message still shown from before would pass for this one
      await needs.waitFor({ state: 'detached', timeout: 10_000 })
      const started = Date.now()
      await card.getByText('Kettlebell', { exact: true }).click()
      try {
        await needs.waitFor({ timeout: 8000 })
      } catch {
        const waiting = (await pending.count()) ? await pending.innerText() : 'nothing'
        throw new Error(`no "needs the server" message after a switch offline (waiting: ${waiting})`)
      }
      await sleep(500)
      if (await pending.count()) throw new Error(`the switch left a write waiting: "${await pending.innerText()}"`)
      if ((await box.isChecked()) !== was) throw new Error(`the switch stayed ${was ? 'off' : 'on'} as tapped, not as the server has it`)
      if (await box.isDisabled()) throw new Error('the switch stayed disabled after the refusal')
      await card.screenshot({ path: `${SHOTS}09b-strength-settings-offline.png` })
      await setMode('ok')
      await page.reload()
      await page.getByTestId('offline-banner').waitFor({ state: 'detached', timeout: 10_000 })
      await sleep(1000)
      const puts = await strengthPuts(started)
      if (puts.length) throw new Error(`the refused switch reached the server later: ${putLine(puts)}`)
    } finally {
      await settle()
    }
  })

  await check('settings page: the state of mind is saved at its version and holds after a reload', async () => {
    await page.goto(`${BASE}/index.html#/training-status/settings`)
    await intentShows('Entretien', 'before the choice')
    const { version } = await fetch(`${BASE}/__mock/record?key=intent`).then((r) => r.json())
    const sent = await chooseIntent('Performance')
    if (sent.status !== 200 || sent.count !== 1 || sent.ifMatch !== `"${version}"` || sent.intent !== 'performance') {
      throw new Error(
        `expected one PUT of performance at If-Match "${version}" answered 200, saw ${sent.count} ` +
          `(last: ${sent.intent} at If-Match ${sent.ifMatch} -> ${sent.status})`,
      )
    }
    await intentShows('Performance', 'after the choice')
    // the phone's copy must be older than 20 s for the reloaded page to ask the server again
    const last = Math.max(0, ...(await intentLog('GET')).map((e) => e.at))
    await sleep(Math.max(0, last + 21_000 - Date.now()))
    const reloaded = Date.now()
    await page.reload()
    await intentShows('Performance', 'after a reload')
    if (!(await intentLog('GET', reloaded)).length) throw new Error('the reloaded page did not ask the server')
    await noSideScroll('settings with the state of mind')
    await shot('10e-week-intent-saved')
  })

  await check('declared level: the settings card is read, then a 10 km and a VMA are saved at its version, then cleared', async () => {
    const levelPuts = async (since) =>
      (await mockLog()).filter((e) => e.method === 'PUT' && e.path === '/training_status/declared-level' && e.at >= since)
    const now = new Date()
    const ago = (days) => {
      const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() - days)
      return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
    }
    await page.goto(`${BASE}/index.html#/training-status/settings`)
    const card = page.locator(shownOnly('#level'))
    await card.locator('#training-status-level-race-kind').waitFor({ timeout: 10_000 })
    await card.getByText('Mon niveau', { exact: true }).waitFor({ timeout: 5000 })
    const { version } = await mockRecord('declared-level')
    const started = Date.now()
    await card.locator('#training-status-level-race-kind').selectOption('10k')
    await card.locator('#training-status-level-race-time').fill('45:00')
    await card.locator('#training-status-level-race-day').fill(ago(60))
    await card.locator('#training-status-level-vma').fill('16,5')
    await card.locator('#training-status-level-vma-day').fill(ago(30))
    const saved = page.waitForResponse(
      (r) => r.request().method() === 'PUT' && r.url().endsWith('/training_status/declared-level'),
      { timeout: 8000 },
    )
    await card.getByRole('button', { name: 'Enregistrer' }).click()
    const answer = await saved
    const wanted = { race_kind: '10k', race_seconds: 2700, race_day: ago(60), vma_kmh: 16.5, vma_day: ago(30) }
    const puts = await levelPuts(started)
    const sent = puts.at(-1)
    if (answer.status() !== 200 || puts.length !== 1 || sent.headers['if-match'] !== `"${version}"` || sent.body !== JSON.stringify(wanted)) {
      throw new Error(`expected one PUT of ${JSON.stringify(wanted)} at If-Match "${version}" answered 200, saw ${puts.length}: ${sent?.body} at ${sent?.headers?.['if-match']} -> ${answer.status()}`)
    }
    await card.getByText(/10 km en 45:00 le /).waitFor({ timeout: 8000 })
    await card.getByText(/VMA 16,5.km\/h le /).waitFor({ timeout: 8000 })
    await noSideScroll('settings with the level')
    await card.screenshot({ path: `${SHOTS}10g-declared-level.png` })
    const clearing = Date.now()
    await card.getByRole('button', { name: 'Effacer' }).click()
    await card.locator('#training-status-level-race-kind').waitFor({ timeout: 8000 })
    const cleared = (await levelPuts(clearing)).at(-1)
    const none = { race_kind: null, race_seconds: null, race_day: null, vma_kmh: null, vma_day: null }
    if (!cleared || cleared.body !== JSON.stringify(none) || cleared.headers['if-match'] !== `"${version + 1}"`) {
      throw new Error(`"Effacer" sent ${cleared?.body ?? 'nothing'} at ${cleared?.headers?.['if-match']}`)
    }
  })

  await check('settings page: a state of mind changed elsewhere shows the message, then the one the server holds', async () => {
    await fetch(`${BASE}/__mock/advance?key=intent`, { method: 'POST', body: JSON.stringify({ intent: 'maintain' }) })
    const sent = await chooseIntent('Normal')
    if (sent.status !== 412) throw new Error(`a choice after another device's answered ${sent.status} (If-Match ${sent.ifMatch})`)
    await intentCard().getByText('modifié ailleurs').waitFor({ timeout: 8000 })
    await intentShows('Entretien', 'after the conflict')
    await shot('10f-week-intent-conflict')
  })

  await check('offline: choosing a state of mind needs the server, nothing is queued nor sent on return', async () => {
    const started = Date.now()
    try {
      await page.goto(`${BASE}/index.html#/training-status/settings`)
      await intentCard().waitFor({ timeout: 10_000 })
      await setMode('refuse')
      await page.reload()
      await page.getByTestId('offline-banner').waitFor({ timeout: 9000 })
      await intentShows('Entretien', 'offline, before the tap')
      await (await intentButton('Performance')).click()
      const refusal = text('nécessite le serveur')
      const tapped = Date.now()
      while (!(await refusal.count()) && !(await pending.count()) && Date.now() - tapped < 10_000) await sleep(200)
      const refused = (await refusal.count()) > 0
      const queued = (await pending.count()) > 0
      await sleep(500)
      const shown = await pressedIntent()
      await shot('10g-week-intent-offline-refused')
      await setMode('ok')
      await page.getByTestId('sync-button').click()
      await (queued ? pending.waitFor({ state: 'detached', timeout: 10_000 }).catch(() => {}) : sleep(3000))
      const writes = await intentLog('PUT', started)
      if (!refused || queued || shown !== 'Entretien' || writes.length) {
        throw new Error(
          `offline: "needs the server" ${refused ? 'shown' : 'not shown'}, ${queued ? 'queued' : 'not queued'}, ` +
            `"${shown}" pressed; back online: ${writes.length} PUT /training_status/intent ` +
            `(${writes.map((e) => `${e.body} -> ${e.status}`).join('; ') || 'none'})`,
        )
      }
    } finally {
      await settle()
    }
  })

  // ---- the quality to work on: one versioned record, written at once, never queued -------------
  const focusCard = () =>
    page.locator(shownOnly('[data-slot="card"]'), { has: page.getByRole('group', { name: 'Qualité à travailler' }) })
  const focusLog = async (method, since = 0) =>
    (await mockLog()).filter((e) => e.method === method && e.path === '/training_status/focus' && e.at >= since)
  const pressedFocus = async () =>
    (await focusCard().locator('button[aria-pressed="true"]').allInnerTexts()).join(', ') || 'none'
  const focusWeeks = () => focusCard().locator('#training-status-focus-weeks')

  async function focusShows(label, weeks, what) {
    const started = Date.now()
    for (;;) {
      if ((await focusCard().count()) && (await pressedFocus()) === label && (await focusWeeks().inputValue()) === weeks) return
      if (Date.now() - started > 8000) {
        const shown = (await focusCard().count())
          ? `"${await pressedFocus()}" pressed, "${await focusWeeks().inputValue()}" weeks`
          : 'no card'
        throw new Error(`${what}: the quality card shows ${shown}, not "${label}" for "${weeks}" weeks`)
      }
      await sleep(200)
    }
  }

  async function focusButton(name) {
    const button = focusCard().getByRole('button', { name, exact: true })
    await button.waitFor({ timeout: 8000 })
    await button.scrollIntoViewIfNeeded()
    return button
  }

  // presses a button of the card and returns the one PUT it sent, with the answer
  async function sendFocus(name) {
    const button = await focusButton(name)
    const ready = Date.now()
    while (!(await button.isEnabled())) {
      if (Date.now() - ready > 8000) throw new Error(`"${name}" stayed disabled`)
      await sleep(100)
    }
    const started = Date.now()
    const answered = page.waitForResponse(
      (r) => r.request().method() === 'PUT' && r.url().endsWith('/training_status/focus'),
      { timeout: 8000 },
    )
    await button.click()
    const response = await answered
    await sleep(300)
    const writes = await focusLog('PUT', started)
    const sent = writes.at(-1)
    return { status: response.status(), count: writes.length, ifMatch: sent?.headers?.['if-match'] ?? 'none', body: sent?.body }
  }

  await check('settings page: a quality is saved for its weeks at its version, then sent back to the cycle with two nulls', async () => {
    await page.goto(`${BASE}/index.html#/training-status/settings`)
    await focusShows('none', '', 'before the choice')
    const { version } = await mockRecord('focus')
    await (await focusButton('VMA')).click()
    await focusWeeks().fill('3')
    const saved = await sendFocus('Enregistrer')
    const wanted = JSON.stringify({ quality: 'vo2max', weeks: 3 })
    if (saved.status !== 200 || saved.count !== 1 || saved.ifMatch !== `"${version}"` || saved.body !== wanted) {
      throw new Error(`expected one PUT of ${wanted} at If-Match "${version}" answered 200, saw ${saved.count}: ${saved.body} at ${saved.ifMatch} -> ${saved.status}`)
    }
    await focusShows('VMA', '3', 'after the choice')
    await focusCard().getByText(/^Jusqu’au |^Jusqu'au /).waitFor({ timeout: 8000 })
    await noSideScroll('settings with a quality')
    await shot('10h-settings-focus-saved')
    const back = await sendFocus('Revenir au cycle')
    const none = JSON.stringify({ quality: null, weeks: null })
    if (back.status !== 200 || back.count !== 1 || back.ifMatch !== `"${version + 1}"` || back.body !== none) {
      throw new Error(`"Revenir au cycle" sent ${back.count}: ${back.body} at ${back.ifMatch} -> ${back.status}`)
    }
    await focusShows('none', '', 'back to the cycle')
    if (await focusCard().getByRole('button', { name: 'Revenir au cycle' }).count()) throw new Error('"Revenir au cycle" still shown once back to the cycle')
  })

  await check('offline: the quality chosen online shows, and saving one needs the server, nothing is queued nor sent on return', async () => {
    try {
      await page.goto(`${BASE}/index.html#/training-status/settings`)
      await focusShows('none', '', 'online, before the choice')
      await (await focusButton('Vitesse et côtes')).click()
      await focusWeeks().fill('2')
      const saved = await sendFocus('Enregistrer')
      if (saved.status !== 200) throw new Error(`the choice made online answered ${saved.status}`)
      await focusShows('Vitesse et côtes', '2', 'online, after the choice')
      // the offline copy is the last GET answer, not the PUT's: it must be older than 20 s for a reload to ask again
      const last = Math.max(0, ...(await focusLog('GET')).map((e) => e.at))
      await sleep(Math.max(0, last + 21_000 - Date.now()))
      const reloaded = Date.now()
      await page.reload()
      await focusShows('Vitesse et côtes', '2', 'online, after a reload')
      if (!(await focusLog('GET', reloaded)).length) throw new Error('the reloaded page did not ask the server')
      const online = Date.now()
      await setMode('refuse')
      await page.reload()
      await page.getByTestId('offline-banner').waitFor({ timeout: 9000 })
      await focusShows('Vitesse et côtes', '2', 'offline, the choice made online')
      await focusCard().getByText(/^Jusqu’au |^Jusqu'au /).waitFor({ timeout: 8000 })
      await (await focusButton('Seuil')).click()
      await focusWeeks().fill('5')
      await (await focusButton('Enregistrer')).click()
      const refusal = focusCard().getByText('Pas enregistré. Réessayez.')
      const tapped = Date.now()
      while (!(await refusal.count()) && !(await pending.count()) && Date.now() - tapped < 10_000) await sleep(200)
      const refused = (await refusal.count()) > 0
      const queued = (await pending.count()) > 0
      await shot('10i-settings-focus-offline-refused')
      await setMode('ok')
      await page.getByTestId('sync-button').click()
      await (queued ? pending.waitFor({ state: 'detached', timeout: 10_000 }).catch(() => {}) : sleep(3000))
      const writes = await focusLog('PUT', online)
      const { quality } = await mockRecord('focus')
      if (!refused || queued || writes.length || quality !== 'hills') {
        throw new Error(
          `offline: the card's error ${refused ? 'shown' : 'not shown'}, ${queued ? 'queued' : 'not queued'}; ` +
            `back online: ${writes.length} PUT /training_status/focus ` +
            `(${writes.map((e) => `${e.body} -> ${e.status}`).join('; ') || 'none'}), the server holds ${quality}`,
        )
      }
    } finally {
      await settle()
      await fetch(`${BASE}/__mock/advance?key=focus`, { method: 'POST', body: JSON.stringify({ quality: null, weeks: null }) })
    }
  })

  // ---- the invitation of a first visit: on Today while the level was never saved -------------
  const welcome = () => page.locator(shownOnly('[data-test="welcome"]'))
  const recoveryTile = () => page.locator(shownOnly('main a[href$="fitness#recovery"]'))
  const openSettings = () => welcome().getByRole('link', { name: 'Ouvrir les réglages', exact: true })
  const dismiss = () => welcome().getByRole('button', { name: 'Ne plus afficher', exact: true })
  const levelLog = async (method, since = 0) =>
    (await mockLog()).filter((e) => e.method === method && e.path === '/training_status/declared-level' && e.at >= since)
  const writesSince = async (since) => (await mockLog()).filter((e) => e.method !== 'GET' && e.at >= since)
  // the phone answers from a copy younger than 20 s without asking: let it age so a reload asks the server
  async function copyAged(path) {
    const reads = (await mockLog()).filter((e) => e.method === 'GET' && e.path === path)
    const last = Math.max(0, ...reads.map((e) => e.at))
    await sleep(Math.max(0, last + 21_000 - Date.now()))
  }
  const levelCopyAged = () => copyAged('/training_status/declared-level')

  await check('welcome: a level saved once shows nothing on Today', async () => {
    const { version } = await mockRecord('declared-level')
    if (version < 1) throw new Error(`the level starts at version ${version}, not saved once`)
    await page.goto(`${BASE}/index.html#/training-status/overview`)
    await recoveryTile().waitFor({ timeout: 10_000 })
    await sleep(1500)
    if (await welcome().count()) throw new Error(`the invitation is shown with the level at version ${version}`)
  })

  await check('welcome: a level never saved shows the invitation alone above Today, at 390 and 360 px and wide', async () => {
    try {
      await levelCopyAged()
      await fetch(`${BASE}/__mock/level-never-saved`)
      await page.goto(`${BASE}/index.html#/training-status/overview`)
      await page.reload()
      await welcome().waitFor({ timeout: 10_000 })
      await welcome().getByRole('heading', { name: 'Quelques réponses pour adapter le plan', exact: true }).waitFor({ timeout: 8000 })
      await welcome().getByText('Facultatif', { exact: true }).waitFor({ timeout: 5000 })
      await openSettings().waitFor({ timeout: 5000 })
      await dismiss().waitFor({ timeout: 5000 })
      const headings = await welcome().getByRole('heading').allInnerTexts()
      const fields = await welcome().locator('input, select, textarea, form').count()
      const buttons = await welcome().getByRole('button').count()
      if (headings.length !== 1 || fields || buttons !== 1) {
        throw new Error(`the invitation holds ${headings.length} headings (${headings.join(', ')}), ${fields} fields, ${buttons} buttons`)
      }
      await recoveryTile().waitFor({ timeout: 8000 })
      const [card, tile] = await Promise.all([welcome().boundingBox(), recoveryTile().boundingBox()])
      if (!(card.y + card.height <= tile.y)) throw new Error(`the verdict starts at ${tile.y}px, inside the invitation (${card.y} to ${card.y + card.height}px)`)
      for (const [tag, viewport] of [['390', { width: 390, height: 844 }], ['360', { width: 360, height: 760 }], ['wide', { width: 1280, height: 800 }]]) {
        await page.setViewportSize(viewport)
        await page.evaluate(() => window.scrollTo(0, 0))
        await sleep(400)
        await noSideScroll(`the invitation at ${tag}`)
        await shot(`30-welcome-${tag}`)
        await page.screenshot({ path: `${SHOTS}30-welcome-${tag}-full.png`, fullPage: true })
        await recoveryTile().scrollIntoViewIfNeeded()
        await sleep(300)
        await shot(`30-welcome-${tag}-verdict`)
      }
    } finally {
      await page.setViewportSize({ width: 390, height: 844 })
    }
  })

  await check('welcome: "Ouvrir les réglages" opens the settings, writes nothing, and the invitation is still on Today', async () => {
    const started = Date.now()
    await page.goto(`${BASE}/index.html#/training-status/overview`)
    await openSettings().click()
    await page.waitForURL(/#\/training-status\/settings$/, { timeout: 8000 })
    await page.locator(shownOnly('main')).getByRole('heading', { name: 'Mon niveau', exact: true }).waitFor({ timeout: 8000 })
    await shot('30-welcome-opened-settings')
    await page.goto(`${BASE}/index.html#/training-status/overview`)
    await welcome().waitFor({ timeout: 8000 })
    const writes = await writesSince(started)
    if (writes.length) throw new Error(`opening the settings wrote: ${writes.map((e) => `${e.method} ${e.path}`).join('; ')}`)
  })

  await check('welcome: an account with nothing analysed sees the invitation above the empty page, and the four cards in Settings', async () => {
    try {
      await fetch(`${BASE}/__mock/no-activity?on=1`)
      await copyAged('/training_status')
      await page.goto(`${BASE}/index.html#/training-status/overview`)
      await page.reload()
      // the tab beside is drawn too, `inert`, with its own empty page: only the leaf is filtered
      const empty = page.locator(shownOnly('[data-slot="empty-state"]')).getByText("Rien à analyser pour l'instant", { exact: true })
      await welcome().waitFor({ timeout: 10_000 })
      // the copy older than 20 s is shown at once and asked again behind: the empty page follows the answer
      await empty.waitFor({ timeout: 10_000 })
      const [card, below] = await Promise.all([welcome().boundingBox(), empty.boundingBox()])
      if (!(card.y + card.height <= below.y)) throw new Error(`the empty page starts at ${below.y}px, inside the invitation (${card.y} to ${card.y + card.height}px)`)
      await shot('30-welcome-no-activity')
      await openSettings().click()
      await page.waitForURL(/#\/training-status\/settings$/, { timeout: 8000 })
      for (const title of ['Votre course', 'Mon niveau', 'Ma semaine de course', 'Pouls maximal']) {
        await page.getByRole('heading', { name: title, exact: true }).and(page.locator(shownOnly('*'))).waitFor({ timeout: 8000 })
      }
      await shot('30-welcome-no-activity-settings')
    } finally {
      await fetch(`${BASE}/__mock/no-activity?on=0`)
      // the next checks read the verdict: the copy without one must be old enough to be asked again
      await copyAged('/training_status')
    }
  })

  await check('welcome: offline, "Ne plus afficher" is refused, the invitation stays and the verdict below still reads', async () => {
    const started = Date.now()
    try {
      await page.goto(`${BASE}/index.html#/training-status/overview`)
      await page.reload()
      await welcome().waitFor({ timeout: 10_000 })
      await recoveryTile().waitFor({ timeout: 8000 })
      await setMode('refuse')
      await page.reload()
      await page.getByTestId('offline-banner').waitFor({ timeout: 9000 })
      await welcome().waitFor({ timeout: 8000 })
      await dismiss().click()
      await welcome().locator(':scope > [role="alert"]').getByText('Pas enregistré. Réessayez.').waitFor({ timeout: 10_000 })
      await recoveryTile().scrollIntoViewIfNeeded()
      await recoveryTile().waitFor({ state: 'visible', timeout: 5000 })
      await shot('30-welcome-offline-refused')
      const puts = await levelLog('PUT', started)
      if (puts.length) throw new Error(`offline, ${puts.length} PUT reached the server`)
    } finally {
      await setMode('ok')
    }
  })

  await check('welcome: "Ne plus afficher" saves the level empty at version 0, and a reload shows it no more', async () => {
    const none = { race_kind: null, race_seconds: null, race_day: null, vma_kmh: null, vma_day: null }
    try {
      await page.reload()
      await welcome().waitFor({ timeout: 10_000 })
      const started = Date.now()
      // awaited together: a click that fails must not leave the wait for the answer rejecting unheard
      const [answer] = await Promise.all([
        page.waitForResponse(
          (r) => r.request().method() === 'PUT' && r.url().endsWith('/training_status/declared-level'),
          { timeout: 8000 },
        ),
        dismiss().click({ timeout: 8000 }),
      ])
      const puts = await levelLog('PUT', started)
      const sent = puts.at(-1)
      if (answer.status() !== 200 || puts.length !== 1 || sent.headers['if-match'] !== '"0"' || sent.body !== JSON.stringify(none)) {
        throw new Error(`expected one PUT of five nulls at If-Match "0" answered 200, saw ${puts.length}: ${sent?.body} at ${sent?.headers?.['if-match']} -> ${answer.status()}`)
      }
      await welcome().waitFor({ state: 'detached', timeout: 8000 })
      const writes = await writesSince(started)
      if (writes.length !== 1) throw new Error(`"Ne plus afficher" wrote ${writes.map((e) => `${e.method} ${e.path}`).join('; ')}`)
      // the phone's copy is the read from before the write until it is asked again (findings: appli-cache-lecture-apres-ecriture)
      await levelCopyAged()
      await page.reload()
      await recoveryTile().waitFor({ timeout: 10_000 })
      // a copy older than 20 s is shown at once and asked again behind: judge once that answer is in
      await sleep(3000)
      if (await welcome().count()) throw new Error('the invitation came back after the reload')
    } finally {
      const { version } = await mockRecord('declared-level')
      if (version === 0) await fetch(`${BASE}/__mock/advance?key=declared-level`, { method: 'POST', body: '{}' })
    }
  })

  // ---- dark theme and narrow screen -------------------------------------------
  await check('dark theme follows the system', async () => {
    await page.emulateMedia({ colorScheme: 'dark' })
    await page.goto(`${BASE}/index.html#/`)
    await page.reload()
    await text('Sortie du matin').waitFor({ timeout: 8000 })
    await sleep(800)
    await shot('11-home-online-dark')
    await page.locator('nav a[href="#/training-status"]').click()
    await page.locator(shownOnly('main h2')).first().waitFor({ timeout: 8000 })
    await sleep(1500)
    await pageRendered('training status dark')
    await shot('12-training-online-dark')
    await setMode('refuse')
    await page.goto(`${BASE}/index.html#/activity/0b7a0c1e-0000-4000-8000-000000000102`)
    await page.reload()
    await page.getByTestId('offline-banner').waitFor({ timeout: 9000 })
    await page.locator('canvas').first().waitFor({ timeout: 8000 })
    await sleep(800)
    await shot('13-activity-offline-dark')
    await page.locator('nav a[href="#/menu"]').click()
    await page.getByTestId('app-panel').waitFor({ timeout: 5000 })
    await page.getByTestId('app-panel').scrollIntoViewIfNeeded()
    await shot('14-menu-offline-dark')
    await setMode('ok')
  })

  await check('dark theme: the race on the Today card, the week and the settings', async () => {
    await page.goto(`${BASE}/index.html#/training-status/overview`)
    await page.reload()
    await page.getByRole('link', { name: goalLine }).waitFor({ timeout: 10_000 })
    await sleep(800)
    await shot('12b-today-goal-dark')
    await page.goto(`${BASE}/index.html#/training-status/week`)
    await text(goalLine).waitFor({ timeout: 10_000 })
    await sleep(300)
    await shot('12c-week-goal-dark')
    await page.goto(`${BASE}/index.html#/training-status/settings`)
    await page.locator('#race').scrollIntoViewIfNeeded()
    await sleep(300)
    await shot('12d-settings-goal-dark')
  })

  await check('no sideways scroll at 360 px', async () => {
    await page.setViewportSize({ width: 360, height: 760 })
    const week = '#/training-status/week'
    const settings = '#/training-status/settings'
    // the mock does not analyse one activity: its training status page is only seen in its error state
    const trainingPages = ['overview', 'load', 'fitness', 'data', 'activity/0b7a0c1e-0000-4000-8000-000000000103']
    for (const route of ['#/', '#/activity/0b7a0c1e-0000-4000-8000-000000000103', ...trainingPages.map((p) => `#/training-status/${p}`), week, settings, '#/health/dashboard', '#/gears', '#/menu']) {
      await page.goto(`${BASE}/index.html${route}`)
      await sleep(1200)
      await pageRendered(route)
      if (route === week) await page.locator('main header').getByRole('link', { name: 'Réglages', exact: true }).waitFor({ timeout: 8000 })
      // the settings are checked with the state of mind card on screen
      if (route === settings) {
        await intentCard().scrollIntoViewIfNeeded({ timeout: 8000 })
        await shot('15a-settings-intent-360-dark')
      }
      await noSideScroll(route)
      if (route.endsWith('/fitness')) {
        await page.screenshot({ path: `${SHOTS}15-${route.split('/').at(-1)}-360-dark.png`, fullPage: true })
      }
    }
    await shot('15-menu-360-dark')
  })

  await check('training status tabs at 360 px: six on one row, no word cut', async () => {
    await page.setViewportSize({ width: 360, height: 760 })
    await tabsFit(tabLabels('fr'), 'tabs 360 fr')
    await page.locator('main nav[aria-label]').first().screenshot({ path: `${SHOTS}20-tabs-360-fr.png` })
  })

  await check('Today at 360 px: the recovery tile opens fitness with the recovery title below the top bar', async () => {
    await page.setViewportSize({ width: 360, height: 760 })
    await page.goto(`${BASE}/index.html#/training-status/overview`)
    const tile = page.locator('main a[href$="fitness#recovery"]')
    await tile.waitFor({ timeout: 10_000 })
    await tile.click()
    await page.waitForURL(/fitness#recovery$/, { timeout: 10_000 })
    const title = page.locator('#recovery').locator('h2, h3').first()
    await title.waitFor({ timeout: 10_000 })
    const place = () =>
      page.evaluate(() => ({
        bar: Math.round(document.querySelector('header.sticky').getBoundingClientRect().bottom),
        title: Math.round(document.querySelector('#recovery').querySelector('h2, h3').getBoundingClientRect().top),
        scrolled: Math.round(window.scrollY),
        end: Math.round(document.documentElement.scrollHeight - window.innerHeight),
      }))
    await page.waitForFunction(() => window.scrollY > 0, null, { timeout: 3000 }).catch(async () => {
      throw new Error(`the page did not scroll to the section (title at ${(await place()).title}px)`)
    })
    // the jump is made once the route has resolved: wait for the page to stop moving
    let seen = await place()
    for (const started = Date.now(); Date.now() - started < 3000; ) {
      await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))))
      const now = await place()
      if (now.title === seen.title && now.scrolled === seen.scrolled) break
      seen = now
    }
    await shot('20d-fitness-recovery-360')
    if (seen.title < seen.bar) throw new Error(`the recovery title starts at ${seen.title}px, under the top bar ending at ${seen.bar}px`)
    // at the end of the page the title cannot come higher
    if (seen.title > seen.bar + 48 && seen.scrolled < seen.end - 1) throw new Error(`the recovery title starts at ${seen.title}px, far below the top bar ending at ${seen.bar}px`)
  })

  await check('strength at 360 px: week, strength page and "Mon renfo" without sideways scroll', async () => {
    await page.emulateMedia({ colorScheme: 'light' })
    await page.goto(`${BASE}/index.html#/training-status/week`)
    await twoStrengthRows('week 360')
    await noSideScroll('week 360')
    await strengthRow('b').scrollIntoViewIfNeeded()
    await shot('16-week-strength-360')
    await page.goto(`${BASE}/index.html#/training-status/settings`)
    const card = renfoCard()
    await card.getByText('Haltères', { exact: true }).waitFor({ timeout: 8000 })
    const inner = await card.evaluate((el) => ({ scroll: el.scrollWidth, client: el.clientWidth }))
    if (inner.scroll > inner.client) throw new Error(`"Mon renfo" is ${inner.scroll}px wide inside ${inner.client}px`)
    await card.screenshot({ path: `${SHOTS}17-strength-settings-360.png` })
    await page.goto(`${BASE}/index.html#/training-status/strength/b`)
    await strengthPageShown('strength page 360')
    await noSideScroll('strength page 360')
    await page.screenshot({ path: `${SHOTS}18-strength-page-360-full.png`, fullPage: true })
  })

  // the button sits under the heading: what the send says reads on the line under it, without scrolling
  await check('strength at 360 px: under the heading, the send reads under the button while running and once sent', async () => {
    const setStrengthB = (day) => fetch(`${BASE}/__mock/strength-b?day=${day}`).then((r) => r.text())
    const holdJob = (hold) => fetch(`${BASE}/__mock/workout-job?hold=${hold ? 1 : 0}`).then((r) => r.text())
    const watch = page.getByRole('button', { name: /Envoyer sur ma montre/ })
    // the neighbouring pages stay mounted, inert: only the page shown is read
    const geometry = (pattern) =>
      page.evaluate((source) => {
        const wanted = new RegExp(source)
        const shown = (selector) => [...document.querySelectorAll(`${selector}:not([inert] *)`)]
        // once the send is read back, the removal takes the place of the send
        const button = shown('button').find((b) => /Envoyer sur ma montre|Retirer de la montre/.test(b.textContent))
        const status = shown('[role="status"]').find((el) => wanted.test(el.textContent))
        const rect = (el) => (el ? { top: Math.round(el.getBoundingClientRect().top), bottom: Math.round(el.getBoundingClientRect().bottom) } : null)
        return {
          scrollY: Math.round(window.scrollY),
          barTop: Math.round(document.querySelector('header').getBoundingClientRect().bottom),
          // the sticky bottom bar; the training status pages also carry their own nav, first in the page
          navTop: Math.round(document.querySelector('nav.bottom-0').getBoundingClientRect().top),
          button: rect(button),
          status: rect(status),
          text: status?.textContent.trim().slice(0, 30) ?? null,
        }
      }, pattern.source)
    async function statusReads(pattern, label) {
      const started = Date.now()
      for (;;) {
        const seen = await geometry(pattern)
        if (seen.status) return seen
        if (Date.now() - started > 10_000) throw new Error(`no ${label} message after the tap: ${JSON.stringify(seen)}`)
        await sleep(100)
      }
    }
    try {
      await setStrengthB('today')
      await sleep(21_000)
      await page.goto(`${BASE}/index.html#/training-status/strength/b`)
      await page.reload()
      await strengthPageShown('strength page 360 today')
      await watch.waitFor({ timeout: 15_000 })
      await holdJob(true)
      const before = await geometry(/Envoyer sur ma montre/)
      if (!before.button || before.button.top < before.barTop || before.button.bottom > before.navTop) {
        throw new Error(`the button is not on screen under the heading: ${JSON.stringify(before)}`)
      }
      await watch.click({ timeout: 5000 })
      const running = await statusReads(/Envoi vers/, 'running')
      await shot('18b-strength-sending-360')
      await holdJob(false)
      const sent = await statusReads(/Séance envoyée/, 'sent')
      await shot('18c-strength-sent-360')
      const hidden = [running, sent].filter(
        (seen) =>
          seen.status.top < seen.button.bottom || seen.status.bottom > seen.navTop || seen.scrollY !== before.scrollY,
      )
      if (hidden.length) {
        throw new Error(`the message is not under the button, on screen, without scrolling: ${JSON.stringify({ before, running, sent })}`)
      }
    } finally {
      await holdJob(false)
      await setStrengthB('fixture')
    }
  })

  await check('week at 360 px: a past week and its row of weeks do not scroll sideways', async () => {
    await page.goto(`${BASE}/index.html#/training-status/week?week=${weekOf(-1)}`)
    await weekPager().getByText('Prévu :').first().waitFor({ timeout: 8000 })
    await weekNav().getByRole('button', { name: 'Revenir à cette semaine' }).waitFor({ timeout: 4000 })
    const row = await weekNav().evaluate((el) => ({
      scroll: el.scrollWidth,
      client: el.clientWidth,
      right: el.getBoundingClientRect().right,
      screen: window.innerWidth,
    }))
    if (row.scroll > row.client || row.right > row.screen) throw new Error(`the row of weeks overflows: ${JSON.stringify(row)}`)
    await noSideScroll('past week 360')
    await shot('20-week-past-360')
  })

  // On the bench's WebView 113 the composed rule computed `auto` while a recent Chromium computes it right,
  // so the text of what sets the value is pinned here. When a declaration is `!important`, only those decide.
  async function literalTouchAction(locator, what, expected) {
    const values = await locator.evaluate((el) => {
      const found = []
      const walk = (rules) => {
        for (const rule of rules) {
          if (rule.cssRules) walk(rule.cssRules)
          const value = rule.style?.getPropertyValue('touch-action')
          if (!value || !rule.selectorText) continue
          let matches = false
          try {
            matches = el.matches(rule.selectorText)
          } catch {}
          if (matches) found.push({ value: value.trim(), important: rule.style.getPropertyPriority('touch-action') === 'important' })
        }
      }
      for (const sheet of document.styleSheets) walk(sheet.cssRules)
      if (el.style.touchAction) {
        found.push({ value: el.style.touchAction.trim(), important: el.style.getPropertyPriority('touch-action') === 'important' })
      }
      const important = found.filter((f) => f.important)
      return (important.length ? important : found).map((f) => f.value)
    })
    if (values.length === 0) throw new Error(`no rule sets touch-action on ${what}`)
    if (values.some((v) => v.replace(/\s+/g, ' ') !== expected)) {
      throw new Error(`the touch-action rules of ${what} are ${JSON.stringify(values)}`)
    }
  }

  // What holds the page shown beside the tabs, where a swipe changes the tab.
  async function tabPage() {
    await page.goto(`${BASE}/index.html#/training-status/overview`)
    await page.locator(shownOnly('main h2')).first().waitFor({ timeout: 15_000 })
    const shown = page.locator('main aside + *')
    const count = await shown.count()
    if (count !== 1) throw new Error(`${count} elements beside the side column, not 1`)
    return shown
  }

  await check('tabs swipe: the browser keeps the vertical scroll and the pinch-zoom', async () => {
    const action = await (await tabPage()).evaluate((el) => getComputedStyle(el).touchAction)
    if (!/pan-y/.test(action) || !/pinch-zoom/.test(action)) throw new Error(`the page has touch-action "${action}"`)
  })

  await check('tabs swipe: its touch-action rule is literal, with no custom property', async () => {
    await literalTouchAction(await tabPage(), 'the page beside the tabs', 'pan-y pinch-zoom')
  })

  await check('tabs swipe: two fingers, one on the week and one on the title, change neither the tab nor the week', async () => {
    await page.goto(`${BASE}/index.html#/training-status/week`)
    await weekNav().waitFor({ timeout: 10_000 })
    await page.evaluate(() => window.scrollTo(0, 0))
    const row = await weekNav().boundingBox()
    const title = await page.locator(shownOnly('main h2')).first().boundingBox()
    const mid = page.viewportSize().width / 2
    const y = row.y + row.height / 2
    const ty = title.y + title.height / 2
    if (ty >= row.y) throw new Error('the page title is not above the week')
    try {
      // the first finger crosses the week as a swipe would; the second, on the title, moves away from it
      await gesture([
        { from: [mid + 80, y], to: [mid - 80, y] },
        { from: [mid, ty], to: [mid + 60, Math.max(ty - 40, 5)] },
      ])
      await sleep(500)
      if (page.url().includes('week=')) throw new Error(`a pinch turned the week: ${page.url()}`)
      if (!page.url().includes('#/training-status/week')) throw new Error(`a pinch changed the tab: ${page.url()}`)
    } finally {
      // a pinch may leave the page zoomed
      await page.reload()
    }
  })

  // ---- a metric chart of an activity under a finger: the page scrolls, the chart zooms and pans ----
  const CHART_ACTIVITY = '0b7a0c1e-0000-4000-8000-000000000103'
  const activityChart = () => page.locator('main .h-56 > canvas').first()
  const resetZoom = () => page.getByRole('button', { name: 'Réinitialiser le zoom', exact: true })
  const scrollY = () => page.evaluate(() => Math.round(window.scrollY))
  const chartFigures = () => page.locator('main dl').allInnerTexts().then((all) => all.join(' | '))

  async function chartInView(label, activity = CHART_ACTIVITY) {
    await page.goto(`${BASE}/index.html#/activity/${activity}`)
    await page.reload()
    await activityChart().waitFor({ timeout: 15_000 })
    await sleep(800)
    // the pinch of an earlier check survives the reloads, and a zoomed page puts the fingers beside the chart
    await cdp.send('Emulation.setPageScaleFactor', { pageScaleFactor: 1 })
    return centreChart(label)
  }

  async function centreChart(label) {
    await activityChart().evaluate((el) => el.scrollIntoView({ block: 'center' }))
    await sleep(300)
    const box = await activityChart().boundingBox()
    const centre = { x: Math.round(box.x + box.width / 2), y: Math.round(box.y + box.height / 2), width: box.width, height: box.height }
    const hit = await activityChart().evaluate((el, { x, y }) => {
      const found = document.elementFromPoint(x, y)
      return found === el ? null : `${found?.tagName} "${found?.className}" (page scale ${window.visualViewport?.scale})`
    }, centre)
    if (hit) throw new Error(`${label}: the middle of the chart is ${hit}, not its canvas`)
    const room = await page.evaluate(() => document.scrollingElement.scrollHeight - window.innerHeight - window.scrollY)
    if (room < 200) throw new Error(`${label}: only ${room} px of page left to scroll below the chart`)
    return centre
  }

  async function pinchChart(c, label) {
    const reach = Math.min(110, c.width / 2 - 10)
    await gesture([
      { from: [c.x - 20, c.y], to: [c.x - reach, c.y] },
      { from: [c.x + 20, c.y], to: [c.x + reach, c.y] },
    ])
    await resetZoom().waitFor({ timeout: 4000 }).catch(async () => {
      const scale = await page.evaluate(() => window.visualViewport?.scale)
      const inline = await activityChart().evaluate((el) => el.style.touchAction)
      throw new Error(`${label}: two fingers did not zoom the chart (page scale ${scale}, inline touch-action "${inline}")`)
    })
  }

  await check('activity chart: one finger moved up from a chart scrolls the page', async () => {
    try {
      const c = await chartInView('one finger up')
      const before = await scrollY()
      await gesture([{ from: [c.x, c.y + 90], to: [c.x, c.y - 90] }])
      const after = await scrollY()
      if (after - before < 50) throw new Error(`scrollY went from ${before} to ${after}`)
    } finally {
      await page.reload()
    }
  })

  await check('activity chart: the canvas leaves the vertical scroll to the browser, by a literal rule', async () => {
    await chartInView('touch-action')
    const style = await activityChart().evaluate((el) => ({ computed: getComputedStyle(el).touchAction, inline: el.style.touchAction }))
    if (style.computed !== 'pan-y') throw new Error(`the chart has touch-action "${style.computed}" (inline "${style.inline}")`)
    await literalTouchAction(activityChart(), 'an activity chart', 'pan-y')
  })

  await check('activity chart: two fingers moving apart zoom the chart, not the page', async () => {
    try {
      const c = await chartInView('pinch')
      await pinchChart(c, 'pinch')
      const scale = await page.evaluate(() => window.visualViewport?.scale)
      if (scale !== 1) throw new Error(`the page itself is zoomed to ${scale}`)
    } finally {
      await page.reload()
    }
  })

  await check('activity chart: zoomed, one finger across moves the window and not the page', async () => {
    try {
      const c = await chartInView('zoomed across')
      await pinchChart(c, 'setup')
      const figures = await chartFigures()
      const before = await scrollY()
      await gesture([{ from: [c.x + 80, c.y], to: [c.x - 80, c.y] }])
      const after = await scrollY()
      if (Math.abs(after - before) > 2) throw new Error(`the page scrolled from ${before} to ${after}`)
      if ((await chartFigures()) === figures) throw new Error(`the figures under the charts did not follow: ${figures}`)
      if (!(await resetZoom().isVisible())) throw new Error('the reset button left')
    } finally {
      await page.reload()
    }
  })

  await check('activity chart: zoomed, one finger up scrolls the page, and a finger across still moves the window', async () => {
    try {
      const c = await chartInView('zoomed up')
      await pinchChart(c, 'setup')
      const before = await scrollY()
      await gesture([{ from: [c.x, c.y + 90], to: [c.x, c.y - 90] }])
      const after = await scrollY()
      if (after - before < 50) throw new Error(`scrollY went from ${before} to ${after}`)
      if (!(await resetZoom().isVisible())) throw new Error('the reset button left after the scroll')
      const again = await centreChart('zoomed up, back on the chart')
      const figures = await chartFigures()
      await gesture([{ from: [again.x + 80, again.y], to: [again.x - 80, again.y] }])
      if ((await chartFigures()) === figures) throw new Error(`after the scroll, a finger across no longer moves the window: ${figures}`)
    } finally {
      await page.reload()
    }
  })

  // Activity 102 draws an hour sampled every second, with 20 s teeth on a slow wave (mock-server `streams`).
  const DENSE_ACTIVITY = '0b7a0c1e-0000-4000-8000-000000000102'
  // How often the drawn stroke turns, read from the pixels: the first opaque pixel from the top of each
  // column, away from the axis labels, and a turn only past 3 px so that anti-aliasing does not count.
  // Only the upper edge is read, and the upper edge of unsmoothed teeth packed into a pixel is smooth too:
  // this sees the detail a zoom brings back, not whether the whole view is smoothed.
  const strokeTurns = () =>
    activityChart().evaluate((el) => {
      const data = el.getContext('2d').getImageData(0, 0, el.width, el.height).data
      let turns = 0
      let direction = 0
      let extreme = null
      for (let px = Math.round(el.width * 0.2); px < Math.round(el.width * 0.95); px += 1) {
        let py = 0
        while (py < el.height && data[(py * el.width + px) * 4 + 3] < 200) py += 1
        if (py >= el.height) continue
        if (extreme === null) {
          extreme = py
          continue
        }
        const move = py - extreme
        if (direction !== 0 && Math.sign(move) === direction) extreme = py
        else if (Math.abs(move) >= 3) {
          if (direction !== 0) turns += 1
          direction = Math.sign(move)
          extreme = py
        }
      }
      return turns
    })

  await check('activity chart: a zoom brings the detail back, and the reset the overall curve', async () => {
    try {
      const c = await chartInView('zoom detail', DENSE_ACTIVITY)
      const whole = await strokeTurns()
      await pinchChart(c, 'zoom detail')
      await sleep(500)
      const zoomed = await strokeTurns()
      await resetZoom().click()
      await resetZoom().waitFor({ state: 'hidden', timeout: 4000 })
      await sleep(500)
      const reset = await strokeTurns()
      const counts = `turns: whole ${whole}, zoomed ${zoomed}, after the reset ${reset}`
      if (zoomed < 3 * whole + 20) throw new Error(`the zoom did not bring the teeth back, ${counts}`)
      if (Math.abs(reset - whole) > 2) throw new Error(`the reset did not bring the overall curve back, ${counts}`)
    } finally {
      await page.reload()
    }
  })

  // The tooltip is only canvas pixels, shown for a touch within a pixel of a point: tap along the stroke.
  const chartImage = () => activityChart().evaluate((el) => el.toDataURL())
  async function tapUntilTooltip(label) {
    const targets = await activityChart().evaluate((el) => {
      const data = el.getContext('2d').getImageData(0, 0, el.width, el.height).data
      const box = el.getBoundingClientRect()
      const sx = box.width / el.width
      const sy = box.height / el.height
      const found = []
      for (const share of [0.3, 0.45, 0.6]) {
        const px = Math.round(el.width * share)
        let py = 0
        // the fill and the grid are translucent; the first opaque pixel from the top is the stroke
        while (py < el.height && data[(py * el.width + px) * 4 + 3] < 200) py += 1
        while (py < el.height && data[(py * el.width + px) * 4 + 3] >= 200) {
          found.push({ x: box.x + (px + 0.5) * sx, y: box.y + (py + 0.5) * sy })
          py += 1
        }
      }
      return found
    })
    if (targets.length === 0) throw new Error(`${label}: no curve found in the canvas`)
    for (const { x, y } of targets) {
      const before = await chartImage()
      await touches('touchStart', [[x, y]])
      await touches('touchEnd', [])
      await sleep(350)
      if ((await chartImage()) !== before) return
    }
    throw new Error(`${label}: none of ${targets.length} taps on the curve changed the chart`)
  }

  await check('activity chart: after a finger up from a chart scrolled the page, a tap on its curve shows the value', async () => {
    try {
      const c = await chartInView('tap after scroll')
      await tapUntilTooltip('fresh page (witness)')
      const before = await scrollY()
      // steps of 2 px, so that the chart's pan starts past its 10 px before the browser takes the scroll
      const from = [c.x, c.y + 90]
      for (let k = 0; k <= 90; k += 1) {
        await touches(k === 0 ? 'touchStart' : 'touchMove', [[from[0], from[1] - 2 * k]])
        await sleep(16)
      }
      await touches('touchEnd', [])
      await sleep(300)
      const after = await scrollY()
      if (after - before < 50) throw new Error(`scrollY went from ${before} to ${after}`)
      await centreChart('tap after scroll, back on the chart')
      await tapUntilTooltip('after the scroll')
    } finally {
      await page.reload()
    }
  })

  await check('during a pause, no week after this one', async () => {
    await setAhead('pause')
    try {
      // the phone shows its copy and asks again only once it is 20 s old
      await sleep(21_000)
      await page.goto(`${BASE}/index.html#/training-status/week`)
      await page.reload()
      const next = weekNav().getByRole('button', { name: 'Semaine suivante' })
      await next.waitFor({ timeout: 10_000 })
      const started = Date.now()
      while (!(await next.isDisabled())) {
        if (Date.now() - started > 15_000) throw new Error('"Semaine suivante" stays enabled during a pause')
        await sleep(300)
      }
    } finally {
      await setAhead('weeks')
    }
  })

  await check('fitness at 360 px: the two paces level, "/km" inside its tile', async () => {
    await page.goto(`${BASE}/index.html#/training-status/fitness`)
    const tiles = page.locator('[data-test="threshold"]')
    await tiles.nth(1).waitFor({ timeout: 10_000 })
    await page.evaluate(() => document.fonts.ready)
    // the narrowest banc runs WebView 113, which drops `subgrid` (Chrome 117+): measured as that engine lays out
    await page.evaluate(() => {
      const strip = (rules) => {
        for (const rule of rules) {
          for (const property of ['grid-template-rows', 'grid-template-columns']) {
            if (rule.style?.getPropertyValue(property).includes('subgrid')) rule.style.removeProperty(property)
          }
          if (rule.cssRules) strip(rule.cssRules)
        }
      }
      for (const sheet of document.styleSheets) strip(sheet.cssRules)
    })
    const boxes = await tiles.evaluateAll((all) =>
      all.map((tile) => {
        const style = getComputedStyle(tile)
        return {
          pace: Math.round(tile.querySelector('[data-test="pace"]').getBoundingClientRect().top),
          unit: Math.round(tile.querySelector('[data-test="unit"]').getBoundingClientRect().right),
          inner: Math.round(
            tile.getBoundingClientRect().right - parseFloat(style.paddingRight) - parseFloat(style.borderRightWidth),
          ),
        }
      }),
    )
    if (boxes.length !== 2) throw new Error(`${boxes.length} pace tiles, not 2`)
    const faults = []
    if (Math.abs(boxes[0].pace - boxes[1].pace) > 1) faults.push(`paces at top ${boxes[0].pace}px and ${boxes[1].pace}px`)
    boxes.forEach((box, i) => {
      if (box.unit > box.inner) faults.push(`tile ${i + 1}: "/km" ends at ${box.unit}px, its content box at ${box.inner}px`)
    })
    if (faults.length) throw new Error(faults.join('; '))
  })

  /** Serves the profile in `language`, opens `hash` once the app has taken it, then runs `body`. */
  async function inLanguage(language, hash, body) {
    let languageServed
    const served = new Promise((resolve) => (languageServed = resolve))
    const isProfile = (url) => url.pathname.endsWith('/api/v1/profile')
    const serve = async (route) => {
      const response = await route.fetch()
      await route.fulfill({ response, json: { ...(await response.json()), preferred_language: language } })
      languageServed(true)
    }
    await page.route(isProfile, serve)
    try {
      // the phone asks for the profile again only once its copy is 20 s old; an earlier check may have just renewed it
      await sleep(21_000)
      // the profile is shown from the phone's cache and revalidated behind: the language changes on the next start
      await page.goto(`${BASE}/index.html${hash}`)
      await page.reload()
      if (!(await Promise.race([served, sleep(10_000).then(() => false)]))) {
        throw new Error('the profile was not asked again')
      }
      await sleep(1000)
      await page.reload()
      await body()
    } finally {
      await page.unroute(isProfile, serve)
    }
  }

  // The app in `language` without the wait of `inLanguage`: with no stored profile, it reads it from the server at once.
  // Until the profile is served, the page keeps the `lang` of the last language or of its HTML.
  async function servedLanguage(language) {
    let languageServed
    const served = new Promise((resolve) => (languageServed = resolve))
    const isProfile = (url) => url.pathname.endsWith('/api/v1/profile')
    const serve = async (route) => {
      const response = await route.fetch()
      await route.fulfill({ response, json: { ...(await response.json()), preferred_language: language } })
      languageServed(true)
    }
    await page.route(isProfile, serve)
    try {
      await dropStoredAnswers(['/profile'])
      await page.reload()
      if (!(await Promise.race([served, sleep(10_000).then(() => false)]))) throw new Error(`${language}: the profile was not asked`)
      await page.waitForFunction((code) => document.documentElement.lang === code, language, { timeout: 10_000 }).catch(async () => {
        throw new Error(`the page is not in ${language} (lang "${await page.evaluate(() => document.documentElement.lang)}")`)
      })
    } finally {
      await page.unroute(isProfile, serve)
    }
  }

  const HELD_RUN = (() => {
    const fixture = process.env.TRAINING_STATUS_FIXTURE ?? ''
    const day = existsSync(fixture) ? JSON.parse(readFileSync(fixture, 'utf8')).suggestion?.day : null
    return day ? runOfDay(day) : null
  })()
  const HELD_PATH = `/training_status/activities/${HELD_RUN}`
  const heldCard = () => page.locator(shownOnly('[data-test="held-session"]'))
  const mainText = async () => (await page.locator('main').innerText().catch(() => '')).replace(/\s+/g, ' ').slice(0, 200)

  async function heldSessionFits(label, hrHeader) {
    await page.setViewportSize({ width: 360, height: 760 })
    await page.goto(`${BASE}/index.html#/training-status/activity/${HELD_RUN}`)
    // a goto to the URL already shown changes nothing: the card measured is the one drawn at this width
    await page.reload()
    await heldCard().waitFor({ timeout: 10_000 }).catch(async () => {
      await pageRendered(label)
      throw new Error(`${label}: no held session card; the page shows: ${await mainText()}`)
    })
    await page.evaluate(() => document.fonts.ready)
    const tables = await heldCard().locator('table').evaluateAll((all) =>
      all.map((el) => {
        const card = el.parentElement.getBoundingClientRect()
        const cut = [...el.querySelectorAll('th, td')].filter((cell) => cell.scrollWidth > cell.clientWidth)
        return { table: Math.round(el.getBoundingClientRect().right), card: Math.round(card.right), cut: cut.map((cell) => cell.textContent.trim()) }
      }),
    )
    if (tables.length !== 2) throw new Error(`${label}: ${tables.length} tables in the card, not 2`)
    const faults = []
    for (const fit of tables) {
      if (fit.table > fit.card) faults.push(`a table ends at ${fit.table}px, past its card at ${fit.card}px`)
      if (fit.cut.length) faults.push(`cut in their cell: ${fit.cut.join(', ')}`)
    }
    // a value split over two lines is not cut; the run's recovery cell may wrap between its values
    const lines = await heldCard()
      .locator('table')
      .evaluateAll((all) => {
        const cells = [...all[0].querySelectorAll('tbody td:nth-child(2)'), ...all[1].querySelectorAll('th, td')]
        return cells.map((cell) => {
          const range = document.createRange()
          range.selectNodeContents(cell)
          const tops = new Set([...range.getClientRects()].filter((r) => r.width > 0).map((r) => Math.round(r.top)))
          return { text: cell.textContent.trim(), lines: tops.size }
        })
      })
    const wrapped = lines.filter((cell) => cell.lines > 1).map((cell) => `"${cell.text}" on ${cell.lines} lines`)
    if (wrapped.length) faults.push(`wrapped: ${wrapped.join(', ')}`)
    if (faults.length) throw new Error(`${label}: ${faults.join('; ')}`)
    const hr = heldCard().locator('table').nth(1).locator('thead th').last()
    const shown = await hr.evaluate((el) => {
      el.scrollIntoView({ block: 'center' })
      const box = el.getBoundingClientRect()
      return { text: el.textContent.trim(), left: Math.round(box.left), right: Math.round(box.right), width: Math.round(box.width), screen: window.innerWidth }
    })
    if (shown.text !== hrHeader) throw new Error(`${label}: the last column of the repetitions is "${shown.text}", not "${hrHeader}"`)
    if (shown.width === 0 || shown.left < 0 || shown.right > shown.screen) {
      throw new Error(`${label}: "${hrHeader}" is not on screen: ${JSON.stringify(shown)}`)
    }
    await noSideScroll(label)
    await heldCard().screenshot({ path: `${SHOTS}21-held-session-${label.replace(/\W+/g, '-')}.png` })
  }

  await check('held session: offline, an analysis cached before it carried the session shows without the card and without an error', async () => {
    const isRun = (url) => url.pathname.endsWith(HELD_PATH)
    let keylessServed
    const served = new Promise((resolve) => (keylessServed = resolve))
    const keyless = async (route) => {
      const response = await route.fetch()
      const json = await response.json()
      delete json.session
      await route.fulfill({ response, json })
      keylessServed(true)
    }
    const errorsBefore = consoleErrors.length
    const opened = () => page.getByRole('link', { name: "Ouvrir l'activité" })
    await page.route(isRun, keyless)
    try {
      await dropStoredAnswers([HELD_PATH])
      await page.reload()
      await page.goto(`${BASE}/index.html#/training-status/activity/${HELD_RUN}`)
      if (!(await Promise.race([served, sleep(10_000).then(() => false)]))) throw new Error(`the analysis of ${HELD_RUN} was not asked`)
      await opened().waitFor({ timeout: 8000 }).catch(async () => {
        await pageRendered('the analysis without its session, online')
        throw new Error(`the analysis without its session shows no "Ouvrir l'activité" online; it shows: ${await mainText()}`)
      })
      await page.unroute(isRun, keyless)
      await setMode('refuse')
      await page.reload()
      await page.getByTestId('offline-banner').waitFor({ timeout: 9000 })
      await opened().waitFor({ timeout: 8000 }).catch(async () => {
        await pageRendered('the analysis cached without its session')
        throw new Error(`the analysis cached without its session shows no "Ouvrir l'activité"; it shows: ${await mainText()}`)
      })
      await pageRendered('the analysis cached without its session')
      if (await page.locator('[data-test="held-session"]').count()) throw new Error('the analysis cached without its session shows the card')
      const errors = consoleErrors.slice(errorsBefore).filter((error) => !/OfflineError/.test(error))
      if (errors.length) throw new Error(`page errors: ${errors.join(' / ').slice(0, 300)}`)
    } finally {
      await page.unroute(isRun, keyless)
      await setMode('ok')
      // the copy without its session would be shown first to every later check for 20 s
      await dropStoredAnswers([HELD_PATH])
      await page.reload()
      await page.getByTestId('offline-banner').waitFor({ state: 'detached', timeout: 10_000 })
    }
  })

  await check("held session: the done line of Today's card opens the run's analysis, which shows its card", async () => {
    try {
      const card = await todayCard('held')
      const link = card.locator(`a[href$="#/training-status/activity/${HELD_RUN}"]`)
      await link.waitFor({ timeout: 15_000 }).catch(async () => {
        throw new Error(`Today's card has no link to ${HELD_RUN}; it shows: ${spaced(await card.innerText())}`)
      })
      const line = spaced(await link.innerText())
      if (!line.startsWith("Séance faite aujourd'hui")) throw new Error(`the link of Today's card reads "${line}", not the done line`)
      await link.tap()
      await page.waitForURL((url) => url.hash === `#/training-status/activity/${HELD_RUN}`, { timeout: 8000 }).catch(() => {
        throw new Error(`the tap on the done line stayed on ${page.url()}`)
      })
      await heldCard().waitFor({ timeout: 15_000 }).catch(async () => {
        await pageRendered("the run's analysis from Today")
        throw new Error(`the run's analysis from Today shows no held session card; it shows: ${await mainText()}`)
      })
    } finally {
      await setTodayRun('fixture')
    }
  })

  await check('held session: the card at 360 px in French: inside the screen and its card, no cell cut, "FC max" shown', async () => {
    await heldSessionFits('fr 360', 'FC max')
  })

  // The status gen_status.py built for the same athlete with every run recorded without a distance.
  const unknownLevel = (known) => fetch(`${BASE}/__mock/level?known=${known ? 1 : 0}`).then((r) => r.text())
  const UNKNOWN = 'Niveau pas encore connu'
  const SESSION_TITLE = /(Seuil|VMA|Côtes|Allure (5 km|10 km|semi|marathon)) : \d+ ×|Sortie longue : \d+/
  const shownText = async () => (await page.locator(shownOnly('main')).first().innerText()).replace(/\s+/g, ' ')

  /** Today, Predictions, Fitness and the week, as an athlete whose level nothing places sees them. */
  async function unknownLevelShown(label) {
    await page.goto(`${BASE}/index.html#/training-status/overview`)
    const card = page.locator(shownOnly('main a'), { hasText: UNKNOWN })
    await card.first().waitFor({ timeout: 10_000 }).catch(() => {
      throw new Error(`${label}: the predictions card on Today does not say "${UNKNOWN}"`)
    })
    if (/\d+:\d\d/.test(await card.first().innerText())) throw new Error(`${label}: a time on the predictions card`)
    await noSideScroll(`${label} today`)
    await shot(`22-level-unknown-today-${label}`)

    await page.goto(`${BASE}/index.html#/training-status/predictions`)
    await page.locator(shownOnly('main a'), { hasText: 'Indiquer mon niveau' }).waitFor({ timeout: 10_000 }).catch(() => {
      throw new Error(`${label}: no "Indiquer mon niveau" link on the predictions page`)
    })
    const predictions = await shownText()
    if (!predictions.includes(UNKNOWN)) throw new Error(`${label}: the predictions page does not say "${UNKNOWN}"`)
    if (predictions.includes('Évolution de la prédiction')) throw new Error(`${label}: the predictions curve is shown`)
    const tiles = await page.locator(shownOnly('main .grid-cols-2 [data-slot="card"]')).count()
    if (tiles) throw new Error(`${label}: ${tiles} race tiles on the predictions page`)
    // status-unknown.json still prices the half and a first marathon: only the unknown level hides their cards
    for (const hidden of ['avec une préparation complète', '1er marathon']) {
      if (predictions.includes(hidden)) throw new Error(`${label}: "${hidden}" on the predictions page`)
    }
    await noSideScroll(`${label} predictions`)
    await shot(`22-level-unknown-predictions-${label}`)

    await page.goto(`${BASE}/index.html#/training-status/fitness`)
    await page.locator(shownOnly('main'), { hasText: UNKNOWN }).first().waitFor({ timeout: 10_000 }).catch(() => {
      throw new Error(`${label}: the fitness page does not say "${UNKNOWN}"`)
    })
    const paceTiles = await page.locator(shownOnly('[data-test="threshold"]')).count()
    if (paceTiles) throw new Error(`${label}: ${paceTiles} pace tiles on the fitness page`)
    if ((await shownText()).includes('Évolution de votre allure 1 h')) throw new Error(`${label}: the pace curve is shown`)
    await noSideScroll(`${label} fitness`)
    await shot(`22-level-unknown-fitness-${label}`)

    await page.goto(`${BASE}/index.html#/training-status/week`)
    await weekNav().waitFor({ timeout: 10_000 })
    for (const week of ['this', 'next']) {
      const found = (await shownText()).match(SESSION_TITLE)
      if (found) throw new Error(`${label}: "${found[0]}" in ${week} week`)
      if (week === 'this') {
        await noSideScroll(`${label} week`)
        await shot(`22-level-unknown-week-${label}`)
        await tapWeekArrow('next')
        await page.waitForFunction(() => location.hash.includes('week='), null, { timeout: 6000 })
        await sleep(500)
      }
    }
  }

  await check('level unknown: no time, no pace tile and no sustained session on Today, Predictions, Fitness and My week, at 360, 390 and 1280 px', async () => {
    await unknownLevel(false)
    try {
      // the pinch of an earlier check survives the reloads: a zoomed page hides the arrow of the next week
      const cdp = await context.newCDPSession(page)
      await cdp.send('Emulation.setPageScaleFactor', { pageScaleFactor: 1 })
      await cdp.detach()
      // the phone shows its copy and asks again only once it is 20 s old
      await sleep(21_000)
      for (const width of [360, 390, 1280]) {
        await page.setViewportSize({ width, height: 844 })
        await page.goto(`${BASE}/index.html#/training-status/overview`)
        await page.reload()
        await unknownLevelShown(String(width))
      }
    } finally {
      await page.setViewportSize({ width: 390, height: 844 })
      await unknownLevel(true)
    }
  })

  await check('level known: the default status still shows its predicted times', async () => {
    await sleep(21_000)
    await page.goto(`${BASE}/index.html#/training-status/predictions`)
    await page.reload()
    await page.locator(shownOnly('main .grid-cols-2 [data-slot="card"]')).first().waitFor({ timeout: 10_000 }).catch(() => {
      throw new Error('no race tile on the predictions page of the default status')
    })
    if ((await shownText()).includes(UNKNOWN)) throw new Error(`"${UNKNOWN}" on the default status`)
  })

  // the checks below run last: each serves the profile in its own language, and the app keeps the one it switched to
  await check('fatigue at 360 px in English: no word cut, the five numbers level', async () => {
    await inLanguage('en', '#/training-status/recovery', async () => {
      const buttons = page.locator('[data-test="fatigue-levels"] button')
      try {
        await buttons.getByText('Exhausted', { exact: true }).waitFor({ timeout: 10_000 })
      } catch {
        const lang = await page.evaluate(() => document.documentElement.lang)
        throw new Error(`the page is not in English (lang "${lang}")`)
      }
      await page.evaluate(() => document.fonts.ready)
      const faults = cutWords(await labelWords(buttons))
      const tops = await buttons.evaluateAll((all) =>
        all.map((button) => Math.round(button.firstElementChild.getBoundingClientRect().top)),
      )
      if (new Set(tops).size > 1) faults.push(`numbers at top ${tops.join('/')}px`)
      if (faults.length) throw new Error(faults.join('; '))
      await noSideScroll('fatigue 360 en')
      await page.locator('[data-test="fatigue-levels"]').screenshot({ path: `${SHOTS}19-fatigue-360-en.png` })
    })
  })

  await check('week at 360 px in German: a past week and its table of what was run do not scroll sideways', async () => {
    await page.setViewportSize({ width: 360, height: 760 })
    await inLanguage('de', `#/training-status/week?week=${weekOf(-1)}`, async () => {
      // the row of weeks is named "Weeks" here: `weekPager` looks for its French name
      await page.waitForFunction(() => document.documentElement.lang === 'de', null, { timeout: 10_000 }).catch(async () => {
        throw new Error(`the page is not in German (lang "${await page.evaluate(() => document.documentElement.lang)}")`)
      })
      const table = page.locator('main table')
      await table.waitFor({ timeout: 8000 }).catch(async () => {
        throw new Error(`last week in German shows no table; it shows: ${(await page.locator('main').innerText()).replace(/\s+/g, ' ').slice(0, 160)}`)
      })
      const rows = await table.locator('tbody tr').count()
      if (rows !== 3) throw new Error(`the table has ${rows} rows, not 3`)
      const settings = page.locator('main header').getByRole('link', { name: 'Einstellungen', exact: true })
      await settings.waitFor({ timeout: 8000 }).catch(() => {
        throw new Error('the head of a past week in German has no "Einstellungen" link')
      })
      const edge = await settings.evaluate((el) => ({ right: Math.round(el.getBoundingClientRect().right), cut: el.scrollWidth > el.clientWidth }))
      if (edge.right > 360 || edge.cut) throw new Error(`"Einstellungen" ends at ${edge.right}px${edge.cut ? ', cut in its link' : ''} in a 360px screen`)
      // the card hides what passes its edge: `noSideScroll` cannot see a table wider than its card
      const fit = await table.evaluate((el) => {
        const card = el.parentElement.getBoundingClientRect()
        const box = el.getBoundingClientRect()
        const cells = [...el.querySelectorAll('th, td')].filter((cell) => cell.scrollWidth > cell.clientWidth)
        return { table: Math.round(box.right), card: Math.round(card.right), cut: cells.map((cell) => cell.textContent.trim()) }
      })
      if (fit.table > fit.card) throw new Error(`the table ends at ${fit.table}px, past its card at ${fit.card}px`)
      if (fit.cut.length) throw new Error(`cut in their cell: ${fit.cut.join(', ')}`)
      await noSideScroll('past week 360 de')
      // the pinch of an earlier check survives the reloads: the capture is taken unzoomed
      const cdp = await context.newCDPSession(page)
      await cdp.send('Emulation.setPageScaleFactor', { pageScaleFactor: 1 })
      await cdp.detach()
      const scale = await page.evaluate(() => window.visualViewport.scale)
      if (Math.abs(scale - 1) > 0.01) throw new Error(`the page stays zoomed at ${scale}`)
      // above the bottom bar, which hides the last row from a mere scroll into view
      await table.evaluate((el) => el.scrollIntoView({ block: 'center' }))
      await shot('20b-week-past-360-de')
      await table.locator('..').screenshot({ path: `${SHOTS}20c-week-past-review-360-de.png` })
      await tabsFit(tabLabels('de'), 'tabs 360 de')
    })
  })

  await check('today card: in German at 360 px the endurance range of the day stays on the screen', async () => {
    await page.setViewportSize({ width: 360, height: 760 })
    try {
      await inLanguage('de', '#/training-status/overview', async () => {
        await page.waitForFunction(() => document.documentElement.lang === 'de', null, { timeout: 10_000 }).catch(async () => {
          throw new Error(`the page is not in German (lang "${await page.evaluate(() => document.documentElement.lang)}")`)
        })
        const card = page.locator(shownOnly('[data-slot="card"]'), { hasText: /Heute ·/ }).first()
        await card.waitFor({ timeout: 15_000 })
        const line = enduranceLine('Zwischen', 'und', 'Mit')
        const shown = card.locator('p', { hasText: line.split(' ')[0] }).first()
        await shown.waitFor({ timeout: 10_000 }).catch(async () => {
          throw new Error(`the card shows no "${line}": "${spaced(await card.innerText()).slice(0, 200)}"`)
        })
        if (spaced(await shown.innerText()) !== line) throw new Error(`the line is "${spaced(await shown.innerText())}", not "${line}"`)
        const edge = await shown.evaluate((el) => ({ right: Math.round(el.getBoundingClientRect().right), cut: el.scrollWidth > el.clientWidth }))
        if (edge.right > 360 || edge.cut) throw new Error(`"${line}" ends at ${edge.right}px${edge.cut ? ', cut' : ''} in a 360px screen`)
        await noSideScroll('today card 360 de')
        await shot('05d6-today-endurance-360-de')
      })
    } finally {
      await page.setViewportSize({ width: 390, height: 844 })
    }
  })

  // the check above leaves the app in German: this one serves the profile in English again
  await check('training status tabs at 360 px in English: six on one row, no word cut', async () => {
    await page.setViewportSize({ width: 360, height: 760 })
    await inLanguage('en', '#/training-status/overview', async () => {
      await tabsFit(tabLabels('en'), 'tabs 360 en')
      await page.locator('main nav[aria-label]').first().screenshot({ path: `${SHOTS}20-tabs-360-en.png` })
    })
  })

  await check('training status tabs at 360 px in Polish: six on one row, no word cut', async () => {
    await page.setViewportSize({ width: 360, height: 760 })
    await inLanguage('pl', '#/training-status/overview', async () => {
      await tabsFit(tabLabels('pl'), 'tabs 360 pl')
    })
  })

  await check('held session: the card at 360 px in German: inside the screen and its card, no cell cut, its heart rate column shown', async () => {
    await inLanguage('de', `#/training-status/activity/${HELD_RUN}`, async () => {
      await page.waitForFunction(() => document.documentElement.lang === 'de', null, { timeout: 10_000 }).catch(async () => {
        throw new Error(`the page is not in German (lang "${await page.evaluate(() => document.documentElement.lang)}")`)
      })
      await heldSessionFits('de 360', 'Max. HF')
    })
  })

  await check('level unknown at 360 px in German: the predictions and fitness pages do not scroll sideways', async () => {
    await page.setViewportSize({ width: 360, height: 760 })
    await unknownLevel(false)
    try {
      await inLanguage('de', '#/training-status/predictions', async () => {
        await page.waitForFunction(() => document.documentElement.lang === 'de', null, { timeout: 10_000 }).catch(async () => {
          throw new Error(`the page is not in German (lang "${await page.evaluate(() => document.documentElement.lang)}")`)
        })
        await page.locator(shownOnly('main a'), { hasText: 'Mein Niveau angeben' }).waitFor({ timeout: 10_000 }).catch(() => {
          throw new Error('no "Mein Niveau angeben" link on the predictions page in German')
        })
        await noSideScroll('predictions 360 de')
        await shot('22-level-unknown-predictions-360-de')
        await page.goto(`${BASE}/index.html#/training-status/fitness`)
        await page.locator(shownOnly('main'), { hasText: 'Niveau noch nicht bekannt' }).first().waitFor({ timeout: 10_000 })
        await noSideScroll('fitness 360 de')
        await shot('22-level-unknown-fitness-360-de')
      })
    } finally {
      await unknownLevel(true)
    }
  })

  await check('training status tabs at 360 px in Finnish: six on one row, no word cut', async () => {
    await page.setViewportSize({ width: 360, height: 760 })
    await inLanguage('fi', '#/training-status/overview', async () => {
      await tabsFit(tabLabels('fi'), 'tabs 360 fi')
      await page.locator('main nav[aria-label]').first().screenshot({ path: `${SHOTS}20-tabs-360-fi.png` })
    })
  })

  await check('tabs 360 el: the training status tabs at 360 px in Greek, six on one row, no word cut', async () => {
    await page.setViewportSize({ width: 360, height: 760 })
    await inLanguage('el', '#/training-status/overview', async () => {
      await tabsFit(tabLabels('el'), 'tabs 360 el')
      await page.locator('main nav[aria-label]').first().screenshot({ path: `${SHOTS}20-tabs-360-el.png` })
    })
  })

  await check('tabs 360 uk: the training status tabs at 360 px in Ukrainian, six on one row, no word cut', async () => {
    await page.setViewportSize({ width: 360, height: 760 })
    await inLanguage('uk', '#/training-status/overview', async () => {
      await tabsFit(tabLabels('uk'), 'tabs 360 uk')
      await page.locator('main nav[aria-label]').first().screenshot({ path: `${SHOTS}20-tabs-360-uk.png` })
    })
  })

  await check('tabs 360 bg: the training status tabs at 360 px in Bulgarian, six on one row, no word cut', async () => {
    await page.setViewportSize({ width: 360, height: 760 })
    await inLanguage('bg', '#/training-status/overview', async () => {
      await tabsFit(tabLabels('bg'), 'tabs 360 bg')
      await page.locator('main nav[aria-label]').first().screenshot({ path: `${SHOTS}20-tabs-360-bg.png` })
    })
  })

  await check('training status tabs at 360 px in European Portuguese: six on one row, no word cut', async () => {
    await page.setViewportSize({ width: 360, height: 760 })
    await inLanguage('pt-PT', '#/training-status/overview', async () => {
      await page.waitForFunction(() => document.documentElement.lang === 'pt-PT', null, { timeout: 10_000 }).catch(async () => {
        throw new Error(`the page is not in European Portuguese (lang "${await page.evaluate(() => document.documentElement.lang)}")`)
      })
      await tabsFit(tabLabels('pt-PT'), 'tabs 360 pt-PT')
      await page.locator('main nav[aria-label]').first().screenshot({ path: `${SHOTS}20-tabs-360-pt-PT.png` })
    })
  })

  await check('training status tabs at 360 px in every language: six on one row, no word cut', async () => {
    const languages = siteLocales()
    if (!languages.length) throw new Error('the site ships no language')
    const faults = []
    // the pinch of an earlier check survives the reloads: the tabs are measured unzoomed
    const cdp = await context.newCDPSession(page)
    await cdp.send('Emulation.setPageScaleFactor', { pageScaleFactor: 1 })
    await cdp.detach()
    await page.setViewportSize({ width: 360, height: 760 })
    try {
      for (const language of languages) {
        await servedLanguage(language)
        await tabsFit(tabLabels(language), `tabs 360 ${language}`).catch((error) => faults.push(error.message))
      }
    } finally {
      await servedLanguage('fr')
      await page.setViewportSize({ width: 390, height: 844 })
    }
    if (faults.length) throw new Error(faults.join(' | '))
  })

  await check('planning tab: the address of a block at 360 px in German opens the tab on its week, each session of the block named and inside its card', async () => {
    await page.setViewportSize({ width: 360, height: 760 })
    try {
      await inLanguage('de', `#/training-status/block/${BLOCK_START}`, async () => {
        await page.waitForFunction(() => document.documentElement.lang === 'de', null, { timeout: 10_000 }).catch(async () => {
          throw new Error(`the page is not in German (lang "${await page.evaluate(() => document.documentElement.lang)}")`)
        })
        await blockSessionsFit('de 360', BLOCK_WORDS.de)
      })
    } finally {
      await page.setViewportSize({ width: 390, height: 844 })
    }
  })

  // ---- the daily reminder, plugin faked; last of the file, as its fake stays on every later load ----
  // `channelError` makes `createChannel` refuse as the plugin does below Android 8 (`UNAVAILABLE`).
  {
    const FAKE = 'fake-notifications.'
    await page.addInitScript((prefix) => {
      const read = (key, fallback) => localStorage.getItem(prefix + key) ?? fallback
      const record = (call) =>
        localStorage.setItem(prefix + 'calls', JSON.stringify([...JSON.parse(read('calls', '[]')), call]))
      const taps = []
      const tap = () => {
        const notification = JSON.parse(read('scheduled', 'null'))
        for (const listener of taps) listener({ actionId: 'tap', notification })
      }
      window.__tapNotification = tap
      window.__endurainNotifications = {
        async checkPermissions() {
          record(['checkPermissions'])
          return { display: read('permission', 'granted') }
        },
        async requestPermissions() {
          record(['requestPermissions'])
          while (localStorage.getItem(prefix + 'hold')) await new Promise((resolve) => setTimeout(resolve, 50))
          const answer = read('answer', 'granted')
          localStorage.setItem(prefix + 'permission', answer)
          return { display: answer }
        },
        async createChannel(channel) {
          record(['createChannel', channel])
          const code = read('channelError', null)
          if (code) throw Object.assign(new Error('refused'), { code })
        },
        async schedule(options) {
          record(['schedule', options])
          localStorage.setItem(prefix + 'scheduled', JSON.stringify(options.notifications[0]))
          return { notifications: options.notifications.map((n) => ({ id: n.id })) }
        },
        async cancel(options) {
          record(['cancel', options])
        },
        // as Android does, a tap that started the app is held until a listener comes
        async addListener(event, listener) {
          record(['addListener', event])
          if (event === 'localNotificationActionPerformed') {
            taps.push(listener)
            if (localStorage.getItem(prefix + 'coldTap')) {
              localStorage.removeItem(prefix + 'coldTap')
              tap()
            }
          }
          return { remove: async () => undefined }
        },
      }
    }, FAKE)

    const fakeSet = (values) =>
      page.evaluate(
        ([prefix, entries]) => {
          for (const [key, value] of entries) {
            if (value === null) localStorage.removeItem(prefix + key)
            else localStorage.setItem(prefix + key, value)
          }
        },
        [FAKE, Object.entries(values)],
      )
    const calls = () => page.evaluate((prefix) => JSON.parse(localStorage.getItem(prefix + 'calls') ?? '[]'), FAKE)
    const named = async (name) => (await calls()).filter(([call]) => call === name)
    const forget = () => fakeSet({ calls: null })
    async function until(test, what, ms = 8000) {
      const started = Date.now()
      while (!(await test())) {
        if (Date.now() - started > ms) throw new Error(`${what}; calls: ${JSON.stringify(await calls())}`)
        await sleep(200)
      }
    }

    const panel = page.getByTestId('app-panel')
    const reminderSwitch = page.getByTestId('reminder-switch')
    const switchBox = reminderSwitch.locator('input')
    const reminderTime = page.getByTestId('reminder-time')
    const blocked = page.getByTestId('reminder-blocked')
    async function openPanel(reload = true) {
      await page.goto(`${BASE}/index.html#/menu`)
      if (reload) await page.reload()
      await panel.waitFor({ timeout: 10_000 })
      await reminderSwitch.waitFor({ timeout: 10_000 })
      // the panel reads the setting once mounted
      await sleep(600)
    }
    const switchShows = async (on) => (await switchBox.isChecked()) === on
    async function textsOfPage() {
      const lang = await page.evaluate(() => document.documentElement.lang)
      const app = readAppMessages()
      const nav = JSON.parse(readFileSync(new URL(`locales/${lang}/nav.json`, SITE_I18N), 'utf8'))
      const mobile = flatMessages(app[lang] ?? app.en)
      return { title: nav.trainingStatus, body: mobile.get('reminder.body'), channel: mobile.get('reminder.toggle') }
    }
    async function signIn() {
      await page.locator('#login-username').fill('Test')
      await page.locator('#login-password').fill('secret')
      await page.locator('button[type=submit]').click()
      await page.locator('nav a[href="#/menu"]').waitFor({ timeout: 15_000 })
    }
    async function switchOn() {
      await reminderSwitch.click()
      await until(async () => (await named('schedule')).length > 0, 'switched on, nothing was scheduled')
    }

    await check('reminder: off at the start, no permission asked and nothing scheduled', async () => {
      await page.setViewportSize({ width: 390, height: 844 })
      await fakeSet({ calls: null, permission: 'granted', answer: 'granted' })
      await openPanel()
      if (!(await switchShows(false))) throw new Error('the reminder is on before anyone switched it on')
      if (await reminderTime.isVisible()) throw new Error('the hour shows while the reminder is off')
      const made = (await calls()).filter(([call]) => call === 'requestPermissions' || call === 'schedule')
      if (made.length) throw new Error(`an app never asked for a reminder made: ${JSON.stringify(made)}`)
    })

    await check('reminder: switching it on asks permission and schedules a daily reminder at a fixed hour and minute', async () => {
      await forget()
      await switchOn()
      const order = (await calls()).map(([call]) => call)
      if (order.indexOf('requestPermissions') < 0 || order.indexOf('requestPermissions') > order.indexOf('schedule')) {
        throw new Error(`permission not asked before scheduling: ${order.join(', ')}`)
      }
      const [[, options]] = await named('schedule')
      if (options.notifications.length !== 1) throw new Error(`${options.notifications.length} notifications scheduled`)
      const [notification] = options.notifications
      const when = JSON.stringify(notification.schedule)
      if (when !== JSON.stringify({ on: { hour: 8, minute: 0, second: 0 } })) {
        throw new Error(`scheduled ${when}, expected every day at 08:00:00 on the phone's clock`)
      }
      const texts = await textsOfPage()
      if (notification.title !== texts.title || notification.body !== texts.body) {
        throw new Error(`notification "${notification.title}" / "${notification.body}", expected "${texts.title}" / "${texts.body}"`)
      }
      if (notification.smallIcon !== 'ic_stat_reminder') throw new Error(`small icon ${notification.smallIcon}`)
      const [[, channel]] = await named('createChannel')
      if (notification.channelId !== channel.id || channel.name !== texts.channel) {
        throw new Error(`channel ${JSON.stringify(channel)}, notification on "${notification.channelId}"`)
      }
      if (!(await switchShows(true))) throw new Error('the switch does not show on')
      if ((await reminderTime.inputValue()) !== '08:00') throw new Error(`hour shown: ${await reminderTime.inputValue()}`)
    })

    await check('reminder: changing the hour schedules it again at the new hour, in place of the first', async () => {
      const first = (await named('schedule'))[0][1].notifications[0].id
      await forget()
      await reminderTime.fill('06:45')
      await until(async () => (await named('schedule')).length > 0, 'the new hour was not scheduled')
      const [notification] = (await named('schedule'))[0][1].notifications
      if (JSON.stringify(notification.schedule.on) !== JSON.stringify({ hour: 6, minute: 45, second: 0 })) {
        throw new Error(`scheduled ${JSON.stringify(notification.schedule)}`)
      }
      if (notification.id !== first) throw new Error(`a second reminder (${notification.id}) beside the first (${first})`)
    })

    await check('reminder: reopening the app with it on schedules it again', async () => {
      await forget()
      await page.goto(`${BASE}/index.html#/`)
      await page.reload()
      await until(async () => (await named('schedule')).length > 0, 'the app opened, the reminder was not scheduled again')
      const [notification] = (await named('schedule'))[0][1].notifications
      if (JSON.stringify(notification.schedule.on) !== JSON.stringify({ hour: 6, minute: 45, second: 0 })) {
        throw new Error(`scheduled again ${JSON.stringify(notification.schedule)}`)
      }
      const texts = await textsOfPage()
      if (notification.title !== texts.title || notification.body !== texts.body) {
        throw new Error(`scheduled again as "${notification.title}" / "${notification.body}", expected "${texts.title}" / "${texts.body}"`)
      }
    })

    await check('reminder: switching it off unschedules it, and the app reopened schedules nothing', async () => {
      await openPanel(false)
      const id = JSON.parse(await page.evaluate((key) => localStorage.getItem(key), `${FAKE}scheduled`)).id
      await forget()
      await reminderSwitch.click()
      await until(async () => (await named('cancel')).length > 0, 'switched off, nothing was unscheduled')
      const [[, options]] = await named('cancel')
      if (JSON.stringify(options.notifications.map((n) => n.id)) !== JSON.stringify([id])) {
        throw new Error(`unscheduled ${JSON.stringify(options)}, the reminder is ${id}`)
      }
      if (!(await switchShows(false)) || (await reminderTime.isVisible())) throw new Error('the switch still shows on')
      await forget()
      await openPanel()
      await sleep(1000)
      if ((await named('schedule')).length) throw new Error('switched off, the reminder was scheduled at the next start')
      if (!(await switchShows(false))) throw new Error('switched off, it shows on at the next start')
    })

    await check('reminder: permission refused, it stays off and says notifications are blocked', async () => {
      await fakeSet({ calls: null, permission: 'prompt', answer: 'denied' })
      await reminderSwitch.click()
      await until(async () => (await named('requestPermissions')).length > 0, 'switching on asked no permission')
      await blocked.waitFor({ timeout: 5000 })
      await until(() => switchShows(false), 'permission refused, the switch shows on')
      if ((await named('schedule')).length) throw new Error('permission refused, a reminder was scheduled')
      await forget()
      await openPanel()
      await sleep(1000)
      if (!(await switchShows(false)) || (await named('schedule')).length) {
        throw new Error('permission refused, the reminder is on at the next start')
      }
    })

    await check('reminder: permission withdrawn before the panel opens, it shows off and says notifications are blocked', async () => {
      await fakeSet({ answer: 'granted' })
      await openPanel()
      await switchOn()
      await fakeSet({ calls: null, permission: 'denied' })
      await page.goto(`${BASE}/index.html#/`)
      await page.reload()
      await page.locator('nav a[href="#/menu"]').click({ timeout: 15_000 })
      await panel.waitFor({ timeout: 5000 })
      await blocked.waitFor({ timeout: 5000 })
      await until(() => switchShows(false), 'permission withdrawn, the switch shows on')
      if ((await named('schedule')).length) throw new Error('permission withdrawn, a reminder was scheduled')
    })

    await check('reminder: a tap on the notification opens Today, the app closed or open', async () => {
      await fakeSet({ permission: 'granted', answer: 'granted' })
      await openPanel()
      await switchOn()
      await fakeSet({ coldTap: '1' })
      await page.goto(`${BASE}/index.html#/`)
      await page.reload()
      await page.waitForURL(/#\/training-status\/overview$/, { timeout: 10_000 }).catch(() => {
        throw new Error(`a tap that started the app left it on ${page.url()}`)
      })
      await page.goto(`${BASE}/index.html#/`)
      await page.waitForURL((url) => !url.hash.includes('training-status'), { timeout: 5000 })
      await page.evaluate(() => window.__tapNotification())
      await page.waitForURL(/#\/training-status\/overview$/, { timeout: 10_000 }).catch(() => {
        throw new Error(`a tap with the app open left it on ${page.url()}`)
      })
    })

    await check('reminder: signing out unschedules it and turns it off', async () => {
      await openPanel()
      if (!(await switchShows(true))) throw new Error('the reminder should be on before signing out')
      const id = JSON.parse(await page.evaluate((key) => localStorage.getItem(key), `${FAKE}scheduled`)).id
      await forget()
      await page.locator('main button:has(svg.lucide-log-out)').click()
      await page.locator('#login-username').waitFor({ timeout: 15_000 })
      await until(async () => (await named('cancel')).length > 0, 'signed out, nothing was unscheduled')
      const [[, options]] = await named('cancel')
      if (JSON.stringify(options.notifications.map((n) => n.id)) !== JSON.stringify([id])) {
        throw new Error(`unscheduled ${JSON.stringify(options)}, the reminder is ${id}`)
      }
      await signIn()
      await forget()
      await openPanel()
      await sleep(1000)
      if (!(await switchShows(false))) throw new Error('signed in again, the reminder shows on')
      if ((await named('schedule')).length) throw new Error('signed in again, a reminder was scheduled')
    })

    // Each check below starts from the reminder off, permission granted, and puts the fake back after.
    async function startOff() {
      await fakeSet({ calls: null, permission: 'granted', answer: 'granted', hold: null, channelError: null })
      await openPanel()
      if (!(await switchShows(false))) {
        await reminderSwitch.click()
        await until(() => switchShows(false), 'the reminder could not be switched off')
      }
      await forget()
    }
    const lastOfScheduleAndCancel = async () =>
      (await calls()).map(([call]) => call).filter((call) => call === 'schedule' || call === 'cancel').at(-1)
    async function reopensOff(what) {
      await forget()
      await openPanel()
      await sleep(1000)
      if (!(await switchShows(false))) throw new Error(`${what}, it shows on at the next start`)
      if ((await named('schedule')).length) throw new Error(`${what}, the reminder was scheduled at the next start`)
    }

    await check('reminder: clearing the hour field keeps the last hour', async () => {
      await startOff()
      await switchOn()
      await forget()
      await reminderTime.fill('07:30')
      await until(async () => (await named('schedule')).length > 0, 'the new hour was not scheduled')
      await reminderTime.fill('')
      await sleep(500)
      await reminderSwitch.click()
      await until(() => switchShows(false), 'switched off, the switch shows on')
      await forget()
      await switchOn()
      const [notification] = (await named('schedule')).at(-1)[1].notifications
      if (JSON.stringify(notification.schedule.on) !== JSON.stringify({ hour: 7, minute: 30, second: 0 })) {
        throw new Error(`hour cleared, then off and on: scheduled ${JSON.stringify(notification.schedule.on)}, expected 07:30`)
      }
      const shown = await reminderTime.inputValue()
      if (shown !== '07:30') throw new Error(`hour cleared, then off and on: the field shows "${shown}", expected 07:30`)
    })

    await check('reminder: switched off while the permission is asked, it ends off and unscheduled', async () => {
      try {
        await startOff()
        await fakeSet({ hold: '1' })
        await reminderSwitch.click()
        await until(async () => (await named('requestPermissions')).length > 0, 'switching on asked no permission')
        await reminderSwitch.click()
        await sleep(300)
        await fakeSet({ hold: null })
        await sleep(1500)
        if ((await lastOfScheduleAndCancel()) === 'schedule') {
          throw new Error(`switched off while the permission was asked, a reminder stays scheduled; calls: ${JSON.stringify((await calls()).map(([call]) => call))}`)
        }
        if (!(await switchShows(false))) throw new Error('switched off while the permission was asked, the switch shows on')
        await reopensOff('switched off while the permission was asked')
      } finally {
        await fakeSet({ hold: null })
      }
    })

    await check('reminder: on Android 7, which has no notification channels, it is scheduled all the same', async () => {
      try {
        await startOff()
        await fakeSet({ channelError: 'UNAVAILABLE' })
        await switchOn()
        await forget()
        await page.goto(`${BASE}/index.html#/`)
        await page.reload()
        await until(async () => (await named('schedule')).length > 0, 'reopened on Android 7, the reminder was not scheduled again')
      } finally {
        await fakeSet({ channelError: null })
      }
    })

    await check('reminder: a channel refused for another reason schedules nothing and leaves it off', async () => {
      try {
        await startOff()
        await fakeSet({ channelError: 'BROKEN' })
        await reminderSwitch.click()
        await until(async () => (await named('createChannel')).length > 0, 'switching on created no channel')
        await sleep(500)
        if ((await named('schedule')).length) throw new Error('the channel refused, a reminder was scheduled')
        await fakeSet({ channelError: null })
        await reopensOff('the channel refused')
      } finally {
        await fakeSet({ channelError: null })
      }
    })

    await check('reminder: signing out while the permission is asked leaves it off for the next account', async () => {
      try {
        await startOff()
        await fakeSet({ hold: '1' })
        await reminderSwitch.click()
        await until(async () => (await named('requestPermissions')).length > 0, 'switching on asked no permission')
        await page.locator('main button:has(svg.lucide-log-out)').click()
        await sleep(300)
        await fakeSet({ hold: null })
        await page.locator('#login-username').waitFor({ timeout: 15_000 })
        await sleep(1500)
        if ((await lastOfScheduleAndCancel()) === 'schedule') {
          throw new Error(`signed out while the permission was asked, a reminder stays scheduled; calls: ${JSON.stringify((await calls()).map(([call]) => call))}`)
        }
        await signIn()
        await reopensOff('signed out while the permission was asked, then signed in')
      } finally {
        await fakeSet({ hold: null })
      }
    })
  }
} finally {
  await browser.close()
  server.kill()
}

console.log('\n' + results.join('\n'))
if (consoleErrors.length) console.log('\npage errors:\n' + [...new Set(consoleErrors)].join('\n'))
if (selection) {
  console.log(`\n-- selection ${selection}: ${selected} check(s) played besides the login`)
  // exit 4 is "no verdict" for scripts/tests.sh, not a red, even when the login failed
  if (!selected) {
    console.log('-- the selection matched no check name')
    process.exit(4)
  }
}
process.exit(failed ? 1 : 0)
