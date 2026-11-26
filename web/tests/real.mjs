// Smoke test against a real (throwaway) Endurain backend, reached through
// tests/mock-server.mjs in proxy mode (BACKEND=http://host:port).
// Needs E2E_USER / E2E_PASSWORD of an account on that backend.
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

const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined })
const context = await browser.newContext({
  viewport: { width: 390, height: 844 },
  deviceScaleFactor: 2,
  isMobile: true,
  hasTouch: true,
  locale: 'fr-FR',
  timezoneId: 'Europe/Paris',
})
const page = await context.newPage()
const errors = []
page.on('pageerror', (error) => errors.push(String(error)))
const shot = (name) => page.screenshot({ path: `${SHOTS}${name}.png` })
async function pageRendered(label) {
  if ((await page.locator('main [role="alert"] h2').count()) > 0) {
    throw new Error(`${label}: the page crashed (error boundary shown)`)
  }
}

try {
  await check('server setup accepts the real backend', async () => {
    await page.goto(`${BASE}/index.html`)
    await page.getByTestId('server-setup').waitFor({ timeout: 10_000 })
    await page.locator('#server-address').fill('localhost:4180')
    await page.locator('button[type=submit]').click()
    await page.locator('#login-username').waitFor({ timeout: 20_000 })
  })

  await check('real login (PKCE, session exchange) reaches home', async () => {
    await page.locator('#login-username').fill(process.env.E2E_USER ?? '')
    await page.locator('#login-password').fill(process.env.E2E_PASSWORD ?? '')
    await page.locator('button[type=submit]').click()
    await page.locator('nav a[href="#/training-status"]').waitFor({ timeout: 20_000 })
    await sleep(1500)
    await pageRendered('home')
    const log = await mockLog()
    for (const path of ['/auth/login', '/profile']) {
      if (!log.some((entry) => entry.path.split('?')[0] === path)) throw new Error(`no call to ${path}`)
    }
    if (!log.some((entry) => /^\/auth\/sessions\/.+\/tokens$/.test(entry.path))) {
      throw new Error('no session exchange call')
    }
    await shot('r1-home-real-backend')
  })

  await check('training status, health, gear and menu render on real answers', async () => {
    for (const [route, name] of [
      ['#/training-status/overview', 'r2-training-real-backend'],
      ['#/health/dashboard', 'r3-health-real-backend'],
      ['#/gears', 'r4-gears-real-backend'],
      ['#/menu', 'r5-menu-real-backend'],
    ]) {
      await page.goto(`${BASE}/index.html${route}`)
      await sleep(2000)
      await pageRendered(route)
      await shot(name)
    }
  })

  await check('reload keeps the session (refresh token in the body)', async () => {
    const before = (await mockLog()).filter((entry) => entry.path === '/auth/refresh').length
    await page.goto(`${BASE}/index.html#/`)
    await page.reload()
    await page.locator('nav a[href="#/training-status"]').waitFor({ timeout: 10_000 })
    await sleep(2500)
    const after = (await mockLog()).filter((entry) => entry.path === '/auth/refresh').length
    if (after <= before) throw new Error('no refresh call after reload')
    if (await page.locator('#login-username').count()) throw new Error('sent back to login')
    if (await page.getByTestId('offline-banner').count()) throw new Error('offline banner while online')
  })

  await check('server away: the same pages open from the cache', async () => {
    await setMode('refuse')
    await page.goto(`${BASE}/index.html#/`)
    await page.reload()
    await page.getByTestId('offline-banner').waitFor({ timeout: 9000 })
    await pageRendered('home offline')
    await shot('r6-home-offline-real-backend')
    await page.goto(`${BASE}/index.html#/training-status/overview`)
    await sleep(1500)
    await pageRendered('training offline')
    await shot('r7-training-offline-real-backend')
  })

  await check('server back: session still valid, then logout', async () => {
    await setMode('ok')
    await page.getByTestId('sync-button').click()
    await page.getByTestId('offline-banner').waitFor({ state: 'detached', timeout: 10_000 })
    await page.goto(`${BASE}/index.html#/menu`)
    await page
      .locator('main button', { hasText: /Déconnexion|Log ?out|Sign ?out/i })
      .first()
      .click()
    await page.locator('#login-username').waitFor({ timeout: 10_000 })
    const log = await mockLog()
    if (!log.some((entry) => entry.path === '/auth/logout')) throw new Error('no logout call')
  })
} finally {
  await browser.close()
  server.kill()
}

console.log('\n' + results.join('\n'))
if (errors.length) console.log('\npage errors:\n' + [...new Set(errors)].join('\n'))
process.exit(failed ? 1 : 0)
