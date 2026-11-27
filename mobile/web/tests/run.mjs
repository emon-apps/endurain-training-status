// End-to-end checks at phone size against tests/mock-server.mjs.
// Run inside the Playwright image, see README ("Checks").
import { spawn } from 'node:child_process'
import { mkdirSync } from 'node:fs'
import { createRequire } from 'node:module'

const require = createRequire(import.meta.url)
const { chromium } = require(process.env.PLAYWRIGHT_MODULE ?? 'playwright-core')

const BASE = 'http://localhost:4180'
const SHOTS = new URL('../screenshots/', import.meta.url).pathname
mkdirSync(SHOTS, { recursive: true })

const results = []
let failed = false

async function check(name, fn) {
  const started = Date.now()
  try {
    await fn()
    results.push(`ok    ${name} (${Date.now() - started} ms)`)
  } catch (error) {
    failed = true
    results.push(`FAIL  ${name}: ${String(error.message ?? error).split('\n')[0]}`)
  }
}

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
const consoleErrors = []
page.on('pageerror', (error) => consoleErrors.push(String(error)))
page.on('console', (message) => {
  if (message.type() === 'error' && !/Failed to load resource|net::ERR/.test(message.text())) {
    consoleErrors.push(message.text().slice(0, 300))
  }
})

const shot = (name) => page.screenshot({ path: `${SHOTS}${name}.png` })
const text = (value) => page.getByText(value, { exact: false }).first()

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

async function noSideScroll(label) {
  const width = await page.evaluate(() => document.documentElement.scrollWidth)
  const viewport = page.viewportSize().width
  if (width > viewport) throw new Error(`${label}: page is ${width}px wide in a ${viewport}px viewport`)
}

try {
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

  await check('training status renders online', async () => {
    await page.locator('nav a[href="#/training-status"]').click()
    await page.waitForURL(/#\/training-status\/overview/, { timeout: 10_000 })
    await page.locator('main h2').first().waitFor({ timeout: 15_000 })
    await sleep(1500)
    await pageRendered('training status online')
    await noSideScroll('training status')
    await shot('05-training-online-light')
    await page.evaluate(() => window.scrollTo(0, 760))
    await sleep(300)
    await shot('05b-training-online-light-scrolled')
    await page.evaluate(() => window.scrollTo(0, 0))
    // the day's suggestion, when the fixture carries one: open its week and its reasons
    const week = page.locator('summary', { hasText: /dimanche|Sunday/ })
    if (await week.count()) {
      await week.first().click()
      await page.locator('summary', { hasText: /Pourquoi|Why/ }).nth(1).click().catch(() => {})
      await week.first().scrollIntoViewIfNeeded()
      await sleep(300)
      await noSideScroll('suggestion opened')
      await page.screenshot({ path: `${SHOTS}05c-suggestion-week.png`, fullPage: true })
    }
  })

  await check('session page: the run of the day is sent to the watch', async () => {
    await page.goto(`${BASE}/index.html#/training-status/session`)
    await text('Pourquoi cette séance').waitFor({ timeout: 10_000 })
    await noSideScroll('session page')
    await page.screenshot({ path: `${SHOTS}05d-session-send.png`, fullPage: true })
    const send = page.getByRole('button', { name: /Envoyer sur ma montre/ })
    // a run recorded today: the session is done and nothing is left to send
    if ((await send.count()) === 0) {
      await text('Séance faite').waitFor({ timeout: 2000 })
      return
    }
    await send.click()
    await text('Séance envoyée').waitFor({ timeout: 10_000 })
    await send.scrollIntoViewIfNeeded()
    await shot('05e-session-sent')
    await send.click()
    await text('déjà sur votre montre').waitFor({ timeout: 10_000 })
    await shot('05f-session-already')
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
    const card = page.getByText('Mes jours de séance')
    await card.scrollIntoViewIfNeeded()
    await page.locator('select').first().selectOption('1')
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
    await page.locator('select').nth(1).selectOption('3')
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
    await noSideScroll('week with plan')
    await page.screenshot({ path: `${SHOTS}05h-week-plan.png`, fullPage: true })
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
      const busy = await page.getByTestId('prefetch-progress').count()
      if (warmed && busy === 0) break
      if (Date.now() - started > 60_000) throw new Error('prefetch did not reach activity 101')
      await sleep(500)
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
    await page.locator('main h2').first().waitFor({ timeout: 8000 })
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

  // ---- offline edit, replayed later -----------------------------------------
  await check('offline edit is queued, then replayed when the server is back', async () => {
    await setMode('refuse')
    const before = (await mockLog()).filter((entry) => entry.method === 'PUT').length
    await page.goto(`${BASE}/index.html#/training-status/recovery`)
    await page.reload()
    await page.getByTestId('offline-banner').waitFor({ timeout: 9000 })
    const rating = page.locator('main .grid-cols-5 button').nth(2)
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
    const puts = (await mockLog()).filter(
      (entry) => entry.method === 'PUT' && entry.path === '/training_status/fatigue',
    )
    if (puts.length !== 1) throw new Error(`expected 1 replayed PUT, saw ${puts.length}`)
    await sleep(600)
    await shot('10-replayed-online-light')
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
    await page.locator('main h2').first().waitFor({ timeout: 8000 })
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

  await check('no sideways scroll at 360 px', async () => {
    await page.setViewportSize({ width: 360, height: 760 })
    for (const route of ['#/', '#/activity/0b7a0c1e-0000-4000-8000-000000000103', '#/training-status/overview', '#/health/dashboard', '#/gears', '#/menu']) {
      await page.goto(`${BASE}/index.html${route}`)
      await sleep(1200)
      await pageRendered(route)
      await noSideScroll(route)
    }
    await shot('15-menu-360-dark')
  })
} finally {
  await browser.close()
  server.kill()
}

console.log('\n' + results.join('\n'))
if (consoleErrors.length) console.log('\npage errors:\n' + [...new Set(consoleErrors)].join('\n'))
process.exit(failed ? 1 : 0)
